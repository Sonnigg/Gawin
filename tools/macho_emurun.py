#!/usr/bin/env python3
"""Run a macOS program (Mach-O, Intel or Apple Silicon) produced by gawinc in the Unicorn emulator.
Only the functions of libSystem that the Gawin runtime and std::os use are there, on top of the host: files and folders are
the host's, posix_spawn starts programs of the host (a Mach-O file runs in a nested emulator). Threads take turns.
A program with windows gets the stand-in for AppKit of macho_appkit.py.
Needs: pip install unicorn lief.     usage: macho_emurun.py program [args]"""
import os, struct, subprocess, sys, time, select
import lief
from unicorn import *
from unicorn.x86_const import *
from unicorn.arm64_const import *

M64 = (1 << 64) - 1
ERRNO = {11: 35, 36: 63, 39: 66, 40: 62, 95: 102, 110: 60, 111: 61}          # Linux -> macOS, where they differ
FONTS = {b"/System/Library/Fonts/" + k: b"/usr/share/fonts/truetype/dejavu/" + v for k, v in {b"SFNS.ttf": b"DejaVuSans.ttf", b"SFNSMono.ttf": b"DejaVuSansMono.ttf",
         b"Supplemental/Arial Bold.ttf": b"DejaVuSans-Bold.ttf", b"Supplemental/Arial Unicode.ttf": b"../../../../lib/none"}.items()}          # what a Mac has, from here
STOP, TRAP, EXIT, THREAD_END, CALL_END = 0x7ffff0000000, 0x7ffff0000000, 0x7ffff000f000, 0x7ffff000f010, 0x7ffff000f020

class Thread:
    def __init__(self, tid): self.tid = tid; self.ctx = None; self.wait = None; self.tsd = {}; self.result = 0

def is_macho(p):
    try: return open(p, "rb").read(4) == b"\xcf\xfa\xed\xfe"
    except OSError: return False

