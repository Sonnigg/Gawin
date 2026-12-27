#!/bin/bash
# Checks that gawinc builds itself.
#   stage 1: gawinc/gawinc (see gawinc/build.sh) builds the source.
#   stage 2, 3: stage 1 builds gawinc/gw, stage 2 builds it again; the two must be the same file.
#   tools/bootstrap_gawinc.sh [output]
set -e
cd "$(dirname "$0")/.."
[ -x gawinc/gawinc ] || bash gawinc/build.sh
src=gawinc/gw/src; tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
gawinc/gawinc build -O2 --std std -I $src -o "$tmp/stage1" $src/main.gw >/dev/null
"$tmp/stage1" build -O2 --std std -I $src -o "$tmp/stage2" $src/main.gw >/dev/null
"$tmp/stage2" build -O2 --std std -I $src -o "$tmp/stage3" $src/main.gw >/dev/null
cmp "$tmp/stage2" "$tmp/stage3" || { echo "bootstrap: stage 2 and stage 3 differ"; exit 1; }
echo "bootstrap: gawinc built itself (stage 2 = stage 3)"
if [ -n "$1" ]; then cp "$tmp/stage2" "$1"; fi
