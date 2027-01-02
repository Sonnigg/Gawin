# The Gawin Language Project - Official README.md

## The W-questions

- **What is Gawin?**
- **Why choose Gawin?**
- **Who is Gawin for?**
- **When should you use Gawin?**
- **Where are the benchmarks?**

### What is Gawin?

**Gawin** (or **GLang**) is a highly performant systems language designed for fast prototyping and development — built so you don't have to fight the compiler for a week just to catch a logic bug. 

While Gawin is a new and growing language, it offers a robust ecosystem focused on developer convenience:

1. **Extensive Toolchain:** Driven by `gwpm` (the package manager), the ecosystem includes `gawinc` (Gawin Compiler), `gawinls` (language server), `gawinpad` (editor), and `timer` (benchmarking utility `deprecated for its intended use, still part of the toolchain`).
2. **Readability First:** Features "one way to write things," recognizing that code is read far more often than it is written.
3. **Transparent Codebase:** An easy-to-inspect source codebase for quick scanning of logic and definitions.
4. **First-Class Windows Support:** Excellent Windows compatibility, making modern systems development on Windows seamless.
5. **Zero Bloat:** Adheres to a strict *"Pay only for what you use"* philosophy to keep binaries as small as possible.

### Why choose Gawin?

Gawin eliminates the boilerplate and friction found in traditional systems languages:

1. **Blazing Fast Memory Performance:** Speeds that rival or outmatch C in heavily allocation-driven workloads (see benchmarks).
2. **Rapid Prototyping:** A clean syntax designed to get out of your way, letting you write code as fast as you can think.
3. **No-Friction Safety:** Enjoy memory safety via deterministic Static Reference Counting (SRC), no complex borrow checkers, and no runtime GC pauses.
4. **Instant Readability:** A syntax designed to be easily read and understood, even by developers new to systems programming.
5. **True Zero-Cost Abstractions:** High-level code that compiles down to highly optimized, minimal native binaries.

### Who is Gawin for?

**Gawin** is for anybody wanting a language that combines Go's readability, with the safety of an *SRC-managed language*, and the speed of C (give or take depending on workload). Gawin is definitely something for you if you are tired of the binary bloat of other languages or of the gruesome setup/installing procedure.

Gawin handles the setup/installing procedure for you automatically and keeps its binaries small due to its strict philosophy!

Gawin could also be something for you if you want to learn systems programming and are intimidated by C, C++, and Rust.

While Gawin technically isn't the best scripting language, you can definitely use it as one!
While you accept that it might take a bit longer than, say, Python or JS to run the program (due to compilation and then running the program), you will get a significant increase in speed, since Gawin compiles to native.

### When should you use Gawin?

When deciding where to use **Gawin**, it's best to just try it out and see how it feels! While obviously not the professional approach, this can help often, as you are much more willing to write a project in a language that you personally like or really like for the specific project's usage.

Of course Gawin also shines at a few specific things, such as its Windows-first approach. By making UTF-16 the standard when compiling to Windows, Gawin ensures that you have the best possible experience when targeting Windows.

Not only does Gawin shine with Windows, but it also shines immensely with its gigantic CLI and currently-growing terminal (custom terminal creation) support.

### Where are the benchmarks?

The benchmarks for **Gawin** vs **C** vs **Raw syscalls** are in a seperate [BENCHMARK.csv](./benchmarking/BENCHMARK.csv) file and listed from C to Gawin. All benchmarks were done on a simple program that, in pseudocode, looks like this:

```python
i = 0
WORKLOAD = 16 * 1024 * 1024 # 16MB
while i < 100_000:
    ptr = allocate(WORKLOAD)
    free(ptr)
    i += 1
```

To see the individual benchmarks, follow the links below:

* **C:** [OUTPUT_C.txt](./benchmarking/OUTPUT_C.txt)
* **HARDWARE:** [OUTPUT_HARDWARE.txt](./benchmarking/OUTPUT_HARDWARE.txt)
* **GAWIN:** [OUTPUT_GAWIN.txt](./benchmarking/OUTPUT_GAWIN.txt)

---

## Packages: `gwpm`

`gwpm` is Gawin's package manager. A package has a manifest, `gawin.pl`, written as plain data in Perl syntax:

```perl
my $pkg = {
    "name"         => "calc",
    "version"      => "0.1.0",
    "dependencies" => [
        { "name" => "mathx", "version" => "^1.2", "git" => "https://github.com/someone/mathx" },
    ],
};
```

`gwpm new app`, `gwpm add json` (from the registry) or `gwpm add mathx --git <url>`, `gwpm run`, `gwpm test`.
Releasing a library is `gwpm publish`: it tags the commit, pushes the tag and records the version, its commit and a
SHA-256 checksum in the registry. `gawin.lock` pins every dependency with a checksum; `--locked` / `--offline` make CI
builds reproducible. See [gwpm/README.md](./gwpm/README.md).

## Editors: `gawinls`

