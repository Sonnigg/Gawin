#!/usr/bin/env python3
"""Generate Gawin bindings for the whole Win32 API (and COM) from Microsoft's win32metadata.

    python tools/gen_win32.py [--metadata DIR] [--out DIR]

--metadata is a checkout of https://github.com/marlersoft/win32json (the JSON form of win32metadata). Without it the
script clones that repository into tools/.cache/win32json (needs git). --out defaults to std/oses/windows/win32.

Every metadata namespace becomes one module:  Windows.Win32.UI.WindowsAndMessaging  ->  module win32::ui::windows_and_messaging
in  std/oses/windows/win32/ui/windows_and_messaging.gw, imported with  `import win32::ui::windows_and_messaging`.
The files live under oses/windows/, so they only exist for Windows targets.

What is generated, keeping the Win32 names exactly:
  * typedefs (HWND, HRESULT, PWSTR ...)          pub type HWND = isize
  * enums                                          pub type SHOW_WINDOW_CMD = i32  +  pub const SW_SHOW: SHOW_WINDOW_CMD = 5
  * constants                                      pub const WM_PAINT: u32 = 15
  * structs and unions (nested anonymous ones too, #pragma pack via __PACK[n], per-architecture variants via const if)
  * callbacks                                      pub type WNDPROC = stdcall func(HWND, u32, WPARAM, LPARAM) -> LRESULT
  * functions                                      extern "user32" stdcall func CreateWindowExW(...) -> HWND
  * A/W-neutral names (CreateWindowEx, WNDCLASSEX) for the W (UTF-16) versions
  * COM interfaces: the object struct, its vtable (inherited slots first), IFoo::iid(), and methods on ptr[IFoo]:
        mut unk: ptr[IUnknown] = ...
        unk.AddRef()
  * COM class ids                                  pub func CLSID_FileOpenDialog() -> win32::GUID

Structs are passed and returned by value the way the C compiler does it (gawinc lowers them to each target's C ABI);
COM methods are `comcall` (MSVC's member-function rules). Not bound (listed at the end of each file): PROPERTYKEY-valued
constants and functions without a DLL.
"""
import argparse, json, os, re, shutil, subprocess, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NATIVE = {
    "Void": "void", "Boolean": "bool", "SByte": "i8", "Byte": "u8", "Int16": "i16", "UInt16": "u16", "Char": "u16",
    "Int32": "i32", "UInt32": "u32", "Int64": "i64", "UInt64": "u64", "IntPtr": "isize", "UIntPtr": "usize",
    "Single": "f32", "Double": "f64", "Guid": "win32::GUID", "String": "str",
}
# words that cannot be used as names in Gawin code (they get a trailing underscore)
RESERVED = set("""func struct union variant enum type const mut pub exposed import module for in if then else match return
break continue unsafe extern sizeof typeof none true false default ptr self static atomic and or not is as let var while loop
str bool void char i8 i16 i32 i64 u8 u16 u32 u64 usize isize f32 f64 size bool32 stdcall cdecl fastcall aapcs""".split())
ARCH = {"X86": '__ARCH == "x86" || __ARCH == "arm"', "X64": '__ARCH == "x86_64"', "Arm64": '__ARCH == "aarch64"'}


def snake(seg):
    s = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", seg)
    return s.lower()


def module_of(ns):
    return "win32::" + "::".join(snake(p) for p in ns.split("."))


def file_of(ns):
    parts = [snake(p) for p in ns.split(".")]
    return os.path.join(*parts[:-1], parts[-1] + ".gw") if len(parts) > 1 else parts[0] + ".gw"


def ident(n):
    if n.startswith("__"): n = "_" + n.lstrip("_")
    return n + "_" if n in RESERVED else n


