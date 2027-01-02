#!/usr/bin/env python3
"""Tests std's gui and window with a real X display (Xvfb): clicks and types into tests/gui/widgets.gw and compares what it prints.

usage: tools/test_gui.py [--windows | --browser | --android [arm64|arm32|x64] | --macos [arm64|x64]] [--shots folder]
needs Xvfb and python-xlib; --windows: the Windows build in Wine; --browser: Chrome (playwright), also touch, pasting, files and http;
--android: the program of an APK, with a stand-in for its Java part (arm: with qemu-user);
--macos: with the emulator tools/macho_emurun.py and its stand-in for AppKit (slow)
"""
import argparse, os, shutil, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("--windows", action="store_true"); ap.add_argument("--browser", action="store_true"); ap.add_argument("--android", nargs="?", const="x64"); ap.add_argument("--macos", nargs="?", const="arm64"); ap.add_argument("--shots"); ap.add_argument("--inside", nargs=2)
a = ap.parse_args()

# (what the user does, what the program must print)
STEPS = [
    ("click:150,58 type:Ada", ["name 'A'", "name 'Ad'", "name 'Ada'"]),
    ("key:BackSpace", ["name 'Ad'"]),
    ("key:ctrl+z", ["name 'Ada'"]),
    ("key:ctrl+a key:ctrl+c key:End key:ctrl+v", ["name 'AdaAda'"]),
    ("key:Home key:shift+Right key:Delete", ["name 'daAda'"]),
    ("key:Return", ["submitted"]),
    ("click:450,58 click:450,115", ["combo 1"]),                  # opens, second line
    ("click:450,58 key:Escape", []),
    ("click:100,94", ["button"]),
    ("click:500,94", []),                                         # disabled
    ("click:220,94", ["check true"]),
    ("click:500,94", ["later"]),
    ("key:Tab key:Tab key:space", ["radio 1"]),                   # the keyboard goes on from the last button: A, B
    ("click:20,130", ["radio 0"]),
    ("drag:20,166,290,166", None, "slider 10"),
    ("click:445,166", ["int 2"]),
    ("click:100,228", ["list 1"]),
    ("key:Down key:End", ["list 2", "list 999"]),
    ("drag:290,292,290,150 click:100,206", ["list 0"]),           # the scroll bar
    ("click:500,210 key:ctrl+End key:Return key:x", ["code 'one/two/'", "code 'one/two/x'"]),
    ("key:Tab", ["code 'one/two/x    '"]),
    ("key:ctrl+a key:Delete key:ctrl+z", ["code ''", "code 'one/two/x    '"]),
    ("click:100,345", ["line 0"]),
    ("move:100,345 wheel:-9 click:100,360", ["line 7"]),
    ("click:32,24 click:40,56", ["menu 0"]),
    ("click:32,24 move:80,24 wait:100 click:80,82", ["edit 1"]),  # an open menu follows the mouse
    ("key:ctrl+o", ["ctrl+o"]),
    ("click:300,420 wait:100 click:100,94", []),                  # the dialog keeps the clicks away
    ("click:300,250", None, "yes"),
    ("size:700,620 wait:200 click:100,94", ["button"]),
    ("close:", ["closing"]),
    ("click:100,94", ["button"]),
    ("close:", ["closing", "memory fine"]),
]

