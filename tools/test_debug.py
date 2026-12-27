#!/usr/bin/env python3
"""Tests for `gawinc -g` (debug information).

1. Every program of tests/run, built with -g, must still give its expected output (linux-x64 and windows-x64;
   --all: every target), and its debug information must be valid (llvm-dwarfdump --verify / the .pdb readable).
2. tests/debug/debug.gw on every target: DWARF verifies on Linux and bare metal; on Windows the .pdb has the
   functions, locals, line table, types (str[u16], Vector<i32>) and the embedded gawin.natvis.
3. A gdb session on linux-x64 (when gdb is installed): breakpoints by function and line, stepping, locals,
   struct / enum / array / str / Vector values (with std/debug/gawin_gdb.py), backtraces through recursion.
4. -g together with -O2 builds, runs and verifies.

usage: tools/test_debug.py [--gawinc gawinc/gawinc] [--all] [-j N]
"""
import argparse, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_tests as R

ROOT = R.ROOT
failures = []

def check(name, cond, detail=""):
    print(("ok     " if cond else "FAIL   ") + name, flush=True)
    if not cond:
        failures.append(name)
        print("       " + str(detail)[:2000].replace("\n", "\n       "))

def tool(*names):
    for n in names:
        p = shutil.which(n)
        if p: return p
    return None

DWARFDUMP = tool("llvm-dwarfdump", "llvm-dwarfdump-18")
PDBUTIL = tool("llvm-pdbutil", "llvm-pdbutil-18")

def verify_debug(exe, target):
    """'' when the debug information of exe is valid, else the problem"""
    if target.startswith("windows"):
        pdb = os.path.splitext(exe)[0] + ".pdb"
        if not os.path.exists(pdb): return "no .pdb next to the .exe"
        if PDBUTIL:
            p = subprocess.run([PDBUTIL, "dump", "--summary", pdb], capture_output=True, text=True)
            if p.returncode != 0 or "Has Debug Info: true" not in p.stdout: return "llvm-pdbutil: " + (p.stdout + p.stderr)[-500:]
        return ""
    if not DWARFDUMP: return ""
    p = subprocess.run([DWARFDUMP, "--verify", exe], capture_output=True, text=True)
    return "" if p.returncode == 0 and "No errors." in p.stdout else (p.stdout + p.stderr)[-1500:]

def run_case_g(gawinc, name, target, tmp):
    src = os.path.join(ROOT, "tests", "run", name + ".gw")
    exe = os.path.join(tmp, f"g-{name}-{target}")
    rc, msg = R.compile_(gawinc, src, target, exe + (".exe" if target.startswith("windows") else ""), ["-g"])
    if rc != 0: return (name, target, "build with -g failed:\n" + msg[-1500:])
    out = R.run_bin(exe, target)
    exp = R.expected_for(name, target)
    if exp and R.same_order(name, open(exp).read()) != R.same_order(name, out) and (name, target) not in R.XFAIL:
        return (name, target, "output differs with -g:\n" + out[-800:])
    bad = verify_debug(exe + (".exe" if target.startswith("windows") else ""), target)
    if bad: return (name, target, "invalid debug information: " + bad)
    return None

GDB_SCRIPT = """set pagination off
set confirm off
source {printers}
break describe
break debug.gw:15 if n == 0
run
info args
next
next
next
next
next
next
next
info locals
print p
print p.x + p.y
print c
print arr
print name
print msg
print v
print parts
continue
bt
finish
"""

def gdb_session(gawinc, tmp):
    gdb = tool("gdb")
    if not gdb:
        print("skip   gdb session (gdb is not installed)")
        return
    exe = os.path.join(tmp, "debug-gdb")
    rc, msg = R.compile_(gawinc, os.path.join(ROOT, "tests", "debug", "debug.gw"), "linux-x64", exe, ["-g"])
    check("gdb: build tests/debug/debug.gw with -g", rc == 0, msg)
    if rc != 0: return
    script = os.path.join(tmp, "gdb.cmds")
    with open(script, "w") as f: f.write(GDB_SCRIPT.format(printers=os.path.join(ROOT, "std", "debug", "gawin_gdb.py")))
    p = subprocess.run([gdb, "-q", "-batch", "-nx", "-x", script, exe], capture_output=True, text=True, timeout=120)
    out = p.stdout + p.stderr
    for what, needle in (
        ("breakpoint on a function stops after the prologue", "Breakpoint 1, describe (p=..., name=\"origin\", parts=len 2 = {...}) at debug.gw:20"),
        ("parameters (info args)", "name = \"origin\""),
        ("stepping goes through the source lines", "27\t    println(msg"),
        ("locals (info locals)", "total = 7"),
        ("struct value", "$1 = {x = 3, y = 4}"),
        ("expressions on fields", "$2 = 7"),
        ("enum value by name", "$3 = green"),
        ("fixed-size array", "$4 = {1, 2, 3}"),
        ("str parameter as text (pretty-printer)", "$5 = \"origin\""),
        ("str built at run time as text", "$6 = \"point origin\""),
        ("Vector with its elements", "$7 = len 2, cap"),
        ("slice with its elements", "$8 = len 2 = {10, 20}"),
        ("breakpoint by file and line", "Breakpoint 2, depth (n=0) at"),
        ("backtrace through the recursion", "#4  0x"),
        ("backtrace names the caller chain", "in describe (p=..., name=\"origin\", parts=len 2 = {...}) at debug.gw:28"),
        ("finish shows the returned value", "Value returned is $9 = 100"),
    ):
        check("gdb: " + what, needle in out, out[-3000:])

