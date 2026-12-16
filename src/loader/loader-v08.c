/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 RONDIS loader contributors
 * Original protocol implementation from supplied spec and public v2 protocol.
 */
#include "loader-v08.h"
#if RONDIS_SUMS
#include "crc32-table-v10.h"
#endif

static usb_io send_data;
#if RONDIS_STAGE >= 2
static usb_io recv_data;
static uint32_t flash_id;
static uint8_t online, last_result, probe_result, allowed;
static uint8_t buf[RONDIS_BUFFER_SIZE] __attribute__((aligned(32)));
#if RONDIS_STAGE >= 4
/* FC7E synthetic indexes 0x100..0x107; volatile for observation. */
static volatile uint32_t diag[7]; /* hooks, started, completed, address, phase, result, flags */
#if RONDIS_WDT_FEED
extern void wdt_clr(void);
#define FEED() wdt_clr()
#else
#define FEED() ((void)0)
#endif
static uint8_t verify[PAGE_SIZE] __attribute__((aligned(32)));
#endif
#endif
static uint8_t reply[16] __attribute__((aligned(32)));

_Static_assert(RONDIS_BUFFER_SIZE >= PAGE_SIZE && RONDIS_BUFFER_SIZE <= 65535, "buffer size");
#ifndef RONDIS_HOST_TEST
_Static_assert(sizeof(void *) == 4 && offsetof(struct rom_args, slot)==8 &&
               offsetof(struct rom_args,arg)==12 && offsetof(struct rom_args,extra)==16,
               "ROM ABI");
#endif

