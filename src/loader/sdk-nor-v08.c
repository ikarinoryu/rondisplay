/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 *
 * Calls actual public Apache SDK NOR driver, not guessed controller writes.
 * Experimental ROM handover ABI; see README. Never call callbacks while SFC
 * is suspended. Driver may alter GPIO/mux/clock internally; no guarantee.
 */
#include "loader-v08.h"
#include "sdk-nor-v08.h"
#ifndef RONDIS_CLK_DIV
#define RONDIS_CLK_DIV 16u /* conservative candidate, not SDK-documented range */
#endif
static uint32_t token, observed_capacity, observed_offset;
uint32_t board_flash_capacity(void) { return observed_capacity; }
uint32_t board_flash_offset(void) { return observed_offset; }
static uint8_t active, valid;
#ifndef RONDIS_SINGLE_READ
#define RONDIS_SINGLE_READ 0 /* v09: 1 = read once, no double-read check buffer */
#endif
#if RONDIS_STAGE >= 3 && !RONDIS_SINGLE_READ
#if RONDIS_COMPACT
#define CHECK_SIZE 512u
#else
#define CHECK_SIZE RONDIS_BUFFER_SIZE
#endif
static uint8_t read_check[CHECK_SIZE] __attribute__((aligned(32)));
#endif
#if RONDIS_STAGE >= 4
static uint8_t aligned_page[PAGE_SIZE] __attribute__((aligned(32)));
#endif
void board_flash_end(void) {
    if(active) {
        valid=0;
        active=0;
        sfc_resume(token);
    }
}
int board_flash_begin(uint32_t *id) {
    *id=0;
    observed_capacity=observed_offset=0;
    if(active || valid) return BAD_TRANSPORT;
    token=sfc_suspend();
    active=1;
    /* Header defines SPI_2WIRE_MODE=0, FAST_READ_OUTPUT_MODE=0.
     * Reinit per session: resume may undo SPI peripheral configuration. */
    norflash_init(0, RONDIS_CLK_DIV, 0);
    struct flash_info_t *info=get_flash_info();
    if(!info) { board_flash_end(); return IO_ERROR; }
    *id=info->id;
    observed_capacity=info->capacity;
    observed_offset=get_uboot_offset();
    if(*id!=EXPECTED_ID) { board_flash_end(); return NOT_READY; }
    /* Capacity/offset must agree with expected 8MiB raw address domain.
     * Do not modify archive offset state. Its interpretation is not proven. */
    if(observed_capacity!=FLASH_SIZE || observed_offset!=0) {
        board_flash_end(); return RANGE;
    }
    valid=1;
    return OK;
}
#if RONDIS_STAGE >= 3
static int range(uint32_t a,uint32_t n) {
    return active && valid && n && a<FLASH_SIZE && n<=FLASH_SIZE-a;
}
int nor_read(uint32_t a,uint8_t *data,uint32_t n) {
    if(!range(a,n) || n>RONDIS_BUFFER_SIZE || ((uintptr_t)data&3u)) return 0;
    /* SDK read has void return; use two different initial contents and
     * compare actual reads so a no-op cannot appear to be a successful read.
     * This checks consistency, not raw-address/decryption semantics. */
#if RONDIS_SINGLE_READ
    /* v09 speed variant: one read. Correctness is proven on hardware by
     * full 8 MiB host compares against a reference dump, not per request. */
    norflash_read(data,a,n);
#elif RONDIS_COMPACT
    /* Same calls for <=512 bytes. Keep advertised 4096-byte limit;
     * longer requests use aligned chunks, each verified twice. */
    for(uint32_t off=0;off<n;) {
        uint32_t k=n-off;
        if(k>CHECK_SIZE) k=CHECK_SIZE;
        for(uint32_t i=0;i<k;i++) { data[off+i]=0x55; read_check[i]=0xaa; }
        norflash_read(data+off,a+off,k);
        norflash_read(read_check,a+off,k);
        for(uint32_t i=0;i<k;i++) if(data[off+i]!=read_check[i]) return 0;
        off+=k;
    }
#else
    for(uint32_t i=0;i<n;i++) { data[i]=0x55; read_check[i]=0xaa; }
    norflash_read(data,a,n);
    norflash_read(read_check,a,n);
    for(uint32_t i=0;i<n;i++) if(data[i]!=read_check[i]) return 0;
#endif
    return 1;
}
#endif
#if RONDIS_STAGE >= 4
int nor_program_page(uint32_t a,const uint8_t *data,uint32_t n) {
    if(!range(a,n) || a<PROTECT_END || n>PAGE_SIZE-(a&(PAGE_SIZE-1))) return 0;
    for(uint32_t i=0;i<n;i++) aligned_page[i]=data[i];
    /* Header doesn't define u8 return convention. Success is checked by
     * actual readback in caller rather than guessing 0/1 status semantics. */
    (void)norflash_write(aligned_page,a,n);
    return 1;
}
int nor_erase_sector(uint32_t a) {
    if(!range(a,SECTOR_SIZE) || a<PROTECT_END || a&(SECTOR_SIZE-1)) return 0;
    (void)norflash_eraser(0x20,a);
    return 1; /* caller verifies all 4096 bytes */
}
#endif
