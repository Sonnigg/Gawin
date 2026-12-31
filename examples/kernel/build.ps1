# Builds the kernel and the programs in apps/, and starts it in QEMU (more QEMU options can follow: .\build.ps1 -m 256).
# QEMU for Windows: https://www.qemu.org/download/#windows (add its folder, e.g. C:\Program Files\qemu, to PATH).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
gawinc build --target none-x64 -o kernel.elf kernel.gw
if ($LASTEXITCODE -ne 0) { exit 1 }
gawinc build --target none-x64 --linker-script apps/app.ld --entry app_main -o guess.elf apps/guess.gw
if ($LASTEXITCODE -ne 0) { exit 1 }
# every file after -initrd becomes a file in the kernel
qemu-system-x86_64 -kernel kernel.elf -initrd "guess.elf,apps/guess.gw" @args