def inside(prog, outfile):
    from Xlib import X, XK, display, protocol
    from Xlib.ext import xtest
    d = display.Display(); root = d.screen().root
    env = dict(os.environ)
    if a.windows:
        base = env["GAWIN_WINE_BASE"]
        env = {k: env[k] for k in ("DISPLAY", "XAUTHORITY", "PATH") if k in env}
        env.update(HOME=base + "/home", WINEPREFIX=base + "/gui-x64", WINEDEBUG="-all", WINEARCH="win64", LANG="C.UTF-8")
    p = subprocess.Popen(prog.split("\t"), env=env, stdout=open(outfile, "wb"), stderr=subprocess.STDOUT)
    def find():
        big = [c for c in root.query_tree().children if c.get_attributes().map_state == X.IsViewable and c.get_geometry().width > 170]
        return big[-1] if big else None
    t0 = time.time()
    while not find() and time.time() - t0 < 60 and p.poll() is None: time.sleep(.1)
    slow = 4 if a.windows else 1
    time.sleep(.5 * slow); w = find()
    if not w: print("no window:", open(outfile, errors="replace").read()); return 1
    w.set_input_focus(X.RevertToParent, X.CurrentTime); d.sync()
    t = w.translate_coords(root, 0, 0); ox, oy = -t.x, -t.y
    def fake(*args, **kw): xtest.fake_input(d, *args, **kw); d.sync(); time.sleep(.025 * slow)
    def key(name):
        ks = [d.keysym_to_keycode(XK.string_to_keysym({"ctrl": "Control_L", "shift": "Shift_L"}.get(k, k))) for k in name.split("+")]
        for k in ks: fake(X.KeyPress, k)
        for k in reversed(ks): fake(X.KeyRelease, k)
    def move(x, y): fake(X.MotionNotify, x=int(x) + ox, y=int(y) + oy)
    def act(s):
        c, _, v = s.partition(":")
        if c == "move": move(*v.split(","))
        elif c == "click": move(*v.split(",")); fake(X.ButtonPress, 1); fake(X.ButtonRelease, 1)
        elif c == "drag":
            x, y, x2, y2 = map(int, v.split(",")); move(x, y); fake(X.ButtonPress, 1)
            for i in range(1, 6): move(x + (x2 - x) * i / 5, y + (y2 - y) * i / 5)
            fake(X.ButtonRelease, 1)
        elif c == "type":
            for ch in v: key("shift+" + ch if ch.isupper() else ch)
        elif c == "key": key(v)
        elif c == "wheel":
            for i in range(abs(int(v))): fake(X.ButtonPress, 4 if int(v) > 0 else 5); fake(X.ButtonRelease, 4 if int(v) > 0 else 5)
        elif c == "wait": time.sleep(int(v) / 1000)
        elif c == "size": ww, h = map(int, v.split(",")); w.configure(width=ww, height=h); d.sync(); time.sleep(.2 * slow)
        elif c == "close":
            w.send_event(protocol.event.ClientMessage(window=w, client_type=d.intern_atom("WM_PROTOCOLS"), data=(32, [d.intern_atom("WM_DELETE_WINDOW"), X.CurrentTime, 0, 0, 0]))); d.sync(); time.sleep(.3 * slow)
    seen = 0; bad = 0
    for i, (do, want, *more) in enumerate(STEPS):
        time.sleep(.45)                                            # (clicks of two steps are no double click)
        for s in do.split(): act(s)
        time.sleep(.25 * slow)
        if a.shots and p.poll() is None: subprocess.run(["import", "-window", hex(w.id), os.path.join(a.shots, "%02d.png" % i)], stderr=subprocess.DEVNULL)
        got = open(outfile, encoding="utf-8", errors="replace").read().splitlines()
        got = [l for l in got if not l.startswith("wine:")]
        new, seen = got[seen:], len(got)
        ok = new == want if want is not None else bool(new) and new[-1] == more[0]
        if not ok: bad += 1; print("FAIL  %s\n      wanted %s\n      got    %s" % (do, want if want is not None else more, new))
    time.sleep(.5 * slow)
    if p.poll() is None:
        if not a.windows: print("FAIL  the program still runs"); bad += 1
        p.kill()
    print("%d of %d steps are right (%s)" % (len(STEPS) - bad, len(STEPS), "Windows, in Wine" if a.windows else "Linux"))
    return 1 if bad else 0

