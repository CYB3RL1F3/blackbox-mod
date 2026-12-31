/*
 * What clipfile.c (one pad as a .clip) and clipgrp.c (the 16 pads as a .clipgrp) share: stock's addresses, the pad and zone
 * cells, a pad written, read, taken out, put in and started again. Bank 2, leaf code.
 */
#ifndef CLIPFILE_H
#define CLIPFILE_H
#include <stdint.h>
#include "files/saveload.h"
#include "liverec/liverec.h"

#define FN(addr) ((addr) | 1u)
#define APP  ((uint8_t *)0x24020088u)
#define ENG  ((uint8_t *)0x2400a9c0u)
#define DISK ((uint8_t *)0x2401f508u)
#define KEY_TAG 0x080cfba4u
#define fw_memcpy ((void (*)(void *, const void *, uint32_t))FN(0x080c8d0c))
#define fw_get ((int (*)(const void *, int))FN(0x08093e9c))
#define fw_set ((void (*)(void *, int, int))FN(0x08093ecc))
#define fw_f_stat ((int (*)(const char *, void *))FN(0x0808724a))
#define fw_wdg ((void (*)(void *))FN(0x080469c4))              /* the disk task's watchdog stamp */
#define fw_mod_get ((int (*)(const void *, uint32_t, void *))FN(0x08094a30))
#define fw_slice_get ((int (*)(const void *, uint32_t, void *))FN(0x08093c9e))
#define fw_slices_copy ((void (*)(void *, const void *))FN(0x08093e16))
#define fw_slices_clear ((void (*)(void *))FN(0x08093c98))
#define fw_slice_add ((void (*)(void *, uint32_t))FN(0x08093cca))
#define fw_type_defaults ((void (*)(void *, const uint8_t *))FN(0x08093f20))
#define fw_cell_reset ((void (*)(void *, const uint8_t *))FN(0x08094a1c))
#define fw_cstr ((const char *(*)(const void *))FN(0x080460ba))
#define fw_empty ((int (*)(const void *))FN(0x08046070))
#define fw_str_set ((void (*)(void *, const char *))FN(0x0804607c))
#define fw_str_copy ((void (*)(void *, const void *))FN(0x0804609e))
#define fw_str_clear ((void (*)(void *))FN(0x08046034))
#define fw_abs ((void (*)(char *, void *, const char *))FN(0x08091614))   /* a name of this project -> its whole path */
#define fw_rel ((void (*)(char *, void *, const char *))FN(0x0809170c))   /* the reverse */
#define fw_doc ((void (*)(void *, int, int))FN(0x0804ac6c))    /* tinyxml2's document, 0x16c bytes */
#define fw_doc_end ((void (*)(void *))FN(0x080499d0))
#define fw_doc_read ((int (*)(const char *, void *, uint32_t, void *))FN(0x080971cc))
#define fw_child ((void *(*)(void *, const char *))FN(0x08049ea4))        /* the first child element (name 0: any) */
#define fw_next ((void *(*)(void *, const char *))FN(0x08049f10))
#define fw_attr ((void *(*)(void *, const char *))FN(0x0804a4c4))
#define fw_attr_int ((int (*)(void *, int *))FN(0x0804a03c))
#define fw_attr_str ((const char *(*)(void *, const char *, int))FN(0x0804a66c))
#define fw_cell_params ((void (*)(void *, void *))FN(0x08095910))
#define fw_pad_reset ((void (*)(uint8_t *, const void *))FN(0x0809dfa0))
#define fw_pad_cell ((uint8_t *(*)(uint8_t *, const void *))FN(0x08098d0c))
#define fw_pad_status ((uint8_t *(*)(uint8_t *, const void *))FN(0x0809a778))
#define fw_src_load ((void (*)(void *, uint32_t, const char *, int, int, void *))FN(0x0804c310))
#define fw_asset_load ((void (*)(uint8_t *, uint8_t *))FN(0x0809b044))
#define fw_pad_post ((void (*)(uint8_t *, int, int))FN(0x08099200))
#define fw_mods_post ((void (*)(uint8_t *, const void *))FN(0x0809a538))
#define fw_app_msg ((void (*)(uint8_t *, const void *))FN(0x080a1718))
#define fw_param ((void (*)(void *, uint32_t, int, int, int, int))FN(0x0804c59c))
#define fw_pad_clear ((void (*)(void *, uint32_t, int))FN(0x0804c664))   /* message 0x40: its voices stop, every parameter
                                                                            of it (the mute too) as at the start */
#define fw_note_on ((void (*)(void *, uint32_t, int, int, int))FN(0x0804c61c))
#define fw_note_off ((void (*)(void *, uint32_t, int, int, int))FN(0x0804c5d4))
#define fw_event ((int (*)(const void *, uint32_t, void *))FN(0x08063d08))              /* a sequence's note i */
#define fw_tick_sample ((void (*)(int64_t *, const void *, const int64_t *))FN(0x0804d798))   /* a tick's sample */
#define fw_post ((void (*)(const uint8_t *, const void *))FN(0x080518dc))               /* onto the block's messages */

