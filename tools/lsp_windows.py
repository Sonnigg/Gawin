#!/usr/bin/env python3
"""Run the Windows build of gawinls (x64) in the emulator behind the ordinary test scripts, which know nothing about it:

    tools/lsp_windows.py gawinls.exe        (as --server of test_lsp.py, test_lsp_modules.py, test_lsp_std.py)

The host's / is drive D: for the server. File URIs in the messages are rewritten on the way: file:///tmp/a.gw is
file:///d%3A/tmp/a.gw there (the way VS Code writes them) and comes back as file:///tmp/a.gw."""
import os, re, subprocess, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))
env = dict(os.environ, GW_EMU_STDIN="1", GW_EMU_SECONDS="100000", GW_EMU_DRIVE="D:")
for k in ("GAWIN_STD", "GAWIN_HOME"):
    if k in env: env[k] = "D:" + os.path.abspath(env[k]).replace("/", "\\")
p = subprocess.Popen([sys.executable, os.path.join(HERE, "pe_emurun.py")] + sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

def pump(src, dst, change):
    while True:
        n = None
        while True:
            h = src.readline()
            if not h: dst.close(); return
            h = h.strip()
            if not h: break
            if h.lower().startswith(b"content-length:"): n = int(h.split(b":")[1])
        body = change(src.read(n))
        try: dst.write(b"Content-Length: %d\r\n\r\n" % len(body) + body); dst.flush()
        except OSError: return

threading.Thread(target=pump, args=(sys.stdin.buffer, p.stdin, lambda b: b.replace(b"file:///", b"file:///d%3A/")), daemon=True).start()
out = threading.Thread(target=pump, args=(p.stdout, sys.stdout.buffer, lambda b: re.sub(rb"file:///d%3A/", b"file:///", b)), daemon=True)
out.start()
rc = p.wait()
out.join(5)
os._exit(rc)
