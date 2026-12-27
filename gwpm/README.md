# gwpm - the Gawin package manager

`gwpm` creates Gawin packages, resolves and downloads their dependencies, pins them with checksums in a lock file,
builds them with `gawinc`, and publishes packages to a registry.

    gwpm new hello            create the package hello/ (src/main.gw, gawin.pl, .gitignore)
    cd hello
    gwpm add json             add a dependency from the registry
    gwpm run                  build for this machine and run it

## Building gwpm

    gwpm/build.sh            (Linux)
    gwpm\build.bat           (Windows)

gwpm is written in Gawin (`gwpm/gw`): these scripts build it with `gawinc`, and build that first if it is missing.

The setup scripts (`setup.ps1`, `setup.sh`) build `gawinc` and `gwpm` into `bin/`. gwpm finds `gawinc` next to itself,
in `../gawinc/`, through `$GAWINC`, or on `PATH`. It needs `git` on `PATH` for git and registry dependencies.

## Commands

| command | what it does |
|---|---|
| `gwpm new <name> [--lib]` | create a package in a new folder (`--lib`: a library with `src/<name>.gw`) |
| `gwpm init [name] [--lib]` | the same in the current folder |
| `gwpm add <name>[@<req>]` | add a dependency from the registry (`--registry <r>` picks another one) |
| `gwpm add <name>[@<req>] --git <url>` | add a git dependency (`--tag`, `--branch`, `--rev` pin it; `--version` sets the requirement) |
| `gwpm add <name> --path <dir>` | add a dependency from a local folder |
| `gwpm remove <name>...` | remove dependencies |
| `gwpm install` | resolve and download everything, write `gawin.lock` |
| `gwpm update [name...]` | take the newest versions that match, ignoring `gawin.lock` (only the named packages if given); prints what changed |
| `gwpm outdated` | list dependencies with newer versions: the newest *compatible* one (what `update` would take) and the *latest* |
| `gwpm tree` | show the dependency tree |
| `gwpm verify` | re-hash every downloaded package and compare it with the checksums in `gawin.lock` |
| `gwpm build` | build into `target/<target>/<name>`; a library is type-checked |
| `gwpm run [-- args]` | build for this machine and run |
| `gwpm check` | type-check only |
| `gwpm test` | compile and run every `tests/*.gw`; a `tests/<name>.out` file must match its output |
| `gwpm clean` | delete `target/` |
| `gwpm search <words>` | find packages in the registry (name, description, keywords) |
| `gwpm info <name>` | a package's git URL, license, versions (yanked ones marked) and dependencies |
| `gwpm publish` | release the current commit: tag it, push the tag, add the version to the registry |
| `gwpm yank <name>@<version> [--undo]` | stop new resolutions from choosing a version |
| `gwpm registry init <dir> [--name <title>]` | create a new registry |
| `gwpm registry check [dir] [--deep]` | validate a registry; `--deep` also verifies every commit and checksum (run it in the registry's CI) |
| `gwpm registry upgrade <dir>` | convert a registry from the old single-file `index.pl` |
| `gwpm cache` | print where downloaded packages are kept |

Options for `build`, `run`, `check` and `test`: `--target <t>`, `-O0` ... `-O3` (`--release` = `-O3`), `--unchecked`,
`--gawinc-arg <option>` (repeatable). For every command: `-v` (show each program gwpm runs), `-q` (quiet),
`--registry <url|folder|name>`, and the CI options below. Every command also works from a subfolder of the package.
`add` and `remove` change only the `"dependencies"` entry of `gawin.pl`, so comments and layout stay; if the new set of
dependencies cannot be resolved, the file is left as it was.

### In CI

| option | meaning |
|---|---|
| `--locked` | fail instead of changing `gawin.lock` (it must be committed and up to date) |
| `--offline` | never use the network; everything must be in the cache (also `GWPM_OFFLINE=1`, or `"offline" => yes` in `config.pl`) |
| `--frozen` | both |

A typical CI job runs `gwpm build --locked` and `gwpm test --locked`.

## The manifest: `gawin.pl`

The manifest is written in a small **data-only subset of Perl**: one `my $name = { ... };` statement holding a hash.
Nothing in it is ever executed.

```perl
# gawin.pl
my $pkg = {
    "name"         => "calc",                 # lowercase Gawin module name: letters, digits, _ (at most 64)
    "version"      => "0.1.0",                # MAJOR.MINOR.PATCH, optionally -pre (0.2.0-beta.1)
    "description"  => "A small calculator",   # needed to publish
    "license"      => "MIT",                  # needed to publish (an SPDX name)
    "authors"      => ["Ben Samberg"],
    "keywords"     => ["math", "cli"],        # used by `gwpm search`
    "repository"   => "https://github.com/someone/calc",   # optional: the URL to publish (default: the `origin` remote)
    "homepage"     => "https://example.org/calc",
    "gawin"        => ">=0.3",                # optional: the gawinc versions this package works with
    "main"         => "src/main.gw",          # optional: the program's entry file (default src/main.gw)
    "src"          => "src",                  # optional: the import folder given to dependents (default src)
    "targets"      => ["windows-x64"],        # optional: default target of `gwpm build`
    "dependencies" => [
        "json@^2.0",                              # from the registry
        { "name" => "mathx",   "version" => "^1.2", "git" => "https://github.com/someone/mathx" },
        { "name" => "strutil", "git" => "https://github.com/someone/strutil", "tag" => "v0.4.0" },
        { "name" => "util",    "path" => "../util" },
        { "name" => "internal", "version" => "^1.0", "registry" => "work" },   # a named registry from config.pl
    ],
    "metadata"     => { "anything" => "you like" },
};
```

`"dependencies" => no` means none. The language:

* strings in `"double"` or `'single'` quotes (no interpolation; escapes `\" \\ \n \t`), numbers, `yes` / `no` /
  `true` / `false`, `undef`, lists `[ ... ]` (or `( ... )`), hashes `{ key => value }`
* hash keys may be bare words (`name => "x"`); trailing commas are fine; `#` starts a comment
* a version may be written without quotes (`version => 0.1.0`)
* anything else (variables, operators, function calls, `sub`, `do`, `system`, ...) is an error with its line and column

Unknown keys are errors (to catch typos); put free-form data under `"metadata"`.

### Dependency keys

| key | meaning |
|---|---|
| `name` | the package name; it must match the `"name"` in the dependency's own `gawin.pl` |
| `version` | a requirement: `"1.2.3"` or `"^1.2.3"` (compatible: `<2.0.0`; for `0.x` the minor version is the limit), `"~1.2"` (`<1.3.0`), `"=1.2.3"`, `">=1.0, <2.0"`, `"1.*"`, `"*"` |
| `git` | a git URL (or a local repository folder); versions are its tags named `v1.2.3` or `1.2.3` |
| `tag`, `branch`, `rev` | pin a git dependency to a tag, a branch or a commit |
| `path` | a local folder (relative to the package); its version is the one in its `gawin.pl` |
| `registry` | a registry URL or folder, or a name from `"registries"` in `config.pl`, instead of the default registry |

A dependency without `git` or `path` comes from the registry. A git repository without version tags is used at its
default branch. A git tag whose `gawin.pl` has a different version is ignored (with a warning). Pre-release versions
(`1.0.0-beta`) are only chosen when the requirement names a pre-release. Only local packages may have `path`
dependencies; a package from git or a registry must name its dependencies by git URL or registry.

### Using a dependency

A library `mathx` keeps its code in `src/mathx.gw` with `module mathx`; everything it marks `pub` is usable from its
dependents:

```gawin
import mathx
func main() { println(mathx::square(7)) }
```

gwpm passes every package's `src` folder to `gawinc` with `-I`.

## The lock file: `gawin.lock`

`gawin.lock` records the exact version, source, git commit and **checksum** of every package (direct and indirect).
`install`, `build`, `run`, `check`, `test` and `tree` use the locked versions while they still satisfy the
requirements, so a build is the same on every machine and does not touch the network. `update` re-resolves and
prints each change (`Updating json 2.1.0 -> 2.3.1`). Commit `gawin.lock` for programs.

Lock files written by gwpm 0.1 (format 1, without checksums) are read and rewritten as format 2 by the next `install`.

## Resolution

Every package name has one version and one source in a build. gwpm searches for a set of versions that satisfies every
requirement, preferring the locked version and then the newest one, and **backtracks**: if the newest `shape` needs
`colors ^2` but your package needs `colors ^1`, gwpm tries older versions of `shape` until one fits. When no
combination works it names the package and who requires what:

    error: no version of "colors" satisfies every requirement:
        app requires ^1.0
        shape 2.0.0 requires ^2.0
       = help: available versions: 2.0.0, 1.1.0, 1.0.0

If the first attempt fails and remote repositories or registries are involved, gwpm fetches them once and tries
again, so a release that appeared after your last download is found without `update`.

## Integrity and security

* **Checksums.** Every downloaded package is a plain copy of one git commit. gwpm hashes its files (SHA-256 over the
  sorted paths, sizes and contents; see `gw/src/sha256.gw`) and records the result in `gawin.lock`. Registry entries
  carry the checksum made at publish time; a download that does not match is refused. `gwpm verify` re-hashes the
  cache. Checkouts are made with `core.autocrlf=false`, `core.eol=lf` and `core.symlinks=false`, so the bytes and the
  checksum are the same on Windows and Linux.
* **Pinned commits.** A registry version names its full commit id, so moving or re-pushing a tag upstream does not
  change what users get.
* **No shell.** gwpm (and gawinc) start every program with an argument vector, never through `sh` or `cmd.exe`, so
  URLs, refs and paths from manifests and registries cannot run commands (`$(...)`, `` ` ``, `%VAR%`, `&` mean
  nothing). Git URLs starting with `-` and the `ext::` / `fd::` transports are refused; refs are validated.
* **No prompts.** Fetches run with `GIT_TERMINAL_PROMPT=0`, so a private or mistyped URL fails instead of hanging CI.
  Only `publish` and `yank` may ask for credentials (they push).
* **One process at a time.** The cache (`~/.gawin`) is guarded by a file lock; parallel builds wait for each other
  (`Blocking waiting for another gwpm ...`) instead of corrupting downloads. Downloads go to `*.part` folders and are
  renamed into place when complete.
* **Network.** Clones and fetches of remote repositories are retried twice (after 1 s and 3 s).

## Registries

A registry is a git repository (or a plain folder) that maps package names to git repositories and records every
published version:

    index.pl                 my $registry = { "format" => 2, "name" => "gawin", "description" => "..." };
    packages/<name>.pl       one file per package, written by `gwpm publish`

```perl
# packages/colors.pl
my $package = {
    "name"        => "colors",
    "git"         => "https://github.com/someone/colors",
    "description" => "ANSI colors",
    "license"     => "MIT",
    "versions"    => [
        { "version" => "1.1.0", "rev" => "<40 hex digits>", "checksum" => "sha256-<64 hex digits>", "dependencies" => no, "published" => "2026-12-19" },
        { "version" => "1.0.0", "rev" => "...", "checksum" => "...", "dependencies" => ["ansi@^0.3"], "yanked" => yes },
    ],
};
```

An entry without `"versions"` (only `"git"`) uses the repository's version tags, like a git dependency; that is how
a registry can list a repository before its first `gwpm publish`. Registry dependencies written as `"name@req"` come
from the same registry.

**Which registry:** `--registry`, else `$GAWIN_REGISTRY`, else `"registry"` in `~/.gawin/config.pl`, else the default
`https://github.com/Sonnigg/gawin-registry`. `GAWIN_REGISTRY=none` turns registries off.

```perl
# ~/.gawin/config.pl   (%USERPROFILE%\.gawin\config.pl on Windows)
my $config = {
    "registry"   => "https://github.com/someone/gawin-registry",    # the default; a URL, a folder or a name below
    "registries" => { "work" => "https://git.example.com/team/gawin-registry" },
    "offline"    => no,
};
```

### Publishing

    gwpm publish --dry-run     # every check, and the entry that would be written; changes nothing
    gwpm publish

`gwpm publish` refuses to publish unless:

* `gawin.pl` has a `description` and a `license`, every dependency has a version requirement (or a git pin) and none
  is a `path` dependency;
* the package is the top of its own git repository, the working tree is clean (`--allow-dirty` publishes `HEAD`
  anyway) and the committed `gawin.pl` is the one on disk;
* the version is not published yet, and its tag `v<version>` does not exist at another commit;
* the name is free in the registry, or already belongs to the same repository;
* the package compiles with its dependencies resolved the way a user would get them (`--no-verify` skips this).

Then it tags `HEAD` as `v<version>`, pushes the tag to the repository URL (`"repository"` or the `origin` remote;
`--no-push` keeps it local), checks that the remote really has it, and writes `packages/<name>.pl` with the commit,
the checksum of exactly the files users will download, the dependencies and the date. A registry you can push to is
updated directly. If it does not accept your push (a shared registry with protected `main`), gwpm pushes the branch
`gwpm/<name>-<version>` and prints the pull-request link; if even that fails, it saves the entry in
`target/publish/<name>.pl` for a pull request from a fork. Each step can be repeated: running `gwpm publish` again
after a failure continues where it stopped.

### Yanking

`gwpm yank colors@1.1.0` marks a broken release. New resolutions skip it; projects whose `gawin.lock` already has it
keep building (and `gwpm update` moves them off it). `--undo` reverses it. Versions are never deleted, so a lock file
always stays buildable.

### Running a registry

    gwpm registry init gawin-registry --name gawin      # index.pl, packages/, README.md, a first commit
    cd gawin-registry && git remote add origin https://github.com/<you>/gawin-registry && git push -u origin main

Run `gwpm registry check . --deep` in the registry's CI on every pull request: it parses every entry, checks names,
URLs and versions, clones each package and verifies that every commit exists, has the recorded name and version, and
hashes to the recorded checksum.

## Cache

Downloads live in `~/.gawin/git/` (`%USERPROFILE%\.gawin\git\` on Windows; `$GAWIN_HOME` moves it): one mirror per
repository (`db/`) and one checkout per commit (`checkouts/`). Registry working copies for publishing are in
`~/.gawin/registry-work/`. Everything there can be deleted at any time; it is downloaded again when needed.

## Testing gwpm

    tools/test_gwpm.py        (Linux host; needs git and a built gawinc)

It builds throwaway packages, git remotes and a registry in a temporary folder and covers resolution, backtracking,
locking, publishing and its refusals, yanking, checksum and tamper detection, `--locked` / `--offline`, parallel runs
and hostile paths and URLs.
