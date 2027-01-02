#!/usr/bin/env python3
"""Gawin test runner.

  tests/run/*.gw    programs: compiled for every target, executed (natively or in the Unicorn emulator) and
                    compared with tests/expected/<name>.out (or <name>.<os>.out). A non-zero exit adds "[exit N]".
                    Each is also type-checked with `gawinc --check` for the same target, which must succeed.
  tests/fail/*.gw   programs that must be rejected, both by `gawinc --check` and by a real build: every
                    `// error: text` / `// warning: text` / `// help: text` line must appear in the compiler output
                    (`// target: <name>` picks the target, default linux-x64; `// flags: --check-all ...` adds options).
  examples/*.gw     must type-check (`gawinc --check`).

usage: tools/run_tests.py [--targets linux-x64,windows-arm32] [--only name] [--update] [--gawinc path] [-j N]
"""
import argparse, concurrent.futures as cf, importlib.util, os, platform, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALL = ["linux-x64", "linux-x86", "linux-arm64", "linux-arm32", "windows-x64", "windows-x86", "windows-arm64", "windows-arm32"]
# macOS: on a Mac the programs run as they are, elsewhere in tools/macho_emurun.py (skipped without unicorn and lief)
MAC = {"arm64": "macos-arm64", "x86_64": "macos-x64"}.get(platform.machine()) if sys.platform == "darwin" else None
if MAC: ALL = [MAC]
elif all(importlib.util.find_spec(m) for m in ("unicorn", "lief")): ALL += ["macos-x64", "macos-arm64"]
# WebAssembly, in Node with the gawin.js of std (skipped without Node)
if shutil.which("node"): ALL.append("browser-wasm32")
# bare-metal targets: run in QEMU (only tests with `// targets: none`, and only when QEMU is installed)
BARE = ["none-x64", "none-arm64"]
QEMU = {"none-x64": "qemu-system-x86_64", "none-arm64": "qemu-system-aarch64"}
HAVE_QEMU = all(shutil.which(q) for q in QEMU.values())
# With Wine and qemu-user installed, programs run there instead of in the small emulators of tools/ (which know no threads)
WINE = os.path.exists("/usr/lib/wine/wine64") and not os.environ.get("GAWIN_NO_WINE")
QEMU_USER = {t: shutil.which(q) for t, q in (("linux-arm64", "qemu-aarch64"), ("linux-arm32", "qemu-arm"), ("android-arm64", "qemu-aarch64"), ("android-arm32", "qemu-arm")) if shutil.which(q)}
THREADS = {"linux-x64", "linux-x86", "android-x64"} | set(QEMU_USER) | ({"windows-x64", "windows-x86"} if WINE else set()) | {"macos-x64", "macos-arm64"}
XFAIL = {("int64_on_32bit", "windows-x86"): "Unicorn's x87 emulation formats one float differently (linux-x86 runs the same code natively)"}

