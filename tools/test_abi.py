#!/usr/bin/env python3
"""C ABI test: tests/abi/abi.cpp (compiled by clang for each target) and tests/abi/abi.gw call each other with structs
by value, through function pointers and through a COM-style vtable. The output must match tests/abi/abi.out everywhere.

usage: tools/test_abi.py [--targets linux-x64,windows-arm32] [--gawinc path] [--update]"""
import argparse, os, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import run_tests

TRIPLES = {"linux-x64": "x86_64-unknown-linux-gnu", "linux-x86": "i686-unknown-linux-gnu", "linux-arm64": "aarch64-unknown-linux-gnu",
           "linux-arm32": "armv7-unknown-linux-gnueabihf", "windows-x64": "x86_64-pc-windows-msvc", "windows-x86": "i686-pc-windows-msvc",
           "windows-arm64": "aarch64-pc-windows-msvc", "windows-arm32": "thumbv7-pc-windows-msvc"}
if run_tests.MAC: TRIPLES = {}
for t, triple in (("macos-x64", "x86_64-apple-macosx10.15.0"), ("macos-arm64", "arm64-apple-macosx11.0.0")):
    if t in run_tests.ALL: TRIPLES[t] = triple
if not run_tests.MAC and shutil.which("node"): TRIPLES["browser-wasm32"] = "wasm32-unknown-unknown"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default=",".join(TRIPLES))
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    ap.add_argument("--update", action="store_true")
    a = ap.parse_args()
    clang = shutil.which("clang++") or shutil.which("clang")
    expected_path = os.path.join(ROOT, "tests", "abi", "abi.out")
    expected = open(expected_path).read() if os.path.exists(expected_path) else None
    failed = 0
    tmp = tempfile.mkdtemp(prefix="gwabi")
    try:
        for t in a.targets.split(","):
            win = t.startswith("windows")
            obj = os.path.join(tmp, t + (".obj" if win else ".o"))
            cmd = [clang, "--target=" + TRIPLES[t], "-std=c++17", "-O1", "-ffreestanding", "-fno-builtin", "-fno-exceptions", "-fno-rtti",
                   "-fPIC" if t.startswith("macos") else "-fno-pic", "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-c",
                   os.path.join(ROOT, "tests", "abi", "abi.cpp"), "-o", obj]
            if t == "linux-arm32": cmd += ["-mfpu=vfpv3-d16", "-mfloat-abi=hard"]
            p = subprocess.run(cmd, capture_output=True, text=True)
            if p.returncode != 0: print("FAIL", t, "(clang)\n" + p.stderr); failed += 1; continue
            exe = os.path.join(tmp, t + "-abi")
            rc, out = run_tests.compile_(a.gawinc, os.path.join(ROOT, "tests", "abi", "abi.gw"), t, exe, ("--link", obj))
            if rc != 0: print("FAIL", t, "(gawinc)\n" + out); failed += 1; continue
            got = run_tests.run_bin(exe, t)
            if a.update and t == "linux-x64":
                open(expected_path, "w").write(got); expected = got; print("updated", expected_path); continue
            if got != expected:
                failed += 1; print("FAIL", t)
                for g, e in zip(got.splitlines() + [""] * 40, (expected or "").splitlines() + [""] * 40):
                    if g != e: print("   got:      " + g + "\n   expected: " + e)
            else: print("ok  ", t)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("all ABI tests passed" if not failed else "%d target(s) failed" % failed)
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
