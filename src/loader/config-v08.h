/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 */
#ifndef RONDIS_CONFIG_H
#define RONDIS_CONFIG_H
#ifndef RONDIS_STAGE
#define RONDIS_STAGE 4
#endif
#if RONDIS_STAGE < 1 || RONDIS_STAGE > 4
#error "stage must be 1..4"
#endif
/* Public v2 hook receives CBW; optional direct CDB only if ROM verified. */
#ifndef RONDIS_BARE_CDB
#define RONDIS_BARE_CDB 0
#endif
/* SPI NOR type 3 is the host convention, not proof of physical SPI0. */
#ifndef RONDIS_DEVICE_TYPE
#define RONDIS_DEVICE_TYPE 3
#endif
/* Diagnostic variants only; no watchdog enable/disable or stack changes. */
#ifndef RONDIS_WDT_FEED
#define RONDIS_WDT_FEED 0
#endif
#ifndef RONDIS_COMPACT
#define RONDIS_COMPACT 0
#endif
/* v09 speed variants */
#ifndef RONDIS_SINGLE_READ
#define RONDIS_SINGLE_READ 0
#endif
#ifndef RONDIS_CLK_DIV
#define RONDIS_CLK_DIV 16u
#endif
/* v10: FC20 sector sums (CRC-32 of each 4 KiB sector, read-only) */
#ifndef RONDIS_SUMS
#define RONDIS_SUMS 0
#endif
#endif
