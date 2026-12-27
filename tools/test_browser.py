#!/usr/bin/env python3
"""Programs for browser-wasm32 in a real Chromium: a page made with -o page.html and opened as a file, the .wasm + .js pair on
a server, `extern "name" func` and `__ABI func` between Gawin and JavaScript, pictures, mouse, keys, readln, a crash.
Needs playwright (pip install playwright) and Chrome or Chromium; without them it is skipped.
usage: tools/test_browser.py [--gawinc path] [--shot picture.png]"""
import argparse, functools, http.server, os, shutil, subprocess, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try: from playwright.sync_api import sync_playwright
except ImportError: print("playwright is not installed: skipped"); sys.exit(0)

IO = '''func main(args: []str) {
    name := readln()
    println("Hallo ", name, "! <b>grün</b> 😭 ", name.len)
    eprintln("an error line")
}
'''
JS = '''extern "game" func add(a: i32, b: f64) -> f64
extern "game" func log(p: ptr[u16], n: usize) -> void
struct Pair { x: i32  y: i32 }
struct One { v: f64 }
mut calls: i32
mut pair: Pair
__ABI func twice(x: i32) -> i32 { calls += 1; return x * 2 }
__ABI func count() -> i32 { return calls }
__ABI func pair_at() -> ptr[Pair] { pair = Pair { x: 3, y: 4 }; return unsafe { &pair as ptr[Pair] } }
func main() { s := "from Gäwin"; log(s.ptr, s.len); println(add(40, 2.5)) }
'''
ASYNC = '''import thread
atomic mut ticks: i32
func tick(n: i32) -> i32 { for i in 0..n { os::sleep_ms(10); ticks += 1 }; return n * 100 }
func reader(c: thread::Channel[str]) { for x in c { println("got ", x) } }
func deep(n: i32) -> i32 { mut a: [64]i32; a[n % 64] = n; if n == 0 { os::sleep_ms(5); return a[0] }; return deep(n - 1) + a[n % 64] }
func main() {
    println("start")
    a := thread::start(tick, 10) else { println(err); return }
    b := thread::start(tick, 20) else { println(err); return }
    d := thread::start(deep, 200) else { println(err); return }
    e := thread::start(deep, 300) else { println(err); return }
    words := thread::Channel[str]::new(2)
    r := thread::start(reader, words.share()) else { println(err); return }
    for i in 0..5 { words.send("word $(i)") }
    name := readln("name? ")
    println("hi ", name, " ", ticks > 5)
    words.close()
    r.join()
    println(a.join() + b.join(), " ", ticks, " ", d.join(), " ", e.join())
    os::sleep_ms(300)
    println("end")
}
'''
BOTH = '''import browser
import thread
mut px: [100]u32
atomic mut n: i32
func count(k: i32) { for true { os::sleep_ms(5); n += k } }
func frame(ms: f64) { for i in 0..100 { px[i] = browser::rgb(n as u8 & 63, 0, 0) }; os::sleep_ms(1); browser::draw(px, 10, 10); if n > 60 { println("enough"); os::exit(0) } }
mut keep: ?thread::Thread[void] = none
func main() { keep = thread::start(count, 1) else { return }; browser::on_frame(frame) }
'''
CRASH = 'func main(args: []str) { a: [3]i32 = [1, 2, 3]; println("before"); println(a[args.len + 5]) }\n'
DEEP = 'func f(n: i32) -> i32 { return if n == 0 then 0 else f(n + 1) + n }\nfunc main(args: []str) { println(f(args.len as i32)) }\n'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    ap.add_argument("--shot", default="")
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="gwbrowser")
    bad = []
    def check(name, ok, got=None):
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     {str(got)[:600]}"))
        if not ok: bad.append(name)
    def build(src, out, text=None):
        if text is not None: src = os.path.join(tmp, src); open(src, "w", encoding="utf-8").write(text)
        p = subprocess.run([a.gawinc, "--std", os.path.join(ROOT, "std"), "--target", "browser-wasm32", "-o", os.path.join(tmp, out), src], capture_output=True, text=True, env=dict(os.environ, GAWIN_COLOR="0"))
        if p.returncode: check("build " + out, False, p.stderr)
        return "file://" + os.path.join(tmp, out)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *x: None, "__init__": lambda s, *x, **k: http.server.SimpleHTTPRequestHandler.__init__(s, *x, directory=tmp, **k)}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")
            b = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
            page = b.new_page(viewport={"width": 1000, "height": 760})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: d.accept("Bän"))
            page.goto(build("io.gw", "io.html", IO)); page.fill("input", "Bän"); page.keyboard.press("Enter"); page.wait_for_function("document.querySelector('.error')")
            t = page.inner_text("#output"); check("a page opened as a file: text, UTF-16, readln", t == "Bän\nHallo Bän! <b>grün</b> 😭 3\nan error line\n", repr(t))
            check("its title", page.title() == "io", page.title())
            page.goto(build("crash.gw", "crash.html", CRASH)); page.wait_for_function("document.querySelector('.error')")
            t = page.inner_text("#output"); check("a panic is shown", "before" in t and "index out of bounds" in t, t)
            page.goto(build("deep.gw", "deep.html", DEEP)); page.wait_for_function("document.querySelector('.error')")
            t = page.inner_text("#output"); check("a stack that is full does not go unnoticed", "crashed" in t or "overflow" in t, t)

            page.goto(build("async.gw", "async.html", ASYNC)); page.wait_for_selector("input")
            page.evaluate("window.beats = 0; setInterval(() => window.beats++, 10)"); page.wait_for_timeout(400)
            t = page.inner_text("#output"); check("the page lives while the program waits for a line", page.evaluate("window.beats") > 15 and "got word 4" in t, t)
            page.keyboard.type("Bän"); page.keyboard.press("Enter")
            page.wait_for_function("document.querySelector('#output').innerText.includes('sum') || document.querySelector('#output').innerText.includes('3000')")
            b0 = page.evaluate("window.beats"); page.wait_for_timeout(150); check("and while it sleeps", page.evaluate("window.beats") - b0 > 8 and "end" not in page.inner_text("#output"))
            page.wait_for_function("document.querySelector('#output').innerText.includes('end')")
            t = page.inner_text("#output"); check("threads take turns", "hi Bän true" in t and "3000 30 20100 45150" in t, t)
            page.goto(build("both.gw", "both.html", BOTH)); page.wait_for_function("document.querySelector('#output').innerText.includes('enough')")
            n = page.evaluate("document.querySelector('canvas').width"); check("a thread beside on_frame, and exit() ends both", n == 10, n)

            build("js.gw", "js.wasm", JS)
            open(os.path.join(tmp, "own.html"), "w").write('<!doctype html><meta charset="utf-8"><pre></pre>')
            page.goto(f"http://127.0.0.1:{server.server_port}/own.html")
            r = page.evaluate('''async () => {
                const { gawin } = await import("./js.js"); const out = []; let text = ""
                await gawin("js.wasm", { output: t => text += t, imports: program => ({ game: { add: (a, b) => a + b, log: (p, n) => out.push(program.text(p, n)) } }) })
                return { text, out } }''')
            check("Gawin calls JavaScript", r == {"text": "42.5\n", "out": ["from Gäwin"]}, r)
            r = page.evaluate('''async () => { const { gawin } = await import("./js.js")
                const g = await gawin("js.wasm", { output: () => {}, imports: { game: { add: () => 1, log() {} } } })
                const e = g.exports; const v = [e.twice(21), e.twice(-4), e.count()]; const at = e.pair_at()
                return [...v, ...new Int32Array(g.memory.buffer, at, 2), g.exitCode] }''')
            check("JavaScript calls Gawin, also after main", r == [42, -8, 2, 3, 4, 0], r)

            page.goto(build(os.path.join(ROOT, "examples", "browser", "life.gw"), "life.html"))
            page.wait_for_selector("canvas"); page.wait_for_timeout(600)
            lit = "(() => { const c = document.querySelector('canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 100) n++; return n })()"
            n = page.evaluate(lit); check("life: cells", 300 < n < 20000, n)
            check("life: title", page.title() == "Life, written in Gawin", page.title())
            sig = "(() => { const c = document.querySelector('canvas'); let h = 0; for (const x of c.getContext('2d').getImageData(0, 0, c.width, c.height).data) h = (h * 31 + x) | 0; return h })()"
            x = page.evaluate(sig); page.wait_for_timeout(300); check("life: it moves", page.evaluate(sig) != x)
            page.keyboard.press("Space", delay=80); page.wait_for_timeout(150); x = page.evaluate(sig); page.wait_for_timeout(300); check("life: space pauses", page.evaluate(sig) == x)
            page.keyboard.press("c", delay=80); page.wait_for_timeout(100); check("life: c clears", page.evaluate(lit) == 0, page.evaluate(lit))
            box = page.locator("canvas").bounding_box()
            page.mouse.move(box["x"] + 40, box["y"] + 40); page.mouse.down(); page.mouse.move(box["x"] + 200, box["y"] + 90, steps=12); page.wait_for_timeout(150); page.mouse.up()
            n = page.evaluate(lit); check("life: the mouse paints", n > 20, n)
            if a.shot:
                page.keyboard.press("r", delay=80); page.keyboard.press("Space", delay=80); page.wait_for_timeout(2500); page.screenshot(path=a.shot)
            check("no JavaScript errors", not errors, errors)
            b.close()
    finally:
        server.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    print("all browser tests passed" if not bad else f"{len(bad)} failed: {bad}")
    return 1 if bad else 0

if __name__ == "__main__": sys.exit(main())
