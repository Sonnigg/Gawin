#!/usr/bin/env python3
"""gawinls finds the same modules as gawinc: a file is looked at as part of the program that it belongs to, so it sees what
only the start file of that program imports.
usage: tools/test_lsp_programs.py [--server gawinls/gawinls]"""
import argparse, glob, os, shutil, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lsp as T

ROOT = T.ROOT
FILES = {
    # a package; its module `app` is also in ../../lib, which only main.gw imports
    "app/gawin.pl": 'my $pkg = {\n    "name" => "app",\n    "version" => "0.1.0",\n    "dependencies" => no,\n};\n',
    "app/src/main.gw": 'module app\nimport "../../lib/driver"\nimport "loop"\nfunc main() { serve() }\n',
    "app/src/loop.gw": 'module app\nfunc serve() { println(shown(Point { x: 1, y: 2 })) }\n',
    "app/src/json.gw": 'module app\n// a file that imports nothing\nfunc shown(p: Point) -> Text { return "$(p.x) $(twice(p.y))" }\n',
    "lib/driver.gw": 'module app\nfunc twice(n: i32) -> i32 { return n * 2 }\n',
    "lib/types.gw": 'module app\ntype Text = str[u8]\nstruct Point { x: i32  y: i32 }\nstruct Unused { wide: i32 }\n',
    # no package: a program that is not called main.gw
    "tool/start.gw": 'import "parts/*"\nfunc main() { println(parts::size()) }\n',
    "tool/parts/a.gw": 'module parts\npub func size() -> i32 { return SIZE + more::extra() }\n',
    "tool/parts/b.gw": 'module more\nimport parts\npub func extra() -> i32 { return 3 }\n',
    "tool/parts/c.gw": 'module parts\nimport more\nconst SIZE := 4\n',
    # one module with several names
    "names/main.gw": 'import "stock"\nimport "till"\nfunc main() { println(store::count(), shop::pay(), acme::shop::pay()) }\n',
    "names/stock.gw": 'module store\nfunc hidden() -> i32 { return 1 }\npub func count() -> i32 { return hidden() }\n',
    "names/till.gw": 'module acme::shop, shop, store\npub func pay() -> i32 { return hidden() + 2 }\n',
    # one program, files for several systems
    "multi/main.gw": 'import "win"\nimport "web"\nfunc main() { const if __MYOS == "Windows" { win::show() } }\n',
    "multi/win.gw": 'module win // the Windows part\n//@win64\nimport helper\n// more\n\nconst if __MYOS == "Windows" { pub func show() { only_windows(); here := __ARCH; println(here, helper::help()) } }\nfunc only_windows() { os::PeekNamedPipe_missing() }\n',
    "multi/web.gw": '// @wasm32\nmodule web\nimport browser\npub func paint() { browser::title("x"); wide := "x".ptr }\n',
    "multi/helper.gw": 'module helper\npub func help() -> i32 { return 1 }\n',
    # nothing uses this one
    "alone/x.gw": 'module alone\nfunc f(p: Point) { println(p) }\nfunc g() -> i32 { return 1 }\n',
    "app2/other.gw": 'module app2\nfunc h() -> i32 { return 1 }\n',
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.path.join(ROOT, "gawinls", "gawinls"))
    a = ap.parse_args()
    ws = os.path.realpath(tempfile.mkdtemp(prefix="gwlsprog"))
    for f, t in FILES.items():
        os.makedirs(os.path.dirname(os.path.join(ws, f)), exist_ok=True)
        open(os.path.join(ws, f), "w").write(t)
    env = dict(os.environ, GAWIN_STD=os.environ.get("GAWIN_STD") or os.path.join(ROOT, "std"))
    bad = []
    def check(name, ok, got=None):
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     {str(got)[:600]}"))
        if not ok: bad.append(name)
    def server(root):
        c = T.Client([os.path.abspath(a.server)], env)
        c.request("initialize", {"processId": os.getpid(), "rootUri": T.uri(root), "capabilities": {}}, timeout=60)
        c.notify("initialized", {})
        return c
    def bye(c):
        c.request("shutdown", None); c.notify("exit", None); c.p.wait(timeout=10 * T.SLOW)
    c = server(ws)
    U = lambda f: T.uri(os.path.join(ws, f))
    version = {}
    def show(f, text=None):
        t = FILES[f] if text is None else text
        c.notes = [n for n in c.notes if n.get("method") != "textDocument/publishDiagnostics"]
        if f in version:
            version[f] += 1
            c.notify("textDocument/didChange", {"textDocument": {"uri": U(f), "version": version[f]}, "contentChanges": [{"text": t}]})
        else:
            version[f] = 1
            c.notify("textDocument/didOpen", {"textDocument": {"uri": U(f), "languageId": "gawin", "version": 1, "text": t}})
    def errors(f, pred=lambda d: True):
        d = c.wait_diagnostics(U(f), pred, timeout=20)
        return None if d is None else [x["message"].split("\n")[0] for x in d if x["severity"] == 1]
    def ask(method, f, needle, offset=0, text=None, **more):
        t = FILES[f] if text is None else text
        return c.request("textDocument/" + method, dict({"textDocument": {"uri": U(f)}, "position": T.pos_of(t, needle, offset)}, **more), timeout=30)["result"]
    try:
        J, M = "app/src/json.gw", "app/src/main.gw"
        show(J)
        e = errors(J); check("a file that imports nothing, alone in the editor: no errors", e == [], e)
        r = ask("definition", J, "Text"); check("definition: a type that main.gw brings in", "lib/types.gw" in str(r), r)
        r = ask("definition", J, "twice"); check("definition: a function that main.gw brings in", "lib/driver.gw" in str(r), r)
        r = ask("hover", J, "Point"); check("hover", "struct Point" in str(r), r)
        t = FILES[J].replace("{ return", "{ p.\n return"); show(J, t)
        r = ask("completion", J, "{ p.", 4, text=t); L = [i["label"] for i in (r["items"] if isinstance(r, dict) else r)]
        check("completion: the fields of a struct from there", "x" in L and "y" in L, L[:20])
        t = "module app\nfunc one(s: str) -> usize { return s.len }\nfor p: Point => { func sum() -> i32 { return p.x } }\nfunc two(s: &Point) { q := s.\n }\n"; show(J, t)
        r = ask("completion", J, "q := s.", 7, text=t); L = [i["label"] for i in (r["items"] if isinstance(r, dict) else r)]
        check("completion: not the variable of another function", "y" in L and "sum" in L and "trim" not in L, L[:20])
        t = FILES[J] + "func three(u: &Unused) { q := u.\n }\n"; show(J, t)
        r = ask("completion", J, "q := u.", 7, text=t); L = [i["label"] for i in (r["items"] if isinstance(r, dict) else r)]
        check("completion: the fields of a struct that no function uses yet", "wide" in L, L[:20])
        t = FILES[J].replace("{ return", "{ tw; return"); show(J, t)
        r = ask("completion", J, "{ tw", 4, text=t); L = [i["label"] for i in (r["items"] if isinstance(r, dict) else r)]
        check("completion: a function from there", any(x.startswith("twice") for x in L), L[:20])
        t = FILES[J].replace("p.y", "p.z"); show(J, t)
        e = errors(J, lambda d: d); check("a real error is still one", e and "'z'" in e[0], e)
        show(J); e = errors(J, lambda d: not d); check("and goes away", e == [], e)
        r = ask("references", J, "Point", context={"includeDeclaration": True}); check("references: the whole program", len(r) == 3 and len({x["uri"] for x in r}) == 3, r)
        r = ask("rename", J, "twice", newName="double"); check("rename: the whole program", len((r or {}).get("changes", {})) == 2, r)

        show(M)
        e = errors(M); check("main.gw next to it", e == [], e)
        show(M, FILES[M].replace('import "../../lib/driver"\n', ""))          # not saved
        e = errors(J, lambda d: d); check("without the import in main.gw (unsaved) the names are gone, as for gawinc", e and any("Text" in x for x in e), e)
        show(M); e = errors(J, lambda d: not d); check("with it they are back", e == [], e)
        show("app/src/loop.gw", FILES["app/src/loop.gw"] + 'func broken() { x := "abc\n }\n')
        e = errors("app/src/loop.gw", lambda d: d); check("a string without an end: the error is in that file", bool(e), e)
        e = [x["message"] for n in c.notes if n.get("method") == "textDocument/publishDiagnostics" and n["params"]["uri"] == U(J) for x in n["params"]["diagnostics"]]; check("  and the others keep their names", not any("Text" in x or "Point" in x for x in e or []), e)
        show("app/src/loop.gw"); e = errors("app/src/loop.gw", lambda d: not d); check("  repaired", e == [], e)

        for f in ("tool/parts/a.gw", "tool/parts/b.gw", "tool/parts/c.gw"):
            show(f); e = errors(f); check("a program without a package, " + f, e == [], e)
        NM, NT, NS = "names/main.gw", "names/till.gw", "names/stock.gw"
        for f in (NM, NT, NS):
            show(f); e = errors(f); check("a module with several names, " + f, e == [], e)
        r = ask("definition", NM, "acme::shop::pay", 12); check("definition through another name", "till.gw" in str(r), r)
        r = ask("definition", NT, "hidden"); check("definition: what a file under another name keeps private", "stock.gw" in str(r), r)
        for q in ("store", "shop", "acme::shop"):
            t = FILES[NM].replace("{ println", "{ " + q + "::; println"); show(NM, t)
            r = ask("completion", NM, "{ " + q + "::", 4 + len(q), text=t); L = [i["label"] for i in (r["items"] if isinstance(r, dict) else r)]
            check("completion after " + q + "::", any(x.startswith("pay") for x in L) and any(x.startswith("count") for x in L), L[:20])
        show(NM); errors(NM, lambda d: not d)
        for q in ("acme::shop", "store"):
            r = ask("hover", NT, q, len(q) - 1); check("hover on " + q + " in the module line", "module " + q + "\n" in r["contents"]["value"] and "stock.gw" in str(r), r)
        r = ask("references", NM, "pay()", context={"includeDeclaration": True}); check("references through all names", len(r) == 3, r)
        show(NT, FILES[NT].replace(", store", "")); e = errors(NT, lambda d: d); check("a name less: two modules again", bool(e), e)
        show(NT, FILES[NT].replace("shop, store", "shop,\n store")); e = errors(NT, lambda d: not d); check("the names may go over two lines", e == [], e)
        MW, MB, MM = "multi/win.gw", "multi/web.gw", "multi/main.gw"
        def target(f, word):                                   # the target that hover on the marker names
            r = ask("hover", f, word); return (r or {}).get("contents", {}).get("value", "")
        show(MM); show(MW); show(MB)
        e = errors(MB); check("//@wasm32: `import browser` is right", e == [], e)
        e = errors(MW, lambda d: d); check("//@win64: the code for Windows is looked at", e and all("PeekNamedPipe_missing" in x for x in e), e)
        good = FILES[MW].replace("os::PeekNamedPipe_missing()", "println(1)"); show(MW, good)
        e = errors(MW, lambda d: not d); check("  and is right without the mistake", e == [], e)
        r = ask("hover", MW, "show", text=good); check("  hover there", "func show" in str(r), r)
        r = ask("definition", MW, "help()", text=good); check("  definition in a file without a target", "helper.gw" in str(r), r)
        t = target(MW, "@win64"); check("hover on the target", "windows-x64" in t and "UTF-16" in t and "64 bits" in t, t)
        t = target(MB, "@wasm32"); check("hover on another one", "browser-wasm32" in t and "32 bits" in t, t)
        r = ask("references", "multi/helper.gw", "help()", context={"includeDeclaration": True}) if show("multi/helper.gw") is None else None
        check("references reach the file of another system", len(r or []) == 2, r)
        BAD = 'func main() { const if __MYOS == "%s" { const if __ARCH == "%s" { right_target() } } }\n'
        for name, osn, arch in (("win64", "Windows", "x86_64"), ("win32", "Windows", "x86"), ("win-arm64", "Windows", "aarch64"), ("win-arm32", "Windows", "arm"), ("linux64", "Linux", "x86_64"), ("linux32", "Linux", "x86"),
                                ("linux-arm64", "Linux", "aarch64"), ("linux-arm32", "Linux", "arm"), ("wasm32", "Browser", "wasm32"), ("none-x64", "None", "x86_64"), ("windows-arm64", "Windows", "aarch64")):
            f = "alone/t.gw"; FILES[f] = f"//@{name}\n" + BAD % (osn, arch); show(f)
            e = errors(f, lambda d: d and "right_target" in str(d)); check("//@" + name, bool(e), e)
            show(f, FILES[f].replace("right_target()", "")); e = errors(f, lambda d: not d); check("  without the mistake", e == [], e)
        f = "alone/t.gw"
        FILES[f] = "/* about */\n\nmodule t   //@win64\nimport core::vector\n" + BAD % ("Windows", "x86_64"); show(f); e = errors(f, lambda d: d); check("behind `module`", bool(e), e)
        FILES[f] = BAD % ("Windows", "x86_64") + "//@win64\n"; show(f); e = errors(f, lambda d: not d); check("below the first declaration it is a comment", e == [], e)
        def warnings():
            d = c.wait_diagnostics(U(f), lambda d: d, timeout=20); return [x["message"] for x in d or []]
        FILES[f] = "//@win46\nfunc main() { }\n"; show(f); e = warnings(); check("a target that does not exist", len(e) == 1 and "'@win46'" in e[0] and "@win64 @win32" in e[0], e)
        FILES[f] = "//@win64\n//@linux64\nfunc main() { }\n"; show(f); e = warnings(); check("two targets", len(e) == 1 and "windows-x64" in e[0], e)
        FILES[f] = "//@author Ben\n//@param x\n//@GRT-GW\nfunc main() { }\n"; show(f); e = errors(f, lambda d: not d); check("other @words are left alone", e == [], e)
        FILES[f] = "//@\nfunc main() { }\n"; show(f)
        r = ask("completion", f, "//@", 3); L = [i["label"] for i in r["items"]]; check("completion after //@", L[:3] == ["@win64", "@win32", "@win-arm64"] and "@wasm32" in L and r["items"][0]["textEdit"]["range"]["start"]["character"] == 2, L)
        f = "alone/th.gw"; FILES[f] = "import thread\nmut hits: i32\natomic mut n: i32\nfunc work(k: i32) { hits += k; n += 1 }\nfunc main() { t := thread::start(work, 1) else { return }; t.join(); m := thread::Mutex[i32]::new(1); g := m.lock(); println(g.value(), n.swap(2)) }\n"; show(f)
        e = errors(f, lambda d: d); check("threads: a global that is not protected", e == ["the global 'hits' can change while the thread 'work' uses it"], e)
        r = ask("hover", f, "swap"); check("threads: hover on a method of an atomic", "old one" in str(r), r)
        r = ask("definition", f, "thread::start", 9); check("threads: definition in std/thread", "Thread.gw" in str(r), r)
        f = "alone/old.gw"; FILES[f] = "func main() { mut v: core::vector::Vector[i32]; v.push_back(1)\n s := v.as_slice(); v.push_back(2)\n println(s[0]) }\n"; show(f)
        e = errors(f); check("a view that got old", len(e) == 1 and "'s' looks into 'v'" in e[0], e)
        show("alone/x.gw")
        e = errors("alone/x.gw"); check("a file that no program uses is looked at alone", e and "Point" in e[0], e)
        show("app2/other.gw"); e = errors("app2/other.gw"); check("a folder whose name starts like another", e == [], e)
        bye(c)

        # Gawin's own programs: what builds has no errors in the editor, in every file, all of them open
        c = server(ROOT)
        U = lambda f: T.uri(f)
        for name in ("gawinls/gw", "gawinc/gw", "gwpm/gw"):
            files = sorted(glob.glob(os.path.join(ROOT, name, "src", "*.gw")))
            begin = time.time()
            wrong = []
            for f in files: c.notify("textDocument/didOpen", {"textDocument": {"uri": U(f), "languageId": "gawin", "version": 1, "text": open(f).read()}})
            for f in files:
                e = errors(f)
                if e != []: wrong.append((os.path.basename(f), None if e is None else e[:2]))
            check(f"{name}: {len(files)} files, no errors ({time.time() - begin:.1f} s)", not wrong, wrong)
        bye(c)
    finally:
        c.p.kill()
        shutil.rmtree(ws, ignore_errors=True)
    print("all gawinls program tests passed" if not bad else f"{len(bad)} failed: {bad}")
    return 1 if bad else 0

if __name__ == "__main__": sys.exit(main())