def sh(cmd, cwd=None, inp=None, timeout=300):
    p = subprocess.run(cmd, cwd=cwd, input=inp, capture_output=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

def compile_(gawinc, src, target, out, extra=()):
    env = dict(os.environ, GAWIN_COLOR="0")
    p = subprocess.run([gawinc, "--std", os.path.join(ROOT, "std"), "--target", target, "-o", out, *extra, src], capture_output=True, env=env, timeout=600)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

def run_bin(path, target):
    work = tempfile.mkdtemp(prefix="gwrun")
    try:
        if target == "none-x64":       # exit status through isa-debug-exit: 2 * code + 1
            rc, out = sh([QEMU[target], "-kernel", path, "-serial", "stdio", "-display", "none", "-no-reboot", "-m", "128",
                          "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04"], cwd=work, timeout=120)
            rc = (rc - 1) // 2 if rc % 2 == 1 else 255
            if rc != 0: out += "[exit %d]\n" % rc
            return out
        if target == "none-arm64":     # PSCI SYSTEM_OFF does not carry an exit status
            rc, out = sh([QEMU[target], "-M", "virt", "-cpu", "cortex-a57", "-kernel", path, "-serial", "stdio", "-display", "none",
                          "-no-reboot", "-m", "128"], cwd=work, timeout=120)
            return out
        if WINE and target in ("windows-x64", "windows-x86") and "std_os_proc" not in path:          # (that one starts programs of the host)
            rc, out = sh([os.path.join(ROOT, "tools", "winerun.sh"), path + ".exe"], cwd=work, inp=b"")
            out = "".join(l for l in out.replace("\r\n", "\n").splitlines(True) if not l.startswith("wine: "))          # (its helper processes report here as well)
        elif target in QEMU_USER:
            rc, out = sh([QEMU_USER[target], path], cwd=work)
        elif target.startswith("browser"):
            rc, out = sh(["node", os.path.join(ROOT, "tools", "run_browser.mjs"), path + ".wasm"], cwd=work, inp=b"")
        elif target.startswith("macos") and target != MAC:
            rc, out = sh([sys.executable, os.path.join(ROOT, "tools", "macho_emurun.py"), path], cwd=work)
        elif target in ("linux-x64", "linux-x86", "android-x64", MAC):
            rc, out = sh([path], cwd=work)
        elif target.startswith("linux") or target.startswith("android"):
            rc, out = sh([sys.executable, os.path.join(ROOT, "tools", "emurun.py"), path], cwd=work)
        else:
            rc, out = sh([sys.executable, os.path.join(ROOT, "tools", "pe_emurun.py"), path + ".exe"], cwd=work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if rc != 0: out += "[exit %d]\n" % rc
    return out

def expected_for(name, target):
    osn = target.split("-")[0]
    if osn == "android": osn = "linux"                  # Android programs are Linux programs
    for cand in (f"{name}.{target}.out", f"{name}.{target.replace('android-', 'linux-')}.out", f"{name}.{osn}.out", f"{name}.out"):
        p = os.path.join(ROOT, "tests", "expected", cand)
        if os.path.exists(p): return p
    return None

def same_order(name, out):
    """threads write their lines when they are ready: `// lines in any order` in the test compares them sorted"""
    text = open(os.path.join(ROOT, "tests", "run", name + ".gw"), encoding="utf-8").read()
    return "".join(sorted(out.splitlines(True))) if "// lines in any order" in text else out

def wanted_targets(name):
    m = re.search(r"//\s*targets:\s*(\S+)", open(os.path.join(ROOT, "tests", "run", name + ".gw"), encoding="utf-8").read())
    return m.group(1).split(",") if m else None

def run_case(gawinc, name, target, tmp, update):
    src = os.path.join(ROOT, "tests", "run", name + ".gw")
    exe = os.path.join(tmp, f"{name}-{target}")
    rc, msg = compile_(gawinc, src, target, exe)
    if rc != 0: return ("FAIL", name, target, "build failed:\n" + msg[-1500:])
    out = run_bin(exe, target)
    exp = expected_for(name, target)
    if update:
        with open(os.path.join(ROOT, "tests", "expected", name + ".out"), "w") as f: f.write(out)
        return ("UPDATED", name, target, "")
    if exp is None: return ("FAIL", name, target, "no expected output (run with --update on linux-x64)\n" + out[:400])
    want = open(exp).read()
    out, want = same_order(name, out), same_order(name, want)
    if out == want: return ("ok", name, target, "")
    if (name, target) in XFAIL: return ("xfail", name, target, XFAIL[(name, target)])
    import difflib
    d = "".join(list(difflib.unified_diff(want.splitlines(True), out.splitlines(True), "expected", "actual"))[:30])
    return ("FAIL", name, target, d)

def fail_case(gawinc, path, tmp, mode):
    """mode "check": gawinc --check (plus any `// flags:`);  mode "build": a real build to an executable.
    Both must reject the program with every `// error:` / `// help:` line of the test."""
    text = open(path, encoding="utf-8").read()
    want = re.findall(r"//\s*(error|warning|help):\s*(.+)", text)
    m = re.search(r"//\s*target:\s*(\S+)", text)
    target = m.group(1) if m else "linux-x64"
    fl = re.search(r"//\s*flags:\s*(.+)", text)
    flags = fl.group(1).split() if fl else []
    if mode == "check": extra = flags if any(f.startswith("--check") for f in flags) else ["--check"] + flags
    else: extra = [f for f in flags if not f.startswith("--check")]
    name = os.path.basename(path)
    label = target + ("" if mode == "check" else " build")
    if mode == "build" and any(f == "--check-all" for f in flags): return ("ok", name, label, "")   # only --check-all looks at unused code
    rc, out = compile_(gawinc, path, target, os.path.join(tmp, "f-" + name + "-" + mode), extra)
    if not want: return ("FAIL", name, label, "no // error: lines in test")
    if any(k == "error" for k, _ in want) and rc == 0: return ("FAIL", name, label, "compiled, but errors were expected:\n" + out)
    missing = [f"{k}: {s.strip()}" for k, s in want if f"{k}: {s.strip()}" not in out]
    if missing: return ("FAIL", name, label, "missing diagnostics: " + "; ".join(missing) + "\n--- output ---\n" + out[-2500:])
    if "internal compiler error" in out or "terminate called" in out: return ("FAIL", name, label, "compiler crashed:\n" + out)
    return ("ok", name, label, "")

def check_case(gawinc, name, target, tmp):
    """a program of tests/run must also pass `gawinc --check` for the same target, with no errors"""
    src = os.path.join(ROOT, "tests", "run", name + ".gw")
    rc, out = compile_(gawinc, src, target, os.path.join(tmp, f"c-{name}-{target}"), ["--check"])
    if rc != 0 or "error:" in out: return ("FAIL", name, target + " check", out[-1500:])
    if f"ok: " not in out: return ("FAIL", name, target + " check", "no 'ok:' line:\n" + out[-800:])
    return ("ok", name, target + " check", "")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default=",".join(ALL + (BARE if HAVE_QEMU else [])))
    ap.add_argument("--only", default="")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--skip-run", action="store_true")
    a = ap.parse_args()
    targets = [t for t in a.targets.split(",") if t]
    tmp = tempfile.mkdtemp(prefix="gwtests")
    if WINE and any(t in targets for t in ("windows-x64", "windows-x86")):          # the first start sets Wine up and says so
        for t in ("windows-x64", "windows-x86"):
            compile_(a.gawinc, os.path.join(ROOT, "examples", "hello.gw"), t, os.path.join(tmp, "first-" + t)); run_bin(os.path.join(tmp, "first-" + t), t)
    results = []
    with cf.ThreadPoolExecutor(max_workers=a.j) as ex:
        futs = []
        if not a.skip_run:
            for f in sorted(os.listdir(os.path.join(ROOT, "tests", "run"))):
                if not f.endswith(".gw"): continue
                n = f[:-3]
                if a.only and a.only not in n: continue
                only = wanted_targets(n)
                ts = [t for t in targets if not only or any(t.startswith(o) for o in only)]
                ts = [t for t in ts if not t.startswith("none") or (only and "none" in only)]   # bare metal: opt-in per test
                if re.search(r"//\s*needs: threads", open(os.path.join(ROOT, "tests", "run", f), encoding="utf-8").read()): ts = [t for t in ts if t in THREADS]
                if a.update: ts = [t for t in ts if t in ("linux-x64", "windows-x64")][:1]
                for t in ts:
                    futs.append(ex.submit(run_case, a.gawinc, n, t, tmp, a.update))
                    if not a.update: futs.append(ex.submit(check_case, a.gawinc, n, t, tmp))
        if not a.update:
            for f in sorted(os.listdir(os.path.join(ROOT, "tests", "fail"))):
                if f.endswith(".gw") and (not a.only or a.only in f):
                    for mode in ("check", "build"): futs.append(ex.submit(fail_case, a.gawinc, os.path.join(ROOT, "tests", "fail", f), tmp, mode))
            if not a.only:
                def words():                 # `run` is a command, also where a folder or a file has that name
                    d = os.path.join(tmp, "words"); os.makedirs(os.path.join(d, "run")); open(os.path.join(d, "build"), "w").close()
                    open(os.path.join(d, "t.gw"), "w").write('func main() { println("hi") }\n')
                    out = [subprocess.run([a.gawinc, *x, "--std", os.path.join(ROOT, "std"), "t.gw"], cwd=d, capture_output=True, text=True) for x in (["run", "-O0"], ["build", "-O0"])]
                    good = out[0].stdout == "hi\n" and not out[0].returncode and not out[1].returncode
                    return ("ok" if good else "FAIL", "commands beside files of their names", "", "" if good else str(out))
                futs.append(ex.submit(words))
                files = [os.path.join("examples", f) for f in sorted(os.listdir(os.path.join(ROOT, "examples"))) if f.endswith(".gw")]
                # Gawin's own tools, too: on Windows str is another type, and what works here may not compile there
                files += ["gawinc/gw/src/main.gw", "gwpm/gw/src/main.gw", "gawinls/gw/src/main.gw", "gawinpad/gw/src/main.gw", "recompile/recompile.gw", "src_exec/timer.gw"]
                files += ["GawinTest.gw"]          # (examples/module_example shows an intentional visibility error)
                for rel in files:
                    if not os.path.exists(os.path.join(ROOT, rel)): continue
                    for tg in ("linux-x64", "windows-x64", "windows-x86", "macos-arm64") if "/src/" in rel else ("linux-x64", "windows-x64"):
                        def chk(rel=rel, tg=tg):
                            rc, out = compile_(a.gawinc, os.path.join(ROOT, rel), tg, os.path.join(tmp, "e"), ["--check"])
                            return ("ok" if rc == 0 else "FAIL", rel, tg + " check", out[-1500:] if rc else "")
                        futs.append(ex.submit(chk))
        for fu in cf.as_completed(futs):
            r = fu.result(); results.append(r)
            if r[0] not in ("ok",): print(f"{r[0]:6} {r[1]} {r[2]}\n{r[3]}".rstrip(), flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    n_ok = sum(1 for r in results if r[0] in ("ok", "xfail", "UPDATED"))
    n_bad = sum(1 for r in results if r[0] == "FAIL")
    print(f"\n{n_ok} passed, {n_bad} failed, {sum(1 for r in results if r[0]=='xfail')} expected failures")
    sys.exit(1 if n_bad else 0)

if __name__ == "__main__":
    main()