MORE = r'''import gui
import http
import window
func main() {
    mut ui := gui::open("More", 400, 400) else { println(err); return }
    ui.theme = gui::light()
    mut t: str = ""
    mut row: i32 = -1
    mut items: Vector[str]
    for i in 0..100 { items.push_back("item $(i)") }
    for ui.frame() {
        if ui.text_box(&t) { println("text '$(t)'") }                                       // y 12
        if ui.list(items.as_slice(), &row, 150) { println("row $(row)") }                    // y 50
        if ui.context_menu(["one", "two"]) == 1 { println("two") }
        if ui.button("Open") { p := gui::open_file("Open", "Text|*.txt"); if p { println(p, ": ", os::read_text(p) else err) } else { println("none") } }          // y 210
        if ui.button("Save") { p := gui::save_file("Save", "out.txt"); if p { os::write_text(p, "saved $(t)") else { println(err) } } }                             // y 246
        if ui.button("Ask") { println(gui::ask("Really?", "This & that") == window::Answer::no) }                                                                // y 282
        if ui.button("Get") { r := http::get("http://127.0.0.1:PORT/data") else { println(err); continue }; println(r.status, " ", r.text(), " ", r.header("x-kind") else "?") }   // y 318
        for f in ui.dropped() { println("dropped ", f) }
    }
}
'''

def browser():
    import functools, http.server, threading
    from playwright.sync_api import sync_playwright
    def build(src, out):
        f = out + ".gw"; open(f, "w", encoding="utf-8").write(src)
        subprocess.run([os.path.join(ROOT, "gawinc", "gawinc"), "build", "--std", os.path.join(ROOT, "std"), "--target", "browser-wasm32", "-o", out + ".html", f], check=True, stdout=subprocess.DEVNULL)
        return "file://" + out + ".html"
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self): self.send_response(200); self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Access-Control-Expose-Headers", "X-Kind"); self.send_header("X-Kind", "odd"); self.end_headers(); self.wfile.write("dä".encode())
        def log_message(self, *x): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    bad = n = 0
    with sync_playwright() as p:
        exe = next((x for x in ("/usr/bin/google-chrome", shutil.which("chromium") or "") if os.path.exists(x)), None)
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"])
        def start(url, **kw):
            c = b.new_context(**kw); pg = c.new_page(); pg.on("pageerror", lambda e: print("page error:", e)); pg.goto(url)
            pg.wait_for_selector("canvas"); pg.wait_for_timeout(500); return pg
        def lines(pg): return pg.evaluate("document.getElementById('output').textContent").splitlines()
        NAMES = {"ctrl": "Control", "shift": "Shift", "Right": "ArrowRight", "Down": "ArrowDown", "Return": "Enter", "BackSpace": "Backspace", "space": "Space"}
        def key(pg, k):
            pg.keyboard.press("+".join(NAMES.get(x, x) for x in k.split("+")))
            if k == "ctrl+v": pg.wait_for_timeout(500)          # where the browser gives no clipboard, the page's own text comes after 400 ms
        def step(pg, name, do, want, seen):
            nonlocal bad, n
            do(); pg.wait_for_timeout(200)
            got = lines(pg); new = got[seen:]; n += 1
            ok = new == want if isinstance(want, list) else bool(new) and new[-1] == want
            if not ok: bad += 1; print("FAIL  %s\n      wanted %s\n      got    %s" % (name, want, new))
            return len(got)
        def act(pg, s):
            c, _, v = s.partition(":")
            if c == "click": pg.mouse.click(*map(int, v.split(",")))
            elif c == "move": pg.mouse.move(*map(int, v.split(",")))
            elif c == "drag": x, y, x2, y2 = map(int, v.split(",")); pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x2, y2, steps=5); pg.mouse.up()
            elif c == "type": pg.keyboard.type(v)
            elif c == "key": key(pg, v)
            elif c == "wheel": [pg.mouse.wheel(0, -100 if int(v) > 0 else 100) for _ in range(abs(int(v)))]
            elif c == "wait": pg.wait_for_timeout(int(v))
            elif c == "size": w, h = map(int, v.split(",")); pg.set_viewport_size({"width": w, "height": h})
        pg = start(build(open(os.path.join(ROOT, "tests", "gui", "widgets.gw"), encoding="utf-8").read(), os.path.join(tmp, "w")), viewport={"width": 600, "height": 560}); seen = 0
        for i, (do, want, *more) in enumerate(STEPS):
            if "close:" in do: break
            pg.wait_for_timeout(460)
            seen = step(pg, do, lambda: [act(pg, s) for s in do.replace("100,360", "100,374").split()], want if want is not None else more[0], seen)
            if a.shots: pg.screenshot(path=os.path.join(a.shots, "b%02d.png" % i))
        # ---- what only a page has
        pg = start(build(MORE.replace("PORT", str(srv.server_port)), os.path.join(tmp, "m")), viewport={"width": 400, "height": 400}, has_touch=True, accept_downloads=True); seen = 0
        seen = step(pg, "accents and other scripts", lambda: (pg.mouse.click(100, 26), pg.keyboard.insert_text("日本é")), "text '日本é'", seen)
        seen = step(pg, "paste", lambda: pg.evaluate("{ const d = new DataTransfer(); d.setData('text', ' pasted'); document.activeElement.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })) }"), "text '日本é pasted'", seen)
        def touch(points, hold=0):
            c = pg.context.new_cdp_session(pg); x, y = points[0]
            c.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]}); pg.wait_for_timeout(hold)
            for x, y in points[1:]: c.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]}); pg.wait_for_timeout(16)
            c.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        seen = step(pg, "tap", lambda: touch([(100, 70)]), ["row 0"], seen)
        seen = step(pg, "wipe", lambda: touch([(100, 180 - 10 * i) for i in range(12)]), [], seen)
        seen = step(pg, "tap after wiping", lambda: (pg.wait_for_timeout(500), touch([(100, 70)])), None or ["row 4"], seen)
        seen = step(pg, "a long tap is the right button", lambda: (touch([(100, 120)], hold=700), pg.wait_for_timeout(200), touch([(140, 159)])), ["two"], seen)
        def pick():
            with pg.expect_file_chooser() as fc: pg.mouse.click(200, 224)
            fc.value.set_files({"name": "x.txt", "mimeType": "text/plain", "buffer": "inhält".encode()})
        seen = step(pg, "open a file", pick, ["/picked/x.txt: inhält"], seen)
        def save():
            with pg.expect_download() as d: pg.mouse.click(200, 260)
            if d.value.suggested_filename != "out.txt" or open(d.value.path(), encoding="utf-8").read() != "saved 日本é pasted": raise SystemExit("FAIL  download")
        seen = step(pg, "save a file", save, [], seen)
        seen = step(pg, "a question", lambda: (pg.mouse.click(200, 296), pg.wait_for_timeout(200), pg.click("dialog button:nth-child(2)")), ["true"], seen)
        seen = step(pg, "http", lambda: pg.mouse.click(200, 332), ["200 dä odd"], seen)
        if a.shots: pg.screenshot(path=os.path.join(a.shots, "more.png"))
        b.close()
    print("%d of %d steps are right (browser)" % (n - bad, n)); return 1 if bad else 0

