#!/usr/bin/env python3
"""End-to-end tests for gawinls, the Gawin language server.

Starts the server, talks the Language Server Protocol to it over stdio exactly like an editor does, and checks every
feature on the package in gawinls/tests/workspace: diagnostics (and their updates while typing), hover, go to
definition / type definition, references, highlights, rename, completion (members, module paths, scope, imports),
signature help, document / workspace symbols, folding, formatting, semantic tokens, inlay hints, code actions,
UTF-16 positions, and shutdown.

usage: tools/test_lsp.py [--server gawinls/gawinls]
"""
import argparse, json, os, queue, shutil, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
failures = []

def check(name, cond, detail=""):
    print(("ok     " if cond else "FAIL   ") + name, flush=True)
    if not cond:
        failures.append(name)
        print("       " + str(detail)[:1500].replace("\n", "\n       "))

def uri(path):
    return "file://" + os.path.abspath(path).replace(os.sep, "/")

SLOW = float(os.environ.get("GWLS_SLOW", "1"))          # for a server in an emulator (tools/lsp_windows.py)

def uri_path(u):
    import urllib.parse
    return urllib.parse.unquote(u[7:])

class Client:
    def __init__(self, cmd, env):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=(open(os.environ["GWLS_ERR"], "wb") if "GWLS_ERR" in os.environ else subprocess.PIPE), env=env)
        self.next_id = 1
        self.msgs = queue.Queue()
        self.notes = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        f = self.p.stdout
        while True:
            headers = {}
            while True:
                line = f.readline()
                if not line: self.msgs.put(None); return
                line = line.decode().strip()
                if not line: break
                k, v = line.split(":", 1); headers[k.lower()] = v.strip()
            body = f.read(int(headers["content-length"]))
            self.msgs.put(json.loads(body))

    def send(self, obj):
        data = json.dumps(obj).encode()
        self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data); self.p.stdin.flush()

    def notify(self, method, params):
        self.send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method, params, timeout=20):
        rid = self.next_id; self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.time() + timeout * SLOW
        while time.time() < end:
            m = self.msgs.get(timeout=max(0.01, end - time.time()))
            if m is None: raise RuntimeError("server exited")
            if m.get("id") == rid and "method" not in m: return m
            self.notes.append(m)
        raise TimeoutError(method)

    def wait_diagnostics(self, u, pred=lambda d: True, timeout=10):
        end = time.time() + timeout * SLOW
        for n in list(self.notes):
            if n.get("method") == "textDocument/publishDiagnostics" and n["params"]["uri"] == u and pred(n["params"]["diagnostics"]):
                self.notes.remove(n); return n["params"]["diagnostics"]
        while time.time() < end:
            try: m = self.msgs.get(timeout=max(0.01, end - time.time()))
            except queue.Empty: break
            if m is None: raise RuntimeError("server exited")
            if m.get("method") == "textDocument/publishDiagnostics" and m["params"]["uri"] == u and pred(m["params"]["diagnostics"]):
                return m["params"]["diagnostics"]
            self.notes.append(m)
        return None

