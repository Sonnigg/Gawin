#!/usr/bin/env python3
"""gawinls on a module that is split over several files: tests/modules/visshapes.gw + vispart.gw (module visshapes),
bad/visbad.gw (the same module in another folder, using a `#` name it may not see), and a program that imports it.

Checks that the server resolves modules the way gawinc does and respects pub / exposed / #:
diagnostics, completion (what other modules may see vs. what the module's own files see), hover, go to definition
across the module's files, references, rename, workspace symbols, and that the diagnostics match `gawinc --check`.

usage: tools/test_lsp_modules.py [--server gawinls/gawinls] [--gawinc gawinc/gawinc]
"""
import argparse, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lsp as T                      # Client, check, uri, pos_of

ROOT = T.ROOT
MAIN = """import visshapes

func main() {
    p := visshapes::make(3, 4)
    println(p.x + p.y)
    println(visshapes::value(), visshapes::ORIGIN_X)
    println(visshapes::from_other_file())
}
"""

def labels(res):
    items = res["items"] if isinstance(res, dict) else (res or [])
    return [i["label"] for i in items]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.path.join(ROOT, "gawinls", "gawinls"))
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="gwlsmod")
    ws = os.path.join(tmp, "vis"); src = os.path.join(ws, "src")
    os.makedirs(os.path.join(src, "bad"))
    with open(os.path.join(ws, "gawin.pl"), "w") as f:
        f.write('my $pkg = {\n    "name" => "visdemo",\n    "version" => "0.1.0",\n    "dependencies" => no,\n};\n')
    for rel in ("visshapes.gw", "vispart.gw", os.path.join("bad", "visbad.gw")):
        shutil.copy(os.path.join(ROOT, "tests", "modules", rel), os.path.join(src, rel))
    paths = {n: os.path.join(src, n) for n in ("main.gw", "visshapes.gw", "vispart.gw")}
    paths["visbad.gw"] = os.path.join(src, "bad", "visbad.gw")
    with open(paths["main.gw"], "w") as f: f.write(MAIN)
    text = {n: open(p).read() for n, p in paths.items()}
    U = {n: T.uri(p) for n, p in paths.items()}
    check = T.check
    c = T.Client([os.path.abspath(a.server)], dict(os.environ, GAWIN_STD=os.environ.get("GAWIN_STD") or os.path.join(ROOT, "std")))
    version = [100]
    def open_(n, t=None):
        c.notify("textDocument/didOpen", {"textDocument": {"uri": U[n], "languageId": "gawin", "version": 1, "text": t if t is not None else text[n]}})
    def edit(n, t):
        version[0] += 1
        c.notify("textDocument/didChange", {"textDocument": {"uri": U[n], "version": version[0]}, "contentChanges": [{"text": t}]})
    def at(n, t, needle, off=0, nth=0): return {"textDocument": {"uri": U[n]}, "position": T.pos_of(t, needle, off, nth)}
    def complete(n, t, needle, off): return labels(c.request("textDocument/completion", at(n, t, needle, off))["result"])
    try:
        c.request("initialize", {"processId": os.getpid(), "rootUri": T.uri(ws), "capabilities": {
            "textDocument": {"completion": {"completionItem": {"snippetSupport": True}}, "hover": {"contentFormat": ["markdown"]}},
            "general": {"positionEncodings": ["utf-16"]}}, "initializationOptions": {"gawin": {"target": "linux-x64"}}})
        c.notify("initialized", {})

        # ---- the program that imports the module
        open_("main.gw")
        d = c.wait_diagnostics(U["main.gw"])
        check("program using pub names of a two-file module: no diagnostics", d == [], d)
        rc = subprocess.run([a.gawinc, "--std", os.path.join(ROOT, "std"), "-I", src, "--check", paths["main.gw"]], capture_output=True, text=True)
        check("gawinc --check agrees (program is fine)", rc.returncode == 0, rc.stderr[-800:])

        h = c.request("textDocument/hover", at("main.gw", MAIN, "make(3", 0))["result"]
        v = h["contents"]["value"] if h else ""
        check("hover: pub function of the module", "func make(x: i32, y: i32) -> Point" in v, v)
        loc = c.request("textDocument/definition", at("main.gw", MAIN, "from_other_file", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition: function in the module's second file (vispart.gw)", loc and loc["uri"] == U["vispart.gw"] and loc["range"]["start"] == T.pos_of(text["vispart.gw"], "from_other_file"), loc)
        loc = c.request("textDocument/definition", at("main.gw", MAIN, "ORIGIN_X", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition: pub constant", loc and loc["uri"] == U["visshapes.gw"], loc)
        loc = c.request("textDocument/typeDefinition", at("main.gw", MAIN, "p :=", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("type definition: visshapes::Point", loc and loc["uri"] == U["visshapes.gw"] and loc["range"]["start"] == T.pos_of(text["visshapes.gw"], "Point {"), loc)

        t = MAIN.replace("    println(visshapes::from_other_file())", "    println(visshapes::)")
        edit("main.gw", t)
        L = complete("main.gw", t, "visshapes::)", 11)
        check("completion from another module: pub names", all(x in L for x in ("make", "value", "Point", "ORIGIN_X", "from_other_file")), L)
        hidden = [x for x in ("Hidden", "LIMIT", "helper", "#twice", "twice", "#Secret", "Secret", "#SALT", "SALT") if x in L]
        check("completion from another module: no exposed or # names", hidden == [], hidden)
        t = MAIN.replace("    println(p.x + p.y)", "    println(p.)")
        edit("main.gw", t)
        L = complete("main.gw", t, "p.)", 2)
        check("completion: pub fields of a pub struct", "x" in L and "y" in L, L)

        for bad, msg in (("visshapes::Hidden { v: 1 }.v", "struct 'Hidden' is private to module 'visshapes'"),
                         ("visshapes::LIMIT", "constant 'LIMIT' is private to module 'visshapes'"),
                         ("visshapes::helper()", "function 'helper' is private to module 'visshapes'"),
                         ("visshapes::#twice(2)", "function '#twice' is private to the file visshapes.gw")):
            t = MAIN.replace("println(visshapes::from_other_file())", "println(" + bad + ")")
            edit("main.gw", t)
            d = c.wait_diagnostics(U["main.gw"], lambda ds: len(ds) > 0)
            got = [x["message"] for x in d or []]
            check("diagnostic: " + msg, any(msg in g for g in got), got)
            with open(paths["main.gw"], "w") as f: f.write(t)
            rc = subprocess.run([a.gawinc, "--std", os.path.join(ROOT, "std"), "-I", src, "--check", paths["main.gw"]], capture_output=True, text=True)
            check("gawinc --check reports the same: " + msg, rc.returncode != 0 and msg in rc.stderr, rc.stderr[-600:])
            if d: check("diagnostic points at the use", d[0]["range"]["start"]["line"] == T.pos_of(t, bad)["line"], d[0]["range"])
        with open(paths["main.gw"], "w") as f: f.write(MAIN)
        edit("main.gw", MAIN)
        d = c.wait_diagnostics(U["main.gw"], lambda ds: ds == [])
        check("diagnostics clear again", d == [], d)

        # ---- inside the module: the second file sees the first file's exposed names, not its # names
        open_("vispart.gw")
        d = c.wait_diagnostics(U["vispart.gw"])
        check("second file of the module: no diagnostics", d == [], d)
        vp = text["vispart.gw"]
        h = c.request("textDocument/hover", at("vispart.gw", vp, "helper()", 0))["result"]
        v = h["contents"]["value"] if h else ""
        check("hover: exposed function of the other file", "func helper() -> i32" in v, v)
        loc = c.request("textDocument/definition", at("vispart.gw", vp, "Hidden {", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition: exposed struct in the other file", loc and loc["uri"] == U["visshapes.gw"] and loc["range"]["start"] == T.pos_of(text["visshapes.gw"], "Hidden {"), loc)
        loc = c.request("textDocument/definition", at("vispart.gw", vp, "LIMIT", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition: exposed constant in the other file", loc and loc["uri"] == U["visshapes.gw"], loc)
        t = vp.replace("return h.v + helper()", "return h.v + he")
        edit("vispart.gw", t)
        L = complete("vispart.gw", t, "h.v + he", 8)
        check("completion inside the module: exposed names of the other file", "helper" in L, L[:40])
        t = vp.replace("h := Hidden { v: LIMIT }", "h := Hidden { v: LIMIT }; q := visshapes::")
        edit("vispart.gw", t)
        L = complete("vispart.gw", t, "q := visshapes::", 16)
        check("completion of the own module path: exposed names too", all(x in L for x in ("helper", "Hidden", "LIMIT", "make")), L)
        check("completion of the own module path: not the other file's # names", not any(x in L for x in ("#twice", "twice", "#SALT", "SALT", "#Secret", "Secret")), L)
        edit("vispart.gw", vp)
        c.wait_diagnostics(U["vispart.gw"], lambda ds: ds == [])

        open_("visshapes.gw")
        vs = text["visshapes.gw"]
        refs = c.request("textDocument/references", {**at("visshapes.gw", vs, "func helper", 5), "context": {"includeDeclaration": True}})["result"] or []
        files = sorted({r["uri"] for r in refs})
        check("references: exposed function, both files of the module", U["vispart.gw"] in files and U["visshapes.gw"] in files and len(refs) >= 3, refs)
        ed = c.request("textDocument/rename", {**at("visshapes.gw", vs, "func helper", 5), "newName": "assist"})["result"]
        ch = (ed or {}).get("changes", {})
        check("rename: exposed function across the module's files", U["vispart.gw"] in ch and U["visshapes.gw"] in ch and all(e["newText"] == "assist" for v in ch.values() for e in v), ed)
        refs = c.request("textDocument/references", {**at("visshapes.gw", vs, "LIMIT", 0), "context": {"includeDeclaration": True}})["result"] or []
        check("references: exposed constant used in the other file", any(r["uri"] == U["vispart.gw"] for r in refs), refs)
        refs = c.request("textDocument/references", {**at("visshapes.gw", vs, "func #twice", 6), "context": {"includeDeclaration": True}})["result"] or []
        check("references: # function stays in its file", refs and all(r["uri"] == U["visshapes.gw"] for r in refs), refs)
        syms = c.request("workspace/symbol", {"query": "from_other"})["result"] or []
        check("workspace symbols find the module's second file", any(s["name"] == "from_other_file" and s["location"]["uri"] == U["vispart.gw"] for s in syms), syms[:5])

        # ---- the same module in another folder, using a # name of visshapes.gw
        open_("visbad.gw")
        d = c.wait_diagnostics(U["visbad.gw"], lambda ds: len(ds) > 0)
        got = [x["message"] for x in d or []]
        check("diagnostic: # name used from another file of the same module", any("function '#twice' is private to the file visshapes.gw" in g for g in got), got)

        # ---- import paths: geo/shapes/circle.gw, the folder module kit/, values of a module that is not imported
        for rel in ("shop.gw", "shop_extra.gw", "mid.gw", os.path.join("geo", "shapes", "circle.gw"), os.path.join("geo", "shapes", "square.gw"),
                    os.path.join("kit", "tools.gw"), os.path.join("kit", "more.gw")):
            os.makedirs(os.path.dirname(os.path.join(src, rel)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, "tests", "modules", rel), os.path.join(src, rel))
        PATHS = """import geo::shapes::circle
import kit
import mid

func main() {
    println(geo::shapes::circle::area(2), circle::area(1))
    println(kit::hammer(), kit::saw())
    it := mid::item()
    println(it.label())
}
"""
        paths["paths.gw"] = os.path.join(src, "paths.gw"); U["paths.gw"] = T.uri(paths["paths.gw"])
        with open(paths["paths.gw"], "w") as f: f.write(PATHS)
        open_("paths.gw", PATHS)
        d = c.wait_diagnostics(U["paths.gw"])
        check("path import, folder module, value of a non-imported module: no diagnostics", d == [], d)
        loc = c.request("textDocument/definition", at("paths.gw", PATHS, "area(2", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition through a path import (geo/shapes/circle.gw)", loc and loc["uri"] == T.uri(os.path.join(src, "geo", "shapes", "circle.gw")), loc)
        loc = c.request("textDocument/definition", at("paths.gw", PATHS, "saw()", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition in the second file of a folder module (kit/more.gw)", loc and loc["uri"] == T.uri(os.path.join(src, "kit", "more.gw")), loc)
        loc = c.request("textDocument/definition", at("paths.gw", PATHS, "label()", 0))["result"]
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition of a method of a type from a module that is not imported", loc and loc["uri"] == T.uri(os.path.join(src, "shop.gw")), loc)
        t = PATHS.replace("    println(kit::hammer(), kit::saw())", "    println(kit::)")
        edit("paths.gw", t)
        L = complete("paths.gw", t, "kit::)", 5)
        check("completion of a folder module: pub names of all its files", "hammer" in L and "saw" in L and "shared" not in L, L)
        t = PATHS.replace("    println(it.label())", "    println(it.label(), shop::Item::new(\"a\", 1).price)")
        edit("paths.gw", t)
        d = c.wait_diagnostics(U["paths.gw"], lambda ds: len(ds) > 0)
        got = [x["message"] for x in d or []]
        check("diagnostic: naming a module that is not imported", any("is in module 'shop', which is not imported here" in g for g in got), got)
        t2 = "import shop\n" + t
        edit("paths.gw", t2)
        d = c.wait_diagnostics(U["paths.gw"], lambda ds: ds == [])
        check("adding the import fixes it", d == [], d)
        t = PATHS.replace("import kit", "import kitt")
        edit("paths.gw", t)
        d = c.wait_diagnostics(U["paths.gw"], lambda ds: any("cannot find module 'kitt'" in x["message"] for x in ds))
        check("diagnostic: an import that does not exist", d and any("cannot find module 'kitt'" in x["message"] for x in d), d)

        r = c.request("shutdown", None)
        check("shutdown", "result" in r, r)
        c.notify("exit", None)
    finally:
        try: c.p.kill()
        except Exception: pass
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'all gawinls module tests passed' if not T.failures else str(len(T.failures)) + ' gawinls module test(s) failed'}")
    sys.exit(1 if T.failures else 0)

if __name__ == "__main__":
    main()
