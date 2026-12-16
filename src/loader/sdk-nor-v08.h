/* Modified for RONDISPLAY from the JieLi SDK under Apache-2.0. See NOTICE. */
/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 *
 * ABI declarations from public Apache-2.0 norflash.h L27-31,44-54,56-67;
 * no implementation copied. Original unmodified archive linked separately.
 */
#ifndef SDK_NOR_V07_H
#define SDK_NOR_V07_H
#include <stdint.h>
struct flash_info_t { uint8_t uuid[16]; uint32_t id, capacity; };
extern void norflash_init(uint8_t width,uint8_t clk_div,uint8_t read_mode);
extern struct flash_info_t *get_flash_info(void);
extern void norflash_read(uint8_t *buf,uint32_t addr,uint32_t len);
extern uint8_t norflash_write(uint8_t *buf,uint32_t addr,uint32_t len);
extern uint8_t norflash_eraser(uint32_t cmd,uint32_t addr);
extern uint32_t get_uboot_offset(void); /* user.c L136 */
extern uint32_t spi_get_port(void);
/* Stubs publish addresses, NOT signatures. Assumption: no suspend args;
 * carry its r0 into resume (ignored if resume takes no args). */
extern uint32_t sfc_suspend(void);
extern void sfc_resume(uint32_t token);
#endif
