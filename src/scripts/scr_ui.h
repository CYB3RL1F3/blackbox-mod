/*
 * SCRIPT's screens (2.13; the project's scripts: scr.h). GUI task, flash bank 2: without it SCRIPT is in no list.
 *
 *   seqpage.c      the MOD page: SCRIPT in the Source lists, the Script row under a Source that says it
 *   scr_ui.c       that row (its name, its warning sign, a press or a turn on it), the way to the browser and back, the
 *                  error box
 *   saveload_ui.c  the browser on the .ts and .js files, "Loading script"
 */
#ifndef SCR_UI_H
#define SCR_UI_H
#include <stdint.h>
#include "scripts/scr.h"
#include "liverec/liverec.h"

#define MOD_SLOTS 3u               /* a MOD page's */
#define SCRIPT_NAME 11u            /* characters of a script's name on its row: the sign has its place beside them */

/* The Script rows of the MOD page on the screen, behind liverec_ui.c's own in the bytes liverec.h has for the rows */
struct script_rows {
    const char *name[MOD_SLOTS];   /* slot k's row is a list of this one name, */
    char text[MOD_SLOTS][SCRIPT_NAME + 1u];
    uint8_t state[MOD_SLOTS];      /* .. made for the script in this state (SCR_*) */
    uint8_t home;                  /* the MOD page that comes next is the one the browser was opened from */
};
_Static_assert(LR_UI_ROWS % 4u == 0 && LR_UI_ROWS + sizeof(struct script_rows) <= sizeof(((struct lr_state *)0)->ui),
               "liverec.h has room for the Script rows");

/* The rows' state, in the J3 block */
static inline __attribute__((always_inline)) struct script_rows *script_rows(uint8_t *block)
{
    return (struct script_rows *)(void *)(((struct lr_state *)(void *)(block + J3_LREC))->ui + LR_UI_ROWS);
}

/* What the browser was opened for, and where it was left: in saveload.h's block, at SL_SCRIPT */
struct script_choice {
    uint16_t cell, target;         /* the MOD page: its cell, its setting, */
    uint8_t slot, row;             /* .. the slot of the row that was pressed, the row, */
    uint8_t screen, before;        /* .. its screen, the one BACK takes it to */
    int32_t scrolled;              /* .. how far its rows were scrolled */
    int8_t number;                 /* the script chosen, -1: none */
    uint8_t under_way;             /* .. it was loading before, for another slot */
    uint8_t known;                 /* the browser has been used: folder[], and the entry it was left on */
    char folder[256], entry[64];
};

/* ---- scr_ui.c, for the MOD page (seqpage.c) */
const char *const *scru_name(uint8_t *block, unsigned slot, uint32_t code);    /* its row's one name, for this code */
void scru_dress(uint8_t *row);                     /* this row widget can have the sign, and answers a press */
void scru_turned(uint8_t *row);                    /* the value's encoder has turned on this row: a Script row opens
                                                      the browser */
const struct script_choice *scru_arrive(uint8_t *block, uint8_t *view);        /* script_rows.home: the page is again
                                                      as it was left. What was chosen on it */

/* ---- scr_ui.c, for the browser (saveload_ui.c) */
int scru_is_script(const char *file);              /* .ts, .js; not .d.ts: types for the computer's editor */
void scru_sift(void);                              /* a folder's list has come: its other files go */
const char *scru_choose(const char *path);         /* this file: 0, it loads, or the words why not */
enum { SCRIPT_LOADS, SCRIPT_THERE, SCRIPT_GONE };  /* .. it still does; it has ended, well or not; a project comes */
unsigned scru_loads(void);
void scru_drop(void);                              /* the browser is left while it loads: nothing was chosen */
void scru_home(void);                              /* back to the MOD page */

/* ---- scr_ui.c: once a frame while there is a script (scr_block) */
void scru_frame(void);

/* ---- saveload_ui.c, for scr_ui.c */
void slu_script_browser(void);
int slu_free(void);                                /* a message can come up now: none is there, no question is asked */
void slu_script_error(const char *file, const char *why);
#endif
