# Changes made to existing Gawin files

Everything that was already defined keeps its meaning; these edits fix code that did not type-check under the
language rules, or follow the decision that `!!T` is the error path only.

* `std/core/errors/Errors.gw` - `Definitely` removed; only `Error` remains. Every `core::errors::Definitely(!!E)` in the
  std and the examples became `!!E` (`Optionals.gw`, `Vector.gw`, `Strings-default-owned.gw`, `examples/none.gw`, `examples/types.gw`).
* `std/core/vector/Vector.gw` - growth uses `cap + cap / 2` (integers cannot be multiplied by `1.5`); `clone` casts the new
  buffer to `ptr[T]`; `drop` takes `mut inst` (it assigns to it).
* `std/math/Math.gw` - variables that are reassigned are `mut`; integer exponents are converted with `as f128`.
* `std/core/unicode/Unicode.gw` - the empty stubs are implemented; `__iterator[T]` is defined here.
* `std/core/strings/*` - additions: `substr find contains starts_with ends_with trim split to_lower to_upper to_int`
  on `str`, `to_string()` (str -> String).
* `std/oses/windows/Windows.gw` - the raw `__LLVM` wrappers returned `!!T` for successful values; they now use
  `extern "kernel32"` imports and return `T, !!DWORD` (the Win32 error code). `std/oses/linux/Linux.gw` was empty and now
  has the matching raw system calls.
* `examples/functions.gw` - `possible_error` returns `str, !!str`. `examples/calculator.gw` was rewritten so that it runs
  (it used string functions that did not exist and a non-exhaustive match).
* New: `std/grt/*` (the runtime in Gawin), `std/os/*`, `std/grt/Quad.gw`, `gawinc/`, `tests/`, `tools/`, `docs/`.
  The old `bootstrap_cpp_gawin/` is no longer used and can be deleted.

## print, println, panic, ... are Gawin functions in std/core/io

* `print`, `println`, `eprint` / `eprintln` (new: standard error), `panic`, `assert` (new), `exit`, `readln`, `preadln`
  are no longer compiler intrinsics: they are ordinary `pub` functions in `std/core/io/Io.gw`, written in Gawin on top
  of `grt`. Every program can call them without an import; a module that declares its own `print` uses its own. Unqualified
  names are found in the current module, then the prelude (`core`, then `grt`), then other modules. `core::io::println(...)` reaches them by name.
* `print` / `println` take any number of values: `println("total:", n)`. An interpolated string is still written piece
  by piece without building a string, so printing in a loop allocates nothing.
* A value whose type has `as_str()` prints as that string: `println(my_string)` prints the text, no longer the
  `String { data: ... }` dump.