#define WDG ((void *)0x2400a584u)
#define AUDIO_BLOCKS (*(volatile uint32_t *)0x2400a58cu)
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN (1u << 28)
#define DMB() __asm__ volatile("dmb" ::: "memory")

/* the disk object: the load block, the read buffer, its command queue (seq index, 16 slots of 0x10, the kind at + 4) */
#define LOAD_BLOCK (*(uint8_t *const *)(DISK + 0x2bc))
#define READ_BUF (*(void *const *)(DISK + 0x2b0))
#define READ_SIZE (*(const uint32_t *)(DISK + 0x2b4))
#define CMD_RD (*(const volatile uint32_t *)(DISK + 0x120))
#define CMD_WR (*(const volatile uint32_t *)(DISK + 0x124))
#define CMD_KIND(i) (*(const volatile uint8_t *)(DISK + 0x24 + ((i) & 15u) * 0x10u))
#define CMD_LOAD 0x22u
/* the streamer's queue of WAV work (the same object as ENG) */
#define WORK_RD (*(const volatile uint32_t *)(ENG + 0x7c48))
#define WORK_WR (*(const volatile uint32_t *)(ENG + 0x7c4c))

/* names in stock's flash (savexml.inc) */
#define STR(a) ((const char *)(a))
#define S_DOCUMENT STR(0x080ceb50)
#define S_SESSION STR(0x080cf1b4)
#define S_CELL STR(0x080cf204)
#define S_ROW STR(0x080cf11c)
#define S_COLUMN STR(0x080cf120)
#define S_LAYER STR(0x080cf128)
#define S_FILENAME STR(0x080cf1cc)
#define S_SLICES STR(0x080cf1f4)
#define S_SLICE STR(0x080cb1cc)
#define S_POS STR(0x080cbde0)
#define S_TYPE STR(0x080cc1b0)

/* a pad's cell: the settings store {entries + 4, type + 8, count + 0xa, cap + 0xc}, the MOD slots {+ 0x10, count + 0x14,
   12 bytes each}, the WAV's name + 0x18, its frames, the slices + 0x28. A zone: the store, the name + 0x10, 12 bytes */
#define T_SAMPLE 3u
#define T_EMPTY 0x4cu       /* "samtempl": an empty pad, an Oscillator, a Wavetable */
#define T_ASSET 1u
#define CELL_NAME 0x18
#define CELL_SLICES 0x28
#define N_ASSETS 0x240
#define ASSET_NAME 0x10
#define BLOCK_ASSET(d, i) ((d) + 0x1838 + (i) * 0x28)
#define APP_ASSET(i) (APP + 0x3078 + (i) * 0x28)
#define APP_CHANGED 0x8cc4  /* app: the project has changes */
#define P_RES 0x11          /* Resonance, 0..1000 */
#define P_SATUR 0xdb        /* Saturation */
#define P_OUT 0x95          /* Output: Out1..3, then their L and R alone */
#define OUT_LAST 8u
#define P_LAUNCH 0x93       /* Launch Mode: 0 Trigger, 1 Gate, 2 Toggle */
#define GATE 1
#define P_CELLMODE 0x8b     /* 0 Sample, 1 Clip, 2 Slicer, 3 Granular */
#define P_LOOPS 0x8e        /* a Slicer's Loop */
#define P_MULTI 0xea
#define P_OSC 0x13d
#define P_WT 0x18b
#define P_ZROW 0xe8         /* a zone's pad */
#define P_ZCOL 0xe9
#define APP_FX34(k) (APP + 0x2fc0 + (3u + (k)) * 0x18u)     /* the FX cells of FX 3 and FX 4: every pad's send to them */
#define SEND_MAX 1000
#define ENG_MUTE 100        /* the engine's mute of a pad (the app's message 0x44 sets it) */

#define CF_FADE 7u          /* audio blocks: the mute's own ramp takes 3 (8 ms), a time-stretched Clip's last grain 6 */
#define CF_FADE_RING 48u    /* ... and what rings behind the mute: Saturation's DC blocker -70 dB, a filter at full Resonance -45 dB */
#define PATH_MAX 256

