#!/usr/bin/env python3
"""Memory checks: every program of tests/run (linux-x64, -O0 -g and -O2) runs under valgrind. Any invalid read or
write, use of uninitialised memory, double free or definitely lost block fails the test. The run must also print the
same output as without valgrind (tests/expected).

With --gwpm, the gwpm tests (tools/test_gwpm.py) run once more with the Gawin gwpm (gwpm/gw) under valgrind.

usage: tools/test_memory.py [--only name] [--gwpm] [-j N]
"""
import argparse, concurrent.futures as cf, glob, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import run_tests  # noqa: E402

VALGRIND = ["valgrind", "-q", "--error-exitcode=99", "--leak-check=full", "--errors-for-leak-kinds=definite"]

def case(gawinc, name, opt, tmp):
    src = os.path.join(ROOT, "tests", "run", name + ".gw")
    only = run_tests.wanted_targets(name)
    if only and not any("linux-x64".startswith(o) for o in only): return ("skip", name, opt, "")
    exe = os.path.join(tmp, f"{name}{opt}")
    rc, msg = run_tests.compile_(gawinc, src, "linux-x64", exe, [opt, "-g"])
    if rc != 0: return ("FAIL", name, opt, "build failed:\n" + msg[-1500:])
    work = tempfile.mkdtemp(prefix="gwvg")
    try:
        p = subprocess.run(VALGRIND + [exe], cwd=work, capture_output=True, timeout=600)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode == 99 or ("==" in err and ("Invalid" in err or "uninitialised" in err or "definitely lost" in err)):
        return ("FAIL", name, opt, "\n".join(l for l in err.splitlines() if l.startswith("=="))[-3000:])
    exp = run_tests.expected_for(name, "linux-x64")
    if exp:
        both = (p.stdout + p.stderr).decode("utf-8", "replace")     # what run_tests compares (valgrind -q adds nothing)
        if p.returncode != 0: both += "[exit %d]\n" % p.returncode
        if run_tests.same_order(name, both) != run_tests.same_order(name, open(exp).read()): return ("FAIL", name, opt, "output differs under valgrind:\n" + both[-800:])
    return ("ok", name, opt, "")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--gwpm", action="store_true")
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args()
    if not shutil.which("valgrind"): print("valgrind is not installed"); return 1
    tmp = tempfile.mkdtemp(prefix="gwmem")
    names = sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ROOT, "tests", "run", "*.gw")))
    names = [n for n in names if a.only in n]
    results = []
    with cf.ThreadPoolExecutor(max_workers=a.j) as ex:
        futs = [ex.submit(case, a.gawinc, n, o, tmp) for n in names for o in ("-O0", "-O2")]
        for f in cf.as_completed(futs):
            r = f.result(); results.append(r)
            if r[0] == "FAIL": print(f"FAIL   {r[1]} {r[2]}\n{r[3]}")
    bad = sum(1 for r in results if r[0] == "FAIL")
    ok = sum(1 for r in results if r[0] == "ok")
    print(f"{ok} ran clean under valgrind, {bad} failed")
    if a.gwpm and not bad:
        exe = os.path.join(tmp, "gwpm-O0")
        rc, msg = run_tests.compile_(a.gawinc, os.path.join(ROOT, "gwpm", "gw", "src", "main.gw"), "linux-x64", exe,
                                     ["-O0", "-g", "-I", os.path.join(ROOT, "gwpm", "gw", "src")])
        if rc != 0: print("gwpm build failed:\n" + msg[-1500:]); return 1
        logs = os.path.join(tmp, "vglogs"); os.makedirs(logs)
        wrap = os.path.join(tmp, "gwpm-vg")
        with open(wrap, "w") as f:
            f.write("#!/bin/sh\nexec %s --log-file=%s/%%p.log %s \"$@\"\n" % (" ".join(VALGRIND), logs, exe))
        os.chmod(wrap, 0o755)
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "test_gwpm.py"), "--gwpm", wrap])
        dirty = [l for l in glob.glob(os.path.join(logs, "*.log")) if os.path.getsize(l) > 0]
        for l in dirty[:5]: print(open(l).read()[-2000:])
        if p.returncode != 0 or dirty: print(f"gwpm under valgrind: {len(dirty)} run(s) with errors"); return 1
        print("gwpm tests ran clean under valgrind")
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
