#!/bin/bash
# Builds gawinls/gawinls, for working on it and its tests (setup.sh and recompile.sh build the one in bin/).
set -e
cd "$(dirname "$0")/.."
[ -x gawinc/gawinc ] || bash gawinc/build.sh
gawinc/gawinc build -O2 --std std -o gawinls/gawinls gawinls/gw/src/main.gw >/dev/null
echo "built gawinls"