enum { P_IDLE, P_BEGIN, P_FADE, P_CLOSE, P_READ };
struct cf {                                     /* in the SL_CLIP part of the state (zeroed when it is taken) */
    volatile uint8_t phase;
    volatile uint8_t full;                      /* the load block holds a clip (cf_snap's or cf_read's) */
    uint8_t id;                                 /* row << 4 | col */
    uint8_t play, muted, gate;                  /* the old pad's: it sounded, it was muted, Gate */
    uint8_t armed;                              /* ... launched while the transport stands: silent until PLAY */
    uint8_t passed;
    uint32_t t0;                                /* AUDIO_BLOCKS at the fade's end */
    uint32_t wait[2];                           /* the wait for the disk task: WORK_WR, then SL_PASS, as they were */
    uint32_t zones;                             /* the clip's zones */
    volatile uint32_t bars;                     /* SL_BARS: bit row * 4 + col: a note is due at the next bar */
    uint32_t src[16];                           /* ... if the pad still holds this source */
    int32_t send[2];                            /* the clip's FX 3 / FX 4 sends, with the load block (full) */
    volatile uint32_t lanes;                    /* its takes got lanes the pad may not have claimed yet */
    uint32_t taps;                              /* GUI. SL_TAPS: bit row * 4 + col: a Clip launched by clip_start waits for its
                                                   Launch Quant (src[] as above): it counts as sounding for the next load */
    uint32_t t_tap;                             /* ... AUDIO_BLOCKS then */
};
_Static_assert(__builtin_offsetof(struct cf, bars) == SL_BARS - SL_CLIP, "saveload.h: SL_BARS");
_Static_assert(__builtin_offsetof(struct cf, taps) == SL_TAPS - SL_CLIP, "saveload.h: SL_TAPS");
#define TAP_WAIT 4096u      /* audio blocks, 11 s: a launch taken back by a finger is forgotten after that */
_Static_assert(sizeof(struct cf) <= SL_PASS - SL_CLIP, "struct cf outgrew its place (saveload.h)");
struct key {
    uint32_t tag;
    uint16_t pad, _r;
};
struct mod {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _p;
};

int eqx_cell_b2(void *cell, uint8_t *store);   /* eqx.c: the loader's MOD slots and slice Directions of a <cell> */
uint8_t *j3_block_b2(void);
static inline uint32_t eng_id(unsigned id) { return (id >> 4) << 8 | (id & 15u); }
static inline unsigned bit_of(unsigned id) { return (id >> 4 & 3u) * 4u + (id & 3u); }
unsigned fx34_send_id(unsigned q);             /* fx34.c */
void fx34_send_set(unsigned q, unsigned fx4, int v);

/* ---- clipfile.c */
extern const char clip_send_name[2][8];
struct cf *cf_of(int take);
int clip_send(unsigned id, unsigned k);                     /* the pad's send to FX 3 (k 0) or FX 4 (1) */
int clip_multi(const uint8_t *cell);
int clip_empty(const uint8_t *cell);                             /* nothing on it: no WAV, no Oscillator, no Wavetable */
void clip_reset(uint8_t *cell);                                  /* a pad's cell of the load block: an empty pad */
void clip_zones_reset(uint8_t *d);                               /* the load block's zones: none */
void clip_cell_copy(uint8_t *to, const uint8_t *from);           /* as stock's PASTE, field by field */
void clip_zone_copy(uint8_t *to, const uint8_t *from, int row, int col);
void clip_path(uint8_t *str, void (*fix)(char *, void *, const char *));   /* fw_abs / fw_rel on a name */
int clip_slot_free(const uint8_t *a);
int clip_slot_of(const uint8_t *a, int row, int col);            /* a zone of pad (row, col) */
void clip_write_pad(void *prn, uint8_t *cell, int row, int col, const int32_t send[2]);   /* disk: its <cell> */
void clip_write_zone(void *prn, uint8_t *a, int row);
int clip_is(const char *s, const char *t);
int clip_wav(const char *name, struct sl_res *r);                /* disk: is the WAV there? SL_E_CARD: the card itself. The
                                    first that is not: its name in r; every one counted in r->more */
void clip_read_rest(void *el, uint8_t *cell, int32_t send[2]);   /* disk: the sends, the slices, then the MOD slots */
unsigned clip_seq_pads(void);                                    /* the pads (bit row * 4 + col) a playing sequence plays */
void clip_wait_disk(uint32_t wait[2], uint8_t *passed);          /* from here on ... */
int clip_disk_done(uint32_t wait[2], uint8_t *passed);           /* ... has the disk task done all the WAV work queued? */
void clip_mute(unsigned id, int on);                             /* the app's own: the engine's parameter and the pad's flag */
int clip_project_waits(void);                                    /* a project load is queued */
int clip_rings(const uint8_t *cell);                             /* it sounds on behind its mute: the longer fade */
void clip_take_out(unsigned id);                                 /* the pad emptied, silent (its mute stays on) */
void clip_put_cell(unsigned id, const uint8_t *cell, const int32_t send[2]);   /* its settings, WAV and sends */
void clip_put_zone(uint8_t *to, const uint8_t *from, int row, int col);        /* a zone, loaded */
void clip_put_post(unsigned id);                                 /* ... and all of it to the engine */
int clip_launched(const uint8_t *cell);
int clip_playing(void);
int clip_goes_on(unsigned id, int play, int gate, int armed);    /* the new pad starts because the old one sounded (unless
                                    a sequence plays it: clip_seq_pads) */
unsigned clip_waits(struct cf *c, unsigned pads);                /* GUI: which of these pads a load has started and still wait
                                    for their bar or Launch Quant: no more now */
void clip_start(struct cf *c, unsigned id);                      /* by a tap (its launch), or at the next bar (SL_BARS) */
void clip_lanes(void);                                           /* the LIVE REC lanes read: claimed by the cells that name
                                    them, the others freed */
/* ---- clipgrp.c */
int cg_in_block(void);                                           /* the 16 pads of a .clipgrp are being exchanged */
#endif
