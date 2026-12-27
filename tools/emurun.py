#!/usr/bin/env python3
"""Run a static Linux ELF (arm, arm64, x86, x64) in the Unicorn CPU emulator with a tiny syscall layer.
Used by the Gawin test-suite to execute cross-compiled binaries on a host without qemu.
Files, folders and pipes are the host's. clone(SIGCHLD) + execve start the program on the host (an ELF of another
architecture runs in a nested emulator): the emulator saves the CPU state at the clone, follows the child's path to
its execve (dup3 / chdir are recorded), starts the program there and resumes the parent with its pid."""
import sys, struct, os, time, select, subprocess, shutil
from elftools.elf.elffile import ELFFile
from unicorn import *
from unicorn.arm_const import *
from unicorn.arm64_const import *
from unicorn.x86_const import *

def run(path, args, stdin_data=b""):
    f = open(path, 'rb'); elf = ELFFile(f)
    m = elf['e_machine']
    cfg = {'EM_ARM': (UC_ARCH_ARM, UC_MODE_ARM, 32), 'EM_AARCH64': (UC_ARCH_ARM64, UC_MODE_ARM, 64),
           'EM_386': (UC_ARCH_X86, UC_MODE_32, 32), 'EM_X86_64': (UC_ARCH_X86, UC_MODE_64, 64)}[m]
    arch, mode, bits = cfg
    mu = Uc(arch, mode)
    PAGE = 0x1000
    for seg in elf.iter_segments():
        if seg['p_type'] != 'PT_LOAD': continue
        va = seg['p_vaddr']; sz = seg['p_memsz']
        lo = va & ~(PAGE - 1); hi = (va + sz + PAGE - 1) & ~(PAGE - 1)
        try: mu.mem_map(lo, hi - lo)
        except UcError: pass
        mu.mem_write(va, seg.data())
    stack_top = 0x7ff00000 if bits == 32 else 0x7fff00000000
    STK = 0x800000
    mu.mem_map(stack_top - STK, STK)
    # argv strings + argc/argv/envp/auxv
    argv = [path.encode()] + [a.encode() for a in args]
    sp = stack_top - 0x1000; ptrs = []
    for a in reversed(argv):
        sp -= len(a) + 1; mu.mem_write(sp, a + b"\0"); ptrs.insert(0, sp)
    sp &= ~15
    w = bits // 8
    pk = '<I' if bits == 32 else '<Q'
    envs = []
    for k, v in list(os.environ.items())[:64]:
        e = (k + '=' + v).encode()
        sp -= len(e) + 1; mu.mem_write(sp, e + b"\0"); envs.append(sp)
    sp &= ~15
    words = [len(argv)] + ptrs + [0] + envs + [0] + [0, 0]
    sp -= w * len(words); sp &= ~15
    for i, x in enumerate(words): mu.mem_write(sp + i * w, struct.pack(pk, x))
    brk = {'next': 0x10000000 if bits == 32 else 0x200000000000}
    out = {'rc': None}
    stdin = {'buf': stdin_data}
    child = {'ctx': None, 'fds': {}, 'cwd': None}      # set between a clone and the child's execve / exit
    procs = {}                                        # fake pid -> Popen, or an exit status (int)
    dirs = {}                                         # fd of an open folder -> entries not yet returned (None: not read)
    nextpid = [4000]
    SPREG = {'EM_X86_64': UC_X86_REG_RSP, 'EM_386': UC_X86_REG_ESP, 'EM_AARCH64': UC_ARM64_REG_SP, 'EM_ARM': UC_ARM_REG_SP}[m]
    PCREG = {'EM_X86_64': UC_X86_REG_RIP, 'EM_386': UC_X86_REG_EIP, 'EM_AARCH64': UC_ARM64_REG_PC, 'EM_ARM': UC_ARM_REG_PC}[m]
    def do_sys(nr, a):
        # a: list of args
        names = {'EM_X86_64': {1: 'write', 0: 'read', 9: 'mmap', 11: 'munmap', 231: 'exit', 60: 'exit', 257: 'openat', 3: 'close', 8: 'lseek', 263: 'unlinkat', 258: 'mkdirat', 228: 'clock_gettime', 35: 'nanosleep', 79: 'getcwd', 39: 'getpid',
                               16: 'ioctl', 332: 'statx', 316: 'renameat2', 217: 'getdents64', 267: 'readlinkat', 293: 'pipe2', 292: 'dup3', 56: 'clone', 59: 'execve', 61: 'wait4', 80: 'chdir', 271: 'ppoll', 73: 'flock', 318: 'getrandom'},
                 'EM_386': {4: 'write', 3: 'read', 90: 'mmap', 91: 'munmap', 252: 'exit', 1: 'exit', 295: 'openat', 6: 'close', 19: 'lseek', 301: 'unlinkat', 296: 'mkdirat', 265: 'clock_gettime', 162: 'nanosleep', 183: 'getcwd', 20: 'getpid',
                            54: 'ioctl', 383: 'statx', 353: 'renameat2', 220: 'getdents64', 305: 'readlinkat', 331: 'pipe2', 330: 'dup3', 120: 'clone', 11: 'execve', 114: 'wait4', 12: 'chdir', 309: 'ppoll', 143: 'flock', 355: 'getrandom'},
                 'EM_AARCH64': {64: 'write', 63: 'read', 222: 'mmap', 215: 'munmap', 94: 'exit', 93: 'exit', 56: 'openat', 57: 'close', 62: 'lseek', 35: 'unlinkat', 34: 'mkdirat', 113: 'clock_gettime', 101: 'nanosleep', 17: 'getcwd', 172: 'getpid',
                                29: 'ioctl', 291: 'statx', 276: 'renameat2', 61: 'getdents64', 78: 'readlinkat', 59: 'pipe2', 24: 'dup3', 220: 'clone', 221: 'execve', 260: 'wait4', 49: 'chdir', 73: 'ppoll', 32: 'flock', 278: 'getrandom'},
                 'EM_ARM': {4: 'write', 3: 'read', 192: 'mmap', 91: 'munmap', 248: 'exit', 1: 'exit', 322: 'openat', 6: 'close', 19: 'lseek', 328: 'unlinkat', 323: 'mkdirat', 263: 'clock_gettime', 162: 'nanosleep', 183: 'getcwd', 20: 'getpid',
                            54: 'ioctl', 397: 'statx', 382: 'renameat2', 217: 'getdents64', 332: 'readlinkat', 359: 'pipe2', 358: 'dup3', 120: 'clone', 11: 'execve', 114: 'wait4', 12: 'chdir', 336: 'ppoll', 143: 'flock', 384: 'getrandom'}}[m]
        n = names.get(nr)
        M = (1 << bits) - 1
        def cstr(addr):
            b = b''
            while True:
                c = bytes(mu.mem_read(addr, 1)); addr += 1
                if c == b'\0': return b.decode()
                b += c
        def sg(x):   # sign-extend a register value
            return x - (1 << bits) if x >> (bits - 1) else x
        def rd(addr, size): return bytes(mu.mem_read(addr, size))
        def ptrs_at(addr):                  # a NULL-terminated array of C strings
            res = []
            while True:
                p = struct.unpack(pk, rd(addr, w))[0]; addr += w
                if p == 0: return res
                res.append(cstr(p))
        def back_to_parent(status):         # the child is done (exec'd or exited): resume the parent after its clone
            pid = nextpid[0]; nextpid[0] += 1
            procs[pid] = status
            # a PC written in a system-call hook is not always honoured (ARM resumes after the svc): stop here and
            # restart at the clone, with the parent's registers and the child's pid as the clone's result
            child['resume'] = (child['ctx'], child['pc'], pid, child['stack'])
            child['ctx'] = None; child['fds'] = {}; child['cwd'] = None
            # stop before the child's next instruction (emu_stop alone lets it run on into the parent's code)
            child['halt'] = mu.hook_add(UC_HOOK_CODE, lambda uc, addr, size, ud: uc.emu_stop())
            mu.emu_stop()
            return pid
        if child.get('resume'):             # stopping to resume the parent: the child's remaining steps do nothing
            mu.emu_stop(); return 0
        if child['ctx'] is not None:        # ---- the path of a forked child up to its execve
            if n == 'dup3': child['fds'][a[1]] = a[0]; return a[1]
            if n == 'chdir':
                d = cstr(a[0])
                if not os.path.isdir(os.path.join(child['cwd'] or '.', d)): return -2 & M
                child['cwd'] = os.path.join(child['cwd'] or os.getcwd(), d); return 0
            if n == 'execve':
                prog = cstr(a[0]); av = ptrs_at(a[1]); env = dict(e.split('=', 1) for e in ptrs_at(a[2]) if '=' in e)
                if not os.path.isfile(prog): return -2 & M
                hdr = open(prog, 'rb').read(20)
                cmd = [prog] + av[1:]
                if hdr[:4] == b'\x7fELF' and struct.unpack('<H', hdr[18:20])[0] != 62:     # not x86-64: emulate it too
                    cmd = [sys.executable, os.path.abspath(__file__), prog] + av[1:]
                fds = child['fds']
                sys.stdout.flush(); sys.stderr.flush()
                pop = subprocess.Popen(cmd, cwd=child['cwd'], env=env, stdin=subprocess.DEVNULL,
                                       stdout=fds.get(1), stderr=fds.get(2), close_fds=True)
                pid = back_to_parent(None); procs[pid] = pop; return pid
            if n == 'exit': return back_to_parent((a[0] & 0xff) << 8)
            if n == 'openat': return os.open(cstr(a[1]), a[2] & 0xffffffff, a[3] & 0xffff)
            if n == 'write' and a[0] > 2: return os.write(a[0], rd(a[1], a[2]))
            print("unhandled syscall in a child", nr, file=sys.stderr); return -38 & M
        try:
            if n == 'openat':
                fl = a[2] & 0xffffffff
                if m in ('EM_ARM', 'EM_AARCH64') and fl & 0x4000: fl = (fl & ~0x4000) | os.O_DIRECTORY   # ARM's O_DIRECTORY
                fd = os.open(cstr(a[1]), fl, a[3] & 0xffff)
                if os.path.isdir(cstr(a[1])): dirs[fd] = None
                return fd
            if n == 'close': dirs.pop(a[0], None); os.close(a[0]); return 0
            if n == 'statx':
                st = os.stat(cstr(a[1]))
                buf = bytearray(256)
                struct.pack_into('<H', buf, 28, st.st_mode & 0xffff)
                struct.pack_into('<Q', buf, 40, st.st_size)
                struct.pack_into('<qI', buf, 112, st.st_mtime_ns // 10**9, st.st_mtime_ns % 10**9)
                mu.mem_write(a[4], bytes(buf)); return 0
            if n == 'getrandom': mu.mem_write(a[0], os.urandom(a[1])); return a[1]
            if n == 'renameat2': os.rename(cstr(a[1]), cstr(a[3])); return 0
            if n == 'getdents64':
                if a[0] not in dirs: return -20 & M
                if dirs[a[0]] is None: dirs[a[0]] = ['.', '..'] + os.listdir(a[0])
                buf = b''
                while dirs[a[0]]:
                    name = dirs[a[0]][0].encode()
                    full = name if name in (b'.', b'..') else name
                    reclen = (19 + len(name) + 1 + 7) & ~7
                    if len(buf) + reclen > a[2]: break
                    dirs[a[0]].pop(0)
                    try: kind = 4 if name in (b'.', b'..') or os.path.isdir(os.path.join('/proc/self/fd/%d' % a[0], name.decode())) else 8
                    except OSError: kind = 0
                    buf += struct.pack('<QqHB', 1, 0, reclen, kind) + full + b'\0' * (reclen - 19 - len(full))
                mu.mem_write(a[1], buf); return len(buf)
            if n == 'readlinkat':
                pth = cstr(a[1])
                tgt = os.path.abspath(path) if pth == '/proc/self/exe' else os.readlink(pth)
                d = tgt.encode()[:a[3]]; mu.mem_write(a[2], d); return len(d)
            if n == 'pipe2':
                r, wfd = os.pipe2(a[1] & 0xffffffff); mu.mem_write(a[0], struct.pack('<2i', r, wfd)); return 0
            if n == 'dup3': os.dup2(a[0], a[1]); return a[1]
            if n == 'clone':
                child['ctx'] = mu.context_save(); child['pc'] = mu.reg_read(PCREG); child['fds'] = {}; child['cwd'] = None
                if m == 'EM_X86_64' and bytes(mu.mem_read(child['pc'], 2)) == b'\x0f\x05': child['pc'] += 2   # at the syscall itself
                # the child's calls overwrite the stack below the parent's frame (return addresses!): keep a copy, as a fork would
                spv = mu.reg_read(SPREG); child['stack'] = (spv - 4096, bytes(mu.mem_read(spv - 4096, stack_top - (spv - 4096))))
                return 0                      # continue as the child
            if n == 'wait4':
                pr = procs.pop(a[0], None)
                if pr is None: return -10 & M
                status = pr if isinstance(pr, int) else ((pr.wait() & 0xff) << 8 if pr.wait() >= 0 else 128 + (-pr.wait()))
                if a[1]: mu.mem_write(a[1], struct.pack('<i', status))
                return a[0]
            if n == 'ppoll':
                P = select.poll(); recs = []
                for i in range(a[1]):
                    fd, ev = struct.unpack('<ih', rd(a[0] + 8 * i, 6))
                    recs.append(fd)
                    if fd >= 0: P.register(fd, ev)
                ready = dict(P.poll())
                cnt = 0
                for i, fd in enumerate(recs):
                    rev = ready.get(fd, 0) if fd >= 0 else 0
                    mu.mem_write(a[0] + 8 * i + 6, struct.pack('<h', rev & 0x7fff)); cnt += 1 if rev else 0
                return cnt
            if n == 'chdir': os.chdir(cstr(a[0])); return 0
            if n == 'flock': return 0
            if n == 'ioctl': return -25 & M                    # not a terminal
            if n == 'getpid': return os.getpid()
            if n == 'lseek': return os.lseek(a[0], sg(a[1]), a[2])
            if n == 'unlinkat':
                if a[2] & 0x200: os.rmdir(cstr(a[1]))      # AT_REMOVEDIR
                else: os.unlink(cstr(a[1]))
                return 0
            if n == 'mkdirat': os.mkdir(cstr(a[1]), a[2] & 0xffff); return 0
            if n == 'clock_gettime':
                t = time.monotonic_ns() if a[0] == 1 else time.time_ns()
                mu.mem_write(a[1], struct.pack('<2I' if bits == 32 else '<2Q', t // 10**9, t % 10**9)); return 0
            if n == 'nanosleep':
                sec, ns = struct.unpack('<2I' if bits == 32 else '<2Q', bytes(mu.mem_read(a[0], 2 * bits // 8))); time.sleep(sec + ns / 1e9); return 0
            if n == 'getcwd':
                d = os.getcwd().encode() + b'\0'
                if len(d) > a[1]: return -34 & M
                mu.mem_write(a[0], d); return len(d)
        except OSError as e:
            return -e.errno & M
        if n == 'write' and a[0] > 2:
            try: return os.write(a[0], bytes(mu.mem_read(a[1], a[2])))
            except OSError as e: return -e.errno & M
        if n == 'read' and a[0] > 2:
            try: d = os.read(a[0], a[2]); mu.mem_write(a[1], d); return len(d)
            except OSError as e: return -e.errno & M
        if n == 'write':
            data = bytes(mu.mem_read(a[1], a[2])); (sys.stdout if a[0] == 1 else sys.stderr).flush()
            (sys.stdout.buffer if a[0] == 1 else sys.stderr.buffer).write(data); (sys.stdout if a[0] == 1 else sys.stderr).flush(); return a[2]
        if n == 'read':
            d = stdin['buf'][:a[2]]; stdin['buf'] = stdin['buf'][a[2]:]; mu.mem_write(a[1], d); return len(d)
        if n == 'mmap':
            if m == 'EM_386':
                args6 = struct.unpack('<6I', bytes(mu.mem_read(a[0], 24))); ln = args6[1]
            else: ln = a[1]
            ln = (ln + PAGE - 1) & ~(PAGE - 1); addr = brk['next']; brk['next'] += ln + PAGE
            mu.mem_map(addr, ln)
            try: mu.ctl_flush_tb()          # new memory while running: drop translated code that may have cached the old map
            except Exception: pass
            return addr
        if n == 'munmap': return 0
        if n == 'exit': out['rc'] = a[0] & 0xff; mu.emu_stop(); return 0
        print("unhandled syscall", nr, file=sys.stderr); mu.emu_stop(); out['rc'] = 99; return -38 & ((1 << bits) - 1)
    if m == 'EM_X86_64':
        def hook(uc, intno, ud):
            pass
        def insn(uc, ud):
            r = lambda x: uc.reg_read(x)
            nr = r(UC_X86_REG_RAX); a = [r(UC_X86_REG_RDI), r(UC_X86_REG_RSI), r(UC_X86_REG_RDX), r(UC_X86_REG_R10), r(UC_X86_REG_R8), r(UC_X86_REG_R9)]
            uc.reg_write(UC_X86_REG_RAX, do_sys(nr, a) & (2**64 - 1))
        mu.hook_add(UC_HOOK_INSN, insn, None, 1, 0, UC_X86_INS_SYSCALL)
        mu.reg_write(UC_X86_REG_RSP, sp)
    elif m == 'EM_386':
        def intr(uc, intno, ud):
            r = lambda x: uc.reg_read(x)
            nr = r(UC_X86_REG_EAX); a = [r(UC_X86_REG_EBX), r(UC_X86_REG_ECX), r(UC_X86_REG_EDX), r(UC_X86_REG_ESI), r(UC_X86_REG_EDI)]
            uc.reg_write(UC_X86_REG_EAX, do_sys(nr, a) & 0xffffffff)
        mu.hook_add(UC_HOOK_INTR, intr)
        mu.reg_write(UC_X86_REG_ESP, sp)
    elif m == 'EM_AARCH64':
        def intr(uc, intno, ud):
            r = lambda x: uc.reg_read(x)
            nr = r(UC_ARM64_REG_X8); a = [r(getattr(__import__('unicorn.arm64_const', fromlist=['x']), 'UC_ARM64_REG_X%d' % i)) for i in range(6)]
            uc.reg_write(UC_ARM64_REG_X0, do_sys(nr, a) & (2**64 - 1))
        mu.hook_add(UC_HOOK_INTR, intr)
        mu.reg_write(UC_ARM64_REG_SP, sp)
        # enable FP/SIMD
        mu.reg_write(UC_ARM64_REG_CPACR_EL1, 0x300000)
    elif m == 'EM_ARM':
        def intr(uc, intno, ud):
            r = lambda x: uc.reg_read(x)
            nr = r(UC_ARM_REG_R7); a = [r(UC_ARM_REG_R0 + i) for i in range(6)]
            uc.reg_write(UC_ARM_REG_R0, do_sys(nr, a) & 0xffffffff)
        mu.hook_add(UC_HOOK_INTR, intr)
        mu.reg_write(UC_ARM_REG_SP, sp)
        # enable VFP
        mu.reg_write(UC_ARM_REG_C1_C0_2, mu.reg_read(UC_ARM_REG_C1_C0_2) | (0xf << 20))
        mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    try:
        start = elf['e_entry']
        while True:
            mu.emu_start(start, 0, timeout=120 * UC_SECOND_SCALE)
            if not child.get('resume'): break
            ctx, pc, pid, (stk_lo, stk_bytes) = child.pop('resume')
            mu.hook_del(child.pop('halt'))
            mu.context_restore(ctx)
            mu.mem_write(stk_lo, stk_bytes)
            mu.reg_write({'EM_ARM': UC_ARM_REG_R0, 'EM_AARCH64': UC_ARM64_REG_X0, 'EM_386': UC_X86_REG_EAX, 'EM_X86_64': UC_X86_REG_RAX}[m], pid)
            start = pc | (1 if m == 'EM_ARM' and mu.reg_read(UC_ARM_REG_CPSR) & 0x20 else 0)
    except UcError as e:
        pc = mu.reg_read({'EM_ARM': UC_ARM_REG_PC, 'EM_AARCH64': UC_ARM64_REG_PC, 'EM_386': UC_X86_REG_EIP, 'EM_X86_64': UC_X86_REG_RIP}[m])
        print(f"[emu] CPU fault: {e} at pc={pc:#x}", file=sys.stderr); return 98
    return out['rc'] if out['rc'] is not None else 97

if __name__ == '__main__':
    stdin = b""
    sys.exit(run(sys.argv[1], sys.argv[2:], stdin))