class Gen:
    def __init__(self, api):
        self.api = api                                   # namespace -> json
        self.types = {}                                  # (ns, name) -> [type json] (several with Architectures)
        for ns, d in api.items():
            for t in d["Types"]:
                self.types.setdefault((ns, t["Name"]), []).append(t)

    # ---------------------------------------------------------------- types
    def is_struct_value(self, t, nested=()):
        """does this type reference pass a struct/union by value?"""
        if t["Kind"] != "ApiRef" or t.get("TargetKind") in ("Com", "FunctionPointer"): return False
        if t["Name"] in nested: return True
        ds = self.types.get((t["Api"], t["Name"]))
        if not ds:
            # a nested type referenced from outside: Parents chain
            return bool(t.get("Parents"))
        return ds[0]["Kind"] in ("Struct", "Union")

    def ty(self, t, ns, nested=None, deps=None):
        """the Gawin spelling of a metadata type, as used from namespace `ns`; `nested` maps nested type names in scope"""
        k = t["Kind"]
        if k == "Native":
            n = NATIVE.get(t["Name"])
            if n is None: return "ptr[void]"
            if n.startswith("win32::") and deps is not None: deps.add("")
            return n
        if k == "PointerTo":
            c = self.ty(t["Child"], ns, nested, deps)
            return "ptr[void]" if c == "void" else "ptr[" + c + "]"
        if k == "LPArray":
            c = self.ty(t["Child"], ns, nested, deps)
            return "ptr[void]" if c == "void" else "ptr[" + c + "]"
        if k == "Array":
            n = (t.get("Shape") or {}).get("Size", 1) or 1
            return "[" + str(n) + "]" + self.ty(t["Child"], ns, nested, deps)
        if k == "ApiRef":
            name = t["Name"]; api = t["Api"]
            if t.get("Parents"):
                # a nested type: Parents is the chain of enclosing nested types below the top-level one
                top = (nested or {}).get("", t["Parents"][0])
                name = "_".join([top] + [p.lstrip("_") for p in t["Parents"]] + [name.lstrip("_")])
            elif nested and name in nested:
                name = nested[name]
            elif (api, name) not in self.types:
                return "ptr[void]"                       # not in the metadata (rare)
            q = ident(name) if api == ns else module_of(api) + "::" + ident(name)
            if api != ns and deps is not None: deps.add(api)
            if t.get("TargetKind") == "Com": return "ptr[" + q + "]"
            return q
        if k in ("MissingClrType",):
            return "ptr[void]"
        return "ptr[void]"

    # ---------------------------------------------------------------- items
    def emit_namespace(self, ns):
        d = self.api[ns]
        out = []; deps = set(); skipped = []
        consts_seen = set()

        def guard(archs, body_lines):
            if not archs: return body_lines
            cond = " || ".join(ARCH[a] for a in archs if a in ARCH)
            return ["const if " + cond + " {"] + ["    " + l if l else l for l in body_lines] + ["}"]

        # typedefs, enums, callbacks, structs, COM
        for t in d["Types"]:
            k = t["Kind"]; name = ident(t["Name"]); lines = []
            if k == "NativeTypedef":
                lines.append("pub type " + name + " = " + self.ty(t["Def"], ns, None, deps))
            elif k == "Enum":
                base = NATIVE.get(t.get("IntegerBase") or "Int32", "i32")
                lines.append("pub type " + name + " = " + base)
                for v in t["Values"]:
                    vn = ident(v["Name"])
                    if vn in consts_seen: continue
                    consts_seen.add(vn)
                    lines.append("pub const " + vn + ": " + name + " = " + self.int_lit(v["Value"], base))
            elif k == "FunctionPointer":
                cc = "" if "Cdecl" in [str(a) for a in t.get("Attrs", [])] else "stdcall "
                ps = [self.ty(p["Type"], ns, None, deps) for p in t["Params"]]
                r = self.ty(t["ReturnType"], ns, None, deps)
                lines.append("pub type " + name + " = " + cc + "func(" + ", ".join(ps) + ")" + ("" if r == "void" else " -> " + r))
            elif k in ("Struct", "Union"):
                lines += self.struct_lines(t, ns, name, {}, deps)
            elif k == "Com":
                lines += self.com_lines(t, ns, name, deps, skipped)
            elif k == "ComClassID":
                lines.append("pub func CLSID_" + name + "() -> win32::GUID { return " + self.guid_lit(t["Guid"]) + " }")
                deps.add("")
            out += guard(t.get("Architectures") or [], lines)

        # constants
        for c in d["Constants"]:
            n = ident(c["Name"])
            if n in consts_seen: continue
            vt = c["ValueType"]; v = c["Value"]
            if vt == "String":
                consts_seen.add(n)
                out.append("pub const " + n + " := " + self.str_lit(v))
            elif vt in ("PropertyKey",) or isinstance(v, dict):
                skipped.append("constant " + c["Name"] + " (" + vt + ")")
            else:
                consts_seen.add(n)
                base = NATIVE.get(vt, "i32")
                t = self.ty(c["Type"], ns, None, deps)
                if t.startswith("ptr[") or t in ("isize", "usize") or "::" in t and self.alias_is_pointerlike(c["Type"]):
                    t = "isize" if (isinstance(v, int) and v < 0) else "usize"
                if t in ("f32", "f64") or vt in ("Single", "Double"):
                    out.append("pub const " + n + ": " + ("f32" if vt == "Single" else "f64") + " = " + self.float_lit(v))
                elif t.startswith("[") or t == "str":
                    skipped.append("constant " + c["Name"])
                else:
                    out.append("pub const " + n + ": " + t + " = " + self.int_lit(v, base))

        # functions
        for f in d["Functions"]:
            lib = (f.get("DllImport") or "").lower()
            if lib.endswith(".dll"): lib = lib[:-4]
            if not lib: skipped.append("function " + f["Name"] + " (no DLL)"); continue
            ps = []
            seen = set()
            for i, p in enumerate(f["Params"]):
                pn = ident(p["Name"]) or "p" + str(i)
                while pn in seen: pn += "_"
                seen.add(pn)
                ps.append(pn + ": " + self.ty(p["Type"], ns, None, deps))
            r = self.ty(f["ReturnType"], ns, None, deps)
            line = 'pub extern "' + lib + '" stdcall func ' + ident(f["Name"]) + "(" + ", ".join(ps) + ")" + ("" if r == "void" else " -> " + r)
            out += guard(f.get("Architectures") or [], [line])

        # A/W-neutral names: the W (UTF-16) declaration under the plain name
        tnames = {t["Name"] for t in d["Types"]}
        fdecl = {f["Name"]: f for f in d["Functions"]}
        for a in d.get("UnicodeAliases", []):
            w = a + "W"
            if w in tnames and a not in tnames:
                out.append("pub type " + ident(a) + " = " + ident(w))
            elif w in fdecl and a not in fdecl:
                f = fdecl[w]
                if f.get("Architectures"): continue
                names = []; ps = []; seen = set()
                for i, p in enumerate(f["Params"]):
                    pn = ident(p["Name"]) or "p" + str(i)
                    while pn in seen: pn += "_"
                    seen.add(pn); names.append(pn); ps.append(pn + ": " + self.ty(p["Type"], ns, None, deps))
                r = self.ty(f["ReturnType"], ns, None, deps)
                call = ident(w) + "(" + ", ".join(names) + ")"
                out.append("pub func " + ident(a) + "(" + ", ".join(ps) + ")" + ("" if r == "void" else " -> " + r) + " { " + ("" if r == "void" else "return ") + call + " }")

        deps.discard(ns)
        return out, deps, skipped

    def alias_is_pointerlike(self, t):
        if t.get("Kind") != "ApiRef": return False
        ds = self.types.get((t["Api"], t["Name"]))
        if not ds or ds[0]["Kind"] != "NativeTypedef": return False
        dn = ds[0]["Def"]
        return dn["Kind"] == "PointerTo" or (dn["Kind"] == "Native" and dn["Name"] in ("IntPtr", "UIntPtr"))

    def struct_lines(self, t, ns, name, outer_nested, deps):
        lines = []
        nested = dict(outer_nested)
        nested.setdefault("", name)              # the top-level struct (for Parents chains)
        for nt in t.get("NestedTypes", []):
            nested[nt["Name"]] = name + "_" + nt["Name"].lstrip("_")
        for nt in t.get("NestedTypes", []):
            lines += self.struct_lines(nt, ns, ident(nested[nt["Name"]]), nested, deps)
        pack = t.get("PackingSize") or 0
        head = ("__PACK[" + str(pack) + "] " if pack else "") + "pub " + ("union " if t["Kind"] == "Union" else "struct ") + name + " {"
        lines.append(head)
        if t["Fields"]: lines.append("pub:")
        seen = set()
        for fl in t["Fields"]:
            fn = ident(fl["Name"])
            while fn in seen: fn += "_"
            seen.add(fn)
            lines.append("    " + fn + ": " + self.ty(fl["Type"], ns, nested, deps))
        lines.append("}")
        return lines

    def com_methods(self, t):
        """all vtable slots of an interface: inherited first.  [(method json, interface name)]"""
        chain = []; cur = t; guard = 0
        while cur is not None and guard < 32:
            chain.append(cur); guard += 1
            base = cur.get("Interface")
            if not base: break
            ds = self.types.get((base["Api"], base["Name"]))
            cur = ds[0] if ds else None
        slots = []
        for it in reversed(chain):
            for m in it["Methods"]: slots.append(m)
        return slots

    def com_lines(self, t, ns, name, deps, skipped):
        lines = []
        vt = name + "_Vtbl"
        lines.append("pub struct " + name + " {")
        lines.append("pub:")
        lines.append("    lpVtbl: ptr[" + vt + "]")
        lines.append("}")
        lines.append("pub struct " + vt + " {")
        lines.append("pub:")
        used = set(); wrappers = []
        for m in self.com_methods(t):
            mn = ident(m["Name"])
            while mn in used: mn += "_"
            used.add(mn)
            cc = "comcall "      # stdcall on x86; struct results through a hidden pointer after `this` (MSVC member functions)
            pts = ["ptr[" + name + "]"] + [self.ty(p["Type"], ns, None, deps) for p in m["Params"]]
            r = self.ty(m["ReturnType"], ns, None, deps)
            lines.append("    " + mn + ": " + cc + "func(" + ", ".join(pts) + ")" + ("" if r == "void" else " -> " + r))
            pn = []; seen = {"obj"}
            for i, p in enumerate(m["Params"]):
                n = ident(p["Name"]) or "p" + str(i)
                while n in seen: n += "_"
                seen.add(n); pn.append(n)
            sig = ", ".join(n + ": " + self.ty(p["Type"], ns, None, deps) for n, p in zip(pn, m["Params"]))
            call = "obj.lpVtbl." + mn + "(" + ", ".join(["obj"] + pn) + ")"
            wrappers.append("    pub func " + mn + "(" + sig + ")" + ("" if r == "void" else " -> " + r) + " { " + ("" if r == "void" else "return ") + call + " }")
        lines.append("}")
        if t.get("Guid"):
            deps.add("")
            lines.append("for static " + name + " => {")
            lines.append("    pub func iid() -> win32::GUID { return " + self.guid_lit(t["Guid"]) + " }")
            lines.append("}")
        if wrappers:
            lines.append("for obj: ptr[" + name + "] => {")
            lines += wrappers
            lines.append("}")
        return lines

    # ---------------------------------------------------------------- literals
    @staticmethod
    def int_lit(v, base):
        if isinstance(v, bool): return "1" if v else "0"
        if isinstance(v, float): v = int(v)
        if not isinstance(v, int): return "0"
        bits = {"i8": 8, "u8": 8, "i16": 16, "u16": 16, "i32": 32, "u32": 32, "i64": 64, "u64": 64, "isize": 64, "usize": 64}.get(base, 32)
        if base.startswith("u") and v < 0: v &= (1 << bits) - 1
        if v < 0: return str(v)
        return hex(v) if v > 0xFFFF else str(v)

    @staticmethod
    def float_lit(v):
        if v != v: return "0.0"
        r = repr(float(v))
        if "inf" in r: return "0.0"
        if "e" in r and "." not in r.split("e")[0]: r = r.replace("e", ".0e")
        return r if ("." in r or "e" in r) else r + ".0"

    @staticmethod
    def str_lit(s):
        o = []
        if s is None: s = ""
        for ch in s:
            c = ord(ch)
            if ch == "\\": o.append("\\\\")
            elif ch == '"': o.append('\\"')
            elif ch == "$": o.append("\\$")
            elif c < 32 or c == 127: o.append("\\x%02X" % c)
            elif c > 0xFFFF: o.append("\\U%08X" % c)
            elif c > 126: o.append("\\u%04X" % c)
            else: o.append(ch)
        return '"' + "".join(o) + '"'

    @staticmethod
    def guid_lit(g):
        h = g.replace("-", "")
        d1, d2, d3 = int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16)
        d4 = [int(h[16 + 2 * i:18 + 2 * i], 16) for i in range(8)]
        return "win32::GUID { Data1: " + hex(d1) + ", Data2: " + hex(d2) + ", Data3: " + hex(d3) + ", Data4: [" + ", ".join(hex(b) for b in d4) + "] }"


