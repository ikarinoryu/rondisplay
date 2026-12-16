/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 */
ENTRY(rondis_entry)
MEMORY { RAM (rwx) : ORIGIN = 0x120000, LENGTH = 32K }
SECTIONS {
    .entry ORIGIN(RAM) : { KEEP(*(.entry)) } > RAM
    .text : { *(.text .text.*) } > RAM
    .rodata : { *(.rodata .rodata.*) } > RAM
    .data : { *(.data .data.* .sdata .sdata.*) } > RAM
    .bss ALIGN(32) (NOLOAD) : {
        __bss_start = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(32);
        __bss_end = .;
    } > RAM
    /DISCARD/ : { *(.comment .note* .eh_frame* .llvm_addrsig) }
    ASSERT(rondis_entry == 0x120000, "entry address mismatch")
    ASSERT(__bss_end <= ORIGIN(RAM)+LENGTH(RAM), "RAM overflow")
}
