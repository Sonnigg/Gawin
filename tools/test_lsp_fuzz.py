#!/usr/bin/env python3
"""Types nonsense into gawinls: random deletions, copies, cuts and stray characters in real files, with requests in between.
The server must answer every request and never end. Also watches its memory.

usage: tools/test_lsp_fuzz.py [--server path] [--seed N] [--edits N] [--std] [file.gw ...]
"""
import argparse, glob, os, random, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lsp as T
ROOT = T.ROOT
STRAY = ["{", "}", "(", ")", "[", "]", "\"", "'", "$(", "::", ".", "..", "=>", "->", ":", ":=", "=", "&", "*mut ", "!!", "?", ",", ";", "#", "//", "/*", "*/", "@", "\\", "é", "😀", "\x00", "\t",
         " func ", " for ", " if ", " else ", " match ", " then ", " struct ", " variant ", " enum ", " type ", " const ", " mut ", " unsafe ", " return ", " default ", " none ", " import ", " module ", " static ", " as ", " in ", "0x", "1e", "99999999999999999999", "type T", "const for i := 0; ", "const if "]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.path.join(ROOT, "gawinls", "gawinls"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--edits", type=int, default=40, help="edits per file")
    ap.add_argument("--std", action="store_true")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    files = a.files or ([f for f in glob.glob(os.path.join(ROOT, "std", "**", "*.gw"), recursive=True) if "win32" not in f and "Tables" not in f] if a.std else glob.glob(os.path.join(ROOT, "tests", "run", "*.gw")) + glob.glob(os.path.join(ROOT, "examples", "*.gw")) + glob.glob(os.path.join(ROOT, "tests", "fail", "*.gw")))
    rnd = random.Random(a.seed); rnd.shuffle(files)
    env = dict(os.environ, GAWIN_STD=os.path.join(ROOT, "std"))
    c = None; crashes = 0; edits = 0; peak = 0; hung = 0
    def start():
        c = T.Client([os.path.abspath(a.server)], env)
        c.request("initialize", {"processId": 1, "rootUri": T.uri("/nonexistent"), "capabilities": {"textDocument": {"completion": {"completionItem": {"snippetSupport": True}}, "hover": {"contentFormat": ["markdown"]}}}, "initializationOptions": {"gawin": {"target": "linux-x64"}}})
        c.notify("initialized", {}); return c
    for f in files:
        base = open(f, encoding="utf-8", newline="").read(); text = base; u = T.uri(f)
        c = c or start(); v = 1
        c.notify("textDocument/didOpen", {"textDocument": {"uri": u, "languageId": "gawin", "version": 1, "text": text}})
        for k in range(a.edits):
            if rnd.random() < 0.25: new = base
            else:
                i = rnd.randrange(len(text) + 1); r = rnd.random()
                if r < 0.25: j = min(len(text), i + rnd.choice([1, 2, 5, 20, 80, 400])); new = text[:i] + text[j:]
                elif r < 0.6: new = text[:i] + rnd.choice(STRAY) + text[i:]
                elif r < 0.75: j = min(len(text), i + rnd.choice([3, 20, 100])); q = rnd.randrange(len(text) + 1); new = text[:q] + text[i:j] + text[q:]
                elif r < 0.85: new = text[:i]
                else:
                    ws = [m.span() for m in re.finditer(r"\w+", text)]
                    if len(ws) < 2: new = base
                    else: x, y = rnd.choice(ws), rnd.choice(ws); new = text[:x[0]] + text[y[0]:y[1]] + text[x[1]:]
            # as an incremental change: the part between the common start and end
            p = 0
            while p < min(len(text), len(new)) and text[p] == new[p]: p += 1
            q = 0
            while q < min(len(text), len(new)) - p and text[-1 - q] == new[-1 - q]: q += 1
            def at(t, i): s = t.rfind("\n", 0, i) + 1; return {"line": t.count("\n", 0, i), "character": len(t[s:i].encode("utf-16-le")) // 2}
            v += 1; edits += 1
            c.notify("textDocument/didChange", {"textDocument": {"uri": u, "version": v}, "contentChanges": [{"range": {"start": at(text, p), "end": at(text, len(text) - q)}, "text": new[p:len(new) - q]}]})
            text = new
            try:
                i = min(len(text), max(0, p + rnd.randrange(-20, 21)))
                for m in rnd.sample(["hover", "definition", "completion", "signatureHelp", "documentSymbol", "semanticTokens/full", "foldingRange", "inlayHint", "documentHighlight", "formatting"], 3):
                    c.request("textDocument/" + m, {"textDocument": {"uri": u}, "position": at(text, i), "range": {"start": {"line": 0, "character": 0}, "end": {"line": 9999, "character": 0}}, "options": {"tabSize": 4, "insertSpaces": True}}, timeout=30)
            except (RuntimeError, BrokenPipeError, TimeoutError, T.queue.Empty) as e:
                dead = c.p.poll() is not None or isinstance(e, (RuntimeError, BrokenPipeError))
                crashes += dead; hung += not dead
                name = f"/tmp/lsfuzz-{a.seed}-{crashes + hung}.gw"; open(name, "w", encoding="utf-8", newline="").write(text)
                c.p.kill(); why = b"" if "GWLS_ERR" in os.environ else c.p.stderr.read()
                print(("CRASH" if dead else "HANG"), os.path.relpath(f, ROOT), m, "->", name, why[-300:].decode(errors="replace").strip(), flush=True)
                c = None; break
        if c:
            c.notify("textDocument/didClose", {"textDocument": {"uri": u}})
            peak = max(peak, int(re.search(r"VmRSS:\s+(\d+)", open(f"/proc/{c.p.pid}/status").read()).group(1)) // 1024)
    if c: c.p.kill()
    print(f"{edits} edits in {len(files)} files: {crashes} crashes, {hung} hangs, at most {peak} MB")
    if peak > 600: print("FAIL: too much memory: closed files have to be forgotten")
    sys.exit(1 if crashes + hung or peak > 600 else 0)
main()