* Language additions that make this possible (see LANGUAGE.md, "Compile time"): `const for` in function bodies,
  `__KIND(T)`, `__SIGNED(T)`, `__BITS(T)`, `__HAS(T, "m")`, `__LINE` / `__FILE` (the caller's as default arguments),
  the `never` return type, and `__FORMAT` functions (borrow their arguments, receive interpolations in pieces).
* `grt`: new `write_fd(fd, p, n)`; its own two `panic("out of memory")` calls pass a line.
* gawinls: hover, go-to-definition and signature help for these functions now show their real definition; completion
  offers them from `core::io`. VS Code extension 0.1.2 highlights the new intrinsics.

## gwpm 0.2.0: publishing, registry v2, checksums, backtracking

* **`gwpm publish`** releases the current commit: it checks the manifest (description, license, version requirements,
  no path dependencies), a clean tree, a free name and version, and that the package compiles; then it tags
  `v<version>`, pushes the tag, verifies the remote has it, and writes the registry entry with the commit id and a
  SHA-256 checksum. Registries that refuse direct pushes get a branch `gwpm/<name>-<version>` and a pull-request link.
  `--dry-run`, `--allow-dirty`, `--no-verify`, `--no-push`.
* **`gwpm yank`**, **`search`**, **`info`**, **`outdated`**, **`verify`**, **`registry init | check [--deep] | upgrade`**.
* **Registry format 2:** `index.pl` plus `packages/<name>.pl` per package, with pinned commits, checksums,
  dependencies, publish dates and yanked flags. The old single-file `index.pl` is still read.
* **Default registry** `https://github.com/Sonnigg/gawin-registry`; `GAWIN_REGISTRY`, `"registry"` and named
  `"registries"` in `~/.gawin/config.pl`; `GAWIN_REGISTRY=none` turns it off.
* **Lock file format 2** records a checksum for every downloaded package; a download or cached copy that does not match
  the lock or the registry is refused. Format 1 files are upgraded by the next `gwpm install`.
* **Backtracking resolver**: older versions are tried when the newest one conflicts; conflicts name every requirement.
  A failed resolution fetches the involved repositories once and retries.
* **CI options** `--locked`, `--offline`, `--frozen` (and `GWPM_OFFLINE`, `"offline"` in config.pl).
* **Robustness:** a file lock on the cache for parallel runs, retries for network fetches, `GIT_TERMINAL_PROMPT=0`.
* **Security:** gwpm no longer runs anything through a shell (fork/exec, `CreateProcessW`), so paths, URLs and refs
  cannot inject commands; `-`-prefixed URLs and the `ext::` / `fd::` transports are refused.
* Manifests: new keys `gawin` (the gawinc versions a package needs, checked before building), `keywords` (search);
  `repository`, `homepage` and `authors` are now used. Version tags whose `gawin.pl` disagrees are ignored.
* **gawinc** also starts clang, ld.lld, lld-link, llvm-dlltool, llvm-nm and `gawinc run` programs without a shell
  (shared `proc.hpp`): a path containing `$(...)`, backquotes or `%VAR%` was expanded before.

## gawinc 0.3.0: module-scoped names, function pointers, C layouts; HashMap, Unicode 17, Win32/COM bindings

Compiler (`gawinc`):
* **Names belong to their module.** Two modules may both declare `Point`, `make`, `LIMIT` or `Mode`: `alpha::Point` and
  `beta::Point` are different types, and each module's own code uses its own. An unqualified name that several imported
  modules declare is an error that lists the choices (`'Point' is ambiguous ... write alpha::Point or beta::Point`); the
  current module's declaration wins, then the runtime's. Before, the last one loaded silently replaced the others.
* **Function pointers:** `func(T, U) -> R`, with a calling convention `stdcall func(...) -> R`. A function name used as a
  value is its address; calls work through variables, parameters, arrays and struct fields (`vtbl.Release(obj)`).
  Making one from a raw pointer needs `unsafe`. Signatures and conventions must match exactly.
* **C layouts:** structs are laid out exactly as the target's C compiler does (checked against clang on all 8 targets);
  **unions** are real (every member at offset 0; they were an 8-byte placeholder); `__PACK[n] struct` is `#pragma pack(n)`.
* Struct literals: `..` at the end gives every field not written its default, or zero: `WNDCLASSEXW { cbSize: 80, .. }`.
  ALL-CAPS C type names (`RECT { left: 0, .. }`) are accepted as struct literals.
* **Constant arrays:** `const TABLE: [N]u32 = [ ... ]` is a read-only global, indexed in place; unused ones cost nothing.
* Ownership: moving a value on a path that then returns no longer counts as a move for the other paths, also inside
  loops (`if found { return take(v) }`). Moving and then `continue` is still an error.
* A soft (`?void(!!E)`) result can be used directly as a value (an unhandled error panics); `return none` works in
  functions returning `?T, !!E`. Printing a reference prints what it refers to.
* Imports from the standard library follow the path: `import win32::ui::shell::common` picks `win32/ui/shell/common.gw`.
  Clear errors for Win32 modules on non-Windows targets and for bindings that are not unpacked.
* `--check-all` type-checks every declaration of every loaded file, the standard library included.
* Fixes: `stdcall` function definitions produced invalid LLVM IR on x86; `-o app.exe` no longer writes `app.exe.exe`;
  the standard-library loader read every std file in full to look for its marker; a crash when an import name and a
  folder had the same name.

Standard library:
* `core::map` (`std/core/map/HashMap.gw`, always available): `HashMap[K, V]` and `HashSet[T]`, open addressing,
  `insert get contains remove len clear reserve entries keys values`; `hash()` for all integers, bool, char, str, String;
  `hash_combine` for struct keys. The map owns its entries (they are dropped exactly once).
* `core::unicode` now covers all of **Unicode 17.0.0**: `Tables.gw` is generated from the Unicode Character Database by
  `tools/gen_unicode.py`. New: `category is_numeric is_letter is_mark is_punct is_symbol is_control is_pictographic
  is_assigned to_title case_fold UNICODE_VERSION`. Grapheme clusters follow every rule of UAX #29 and pass all 766 cases
  of the UCD's GraphemeBreakTest (`tests/run/unicode_conformance.gw`, also generated).
* **Win32 and COM bindings, generated** by `tools/gen_win32.py` from Microsoft's win32metadata: 304 modules
  (`import win32::ui::windows_and_messaging`, `win32::system::com`, `win32::graphics::direct3d12`, ...) with the
  original names: typedefs, enums, constants, structs and unions, callbacks, ~17,000 functions, ~7,600 COM interfaces
  (`IFoo::iid()`, `ptr[IFoo]` methods such as `obj.Release()`), class ids. Setup unpacks them from
  `tools/win32-bindings.zip` into `std/oses/windows/win32/`. Not bound yet: the ~1% of functions and COM methods that pass a
  struct by value (listed at the end of each module).

## gawinc 0.2.0, gwpm 0.1.0

Compiler (`gawinc`):
* **No more intermediate files next to the sources.** `.ll`, `.o` / `.obj` and the Windows import libraries are built
  in a private folder in TEMP and removed afterwards (also after a failed build). `--save-temps` keeps them,
  `--temp-dir` moves them. `--emit-ir` / `--emit-obj` still write their result next to the output, as asked.
* New commands: `gawinc run file.gw [-- args]` (build into TEMP and run), `gawinc check`, `gawinc build`,
  `gawinc version`. More than one input file and a missing input file are now clear errors.
* **Three-level visibility is enforced**, as designed: `pub X` (everywhere), `X` / `exposed` (the module), `#X` (the
  file). Before, only functions and fields were checked and `#` names were not private at all; now structs, enums,
  variants, type aliases, constants and globals are checked too, and `#` names are private to their file. Default
  arguments and field defaults are checked where they are declared.
* **Bare-metal targets** `none-x64` and `none-arm64` for kernels: Multiboot-bootable x86-64 images (start-up code that
  enters long mode and enables SSE), arm64 images for QEMU `virt`, a serial console, a heap that a kernel can replace
  (`grt_set_heap`), `--linker-script`, `--entry`, `--code-model`. New runtime layer `std/grt/none/Sys.gw` and the
  `metal` module (`std/oses/none/Metal.gw`) with port I/O, interrupts, control registers, MSRs, timers and MMIO.
* `volatile_read()` / `volatile_write(v)` on raw pointers.
* Diagnostics: errors about types now carry the source line; visibility errors say which file or module owns the name.

Package manager (`gwpm`, new):
* Manifest `gawin.pl` in a data-only subset of Perl (`my $pkg = { ... };`), path / git / registry dependencies,
  semantic-version requirements, transitive resolution with clear conflict messages, `gawin.lock`, a download cache in
  `~/.gawin`, and the commands `new init add remove install update build run check test tree clean`.

Other:
* `setup.ps1` / `setup.sh` phase 2 builds `gawinc` and `gwpm` into `bin/` (it used to build the removed
  `bootstrap_cpp_gawin`).
* Tests: visibility (`tests/run/visibility.gw`, `tests/fail/visibility_*.gw`, helpers in `tests/modules/`), bare metal
  (`tests/run/baremetal.gw`, run in QEMU), volatile access, and `tools/test_gwpm.py` for the package manager.
* `examples/kernel/kernel.gw`: a small kernel with a serial shell.

## gawinls 0.1.0 (language server), Gawin for VS Code 0.1.0

* **gawinls**, a Language Server Protocol server built on the compiler itself: diagnostics while typing (debounced,
  on unsaved buffers, continuing after the first error), hover with inferred types, signatures and doc comments,
  go to definition / declaration / type definition, references, document highlights, rename across the package,
  context-aware completion (members, `module::`, `Enum::`, static functions, imports, scope, keywords, snippets),
  signature help, document and workspace symbols, folding, formatting, semantic tokens, inlay hints and quick fixes.
  gwpm packages and `gawin.lock` dependencies are found automatically. See `gawinls/README.md`.
* gawinc: an optional `Recorder` (`gawinc/src/recorder.hpp`) observes name resolution; `keepGoing` checks every
  function body even after errors; `Compiler::overlay` reads unsaved buffers. Positions are now kept for struct
  fields, enum members, variant cases and struct-literal field names. None of this changes what gawinc does.
* gawinc fix: an unterminated `unsafe[` or `__ABI[` read past the end of the token list (found by fuzzing the server).
* The VS Code extension (`others/g_syntax_highlighting`) now starts gawinls, has settings and commands, and its
  grammar knows `union`, `extern`, `char`, `isize`, `i128`, `u128`, `__ARCH` and `__TARGET`. Publisher id: `sonnigg`.
* `setup.ps1` / `setup.sh` build `bin/gawinls` as well.
* Tests: `tools/test_lsp.py` (end-to-end over the protocol), `tools/fuzz_lsp.py` (robustness, also under sanitizers).

## Traits, C ABI for structs by value, freed strings (gawinc 0.4.0)

* **Traits**: `for Name => { func f() -> T }` and `for static Name => { func g() -> Self }`, satisfied structurally,
  bounds `[type T: A + B]`, `T::f()` on type parameters, explicit type arguments `f[T]()`, `if T: Display`,
  `__IMPLEMENTS(T, ...)`. New `std/core/traits/Traits.gw` (`Display`, `Hash`, `Default`). `HashMap` / `HashSet` keys
  require `Hash`; `print` uses `Display`. gawinls shows traits in hover, completion, outline and semantic tokens.
* **C ABI**: structs, unions and arrays by value follow the target's C convention for `extern`, `__ABI` and
  calling-convention functions (new `gawinc/src/abi.inc`); `comcall` for COM methods; `--link <file>`.
  `tools/gen_win32.py` now binds struct-by-value functions, function-pointer types and COM methods
  (unbound declarations: 2432, previously 5225); `tools/win32-bindings.zip` regenerated.
* **String memory**: `str` carries an owner word and run-time strings are reference counted and freed (a loop of 2
  million interpolations used 560 MB, now 13 MB). New in `grt`: `str_alloc`, `str_retain`, `str_release`,
  `live_allocations`; `str.ref_count()`; `Vector` drops its elements; `__DROP_IN_PLACE`.
* Tests: `tests/run/traits.gw`, `tests/run/string_memory.gw`, `tests/fail/trait_*.gw`, `tests/abi/*` with
  `tools/test_abi.py` (run by `tools/ci.sh`).
* Not done yet: the result of an `if`/`match` expression that is stored is counted once too often (a small leak, no
  crash), and error payloads of type `str` are not released.

## Modules, visibility, tests (gawinc 0.4.1)

* **Module resolution**: importing a module loads all of its files (every file in the folder that declares the
  module; before, only the file named like the import); `import a::b::c` finds `a/b/c.gw` or the folder `a/b/c/` in
  the project and in `-I` / package folders (before, only in the std); a file whose name differs from its module is
  found by its `module` line in `-I` folders too; a module of the program must be imported to be named; a qualifier
  must match the declaring module (`kit::Item` no longer finds `shop::Item`); clearer errors for unknown modules, missing
  names and missing imports.
* **Visibility fixes**: members of an `exposed` enum and constructors of an `exposed` variant could be used from other
  modules; an `exposed` trait could be used as a bound; `for x: other::Hidden` was accepted. Two files of one module
  could not each have their own `#name` function (both calls went to one of them). `const if m::T: m::Trait` parses.
* `--check-all` now also type-checks methods of the program's own files (it skipped every method before).
* Fix in `std/oses/linux/Linux.gw`: `close()` ended with an expression that counted as its return value.
* `tests/modules/visbad.gw` moved to `tests/modules/bad/visbad.gw` (it is module visshapes in another folder; with
  whole-module imports it would otherwise be loaded by every `import visshapes`).
* Tests: `tests/modules/{shop,shop_extra,mid,cycle_a,cycle_b,renamed_module}.gw`, `geo/shapes/`, `kit/`;
  `tests/run/modules_{exposed,paths,same_module}.gw`; 27 `tests/fail/modules_*.gw`. `tools/run_tests.py` also runs
  every run test with `--check` for each target, and every fail test both with `--check` and as a real build
  (`// flags:` adds options). `tools/test_lsp_modules.py`: gawinls on the visshapes module and the import paths
  (diagnostics compared with `gawinc --check`), run by `tools/ci.sh`.
* Known, not changed: `std/core/references/References.gw` declares `for thing: &T1, &T2` with `T1`/`T2` undeclared;
  methods of std files are therefore not part of `--check-all` yet.

## gawinc 0.5.0, gwpm 0.3.0 (written in Gawin): debug info, dyn Trait, the memory model completed

* **gwpm is written in Gawin** (`gwpm/gw`, about 3000 lines in 11 files: manifests, semver, SHA-256, git, registries,
  the backtracking resolver, the lock file, build / run / test, publish / yank, registry init / check / upgrade). The
  C++ gwpm 0.2 builds it, then it builds itself; the second and third builds are the same binary
  (`tools/bootstrap_gwpm.sh`). Setup does this and installs it as `gwpm` (the C++ one stays as `gwpm-boot`; if the
  bootstrap fails, the C++ gwpm stays `gwpm`). It passes every gwpm test (`tools/test_gwpm.py --gwpm ...`), also under
  valgrind, and type-checks for all Windows and Linux targets. Same commands, options, messages, manifest, lock and
  registry formats as gwpm 0.2; the download cache is shared.
* **Debug information**: `-g` (see LANGUAGE.md, "Debugging"); new `std/debug/` (gdb printers, natvis).
* **`dyn Trait`**: dynamic dispatch through vtables (LANGUAGE.md, "Traits"). New test `tests/run/dyn_dispatch.gw`.
* **Memory model** (LANGUAGE.md, "Ownership"): field / element / global assignment drops the old value; a type's own
  `drop()` is followed by its parts; `Vector` now really drops elements that need only their parts dropped (before,
  `Vector[Vector[str]]` leaked every inner Vector); `if` / `match` / `else` values move the variables they pick; else
  handlers that leave keep moves local; statement temporaries live until their statement ends (`for x in f().items()`
  used a freed Vector before); condition temporaries end with the condition (an `else if` condition released a string it
  never made); the heap detects double frees. New test `tests/run/memory_model.gw`; `tools/test_memory.py` runs every
  test under valgrind at -O0 and -O2.
* Language: `a + b` on strings, string ordering (`<` ...), narrowing in `&&` / `||` and after `if x == none { return }`,
  `mut g: ?T = none` globals, `f[T]` as a function value, `*mut r = v` for a `mut r: &T` parameter.
* std: `os` folders, paths, processes, locks (Linux system calls; kernel32 on Windows), `core::sort`, `str.find_from /
  rfind / replace`, `grt` string ordering.
* Fixes: allocas aligned for `f128` / `i128` at -O0; `__chkstk` for big stack frames on Windows; arm32 -O0 builds no
  longer need the unwinder; an untyped `if c then 4096 else cap * 2` takes the other branch's type; returning a local
  `str` from a `T, !!E` function and `return !!Error(err)` freed twice.
* The emulators used by the tests (`tools/emurun.py`, `tools/pe_emurun.py`) run child processes (clone / execve,
  CreateProcessW), so `os::run` is tested on all 8 targets.
* CI (`tools/ci.sh`): new stages 4b (debug info), 4c (valgrind), 6b (the gwpm bootstrap and its tests).

* References (0.5.0): changing something through a `&T` needs `*mut`, and methods say whether they may (`for *mut v: T`).
  `Vector.gw`: `push_back` moved into a `for *mut vec` block. `HashMap.gw`, `Unicode.gw`, `Rng.gw`: `for mut` -> `for *mut`.

## gawinls 0.2.0: written in Gawin, works in the files of std

* **gawinls is written in Gawin** (`gawinls/gw`) and contains the compiler written in Gawin. Same features, same answers
  (`tools/test_lsp_same.py` compares them with the C++ one), about a third of the memory. Setup builds it after gawinc and keeps the
  C++ one as `gawinls-boot`; `recompile` needs no C++ compiler any more.
* **The files of `std` work like your own**: diagnostics, hover, completion, go to definition, find references and rename. Generic
  code that nothing uses and the `const if` branches of other targets now have hovers too, in every file.
* `gawinc/gw/src/main.gw` is now `driver.gw`; `tools.gw` is new (what only gawinls uses).
* Fixes in both compilers, found by writing it:
  * a `return` without a value in a function `-> !!E` (and `return none` in one without a result) did not free the locals;
  * dropping a type that holds itself (`struct Node { children: Vector[Node] }`) freed only the first level;
  * a move followed by `continue` or `break` no longer counts as "may have been moved" for what comes after the `if`;
  * "changes what this reference looks at" compared only the name of the method, not the type it belongs to;
  * a `const for` inside another one with the same counter name lost the outer counter.
* Fixes in std: `HashMap.insert` over an existing key, `remove` and `clear` leaked a `str` key or value; `os::cwd` leaked its buffer
  on Linux; `sort_by` frees elements with a `drop` twice, because its `less` takes them by value: use the new `sort_with` for those.
* New in std: `core::sort::sort_with`, `os::input_ready`.

## `__UNSAFE`

* `__UNSAFE func` and `__UNSAFE struct` (or `union`): only unsafe code may use them (see `__UNSAFE` in LANGUAGE.md). `unsafe func`
  stays what it was: the body is unsafe, callers need nothing. In gawinc, gawinls (hover, completion) and the syntax highlighting.
  Tests: `tests/run/unsafe_only.gw`, `tests/fail/unsafe_only_*.gw`.

## Gawin builds Gawin; `$(T)`, `__COMPILE_STOP`

* **No C++ in the bootstrap any more.** `boot/bin` has a ready-made gawinc for Windows and Linux (x64). `setup` starts with it: it
  builds `recompile`, and `recompile --setup` builds gawinc, gwpm and gawinls. `recompile --boot` makes new files for `boot/bin`.
  The C++ gawinc, gwpm and gawinls (`*/src`) stay as they are and do not get new features. The `*-boot` programs that older setups
  left in `bin/` are not used any more. `gawinc/build.*`, `gwpm/build.*` and `gawinls/build.*` build the Gawin versions.
* `$(T)` is the name of a type as text, and `$(x)` works outside of strings.
* `__COMPILE_STOP(msg)`: an error of your own, at compile time.
* `__HAS_DROP(T)`: whether copying the bytes of a `T` would drop something twice.
* `f[Vector[i32]]()` and `f[ptr[u8]]()`: such type arguments were refused in calls.
  Tests: `tests/run/type_names.gw`, `tests/run/has_drop.gw`, `tests/fail/compile_stop*.gw`.

## gawinls finds the same modules as gawinc

* A file is checked as part of the program it belongs to, not as a program of its own: names from modules that only `main.gw` imports are
  known everywhere (README of gawinls, "Which program a file belongs to"). All open files of a program share one analysis.
* While typing, completion looks only at the functions of the current file; it no longer takes a variable of the same name from
  another function.
* Find references and rename include struct literals whose type was already clear (`f(Point { x: 1 })`).
* A file with an unreadable token no longer hides the rest of the program.

## A module can have several names

* `module std::core::vector, core::vector, vector`: one module, and every name leads to it, in imports, in front of `::` and in
  the `module` lines of its other files. See LANGUAGE.md, "Modules and imports".
* gawinls knows them all: completion after each name, hover on the `module` line, go to definition.
* `boot/bin` was renewed, so the std and the compiler may use this.

## Gawin in the browser

* New target `browser-wasm32` (`--target wasm32` for short): WebAssembly without any C or JavaScript library, `std/grt/browser`,
  `std/os/browser` and the module `browser`. `-o page.html` makes one file that runs by itself. See LANGUAGE.md, "Browser".
  The run tests also run for it (`tools/run_browser.mjs`, Node), and `tools/test_browser.py` uses a real Chromium.
* `str` is UTF-16 there, as on Windows.

Found on the way, for every target:

* `/` and `%` of `i128` and `u128` crashed gawinc. They work now, without a C library (`std/grt/Rt128.gw`).
* Constants above 2^63 were negative as `i128` / `u128`, and `"$(x)"` / `println(x)` showed only the lower 64 bits.
* Large arrays and structs are copied as a block of memory. Before, LLVM made one instruction for every element, which took
  minutes to compile and hundreds of kilobytes for an array of 32400 bytes.
* A global variable that holds a function can be called: `on_done(5)`.

## The target of a file, for the editor

* `//@win64`, `//@win32`, `//@win-arm64`, `//@win-arm32`, `//@linux64`, `//@linux32`, `//@linux-arm64`, `//@linux-arm32`, `//@wasm32`
  at the top of a file: gawinls looks at the file for that target. gawinc ignores it. See gawinls/README.md, "The target".

## Threads

* `import thread`: `thread::start`, `Mutex`, `Channel`. The compiler refuses references into another thread and unprotected
  globals. In the browser threads take turns, and waiting no longer holds up the page. See LANGUAGE.md, "Threads".
* `atomic` works. Before, the word was accepted and ignored.
* The runtime is made for threads: memory blocks are kept per thread, strings are counted atomically once there is a second
  thread, `println` writes whole lines, `rng` has a generator per thread, `os::set_env` / `getenv` / `run` may be used at the same time.
* **32-bit Windows programs did not start on a real Windows**: they asked kernel32 for `ExitProcess@4` instead of `ExitProcess`.
  The tests did not notice because the emulator accepted that. With Wine or qemu-user installed, `tools/run_tests.py` uses them now.
* A struct of yours with the name of one inside the runtime (`Q`, `DivMod64`) broke the build.

## timer in Gawin, no C++ in setup

* `src_exec/timer.gw` replaces `timer.cpp`: the same options, output and `benchmark.csv`, now on Linux too. New: `-dcores` lets the
  program use every core. An option after the program's name belongs to the program, a program that cannot be started is an error,
  and runs that end with an error are counted. `recompile` builds it (`recompile timer` only this one).
* `gfree`, `glld` and `gstdo` are gone, and with them the steps of `setup` that compiled and ran them. `setup` needs `clang` and
  `lld` as before, but no C++ compiler.

## Views that got old, and to_own()

* Using a reference, slice, text or iterator after the value that it looks into was moved or may have moved its memory is an error now.
  Before, `s := v.as_slice(); v.push_back(1); s[0]` read freed memory, and so did a `push_back` inside `for x in v`. See LANGUAGE.md,
  "Views get old"; the code is `gawinc/gw/src/views.gw`.
* `.to_own()` for slices (`OwnSlice[T]`, in `Slices.gw`), references (`References.gw`) and texts (`Strings-default-slice.gw`). New: `__COPYABLE(T)`.
* The check found bugs of this kind in Gawin itself: gawinc kept a reference into a hash map while adding to it (`own.gw`), and gawinls did
  the same with its analyses and line tables.
* `v.__name` in a method was empty when an argument of the call contained another method call.
* A constant that is defined by itself (`const A := A`) is an error; it crashed gawinc and gawinls.
* A struct that contains itself is an error, as for variants (it crashed as well).
* gawinls forgets a file as soon as it is closed. Before, it waited until the editor was quiet: opening and closing many files without a
  pause kept about 12 MB for each (5.6 GB in `tools/test_lsp_fuzz.py`, now 102 MB).

## Setup on every architecture

* `boot/bin` has a ready-made gawinc for all eight systems, `gawinc-<system>[.exe]`; `setup.ps1` and `setup.sh` take the right one. Before,
  there were only `gawinc.exe` and `gawinc`, both for x64. `recompile --boot` makes all eight.
* When winget or the package manager cannot install LLVM, setup downloads the LLVM for this architecture. The download did not work before:
  `setup.sh` put its own messages into the address, and LLVM has other file names now (`.msi` on Windows). With apt, `lld` is installed too.

## Code that nothing uses is checked

* `gawinc` reports errors in generic functions, methods and types of the program that nothing uses. Before, it said nothing: only gawinls
  looked at them, and only for unknown names. Both use the same check now (`try_the_rest` in `gawinc/gw/src/tools.gw`): see LANGUAGE.md, "Traits".
* It tries such a function with two different types for `T`. An error counts when it is the same both times and does not name `T`.

## macOS

* Two new targets, `macos-arm64` (Apple Silicon) and `macos-x64` (Intel), with everything that Linux and Windows have: files, programs, locks,
  threads, `-g` (DWARF, in a `.dSYM`). `--target all` and `recompile --boot` include them. They can be built on every system, without an Apple SDK.
* The runtime is `std/grt/macos`, `std::os` is in `std/os/macos`. Everything goes through libSystem, as everything on Windows goes through
  kernel32: Apple does not keep the numbers of its system calls stable. No C runtime is linked into the program.
* `oses::macos` has contents now. `libsystem` is the module with the functions of libSystem that std uses.
* `extern` functions tell LLVM to widen small integers (`i8`, `u16`, `bool`), which C compilers rely on. On every target.
* `tools/macho_emurun.py` runs Mac programs elsewhere, in an emulator: `tools/run_tests.py` uses it. `.github/workflows/macos.yml` runs setup and
  the tests on real Macs.

## The compile-time language

* `const for f in x` / `const for f, type F in x`: a round for every field of a struct, with `f.__name`, `f.__index`, `f.__count`; also
  as a field generator in struct literals (`T { const for f in x { ... } }`). See LANGUAGE.md, "Compile time". New file `gawinc/gw/src/fields.gw`.
* Ordinary functions run while compiling, wherever a constant is needed: `const A := sq(7)`, `const CRC := crc_table()`. The compiler interprets
  them (`gawinc/gw/src/ctrun.gw`), with the same overflow, `as` and bounds rules as the running program; a `panic` is a compile error.
  A function that returns an array gives an array constant.
* "global 'X' is not a compile-time constant (phase 1 supports constant globals only)" is now "global 'X' is not known at compile time", and the
  help says what stopped it (for example `'println' cannot run at compile time: printing needs the running program (line 3 of a.gw)`).
* `std/tuple-duo-triple/Tuple.gw`: `show()` uses `as_str()`, so both write a tuple the same way.

## Methods of every type: clone(), as_str(), hash(), show(), default()

* New prelude file `std/core/auto/Auto.gw`: `for x: type T` methods that every type has, written in Gawin with `const for f in x`. A struct
  needs nothing to be cloned, written, hashed (a `HashMap` key) or defaulted. Its own methods still go first. See LANGUAGE.md, "Traits".
* gawinc: a `for x: type T` method is the last choice (after `Vector[type T]`), is not used for a reference (that uses the method of what
  it looks at), and is never what `"$(x)"` calls. The ones in std see every field.
* `__HAS(T, "drop")` is true also for a drop written `for static T => { func drop(mut x: T) }`, as Vector's is.
* Because every type is `Cloneable` and `Display` now, the tests `traits`, `receiver_bounds_pack`, `receiver_bound_missing` and
  `to_own_no_copy` ask about other traits / types.
* The boot compilers in `boot/bin` are new: an old gawinc cannot read Auto.gw (it uses `const for f in x`).

## Stability, __DEPRECATED, and closing gaps

* `docs/STABILITY.md`: the syntax and std never shrink; what is retired gets `__DEPRECATED("...")` and keeps working.
* `__DEPRECATED("why")` before a function, method, struct, constant or global: every use is a warning (not in std, not in deprecated code).
* `x.m[T](...)`: type arguments of a method (`b.conv[f64](1)`). Before, `x.m[T]` was always an index and the call failed.
* `==` uses a type's own `equals(other: &T) -> bool`. New: `Vector.equals` and `Vector.hash` (`std/core/vector/Vector.gw`),
  `String.equals` (`std/core/strings/Strings-default-owned.gw`), and `equals()` of every type (`std/core/auto`).
  Fix: `==` on two Vectors or Strings compared where their memory is, so equal ones were not equal. A struct with its own `drop()` and no
  `equals()` can no longer be compared with `==`.
* At compile time: methods, static functions, `&x`, `!!Error(...)` and `else` handlers; `if`, `match` and array indexing as constants;
  `s.data[i]` of a `str`.
* `tests/fail/auto_hash_vector.gw` became `auto_hash_own_drop.gw`: a Vector has a hash() now.

## !!Error is std code: error constructors of your own

* `!!Error(x)` calls `Error` from `std/core/errors/Errors.gw` (`struct !!func`), instead of the compiler knowing the name. Any
  `struct !!func` works the same way: `!!NotFound(path)` for an error type of your own. `!!T { .__data: x }` makes the error itself.
  `!!Error[u8](5)` gives the type. Calling one without `!!` is an error. What `!!Error(x)` means did not change.
* At compile time: generic functions (types from the arguments, given, or their default), methods of generic types, error constructors.
* `tests/fail/ct_generic_method.gw` became `ct_const_generic.gw`: generic methods run at compile time now.

## The language server crashed on tests/run/ct_functions.gw (Windows)

* Cause: Windows gives a program's main thread 1 MiB of stack (Linux and macOS: 8 MiB). A function that runs at compile time costs the
  compiler about 7 to 12 KiB of stack for each call level, so `fib(80)` (80 levels deep) overflowed it in gawinls.exe and gawinc.exe.
* Every Windows program that gawinc links now gets 8 MiB, as on Linux and macOS. `--stack-size 64M` chooses another size (Windows,
  browser; on Linux it comes from `ulimit -s`, macOS keeps 8 MiB because ld64.lld cannot set it yet).
* The compile-time interpreter watches its stack: past 6 MiB it stops with "the functions that run at compile time call each other too
  deep" instead of crashing. Its largest functions are split up, so a level costs less (about 700 levels fit).

## Comparing types

* `T == u8` / `T != str`: a bool known at compile time, also in ordinary code. `const match T { u8 then ...  Display then ...  default then ... }`
  picks an arm by type or trait (`stmt.gw: const_match_type`, `consteval.gw: type_named_by`).

## Android

* Targets `android-arm64`, `android-arm32`, `android-x64` (static Linux executables, for adb shell or Termux), and `android`.
* `-o app.apk` (and `--target android`) builds an app: a Java entry (`dev.gawin.GawinActivity`) that starts the Gawin program and
  shows its output, the program for each CPU, a binary AndroidManifest.xml, and an APK v2 signature with a key of this computer.
  No Android SDK needed. See docs/ANDROID.md. New files: `gawinc/gw/src/apk.gw`, `apk_crypto.gw` (SHA-256, ECDSA P-256),
  `apk_dex.gw`, `tools/android/`, `tools/test_android.py`, `tests/android/`.
* `tools/run_tests.py` runs the tests for the Android targets too (as Linux programs).

## examples/kernel

* `examples/kernel/kernel.gw` runs in the QEMU window (`qemu-system-x86_64 -kernel kernel.elf`, no `-serial stdio`): 1024 x 768 with
  32-bit colour through the Bochs VBE registers of QEMU's standard VGA (its framebuffer found on PCI), a font of its own
  (`font.gw`, rendered from DejaVu Sans Mono), windows that can be dragged, a PS/2 mouse and keyboard, the PC's clock, a Mandelbrot
  picture, files in memory (also the ones QEMU gets with `-initrd`), the Gawin Editor (Gawin's colours, line numbers, Ctrl+S), and
  programs as ELF executables (`run guess.elf`; `api.gw`, `apps/`). `reboot` resets properly (keyboard controller, then 0xCF9,
  then a triple fault), `poweroff` switches QEMU off. Nothing of std, only `metal`. See `examples/kernel/README.md`, `build.sh`,
  `build.ps1`. x86-64 only (arm64's `virt` machine has no such card).

## gui, window, canvas: applications with windows

* New std modules, only loaded when they are imported: `gui` (widgets), `window` (windows, keyboard, mouse, clipboard, file dialogs),
  `canvas` (drawing, TrueType text, PNG and BMP). Windows (user32, gdi32) and Linux (the X11 protocol, no library). On macOS, Android and in
  the browser `canvas` works and `window::open` gives an error. See `docs/GUI.md`, `examples/gui`. Nothing that was there changed.
* `gawinc build --windowed`: a Windows program without a console (`/subsystem:windows`); no effect elsewhere.
* Fixed: `a + b` with two texts of which neither was a plain variable or a literal (`p.name + q.name`, `a.f() + b[1]`) was refused with
  "operator '+' is not defined for 'str'" (`tests/run/join_text_fields.gw`).
* std files may say `//@CHECKED`: the compiler then checks them like ordinary programs (assigning drops the old value, moving out of a
  field is an error, raw pointers need `unsafe`). The new modules do; the older ones work as before.
* `tests/run/canvas_drawing.gw`; `tools/test_gui.py [--windows]` clicks and types through `tests/gui/widgets.gw` on a virtual screen.

## gawinc 0.6.0: windows everywhere, json, http, one rule for the files of a module

* **Windows on every system**: `gui` and `window` also run on macOS (AppKit), as Android apps and as a page in the browser, with touch, the
  keyboard on the screen, the clipboard, dialogs and files (docs/GUI.md). `window`: `set_typing`. New example: `examples/gui/packages.gw`.
* **New in std**: `json`, `http`, `net`, `tls`. Files in the browser (`os`), in the memory of the page.
* **A module is all of its files**, in std and in the folders of the systems too. Files of one module need no `import` of each other, and the
  language server sees it the same way. What a module declares itself goes before everything that it imports, and `pub` before private.
* **Android**: apps have the permissions for the internet.
* **macOS**: frameworks and libobjc are linked under the names that Apple's linker writes.
* Fixed in the compiler: `f().to_str()` and `Char.to_str()` leaked; printing what a reference looks at could free it; `opt.unwrap()`, `unwrap_or()` and
  `unpack` of a variable did not count the new owner; `x.field != none` with an optional that owns something was refused; a false "changes what this
  reference looks at" when two types have a method with the same name.
* Fixed in `gui`: a fast click, or a click right after the wheel, could hit what was not under the mouse.
* Tests: `tools/test_gui.py --browser | --android | --macos`; `tools/macho_emurun.py` has sockets, and `tools/macho_appkit.py` stands in for AppKit.

## Gawin Pad 0.1.0, gawinc 0.6.1

* **Gawin Pad** (`gawinpad/`), the editor of Gawin: a folder, tabs, colours for Gawin (and simple ones for other languages), find and replace, go to file
  and line, undo without an end, light and dark. `recompile gawinpad` builds it. Tests: `tools/test_gawinpad.py` (also `--windows`).
* `gui`: widgets of your own (`widget`, `widget_at`, `begin_at`, `scroll_bar`, `draw_caret`, `focus_next`... in `std/gui/Custom.gw`). Fixed: the scroll bar
  of `list` and `text_area` could not be pulled with the mouse.
* `window` on Linux and Android: a program with `ask_before_close` went on without a window, at full speed, when the screen itself was gone. It ends now.
* Fixed in the compiler: an `else` or `match` behind a `return` (or behind a `const if` that returns) made code that LLVM refused.

## Gawin Pad 0.2.0, gawinc 0.6.2, gawinls 0.3.1

* **Gawin Pad** has `gawinls` in it: problems while typing, completion, parameters, hover, definitions, usages, rename, quick fixes, symbols, formatting. New: a terminal,
  Run / Build / Stop, *New project*, find in files, the list of problems, `( [ { "` bring their other half, and the icon of Gawin.
* `std/os/Process.gw`: **`os::start(argv, dir, columns, rows)`** starts a program beside this one; read from it, write to it, stop it. With `columns` and `rows`
  it runs in a terminal (ConPTY on Windows, a pty elsewhere). Not in the browser.
* `window::Waker` (`w.waker()`): another thread wakes a window that waits for events.
* `gawinc --icon file.ico` gives a Windows program its icon; its windows use it, too.
* `gui::Hands.ctrl`: Ctrl was held during the click.
* `os::sleep_ms` and `accept` of a server first write out what was printed. Before, `println` in a loop with `sleep_ms` was only seen at the end.
* `std/core/chars/Chars.gw`: `to_str()` of a `char` compiles (it gave a `char` where a `Char` was wanted).
* `gawinls`: completion and parameters in the `$( )` of a text.
* `tools/run_tests.py` type-checks Gawin's own tools for Windows and macOS, too.

## gawinc 0.6.3

* `gawinc run file.gw` works in a folder that has something called `run` in it (`build`, `check`, `version` too). It was taken for the input file.

## Gawin Pad 0.2.1

* The menu of the right button has *Go to definition*, *Find usages* and *Rename* on a name, and *Quick fix* on a line with a problem.
* A right click beside what is marked puts the caret there; before, *Paste* would have replaced what was marked somewhere else.