BASE = '''module win32
// Generated by tools/gen_win32.py: do not edit.
// The shared part of the generated Win32 bindings: GUID and the HRESULT helpers.
//
//     import win32::ui::windows_and_messaging       // one module per metadata namespace
//     import win32::system::com

pub struct GUID {
pub:
    Data1: u32
    Data2: u16
    Data3: u16
    Data4: [8]u8
}

for g: GUID => {
    pub func is(other: GUID) -> bool {
        return g.Data1 == other.Data1 && g.Data2 == other.Data2 && g.Data3 == other.Data3 && g.Data4 == other.Data4
    }
}

pub func SUCCEEDED(hr: i32) -> bool { return hr >= 0 }
pub func FAILED(hr: i32) -> bool { return hr < 0 }
// the HRESULT that carries a Win32 error code (GetLastError())
pub func HRESULT_FROM_WIN32(code: u32) -> i32 {
    if code as i32 <= 0 { return code as i32 }
    return ((code & 0xFFFF) | 0x80070000) as i32
}
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--metadata", help="win32json checkout (default: clone into tools/.cache/win32json)")
    ap.add_argument("--out", default=os.path.join(ROOT, "std", "oses", "windows", "win32"))
    ap.add_argument("--zip", default=os.path.join(ROOT, "tools", "win32-bindings.zip"),
                    help="also pack the result into this archive, which setup unpacks (default tools/win32-bindings.zip; '' for none)")
    a = ap.parse_args()
    meta = a.metadata
    if not meta:
        meta = os.path.join(ROOT, "tools", ".cache", "win32json")
        if not os.path.isdir(os.path.join(meta, "api")):
            if not shutil.which("git"): sys.exit("git is needed to download the metadata (or pass --metadata DIR)")
            os.makedirs(os.path.dirname(meta), exist_ok=True)
            print("downloading win32metadata (json) ...")
            subprocess.check_call(["git", "clone", "--depth", "1", "https://github.com/marlersoft/win32json.git", meta])
    apidir = os.path.join(meta, "api")
    version = open(os.path.join(meta, "version.txt")).read().strip() if os.path.exists(os.path.join(meta, "version.txt")) else "?"
    api = {}
    for fn in sorted(os.listdir(apidir)):
        if fn.endswith(".json"):
            with open(os.path.join(apidir, fn), encoding="utf-8-sig") as f: api[fn[:-5]] = json.load(f)
    g = Gen(api)
    if os.path.isdir(a.out): shutil.rmtree(a.out)
    os.makedirs(a.out)
    with open(os.path.join(a.out, "win32.gw"), "w", encoding="utf-8", newline="\n") as f: f.write(BASE)
    total = 0; nskip = 0; index = []
    for ns in sorted(api):
        lines, deps, skipped = g.emit_namespace(ns)
        path = os.path.join(a.out, file_of(ns))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        hdr = ["module " + module_of(ns),
               "// Generated by tools/gen_win32.py from win32metadata " + version + " (Windows.Win32." + ns + "): do not edit.",
               "import win32"] + ["import " + module_of(x) for x in sorted(deps) if x]
        body = hdr + ["", "pub unsafe {", ""] + lines + ["", "}"]
        if skipped:
            body += ["", "// Not bound yet:"] + ["//   " + s for s in skipped]
        text = "\n".join(body) + "\n"
        with open(path, "w", encoding="utf-8", newline="\n") as f: f.write(text)
        total += len(text); nskip += len(skipped)
        index.append(module_of(ns))
    with open(os.path.join(a.out, "MODULES.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Win32 modules generated by tools/gen_win32.py (one per win32metadata namespace)\n" + "\n".join(index) + "\n")
    print("wrote %d modules (%.1f MB) to %s; %d declarations not bound (see the end of each file)" % (len(api), total / 1e6, a.out, nskip))
    if a.zip:
        import zipfile
        parent = os.path.dirname(os.path.abspath(a.out))
        with zipfile.ZipFile(a.zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for r, _, fs in sorted(os.walk(a.out)):
                for fn in sorted(fs):
                    if fn.startswith("."): continue
                    full = os.path.join(r, fn)
                    info = zipfile.ZipInfo(os.path.relpath(full, parent).replace(os.sep, "/"), (2026, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with open(full, "rb") as f: z.writestr(info, f.read(), compresslevel=9)
        print("packed into %s (%.1f MB)" % (a.zip, os.path.getsize(a.zip) / 1e6))


if __name__ == "__main__":
    main()
