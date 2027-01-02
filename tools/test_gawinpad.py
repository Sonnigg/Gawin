#!/usr/bin/env python3
"""Tests Gawin Pad with a real X display (Xvfb): uses it like a person would, and looks at the files that it writes.

usage: tools/test_gawinpad.py [--windows] [--shots folder]
needs Xvfb and python-xlib; --windows: the Windows build in Wine (as tools/test_gui.py --windows)
"""
import argparse, os, shutil, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("--windows", action="store_true"); ap.add_argument("--shots"); ap.add_argument("--inside", nargs=2); a = ap.parse_args()
bad = n = 0

class Pad:
    def __init__(self, prog, tmp, *args):
        from Xlib import X, XK, display
        self.X, self.XK = X, XK; self.d = display.Display(); self.root = self.d.screen().root; self.slow = 4 if a.windows else 1
        env = dict(os.environ); conf = os.path.join(tmp, "config"); cmd = [prog, *args]
        if a.windows:
            base = env["GAWIN_WINE_BASE"]; env = {k: env[k] for k in ("DISPLAY", "XAUTHORITY", "PATH") if k in env}
            env.update(HOME=base + "/home", WINEPREFIX=base + "/gui-x64", WINEDEBUG="-all", WINEARCH="win64", LANG="C.UTF-8", GAWIN_STD="Z:" + ROOT.replace("/", "\\") + "\\std")
            conf = "Z:" + conf.replace("/", "\\"); cmd = ["/usr/lib/wine/wine64", prog, *["Z:" + x.replace("/", "\\") for x in args]]
        env["GAWINPAD_CONFIG"] = conf
        self.p = subprocess.Popen(cmd, env=env, stdout=open(os.path.join(tmp, "out.txt"), "ab"), stderr=subprocess.STDOUT)
        t = time.time(); self.w = None
        while not self.w and time.time() - t < 60 and self.p.poll() is None:
            big = [c for c in self.root.query_tree().children if c.get_attributes().map_state == X.IsViewable and c.get_geometry().width > 400]; self.w = big[-1] if big else None; time.sleep(.1)
        if not self.w: print("no window:", open(os.path.join(tmp, "out.txt"), errors="replace").read()); sys.exit(1)
        time.sleep(.5 * self.slow); self.w.set_input_focus(X.RevertToParent, X.CurrentTime); self.d.sync(); g = self.w.translate_coords(self.root, 0, 0); self.ox, self.oy = -g.x, -g.y
        time.sleep(.2 * self.slow)
    def fake(self, *x, **kw):
        from Xlib.ext import xtest
        xtest.fake_input(self.d, *x, **kw); self.d.sync(); time.sleep(.012 * self.slow)
    def key(self, name):
        names = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L"}; ks = [self.code(names.get(k, k)) for k in name.split("+")]
        for k in ks: self.fake(self.X.KeyPress, k)
        for k in reversed(ks): self.fake(self.X.KeyRelease, k)
    def code(self, k): return self.d.keysym_to_keycode(self.XK.string_to_keysym(k))
    def type(self, s):
        names = {" ": "space", "\n": "Return", "{": "shift+bracketleft", "}": "shift+bracketright", "(": "shift+9", ")": "shift+0", ".": "period", ",": "comma", '"': "shift+apostrophe", "/": "slash", "=": "equal", ":": "shift+semicolon", "+": "shift+equal", "-": "minus", "_": "shift+minus", "[": "bracketleft", "]": "bracketright", "$": "shift+4", "!": "shift+1", "?": "shift+slash", "\\": "backslash", ">": "shift+period", "<": "shift+comma", "&": "shift+7", "*": "shift+8", ";": "semicolon", "'": "apostrophe"}
        for c in s: self.key(names.get(c) or ("shift+" + c if c.isupper() else c))
    def move(self, x, y): self.fake(self.X.MotionNotify, x=int(x) + self.ox, y=int(y) + self.oy)
    def click(self, x, y, button=1, times=1):
        self.move(x, y)
        for _ in range(times): self.fake(self.X.ButtonPress, button); self.fake(self.X.ButtonRelease, button)
        time.sleep(.15 * self.slow)
    def drag(self, x, y, x2, y2):
        self.move(x, y); self.fake(self.X.ButtonPress, 1)
        for i in range(1, 8): self.move(x + (x2 - x) * i / 7, y + (y2 - y) * i / 7)
        self.fake(self.X.ButtonRelease, 1)
    def wait(self, s=.25): time.sleep(s * self.slow)
    def shot(self, name):
        if a.shots: self.wait(.3); subprocess.run(["import", "-window", hex(self.w.id), os.path.join(a.shots, name + ".png")], stderr=subprocess.DEVNULL)
    def title(self):
        self.wait(); w = self.w.get_full_text_property(self.d.intern_atom("_NET_WM_NAME")) or self.w.get_wm_name(); return w
    def quit(self, wait=10):
        from Xlib import protocol
        self.w.send_event(protocol.event.ClientMessage(window=self.w, client_type=self.d.intern_atom("WM_PROTOCOLS"), data=(32, [self.d.intern_atom("WM_DELETE_WINDOW"), self.X.CurrentTime, 0, 0, 0]))); self.d.sync()
        try: return self.p.wait(wait)
        except subprocess.TimeoutExpired: return None

