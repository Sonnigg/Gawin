#!/usr/bin/env python3
"""Robustness check: feed randomly mutated Gawin sources to the compiler and make sure it never crashes
(it may reject the input, but must exit with 0 or 1 and print diagnostics - no aborts, no sanitizer reports).
usage: tools/fuzz_compiler.py [--gawinc path] [-n 300] [--seed 1]"""
import argparse, glob, os, random, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc")); ap.add_argument("-n", type=int, default=300); ap.add_argument("--seed", type=int, default=1)
a = ap.parse_args(); rnd = random.Random(a.seed)
srcs = sorted(glob.glob(os.path.join(ROOT, "tests", "*", "*.gw")) + glob.glob(os.path.join(ROOT, "examples", "*.gw")))
texts = [open(f, encoding="utf-8").read() for f in srcs]
snippets = ["{", "}", "(", ")", "[", "]", "!!", "?", "none", "else", "match", "for", "mut", "&", "*", "::", ".", ",", "->", ":=", "0", "\"x\"", "'a'", "as ptr[u8]", "unsafe", "return", "const for", "type", "$(", "\n"]
bad = 0; d = tempfile.mkdtemp()
for i in range(a.n):
    t = rnd.choice(texts); n = len(t)
    for _ in range(rnd.randint(1, 4)):
        op = rnd.random(); p = rnd.randrange(max(n, 1)); q = min(n, p + rnd.randint(1, 30))
        if op < 0.35: t = t[:p] + t[q:]
        elif op < 0.7: t = t[:p] + rnd.choice(snippets) + t[p:]
        else: t = t[:p] + t[p:q] + t[p:q] + t[q:]
        n = len(t)
    f = os.path.join(d, "fuzz.gw"); open(f, "w", encoding="utf-8").write(t)
    for mode in (["--parse-only"], ["--check"]):
        r = subprocess.run([a.gawinc, "--std", os.path.join(ROOT, "std"), *mode, f], capture_output=True, timeout=60, env=dict(os.environ, GAWIN_COLOR="0", ASAN_OPTIONS="detect_leaks=0"))
        out = (r.stdout + r.stderr).decode("utf-8", "replace")
        if r.returncode not in (0, 1) or "runtime error" in out or "AddressSanitizer" in out or "terminate called" in out:
            bad += 1; keep = os.path.join(ROOT, f"fuzz-crash-{i}.gw"); open(keep, "w", encoding="utf-8").write(t)
            print(f"CRASH ({r.returncode}) in {' '.join(mode)} -> {keep}\n{out[-800:]}"); break
print(f"{a.n} mutated inputs, {bad} crashes"); sys.exit(1 if bad else 0)
