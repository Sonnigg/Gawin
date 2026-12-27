#!/bin/bash
# Builds gawinc/gawinc, for working on the compiler and its tests (setup.sh and recompile.sh build the one in bin/).
# The ready-made boot/bin/gawinc-<this system> builds the source, and the result builds it again. BOOT=... to start with another gawinc.
set -e
cd "$(dirname "$0")/.."
. boot/this_computer.sh
boot=${BOOT:-boot/bin/gawinc-$(gawin_target)}
[ -x "$boot" ] || chmod +x "$boot"
"$boot" build -O1 --std std -I gawinc/gw/src -o gawinc/gawinc.stage1 gawinc/gw/src/main.gw >/dev/null
gawinc/gawinc.stage1 build -O2 --std std -I gawinc/gw/src -o gawinc/gawinc.stage2 gawinc/gw/src/main.gw >/dev/null
mv -f gawinc/gawinc.stage2 gawinc/gawinc
rm -f gawinc/gawinc.stage1
echo "built gawinc"
