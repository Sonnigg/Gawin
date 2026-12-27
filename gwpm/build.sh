#!/bin/bash
# Builds gwpm/gwpm, for working on it and its tests (setup.sh and recompile.sh build the one in bin/).
set -e
cd "$(dirname "$0")/.."
[ -x gawinc/gawinc ] || bash gawinc/build.sh
gawinc/gawinc build -O2 --std std -I gwpm/gw/src -o gwpm/gwpm gwpm/gw/src/main.gw >/dev/null
echo "built gwpm"