`gawinls` is Gawin's language server, written in Gawin and built on the compiler itself: errors while you type, hover with types, go to
definition, references, rename, completion, signature help, outline, formatting, inlay hints and quick fixes in
VS Code (extension in `others/g_syntax_highlighting`), Neovim, Helix, Emacs, Sublime Text, Kate and other LSP
editors. See [gawinls/README.md](./gawinls/README.md).

## Gawin Pad

![Gawin Pad](./docs/gawinpad.png)

`gawinpad` is the editor of Gawin, and written in Gawin: a folder, tabs, colours, completion, errors while you type, a terminal and projects, in one small program. No Electron, no web
view. Setup puts it into `bin` beside the compiler. See [gawinpad/README.md](./gawinpad/README.md).

## Applications with windows

```gawin
import gui

func main() {
    mut ui := gui::open("Counter", 320, 210) else { println(err); return }
    mut count := 0
    for ui.frame() {
        ui.row([0, 0])                          // the next two beside each other
        if ui.main_button("+1") { count += 1 }
        if ui.button("Reset") { count = 0 }
        ui.label("Count: $(count)")
    }
}
```

![gui on a dark desktop](./docs/gui.png)

`gui` is part of std and written in Gawin down to the letters: no other library, about 200 KB for a whole program. The same file runs on
Windows, Linux, macOS, as an Android app and as a page in the browser. With `http` and `json` in std as well, an application needs no package at all. See [docs/GUI.md](./docs/GUI.md) and [examples/gui](./examples/gui): a counter, a text editor, a client for a web service, and a window with everything.

## Kernels

Gawin also builds for machines without an operating system: `gawinc build --target none-x64 kernel.gw` produces an image that
`qemu-system-x86_64 -kernel kernel.elf` (or GRUB) boots. [examples/kernel](./examples/kernel/README.md) is a small graphical
kernel (windows, mouse, keyboard, files, a Gawin editor, ELF programs) that does it all itself, with nothing of std (only `metal`). See the "Bare metal" section of
[docs/LANGUAGE.md](./docs/LANGUAGE.md).

And for Android phones: `gawinc build --target android -o hello.apk hello.gw` makes an app (a Java entry that runs your Gawin
program and shows what it prints), signed and ready to install, without the Android SDK. See [docs/ANDROID.md](./docs/ANDROID.md).

## Downloading & Installation

To install **Gawin**, run the correct setup script depending on your operating system.

* **Windows (PowerShell):** `.\setup.ps1`
* **Linux and macOS (Shell):** `chmod +x ./setup.sh && ./setup.sh`

On Windows and Linux they work on x64, x86, arm64 and arm32, on macOS (11 or newer on Apple Silicon, 10.15 or newer on Intel) on both kinds of Mac.
macOS is new: it needs [Homebrew](https://brew.sh) for LLVM.

### Verify Installation

After running the installer, restart your terminal and verify the toolchain using the following commands:

* `gawinc version` - Displays the installed version of the Gawin Compiler.
* `gwpm version` - Displays the installed version of the package manager.

---

## Troubleshooting

If the `gawinc` or `gwpm` command is not recognized after installation, follow these recovery steps.

### Short-Form Checklist
1. **Linux:** Ensure the `bin` path is added to your `~/.bashrc` or `~/.zshrc`.
2. **Environment:** Restart your terminal (fully close and re-open all IDE/terminal applications).
3. **Reinstall:** Freshly download the toolchain from the GitHub repository.
4. **Integrity:** Ensure no local source files or configurations were manually altered.

### Long-Form Details
* **Terminal State:** Environmental variables (`PATH`) often do not update in active terminal sessions. Fully close your IDE (like VS Code) and reopen it to force a environment refresh.
* **Manual PATH Configuration (Linux):** If the installer failed to update your shell profile, you may need to manually append the Gawin binary directory to your target shell startup file (`~/.bashrc`, `~/.zshrc`, or `~/.profile`) and run `source ~/.bashrc`.
* **Code Modification:** If you have modified the underlying installer scripts or folder structures prior to installation, the binary links may break. Revert to the official distribution package.

---

## What to do after downloading?

After installing **Gawin**, you can dive into writing and running code instantly! Create a file named `main.gw`, copy-paste any of the examples below into it, and run it:

```bash
gawinc run main.gw
```

1. "Hello, World!" program
```gawin
func main() {
    println("Hello, World!")
}
```

2. Interactive program
```gawin
func main() {
    input := preadln("Input a number: ")
    println("Let me guess... you inputted $(input)!")
}
```

3. Basic math program
```gawin
func add(a: i64, b: i64) -> i64 {
    return a + b
}

func multiply(a: i64, b: i64) -> i64 {
    return a * b
}

func main() {
    result_1 := add(3, -4)
    println("Result 1 is: $(result_1)")
    result_2 := multiply(result_1, 5)
    println("Result 2 is: $(result_2)")
}
```
