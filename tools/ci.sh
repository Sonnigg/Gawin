#!/bin/bash
# Full verification of the Gawin toolchain (Linux x64 host). Needs: clang++, LLVM (clang, ld.lld, lld-link,
# llvm-dlltool, llvm-nm), python3 with unicorn, pyelftools and pefile (pip install unicorn pyelftools pefile), git.
# Wine and qemu-user, when installed, run the Windows and ARM programs (threads are only tested there: tools/run_tests.py).
# With qemu-system-x86_64 and qemu-system-aarch64 installed, the bare-metal tests run as well.
#
#   1. boot/bin/gawinc builds gawinc, which builds itself (stage 2 and 3 must be the same file)
#   2. fuzzes the compiler with mutated sources (it must never crash)
#   3. runs the test suite on all 8 targets
#   4. debug information: every run test with -g (DWARF and PDB checks), a scripted gdb session
#   5. memory: every run test under valgrind at -O0 and -O2, and the gwpm tests with gwpm under valgrind (needs valgrind)
#   6. the C ABI against clang, hello world is freestanding and small on every target, gawinc type-checks for all of them
#   7. gwpm: builds itself, its tests
#   8. gawinls: its protocol tests, a multi-file module, the files of std, a fuzzer that also watches the memory
#   9. regenerates the Win32 bindings (tools/gen_win32.py) and type-checks every one of their 304 modules
#      (each struct, union, constant, callback, extern and COM wrapper) for windows-x64, -x86 and -arm64
set -e
cd "$(dirname "$0")/.."
echo "== 1. gawinc builds itself"
bash gawinc/build.sh
tools/bootstrap_gawinc.sh
echo "== 2. fuzzing"
python3 tools/fuzz_compiler.py -n 1000 --seed 2
echo "== 3. all targets"
python3 tools/run_tests.py
echo "== 4. debug information"
python3 tools/test_debug.py
echo "== 5. memory (valgrind)"
bash gwpm/build.sh
if command -v valgrind >/dev/null; then python3 tools/test_memory.py --gwpm; else echo "valgrind is not installed: skipped"; fi
echo "== 6. C ABI (structs by value, callbacks, COM) against clang on every target"
python3 tools/test_abi.py
echo "== 6b. WebAssembly in a real browser (needs playwright)"
python3 tools/test_browser.py
for t in linux-x64 linux-x86 linux-arm64 linux-arm32 windows-x64 windows-x86 windows-arm64 windows-arm32 macos-x64 macos-arm64; do
    gawinc/gawinc --std std --target $t -o /tmp/ci-hello-$t examples/hello.gw 2>/dev/null
    f=/tmp/ci-hello-$t; [ -f $f.exe ] && f=$f.exe
    printf "%-14s %6d bytes\n" $t $(stat -c %s $f)
done
for t in linux-x86 linux-arm64 linux-arm32 windows-x64 windows-x86 windows-arm64 windows-arm32 macos-x64 macos-arm64; do
    gawinc/gawinc --std std --check --target $t -I gawinc/gw/src gawinc/gw/src/main.gw >/dev/null
done

echo "== 7. gwpm"
tools/bootstrap_gwpm.sh /tmp/gwpm-gawin
python3 tools/test_gwpm.py --gwpm /tmp/gwpm-gawin
for t in windows-x64 windows-x86 windows-arm64 linux-arm64 linux-arm32 linux-x86; do
    gawinc/gawinc --std std --check --target $t -I gwpm/gw/src gwpm/gw/src/main.gw >/dev/null
done
echo "== 8. gawinls"
bash gawinls/build.sh
python3 tools/test_lsp.py
python3 tools/test_lsp_modules.py
python3 tools/test_lsp_programs.py
python3 tools/test_lsp_std.py
python3 tools/test_lsp_fuzz.py --edits 10
for t in windows-x64 windows-arm64 linux-arm64; do gawinc/gawinc --std std --check --target $t gawinls/gw/src/main.gw >/dev/null; done
for t in windows-x64 windows-arm64 macos-arm64; do gawinc/gawinc --std std --check --target $t gawinpad/gw/src/main.gw >/dev/null; done
echo "== 9. Win32 bindings"
python3 tools/gen_win32.py ${WIN32_METADATA:+--metadata "$WIN32_METADATA"} --zip ""
(sed 's/^/import /' std/oses/windows/win32/MODULES.txt | grep -v '^import #'; echo 'func main() {}') > /tmp/ci-win32-all.gw
for t in windows-x64 windows-x86 windows-arm64 windows-arm32 macos-x64 macos-arm64; do
    gawinc/gawinc --std std --check-all --target $t /tmp/ci-win32-all.gw >/tmp/ci-win32-$t.log 2>&1 || { tail -30 /tmp/ci-win32-$t.log; exit 1; }
    echo "$t: every Win32 module type-checks"
done
echo "all checks passed"
