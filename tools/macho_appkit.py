"""A stand-in for AppKit and the Objective-C runtime, for macho_emurun.py: as much of them as std/window/macos/MacWindow.gw uses.
What a Mac would show goes to a test (tools/test_gui.py --macos) over a local socket, and what a user would do comes from there: the
packets of tools/android/GawinActivity.java. It also counts owners, and stops when something is used after its last release."""
import os, select, socket, struct, sys
from unicorn.x86_const import UC_X86_REG_XMM0
from unicorn.arm64_const import UC_ARM64_REG_D0

INF = float("inf")
# what the methods take (o object, s selector, i number, d double, P point, R rectangle, r range, b bytes) and return (o, i, d, P, R, v)
METHODS = """alloc:o init:o retain:o release:v autorelease:o string:o UTF8String:b length:i type:i modifierFlags:i locationInWindow:P buttonNumber:i window:o
scrollingDeltaY:d hasPreciseScrollingDeltas:i charactersIgnoringModifiers:o keyCode:i isARepeat:i array:o count:i frame:R backingScaleFactor:d draggingPasteboard:o isFileURL:i path:o URL:o
sharedApplication:o standardUserDefaults:o finishLaunching:v layer:o arrowCursor:o pointingHandCursor:o IBeamCursor:o crosshairCursor:o resizeLeftRightCursor:o resizeUpDownCursor:o set:v
center:v close:v distantFuture:o distantPast:o begin:v commit:v flush:v generalPasteboard:o clearContents:i runModal:i savePanel:o openPanel:o"""
M = {n: ("", r) for n, r in (x.split(":") for x in METHODS.split())}
M.update({
    "otherEventWithType:location:modifierFlags:timestamp:windowNumber:context:subtype:data1:data2:": ("iPidioiii", "o"), "postEvent:atStart:": ("oi", "v"), "data1": ("", "i"),
    "initWithBytes:length:encoding:": ("iii", "o"), "isKindOfClass:": ("o", "i"), "interpretKeyEvents:": ("o", "v"), "arrayWithObject:": ("o", "o"), "objectAtIndex:": ("i", "o"), "addObject:": ("o", "v"),
    "convertRectToScreen:": ("R", "R"), "setContentsScale:": ("d", "v"), "readObjectsForClasses:options:": ("oo", "o"), "registerDefaults:": ("o", "v"), "dictionaryWithObject:forKey:": ("oo", "o"),
    "setActivationPolicy:": ("i", "i"), "setSubmenu:": ("o", "v"), "addItem:": ("o", "v"), "setMainMenu:": ("o", "v"), "addItemWithTitle:action:keyEquivalent:": ("oso", "o"),
    "initWithContentRect:styleMask:backing:defer:": ("Riii", "o"), "initWithFrame:": ("R", "o"), "setContentsGravity:": ("o", "v"), "setLayer:": ("o", "v"), "setWantsLayer:": ("i", "v"),
    "initWithRect:options:owner:userInfo:": ("Rioo", "o"), "addTrackingArea:": ("o", "v"), "registerForDraggedTypes:": ("o", "v"), "setReleasedWhenClosed:": ("i", "v"), "setTitle:": ("o", "v"),
    "setContentView:": ("o", "v"), "setDelegate:": ("o", "v"), "makeFirstResponder:": ("o", "i"), "makeKeyAndOrderFront:": ("o", "v"), "activateIgnoringOtherApps:": ("i", "v"),
    "dateWithTimeIntervalSinceNow:": ("d", "o"), "nextEventMatchingMask:untilDate:inMode:dequeue:": ("iooi", "o"), "sendEvent:": ("o", "v"), "setDisableActions:": ("i", "v"), "setContents:": ("o", "v"),
    "setContentSize:": ("P", "v"), "initWithCGImage:size:": ("oP", "o"), "setApplicationIconImage:": ("o", "v"), "stringForType:": ("o", "o"), "setString:forType:": ("oo", "i"), "stringForKey:": ("o", "o"),
    "setMessageText:": ("o", "v"), "setInformativeText:": ("o", "v"), "addButtonWithTitle:": ("o", "o"), "setMessage:": ("o", "v"), "setNameFieldStringValue:": ("o", "v"), "setCanChooseFiles:": ("i", "v"),
    "setCanChooseDirectories:": ("i", "v"), "setAllowedFileTypes:": ("o", "v"),
})
# the numbers of window::Key -> where the key is on a Mac's keyboard
CODES = {49: 36, 50: 53, 51: 51, 52: 48, 53: 49, 54: 123, 55: 124, 56: 126, 57: 125, 58: 115, 59: 119, 60: 116, 61: 121, 63: 117}
CONTROL = {49: "\r", 50: "\x1b", 51: "\x7f", 52: "\t", 53: " "}