# The program of an APK, with this in the place of tools/android/GawinActivity.java: the same socket, the same pixels
def android(arch, mac=False):
    import mmap, socket, struct, threading
    KEYS = {"Return": 49, "Escape": 50, "BackSpace": 51, "Tab": 52, "space": 53, "Left": 54, "Right": 55, "Up": 56, "Down": 57, "Home": 58, "End": 59, "Delete": 63, "shift": 64, "ctrl": 65}
    def build(src, name):
        f = os.path.join(tmp, name + ".gw"); open(f, "w", encoding="utf-8").write(src.replace("println(", "eprintln("))
        subprocess.run([os.path.join(ROOT, "gawinc", "gawinc"), "build", "--std", os.path.join(ROOT, "std"), "--target", ("macos-" if mac else "android-") + arch, "-o", f[:-3], f], check=True, stdout=subprocess.DEVNULL)
        if mac: return [sys.executable, os.path.join(ROOT, "tools", "macho_emurun.py"), f[:-3]]
        return {"arm64": ["qemu-aarch64"], "arm32": ["qemu-arm"], "x64": []}[arch] + [f[:-3]]
    class App:
        def __init__(self, cmd, w, h, dpi=1.0):
            self.pix = os.path.join(tmp, "pixels"); self.said = []; self.shown = 0; self.clip = ""; self.replies = []; self.pos = (0, 0); self.size = None
            door = socket.socket(socket.AF_UNIX); name = "gawin-test-%d-%d" % (os.getpid(), id(self)); door.bind("\0" + name); door.listen(1); door.settimeout(120)
            self.out = os.path.join(tmp, "out.txt")
            self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=open(self.out, "wb"), stderr=subprocess.STDOUT, env=dict(os.environ, GAWIN_WINDOW=name, GAWIN_WINDOW_PIXELS=self.pix, GAWIN_DARK="0", GAWIN_DNS=""))
            self.s, _ = door.accept(); self.dpi = dpi
            threading.Thread(target=self.listen, daemon=True).start(); self.resize(w, h); self.wait_for_picture()
        def send(self, kind, key=0, flags=0, button=0, x=0, y=0, wheel=0, text=""):
            t = text.encode()
            try: self.s.sendall(struct.pack("<4i3fi", kind, key, flags, button, x, y, wheel, len(t)) + t)
            except OSError: pass
        def resize(self, w, h):
            f = open(self.pix, "a+b"); f.truncate(max(os.path.getsize(self.pix), w * h * 4)); f.close(); self.size = (w, h); self.send(8, w, h, wheel=self.dpi)
        def wait_for_picture(self):
            t = time.time()
            while self.shown < 1 and time.time() - t < 240 and self.p.poll() is None: time.sleep(.1)
            time.sleep(1)
        def get(self, n):
            b = b""
            while len(b) < n:
                x = self.s.recv(n - len(b))
                if not x: raise EOFError
                b += x
            return b
        def listen(self):
            try:
                while True:
                    what, x, y, z, n = struct.unpack("<5i", self.get(20)); t = self.get(n).decode(); self.said.append((what, x, y, t))
                    if what == 2: self.shown += 1; self.last = (x, y); self.send(200)
                    if what == 5: self.clip = t
                    if what == 6: self.send(201, text=self.clip)
                    if what in (7, 8, 9): b, t = self.replies.pop(0); self.send(201, button=b, text=t)
            except (EOFError, OSError): pass
        def key(self, k):
            *mods, k = k.split("+"); f = ("shift" in mods) | ("ctrl" in mods) << 1; n = KEYS.get(k) or 1 + ord(k.lower()) - 97
            self.send(0, n, f)
            if not f & 2 and (len(k) == 1 or k == "space"): self.send(2, text=" " if k == "space" else k)
            self.send(1, n, f)
        def finger(self, points, hold=0.0):
            self.send(100, x=points[0][0], y=points[0][1]); time.sleep(hold)
            for x, y in points[1:]: self.send(101, x=x, y=y); time.sleep(.016)
            self.send(102, x=points[-1][0], y=points[-1][1])
        def act(self, s):
            c, _, v = s.partition(":")
            if c in ("move", "click"): self.pos = tuple(map(int, v.split(","))); self.send(3, x=self.pos[0], y=self.pos[1])
            if c == "click": self.send(4, x=self.pos[0], y=self.pos[1]); self.send(5, x=self.pos[0], y=self.pos[1])
            elif c == "drag":
                x, y, x2, y2 = map(int, v.split(",")); self.send(3, x=x, y=y); self.send(4, x=x, y=y)
                for i in range(1, 6): self.send(3, x=x + (x2 - x) * i / 5, y=y + (y2 - y) * i / 5)
                self.send(5, x=x2, y=y2)
            elif c == "type": [self.key("shift+" + ch if ch.isupper() else ch) for ch in v]
            elif c == "key": self.key(v)
            elif c == "wheel": [self.send(7, x=self.pos[0], y=self.pos[1], wheel=1 if int(v) > 0 else -1) for _ in range(abs(int(v)))]
            elif c == "wait": time.sleep(int(v) / 1000)
            elif c == "size": self.resize(*map(int, v.split(",")))
            elif c == "close": self.send(11)
        def lines(self): return open(self.out, encoding="utf-8", errors="replace").read().splitlines()
        def shot(self, name):
            from PIL import Image
            w, h = self.size; Image.frombytes("RGBA", (w, h), open(self.pix, "rb").read(w * h * 4)).convert("RGB").save(os.path.join(a.shots, name))
    bad = n = 0; slow = 2 if mac else 1 if arch == "x64" else 4
    def step(app, name, do, want, seen):
        nonlocal bad, n
        do(); time.sleep(.25 * slow); got = app.lines(); new = got[seen:]; n += 1
        ok = new == want if isinstance(want, list) else bool(new) and new[-1] == want
        if not ok: bad += 1; print("FAIL  %s\n      wanted %s\n      got    %s" % (name, want, new))
        return len(got)
    app = App(build(open(os.path.join(ROOT, "tests", "gui", "widgets.gw"), encoding="utf-8").read(), "w"), 600, 560); seen = 0
    for i, (do, want, *more) in enumerate(STEPS):
        time.sleep(.45); seen = step(app, do, lambda: [app.act(s) for s in do.split()], want if want is not None else more[0], seen)
        if a.shots and app.p.poll() is None: app.shot("a%02d.png" % i)
    seen = step(app, "the program ends", lambda: time.sleep(.3 * slow), [], seen)
    if app.p.poll() != 0: bad += 1; print("FAIL  exit code", app.p.poll()); app.p.kill()
    if app.said[-1][0] != 10: bad += 1; print("FAIL  the window was not closed:", app.said[-3:])
    if mac:
        app = App(build(MORE.replace("PORT", "1"), "m"), 800, 800, 2.0); seen = 0           # Retina
        P = lambda x, y: (x * 2, y * 2); click = lambda x, y: app.act("click:%d,%d" % P(x, y))
        seen = step(app, "click into a text", lambda: click(100, 26), [], seen)
        seen = step(app, "an input method", lambda: app.send(2, text="日本é"), "text '日本é'", seen)
        app.clip = " pasted"
        seen = step(app, "paste", lambda: app.key("ctrl+v"), ["text '日本é pasted'"], seen)
        seen = step(app, "the window gets smaller", lambda: app.resize(800, 700), [], seen)
        seen = step(app, "a row", lambda: click(100, 70), ["row 0"], seen)
        f = os.path.join(tmp, "x.txt"); open(f, "w", encoding="utf-8").write("inhält"); g = os.path.join(tmp, "out.txt2"); app.replies = [(0, f), (0, ""), (0, g), (1, "")]
        seen = step(app, "a file is dropped", lambda: app.send(12, text=f), ["dropped " + f], seen)
        seen = step(app, "open a file", lambda: click(200, 224), [f + ": inhält"], seen)
        time.sleep(.5); seen = step(app, "open none", lambda: click(200, 224), ["none"], seen)
        seen = step(app, "save a file", lambda: click(200, 260), [], seen)
        if not os.path.exists(g) or open(g, encoding="utf-8").read() != "saved 日本é pasted": bad += 1; print("FAIL  the saved file")
        seen = step(app, "a question", lambda: click(200, 296), ["true"], seen)
        if a.shots: app.shot("cmore.png")
        seen = step(app, "close", lambda: app.act("close:"), [], seen); app.p.wait(20)
        if app.p.poll() != 0: bad += 1; print("FAIL  exit code", app.p.poll())
        print("%d of %d steps are right (macOS %s, emulated)" % (n - bad, n, arch)); return 1 if bad else 0
    # ---- what only a phone has: 2.5 pixels to the point, fingers, the keyboard on the screen, its pickers
    app = App(build(MORE.replace("PORT", "1"), "m"), 1000, 1000, 2.5); seen = 0
    P = lambda x, y: (x * 2.5, y * 2.5)
    seen = step(app, "tap into a text", lambda: app.finger([P(100, 26)]), [], seen)
    seen = step(app, "the keyboard comes", lambda: print("FAIL  no keyboard", app.said[-3:]) if not any(x[:2] == (4, 1) for x in app.said) else None, [], seen)
    seen = step(app, "text from it", lambda: (app.send(2, text="日本"), app.send(2, text="é")), "text '日本é'", seen)
    app.clip = " pasted"
    seen = step(app, "paste", lambda: app.key("ctrl+v"), ["text '日本é pasted'"], seen)
    seen = step(app, "a smaller screen, for the keyboard", lambda: app.resize(1000, 900), [], seen)
    seen = step(app, "tap", lambda: app.finger([P(100, 70)]), ["row 0"], seen)
    seen = step(app, "the keyboard goes", lambda: print("FAIL  the keyboard stays") if [x for x in app.said if x[0] == 4][-1][1] != 0 else None, [], seen)
    seen = step(app, "wipe", lambda: app.finger([P(100, 180 - 10 * i) for i in range(12)]), [], seen)
    seen = step(app, "tap after wiping", lambda: (time.sleep(.5), app.finger([P(100, 70)])), ["row 4"], seen)
    seen = step(app, "a long tap is the right button", lambda: (app.finger([P(100, 120)], .7), time.sleep(.2 * slow), app.finger([P(140, 159)])), ["two"], seen)
    f = os.path.join(tmp, "x.txt"); open(f, "w", encoding="utf-8").write("inhält"); g = os.path.join(tmp, "out.txt2")
    app.resize(1000, 1000); app.replies = [(0, f), (0, ""), (0, g), (1, "")]
    seen = step(app, "open a file", lambda: app.finger([P(200, 224)]), [f + ": inhält"], seen)
    seen = step(app, "open none", lambda: app.finger([P(200, 224)]), ["none"], seen)
    seen = step(app, "save a file", lambda: app.finger([P(200, 260)]), [], seen)
    if not os.path.exists(g) or open(g, encoding="utf-8").read() != "saved 日本é pasted": bad += 1; print("FAIL  the saved file")
    seen = step(app, "a question", lambda: app.finger([P(200, 296)]), ["true"], seen)
    if a.shots: app.shot("amore.png")
    seen = step(app, "the activity goes away", lambda: (app.s.shutdown(socket.SHUT_RDWR), time.sleep(.5)), [], seen)
    if app.p.poll() != 0: bad += 1; print("FAIL  the program goes on without its activity"); app.p.kill()
    print("%d of %d steps are right (Android %s)" % (n - bad, n, arch)); return 1 if bad else 0

