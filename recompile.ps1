<#
.SYNOPSIS
    Builds gawinc, gwpm, gawinls, gawinpad and timer again, with the gawinc and gwpm (all written in Gawin) that are in bin\.
.DESCRIPTION
    setup.ps1 is only needed once: it makes the first gawinc and gwpm, starting with the ready-made gawinc in boot\bin. After that, use this script.
    The work is done by recompile\recompile.gw, a Gawin program; this script builds and starts it.
.EXAMPLE
    .\recompile.ps1
.EXAMPLE
    .\recompile.ps1 gawinc gwpm
.EXAMPLE
    .\recompile.ps1 --back
#>
$ErrorActionPreference = "Continue"
$onWindows = $env:OS -eq "Windows_NT"
$ext = if ($onWindows) { ".exe" } else { "" }
$bin = Join-Path $PSScriptRoot "bin"
$gawinc = Join-Path $bin "gawinc$ext"
$tool = Join-Path $bin "recompile$ext"
$source = Join-Path (Join-Path $PSScriptRoot "recompile") "recompile.gw"
if (-not (Test-Path $gawinc)) {
    Write-Host "There is no $gawinc yet: run setup.ps1 first." -ForegroundColor Red
    exit 1
}
if ((-not (Test-Path $tool)) -or ((Get-Item $tool).LastWriteTime -lt (Get-Item $source).LastWriteTime)) {
    & $gawinc build -O2 --std (Join-Path $PSScriptRoot "std") -o $tool $source | Out-Null
    if (-not (Test-Path $tool)) {
        Write-Host "recompile.gw could not be built: run setup.ps1." -ForegroundColor Red
        exit 1
    }
}
& $tool @args
exit $LASTEXITCODE