def check(name, got, want):
    global bad, n
    n += 1
    if got != want: bad += 1; print("FAIL  %s\n      wanted %r\n      got    %r" % (name, want, got))

def inside(prog, tmp):
    proj = os.path.join(tmp, "project"); os.makedirs(os.path.join(proj, "src", "deep")); os.makedirs(os.path.join(proj, ".git"))
    def put(name, s): open(os.path.join(proj, name), "wb").write(s if isinstance(s, bytes) else s.encode())
    def get(name):
        try: return open(os.path.join(proj, name), "rb").read().decode()
        except FileNotFoundError: return None
    put("main.gw", "import \"shop\"\n\n/* a comment\n   over lines */\nfunc main() {\n    println(\"hi $(1 + 2)\")          // text\n}\n"); put("src/shop.gw", "module shop\n"); put("win.txt", "one\r\ntwo\r\n")
    put("src/deep/old.gw", "a\n"); put("latin.txt", b"caf\xe9\n"); put("picture.bin", b"\0\1\2"); put("tabs.c", "int main() {\n\treturn 0;\n}\n")
    p = Pad(prog, tmp, proj)
    p.shot("01")
    return p, get, put, proj

if a.inside:
    from test_gawinpad_steps import run
    sys.exit(run(sys.modules[__name__], *a.inside))
tmp = tempfile.mkdtemp(prefix="gwpad")
try:
    exe = os.path.join(tmp, "pad" + (".exe" if a.windows else ""))
    subprocess.run([os.path.join(ROOT, "gawinc", "gawinc"), "build", "-O2", "--std", os.path.join(ROOT, "std"), "--target", "windows-x64" if a.windows else "linux-x64", "-o", exe, os.path.join(ROOT, "gawinpad", "gw", "src", "main.gw")], check=True, stdout=subprocess.DEVNULL)
    if a.windows: subprocess.run([os.path.join(ROOT, "gawinc", "gawinc"), "build", "-O2", "--std", os.path.join(ROOT, "std"), "--target", "windows-x64", "-o", os.path.join(tmp, "gwpm.exe"), os.path.join(ROOT, "gwpm", "gw", "src", "main.gw")], check=True, stdout=subprocess.DEVNULL)
    env = dict(os.environ); env["GAWIN_STD"] = os.path.join(ROOT, "std"); env["PATH"] = os.pathsep.join([os.path.join(ROOT, t) for t in ("gawinc", "gwpm")] + [env["PATH"]])
    if a.windows:
        env.setdefault("GAWIN_WINE_BASE", "/tmp/gawin-wine")
        if not os.path.isdir(env["GAWIN_WINE_BASE"] + "/gui-x64"): sys.exit("run tools/test_gui.py --windows first: it prepares Wine")
    if a.shots: a.shots = os.path.abspath(a.shots); os.makedirs(a.shots, exist_ok=True)
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1300x900x24", sys.executable, os.path.abspath(__file__), *(["--windows"] if a.windows else []), *(["--shots", a.shots] if a.shots else []), "--inside", exe, tmp]
    sys.exit(subprocess.run(cmd, env=env).returncode)
finally: shutil.rmtree(tmp, ignore_errors=True)