class Obj:
    def __init__(self, cls, **kw): self.cls = cls; self.n = 1; self.has = {}; self.at = 0; self.__dict__.update(kw)

def functions(x64, mu, rd, w, r, cstr, alloc, arg, i32, guest, SP):
    objects = {}; room = [alloc(1 << 20)]; classes = {}; sels = {}; methods = {}; pools = []; once = {}; ivars = {}
    def die(s): sys.stdout.flush(); sys.stderr.write("AppKit: " + s + "\n"); sys.stderr.flush(); os._exit(97)
    def ref(o):
        if o is None: return 0
        if not o.at:
            if room[0] & 0xfffff > 0xffff0: room[0] = alloc(1 << 20)
            o.at = room[0]; room[0] += 16; objects[o.at] = o
        return o.at
    def obj(a):
        if a == 0: return None
        if a not in objects: die(f"{a:#x} is no object")
        o = objects[a]
        if o.n == 0: die(f"a {o.cls} is used after its last release")
        return o
    def auto(o): pools or die(f"a {o.cls} without a pool"); pools[-1].append(o); return o
    def single(cls, **kw):
        if cls not in once: once[cls] = Obj(cls, **kw); once[cls].n = None
        return once[cls]
    def keep(o):
        if o is not None and o.n is not None: o.n += 1
        return o
    def drop(o):
        if o is None or o.n is None: return
        if o.n == 0: die(f"a {o.cls} is released too often")
        o.n -= 1
        if o.n == 0: [drop(x) for v in o.has.values() for x in (v if isinstance(v, list) else [v])]
    def own(o, name, v): old = o.has.get(name); o.has[name] = keep(v); drop(old)
    def ns(s): return auto(Obj("NSString", s=s))
    def text(o): return o.s if o.cls == "NSString" else die(f"a {o.cls} is no NSString")
    guest_text = [alloc(1 << 20), 0]
    def class_of(name):
        if name not in classes: classes[name] = Obj("class", name=name); classes[name].n = None
        return classes[name]

    # ---- the user, and the screen
    link = None; packets = []; screen = {"scale": 1.0}; queue = []; held = [0]; pressed = [None]
    def connect():
        nonlocal link
        if link is None and os.environ.get("GAWIN_WINDOW"):
            link = socket.socket(socket.AF_UNIX); link.connect("\0" + os.environ["GAWIN_WINDOW"]); p = receive(); screen["scale"] = p[6]; packets.append(p)
    def get(n):
        b = b""
        while len(b) < n:
            x = link.recv(n - len(b))
            if not x: os._exit(0)
            b += x
        return b
    def receive(): p = struct.unpack("<4i3fi", get(32)); return p[:7] + (get(p[7]).decode(),)
    def tell(what, a=0, b=0, s=""): t = s.encode(); link.sendall(struct.pack("<5i", what, a, b, 0, len(t)) + t)
    def answer(*what):
        tell(*what)
        while True:
            p = receive()
            if p[0] == 201: return p
            packets.append(p)
    def call(o, sel, ints=(), floats=()):
        if o is None or (o.cls, sel) not in methods: return None
        s = next(a for a, n in sels.items() if n == sel); return guest(methods[o.cls, sel], [ref(o), s, *ints], floats)
    def main_window(): return once.get("window")
    def translate():
        win = main_window()
        if win is None or not packets: return
        p = packets.pop(0); k, key, fl, button, x, y, wheel, s = p; view = win.has.get("view"); sc = screen["scale"]; flags = (fl & 1) << 17 | (fl & 2) << 19 | (fl & 4) << 17
        pos = (x / sc, win.h - y / sc); e = lambda t, **kw: queue.append(Obj("NSEvent", type=t, flags=flags, pos=pos, win=win, **kw))
        if k in (0, 1):
            c = CONTROL.get(key) or (chr(96 + key) if 1 <= key <= 26 else chr(47 + key - 26) if key <= 36 else chr(0xf700 + key))
            if fl & 1 and key <= 26: c = c.upper()
            typed = ""
            if k == 0 and not fl & 2:
                if not packets and select.select([link], [], [], .05)[0]: packets.append(receive())
                if packets and packets[0][0] == 2: typed = packets.pop(0)[7]
            e(10 + k, code=CODES.get(key, 200), chars=c, typed=typed, again=fl & 8)
        elif k == 2:                                             # from an input method: first unfinished, then as it is
            t = ref(ns(s)); r1 = [(0, 0), ((1 << 63) - 1, 0)]
            call(view, "setMarkedText:selectedRange:replacementRange:", [t] + r1)
            if call(view, "hasMarkedText")[0] & 255 != 1: die("nothing is marked")
            at = call_rect(view); 
            if not (at[0] > 100 and at[1] > 100): die(f"the list of choices is at {at}")
            call(view, "insertText:replacementRange:", [t, (1 << 63) - 1, 0])
            if call(view, "hasMarkedText")[0] & 255 != 0: die("still marked")
            queue.append(Obj("NSEvent", type=15, flags=0, pos=(0, 0), win=None))
        elif k == 3: e(6 if held[0] else 5)
        elif k in (4, 5): held[0] = k == 4; e({(4, 0): 1, (5, 0): 2, (4, 1): 3, (5, 1): 4}[k, button])
        elif k == 7: e(22, dy=wheel)
        elif k == 8:
            nw, nh = key / sc, fl / sc
            if (nw, nh) != (win.w, win.h): win.w, win.h = nw, nh; call(win.delegate, "windowDidResize:", [0])
        elif k == 11 and win.delegate: call(win.delegate, "windowShouldClose:", [ref(win)])
        elif k == 12: queue.append(Obj("NSEvent", type=15, flags=0, pos=(0, 0), win=None)); info = Obj("drag", paths=[s]); call(view, "performDragOperation:", [ref(info)])
    def call_rect(view):
        sel = "firstRectForCharacterRange:actualRange:"
        if not x64: return call(view, sel, [0, 0, 0])[1]
        out = alloc(64); s = next(a for a, n in sels.items() if n == sel); guest(methods[view.cls, sel], [out, ref(view), s, 0, 0, 0]); return struct.unpack("<4d", rd(out, 32))
    HOW = {1: "mouseDown:", 2: "mouseUp:", 3: "rightMouseDown:", 4: "rightMouseUp:", 5: "mouseMoved:", 6: "mouseDragged:", 10: "keyDown:", 22: "scrollWheel:"}
    def show(img, win):
        W, H, data = img.w, img.h, img.has["from"].has["data"].bytes
        if (W, H) != (round(win.w * screen["scale"]), round(win.h * screen["scale"])): return
        b = bytearray(data); b[0::4], b[2::4] = data[2::4], data[0::4]; b[3::4] = b"\xff" * (W * H)
        with open(os.environ["GAWIN_WINDOW_PIXELS"], "r+b") as f: f.write(b)
        tell(2, W, H)

    # ---- the methods
    def send(o, sel, a):
        c = o.cls; n = o.name if c == "class" else None
        if sel == "alloc": return Obj(n)
        if sel in ("init", "initWithRect:options:owner:userInfo:", "initWithCGImage:size:"): return o
        if sel == "retain": return keep(o)
        if sel == "release": return drop(o)
        if sel == "autorelease": return auto(o)
        if sel == "initWithBytes:length:encoding:": o.s = rd(a[0], a[1]).decode() if a[1] else ""; return o
        if n == "NSArray" and sel == "arrayWithObject:": x = auto(Obj("NSArray")); x.has["l"] = [keep(a[0])]; return x
        if n in ("NSArray", "NSMutableArray") and sel == "array": x = auto(Obj("NSArray")); x.has["l"] = []; return x
        if sel == "addObject:": o.has["l"].append(keep(a[0])); return
        if sel == "count": return len(o.has["l"])
        if sel == "objectAtIndex:": return o.has["l"][a[0]]
        if sel == "length": return len(text(o).encode("utf-16-le")) // 2
        if sel == "UTF8String":
            t = text(o).encode() + b"\0"
            if guest_text[1] + len(t) > 1 << 20: guest_text[1] = 0
            at = guest_text[0] + guest_text[1]; mu.mem_write(at, t); guest_text[1] += len(t); return at
        if sel == "isKindOfClass:": return int(o.cls == a[0].name) | 0xffffff00                     # (only the low byte counts)
        if n == "NSEvent": return auto(Obj("NSEvent", type=a[0], flags=0, pos=(0, 0), win=None, one=a[7]))
        if sel == "postEvent:atStart:": queue.append(keep(a[0])); return
        if c == "NSEvent":
            if sel == "data1": return getattr(o, "one", 0)
            if sel == "type": return o.type
            if sel == "modifierFlags": return o.flags
            if sel == "locationInWindow": return o.pos
            if sel == "window": return o.win
            if sel == "scrollingDeltaY": return o.dy
            if sel == "hasPreciseScrollingDeltas": return 0
            if sel == "charactersIgnoringModifiers" and o.type != 12: return ns(o.chars)
            if sel == "keyCode": return o.code
            if sel == "isARepeat" and o.type != 12: return int(bool(o.again))
            die(f"an event of type {o.type} has no {sel}")
        if n == "NSApplication": connect(); return single("app")
        if n in ("NSUserDefaults", "NSPasteboard") : return single(n)
        if n == "NSDictionary": x = auto(Obj(n)); x.has["l"] = [keep(a[0]), keep(a[1])]; return x
        if n == "NSCursor" or c == "cursor": return single("cursor") if sel != "set" else None
        if n == "NSDate": return auto(Obj("NSDate", ms={"distantFuture": INF, "distantPast": 0}[sel] if not a else a[0] * 1000))
        if n == "CALayer" and sel == "layer": return auto(Obj("CALayer"))
        if n == "CATransaction":
            win = main_window()
            if sel == "flush" and win and win.has.get("view") and win.has["view"].has.get("layer").has.get("contents"): show(win.has["view"].has["layer"].has["contents"], win)
            return
        if c == "app":
            if sel == "nextEventMatchingMask:untilDate:inMode:dequeue:":
                if text(a[2]) != "kCFRunLoopDefaultMode": die("which mode?")
                ms = a[1].ms
                while not queue:
                    if packets: translate(); continue
                    if not select.select([link], [], [], None if ms == INF else ms / 1000)[0]: return None
                    packets.append(receive()); was = ms; ms = 0
                    if packets[-1][0] in (200, 8, 11, 12): translate(); return auto(queue.pop(0)) if queue else auto(Obj("NSEvent", type=15, flags=0, pos=(0, 0), win=None))
                return auto(queue.pop(0))
            if sel == "sendEvent:":
                if a[0].type in HOW and a[0].win: call(a[0].win.has["view"], HOW[a[0].type], [ref(a[0])])
                return
            return own(o, sel, a[0]) if a and isinstance(a[0], Obj) else 1
        if sel == "interpretKeyEvents:":
            e = a[0].has["l"][0]
            if e.typed: call(o, "insertText:replacementRange:", [ref(ns(e.typed)), (1 << 63) - 1, 0])
            else: call(o, "doCommandBySelector:", [next(iter(sels))])
            return
        if c == "NSWindow":
            if sel.startswith("initWith"):
                if a[1:] != [15, 2, 0]: die(f"a window with {a}")
                o.w, o.h, o.delegate = a[0][2], a[0][3], None; once["window"] = o; return o
            if sel == "backingScaleFactor": return screen["scale"]
            if sel == "convertRectToScreen:": return (a[0][0] + 200, a[0][1] + 200, a[0][2], a[0][3])
            if sel == "setContentView:": return own(o, "view", a[0])
            if sel == "setDelegate:": o.delegate = a[0]; return
            if sel == "setContentSize:": o.w, o.h = a[0]; call(o.delegate, "windowDidResize:", [0]); return
            if sel == "setTitle:": tell(1, 0, 0, text(a[0])); return
            if sel == "close": tell(10); once.pop("window"); return
            if sel in ("center", "makeKeyAndOrderFront:", "setReleasedWhenClosed:"): return
            if sel == "makeFirstResponder:": return 1 if call(a[0], "acceptsFirstResponder")[0] & 255 else die("the view does not want the keyboard")
        if (c, "keyDown:") in methods:                            # the class of the program, on top of NSView
            if sel == "initWithFrame:": return o
            if sel == "frame": win = main_window(); return (0, 0, win.w, win.h)
            if sel == "setLayer:": return own(o, "layer", a[0])
            if sel in ("setWantsLayer:",): return
            if sel in ("addTrackingArea:", "registerForDraggedTypes:"): return own(o, sel, a[0])
        if c == "CALayer":
            if sel == "setContents:": return own(o, "contents", a[0])
            if sel == "setContentsScale:": return
            if sel == "setContentsGravity:": return text(a[0]) == "topLeft" or die("which gravity?")
        if c in ("NSMenu", "NSMenuItem"):
            if sel in ("addItem:", "setSubmenu:"): return own(o, sel + str(len(o.has)), a[0])
            if sel.startswith("addItemWithTitle:"): text(a[0]); text(a[2]); return auto(Obj("NSMenuItem"))
        if c == "NSPasteboard":
            if sel == "stringForType:": return ns(answer(6)[7]) if text(a[0]) == "public.utf8-plain-text" else None
            if sel == "clearContents": return 1
            if sel == "setString:forType:": tell(5, 0, 0, text(a[0])); return 1
        if c == "drag": return o if sel == "draggingPasteboard" else (lambda x: (x.has.__setitem__("l", [Obj("NSURL", s=p) for p in o.paths]), x)[1])(auto(Obj("NSArray")))
        if c == "NSUserDefaults": return own(o, "d", a[0]) if sel == "registerDefaults:" else None
        if c == "NSAlert":
            if sel == "runModal": return 1000 + answer(7, int(len(o.has.get("b", [])) > 1), 0, o.t + "\0" + o.i)[3]
            if sel == "addButtonWithTitle:": o.has.setdefault("b", []).append(keep(a[0])); return a[0]
            setattr(o, {"setMessageText:": "t", "setInformativeText:": "i"}[sel], text(a[0])); return
        if n in ("NSOpenPanel", "NSSavePanel"): return auto(Obj("panel", save=n == "NSSavePanel", title="", s="", kinds=None))
        if c == "panel":
            if sel == "runModal": o.s = answer(9 if o.save else 8, 0, 0, o.title + "\0" + o.s)[7]; return int(o.s != "")
            if sel == "URL": return auto(Obj("NSURL", s=o.s))
            if sel == "setTitle:": o.title = text(a[0])
            if sel == "setNameFieldStringValue:": o.s = text(a[0])
            if sel == "setAllowedFileTypes:": o.kinds = [text(x) for x in a[0].has["l"]]; o.kinds == ["txt"] or die(f"kinds {o.kinds}")
            return
        if c == "NSURL": return ns(o.s) if sel == "path" else 1
        die(f"{n or c} has no method {sel} here")

    # ---- the runtime
    def fp(i): return (UC_X86_REG_XMM0 if x64 else UC_ARM64_REG_D0) + i
    def msg(by_address=False):
        first = 1 if by_address else 0
        o = arg(first); name = sels.get(arg(first + 1)) or die("no selector")
        if name not in M: die(f"the method {name} is not known here")
        if (M[name][1] == "R" and x64) != by_address: die(f"{name}: the wrong one of objc_msgSend and objc_msgSend_stret")
        i, f, st = first + 2, 0, mu.reg_read(SP) + 8; a = []; d = lambda: struct.unpack("<d", struct.pack("<Q", mu.reg_read(fp(f)) & (1 << 64) - 1))[0]
        for k in M[name][0]:
            if k == "R" and x64: a.append(struct.unpack("<4d", rd(st, 32))); st += 32; continue
            if k in "dPR":
                v = []
                for _ in range({"d": 1, "P": 2, "R": 4}[k]): v.append(d()); f += 1
                a.append(v[0] if k == "d" else tuple(v)); continue
            v = arg(i); i += 1
            a.append(obj(v) if k == "o" else (v if v < 1 << 63 else v - (1 << 64)) if name.startswith(("setAct", "obj", "set", "act")) else v)
        if name.startswith("initWithContentRect"): a = [a[0]] + [x & 0xffffffff for x in a[1:]]
        kind = M[name][1]
        v = send(obj(o), name, a) if o else None                 # a message to nil does nothing
        if kind == "o": return ref(v)
        if kind in "ib": return v or 0
        v = (v,) if kind == "d" else v if kind in "PR" else ()
        if v is None: v = (0.0,) * 4
        if kind == "R" and x64: w(arg(0), "4d", *v); return arg(0)
        for i, x in enumerate(v): mu.reg_write(fp(i), struct.unpack("<Q", struct.pack("<d", x or 0.0))[0])
        return 0
    names = {}
    def sel():
        n = cstr(arg(0)).decode()
        if n not in names: a = alloc(16); names[n] = a; sels[a] = n
        return names[n]
    def make(): c = class_of(cstr(arg(1)).decode()); return ref(c)
    def method(): methods[obj(arg(0)).name, sels[arg(1)]] = arg(2); cstr(arg(3)); return 1
    def pop():
        i = next((i for i, p in enumerate(pools) if i + 1 == arg(0)), None)
        if i is None: die("this pool is gone")
        while len(pools) > i: [drop(x) for x in pools.pop()]
        return 0
    def set_ivar(): ivars[arg(0), cstr(arg(1))] = arg(2); return 1
    def get_ivar(): w(arg(2), "Q", ivars.get((arg(0), cstr(arg(1))), 0)); return 1
    def cf(cls, **has): o = Obj(cls); [own(o, k, v) for k, v in has.items()]; return o
    def data(): o = Obj("CFData", bytes=rd(arg(1), arg(2))); return ref(o)
    def image():
        r1 = [arg(i) for i in range(6)]
        rest = [r(mu.reg_read(SP) + 8 + 8 * i, "Q") for i in range(5)] if x64 else [arg(6), arg(7)] + [0] * 3
        if r1[2:5] != [8, 32, r1[0] * 4] or rest[0] & 0xffffffff not in (0x2006, 0x2004): die(f"a picture with {r1} {rest}")
        o = cf("CGImage", **{"from": obj(rest[1])}); o.w, o.h = r1[0], r1[1]; obj(r1[5]).cls == "space" or die("no color space"); return ref(o)
    return {
        "objc_getClass": lambda: ref(class_of(cstr(arg(0)).decode())), "objc_getProtocol": lambda: ref(class_of(cstr(arg(0)).decode())), "sel_registerName": sel, "objc_msgSend": msg, "objc_msgSend_stret": lambda: msg(True),
        "objc_allocateClassPair": make, "objc_registerClassPair": lambda: 0, "class_addMethod": method, "class_addProtocol": lambda: 1, "class_addIvar": lambda: 1,
        "object_setInstanceVariable": set_ivar, "object_getInstanceVariable": get_ivar, "objc_autoreleasePoolPush": lambda: pools.append([]) or len(pools), "objc_autoreleasePoolPop": pop,
        "NSApplicationLoad": lambda: 1, "CFDataCreate": data, "CFRelease": lambda: drop(obj(arg(0))) or 0, "CGDataProviderCreateWithCFData": lambda: ref(cf("provider", data=obj(arg(0)))),
        "CGColorSpaceCreateWithName": lambda: text(obj(arg(0))) == "kCGColorSpaceSRGB" and ref(Obj("space")), "CGImageCreate": image,
    }
