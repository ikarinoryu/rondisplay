/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 * Reset uses documented ROM chip_reset only; no peripheral writes.
 */
#include "loader-v08.h"
void board_reset(uint32_t arg) {
    (void)arg;
    /* USB callback presumed synchronous. BOT CSW may not finish. */
    for(volatile unsigned i=0;i<100000;i++) { }
    ((void (*)(void))(uintptr_t)0x1fdf4)();
}
