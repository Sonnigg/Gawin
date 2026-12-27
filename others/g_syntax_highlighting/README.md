# Gawin for VS Code

Language support for [Gawin](https://github.com/Sonnigg/Gawin) (`.gw`):

- **gawinls**, the Gawin language server: errors and warnings while you type (from the real compiler), hover with
  types and doc comments, go to definition / type definition, find references, rename, completion (members, module
  paths, enum members, imports), signature help, outline and breadcrumbs, workspace symbols, formatting, inlay hints
  with inferred types, semantic highlighting and quick fixes
- syntax highlighting, bracket and comment rules, snippets
- a file icon for `.gw`; `gawin.lock` opens as Perl data

The full documentation of the language server (features, settings, other editors, troubleshooting) is in
[`gawinls/README.md`](../../gawinls/README.md).

## Install

1. Build the tools: `setup.ps1` (Windows) or `setup.sh` (Linux) builds `bin/gawinls` next to `gawinc` and `gwpm`.
2. In VS Code: **Extensions** › **⋯** › **Install from VSIX…** › `gawin-syntax-highlighting-0.2.0.vsix`.
   Uninstall the old *Gawin Syntax Highlighting* (publisher "Gawin Programming Language") first: the publisher id is
   now `sonnigg`, so VS Code treats this as a different extension.
3. Open a folder with `.gw` files. The status bar shows **✓ Gawin** when the server runs.

The extension starts `gawinls` from the setting `gawin.server.path`, else from `bin/` or `gawinls/` in the workspace
folder or a parent folder (so opening the Gawin repository, or a project inside it, just works), else from `PATH`.
Without the server, highlighting and snippets still work.

## Settings

| setting | default | |
|---|---|---|
| `gawin.server.path` | | path of `gawinls(.exe)` |
| `gawin.target` | this machine | target the code is checked for (`windows-x64`, `linux-x64`, `none-x64`, ...) |
| `gawin.stdPath` | automatic | the standard library folder |
| `gawin.includeDirs` | `[]` | extra import folders |
| `gawin.inlayHints.enabled` | `true` | inferred types after `x :=` |
| `gawin.formatting.enabled` | `true` | Format Document |
| `gawin.semanticTokens.enabled` | `true` | semantic highlighting |
| `gawin.diagnostics.delay` | `200` | ms of quiet before re-checking |
| `gawin.server.logFile` | | log all protocol messages to a file |

Commands: **Gawin: Restart Language Server**, **Gawin: Show Language Server Output**.

## Build the extension

```bash
npm install
npm run package          # -> gawin-syntax-highlighting-0.2.0.vsix
```

## Files

- `extension.js` - starts gawinls and connects it (vscode-languageclient)
- `package.json` - manifest, settings, commands
- `language-configuration.json` - comment / bracket / auto-closing rules
- `syntaxes/g.tmLanguage.json` - TextMate grammar for Gawin
- `snippets/g.json` - snippets
- `g_logo.png`, `g_logo_ext.png` - icons
