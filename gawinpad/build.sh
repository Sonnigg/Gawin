#!/bin/bash
# Builds gawinpad/gawinpad, for working on it and its tests (setup.sh and recompile.sh build the one in bin/).
set -e
cd "$(dirname "$0")/.."
[ -x gawinc/gawinc ] || bash gawinc/build.sh
gawinc/gawinc build -O2 --windowed --icon gawinpad/gawinpad.ico --std std -o gawinpad/gawinpad gawinpad/gw/src/main.gw >/dev/null
echo "built gawinpad"
