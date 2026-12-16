/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 */
#ifndef RONDISLOADER_H
#define RONDISLOADER_H
#include "config-v08.h"
#include <stdint.h>
#include <stddef.h>

#ifndef RONDIS_BUFFER_SIZE
#define RONDIS_BUFFER_SIZE 4096u
#endif
#define FLASH_SIZE 0x800000u
#define PROTECT_END 0x138000u
#define SECTOR_SIZE 4096u
#define PAGE_SIZE 256u
#define EXPECTED_ID 0x856017u
typedef void (*usb_io)(void *, int);
typedef int (*hook_fn)(const uint8_t *, uint8_t *);
struct rom_args {
    usb_io send, recv;
    hook_fn *slot;
    uint32_t arg, extra;
};
enum result { OK=0, RANGE=1, NOT_READY=2, CRC_ERROR=3, IO_ERROR=4,
              BAD_LENGTH=5, BAD_ALIGN=6, BAD_TRANSPORT=7, NO_TRANSPORT=8, STAGE_DISABLED=9 };
/* Drivers return 1 for success, 0 for failure. */
int board_flash_begin(uint32_t *id);
void board_flash_end(void);
uint32_t board_flash_capacity(void);
uint32_t board_flash_offset(void);
int rondis_snapshot(uint32_t index, uint32_t *address, uint32_t *value);
int nor_read(uint32_t addr, uint8_t *data, uint32_t len);
int nor_erase_sector(uint32_t addr);
int nor_program_page(uint32_t addr, const uint8_t *data, uint32_t len);
void board_reset(uint32_t arg);
void loader_init(const struct rom_args *a);
int rondis_hook(const uint8_t *wrapper, uint8_t *scratch);
uint16_t rondis_crc16(const uint8_t *data, uint32_t len);
#endif
