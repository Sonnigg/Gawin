# What tools/test_gawinpad.py does with Gawin Pad. Places are in pixels of the window at its first size, 1100 x 720.
import json, os, time
TREE = {"src": 76, "latin.txt": 99, "main.gw": 122, "picture.bin": 145, "tabs.c": 168, "win.txt": 191}
MAIN = 'import "shop"\n\n/* a comment\n   over lines */\nfunc main() {\n    println("hi $(1 + 2)")          // text\n}\n'

def run(T, prog, tmp):
    p, get, put, proj = T.inside(prog, tmp); check = T.check; slow = p.slow
    note = lambda: None
    def open_row(name, dy=0): p.click(80, TREE[name] + dy); p.wait(.1)
    def save(): p.key("ctrl+s"); p.wait()

    # ---- opening
    open_row("main.gw"); check("a file opens", p.title(), "main.gw - Gawin Pad"); p.shot("02")
    open_row("latin.txt"); check("what is not UTF-8 stays closed", p.title(), "main.gw - Gawin Pad")
    open_row("picture.bin"); check("what is no text, too", p.title(), "main.gw - Gawin Pad"); p.shot("03")

    # ---- typing, undo
    p.click(600, 400); p.key("ctrl+End"); p.type("func f() {\nx := 1\n}"); check("the title says that it was changed", p.title(), "• main.gw - Gawin Pad"); save()
    check("a new line goes in after { and } goes out", get("main.gw"), MAIN + "func f() {\n    x := 1\n}"); p.shot("04")
    check("saved", p.title(), "main.gw - Gawin Pad")
    for _ in range(8): p.key("ctrl+z")
    check("undone past the saved text: changed", p.title(), "• main.gw - Gawin Pad"); save(); check("undo", get("main.gw"), MAIN)
    for _ in range(8): p.key("ctrl+y")
    save(); check("redo", get("main.gw"), MAIN + "func f() {\n    x := 1\n}")
    p.key("ctrl+a"); p.key("ctrl+c"); p.key("ctrl+v"); p.key("ctrl+v"); save(); check("copy and paste", get("main.gw"), (MAIN + "func f() {\n    x := 1\n}") * 2)
    p.key("ctrl+a"); p.key("Delete"); p.type("a b\nc\nd"); save(); check("all of it can go", get("main.gw"), "a b\nc\nd")
    p.key("ctrl+a"); p.key("Tab"); save(); check("Tab moves lines", get("main.gw"), "    a b\n    c\n    d")
    p.key("shift+Tab"); p.key("ctrl+shift+c"); save(); check("comment", get("main.gw"), "// a b\n// c\n// d")
    p.key("ctrl+shift+c"); save(); check("... and back", get("main.gw"), "a b\nc\nd")
    p.key("ctrl+Home"); p.key("alt+Down"); save(); check("a line goes down", get("main.gw"), "c\na b\nd"); p.key("alt+Up"); p.key("ctrl+d"); save(); check("... and up, and twice", get("main.gw"), "a b\na b\nc\nd")
    p.key("ctrl+x"); p.key("Home"); p.key("ctrl+Right"); p.type("x"); save(); check("cut a line, go by words", get("main.gw"), "a b\ncx\nd")
    p.key("ctrl+Home"); p.key("shift+Down"); p.key("shift+Down"); p.key("BackSpace"); save(); check("mark with the keyboard", get("main.gw"), "d")
    p.key("End"); p.type("\none two\nthree"); p.click(304, 95, times=2); p.type("uno"); save(); check("a double click takes a word", get("main.gw"), "d\nuno two\nthree")

    # ---- line ends, tabs
    open_row("win.txt"); p.key("ctrl+End"); p.type("three\n"); save(); check("CRLF stays", get("win.txt"), "one\r\ntwo\r\nthree\r\n")
    open_row("tabs.c"); p.key("ctrl+Home"); p.key("End"); p.type("\n"); p.type("x"); save(); check("a file with tabs gets tabs", get("tabs.c"), "int main() {\n\tx\n\treturn 0;\n}\n"); p.shot("05")
    p.key("ctrl+shift+Tab"); check("ctrl+shift+tab", p.title(), "win.txt - Gawin Pad"); p.key("ctrl+Tab"); check("ctrl+tab", p.title(), "tabs.c - Gawin Pad")

    # ---- finding
    p.key("ctrl+n"); check("a new text", p.title(), "Untitled 1 - Gawin Pad"); p.type("cat dog Cat\ncatalog cat"); p.key("ctrl+Home"); p.key("ctrl+h"); p.wait(); p.type("cat"); p.shot("06"); p.key("Return"); p.key("Tab"); p.key("Tab"); p.key("Tab"); p.key("Tab"); p.key("space"); p.wait()
    p.key("Tab"); p.key("Tab"); p.type("cow"); p.shot("07"); p.key("Tab"); p.key("Tab"); p.key("space"); p.wait(); p.shot("08"); p.key("Escape"); p.wait()
    p.key("ctrl+a"); p.key("ctrl+c"); open_row("main.gw"); p.key("ctrl+a"); p.key("ctrl+v"); save(); check("replace all, whole words", get("main.gw"), "cow dog cow\ncatalog cow")
    p.key("ctrl+Home"); p.key("ctrl+f"); p.wait(); p.key("ctrl+a"); p.type("cow"); p.key("Return"); p.key("Escape"); p.wait(); p.type("X"); save(); check("find the next one", get("main.gw"), "cow dog X\ncatalog cow")
    p.key("ctrl+g"); p.wait(); p.type("2"); p.key("Return"); p.wait(); p.type("Y"); save(); check("go to a line", get("main.gw"), "cow dog X\nYcatalog cow")
    p.key("ctrl+p"); p.wait(); p.type("old"); p.wait(); p.shot("09"); p.key("Return"); p.wait(); check("go to a file", p.title(), "old.gw - Gawin Pad")

    # ---- the folder
    open_row("src"); p.shot("10"); p.click(80, TREE["src"], button=3); p.click(110, TREE["src"] + 20); p.wait(); p.shot("11"); p.type("new.gw"); p.key("Return"); p.wait(); check("a new file", (get("src/new.gw"), p.title()), ("", "new.gw - Gawin Pad"))
    p.shot("12"); p.click(80, 122, button=3); p.wait(); p.click(110, 122 + 83); p.wait(); p.key("ctrl+a"); p.type("other.gw"); p.key("Return"); p.wait(); check("renamed, and its tab too", (get("src/new.gw"), get("src/other.gw"), p.title()), (None, "", "other.gw - Gawin Pad"))
    p.shot("13"); p.click(80, 122, button=3); p.wait(); p.click(110, 122 + 110); p.wait(); p.shot("14"); p.key("Escape"); p.wait(); check("not deleted without a yes", get("src/other.gw"), "")
    p.click(80, 122, button=3); p.wait(); p.click(110, 122 + 110); p.wait(); p.key("Tab"); p.key("space"); p.wait(); check("deleted", get("src/other.gw"), None)
    open_row("src")

    # ---- other programs
    open_row("main.gw"); put("main.gw", "from outside\n"); time.sleep(1.2); p.move(600, 300); p.wait(); p.move(610, 300); p.wait(); p.key("ctrl+End"); p.type("here"); save(); check("read again", get("main.gw"), "from outside\nhere")
    p.type("!"); time.sleep(1.1); put("main.gw", "outside again\n"); save(); p.shot("15"); check("nothing is written over without a question", get("main.gw"), "outside again\n")
    p.key("Tab"); p.key("Tab"); p.key("space"); p.wait(); check("mine", get("main.gw"), "from outside\nhere!")

    # ---- quitting, and the next start
    p.type("?"); check("quitting asks", p.quit(2), None); p.shot("16"); p.key("Escape"); p.wait(); save(); check("... and can be taken back", get("main.gw"), "from outside\nhere!?")
    p.click(300, 46); t = p.title(); p.quit(1.5); p.wait(); p.shot("17"); p.key("shift+Tab"); p.key("space"); p.wait(1)          # the new text is not wanted
    check("it ends", p.p.wait(10), 0)
    s = json.load(open(os.path.join(tmp, "config", "session.json"), encoding="utf-8")); names = [f.replace("\\", "/").split("/")[-1] for f in s["files"]]
    q = T.Pad(prog, tmp); check("the next start has the same files", names, ["main.gw", "win.txt", "tabs.c", "old.gw"]); q.wait(.5); check("... the same one in front", q.title().split(" - ")[0], names[s["now"]]); q.shot("18")
    q.click(250, 15); q.wait(); q.click(265, 149); q.wait(); q.shot("19")
    p = q
    # ---- a project: made here, with the language server, run, and a terminal
    home = os.path.join(tmp, "made"); files = lambda f: os.path.join(home, "shop", *f.split("/"))
    def text(f):
        try: return open(files(f), "rb").read().decode().replace("\r\n", "\n")
        except FileNotFoundError: return None
    def until(what, s=20):
        t = time.time()
        while not what() and time.time() - t < s * slow: time.sleep(.1)
        return bool(what())
    shown = ("Z:" + home.replace("/", "\\")) if T.a.windows else home
    p.key("ctrl+shift+n"); p.wait(.4); p.type("Shop"); p.shot("20"); p.key("Return"); p.wait(.4); check("a wrong name makes nothing", os.path.exists(home), False)
    p.key("ctrl+a"); p.type("shop"); p.key("Tab"); p.key("ctrl+a"); p.type(shown); p.key("Return"); check("a new project", until(lambda: text("src/main.gw")), True); p.wait(1)
    check("... is open", p.title(), "main.gw - Gawin Pad"); check("... with git", os.path.isdir(files(".git")), not T.a.windows); p.shot("21")
    p.click(600, 300); p.key("ctrl+a"); p.type('import os\n\nstruct Box { wide: i32 }\n\nfunc twice(number: i32) -> i32 { return number * 2 }\n\nfunc main() {\nb := Box { wide: 4 }\nos::write_text("out.txt", "$(twi'); p.wait(1.5); p.shot("22"); p.key("Return"); p.wait(.5)
    p.type("b."); p.wait(1.5); p.shot("23"); p.key("Return"); p.type('))") else { println(err) }\n}'); p.key("ctrl+s"); p.wait(1)
    src = 'import os\n\nstruct Box { wide: i32 }\n\nfunc twice(number: i32) -> i32 { return number * 2 }\n\nfunc main() {\n    b := Box { wide: 4 }\n    os::write_text("out.txt", "$(twice(b.wide))") else { println(err) }\n'
    check("completion: a function with its (), a field", text("src/main.gw"), src + "}"); p.shot("24")
    p.key("ctrl+a"); p.type("\n".join(l.strip() for l in src.split("\n")) + "}"); p.key("ctrl+s"); p.wait(1)
    if not T.a.windows: p.key("shift+F10"); check("it runs", until(lambda: text("out.txt") == "8", 40), True); p.wait(1); p.shot("25")          # (there is no LLVM in Wine)
    p.click(700, 300); p.key("ctrl+g"); p.wait(); p.type("9"); p.key("Return"); p.wait(); p.key("Home")
    for _ in range(31): p.key("Right")
    p.key("F12"); p.wait(1); p.type("XX"); p.key("ctrl+s"); p.wait(1); check("go to the definition", text("src/main.gw").split("\n")[4][:14], "func XXtwice(n"); p.shot("26"); p.key("ctrl+z"); p.wait(1)
    p.key("shift+F6"); p.wait(); p.key("ctrl+a"); p.type("double"); p.key("Return"); p.wait(1.5); p.key("ctrl+s"); p.wait(.5); check("rename everywhere", text("src/main.gw"), src.replace("twice", "double") + "}"); p.shot("27")
    p.key("alt+Left"); p.wait(.5); p.type("Q"); p.key("ctrl+s"); p.wait(1.5); p.shot("28"); check("back to where it was", "Q" in text("src/main.gw").split("\n")[8], True); p.key("ctrl+z"); p.key("ctrl+s")
    if not T.a.windows:                                            # (programs in Wine's console do not get what is typed)
        p.key("alt+F12"); p.wait(1); p.type("echo $((6*7)) > term.txt\n"); check("the terminal", until(lambda: text("term.txt") == "42\n"), True); p.shot("29"); p.type("exit\n"); p.wait(.5)
        p.key("alt+F12"); p.wait()
    p.key("ctrl+shift+f"); p.wait(); p.key("ctrl+a"); p.type("double"); p.key("Return"); p.wait(1); p.shot("30")

    check("it ends at once when everything is saved", q.quit(), 0)
    if not T.a.windows:                                            # a file that is in no project, beside a folder called run
        alone = os.path.join(tmp, "alone"); os.makedirs(os.path.join(alone, "run")); open(os.path.join(alone, "one.gw"), "w").write('import os\nfunc main() { os::write_text("one.txt", "1") else { } }\n')
        r = T.Pad(prog, os.path.join(tmp, "alone"), os.path.join(alone, "one.gw")); r.key("F5"); check("a file alone runs", until(lambda: os.path.exists(os.path.join(alone, "one.txt")), 30), True); r.shot("31"); r.quit()
    menu = os.path.join(tmp, "menu"); os.makedirs(menu); one = os.path.join(menu, "one.gw")       # the right button, while something else is marked
    open(one, "w").write("func twice(n: i32) -> i32 { return n * 2 }\n\nfunc main() {\n    println(twice(4))\n}\n")
    r = T.Pad(prog, menu, one); r.wait(2); r.click(330, 115, times=2); r.click(425, 135, 3); r.shot("32"); r.click(465, 149); r.wait(1); r.type("XX"); r.key("ctrl+s"); r.wait(.5)
    check("right click: go to the definition", open(one).read().split("\n")[0][:14], "func XXtwice(n"); r.shot("33"); r.quit()
    out = [l for l in open(os.path.join(tmp, "out.txt"), errors="replace").read().splitlines() if not l.startswith("wine:")]
    check("it printed nothing", out, [])
    print("%d of %d are right (%s)" % (T.n - T.bad, T.n, "Windows, in Wine" if T.a.windows else "Linux"))
    return 1 if T.bad else 0
