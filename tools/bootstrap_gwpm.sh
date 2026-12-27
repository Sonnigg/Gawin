#!/bin/bash
# Checks that gwpm builds itself: gwpm/gwpm (see gwpm/build.sh) builds stage 1, stage 1 builds stage 2 and stage 2
# builds stage 3. Stages 2 and 3 are built by the same source with the same compiler, so they must be identical.
#   tools/bootstrap_gwpm.sh [output]      (default output: gwpm/gw/target/<host>/gwpm)
set -e
cd "$(dirname "$0")/.."
root=$PWD
export GAWINC="$root/gawinc/gawinc" GAWIN_STD="$root/std"
[ -x gwpm/gwpm ] || bash gwpm/build.sh
cd gwpm/gw
rm -rf target
"$root/gwpm/gwpm" -q build
exe=$(ls target/*/gwpm | head -1)
cp "$exe" /tmp/gwpm-stage1
/tmp/gwpm-stage1 -q build
cp "$exe" /tmp/gwpm-stage2
/tmp/gwpm-stage2 -q build
cmp /tmp/gwpm-stage2 "$exe" || { echo "bootstrap: stage 2 and stage 3 differ"; exit 1; }
echo "bootstrap: gwpm $(./$exe version | cut -d' ' -f2) built itself (stage 2 = stage 3, $(stat -c %s "$exe") bytes)"
if [ -n "$1" ]; then cp "$exe" "$1"; fi
rm -f /tmp/gwpm-stage1 /tmp/gwpm-stage2