def run(path, args):
    fat = lief.MachO.parse(path)
    b = fat.at(0)
    x64 = b.header.cpu_type == lief.MachO.Header.CPU_TYPE.X86_64
    if not x64 and not b.has_code_signature: sys.exit("macOS on ARM does not start programs without a signature")
    if b.entrypoint == 0: sys.exit("no LC_MAIN")
    libs = [l.name for l in b.libraries]
    if "/usr/lib/libSystem.B.dylib" not in libs: sys.exit("not linked with libSystem")
    mu = Uc(UC_ARCH_X86, UC_MODE_64) if x64 else Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    if not x64: mu.ctl_set_cpu_model(UC_CPU_ARM64_MAX); mu.reg_write(UC_ARM64_REG_CPACR_EL1, 3 << 20)          # (an M1 has the newer atomic instructions)
    page = 0x4000
    for s in b.segments:
        if s.name == "__PAGEZERO" or s.virtual_size == 0: continue
        prot = {1: UC_PROT_READ, 3: UC_PROT_READ | UC_PROT_WRITE, 5: UC_PROT_READ | UC_PROT_EXEC}[int(s.init_protection)]
        a = s.virtual_address & ~0xfff
        mu.mem_map(a, (s.virtual_address + s.virtual_size - a + 0xfff) & ~0xfff, prot)
        mu.mem_write(s.virtual_address, bytes(s.content))
    names = {}
    mu.mem_map(TRAP, 0x10000)
    for x in b.bindings:
        n = x.symbol.name
        if n not in names: names[n] = TRAP + 16 * len(names)
        mu.mem_write(x.address, struct.pack("<Q", (names[n] + x.addend) & M64))
    hooks = {a: n[1:] if n.startswith("_") else n for n, a in names.items()}
    hooks[EXIT] = "(main returned)"; hooks[THREAD_END] = "(thread returned)"; hooks[CALL_END] = "(call returned)"

    # ---- memory
    next_map = [0x300000000]
    def alloc(n):
        n = (n + page - 1) & ~(page - 1); a = next_map[0]; next_map[0] += n + page
        mu.mem_map(a, n); return a
    def rd(a, n): return bytes(mu.mem_read(a, n))
    def cstr(a):
        out = b""
        while True:
            c = rd(a, 1)
            if c == b"\0": return FONTS.get(out, out)
            out += c; a += 1
    def w(a, fmt, *v): mu.mem_write(a, struct.pack("<" + fmt, *v))
    def r(a, fmt): return struct.unpack("<" + fmt, rd(a, struct.calcsize("<" + fmt)))[0]
    ARG = [UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX, UC_X86_REG_R8, UC_X86_REG_R9] if x64 else [UC_ARM64_REG_X0 + i for i in range(8)]
    SP, PC, RES = (UC_X86_REG_RSP, UC_X86_REG_RIP, UC_X86_REG_RAX) if x64 else (UC_ARM64_REG_SP, UC_ARM64_REG_PC, UC_ARM64_REG_X0)
    def arg(i): return mu.reg_read(ARG[i])
    def i32(i): return struct.unpack("<i", struct.pack("<I", arg(i) & 0xffffffff))[0]
    def variadic(i, fixed): return arg(i) if x64 else r(mu.reg_read(SP) + 8 * (i - fixed), "Q")          # Apple Silicon: on the stack
    def ret(v):
        mu.reg_write(RES, v & M64)
        if x64: sp = mu.reg_read(SP); mu.reg_write(PC, r(sp, "Q")); mu.reg_write(SP, sp + 8)
        else: mu.reg_write(PC, mu.reg_read(UC_ARM64_REG_LR))
    def enter(f, a, sp, back):
        for i, x in enumerate(a): mu.reg_write(ARG[i], x & M64)
        sp &= ~15
        if x64: sp -= 8; w(sp, "Q", back); mu.reg_write(UC_X86_REG_RBP, 0)
        else: mu.reg_write(UC_ARM64_REG_LR, back); mu.reg_write(UC_ARM64_REG_FP, 0)
        mu.reg_write(SP, sp); mu.reg_write(PC, f)

    errno_at = alloc(64); mutexes = {}; dirs = {}; procs = {}; actions = {}; cur = [None]; keys = [256]
    def fail(e): w(errno_at, "i", ERRNO.get(e, e)); return -1
    def host(f):
        try: return f()
        except OSError as e: return fail(e.errno)
    def stat(p, out):
        s = os.stat(p); st = bytearray(144)
        struct.pack_into("<iHH", st, 0, s.st_dev & 0x7fffffff, s.st_mode, s.st_nlink); struct.pack_into("<Q", st, 8, s.st_ino)
        struct.pack_into("<qq", st, 48, s.st_mtime_ns // 10**9, s.st_mtime_ns % 10**9); struct.pack_into("<q", st, 96, s.st_size)
        mu.mem_write(out, bytes(st)); return 0
    def open_(p, fl, mode):
        o = fl & 3
        for mac, lin in ((8, os.O_APPEND), (0x200, os.O_CREAT), (0x400, os.O_TRUNC), (0x800, os.O_EXCL), (0x100000, os.O_DIRECTORY)):
            if fl & mac: o |= lin
        if fl & ~(3 | 8 | 0x200 | 0x400 | 0x800 | 0x100000 | 0x1000000): sys.exit(f"open: unknown flags {fl:#x}")
        fd = os.open(p, o, mode); os.set_inheritable(fd, not fl & 0x1000000); return fd
    def spawn():
        acts = actions.get(r(arg(2), "Q"), []); flags = actions.get(r(arg(3), "Q"), 0)
        argv, envp = [], {}
        a = arg(4)
        while r(a, "Q"): argv.append(cstr(r(a, "Q"))); a += 8
        a = arg(5)
        while r(a, "Q"): k, _, v = cstr(r(a, "Q")).partition(b"="); envp[k] = v; a += 8
        fds = {} if flags & 0x4000 else {i: i for i in range(3)}
        cwd = None; opened = []
        for x in acts:
            if x[0] == "dup2": fds[x[2]] = x[1]
            elif x[0] == "inherit": fds[x[1]] = x[1]
            elif x[0] == "open": f = open_(x[2], x[3], x[4]); opened.append(f); fds[x[1]] = f
            elif x[0] == "chdir": cwd = x[1]
        p = cstr(arg(1))
        try:
            if is_macho(os.path.join(os.fsdecode(cwd or b"."), os.fsdecode(p))):
                full = os.path.abspath(os.path.join(os.fsdecode(cwd or b"."), os.fsdecode(p)))
                cmd = [sys.executable, os.path.abspath(__file__), full] + argv[1:]; exe = None
            else: cmd, exe = argv, p
            q = subprocess.Popen(cmd, executable=exe, env=envp, cwd=cwd, stdin=fds.get(0), stdout=fds.get(1), stderr=fds.get(2))
        except OSError as e: return ERRNO.get(e.errno, e.errno)
        finally:
            for f in opened: os.close(f)
        procs[q.pid] = q; w(arg(0), "i", q.pid); return 0
    def waitpid():
        q = procs.get(i32(0))
        if q is None: return fail(10)
        c = q.wait(); w(arg(1), "i", c << 8 if c >= 0 else -c); return q.pid
    def sel():
        t = r(arg(4), "q") + r(arg(4) + 8, "q") / 1e6
        ok = bool(r(arg(1), "I") & 1) and bool(select.select([0], [], [], t)[0]); w(arg(1), "I", int(ok)); return int(ok)
    def poll_():
        n = i32(1); p = select.poll(); at = {}
        for i in range(n):
            fd, ev = r(arg(0) + 8 * i, "i"), r(arg(0) + 8 * i + 4, "H"); w(arg(0) + 8 * i + 6, "H", 0)
            if fd >= 0: p.register(fd, ev); at[fd] = i
        got = p.poll(i32(2) if i32(2) >= 0 else None)
        for fd, ev in got: w(arg(0) + 8 * at[fd] + 6, "H", ev)
        return len(got)
    def readdir():
        d = dirs[arg(0)]
        if not d["left"]: return 0
        n, kind = d["left"].pop(0); rec = struct.pack("<QQHHB", 1, 0, 21 + len(n) + 1, len(n), kind) + n + b"\0"
        mu.mem_write(d["at"], rec); return d["at"]
    def opendir():
        p = cstr(arg(0)); l = [(b".", 4), (b"..", 4)]
        for e in os.scandir(p): l.append((e.name, 10 if e.is_symlink() else 4 if e.is_dir() else 8))
        a = alloc(2048); dirs[a] = {"left": l, "at": a}; return a
    def getcwd():
        c = os.getcwdb() + b"\0"
        if len(c) > arg(1): fail(34); return 0
        mu.mem_write(arg(0), c); return arg(0)
    def realpath():
        p = os.path.realpath(cstr(arg(0)))
        if not os.path.exists(p): fail(2); return 0
        mu.mem_write(arg(1), p + b"\0"); return arg(1)
    def exe_path():
        p = os.fsencode(os.path.abspath(path)) + b"\0"
        if len(p) > r(arg(1), "I"): w(arg(1), "I", len(p)); return -1
        mu.mem_write(arg(0), p); return 0
    def act(*x): actions[r(arg(0), "Q")].append(x); return 0
    def init(v):
        h = 0x1000 + len(actions) * 8; actions[h] = v; w(arg(0), "Q", h); return 0
    def setflags(): actions[r(arg(0), "Q")] = arg(1) & 0xffff; return 0
    def clock_gettime(): t = time.time_ns(); w(arg(1), "qq", t // 10**9, t % 10**9); return 0
    def key_create(): keys[0] += 1; w(arg(0), "Q", keys[0]); return 0
    def setspecific(): cur[0].tsd[arg(0)] = arg(1); return 0
    def mmap():
        if (i32(2), i32(3), i32(4)) != (3, 0x1002, -1): sys.exit("mmap: arguments that no Mac expects")
        return alloc(arg(1))
    def munmap():
        mu.mem_unmap(arg(0), (arg(1) + page - 1) & ~(page - 1)); return 0
    def flock():
        import fcntl
        fcntl.flock(i32(0), i32(1)); return 0
    def write():
        return os.write(i32(0), rd(arg(1), arg(2)))
    def read():
        d = os.read(i32(0), arg(2)); mu.mem_write(arg(1), d); return len(d)
    def pipe():
        a, c = os.pipe(); w(arg(0), "ii", a, c); return 0
    F = {
        "write": write, "read": read, "mmap": mmap, "munmap": munmap, "__error": lambda: errno_at,
        "open": lambda: open_(cstr(arg(0)), i32(1), variadic(2, 2) & 0xffff), "lseek": lambda: os.lseek(i32(0), struct.unpack("<q", struct.pack("<Q", arg(1)))[0], i32(2)),
        "unlink": lambda: os.unlink(cstr(arg(0))) or 0, "mkdir": lambda: os.mkdir(cstr(arg(0)), arg(1) & 0xffff) or 0, "rmdir": lambda: os.rmdir(cstr(arg(0))) or 0,
        "rename": lambda: os.rename(cstr(arg(0)), cstr(arg(1))) or 0, "stat$INODE64" if x64 else "stat": lambda: stat(cstr(arg(0)), arg(1)),
        "readdir$INODE64" if x64 else "readdir": readdir, "closedir": lambda: dirs.pop(arg(0)) and 0, "getcwd": getcwd, "realpath": realpath, "_NSGetExecutablePath": exe_path,
        "clock_gettime_nsec_np": lambda: time.monotonic_ns(), "clock_gettime": clock_gettime, "nanosleep": lambda: time.sleep(r(arg(0), "q") + r(arg(0) + 8, "q") / 1e9) or 0,
        "select": sel, "poll": poll_, "pipe": pipe, "waitpid": waitpid, "flock": flock, "isatty": lambda: int(os.isatty(i32(0))),
        "getpid": os.getpid, "abs": lambda: abs(i32(0)), "toupper": lambda: ord(chr(arg(0)).upper()),
        "getentropy": lambda: fail(5) if arg(1) > 256 else mu.mem_write(arg(0), os.urandom(arg(1))) or 0, "posix_spawn": spawn,
        "posix_spawnattr_init": lambda: init(0), "posix_spawnattr_setflags": setflags, "posix_spawnattr_destroy": lambda: 0,
        "posix_spawn_file_actions_init": lambda: init([]), "posix_spawn_file_actions_destroy": lambda: 0,
        "posix_spawn_file_actions_adddup2": lambda: act("dup2", i32(1), i32(2)), "posix_spawn_file_actions_addinherit_np": lambda: act("inherit", i32(1)),
        "posix_spawn_file_actions_addopen": lambda: act("open", i32(1), cstr(arg(2)), i32(3), arg(4) & 0xffff), "posix_spawn_file_actions_addchdir_np": lambda: act("chdir", cstr(arg(1))),
        "pthread_key_create": key_create, "pthread_setspecific": setspecific, "pthread_getspecific": lambda: cur[0].tsd.get(arg(0), 0),
        "pthread_mutex_init": lambda: mutexes.__setitem__(arg(0), None) or 0, "pthread_cond_init": lambda: 0, "pthread_attr_init": lambda: 0,
        "pthread_attr_setstacksize": lambda: 0, "pthread_attr_destroy": lambda: 0, "sysconf": lambda: os.cpu_count() if i32(0) == 58 else sys.exit("sysconf"),
    }
    import socket
    AF = {2: socket.AF_INET, 30: socket.AF_INET6}; held = {}          # sockets of the host; addresses begin with their length on a Mac
    def address(a):
        fam = rd(a + 1, 1)[0]; port = struct.unpack(">H", rd(a + 2, 2))[0]
        return (socket.inet_ntop(AF[fam], rd(a + 4, 4)), port) if fam == 2 else (socket.inet_ntop(AF[fam], rd(a + 8, 16)), port)
    def put_address(a, n_at, sa):
        if not a: return
        v6 = ":" in sa[0]; b = bytes([28 if v6 else 16, 30 if v6 else 2]) + struct.pack(">H", sa[1]) + (b"\0" * 4 + socket.inet_pton(AF[30], sa[0]) + b"\0" * 4 if v6 else socket.inet_pton(AF[2], sa[0]) + b"\0" * 8)
        mu.mem_write(a, b); w(n_at, "I", len(b))
    def keep(k): held[k.fileno()] = k; return k.fileno()
    def setsockopt():
        lev, name = i32(1), i32(2)
        if lev == 0xffff:
            if name == 0x1022: return 0                         # SO_NOSIGPIPE
            if name in (0x1005, 0x1006): held[i32(0)].setsockopt(1, {0x1005: 21, 0x1006: 20}[name], struct.pack("qq", r(arg(3), "q"), r(arg(3) + 8, "i"))); return 0
            if name in (4, 8): held[i32(0)].setsockopt(1, {4: 2, 8: 9}[name], r(arg(3), "i")); return 0
            sys.exit(f"setsockopt {name:#x}")
        held[i32(0)].setsockopt(lev, name, r(arg(3), "i")); return 0
    def accept(): k, sa = held[i32(0)].accept(); put_address(arg(1), arg(2), sa); return keep(k)
    def close(): k = held.pop(i32(0), None); (k.close() if k else os.close(i32(0))); return 0
    def getaddrinfo():                                          # a list of: flags, family, kind, protocol, length, name, address, next
        family = r(arg(2) + 4, "i") if arg(2) else 0
        try: l = socket.getaddrinfo(cstr(arg(0)).decode(), None, {0: 0, 2: 2, 30: 10}[family], socket.SOCK_STREAM)
        except socket.gaierror: return 8
        last = 0
        for fam, kind, proto, _, sa in reversed(l):
            a = alloc(256); n = a + 120; put_address(a + 128, n, sa); mu.mem_write(a, struct.pack("<4iI4xQQQ", 0, 30 if fam == 10 else 2, kind, proto, r(n, "I"), 0, a + 128, last)); last = a
        w(arg(3), "Q", last); return 0
    F.update({
        "getaddrinfo": getaddrinfo, "freeaddrinfo": lambda: 0,
        "socket": lambda: keep(socket.socket(AF[i32(0)], {1: socket.SOCK_STREAM, 2: socket.SOCK_DGRAM}[i32(1)])), "connect": lambda: held[i32(0)].connect(address(arg(1))) or 0,
        "bind": lambda: held[i32(0)].bind(address(arg(1))) or 0, "listen": lambda: held[i32(0)].listen(i32(1)) or 0, "accept": accept, "close": close, "setsockopt": setsockopt,
        "getsockname": lambda: put_address(arg(1), arg(2), held[i32(0)].getsockname()) or 0,
    })
    def guest(f, ints, floats=()):                               # calls a function of the program, for a callback; returns its registers
        before = mu.context_save(); regs, rest = [], []
        for x in ints:                                           # a tuple: a struct, which goes into registers as a whole or not at all
            x = x if isinstance(x, tuple) else (x,); (regs if len(regs) + len(x) <= len(ARG) else rest).extend(x)
        sp = (mu.reg_read(SP) - 1024 & ~15) - 16 * (len(rest) + 1 >> 1); w(sp, f"{len(rest)}Q", *rest); enter(f, regs, sp, CALL_END)
        for i, x in enumerate(floats): mu.reg_write((UC_X86_REG_XMM0 if x64 else UC_ARM64_REG_D0) + i, struct.unpack("<Q", struct.pack("<d", x))[0])
        while True:
            mu.emu_start(mu.reg_read(PC), STOP - 16); n = hooks.get(mu.reg_read(PC))
            if n is None: sys.exit(f"stopped at {mu.reg_read(PC):#x}")
            if n == "(call returned)": break
            if n == "_exit": sys.stdout.flush(); os._exit(arg(0) & 0xff)
            if n == "pthread_mutex_lock": mutexes[arg(0)] = cur[0]; ret(0)
            elif n == "pthread_mutex_unlock": mutexes[arg(0)] = None; ret(0)
            else: ret(host(F[n]))
        out = mu.reg_read(RES), [struct.unpack("<d", struct.pack("<Q", mu.reg_read((UC_X86_REG_XMM0 if x64 else UC_ARM64_REG_D0) + i) & M64))[0] for i in range(4)]
        mu.context_restore(before); return out
    if any("libobjc" in l for l in libs):
        import macho_appkit
        F.update(macho_appkit.functions(x64, mu, rd, w, r, cstr, alloc, arg, i32, guest, SP))
    POINTERS = {"opendir$INODE64" if x64 else "opendir": opendir}          # these answer null, not -1

    # ---- the program and its threads
    stack = alloc(8 << 20); top = (stack + (8 << 20)) - 0x10000
    strings = alloc(1 << 20); at = [strings]
    def text(s): a = at[0]; mu.mem_write(a, s + b"\0"); at[0] += len(s) + 1; return a
    def table(l): ps = [text(s) for s in l]; at[0] = (at[0] + 7) & ~7; a = at[0]; mu.mem_write(a, b"".join(struct.pack("<Q", p) for p in ps + [0])); at[0] += 8 * len(ps) + 8; return a
    argv = table([os.fsencode(path)] + [os.fsencode(a) for a in args])
    envp = table([k + b"=" + v for k, v in os.environb.items()])
    threads = [Thread(1)]; cur[0] = threads[0]; all_threads = {1: threads[0]}; count = [1]
    enter(b.entrypoint, [len(args) + 1, argv, envp, 0], top, EXIT)
    threads[0].ctx = mu.context_save()
    mu.hook_add(UC_HOOK_CODE, lambda uc, a, n, u: uc.emu_stop(), begin=TRAP, end=TRAP + 0xffff)
    turn = 0
    while True:
        ready = [t for t in threads if t.wait is None]
        if not ready: sys.stderr.write("all threads wait for each other\n"); return 99
        t = ready[turn % len(ready)]; turn += 1; cur[0] = t
        mu.context_restore(t.ctx)
        many = len(threads) > 1
        for _ in range(64 if many else 1 << 62):
            pc = mu.reg_read(PC)
            if pc not in hooks:
                try: mu.emu_start(pc, STOP - 16, count=20000 if many else 0)
                except UcError as e:
                    sys.stdout.flush(); sys.stderr.write(f"crash: {e} at {mu.reg_read(PC):#x} (thread {t.tid})\n"); return 139
                pc = mu.reg_read(PC)
                if pc not in hooks:
                    if many: break                             # the next one's turn
                    sys.stderr.write(f"stopped at {pc:#x}\n"); return 139
            n = hooks[pc]
            if n == "_exit": return arg(0) & 0xff
            if n == "(main returned)": return mu.reg_read(RES) & 0xff
            if n == "pthread_create":
                count[0] += 1; new = Thread(count[0]); w(arg(0), "Q", new.tid); f, a = arg(2), arg(3); ret(0)
                t.ctx = mu.context_save(); st = alloc(2 << 20); enter(f, [a], st + (2 << 20) - 64, THREAD_END); new.ctx = mu.context_save()
                threads.append(new); all_threads[new.tid] = new; mu.context_restore(t.ctx); many = True; break
            if n == "(thread returned)": t.wait = "over"; threads.remove(t); [setattr(o, "wait", None) for o in threads if o.wait == ("join", t.tid)]; break
            if n == "pthread_join":
                o = all_threads[arg(0)]; ret(0)
                if o.wait != "over": t.wait = ("join", o.tid); break
                continue
            if n == "pthread_mutex_lock":
                m = arg(0)
                if m not in mutexes: sys.exit("a mutex that was never made")
                if mutexes[m] is None: mutexes[m] = t; ret(0); continue
                t.wait = ("mutex", m); break                   # it comes here again when it is free
            if n == "pthread_mutex_unlock":
                m = arg(0)
                if mutexes.get(m) is not t: sys.exit("unlock of somebody else's mutex")
                mutexes[m] = None; [setattr(o, "wait", None) for o in threads if o.wait == ("mutex", m)]; ret(0); continue
            if n == "pthread_cond_wait":                        # gives the mutex back, waits, and then locks it again
                c, m = arg(0), arg(1)
                if mutexes.get(m) is not t: sys.exit("cond_wait without the mutex")
                mutexes[m] = None; [setattr(o, "wait", None) for o in threads if o.wait == ("mutex", m)]
                mu.reg_write(ARG[0], m); mu.reg_write(PC, names["_pthread_mutex_lock"]); t.wait = ("cond", c); break
            if n == "pthread_cond_broadcast": c = arg(0); [setattr(o, "wait", None) for o in threads if o.wait == ("cond", c)]; ret(0); continue
            if n in POINTERS:
                v = host(POINTERS[n]); ret(0 if v == -1 else v); continue
            if many and n in ("accept", "read") and i32(0) in held and not select.select([held[i32(0)]], [], [], .001)[0]: break          # it would wait: the others first
            if n not in F: sys.stderr.write(f"macho_emurun: libSystem function '{n}' is not emulated\n"); return 98
            ret(host(F[n]))
        if t.wait != "over": t.ctx = mu.context_save()

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    rc = run(sys.argv[1], sys.argv[2:])
    sys.stdout.flush(); os._exit(rc)
