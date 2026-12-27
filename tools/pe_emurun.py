#!/usr/bin/env python3
"""Run a console PE (x64, x86, ARM64, ARM32/Thumb-2) produced by gawinc in the Unicorn emulator.
Only the kernel32 functions that the Gawin runtime and std::os import are emulated, on top of the host:
files and folders are the host's (backslashes become slashes), CreateProcessW runs the command on the host (a
Windows .exe runs in a nested emulator) and hands its output to the program through the pipe handles."""
import os, sys, struct, select
import pefile
from unicorn import *
from unicorn.x86_const import *
from unicorn.arm_const import *
from unicorn.arm64_const import *

def run(path, args=(), stdin=b""):
    pe = pefile.PE(path)
    mach = pe.FILE_HEADER.Machine
    kind = {0x8664: 'x64', 0x14c: 'x86', 0xaa64: 'arm64', 0x1c4: 'arm'}[mach]
    bits = 64 if kind in ('x64', 'arm64') else 32
    arch, mode = {'x64': (UC_ARCH_X86, UC_MODE_64), 'x86': (UC_ARCH_X86, UC_MODE_32),
                  'arm64': (UC_ARCH_ARM64, UC_MODE_ARM), 'arm': (UC_ARCH_ARM, UC_MODE_THUMB)}[kind]
    mu = Uc(arch, mode)
    base = pe.OPTIONAL_HEADER.ImageBase
    size = (pe.OPTIONAL_HEADER.SizeOfImage + 0xfff) & ~0xfff
    mu.mem_map(base, size)
    mu.mem_write(base, pe.header)
    for s in pe.sections:
        mu.mem_write(base + s.VirtualAddress, s.get_data())
    # apply base relocations is unnecessary: lld-link /fixed? images are loaded at their preferred base
    # imports: make each IAT slot point at a trap address
    HOOK = 0x70000000 if bits == 32 else 0x700000000000
    mu.mem_map(HOOK, 0x10000)
    hooks = {}
    n = 0
    for entry in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', []):
        for imp in entry.imports:
            addr = HOOK + 16 * n; n += 1
            name = imp.name.decode()
            if '@' in name: sys.exit(f'{name}: Windows does not export names with @<bytes>')
            hooks[addr] = name
            mu.mem_write(imp.address - pe.OPTIONAL_HEADER.ImageBase + base if False else imp.address, struct.pack('<Q' if bits == 64 else '<I', addr | (1 if kind == 'arm' else 0)))
            # also write a return instruction at the hook address (never executed: we stop at hook)
    heap = {'next': 0x20000000 if bits == 32 else 0x200000000000}
    stk = 0x6ff00000 if bits == 32 else 0x6fff00000000
    mu.mem_map(stk - 0x800000, 0x800000)
    cmdline_addr = heap['next'] - 0x10000
    mu.mem_map(cmdline_addr, 0x10000)
    cmd = ('"' + path + '" ' + ' '.join(args)).encode() + b"\0"
    mu.mem_write(cmdline_addr, cmd)
    wcmd_addr = cmdline_addr + 0x8000
    def qa(a): return '"' + a + '"' if (' ' in a or a == '') else a
    mu.mem_write(wcmd_addr, (qa(path) + ''.join(' ' + qa(a) for a in args)).encode('utf-16-le') + b'\0\0')
    state = {'rc': None, 'stdin': stdin}
    def reg(r): return mu.reg_read(r)
    # calling convention helpers
    ptrfmt = '<Q' if bits == 64 else '<I'
    psz = bits // 8
    def slot(i):
        """i-th 32/64-bit argument slot (i64 values on 32-bit targets use two slots on x86)."""
        if kind == 'x64':
            if i < 4: return reg([UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_R9][i])
            sp = reg(UC_X86_REG_RSP); return struct.unpack('<Q', bytes(mu.mem_read(sp + 8 + 32 + 8 * (i - 4), 8)))[0]
        if kind == 'x86':
            sp = reg(UC_X86_REG_ESP); return struct.unpack('<I', bytes(mu.mem_read(sp + 4 + 4 * i, 4)))[0]
        if kind == 'arm64':
            if i < 8: return reg(UC_ARM64_REG_X0 + i)
            sp = reg(UC_ARM64_REG_SP); return struct.unpack('<Q', bytes(mu.mem_read(sp + 8 * (i - 8), 8)))[0]
        if i < 4: return reg(UC_ARM_REG_R0 + i)
        sp = reg(UC_ARM_REG_SP); return struct.unpack('<I', bytes(mu.mem_read(sp + 4 * (i - 4), 4)))[0]
    def i64_arg(i):
        """64-bit integer argument that starts at logical position i (in 32-bit units on x86/arm32)."""
        if bits == 64: return slot(i)
        if kind == 'arm':
            if i % 2: i += 1       # AAPCS: 64-bit values start in an even register / 8-aligned stack slot
        return slot(i) | (slot(i + 1) << 32)
    def ret(val, nslots):
        mask = (1 << bits) - 1
        if kind == 'x64':
            sp = reg(UC_X86_REG_RSP); r = struct.unpack('<Q', bytes(mu.mem_read(sp, 8)))[0]
            mu.reg_write(UC_X86_REG_RAX, val & mask); mu.reg_write(UC_X86_REG_RSP, sp + 8); mu.reg_write(UC_X86_REG_RIP, r)
        elif kind == 'x86':
            sp = reg(UC_X86_REG_ESP); r = struct.unpack('<I', bytes(mu.mem_read(sp, 4)))[0]
            mu.reg_write(UC_X86_REG_EAX, val & mask); mu.reg_write(UC_X86_REG_ESP, sp + 4 + 4 * nslots); mu.reg_write(UC_X86_REG_EIP, r)
        elif kind == 'arm64':
            mu.reg_write(UC_ARM64_REG_X0, val & mask); mu.reg_write(UC_ARM64_REG_PC, reg(UC_ARM64_REG_LR))
        else:
            mu.reg_write(UC_ARM_REG_R0, val & mask); mu.reg_write(UC_ARM_REG_PC, reg(UC_ARM_REG_LR) | 1)
    import os, time as _t
    files = {}; nexth = [0x100]; lasterr = [0]
    pipes = {}      # handle -> {'buf': bytearray, 'eof': bool, 'peer': handle}
    finds = {}      # handle -> list of remaining (name, is_dir)
    procs = {}      # handle -> exit code
    def newh():
        h = nexth[0]; nexth[0] += 4; return h
    def w16(addr):                      # NUL-terminated UTF-16 string at addr
        out = b''
        while True:
            c = bytes(mu.mem_read(addr, 2)); addr += 2
            if c == b'\0\0': break
            out += c
        return out.decode('utf-16-le')
    def wp(addr, v, w=4): mu.mem_write(addr, struct.pack({4: '<I', 8: '<Q'}[w], v & ((1 << (8 * w)) - 1)))
    def rp(addr, w=None):
        w = w or psz
        return struct.unpack({4: '<I', 8: '<Q'}[w], bytes(mu.mem_read(addr, w)))[0]
    drive = os.environ.get('GW_EMU_DRIVE', '')          # "D:": the host's / is D:\
    def dp(p): return drive + p.replace('/', '\\') if drive else p
    def hp(addr):                       # a path argument: Windows separators become the host's
        p = w16(addr).replace('\\', '/')
        if drive and p[:2].lower() == drive.lower(): p = p[2:]
        return os.devnull if p.upper() == 'NUL' else p
    def split_cmdline(c):               # CommandLineToArgvW rules (as the MSVC runtime splits)
        args, cur, i, inq, have = [], '', 0, False, False
        while i < len(c):
            ch = c[i]
            if ch == '\\':
                j = i
                while j < len(c) and c[j] == '\\': j += 1
                n = j - i
                if j < len(c) and c[j] == '"': cur += '\\' * (n // 2); i = j; have = True
                else: cur += '\\' * n; i = j; have = True; continue
                if n % 2: cur += '"'; i += 1; continue
                continue
            if ch == '"':
                if inq and i + 1 < len(c) and c[i + 1] == '"': cur += '"'; i += 2; continue
                inq = not inq; have = True; i += 1; continue
            if ch in ' \t' and not inq:
                if have or cur: args.append(cur); cur = ''; have = False
                i += 1; continue
            cur += ch; have = True; i += 1
        if have or cur: args.append(cur)
        return args
    def find_data(addr, name, is_dir):
        mu.mem_write(addr, b'\0' * 592)
        wp(addr, 0x10 if is_dir else 0x80)
        mu.mem_write(addr + 44, name.encode('utf-16-le')[:518] + b'\0\0')
    NSLOTS = {'GetStdHandle': 1, 'SetConsoleOutputCP': 1, 'SetConsoleCP': 1, 'GetCommandLineW': 0, 'GetCommandLineA': 0, 'ExitProcess': 1, 'WriteFile': 5, 'ReadFile': 5, 'VirtualAlloc': 4, 'VirtualFree': 3,
              'CreateFileW': 7, 'CloseHandle': 1, 'SetFilePointerEx': 5, 'GetFileSizeEx': 2, 'DeleteFileW': 1, 'CreateDirectoryW': 2, 'GetFileAttributesW': 1,
              'QueryPerformanceCounter': 1, 'QueryPerformanceFrequency': 1, 'GetSystemTimeAsFileTime': 1, 'Sleep': 1, 'GetEnvironmentVariableW': 3,
              'GetCurrentDirectoryW': 2, 'GetLastError': 0, 'MultiByteToWideChar': 6, 'WideCharToMultiByte': 8,
              'GetFileAttributesExW': 3, 'FindFirstFileW': 2, 'FindNextFileW': 2, 'FindClose': 1, 'RemoveDirectoryW': 1, 'MoveFileExW': 3,
              'GetModuleFileNameW': 3, 'SetEnvironmentVariableW': 2, 'CreatePipe': 4, 'SetHandleInformation': 3, 'CreateProcessW': 10,
              'PeekNamedPipe': 6, 'WaitForSingleObject': 2, 'GetExitCodeProcess': 2, 'LockFileEx': 6, 'UnlockFileEx': 5, 'GetConsoleMode': 2, 'BCryptGenRandom': 4}
    def on_code(uc, address, size, ud):
        name = hooks.get(address & ~1)
        if name is None: return
        a = slot; ns = NSLOTS.get(name, 0)
        if name == 'GetStdHandle': ret({0xfffffff6: 1, 0xfffffff5: 2, 0xfffffff4: 3}[a(0) & 0xffffffff], ns)
        elif name in ('SetConsoleOutputCP', 'SetConsoleCP'): ret(1, ns)
        elif name == 'GetCommandLineW': ret(wcmd_addr, ns)
        elif name == 'GetCommandLineA': ret(cmdline_addr, ns)
        elif name == 'ExitProcess': state['rc'] = a(0) & 0xffffffff; mu.emu_stop()
        elif name == 'WriteFile':
            h, buf, n, pw = a(0), a(1), a(2) & 0xffffffff, a(3)
            data = bytes(mu.mem_read(buf, n))
            if h in (2, 3):
                f = sys.stdout if h == 2 else sys.stderr
                f.flush(); f.buffer.write(data); f.flush()
            elif h in files: files[h].write(data); files[h].flush()
            else: lasterr[0] = 6; ret(0, ns); return
            if pw: wp(pw, n); 
            ret(1, ns)
        elif name == 'ReadFile':
            h, buf, n, pr = a(0), a(1), a(2) & 0xffffffff, a(3)
            if h in pipes:
                pb = pipes[h]['buf']
                if not pb and pipes[h]['eof']: lasterr[0] = 109; ret(0, ns); return
                d = bytes(pb[:n]); del pb[:n]
                mu.mem_write(buf, d); wp(pr, len(d)); ret(1, ns); return
            if h == 1 and stdin is None:                 # the emulator's own standard input
                d = os.read(0, n)
                if not d: lasterr[0] = 109; ret(0, ns); return
            elif h == 1: d = state['stdin'][:n]; state['stdin'] = state['stdin'][n:]
            elif h in files: d = files[h].read(n)
            else: lasterr[0] = 6; ret(0, ns); return
            mu.mem_write(buf, d); wp(pr, len(d)); ret(1, ns)
        elif name == 'VirtualAlloc':
            ln = (a(1) + 0xfff) & ~0xfff; addr = heap['next']; heap['next'] += ln + 0x1000; mu.mem_map(addr, ln)
            try: mu.ctl_flush_tb()          # memory mapped while running: drop translated code that cached the old map
            except Exception: pass
            ret(addr, ns)
        elif name == 'VirtualFree': ret(1, ns)
        elif name == 'CreateFileW':
            p = hp(a(0)); acc = a(1) & 0xffffffff; disp = a(4) & 0xffffffff
            try:
                if disp == 3: f = open(p, 'r+b' if acc & 0x40000000 else 'rb')
                elif disp == 2: f = open(p, 'w+b')
                else:
                    if not os.path.exists(p): open(p, 'wb').close()
                    f = open(p, 'r+b')
                    if acc == 4: f.seek(0, 2)
            except FileNotFoundError: lasterr[0] = 2; ret((1 << bits) - 1, ns); return
            except PermissionError: lasterr[0] = 5; ret((1 << bits) - 1, ns); return
            except OSError: lasterr[0] = 1; ret((1 << bits) - 1, ns); return
            h = nexth[0]; nexth[0] += 4; files[h] = f; ret(h, ns)
        elif name == 'CloseHandle':
            h = a(0); f = files.pop(h, None); f and f.close()
            pp = pipes.pop(h, None)
            if pp and pp.get('peer') in pipes: pipes[pp['peer']]['eof'] = True
            procs.pop(h, None); ret(1, ns)
        elif name == 'SetFilePointerEx':
            h = a(0)
            if kind == 'x64' or kind == 'arm64': dist, newp, meth = a(1), a(2), a(3) & 0xffffffff
            elif kind == 'x86': dist, newp, meth = slot(1) | (slot(2) << 32), slot(3), slot(4) & 0xffffffff
            else: dist, newp, meth = slot(2) | (slot(3) << 32), slot(4), slot(5) & 0xffffffff   # r0=h, r2:r3=dist, stack: newpos, method
            if dist >> 63: dist -= 1 << 64
            if h not in files: lasterr[0] = 6; ret(0, ns); return
            pos = files[h].seek(dist, meth)
            if newp: wp(newp, pos, 8)
            ret(1, ns)
        elif name == 'GetFileSizeEx':
            h = a(0)
            if h not in files: lasterr[0] = 6; ret(0, ns); return
            cur = files[h].tell(); end = files[h].seek(0, 2); files[h].seek(cur); wp(a(1), end, 8); ret(1, ns)
        elif name == 'DeleteFileW':
            try: os.remove(hp(a(0))); ret(1, ns)
            except FileNotFoundError: lasterr[0] = 2; ret(0, ns)
            except OSError: lasterr[0] = 5; ret(0, ns)
        elif name == 'CreateDirectoryW':
            try: os.mkdir(hp(a(0))); ret(1, ns)
            except FileExistsError: lasterr[0] = 183; ret(0, ns)
            except OSError: lasterr[0] = 3; ret(0, ns)
        elif name == 'GetFileAttributesW':
            p = hp(a(0)); ret((0x10 if os.path.isdir(p) else 0x80) if os.path.exists(p) else 0xffffffff, ns)
        elif name == 'QueryPerformanceCounter': wp(a(0), int(_t.perf_counter() * 10_000_000), 8); ret(1, ns)
        elif name == 'QueryPerformanceFrequency': wp(a(0), 10_000_000, 8); ret(1, ns)
        elif name == 'GetSystemTimeAsFileTime': wp(a(0), int(_t.time() * 10_000_000) + 116444736000000000, 8); ret(0, ns)
        elif name == 'Sleep': _t.sleep((a(0) & 0xffffffff) / 1000.0); ret(0, ns)
        elif name == 'GetEnvironmentVariableW':
            v = os.environ.get(w16(a(0)))
            if v is None: lasterr[0] = 203; ret(0, ns); return
            enc = v.encode('utf-16-le') + b'\0\0'; units = len(enc) // 2
            if (a(2) & 0xffffffff) < units: ret(units, ns); return
            mu.mem_write(a(1), enc); ret(units - 1, ns)
        elif name == 'GetCurrentDirectoryW':
            enc = dp(os.getcwd()).encode('utf-16-le') + b'\0\0'; units = len(enc) // 2
            if (a(0) & 0xffffffff) < units: ret(units, ns); return
            mu.mem_write(a(1), enc); ret(units - 1, ns)
        elif name == 'GetLastError': ret(lasterr[0], ns)
        elif name == 'MultiByteToWideChar':
            src, n = a(2), a(3) & 0xffffffff
            if n >= 0x80000000: n = len(bytes(mu.mem_read(src, 1)))  # (-1 case unused)
            data = bytes(mu.mem_read(src, n)).decode('utf-8', 'replace').encode('utf-16-le')
            if (a(5) & 0xffffffff) == 0: ret(len(data) // 2, ns); return
            mu.mem_write(a(4), data); ret(len(data) // 2, ns)
        elif name == 'WideCharToMultiByte':
            src, n = a(2), a(3) & 0xffffffff
            data = bytes(mu.mem_read(src, n * 2)).decode('utf-16-le', 'replace').encode('utf-8')
            if (a(5) & 0xffffffff) == 0: ret(len(data), ns); return
            mu.mem_write(a(4), data); ret(len(data), ns)
        elif name == 'GetFileAttributesExW':
            p = hp(a(0)); info = a(2)
            try: st = os.stat(p)
            except OSError: lasterr[0] = 2; ret(0, ns); return
            ft = int(st.st_mtime_ns // 100) + 116444736000000000
            mu.mem_write(info, b'\0' * 36)
            wp(info, 0x10 if os.path.isdir(p) else 0x80)
            wp(info + 20, ft, 8)
            wp(info + 28, st.st_size >> 32); wp(info + 32, st.st_size & 0xffffffff)
            ret(1, ns)
        elif name == 'FindFirstFileW':
            pat = hp(a(0)); d = pat[:-1] if pat.endswith('*') else pat
            d = d.rstrip('/') or '.'
            try: names = sorted(os.listdir(d))
            except FileNotFoundError: lasterr[0] = 3; ret((1 << bits) - 1, ns); return
            except OSError: lasterr[0] = 5; ret((1 << bits) - 1, ns); return
            items = [('.', True), ('..', True)] + [(x, os.path.isdir(os.path.join(d, x))) for x in names]
            h = newh(); finds[h] = items[1:]; find_data(a(1), *items[0]); ret(h, ns)
        elif name == 'FindNextFileW':
            items = finds.get(a(0))
            if not items: lasterr[0] = 18; ret(0, ns); return
            find_data(a(1), *items.pop(0)); ret(1, ns)
        elif name == 'FindClose': finds.pop(a(0), None); ret(1, ns)
        elif name == 'RemoveDirectoryW':
            try: os.rmdir(hp(a(0))); ret(1, ns)
            except FileNotFoundError: lasterr[0] = 2; ret(0, ns)
            except OSError: lasterr[0] = 145; ret(0, ns)
        elif name == 'MoveFileExW':
            try: os.replace(hp(a(0)), hp(a(1))); ret(1, ns)
            except FileNotFoundError: lasterr[0] = 2; ret(0, ns)
            except OSError: lasterr[0] = 5; ret(0, ns)
        elif name == 'GetModuleFileNameW':
            enc = dp(os.path.abspath(path)).encode('utf-16-le'); n = min(len(enc) // 2, (a(2) & 0xffffffff) - 1)
            mu.mem_write(a(1), enc[:2 * n] + b'\0\0'); ret(n, ns)
        elif name == 'SetEnvironmentVariableW':
            k = w16(a(0))
            if a(1): os.environ[k] = w16(a(1))
            else: os.environ.pop(k, None)
            ret(1, ns)
        elif name == 'CreatePipe':
            r, w = newh(), newh()
            pipes[r] = {'buf': bytearray(), 'eof': False, 'peer': w}; pipes[w] = {'buf': pipes[r]['buf'], 'eof': False, 'peer': r, 'write': True}
            wp(a(0), r, psz); wp(a(1), w, psz); ret(1, ns)
        elif name == 'SetHandleInformation': ret(1, ns)
        elif name == 'CreateProcessW':
            import subprocess, shutil
            argv = split_cmdline(w16(a(1))); cwd = hp(a(7)) if a(7) else None
            si = a(8); pi = a(9)
            # STARTUPINFOW: cb, 3 pointers, 8 u32, 2 u16, a pointer, then hStdInput / hStdOutput / hStdError
            off = (4 if bits == 32 else 8) + 3 * psz + 32 + 4
            off = (off + psz - 1) // psz * psz + psz
            flags = rp(si + (4 if bits == 32 else 8) + 3 * psz + 28, 4)
            hout = rp(si + off + psz) if flags & 0x100 else None
            herr = rp(si + off + 2 * psz) if flags & 0x100 else None
            if cwd and not os.path.isdir(cwd): lasterr[0] = 267; ret(0, ns); return
            prog = argv[0] if argv else ''
            cand = prog if os.path.isabs(prog) else os.path.join(cwd or '.', prog)
            if cand.lower().endswith('.exe') or (os.path.isfile(cand) and open(cand, 'rb').read(2) == b'MZ'):
                cmd = [sys.executable, os.path.abspath(__file__), os.path.abspath(cand)] + argv[1:]
            else:
                exe = shutil.which(prog)
                if not exe: lasterr[0] = 2; ret(0, ns); return
                cmd = [exe] + [x.replace('\\', '/') if '/' in x else x for x in argv[1:]]       # paths: the host knows no backslashes
            def target(h):
                if h is None: return None                     # inherit
                if h in pipes: return subprocess.PIPE
                return subprocess.DEVNULL
            sys.stdout.flush(); sys.stderr.flush()
            r = subprocess.run(cmd, cwd=cwd, stdout=target(hout), stderr=target(herr), stdin=subprocess.DEVNULL)
            for h, data in ((hout, r.stdout), (herr, r.stderr)):
                if h in pipes and data: pipes[h]['buf'].extend(data)
            ph, th = newh(), newh(); procs[ph] = r.returncode & 0xffffffff
            wp(pi, ph, psz); wp(pi + psz, th, psz); wp(pi + 2 * psz, 1000); wp(pi + 2 * psz + 4, 1001)
            ret(1, ns)
        elif name == 'PeekNamedPipe':
            p = pipes.get(a(0))
            if a(0) == 1 and stdin is None:
                if a(4): wp(a(4), 1 if select.select([0], [], [], 0)[0] else 0)
                ret(1, ns); return
            if p is None: lasterr[0] = 6; ret(0, ns); return
            if not p['buf'] and p['eof']: lasterr[0] = 109; ret(0, ns); return
            if a(4): wp(a(4), len(p['buf']))
            ret(1, ns)
        elif name == 'WaitForSingleObject': ret(0, ns)
        elif name == 'GetExitCodeProcess': wp(a(1), procs.get(a(0), 0)); ret(1, ns)
        elif name in ('LockFileEx', 'UnlockFileEx'): ret(1, ns)
        elif name == 'GetConsoleMode': lasterr[0] = 6; ret(0, ns)
        elif name == 'BCryptGenRandom': mu.mem_write(a(1), os.urandom(a(2))); ret(0, ns)
        else:
            print("unhandled import", name, file=sys.stderr); state['rc'] = 99; mu.emu_stop()
    mu.hook_add(UC_HOOK_CODE, on_code, None, HOOK, HOOK + 0x10000)
    entry = base + pe.OPTIONAL_HEADER.AddressOfEntryPoint
    if kind == 'x64':
        sp = stk - 0x1000
        mu.mem_write(sp, struct.pack('<Q', 0x71000000)); mu.reg_write(UC_X86_REG_RSP, sp)
    elif kind == 'x86':
        sp = stk - 0x1000; mu.mem_write(sp, struct.pack('<I', 0x71000000)); mu.reg_write(UC_X86_REG_ESP, sp)
    elif kind == 'arm64':
        mu.reg_write(UC_ARM64_REG_SP, stk - 0x1000); mu.reg_write(UC_ARM64_REG_CPACR_EL1, 0x300000)
    else:
        mu.reg_write(UC_ARM_REG_SP, stk - 0x1000)
        mu.reg_write(UC_ARM_REG_C1_C0_2, mu.reg_read(UC_ARM_REG_C1_C0_2) | (0xf << 20)); mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    try:
        mu.emu_start(entry | (1 if kind == 'arm' else 0), 0, timeout=int(os.environ.get('GW_EMU_SECONDS', '120')) * UC_SECOND_SCALE)
    except UcError as e:
        pcreg = {'x64': UC_X86_REG_RIP, 'x86': UC_X86_REG_EIP, 'arm64': UC_ARM64_REG_PC, 'arm': UC_ARM_REG_PC}[kind]
        print("[emu] fault:", e, "pc=%#x" % mu.reg_read(pcreg), file=sys.stderr); return 98
    return state['rc'] if state['rc'] is not None else 97

if __name__ == '__main__':
    # GW_EMU_STDIN=1: the program reads what the emulator is given (gawinls)
    sys.exit(run(sys.argv[1], sys.argv[2:], None if os.environ.get('GW_EMU_STDIN') else b""))
