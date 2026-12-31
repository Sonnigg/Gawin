#!/usr/bin/env python3
"""Builds tests/android/hello_android.gw into an APK and checks it: the zip, the manifest, the signature (apksigner, if it is
installed), and the program for each kind of CPU (x86_64 here, arm64 and arm32 with qemu-user if it is installed)."""
import os, subprocess, sys, tempfile, zipfile, shutil, struct
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAWINC = os.path.join(ROOT, "gawinc", "gawinc")
EXPECT = "Hello from Gawin on Android!\ntarget: android-{}\nsquares 1..10: 385 (ünïcödé ✓)\nstderr shows too\n"
RUN = {"x86_64": ([], "x64"), "arm64-v8a": (["qemu-aarch64"], "arm64"), "armeabi-v7a": (["qemu-arm"], "arm32")}

def fail(msg): print("FAIL:", msg); sys.exit(1)

def main():
    tmp = tempfile.mkdtemp()
    try:
        env = dict(os.environ, GAWIN_ANDROID_KEY=os.path.join(tmp, "key", "android-debug.key"))
        apk = os.path.join(tmp, "hello.apk")
        r = subprocess.run([GAWINC, "build", "--std", os.path.join(ROOT, "std"), "--target", "android", "-o", apk,
                            "--android-label", "Hello Gawin", os.path.join(ROOT, "tests", "android", "hello_android.gw")],
                           env=env, capture_output=True, text=True)
        if r.returncode != 0: fail("gawinc: " + r.stderr)
        z = zipfile.ZipFile(apk)
        names = z.namelist()
        for n in ["AndroidManifest.xml", "classes.dex", "lib/arm64-v8a/libgawinmain.so", "lib/armeabi-v7a/libgawinmain.so", "lib/x86_64/libgawinmain.so"]:
            if n not in names: fail("missing " + n)
        raw = open(apk, "rb").read()
        for info in z.infolist():                       # the program files start at 16 KiB, the others at 4 bytes
            nlen, xlen = struct.unpack("<HH", raw[info.header_offset + 26:info.header_offset + 30])
            data_at = info.header_offset + 30 + nlen + xlen
            align = 16384 if info.filename.endswith(".so") else 4
            if data_at % align != 0: fail("%s is not aligned to %d" % (info.filename, align))
            if info.compress_type != 0: fail(info.filename + " is compressed")
        if z.read("classes.dex")[:4] != b"dex\n": fail("classes.dex is no dex file")
        m = z.read("AndroidManifest.xml")
        if struct.unpack("<HHI", m[:8]) != (3, 8, len(m)): fail("AndroidManifest.xml is no binary XML")
        if shutil.which("aapt"):
            out = subprocess.run(["aapt", "dump", "badging", apk], capture_output=True, text=True).stdout
            for want in ["package: name='dev.gawin.helloandroid'", "launchable-activity: name='dev.gawin.GawinActivity'  label='Hello Gawin'",
                         "sdkVersion:'24'", "targetSdkVersion:'34'", "native-code: 'arm64-v8a' 'armeabi-v7a' 'x86_64'"]:
                if want not in out: fail("aapt does not show " + want + ":\n" + out)
        if shutil.which("apksigner"):
            out = subprocess.run(["apksigner", "verify", "-v", apk], capture_output=True, text=True)
            if out.returncode != 0 or "Verified using v2 scheme (APK Signature Scheme v2): true" not in out.stdout: fail("apksigner: " + out.stdout + out.stderr)
        for abi, (runner, name) in RUN.items():
            if runner and not shutil.which(runner[0]): print("  (no %s: %s not run)" % (runner[0], abi)); continue
            exe = os.path.join(tmp, "prog-" + abi)
            open(exe, "wb").write(z.read("lib/%s/libgawinmain.so" % abi))
            os.chmod(exe, 0o755)
            r = subprocess.run(runner + [exe], capture_output=True)
            got = (r.stdout + r.stderr).decode()
            if r.returncode != 0 or got != EXPECT.format(name): fail("%s printed:\n%s" % (abi, got))
        # the same key gives the same certificate: a second build signs alike
        apk2 = os.path.join(tmp, "again.apk")
        subprocess.run([GAWINC, "build", "--std", os.path.join(ROOT, "std"), "--target", "android-arm64", "-o", apk2,
                        os.path.join(ROOT, "tests", "android", "hello_android.gw")], env=env, capture_output=True, check=True)
        if shutil.which("apksigner"):
            certs = [subprocess.run(["apksigner", "verify", "--print-certs", a], capture_output=True, text=True).stdout.split("certificate SHA-256 digest: ")[1].split()[0] for a in (apk, apk2)]
            if certs[0] != certs[1]: fail("two builds with one key were signed by different certificates")
        print("all Android tests passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

main()
