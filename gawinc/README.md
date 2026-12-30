# gawinc - the Gawin compiler

`gawinc` compiles Gawin (`.gw`) to native, **freestanding** executables for 10 operating-system targets, the
browser (WebAssembly) and 2 bare-metal targets. It is written in Gawin itself (`gw/`), emits LLVM IR and uses LLVM only as a back end (`clang -c`, `ld.lld` / `lld-link` / `ld64.lld`). The
runtime (`std/grt`) and the whole standard library are written in Gawin: no libc, no C runtime, no libgcc/compiler-rt.

| target | binary | runtime layer |
|---|---|---|
| linux-x64, linux-x86, linux-arm64, linux-arm32 | static ELF | raw system calls |
| windows-x64, windows-x86, windows-arm64, windows-arm32 | PE (.exe) | kernel32.dll only |
| macos-arm64, macos-x64 | Mach-O, signed ad hoc | libSystem only |
| browser-wasm32 (short: wasm32) | WebAssembly (.wasm + .js, or one .html) | the page: `std/grt/browser/gawin.js` (see `docs/LANGUAGE.md`, "Browser") |
| none-x64, none-arm64 | ELF kernel image (.elf) | serial port, no OS (see `docs/LANGUAGE.md`, "Bare metal") |

Programs for macOS can be built on every system: gawinc needs no Apple SDK, it writes the lists of what it uses of libSystem (and of
frameworks) itself. On Debian and Ubuntu it finds `ld64.lld` in `/usr/lib/llvm-*/bin`, on a Mac the LLVM of Homebrew.

## Building the compiler
`setup.ps1` / `setup.sh` in the root do all of it; after that `recompile.ps1` / `recompile.sh` builds changes.

gawinc needs a gawinc to be built. The first one is ready-made: `boot/bin/gawinc-<system>`, for Windows and Linux on
x64, x86, arm64 and arm32 and for macOS on arm64 and x64 (`gawinc-windows-arm64.exe`, `gawinc-linux-x64`, ...); setup takes the one for the computer it runs on. It has to understand the source of gawinc and std, so when these start to use something new in Gawin:

1. teach it to gawinc, without using it there or in std yet, and `recompile`
2. `recompile --boot` writes new files into `boot/bin` (for all ten systems, whichever one you are on); commit them
3. use it

`gawinc/build.sh` / `gawinc\build.bat` make a separate `gawinc/gawinc` for working on the compiler; the tests use that one.

Compiling Gawin programs needs the LLVM tools `clang`, `ld.lld`, `lld-link`, `ld64.lld` (for macOS), `wasm-ld` (for the browser), `llvm-dlltool` and `llvm-nm` - on `PATH`,
in `C:\Program Files\LLVM\bin`, or given with `--llvm <dir>` / `$GAWIN_LLVM`. The std library is found next to the
compiler (`../std`) or with `--std <dir>` / `$GAWIN_STD`.

## Usage

    gawinc prog.gw                          build for this machine (linux-x64 / windows-x64 / ...)
    gawinc run prog.gw -- a b               build into a temporary folder and run it with arguments a b
    gawinc check lib.gw                     type-check only (no main needed, nothing written); same as --check
    gawinc --target windows-arm64 prog.gw   -> prog.exe
    gawinc --target all prog.gw             all 8 OS targets: prog-linux-x64, prog-windows-x86.exe, ...
    gawinc --target none-x64 kernel.gw      -> kernel.elf, boots with: qemu-system-x86_64 -kernel kernel.elf -serial stdio
    gawinc --target wasm32 -o life.html life.gw   one page that runs by itself: open it with a double click
    gawinc --target wasm32 life.gw          -> life.wasm and life.js, for a page of your own
    gawinc --parse-only file.gw             syntax check only
    gawinc --emit-ir / --emit-obj           stop after the LLVM IR / the object file (written next to the output)
    gawinc --unchecked prog.gw              drop integer overflow / division / shift checks (bounds checks stay)
    gawinc -O0..-O3, -o <name>, -v          optimisation level (default -O2), output name, show commands
    gawinc -I <dir>                         extra import folder (gwpm passes one per package)
    gawinc version                          print the version

**Intermediate files** (`.ll`, `.o` / `.obj`, Windows import libraries, linker scripts) go to a fresh folder in the
system TEMP folder and are deleted when the build ends, also when it fails. Nothing is written next to your sources
except the executable. `--save-temps` keeps the folder and prints its path; `--temp-dir <dir>` picks its parent.

Bare-metal options: `--linker-script <file>` (default: x86-64 at 1 MiB with a Multiboot header, arm64 at 0x40080000 for
QEMU `virt`), `--entry <symbol>` (default `_start`), `--code-model kernel` for higher-half x86-64 kernels.

`NO_COLOR=1` or `GAWIN_COLOR=0|1` control coloured diagnostics. For projects with dependencies use `gwpm` (`gwpm/README.md`).

## Guarantees
* **No CRT.** Every function is compiled `no-builtins`/`nounwind`, without PIC or unwind tables, so LLVM cannot introduce
  calls such as `strlen` or `memcpy` on its own. After compiling, `llvm-nm -u` checks the object file: an undefined symbol
  that is not an explicitly declared `extern` import is a build error. Quad-precision (`f128`) arithmetic, 64-bit division
  on 32-bit CPUs and the memory functions LLVM may call are implemented in Gawin (`std/grt`).
* **Diagnostics** show file, line, column, the source line with a caret and a `help:` hint; many errors are reported per
  run; misspellings get "did you mean". Warnings: unused variables, Gawin Style Guide naming.
* **Safety checks** (see `docs/LANGUAGE.md`): strict typing, checked integer arithmetic, bounds checks, exhaustive `match`,
  mandatory handling of errors, `none` only in `?T`, raw pointers only in `unsafe`, three-level visibility (`pub`, module,
  `#` file-private) for functions, types, constants and fields, ownership (SRC) with compile-time use-after-move errors
  and automatic `drop()`.

## Layout of the sources (`gw/src/`)

| | |
|---|---|
| reading, tokens | `lexer.gw` |
| syntax tree, parser | `ast.gw`, `parser.gw` |
| imports, names, types and their layout, traits, compile-time values | `load.gw`, `types.gw`, `resolve.gw`, `consteval.gw`, `numbers.gw` |
| values, conversions, scopes, function instances | `gen.gw` |
| expressions, places, operators, text | `expr.gw` |
| calls, generic arguments, visibility, narrowing | `calls.gw` |
| statements, loops, `if`, `match` | `stmt.gw` |
| `?T`, `T, !!E`, variants, `dyn` | `unions.gw` |
| ownership, drops, views | `own.gw`, `views.gw` (views that got old) |
| C ABI | `abi.gw` |
| debug information | `debuginfo.gw` |
| functions, the module | `program.gw`, `startup.gw` |
| command line, running LLVM | `driver.gw`, `main.gw` |
| what only gawinls uses | `tools.gw` |

gawinc builds itself three times (by `setup`, `recompile` and `tools/bootstrap_gawinc.sh`): stages 2 and 3 must be the same file.

The first gawinc was a C++ program. Today no C++ is left in gawinc, gwpm and gawinls: the ready-made gawinc in `boot/bin` starts the
bootstrap. Keep it in the repository, because nothing else can build Gawin from scratch.
