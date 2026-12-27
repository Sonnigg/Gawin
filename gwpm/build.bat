@echo off
rem Builds gwpm\gwpm.exe, for working on it and its tests (setup.ps1 and recompile.ps1 build the one in bin\).
cd /d "%~dp0.."
if not exist gawinc\gawinc.exe call gawinc\build.bat || exit /b 1
gawinc\gawinc.exe build -O2 --std std -I gwpm/gw/src -o gwpm\gwpm.exe gwpm/gw/src/main.gw || exit /b 1
