#!/usr/bin/env python3
"""Robustness test for gawinls: feeds it truncated and mangled versions of every .gw file in the repository (what an
editor sends while you type) and fires hover / completion / definition / signature help / symbols / formatting /
semantic tokens / inlay hints / code actions at random positions. Fails if the server crashes, hangs or answers
with an internal error.

usage: tools/fuzz_lsp.py [--server gawinls/gawinls] [--seed N] [--rounds N]
"""
import argparse, glob, json, os, random, subprocess, sys, time, threading, queue

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.path.join(ROOT, "gawinls", "gawinls"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rounds", type=int, default=6)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    p = subprocess.Popen([a.server], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.path.join(os.environ.get("TMPDIR", "/tmp"), "gawinls-fuzz.stderr"), "w"), env=dict(os.environ, GAWIN_STD=os.path.join(ROOT, "std")))
    q = queue.Queue()
    def reader():
        while True:
            h = {}
            while True:
                l = p.stdout.readline()
                if not l: q.put(None); return
                l = l.decode().strip()
                if not l: break
                k, v = l.split(":", 1); h[k.lower()] = v
            q.put(json.loads(p.stdout.read(int(h["content-length"]))))
    threading.Thread(target=reader, daemon=True).start()
    def send(o):
        d = json.dumps(o).encode(); p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(d) + d); p.stdin.flush()
    nid = [0]
    last = [""]
    worst = [0.0, ""]
    def request(m, params):
        nid[0] += 1; rid = nid[0]; t = time.time()
        send({"jsonrpc": "2.0", "id": rid, "method": m, "params": params})
        while True:
            try: r = q.get(timeout=30)
            except queue.Empty: print("HANG on", m, params); sys.exit(1)
            if r is None:
                print("CRASH on", m, json.dumps(params)[:300])
                print("last text:", json.dumps(last[0])[:2000])
                print(open(os.path.join(os.environ.get("TMPDIR", "/tmp"), "gawinls-fuzz.stderr")).read()[-3000:])
                sys.exit(1)
            if r.get("id") == rid:
                dt = time.time() - t
                if dt > worst[0]: worst[0] = dt; worst[1] = m
                if "error" in r and r["error"]["code"] == -32603: print("INTERNAL ERROR", m, r["error"]); sys.exit(1)
                return r
    request("initialize", {"capabilities": {"textDocument": {"completion": {"completionItem": {"snippetSupport": True}}}}, "rootUri": "file://" + ROOT})
    send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    files = sorted(glob.glob(os.path.join(ROOT, "**", "*.gw"), recursive=True))
    files = [f for f in files if "/node_modules/" not in f]
    n = 0
    for f in files:
        src = open(f, encoding="utf-8", errors="replace").read()
        u = "file://" + f
        send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {"uri": u, "languageId": "gawin", "version": 1, "text": src}}})
        for r in range(a.rounds):
            kind = rnd.randrange(4)
            if kind == 0: text = src[:rnd.randrange(len(src) + 1)]
            elif kind == 1:
                i = rnd.randrange(len(src) + 1); text = src[:i] + rnd.choice([".", "::", "(", "{", "}", "\"", "'", "/*", "x.", "import ", "func ", "match ", "#", ")"]) + src[i:]
            elif kind == 2:
                i = rnd.randrange(len(src) + 1); j = min(len(src), i + rnd.randrange(40)); text = src[:i] + src[j:]
            else: text = src
            last[0] = text
            send({"jsonrpc": "2.0", "method": "textDocument/didChange", "params": {"textDocument": {"uri": u, "version": r + 2}, "contentChanges": [{"text": text}]}})
            lines = text.split("\n")
            for _ in range(4):
                ln = rnd.randrange(len(lines)); ch = rnd.randrange(len(lines[ln]) + 2)
                pos = {"line": ln, "character": ch}
                m = rnd.choice(["textDocument/hover", "textDocument/completion", "textDocument/definition", "textDocument/signatureHelp",
                                "textDocument/documentHighlight", "textDocument/typeDefinition", "textDocument/prepareRename"])
                request(m, {"textDocument": {"uri": u}, "position": pos})
                n += 1
            for m in ["textDocument/documentSymbol", "textDocument/foldingRange", "textDocument/semanticTokens/full"]:
                request(m, {"textDocument": {"uri": u}}); n += 1
            request("textDocument/formatting", {"textDocument": {"uri": u}, "options": {"tabSize": 4, "insertSpaces": True}})
            request("textDocument/inlayHint", {"textDocument": {"uri": u}, "range": {"start": {"line": 0, "character": 0}, "end": {"line": len(lines), "character": 0}}})
            request("textDocument/codeAction", {"textDocument": {"uri": u}, "range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}}, "context": {"diagnostics": []}})
            n += 3
        send({"jsonrpc": "2.0", "method": "textDocument/didClose", "params": {"textDocument": {"uri": u}}})
    request("shutdown", None)
    send({"jsonrpc": "2.0", "method": "exit"})
    p.wait(timeout=10)
    print(f"{len(files)} files, {n} requests, no crash; slowest answer {worst[0] * 1000:.0f} ms ({worst[1]})")

if __name__ == "__main__":
    main()
