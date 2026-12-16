/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 */
#include "loader-v08.h"
extern uint8_t __bss_start[], __bss_end[];
/* ROM calls this as a normal pi32v2 C function with r0=argument block.
 * Keep ROM stack and ABI; don't reinitialize ROM/USB/interrupts.
 */
__attribute__((section(".entry"),used))
void rondis_entry(const struct rom_args *args) {
    for(volatile uint8_t *p=__bss_start;p<__bss_end;p++) *p=0;
    loader_init(args);
}
