# gawinls - the Gawin language server

`gawinls` gives editors real understanding of Gawin code: errors while you type, the type of anything under the
cursor, go to definition, find references, rename, completion, signature help, an outline, formatting, inlay hints,
semantic highlighting and quick fixes. It speaks the [Language Server Protocol](https://microsoft.github.io/language-server-protocol/)
(LSP), so it works in VS Code, Neovim, Helix, Emacs, Sublime Text, Kate and any other LSP editor.

It is not a separate "approximate" parser: **gawinls runs the real Gawin compiler** (the front end and type checker of
`gawinc`) on your unsaved buffers. Whatever `gawinc` reports, the editor reports, with the same messages and `help:`
hints, and every type shown in a hover is the type the compiler inferred.

- [Installing](#installing)
- [Editor setup](#editor-setup): [VS Code](#vs-code) · [Neovim](#neovim) · [Helix](#helix) · [Emacs](#emacs-eglot) · [Sublime Text](#sublime-text) · [Kate](#kate) · [anything else](#other-editors)
- [Features](#features)
- [How gawinls finds your code](#how-gawinls-finds-your-code)
- [Settings](#settings)
- [Troubleshooting](#troubleshooting)
- [Protocol reference](#protocol-reference)
- [How it works](#how-it-works) · [Developing gawinls](#developing-gawinls) · [Limitations](#limitations)

---

## Installing

gawinls is one executable without dependencies. It needs the Gawin standard library (`std/`) at run time, nothing
else: no LLVM, no gawinc executable.

**Windows**: `setup.ps1` (option 1 or 2) builds `bin\gawinls.exe` together with `gawinc.exe` and `gwpm.exe`. After that,
`recompile.ps1 gawinls` builds only the server again.

**Linux**: `setup.sh`, then `recompile.sh gawinls`.

gawinls is written in Gawin (`gawinls/gw`). To build it by hand: `gawinc build -O2 -o gawinls gawinls/gw/src/main.gw`.

Check it:

    gawinls --version
    gawinls --check examples\calculator.gw     prints what the server sees in a file (diagnostics, symbol counts)

`gawinls` looks for the standard library next to itself (`..\std`), so `bin\gawinls.exe` in the Gawin folder finds
`D:\gawin\std` on its own. See [the standard library](#the-standard-library) for other layouts.

---

## Editor setup

### VS Code

The Gawin extension in `others/g_syntax_highlighting` contains the grammar, the snippets and the language client.

1. Install the extension: **Extensions** › **⋯** › **Install from VSIX…** › `others/g_syntax_highlighting/gawin-syntax-highlighting-0.1.2.vsix`.
   If you had the old *Gawin Syntax Highlighting* extension (publisher "Gawin Programming Language") installed,
   uninstall it first; the new one has the publisher id `sonnigg`.
2. Open a folder with `.gw` files. The extension starts `gawinls` from, in this order: the setting
   `gawin.server.path`, `bin/` or `gawinls/` of the workspace folder (and its parent folders), `PATH`.
3. The status bar shows **✓ Gawin** while the server runs. Click it for the server's output.

Commands: **Gawin: Restart Language Server**, **Gawin: Show Language Server Output**.

To rebuild the extension after changing it: `cd others/g_syntax_highlighting`, `npm install`, `npm run package`.

VS Code settings (all optional):

```jsonc
{
  "gawin.server.path": "D:\\gawin\\bin\\gawinls.exe",
  "gawin.target": "windows-x64",        // check code as for this target (decides __MYOS, str, platform std files)
  "gawin.stdPath": "",                  // the std folder if gawinls cannot find it
  "gawin.includeDirs": [],              // extra import folders, like gawinc -I
  "gawin.inlayHints.enabled": true,
  "gawin.formatting.enabled": true,
  "gawin.semanticTokens.enabled": true,
  "gawin.diagnostics.delay": 200,       // ms of quiet before files are checked again
  "gawin.server.logFile": ""            // write all protocol traffic here (debugging)
}
```

Format on save works as usual: `"[gawin]": { "editor.formatOnSave": true }`. Inlay hints follow VS Code's own
`editor.inlayHints.enabled` too.

### Neovim

Neovim 0.11 or newer (`init.lua`):

```lua
vim.filetype.add({ extension = { gw = "gawin" } })

vim.lsp.config("gawinls", {
  cmd = { "gawinls" },                       -- or the full path, e.g. { "D:/gawin/bin/gawinls.exe" }
  filetypes = { "gawin" },
  root_markers = { "gawin.pl", ".git" },
  init_options = { gawin = { target = "" } },  -- any setting from the table below
})
vim.lsp.enable("gawinls")

vim.api.nvim_create_autocmd("LspAttach", {
  callback = function(ev)
    vim.lsp.inlay_hint.enable(true, { bufnr = ev.buf })
  end,
})
```

Neovim 0.10: start it from an autocommand instead of `vim.lsp.config`:

```lua
vim.api.nvim_create_autocmd("FileType", {
  pattern = "gawin",
  callback = function()
    vim.lsp.start({ name = "gawinls", cmd = { "gawinls" },
                    root_dir = vim.fs.root(0, { "gawin.pl", ".git" }) })
  end,
})
```

Hover is `K`, go to definition `gd` / `<C-]>`, rename `grn`, references `grr`, code actions `gra` (0.11 defaults).

### Helix

`languages.toml` (in `%AppData%\helix\` on Windows, `~/.config/helix/` elsewhere):

```toml
[language-server.gawinls]
command = "gawinls"

[[language]]
name = "gawin"
scope = "source.gawin"
file-types = ["gw"]
roots = ["gawin.pl"]
comment-token = "//"
block-comment-tokens = { start = "/*", end = "*/" }
indent = { tab-width = 4, unit = "    " }
language-servers = ["gawinls"]
```

Helix has no Gawin tree-sitter grammar yet, so there is no syntax highlighting, but every LSP feature works.

### Emacs (Eglot)

```elisp
(define-derived-mode gawin-mode prog-mode "Gawin"
  (setq-local comment-start "// ")
  (setq-local comment-end ""))
(add-to-list 'auto-mode-alist '("\\.gw\\'" . gawin-mode))

(with-eval-after-load 'eglot
  (add-to-list 'eglot-server-programs '(gawin-mode . ("gawinls"))))
(add-hook 'gawin-mode-hook #'eglot-ensure)
```

### Sublime Text

Install the **LSP** package, then *Preferences › Package Settings › LSP › Settings*:

```json
{
  "clients": {
    "gawinls": {
      "enabled": true,
      "command": ["gawinls"],
      "selector": "source.gawin"
    }
  }
}
```

`selector` needs a syntax that names its scope `source.gawin` (the grammar of the VS Code extension uses that scope).

### Kate

*Settings › Configure Kate › LSP Client › User Server Settings*:

```json
{
  "servers": {
    "gawin": {
      "command": ["gawinls"],
      "highlightingModeRegex": "^Gawin$",
      "rootIndicationFileNames": ["gawin.pl"]
    }
  }
}
```

### Other editors

Run `gawinls` (no arguments, or `--stdio`) as a stdio language server for `.gw` files. The language id is `gawin`.
Settings go into `initializationOptions` (and `workspace/didChangeConfiguration`) as `{ "gawin": { ... } }`.

---

## Features

Everything below is answered from the compiler's own view of the code. Examples refer to this program:

```gawin
import geom

// Adds two numbers.
func add(a: i32, b: i32) -> i32 {
    return a + b
}

func main() {
    total := add(1, 2)          // inlay hint: total: i32
    p := geom::origin()
    println(total + p.x)
}
```

### Diagnostics

Errors and warnings appear while you type, about 200 ms after you stop (`gawin.diagnostics.delay`). They are the
compiler's messages, including the `help:` line: type mismatches, unhandled errors (`!!E`), use after move, missing
returns, non-exhaustive `match`, visibility (`pub` / module / `#` file-private), style-guide names, unused variables
(shown faded), and everything else `gawinc` checks.

Unlike a plain `gawinc check`, the server keeps checking after the first broken declaration, so one typo does not
hide all other errors or switch off hover and completion for the rest of the file.

Errors in an imported file are shown in that file. Files that are open in the editor are checked with their
unsaved text, and files that import them are checked again when they change.

### Hover

Shows what a name is, with its doc comment:

| under the cursor | shown |
|---|---|
| a function / method call | the signature (`func add(a: i32, b: i32) -> i32`; methods with their receiver block `for p: Point =>`) |
| a variable / parameter | its type as inferred: `total: i32`, `(parameter) mut count: i64` |
| a field | `x: i32` with `pub` / `mut`, and the struct it belongs to |
| a struct / enum / variant / type alias | its declaration with fields, members or cases |
| a constant | its declaration |
| an enum member / variant case | `Dir::north`, `Shape::Rect(i32, i32)` |
| a module name (`geom::`, `import geom`) | the module and its files |
| a builtin (`println`, `sizeof`, ...), keyword or built-in type | a short explanation |

The footer says where it comes from (`module geom · geom.gw`) and how visible it is (`pub`, `module-private`,
`file-private`).

**Doc comments** are the `//` lines (or a `/* */` block) directly above a declaration, or a `//` comment at the end of
the declaration's line (common for fields and enum members):

```gawin
// A point on the plane.
pub struct Point {
pub:
    x: i32  // horizontal position
    y: i32
}
```

### Go to definition / declaration / type definition

- **Definition** jumps to where a function, method, type, field, enum member, variant case, constant, local
  variable or parameter is declared, across files and into the standard library.
- On a module name (`geom::origin`, `import geom`) it opens the module's file.
- **Type definition** jumps to the declaration of a value's type: on `p` above it opens `struct Point`.

### Find references, highlights, rename

- **Find all references** lists every use of the name under the cursor. For locals and parameters it searches the
  function; for everything else it checks every `.gw` file of the package (the folder with `gawin.pl`, or the
  file's folder) and the open files.
- **Document highlight** marks the other uses in the current file when the cursor rests on a name.
- **Rename** changes the declaration and all uses in the package, including struct literals (`Point { x: 0 }`)
  and fields used from other files. Names of the standard library can be renamed from their own file in `std`, when
  that is open (all of `std` changes with it), not from a program that uses them. The new name must be a valid Gawin name that is not a keyword. Renaming `x` to `#x` makes it file-private, so the compiler will tell
  you about uses in other files.

### Completion

Completion understands where you are typing:

| context | offered |
|---|---|
| `value.` | the fields of the value's type and its methods (also through `&T` and `ptr[T]`), with types; `len()` for slices and strings, optional helpers for `?T` |
| `module::` | the module's functions, types and constants that are visible to you, and its sub-modules |
| `Enum::` / `Variant::` / `Type::` | members, cases (with a `(...)` snippet for payloads) and static functions (`for static T =>`) |
| `import ` | standard-library modules for the current target and the `.gw` files next to the file and in the import folders |
| anywhere else | the variables and parameters in scope, the file's module functions, types and constants, runtime functions, builtins (`println`, `sizeof`, ...), modules you can name, keywords, built-in types and snippets (`func`, `struct`, `for in`, `match`, `else err`, `receiver`, `main`) |

Inside strings and comments nothing is offered. While you type `p.`, the file usually does not parse; gawinls then
checks a copy without the half-written member, so the members of `p` still come from its real type.

### Signature help

While you type the arguments of a call, the signature is shown with the current parameter highlighted: plain
functions, `module::function(`, methods `value.method(`, static functions `Type::new(`, generic calls
`Vector[i32]::new(`, variant constructors `Shape::Rect(` and builtins.

### Document symbols (outline) and workspace symbols

- **Outline / breadcrumbs / Go to Symbol in Editor** (`Ctrl+Shift+O`): functions, structs with their fields, enums
  with their members, variants with their cases, type aliases, constants, globals and the module. Methods are
  grouped under their receiver block (`for p: Point =>`). The outline comes from the parser, so it is there even
  while the file has type errors.
- **Go to Symbol in Workspace** (`Ctrl+T`): every declaration in the workspace folders (fuzzy search). With a search
  text, the standard library is searched too.

### Formatting

**Format Document** re-indents by bracket depth (4 spaces, or the editor's tab settings), puts access labels (`pub:`,
`exposed:`) one level out like C++ access specifiers, removes trailing whitespace, keeps at most two blank lines in a
row and ends the file with one newline. Strings (also multi-line and raw strings) and comments are never changed;
line breaks inside expressions are kept. Turn it off with `gawin.formatting.enabled`.

### Inlay hints

The inferred type is shown after `name :=` and after loop variables (`for i in`, `for k, v in`):
`total: i32 := add(1, 2)`. Turn them off with `gawin.inlayHints.enabled`.

### Semantic highlighting

On top of the grammar, names are coloured by what the compiler resolved them to: namespace (modules), struct, enum,
type, enum member, function, method, variable, parameter, property (fields). Modifiers: `declaration`, `readonly`
(constants and immutable variables) and `defaultLibrary` (the standard library), so themes can, for example, show
mutable variables differently.

### Quick fixes (code actions)

| diagnostic | fix |
|---|---|
| `unused variable 'x'` | prefix it with `_` |
| `cannot find 'totl' ... did you mean 'total'?` (also functions, fields, methods, types) | change it to the suggestion |
| `cannot assign to immutable variable 'x'` / mutating method on an immutable value | add `mut` to the declaration |
| `... is private to module 'm'` | add `pub` to the declaration (in its own file) |

### Folding

Blocks (`{ }`, and multi-line `( )` / `[ ]`), runs of `//` comments, `/* */` comments and runs of `import` lines.

---

## How gawinls finds your code

### The file being checked

Each open file is checked as the root of a program, the way `gawinc check file.gw` does: its imports are loaded,
and `main` is not required. A file that is imported by another open file is reported once, from its own check.

### Imports and packages

Imports are resolved exactly like gawinc does: the file's folder first, then the import folders, then the standard
library. The import folders are:

1. **gwpm packages**: if a folder above the file contains `gawin.pl`, its `src` folder (or the `"src"` of the
   manifest), plus the `src` folders of the dependencies recorded in `gawin.lock`, both `path` dependencies and git
   checkouts in `%USERPROFILE%\.gawin\git\checkouts` (`$GAWIN_HOME` moves it). Run `gwpm install` once so that the
   lock file and the checkouts exist.
2. `gawin.includeDirs` from the settings (relative paths are relative to the first workspace folder).

When `gawin.pl` or `gawin.lock` change, or a `.gw` file changes on disk, everything is checked again.

### Which program a file belongs to

gawinc starts at one file and follows the imports from there, so a file can use what only `main.gw` imports. gawinls does the same: it
looks for the program that the open file is part of, and checks that. In this order:

1. the file itself, when it has a `func main(`
2. the start of its package (`"main"` in `gawin.pl`, `src/main.gw`, `main.gw`, or `src/<name>.gw` for a library)
3. `main.gw` or `src/main.gw` in its folder and the folders above, up to the package or workspace
4. the other files with a `func main(` in its folder, the package and the workspace (the first 60)

The first one from which the compiler's own loader reaches the file is taken. A file that no program uses is checked alone, with the
other files of its module in the same folder. All open files of one program share one analysis.

### Files of the standard library

A file inside `std` can be opened and edited like any other. It is checked as part of the whole standard library, not as a
program; a file that belongs to one system (`std/os/linux`, `std/grt/none`) is checked for that system, whatever the target is.
Find references and rename look through all of `std`.

Much of it is generic code that no program is there to use. gawinls tries it out: it gives every type variable a stand-in type
that can do exactly what the bounds of the variable promise, and looks at the function with it. Where that is not enough to go
on, it stays silent instead of reporting an error that a real type would not have; names that do not exist are always reported.
Generic functions of your own that nothing calls yet work the same way.

### The standard library

In this order: the setting `gawin.stdPath`; `$GAWIN_STD`; `std` next to gawinls (`..\std`, `..\..\std`, `.\std`); a
`std` folder (containing `grt`) in a workspace folder or one of its parents. If none is found, the server says so in
its log and in a diagnostic.

### The target

A file can say for which system it is written, in a comment above its first declaration (or behind `module`):

    //@win64
    module window

| comment | `--target` | comment | `--target` |
|---|---|---|---|
| `@win64` | `windows-x64` | `@linux64` | `linux-x64` |
| `@win32` | `windows-x86` | `@linux32` | `linux-x86` |
| `@win-arm64` | `windows-arm64` | `@linux-arm64` | `linux-arm64` |
| `@win-arm32` | `windows-arm32` | `@linux-arm32` | `linux-arm32` |
| `@mac-arm64` | `macos-arm64` | `@mac64` | `macos-x64` |
| `@wasm32` | `browser-wasm32` | | |

The names of gawinc work too (`@windows-x64`, `@none-x64`). Only gawinls reads this; for gawinc it is a comment, `--target` still
decides what is built. It counts for the whole file. Files of one program can ask for different targets: each is checked in that
program, for its own. A file without one is checked for the target of the file its program starts at, then for the setting:

`gawin.target` (default: this machine, e.g. `windows-x64`) decides the values of `__MYOS`, `__ARCH`, `__TARGET`,
which branch of a `const if` is checked, which platform files of the standard library are used (`std/os/windows/` vs
`std/os/linux/`, `std/grt/none/` for kernels) and whether `str` is UTF-16 or UTF-8. Set it to `none-x64` when you
work on a kernel, so `import metal` resolves.

---

## Settings

Sent as `initializationOptions` and with `workspace/didChangeConfiguration`, under the key `gawin`. VS Code users set
them in the settings UI. Both spellings in the table are accepted.

| setting | type | default | meaning |
|---|---|---|---|
| `stdPath` | string | found automatically | the standard library folder (the one containing `grt`) |
| `target` | string | this machine | one of `linux-x64 linux-x86 linux-arm64 linux-arm32 windows-x64 windows-x86 windows-arm64 windows-arm32 macos-arm64 macos-x64 browser-wasm32 none-x64 none-arm64` |
| `includeDirs` | string[] | `[]` | extra import folders |
| `inlayHints.enabled` / `inlayHints` | bool | `true` | inferred-type hints |
| `formatting.enabled` / `formatting` | bool | `true` | the formatter |
| `semanticTokens.enabled` / `semanticTokens` | bool | `true` | semantic highlighting |
| `diagnostics.delay` / `debounceMs` | number | `200` | ms of quiet before re-checking |

Environment variables: `GAWIN_STD` (standard library), `GAWIN_HOME` (gwpm's cache, for package dependencies).

Command line:

| | |
|---|---|
| `gawinls` / `gawinls --stdio` | serve LSP on stdin / stdout |
| `gawinls --log <file>` | additionally append every message (`->` from the editor, `<-` to it) to a file |
| `gawinls --check <file.gw>` | print the diagnostics the server would show, then exit (status 1 if there are errors) |
| `gawinls --version` | print the version |

---

## Troubleshooting

**Nothing happens / no status bar item (VS Code).** The file must have the `.gw` extension (language "Gawin" in the
status bar). Run **Gawin: Show Language Server Output**.

**"gawinls was not found".** Build it (`setup.ps1` or `recompile.ps1 gawinls`) and set `gawin.server.path`, or put
`bin\` on `PATH` (setup.ps1 does).

**"cannot find the Gawin standard library".** Set `gawin.stdPath` to the `std` folder, or `GAWIN_STD`.

**"cannot find module 'x' to import".** The module is not next to the file, not in the package's `src`, not in the
import folders and not in the standard library *for the current target* (`import metal` exists only for `none-*`).
For gwpm dependencies run `gwpm install` first.

**Different errors than `gawinc`.** Check `gawin.target`: the server checks for this machine by default, while
`gawinc --target ...` may have checked another target. `gawinls --check file.gw` shows the server's view.

**Something is wrong in the protocol.** Set `gawin.server.logFile` (or run `gawinls --log file`), reproduce, and
look at the messages. The server never writes to its stdout except protocol messages.

---

## Protocol reference

| method | supported |
|---|---|
| `initialize` / `initialized` / `shutdown` / `exit` | yes; position encoding `utf-8` when the client offers it, otherwise `utf-16` |
| `textDocument/didOpen` · `didChange` (incremental and full) · `didClose` · `didSave` | yes |
| `textDocument/publishDiagnostics` | pushed, debounced; `tags: [Unnecessary]` for unused variables |
| `textDocument/hover` | markdown (plain text if the client only takes that) |
| `textDocument/definition` · `declaration` · `typeDefinition` | yes |
| `textDocument/references` · `documentHighlight` | yes (highlights: write for declarations, read for uses) |
| `textDocument/prepareRename` · `rename` | yes, `WorkspaceEdit.changes` |
| `textDocument/completion` | triggers `.` and `:`; snippets when the client supports them |
| `textDocument/signatureHelp` | triggers `(` and `,` |
| `textDocument/documentSymbol` | hierarchical (flat `SymbolInformation` for old clients) |
| `workspace/symbol` | fuzzy |
| `textDocument/foldingRange` | regions, comments, imports |
| `textDocument/formatting` | whole document |
| `textDocument/semanticTokens/full` | types: namespace type struct enum enumMember function method variable parameter property typeParameter; modifiers: declaration readonly defaultLibrary |
| `textDocument/inlayHint` | type hints |
| `textDocument/codeAction` | `quickfix` |
| `workspace/didChangeConfiguration` · `didChangeWatchedFiles` · `didChangeWorkspaceFolders` | yes |
| `window/logMessage` | the server reports the standard library and target it uses, and internal errors |

Not implemented: range formatting, code lens, call / type hierarchy, pull diagnostics (`textDocument/diagnostic`),
linked editing.

---

## How it works

```
editor ──LSP──► loop.gw (framing, waits until typing stops)
                   │
                   ▼
                server.gw ── documents (unsaved text) ── settings ── project.gw (std, packages, import folders)
                   │
                   ▼  one Analysis per open file, made again when it or a file it uses changes
                index.gw ── runs the compiler (gawinc/gw/src) with
                   │              · overlay     = the unsaved buffers (read instead of the disk)
                   │              · keep_going  = check every function body even after errors
                   │              · rec         = a Recorder (gawinc/gw/src/tools.gw)
                   ▼
                index: definitions (from the compiler's tables) · references (from the Recorder) ·
                       diagnostics · the compiler itself (types, methods) for completion
```

gawinls and gawinc are the same source: `gawinc/gw/src/main.gw` only starts the compiler's command line, `gawinls/gw/src/main.gw`
the server.

**The Recorder.** When it is on, the compiler notes every name it resolves: local variables when they are declared (with
their inferred type), and for every use of a function, method, struct, enum, variant, type alias, constant, field, enum
member, variant case or variable the position, the declaration it refers to and the type of the value there. gawinc itself
never turns it on, so compiling is unaffected. `tools.gw` also has what only the server needs: looking at one file of `std`,
trying out generic code that nothing uses, and the branch of a `const if` that the target does not take.

**Positions.** The compiler keeps a line and column for every token. The server maps each reported position to the
exact range of the name in the source (searching the identifier on that line), and converts byte columns to
UTF-16 (or UTF-8) columns for the editor.

**Speed.** A check of a typical file, standard library included, takes 20–30 ms (a program as big as gawinc: half a second), so the server simply checks the
whole program again after each pause in typing. Requests for a changed file wait for its new check; answers come
back in a few milliseconds.

**Robustness.** `tools/test_lsp_fuzz.py` breaks every `.gw` file of the repository the way typing does (half a line, a missing
brace, a deleted word) and asks for everything at random places. The server may not crash or hang, and its memory has to stay
where it is: 7,520 broken versions end at 17 MB.

---

## Developing gawinls

| file (`gw/src/`) | contents |
|---|---|
| `main.gw`, `loop.gw` | command line, messages over standard input and output, waiting for a pause in typing |
| `server.gw` | documents, settings, which analyses are needed, publishing diagnostics, `handle` (one line per method) |
| `index.gw` | running the compiler with the Recorder and building the index (`Def`, `Ref`, `Note`) |
| `features.gw` | hover, definition, references, rename, signature help, symbols, semantic tokens, inlay hints, quick fixes |
| `complete.gw` | completion |
| `project.gw` | finding the standard library, gwpm packages, `gawin.lock` dependencies, `.gw` files of a folder |
| `outline.gw`, `layout.gw` | the outline from the parser; brace matching, folding ranges, the formatter |
| `text.gw`, `json.gw` | URIs, lines, UTF-16 columns, what is a comment or a string; JSON |
| `../gawinc/gw/src/tools.gw` | the Recorder and the other parts of the compiler that only gawinls uses |

Tests:

    tools/test_lsp.py          end-to-end checks over the real protocol (every feature, UTF-16, shutdown)
    tools/test_lsp_modules.py  a module of several files, import paths
    tools/test_lsp_programs.py finding the program of a file; Gawin's own programs have no errors in any file
    tools/test_lsp_std.py      the files of std: no false diagnostics; after a rename std still compiles
    tools/test_lsp_fuzz.py     broken files with random requests: crashes, hangs, memory
    tools/lsp_windows.py       runs the Windows build in the emulator; use it as --server of the tests above
    tools/ci.sh                builds everything and runs all of the above

To add a feature: handle the method in `Server.handle` (server.gw), advertise it in `initialize`, add a check to
`tools/test_lsp.py`. If it needs more knowledge from the compiler, let the Recorder note it.

---

## Limitations

- References and rename cover the `.gw` files of the package (or the file's folder) and the open files. Code in other
  projects that imports yours is not searched.
- Code inside a branch of `const if` that is not taken for the current target is looked at, but its errors are not
  reported (switch `gawin.target` to see them). Generic code that nothing uses is tried out with stand-in types, so some of
  its errors only show when it is used.
- LLVM IR inside `__LLVM` functions has no hover.
- Struct-literal fields, enum members and variant cases are found by name on their line; two fields of the same name
  written on one line in a struct literal are resolved to the first.
- Formatting is a re-indenter, not a full pretty-printer: it does not wrap or join lines or change spacing inside a line.
