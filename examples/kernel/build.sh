#!/bin/sh
# Builds the kernel and the programs in apps/, and starts it in QEMU (more QEMU options can follow: ./build.sh -m 256).
set -e
cd "$(dirname "$0")"
gawinc build --target none-x64 -o kernel.elf kernel.gw
gawinc build --target none-x64 --linker-script apps/app.ld --entry app_main -o guess.elf apps/guess.gw
# every file after -initrd becomes a file in the kernel
qemu-system-x86_64 -kernel kernel.elf -initrd "guess.elf,apps/guess.gw" "$@"
