@echo off
rem Builds gawinc\gawinc.exe, for working on the compiler and its tests (setup.ps1 and recompile.ps1 build the one in bin\).
rem The ready-made boot\bin\gawinc-windows-....exe builds the source, and the result builds it again.
cd /d "%~dp0.."
set arch=%PROCESSOR_ARCHITEW6432%
if "%arch%"=="" set arch=%PROCESSOR_ARCHITECTURE%
set target=windows-x64
if /i "%arch%"=="x86" set target=windows-x86
if /i "%arch%"=="ARM64" set target=windows-arm64
if /i "%arch%"=="ARM" set target=windows-arm32
boot\bin\gawinc-%target%.exe build -O1 --std std -I gawinc/gw/src -o gawinc\stage1.exe gawinc/gw/src/main.gw || exit /b 1
gawinc\stage1.exe build -O2 --std std -I gawinc/gw/src -o gawinc\gawinc.exe gawinc/gw/src/main.gw || exit /b 1
del gawinc\stage1.exe
