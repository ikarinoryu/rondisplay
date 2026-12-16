/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 *
 * Glue for published SDK archive. Quiet log sink (never reconfigure UART).
 * Delay avoids SDK timer0 writes to ROM-owned peripherals. Conservatively
 * assumes CPU <= 192MHz and at least one cycle per nop. Timing unmeasured.
 */
#include <stdint.h>
const char log_tag_const_i_FLASH=0, log_tag_const_d_FLASH=0, log_tag_const_e_FLASH=0;
int putchar(int c) { return c; }
int printf(const char *fmt, ...) { (void)fmt; return 0; }
int puts(const char *s) { (void)s; return 0; }
void udelay(uint32_t us) {
    while(us--) for(unsigned i=0;i<192;i++) __asm__ volatile("nop");
}
