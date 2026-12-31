# The Gawin kernel

A small graphical kernel for QEMU, written in Gawin without its std (no heap, no `println`): only `metal` for the port I/O.

```
./build.sh          (Windows: .\build.ps1)
```

builds `kernel.elf` and the program `guess.elf`, and starts QEMU with both (`-initrd "guess.elf,apps/guess.gw"`: those
files are files in the kernel). Click into the window for the mouse (Ctrl+Alt+G lets it go).

* **Screen**: 1024 x 768, 32-bit colour through the Bochs VBE registers of QEMU's standard VGA; its own font (`font.gw`).
* **Windows**: Terminal, Mandelbrot, System, and the Gawin Editor. Drag them by their title; a click brings one to the front.
* **Terminal**: `ls`, `cat`, `edit`, `run`, `rm`, `info`, `time`, `clear`, `color`, `echo`, `mandel`, `reboot`, `poweroff`.
* **Gawin Editor** (`edit <file>`): Gawin's colours for `.gw` files, line numbers, arrows, Home / End, Page Up / Down, Delete,
  Tab, indentation after `{`, Ctrl+S saves, Esc closes (twice when something is not saved).
* **Files**: in memory: `readme.txt`, `hello.gw`, and what QEMU was given with `-initrd`. Saved files last until the machine stops.
* **Programs**: ELF executables. `run guess.elf` loads its parts (between 64 and 128 MiB) and calls `app_main` with the kernel's
  functions (`api.gw`: print, number, color, key, clear, ticks). Build one like `apps/guess.gw`:

  ```
  gawinc build --target none-x64 --linker-script apps/app.ld --entry app_main -o mine.elf mine.gw
  ```

  A program runs in the kernel, with no protection: a crash stops the machine. It has no std either.
* **reboot** resets the machine like a PC should: the keyboard controller's reset line, else the chipset's reset register
  (0xCF9), else a triple fault; the screen goes back to text first, as the BIOS expects. **poweroff** switches QEMU off (ACPI).

Memory, by hand: the kernel at 1 MiB, the picture at 16 MiB, the Mandelbrot picture at 20, files at 32, the editor's text at 48,
programs at 64 to 128 MiB (QEMU gives 128 MiB).
