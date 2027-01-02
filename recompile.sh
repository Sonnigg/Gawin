#!/bin/bash
# Builds gawinc, gwpm, gawinls, gawinpad and timer again, with the gawinc and gwpm (all written in Gawin) that are in bin/.
# setup.sh is only needed once, for the first ones. See recompile/recompile.gw, which does the work.
#   ./recompile.sh [gawinc] [gwpm] [gawinls] [gawinpad] [timer] | --back
cd "$(dirname "$0")" || exit 1
if [ ! -x bin/gawinc ]; then echo "There is no bin/gawinc yet: run setup.sh first."; exit 1; fi
if [ ! -x bin/recompile ] || [ recompile/recompile.gw -nt bin/recompile ]; then
    bin/gawinc build -O2 --std std -o bin/recompile recompile/recompile.gw >/dev/null
    if [ ! -x bin/recompile ]; then echo "recompile.gw could not be built: run setup.sh."; exit 1; fi
fi
exec bin/recompile "$@"