def pdb_checks(gawinc, tmp):
    if not PDBUTIL:
        print("skip   pdb checks (llvm-pdbutil is not installed)")
        return
    for t in ("windows-x64", "windows-x86", "windows-arm64", "windows-arm32"):
        exe = os.path.join(tmp, f"debug-{t}.exe")
        rc, msg = R.compile_(gawinc, os.path.join(ROOT, "tests", "debug", "debug.gw"), t, exe, ["-g"])
        check(f"{t}: build with -g", rc == 0, msg)
        if rc != 0: continue
        pdb = exe[:-4] + ".pdb"
        sym = subprocess.run([PDBUTIL, "dump", "--modules", "--symbols", pdb], capture_output=True, text=True).stdout
        check(f"{t}: .pdb has the functions", all(f"`{n}`" in sym for n in ("describe", "depth", "Point::sum", "main")), sym[-1500:])
        check(f"{t}: .pdb has the locals and parameters", all(f"S_LOCAL [size = 16] `{n}`" in sym or f"`{n}`" in sym for n in ("total", "msg", "arr", "parts", "name")), sym[-1500:])
        lines = subprocess.run([PDBUTIL, "dump", "--l", pdb], capture_output=True, text=True).stdout
        check(f"{t}: .pdb line table for debug.gw", "debug.gw" in lines and " 27 " in lines, lines[:1500])
        types = subprocess.run([PDBUTIL, "dump", "--types", pdb], capture_output=True, text=True).stdout
        check(f"{t}: .pdb types (Point, Color, str[u16], Vector<i32>)", all(x in types for x in ("`Point`", "`Color`", "`str[u16]`", "`Vector<i32>`")), [l for l in types.splitlines() if "LF_STRUCTURE" in l][:12])
        streams = subprocess.run([PDBUTIL, "dump", "--streams", pdb], capture_output=True, text=True).stdout
        check(f"{t}: gawin.natvis is embedded", "gawin.natvis" in streams, streams[-800:])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    ap.add_argument("--all", action="store_true", help="run the tests/run programs with -g on every target")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="gwdbg")
    try:
        targets = R.ALL if a.all else ["linux-x64", "windows-x64"]
        names = sorted(f[:-3] for f in os.listdir(os.path.join(ROOT, "tests", "run")) if f.endswith(".gw"))
        jobs = []
        with ThreadPoolExecutor(a.j) as ex:
            for n in names:
                wt = R.wanted_targets(n)
                for t in targets:
                    if wt and t not in wt and t.split("-")[0] not in wt: continue
                    jobs.append(ex.submit(run_case_g, a.gawinc, n, t, tmp))
            bad = [j.result() for j in jobs if j.result()]
        for name, t, why in bad: check(f"-g: {name} ({t})", False, why)
        check(f"-g: {len(jobs)} programs of tests/run build, run correctly and have valid debug info", not bad)

        for t in ("linux-x64", "linux-x86", "linux-arm64", "linux-arm32", "none-x64", "none-arm64"):
            exe = os.path.join(tmp, f"debug-{t}")
            rc, msg = R.compile_(a.gawinc, os.path.join(ROOT, "tests", "debug", "debug.gw"), t, exe, ["-g"])
            check(f"{t}: debug.gw builds with -g", rc == 0, msg)
            if rc == 0: check(f"{t}: DWARF verifies", verify_debug(exe, t) == "", verify_debug(exe, t))
        pdb_checks(a.gawinc, tmp)
        gdb_session(a.gawinc, tmp)

        exe = os.path.join(tmp, "debug-o2")
        rc, msg = R.compile_(a.gawinc, os.path.join(ROOT, "tests", "debug", "debug.gw"), "linux-x64", exe, ["-g", "-O2"])
        check("-g -O2: builds", rc == 0, msg)
        if rc == 0:
            out = R.run_bin(exe, "linux-x64")
            check("-g -O2: runs correctly", out == "point origin 7 2 2 true 2\n110\n", out)
            check("-g -O2: DWARF verifies", verify_debug(exe, "linux-x64") == "", verify_debug(exe, "linux-x64"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'all debug-info tests passed' if not failures else str(len(failures)) + ' debug-info test(s) failed'}")
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    main()
