/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 *
 * Opt-in, read-only snapshot. These words are declared RW or RO by
 * public cpu.h. Never read BUF (possible transfer side effect), BAUD on
 * SPI (WO), encryption key, or unmapped addresses. Reads of a clock-gated
 * controller might still fault/hang on silicon; query one word at a time.
 * No MMIO is touched until explicit FC7E.
 */
#include "loader-v08.h"
static const uint32_t addresses[]={
    0xfd6014, /* IOMC CON0, bit16 sfc_boot_port() */
    0xfe0200, /* SFC0 CON */
    0xfe0204, /* SFC0 BAUD */
    0xfe020c, /* SFC0 CODE */
    0xfe0210, /* SFC0 BASE_ADR */
    0xfe0100, /* SFC1 CON */
    0xfd1c00, /* SPI0 CON */
    0xfd1d00, /* SPI1 CON */
    0xfd5300, /* PD OUT */
    0xfd5308, /* PD DIR */
    0xfd5500, /* PG OUT */
    0xfd5508, /* PG DIR */
    0xfd6020, /* IOMC OCH_CON2 */
    0xfd5c40, /* SPI0 DA1 input mapping */
    /* Optional additional read-only observations, never automatically read. */
    0xfe0208, /* SFC0 REDU_BAUD */
    0xfe0214, /* SFC0 QUCNT */
    0xfe0104, /* SFC1 BAUD */
    0xfe0108, /* SFC1 REDU_BAUD */
    0xfe010c, /* SFC1 CODE */
    0xfe0110, /* SFC1 BASE_ADR */
    0xfe0114, /* SFC1 QUCNT */
    0xfd5304, /* PD IN */
    0xfd530c, /* PD DIE */
    0xfd5310, /* PD PU */
    0xfd5314, /* PD PD */
};
int rondis_snapshot(uint32_t index,uint32_t *address,uint32_t *value) {
    if(index>=sizeof(addresses)/sizeof(addresses[0])) return 0;
    *address=addresses[index];
    *value=*(volatile const uint32_t *)(uintptr_t)*address;
    return 1;
}