#if RONDIS_STAGE >= 2
static uint32_t be32(const uint8_t *p) {
    return ((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];
}
#endif
#if !RONDIS_BARE_CDB
static uint32_t le32(const uint8_t *p) {
    return ((uint32_t)p[3]<<24)|((uint32_t)p[2]<<16)|((uint32_t)p[1]<<8)|p[0];
}
#endif
static unsigned be16(const uint8_t *p) { return ((unsigned)p[0]<<8)|p[1]; }
static void fill(uint8_t *p, uint8_t x, uint32_t n) {
    while(n--) *p++=x;
}
#if RONDIS_STAGE >= 4
static int same(const uint8_t *a,const uint8_t *b,uint32_t n) {
    while(n--) if(*a++ != *b++) return 0;
    return 1;
}
#endif
uint16_t rondis_crc16(const uint8_t *p,uint32_t n) {
    uint16_t crc=0;
    while(n--) {
        crc ^= (uint16_t)*p++ << 8;
        for(unsigned i=0;i<8;i++)
            crc=(uint16_t)((crc<<1)^((crc&0x8000u)?0x1021u:0u));
    }
    return crc;
}
#if RONDIS_STAGE >= 3
static int range(uint32_t a,uint32_t n) {
    return n && a<FLASH_SIZE && n<=FLASH_SIZE-a;
}
#endif
static void response(uint8_t a,uint8_t b) {
    fill(reply,0,16); reply[0]=a; reply[1]=b;
}
#if RONDIS_STAGE >= 2
static int flash_begin(void) {
    if(!allowed) return NOT_READY;
    probe_result=(uint8_t)board_flash_begin(&flash_id);
    online=probe_result==OK;
    return probe_result;
}
#endif
#if RONDIS_STAGE >= 4
static int write_flash(uint32_t a,uint32_t n,uint16_t crc) {
    if(!range(a,n) || a<PROTECT_END) return RANGE;
    if(!online) return probe_result;
    if(rondis_crc16(buf,n)!=crc) return CRC_ERROR;
    int status=flash_begin();
    if(status!=OK) return status;
    /* Preflight entire write before programming: NOR cannot turn 0 into 1. */
    for(uint32_t off=0;off<n;) {
        uint32_t k=n-off;
        if(k>PAGE_SIZE) k=PAGE_SIZE;
        if(!nor_read(a+off,verify,k)) { board_flash_end(); return IO_ERROR; }
        for(uint32_t j=0;j<k;j++) if((verify[j]&buf[off+j])!=buf[off+j]) { board_flash_end(); return IO_ERROR; }
        off+=k;
    }
    for(uint32_t off=0;off<n;) {
        uint32_t k=PAGE_SIZE-((a+off)&(PAGE_SIZE-1));
        if(k>n-off) k=n-off;
        if(!nor_program_page(a+off,buf+off,k) ||
           !nor_read(a+off,verify,k) || !same(buf+off,verify,k)) { board_flash_end(); return IO_ERROR; }
        off+=k;
    }
    board_flash_end();
    return OK;
}
static int erase_flash(uint32_t a) {
    if(a & (SECTOR_SIZE-1)) return BAD_ALIGN;
    if(!range(a,SECTOR_SIZE) || a<PROTECT_END) return RANGE;
    if(!online) return probe_result;
    int status=flash_begin();
    if(status!=OK) return status;
    if(!nor_erase_sector(a)) { board_flash_end(); return IO_ERROR; }
    for(unsigned i=0;i<SECTOR_SIZE;i+=PAGE_SIZE) {
        if(!nor_read(a+i,verify,PAGE_SIZE)) { board_flash_end(); return IO_ERROR; }
        for(unsigned j=0;j<PAGE_SIZE;j++) if(verify[j]!=0xff) { board_flash_end(); return IO_ERROR; }
    }
    board_flash_end();
    return OK;
}
#if RONDIS_SUMS == 1
/* v10 FC20: CRC-32 of each 4 KiB sector from address a, n/4 sectors, read only.
 * The host compares with its last full read and reads only changed sectors. */
static int sector_sums(uint32_t a,uint32_t n) {
    if(a & (SECTOR_SIZE-1)) return BAD_ALIGN;
    if(!n || (n&3u) || n>RONDIS_BUFFER_SIZE) return BAD_LENGTH;
    uint32_t count=n/4u;
    if(!range(a,count*SECTOR_SIZE)) return RANGE;
    if(!online) return probe_result;
    int status=flash_begin();
    if(status!=OK) return status;
    for(uint32_t i=0;i<count;i++) {
        uint32_t crc=0xffffffffu;
        for(uint32_t off=0;off<SECTOR_SIZE;off+=PAGE_SIZE) {
            if(!nor_read(a+i*SECTOR_SIZE+off,verify,PAGE_SIZE)) { board_flash_end(); return IO_ERROR; }
            for(unsigned j=0;j<PAGE_SIZE;j++) crc=(crc>>8)^crc32_table[(crc^verify[j])&0xffu];
        }
        crc=~crc;
        for(unsigned k=0;k<4;k++) buf[4*i+k]=(uint8_t)(crc>>(8*k));
    }
    board_flash_end();
    return OK;
}
#elif RONDIS_SUMS == 2
/* v10 measuring build (test only): FC20 with a mode byte in CDB[8].
 * low nibble: 0 = CRC-32 (as sums1), 1 = read only (result 0), 2 = word sum
 * (a+=w, b+=a over the 1024 LE words; result a ^ rotl(b,16)), 3 = CRC-32 of the
 * buffer without reading flash (CPU time only). bit 4: read in 2048 B pieces into
 * the second half of buf (needs n <= 2048) instead of 256 B pieces into verify. */
static int sector_sums(uint32_t a,uint32_t n,unsigned mode) {
    unsigned hash=mode&15u, big=(mode>>4)&1u;
    uint32_t piece=big?2048u:PAGE_SIZE;
    uint8_t *p=big?buf+2048:verify;
    if(a & (SECTOR_SIZE-1)) return BAD_ALIGN;
    if(!n || (n&3u) || n>(big?2048u:RONDIS_BUFFER_SIZE) || hash>3u) return BAD_LENGTH;
    uint32_t count=n/4u;
    if(!range(a,count*SECTOR_SIZE)) return RANGE;
    if(!online) return probe_result;
    int status=flash_begin();
    if(status!=OK) return status;
    for(uint32_t i=0;i<count;i++) {
        uint32_t crc=0xffffffffu, sa=0, sb=0;
        for(uint32_t off=0;off<SECTOR_SIZE;off+=piece) {
            if(hash!=3u && !nor_read(a+i*SECTOR_SIZE+off,p,piece)) { board_flash_end(); return IO_ERROR; }
            if(hash==0u || hash==3u) {
                for(uint32_t j=0;j<piece;j++) crc=(crc>>8)^crc32_table[(crc^p[j])&0xffu];
            } else if(hash==2u) {
                const uint32_t *w=(const uint32_t *)(const void *)p;
                for(uint32_t j=0;j<piece/4u;j++) { sa+=w[j]; sb+=sa; }
            }
        }
        uint32_t r=hash==2u ? (sa^((sb<<16)|(sb>>16))) : hash==1u ? 0u : ~crc;
        for(unsigned k=0;k<4;k++) buf[4*i+k]=(uint8_t)(r>>(8*k));
    }
    board_flash_end();
    return OK;
}
#endif
#endif
/* USB BOT wrapper: signature 0x43425355 LE, length at +8, direction at
 * +12, CDB length +14, CDB +15. Public protocol says CBW not bare CDB.
 * Optional bare CDB mode is ONLY for a ROM revision actually verified so.
 * ROM void callbacks assumed synchronous, transfer count in bytes.
 */
int rondis_hook(const uint8_t *wrapper,uint8_t *scratch) {
    (void)scratch;
    if(!wrapper) return 0;
#if RONDIS_BARE_CDB
    const uint8_t *c=wrapper;
#else
    if(le32(wrapper)!=0x43425355u) return 0;
    const uint8_t *c=wrapper+15;
#endif
    unsigned op=be16(c);
#if RONDIS_STAGE == 1
    if(op!=0xfc0a) return 0;
#if !RONDIS_BARE_CDB
    if((wrapper[14]&31u)!=16u || le32(wrapper+8)!=16u || !(wrapper[12]&0x80u)) return 1;
#endif
    response(0xfc,0x0a);
    reply[2]=0xaa; reply[4]=0x78; reply[5]=0x56; reply[6]=0x34; reply[7]=0x12;
    send_data(reply,16); return 1;
#else
    uint32_t n=be16(c+6), a=be32(c+2);
    if(op!=0xfb01 && op!=0xfb04 && op!=0xfd05 && op!=0xfc0a &&
       op!=0xfc0c && op!=0xfc14 && op!=0xfc03 && op!=0xfc7e &&
       op!=0xfb00 && op!=0xfb02
#if RONDIS_SUMS
       && op!=0xfc20
#endif
       ) return 0;

#if RONDIS_STAGE >= 4
    if(op!=0xfc7e) diag[0]++;
#endif
    /* A malformed BOT transaction is consumed at hook level, never passed
     * through to a potential ROM flash implementation. No CSW control ABI
     * is documented; host must recover/reset after malformed transfers. */
#if !RONDIS_BARE_CDB
#if RONDIS_SUMS
    uint32_t expected=(op==0xfb04 || op==0xfd05 || op==0xfc20)?n:16;
#else
    uint32_t expected=(op==0xfb04 || op==0xfd05)?n:16;
#endif
    if((wrapper[14]&31u)!=16u || le32(wrapper+8)!=expected ||
       ((wrapper[12]&0x80u)!=0)!=(op!=0xfb04)) {
        last_result=BAD_TRANSPORT; return 1;
    }
#endif
    response(c[0],c[1]);
    switch(op) {
    case 0xfb00: case 0xfb02: /* Never allow wider destructive commands. */
        last_result=RANGE; reply[2]=last_result; send_data(reply,16); break;
    case 0xfb01:
#if RONDIS_STAGE >= 4
        last_result=(uint8_t)erase_flash(a);
#else
        last_result=STAGE_DISABLED;
#endif
        reply[2]=last_result;
        send_data(reply,16); break;
    case 0xfb04:
        if(!n || n>RONDIS_BUFFER_SIZE) {
            /* Drain bounded 16-bit OUT length in whole buffer chunks.
             * Multi-call ROM OUT support is an assumption for oversize only. */
            for(uint32_t left=n;left;) {
                uint32_t k=left>RONDIS_BUFFER_SIZE?RONDIS_BUFFER_SIZE:left;
                recv_data(buf,(int)k); left-=k;
            }
            last_result=BAD_LENGTH; break;
        }
        /* Always consume a valid-sized OUT phase, even for protected writes. */
        fill(buf,0,n);
        recv_data(buf,(int)n);
#if RONDIS_STAGE >= 4
        last_result=(uint8_t)write_flash(a,n,(uint16_t)(c[9]|((unsigned)c[10]<<8)));
#else
        last_result=STAGE_DISABLED;
#endif
        break; /* No IN reply for FB04; use readback / optional FC03. */
    case 0xfd05:
#if RONDIS_STAGE >= 3
        if(!n || n>RONDIS_BUFFER_SIZE) { last_result=BAD_LENGTH; break; }
        if(!range(a,n)) { last_result=RANGE; break; }
        if(!online) { last_result=probe_result; break; }
#if RONDIS_STAGE >= 4
        diag[1]++; diag[3]=a; diag[4]=1; diag[5]=NOT_READY;
        FEED();
#endif
        last_result=(uint8_t)flash_begin();
#if RONDIS_STAGE >= 4
        diag[5]=last_result;
#endif
        if(last_result!=OK) break;
#if RONDIS_STAGE >= 4
        diag[4]=2;
#endif
        int read_ok=nor_read(a,buf,n);
#if RONDIS_STAGE >= 4
        diag[4]=3;
#endif
        board_flash_end();
#if RONDIS_STAGE >= 4
        diag[4]=4; diag[5]=read_ok?OK:IO_ERROR;
        FEED();
#endif
        if(!read_ok) { last_result=IO_ERROR; break; }
        last_result=OK; send_data(buf,(int)n);
#if RONDIS_STAGE >= 4
        diag[4]=5; diag[2]++;
#endif
        break;
#else
        last_result=STAGE_DISABLED; break;
#endif
#if RONDIS_SUMS
    case 0xfc20: /* v10: sector sums; IN phase n bytes (4 per sector), only if OK */
#if RONDIS_SUMS == 2
        last_result=(uint8_t)sector_sums(a,n,c[8]);
#else
        last_result=(uint8_t)sector_sums(a,n);
#endif
        if(last_result==OK) send_data(buf,(int)n);
        break;
#endif
    case 0xfc0a:
        last_result=(uint8_t)flash_begin();
        if(last_result==OK) board_flash_end();
        reply[2]=online?RONDIS_DEVICE_TYPE:0;
        for(unsigned i=0;i<4;i++) reply[4+i]=(uint8_t)(flash_id>>(8*i));
        send_data(reply,16); break;
    case 0xfc14:
        reply[4]=(uint8_t)(RONDIS_BUFFER_SIZE>>8);
        reply[5]=(uint8_t)RONDIS_BUFFER_SIZE;
        send_data(reply,16); break;
    case 0xfc03: { /* RONDIS extension: status, raw SDK capacity and offset. */
        uint32_t capacity=board_flash_capacity(), offset=board_flash_offset();
        reply[2]=last_result;
        for(unsigned i=0;i<4;i++) {
            reply[4+i]=capacity>>(8*i); reply[8+i]=offset>>(8*i);
        }
        send_data(reply,16); break;
    }
    case 0xfc7e: {
        uint32_t address=0,value=0;
#if RONDIS_STAGE >= 4
        if(a>=0x100 && a<=0x106) {
            address=0x524f0000u|a;
            value=a==0x106 ? (RONDIS_WDT_FEED | (RONDIS_COMPACT<<1) | (RONDIS_SINGLE_READ<<2) | (RONDIS_SUMS<<3) | (RONDIS_CLK_DIV<<8)) : diag[a-0x100];
            reply[2]=OK;
        } else
#endif
        reply[2]=rondis_snapshot(a,&address,&value)?OK:RANGE;
        reply[3]=RONDIS_STAGE;
        for(unsigned i=0;i<4;i++) {
            reply[4+i]=address>>(8*i); reply[8+i]=value>>(8*i);
        }
        send_data(reply,16); break;
    }
    case 0xfc0c:
#if RONDIS_STAGE >= 4
        send_data(reply,16); board_reset(a);
#else
        last_result=STAGE_DISABLED; reply[2]=last_result; send_data(reply,16);
#endif
        break;
    }
    return 1;
#endif
}
void loader_init(const struct rom_args *a) {
    if(!a || !a->send || !a->slot) return;
    send_data=a->send;
#if RONDIS_STAGE >= 2
    if(!a->recv) return;
    recv_data=a->recv;
    flash_id=0; online=0; probe_result=NOT_READY;
    allowed=(a->arg&0xffffu)==1; /* hardware probe deferred until FC0A */
    last_result=probe_result;
#endif
    /* Register even offline so FC0A can diagnose a failed probe. */
    *a->slot=rondis_hook;
}
