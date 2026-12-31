/* A program for the Gawin kernel: an ELF executable at 64 MiB, which the kernel's `run` loads there and calls at app_main. */
ENTRY(app_main)
PHDRS { image PT_LOAD FLAGS(7); }
SECTIONS {
    . = 0x4000000;
    .text : { *(.text .text.*) } :image
    .rodata : ALIGN(16) { *(.rodata .rodata.*) } :image
    .data : ALIGN(16) { *(.data .data.*) } :image
    .bss : ALIGN(16) { *(.bss .bss.*) *(COMMON) } :image
    /DISCARD/ : { *(.comment) *(.note .note.*) *(.eh_frame .eh_frame_hdr) *(.multiboot) }
}