def pos_of(text, needle, offset=0, nth=0):
    """(line, utf16 column) of `needle` (+offset characters) in text"""
    idx = -1
    for _ in range(nth + 1):
        idx = text.index(needle, idx + 1)
    idx += offset
    line = text.count("\n", 0, idx)
    col_text = text[text.rfind("\n", 0, idx) + 1:idx]
    return {"line": line, "character": len(col_text.encode("utf-16-le")) // 2}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.path.join(ROOT, "gawinls", "gawinls"))
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="gwlstest")
    ws = os.path.join(tmp, "workspace")
    shutil.copytree(os.path.join(ROOT, "gawinls", "tests", "workspace"), ws)
    main_path, geom_path = os.path.join(ws, "src", "main.gw"), os.path.join(ws, "src", "geom.gw")
    main_text, geom_text = open(main_path).read(), open(geom_path).read()
    env = dict(os.environ, GAWIN_STD=os.environ.get("GAWIN_STD") or os.path.join(ROOT, "std"))
    c = Client([os.path.abspath(a.server)], env)
    mu, gu = uri(main_path), uri(geom_path)
    try:
        r = c.request("initialize", {"processId": os.getpid(), "rootUri": uri(ws), "capabilities": {
            "textDocument": {"completion": {"completionItem": {"snippetSupport": True}}, "hover": {"contentFormat": ["markdown", "plaintext"]},
                             "documentSymbol": {"hierarchicalDocumentSymbolSupport": True}},
            "general": {"positionEncodings": ["utf-16"]}}, "initializationOptions": {"gawin": {"target": "linux-x64"}}})
        caps = r["result"]["capabilities"]
        check("initialize reports capabilities", caps.get("hoverProvider") and caps.get("renameProvider") and "semanticTokensProvider" in caps, r)
        check("utf-16 positions negotiated", caps.get("positionEncoding") == "utf-16", caps.get("positionEncoding"))
        c.notify("initialized", {})
        c.notify("textDocument/didOpen", {"textDocument": {"uri": mu, "languageId": "gawin", "version": 1, "text": main_text}})
        d = c.wait_diagnostics(mu)
        check("clean file publishes no diagnostics", d == [], d)

        def td(u): return {"uri": u}
        def req(method, u, text, needle, offset=0, nth=0, **extra):
            p = {"textDocument": td(u), "position": pos_of(text, needle, offset, nth)}; p.update(extra)
            return c.request(method, p).get("result")

        h = req("textDocument/hover", mu, main_text, "add(1", 1)
        v = h["contents"]["value"] if h else ""
        check("hover: function signature", "func add(a: i32, b: i32) -> i32" in v, v)
        check("hover: doc comment", "Adds two numbers." in v, v)
        h = req("textDocument/hover", mu, main_text, "total :=", 1)
        check("hover: inferred local type", h and "total: i32" in h["contents"]["value"], h)
        h = req("textDocument/hover", mu, main_text, "p.x", 2)
        v = h["contents"]["value"] if h else ""
        check("hover: field type and trailing comment", "x: i32" in v and "horizontal position" in v, v)
        h = req("textDocument/hover", mu, main_text, "manhattan", 2)
        v = h["contents"]["value"] if h else ""
        check("hover: method with receiver block", "for p: Point =>" in v and "func manhattan() -> i32" in v and "taxicab" in v, v)
        h = req("textDocument/hover", mu, main_text, "geom::origin", 1)
        check("hover: module", h and "module geom" in h["contents"]["value"], h)
        h = req("textDocument/hover", mu, main_text, "println", 2)
        check("hover: builtin", h and "println" in h["contents"]["value"], h)
        h = req("textDocument/hover", mu, main_text, ".north", 2)
        check("hover: enum member", h and "Dir::north" in h["contents"]["value"], h)

        loc = req("textDocument/definition", mu, main_text, "origin()", 1)
        check("definition: across files", loc and loc["uri"] == gu and loc["range"]["start"] == pos_of(geom_text, "origin"), loc)
        loc = req("textDocument/definition", mu, main_text, "count + p", 1)
        check("definition: local", loc and loc["range"]["start"] == pos_of(main_text, "count :="), loc)
        loc = req("textDocument/definition", mu, main_text, "geom::origin", 1)
        loc = loc[0] if isinstance(loc, list) else loc
        check("definition: module name opens the module file", loc and loc["uri"] == gu, loc)
        loc = req("textDocument/typeDefinition", mu, main_text, "p :=", 0)
        check("type definition: Point", loc and loc["uri"] == gu and loc["range"]["start"] == pos_of(geom_text, "Point {"), loc)

        refs = req("textDocument/references", mu, main_text, "count", 1, context={"includeDeclaration": True})
        check("references: local (declaration + 2 uses)", refs is not None and len(refs) == 3, refs)
        refs = req("textDocument/references", gu, geom_text, "origin", 1, context={"includeDeclaration": True}) if False else None
        c.notify("textDocument/didOpen", {"textDocument": {"uri": gu, "languageId": "gawin", "version": 1, "text": geom_text}})
        refs = req("textDocument/references", gu, geom_text, "origin", 1, context={"includeDeclaration": True})
        check("references: function used from another file", refs and any(x["uri"] == mu for x in refs) and any(x["uri"] == gu for x in refs), refs)
        hl = req("textDocument/documentHighlight", mu, main_text, "total", 1)
        check("document highlight", hl and len(hl) == 2, hl)

        pr = req("textDocument/prepareRename", mu, main_text, "add(1", 1)
        check("prepare rename", pr and pr.get("placeholder") == "add", pr)
        pr = c.request("textDocument/prepareRename", {"textDocument": td(mu), "position": pos_of(main_text, "println", 2)})
        check("prepare rename refuses builtins / std", "error" in pr or pr.get("result") is None, pr)
        ed = req("textDocument/rename", mu, main_text, "add(1", 1, newName="sum")
        ch = ed["changes"].get(mu, []) if ed else []
        check("rename: declaration and call", len(ch) == 2 and all(e["newText"] == "sum" for e in ch), ed)
        ed = req("textDocument/rename", gu, geom_text, "x: i32", 0, newName="left")
        allc = sum(len(v) for v in (ed or {}).get("changes", {}).values())
        check("rename: field across files (decl, 2 uses in geom, 1 in main)", allc == 4 and mu in ed["changes"], ed)
        bad = c.request("textDocument/rename", {"textDocument": td(mu), "position": pos_of(main_text, "add(1", 1), "newName": "for"})
        check("rename rejects keywords", "error" in bad, bad)

        # completion needs the text as typed: change the document, then ask
        def edit(u, text, version):
            c.notify("textDocument/didChange", {"textDocument": {"uri": u, "version": version}, "contentChanges": [{"text": text}]})
        def labels(res):
            items = res["items"] if isinstance(res, dict) else (res or [])
            return [i["label"] for i in items]
        t2 = main_text.replace("    println(count + p.manhattan())", "    println(count + p.)")
        edit(mu, t2, 2)
        cm = c.request("textDocument/completion", {"textDocument": td(mu), "position": pos_of(t2, "p.)", 2)})["result"]
        L = labels(cm)
        check("completion: members after '.'", "x" in L and "y" in L and "manhattan" in L, L)
        t3 = main_text.replace("    d := geom::Dir::north", "    d := geom::")
        edit(mu, t3, 3)
        L = labels(c.request("textDocument/completion", {"textDocument": td(mu), "position": pos_of(t3, "geom::\n", 6)})["result"])
        check("completion: module members after '::'", "origin" in L and "Point" in L and "Dir" in L, L)
        t4 = main_text.replace("    d := geom::Dir::north", "    d := geom::Dir::")
        edit(mu, t4, 4)
        L = labels(c.request("textDocument/completion", {"textDocument": td(mu), "position": pos_of(t4, "Dir::\n", 5)})["result"])
        check("completion: enum members", "north" in L and "south" in L, L)
        t5 = main_text.replace("    mut count := 0", "    mut count := to")
        edit(mu, t5, 5)
        cm = c.request("textDocument/completion", {"textDocument": td(mu), "position": pos_of(t5, ":= to", 5)})["result"]
        L = labels(cm)
        check("completion: locals, functions, keywords, builtins", "total" in L and "add" in L and "match" in L and "println" in L and "i32" in L, L[:40])
        add_item = [i for i in cm["items"] if i["label"] == "add"]
        check("completion: function item has signature and snippet", add_item and "add(a: i32" in add_item[0].get("detail", "") and add_item[0].get("insertTextFormat") == 2, add_item)
        t6 = "import \n" + main_text
        edit(mu, t6, 6)
        L = labels(c.request("textDocument/completion", {"textDocument": td(mu), "position": {"line": 0, "character": 7}})["result"])
        check("completion: import names", "geom" in L and "os" in L, L[:30])
        t7 = main_text.replace('println("n")', 'println("n.")')
        edit(mu, t7, 7)
        L = labels(c.request("textDocument/completion", {"textDocument": td(mu), "position": pos_of(t7, 'n.")', 2)})["result"])
        check("completion: none inside strings", L == [], L)
        for v, line, want in ((71, 'println("a $(p.) b")', "manhattan"), (72, 'println("a $(ad) b")', "add")):
            t7 = main_text.replace("    println(count + p.manhattan())", "    " + line); edit(mu, t7, v)
            L = labels(c.request("textDocument/completion", {"textDocument": td(mu), "position": pos_of(t7, line, line.index("$(") + 4)})["result"])
            check("completion: code in a string, " + line, want in L, L[:30])

        t8 = main_text.replace("total := add(1, 2)", "total := add(1, )")
        edit(mu, t8, 8)
        sh = c.request("textDocument/signatureHelp", {"textDocument": td(mu), "position": pos_of(t8, "add(1, ", 7)})["result"]
        check("signature help: label and active parameter", sh and sh["signatures"][0]["label"] == "add(a: i32, b: i32) -> i32" and sh["activeParameter"] == 1, sh)
        t9 = main_text.replace("println(total + p.x)", "println(total + p.x, )")
        edit(mu, t9, 9)
        sh = c.request("textDocument/signatureHelp", {"textDocument": td(mu), "position": pos_of(t9, "p.x, ", 5)})["result"]
        check("signature help: builtin", sh and "println" in sh["signatures"][0]["label"], sh)

        t9b = "import vector\n" + main_text.replace("    mut count := 0", "    mut vv := core::vector::Vector[i32]::new( ) else { return }\n    mut count := 0")
        edit(mu, t9b, 91)
        sh = c.request("textDocument/signatureHelp", {"textDocument": td(mu), "position": pos_of(t9b, "::new(", 6)})["result"]
        check("signature help: static function of a generic type", sh and sh["signatures"][0]["label"].startswith("new(capacity: usize"), sh)
        t9c = main_text.replace("    d := geom::Dir::north", "    d := geom::Dir::north\n    s := geom::Shape::Rect(1, )")
        edit(mu, t9c, 92)
        sh = c.request("textDocument/signatureHelp", {"textDocument": td(mu), "position": pos_of(t9c, "Rect(1, ", 8)})["result"]
        check("signature help: variant case", sh and sh["signatures"][0]["label"] == "Shape::Rect(i32, i32)" and sh["activeParameter"] == 1, sh)

        # diagnostics follow the text while typing, and go away again
        t10 = main_text.replace("println(total + p.x)", "println(totl + p.x)")
        edit(mu, t10, 10)
        d = c.wait_diagnostics(mu, lambda ds: len(ds) > 0)
        check("diagnostics appear after an edit", d and "cannot find 'totl'" in d[0]["message"] and d[0]["range"]["start"] == pos_of(t10, "totl"), d)
        ac = c.request("textDocument/codeAction", {"textDocument": td(mu), "range": d[0]["range"], "context": {"diagnostics": d}})["result"] if d else []
        check("code action: did-you-mean fix", ac and any("Change to 'total'" in x["title"] for x in ac), ac)
        t10b = main_text.replace("p.manhattan()", "p.manhatan()")
        edit(mu, t10b, 101)
        d = c.wait_diagnostics(mu, lambda ds: len(ds) > 0)
        ac = c.request("textDocument/codeAction", {"textDocument": td(mu), "range": d[0]["range"], "context": {"diagnostics": d}})["result"] if d else []
        fix = [x for x in ac if "manhattan" in x["title"]]
        rng = fix[0]["edit"]["changes"][mu][0]["range"] if fix else None
        check("code action: method typo replaces the method name only", fix and rng["start"] == pos_of(t10b, "manhatan"), (d, ac))
        edit(mu, main_text, 11)
        d = c.wait_diagnostics(mu, lambda ds: ds == [])
        check("diagnostics clear after fixing", d == [], d)
        t12 = main_text.replace("    mut count := 0", "    unused := 3\n    mut count := 0")
        edit(mu, t12, 12)
        d = c.wait_diagnostics(mu, lambda ds: any("unused" in x["message"] for x in ds))
        ac = c.request("textDocument/codeAction", {"textDocument": td(mu), "range": d[0]["range"], "context": {"diagnostics": d}})["result"] if d else []
        check("warning + quick fix for an unused variable", d and d[0]["severity"] == 2 and ac and "underscore" in ac[0]["title"], (d, ac))
        t13 = main_text.replace("    mut count := 0", "    count := 0")
        edit(mu, t13, 13)
        d = c.wait_diagnostics(mu, lambda ds: any("immutable" in x["message"] for x in ds))
        ac = c.request("textDocument/codeAction", {"textDocument": td(mu), "range": d[0]["range"], "context": {"diagnostics": d}})["result"] if d else []
        check("quick fix: make a variable mutable", ac and any("mutable" in x["title"] for x in ac), (d, ac))
        edit(mu, main_text, 14)
        c.wait_diagnostics(mu, lambda ds: ds == [])

        syms = c.request("textDocument/documentSymbol", {"textDocument": td(gu)})["result"]
        names = [s["name"] for s in syms]
        point = [s for s in syms if s["name"] == "Point"]
        check("document symbols: outline", "Point" in names and "Dir" in names and "origin" in names and any(n.startswith("for p: Point") for n in names), names)
        check("document symbols: struct fields as children", point and [x["name"] for x in point[0].get("children", [])] == ["x", "y"], point)
        ws_syms = c.request("workspace/symbol", {"query": "orig"})["result"]
        check("workspace symbols", any(s["name"] == "origin" for s in ws_syms), ws_syms[:5])

        fr = c.request("textDocument/foldingRange", {"textDocument": td(mu)})["result"]
        check("folding ranges", fr and any(f["startLine"] == pos_of(main_text, "func main")["line"] for f in fr), fr)

        messy = "func main() {\n  x := 1   \nif x > 0 {\n        println(\"  keep   \")\n }\n\n\n\n}\n"
        c.notify("textDocument/didOpen", {"textDocument": {"uri": uri(os.path.join(ws, "src", "messy.gw")), "languageId": "gawin", "version": 1, "text": messy}})
        fm = c.request("textDocument/formatting", {"textDocument": td(uri(os.path.join(ws, "src", "messy.gw"))), "options": {"tabSize": 4, "insertSpaces": True}})["result"]
        want = "func main() {\n    x := 1\n    if x > 0 {\n        println(\"  keep   \")\n    }\n\n\n}\n"
        check("formatting", fm and fm[0]["newText"] == want, fm)

        st = c.request("textDocument/semanticTokens/full", {"textDocument": td(mu)})["result"]
        check("semantic tokens", st and len(st["data"]) % 5 == 0 and len(st["data"]) >= 5 * 10, st)
        ih = c.request("textDocument/inlayHint", {"textDocument": td(mu), "range": {"start": {"line": 0, "character": 0}, "end": {"line": 100, "character": 0}}})["result"]
        labels_ih = [h["label"] for h in ih]
        check("inlay hints: inferred types", ": i32" in labels_ih and ": Point" in labels_ih and ": Dir" in labels_ih, ih)

        # UTF-16: a line with characters outside the BMP before the identifier
        t15 = main_text.replace("    total := add(1, 2)", "    s := \"😀😀\"; total := add(1, 2)")
        edit(mu, t15, 15)
        h = c.request("textDocument/hover", {"textDocument": td(mu), "position": pos_of(t15, "total :=", 1)})["result"]
        check("utf-16 columns with emoji", h and "total: i32" in h["contents"]["value"], h)
        rng = h["range"]["start"] if h else None
        check("utf-16 range start", rng == pos_of(t15, "total :="), rng)
        edit(mu, main_text, 16)

        c.notify("textDocument/didClose", {"textDocument": td(gu)})
        r = c.request("shutdown", None)
        check("shutdown", "result" in r and r["result"] is None, r)
        c.notify("exit", None)
        try: rc = c.p.wait(timeout=5 * SLOW)
        except subprocess.TimeoutExpired: rc = None
        check("exit after shutdown returns 0", rc == 0, rc)
    finally:
        try: c.p.kill()
        except Exception: pass
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'all gawinls tests passed' if not failures else str(len(failures)) + ' gawinls test(s) failed'}")
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    main()
