#!/usr/bin/env python3
"""gawinls (written in Gawin, gawinls/gw) on files of the standard library, and on generic code that nothing calls.

std files are opened like any other file: diagnostics while typing, hover, completion, definitions, references through all
of std, rename; also files of another system than the target (std/os/linux while building for Windows) and files that are
only half a module.

usage: tools/test_lsp_std.py [--server gawinls/gawinls]
"""
import argparse, os, re, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lsp as T
ROOT = T.ROOT; check = T.check

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.path.join(ROOT, "gawinls", "gawinls"))
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="gwlsstd"); std = os.path.join(tmp, "std")
    shutil.copytree(os.path.join(ROOT, "std"), std, ignore=shutil.ignore_patterns("win32"))
    # a file belongs to its module without importing the other files of it (they are found beside it)
    for rel, line in (("canvas/Font.gw", 'import "Canvas.gw"'), ("canvas/Image.gw", 'import "Canvas.gw"'), ("gui/Text.gw", 'import "Gui.gw"'), ("canvas/Canvas.gw", 'import "Font.gw"'), ("canvas/Canvas.gw", 'import "Image.gw"')):
        f = os.path.join(std, rel); x = open(f, newline="").read(); open(f, "w", newline="").write(x.replace(line, "", 1))
    version = [1]
    def start(target):
        c = T.Client([os.path.abspath(a.server)], dict(os.environ, GAWIN_STD=std))
        c.request("initialize", {"processId": 1, "rootUri": T.uri(tmp), "capabilities": {"textDocument": {"completion": {"completionItem": {"snippetSupport": True}}, "hover": {"contentFormat": ["markdown"]}}}, "initializationOptions": {"gawin": {"target": target}}})
        c.notify("initialized", {}); return c
    c = start("windows-x64")
    text = {}
    def open_(rel):
        p = os.path.join(std, rel); text[rel] = open(p, newline="").read()
        c.notify("textDocument/didOpen", {"textDocument": {"uri": T.uri(p), "languageId": "gawin", "version": 1, "text": text[rel]}})
        return T.uri(p)
    def edit(u, t):
        version[0] += 1
        c.notify("textDocument/didChange", {"textDocument": {"uri": u, "version": version[0]}, "contentChanges": [{"text": t}]})
    def ask(method, u, t, needle, off=0, nth=0, **more): return c.request("textDocument/" + method, {"textDocument": {"uri": u}, "position": T.pos_of(t, needle, off, nth), **more}, timeout=60)
    def hover(u, t, needle, off=0, nth=0): r = ask("hover", u, t, needle, off, nth)["result"]; return r["contents"]["value"] if r else ""
    def labels(r): return [i["label"] for i in (r["result"] or {"items": []})["items"]]
    try:
        # ---- every file of std opens without a diagnostic
        noisy = []
        for d, _, fs in os.walk(std):
            for f in sorted(fs):
                if not f.endswith(".gw"): continue
                rel = os.path.relpath(os.path.join(d, f), std); u = open_(rel)
                ds = c.wait_diagnostics(u, timeout=60)
                if ds != []: noisy.append((rel, ds))
                c.notify("textDocument/didClose", {"textDocument": {"uri": u}})
        check("every std file opens without a false diagnostic", noisy == [], noisy[:3])

        # ---- a generic type: Vector
        u = open_("core/vector/Vector.gw"); t = text["core/vector/Vector.gw"]
        check("Vector.gw: clean", c.wait_diagnostics(u, timeout=60) == [])
        check("hover: method of a generic type, in its receiver block", "for *mut vec: Vector[T] =>" in hover(u, t, "push_back(value", 2) and "func push_back(value: T)" in hover(u, t, "push_back(value", 2), hover(u, t, "push_back(value", 2))
        check("hover: parameter with the type variable", "(parameter) value: T" in hover(u, t, "push_back(value", 11), hover(u, t, "push_back(value", 11))
        check("hover: the receiver", "vec: Vector[T]" in hover(u, t, "for *mut vec", 9), hover(u, t, "for *mut vec", 9))
        check("hover: a type variable", "type T" in hover(u, t, "push_back(value: T", 17), hover(u, t, "push_back(value: T", 17))
        r = ask("definition", u, t, "push_back(value: T", 17)["result"]
        check("definition: a type variable", r and t.split("\n")[r["range"]["start"]["line"]][r["range"]["start"]["character"]:].startswith("T"), r)
        bad = t.replace("return vec.len\n", "return vec.lenn\n", 1) if "return vec.len\n" in t else re.sub(r"(return \w+\.)(len|data)\b", r"\1lenn", t, count=1)
        edit(u, bad)
        d = c.wait_diagnostics(u, lambda ds: len(ds) > 0, timeout=60)
        broken = t.replace("value: T) ->", "value: T, x: Nope) ->", 1)
        edit(u, broken)
        d = c.wait_diagnostics(u, lambda ds: any("Nope" in x["message"] for x in ds), timeout=60)
        check("diagnostics while typing: unknown type in a generic function of std", d and any("unknown type 'Nope'" in x["message"] for x in d), d)
        cut = t.replace("pub func len()", "pub func len(", 1)
        edit(u, cut)
        d = c.wait_diagnostics(u, lambda ds: len(ds) > 0, timeout=60)
        check("diagnostics while typing: syntax error in std", bool(d), d)
        edit(u, t)
        check("and they go away again", c.wait_diagnostics(u, lambda ds: ds == [], timeout=60) == [])
        refs = ask("references", u, t, "func push_back", 6, context={"includeDeclaration": True})["result"] or []
        files = {os.path.relpath(T.uri_path(x["uri"]), std) for x in refs}
        check("references: push_back in all of std", len(files) >= 3 and "core/vector/Vector.gw" in files and any(f.startswith("os/") for f in files), sorted(files))
        ed = ask("rename", u, t, "func push_back", 6, newName="append")["result"]
        ch = (ed or {}).get("changes", {})
        check("rename in std: declaration and every use", len(ch) == len(files) and all(e["newText"] == "append" for v in ch.values() for e in v), {k: len(v) for k, v in ch.items()})
        # the renamed std must still compile
        for k, es in ch.items():
            p = T.uri_path(k); ls = open(p, newline="", encoding="utf-8").read().split("\n")
            for e in sorted(es, key=lambda e: (e["range"]["start"]["line"], e["range"]["start"]["character"]), reverse=True):
                l, x, y = e["range"]["start"]["line"], e["range"]["start"]["character"], e["range"]["end"]["character"]; ls[l] = ls[l][:x] + e["newText"] + ls[l][y:]
            open(p, "w", newline="", encoding="utf-8").write("\n".join(ls))
        prog = os.path.join(tmp, "p.gw"); open(prog, "w").write("import core::vector\nfunc main() { mut v: core::vector::Vector[i32]; v.append(3); println(v.len()) }\n")
        for target in ("linux-x64", "windows-x64"):
            rc = subprocess.run([os.path.join(ROOT, "gawinc", "gawinc"), "--check", "--std", std, "--target", target, prog], capture_output=True, text=True)
            check(f"the renamed std still compiles ({target})", rc.returncode == 0, rc.stderr[-900:])
        for k in ch: shutil.copy(os.path.join(ROOT, "std", os.path.relpath(T.uri_path(k), std)), T.uri_path(k))
        c.notify("textDocument/didSave", {"textDocument": {"uri": u}})
        c.notify("textDocument/didClose", {"textDocument": {"uri": u}})

        # ---- bounds: what a type variable can do
        u = open_("core/map/HashMap.gw"); t = text["core/map/HashMap.gw"]
        c.wait_diagnostics(u, timeout=60)
        check("hover: a method that a trait gives", "hash() -> u64" in hover(u, t, "key.hash()", 5), hover(u, t, "key.hash()", 5))
        r = ask("definition", u, t, "key.hash()", 5)["result"]
        check("definition: goes to the trait", r and r["uri"].endswith("Traits.gw"), r)
        t2 = t.replace("key.hash()", "key.", 1); edit(u, t2)
        L = labels(c.request("textDocument/completion", {"textDocument": {"uri": u}, "position": T.pos_of(t2, "key.", 4, t[:t.index("key.hash()")].count("key."))}, timeout=60))
        check("completion on a type variable: its trait's methods", "hash" in L, L[:20])
        t2 = t.replace("pub func is_empty() -> bool {\n", "pub func is_empty() -> bool {\n        m.\n", 1); edit(u, t2)
        L = labels(c.request("textDocument/completion", {"textDocument": {"uri": u}, "position": T.pos_of(t2, "        m.\n", 10)}, timeout=60))
        check("completion on the receiver of a generic type: fields and methods", all(x in L for x in ("slots", "keys", "get", "contains")), L[:40])
        c.notify("textDocument/didClose", {"textDocument": {"uri": u}})

        # ---- half a module, and files of another system than the target
        u = open_("os/Os.gw"); t = text["os/Os.gw"]
        check("std/os/Os.gw: its other half is found", c.wait_diagnostics(u, timeout=60) == [])
        r = ask("definition", u, t, "file_info(path)", 2)["result"]
        check("definition: in the part of the module for the target", r and r["uri"].endswith("os/windows/Os.gw"), r)
        c.notify("textDocument/didClose", {"textDocument": {"uri": u}})
        u = open_("os/linux/Os.gw"); t = text["os/linux/Os.gw"]
        check("std/os/linux while the target is Windows: clean", c.wait_diagnostics(u, timeout=60) == [])
        check("and it is looked at for Linux", "func os_is_err" in hover(u, t, "os_is_err(r)", 2), hover(u, t, "os_is_err(r)", 2))
        c.notify("textDocument/didClose", {"textDocument": {"uri": u}})
        u = open_("oses/none/Metal.gw")
        check("bare metal: clean", c.wait_diagnostics(u, timeout=60) == [])
        c.notify("textDocument/didClose", {"textDocument": {"uri": u}})

        # ---- a program sees changes that are not saved in an open std file
        u = open_("tuple-duo-triple/Duo.gw"); t = text["tuple-duo-triple/Duo.gw"]
        c.wait_diagnostics(u, timeout=60)
        pu = T.uri(prog); pt = "import std::duo\nfunc main() { d := std::duo::Duo::new(1, 2); println(d.fresh()) }\n"
        c.notify("textDocument/didOpen", {"textDocument": {"uri": pu, "languageId": "gawin", "version": 1, "text": pt}})
        d = c.wait_diagnostics(pu, lambda ds: len(ds) > 0, timeout=60)
        check("a method that std does not have", d and "has no method 'fresh'" in d[0]["message"], d)
        edit(u, t.replace("pub func first()", "pub func fresh() -> i32 { return 1 }\n    pub func first()", 1))
        d = c.wait_diagnostics(pu, lambda ds: ds == [], timeout=60)
        check("typing it into std fixes the program at once", d == [], d)

        # ---- generic code of a program that nothing calls
        g = """// Something that can be shown.
for Named => { func name() -> str }
struct Box[T] { item: T  count: i32 }
for b: Box[type T: Named] => {
    func label() -> str { total := b.count + 1; return "$(b.item.name()) x$(total)" }
    func oops() -> i32 { return misssing }
}
func pick[type T: Named](a: T, b: T) -> str { return a.name() }
"""
        gu = T.uri(os.path.join(tmp, "g.gw"))
        c.notify("textDocument/didOpen", {"textDocument": {"uri": gu, "languageId": "gawin", "version": 1, "text": g}})
        d = c.wait_diagnostics(gu, timeout=60)
        check("unused generic code: only the real mistake is reported", d and len(d) == 1 and "misssing" in d[0]["message"], d)
        check("unused generic code: types of its variables", "total: i32" in hover(gu, g, "total :="), hover(gu, g, "total :="))
        check("unused generic code: methods of the bound", "func name() -> str" in hover(gu, g, "item.name()", 6), hover(gu, g, "item.name()", 6))
        r = ask("documentHighlight", gu, g, "for b: Box", 4)["result"]
        check("highlight: the receiver and its uses in every method", r and len(r) == 3, r)
        c.request("shutdown", None); c.notify("exit", None)
        check("exit", c.p.wait(timeout=5) == 0)
    finally:
        c.p.kill(); shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'all gawinls std tests passed' if not T.failures else str(len(T.failures)) + ' gawinls std test(s) failed'}")
    sys.exit(1 if T.failures else 0)
main()