if a.inside: sys.exit(inside(*a.inside))
tmp = tempfile.mkdtemp(prefix="gwgui")
if a.browser:
    try:
        if a.shots: os.makedirs(a.shots, exist_ok=True)
        sys.exit(browser())
    finally: shutil.rmtree(tmp, ignore_errors=True)
if a.android or a.macos:
    try:
        if a.shots: os.makedirs(a.shots, exist_ok=True)
        sys.exit(android(a.macos or a.android, bool(a.macos)))
    finally: shutil.rmtree(tmp, ignore_errors=True)
try:
    src = open(os.path.join(ROOT, "tests", "gui", "widgets.gw"), encoding="utf-8").read().replace("println(", "eprintln(")      # (standard error is not kept back)
    open(os.path.join(tmp, "t.gw"), "w", encoding="utf-8").write(src)
    exe = os.path.join(tmp, "t.exe" if a.windows else "t")
    subprocess.run([os.path.join(ROOT, "gawinc", "gawinc"), "build", "--std", os.path.join(ROOT, "std"), "--target", "windows-x64" if a.windows else "linux-x64", "-o", exe, os.path.join(tmp, "t.gw")], check=True, stdout=subprocess.DEVNULL)
    prog = exe; env = dict(os.environ)
    if a.windows:
        base = os.path.join(tempfile.gettempdir(), "gawin-wine"); os.makedirs(os.path.join(base, "home"), exist_ok=True)
        # (Wine gets a clean environment, as in tools/winerun.sh)
        env.update(GAWIN_WINE_BASE=base)
        prog = "/usr/lib/wine/wine64\t" + exe
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x900x24", sys.executable, os.path.abspath(__file__), "--inside", prog, os.path.join(tmp, "out.txt")]
    if a.windows: cmd.append("--windows")
    if a.shots: os.makedirs(a.shots, exist_ok=True); cmd += ["--shots", os.path.abspath(a.shots)]
    sys.exit(subprocess.run(cmd, env=env, timeout=300).returncode)
finally: shutil.rmtree(tmp, ignore_errors=True)
