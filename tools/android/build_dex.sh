#!/bin/sh
# Builds classes.dex from GawinActivity.java and writes it as a Gawin constant (gawinc/gw/src/apk_dex.gw).
# Needs: javac, android.jar (API 23 or later) and dx (dalvik-exchange) or d8.
#   ANDROID_JAR=/path/to/android.jar tools/android/build_dex.sh
set -e
here=$(cd "$(dirname "$0")" && pwd)
jar=${ANDROID_JAR:-/usr/lib/android-sdk/platforms/android-23/android.jar}
tmp=$(mktemp -d)
javac -source 8 -target 8 -bootclasspath "$jar" -d "$tmp/classes" "$here/GawinActivity.java" 2>&1 | grep -v "bootstrap class path\|^1 warning\|^warning" || true
if command -v d8 >/dev/null; then d8 --min-api 24 --output "$tmp" "$tmp"/classes/dev/gawin/*.class
else dalvik-exchange --dex --min-sdk-version=24 --output="$tmp/classes.dex" "$tmp/classes"; fi
python3 - "$tmp/classes.dex" "$here/../../gawinc/gw/src/apk_dex.gw" <<'P'
import sys
d = open(sys.argv[1], 'rb').read()
rows = [', '.join('0x%02X' % b for b in d[i:i+24]) for i in range(0, len(d), 24)]
open(sys.argv[2], 'w').write('module gawinc\n// classes.dex of tools/android/GawinActivity.java (made by tools/android/build_dex.sh: do not edit)\n'
    'const ACTIVITY_DEX: [%d]u8 = [\n    %s\n]\n' % (len(d), ',\n    '.join(rows)))
P
echo "classes.dex: $(wc -c < "$tmp/classes.dex") bytes -> gawinc/gw/src/apk_dex.gw"
rm -rf "$tmp"
