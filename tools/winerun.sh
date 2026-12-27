#!/bin/bash
# Runs a Windows program (x64 or x86) in Wine, with a clean environment: tools/winerun.sh prog.exe [args]
# 32-bit programs need the 32-bit loader and their own prefix
f=${1}; m=$(od -An -tx1 -j$(($(od -An -tu4 -j60 -N4 "$f" 2>/dev/null || echo 0)+4)) -N2 "$f" 2>/dev/null | tr -d ' ')
mkdir -p ${TMPDIR:-/tmp}/gawin-wine/home
if [ "$m" = 4c01 ]; then exec env -i PATH=$PATH HOME=${TMPDIR:-/tmp}/gawin-wine/home WINEPREFIX=${TMPDIR:-/tmp}/gawin-wine/x86 WINEARCH=win32 WINEDEBUG=-all LANG=C.UTF-8 /usr/lib/wine/wine "$@"; fi
exec env -i PATH=$PATH HOME=${TMPDIR:-/tmp}/gawin-wine/home WINEPREFIX=${TMPDIR:-/tmp}/gawin-wine/x64 WINEDEBUG=-all LANG=C.UTF-8 /usr/lib/wine/wine64 "$@"
