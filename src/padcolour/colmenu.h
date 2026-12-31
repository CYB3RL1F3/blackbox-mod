/* COLOR's menu (colmenu.c), kept in saveload_ui.c's state and put up by its box. GUI task, flash bank 2. */
#ifndef COLMENU_H
#define COLMENU_H
#include <stdint.h>

#define CM_ROWS 3
#define CM_COLS 7                  /* Auto and the 20 colours */
#define CM_PITCH_X 44
#define CM_PITCH_Y 38
#define CM_TITLE 30
#define CM_HEIGHT (CM_TITLE + 2 + CM_ROWS * CM_PITCH_Y - 2)   /* over the buttons, the edges between them left out */

struct colmenu {
    uint8_t *view;                 /* the page it is on; its knobs are the menu's while held is 1 */
    uint16_t id;                   /* the pad, row << 4 | col, the sequence 0x100 | row << 4 | col */
    uint8_t held;
    uint8_t was;                   /* its colour (0 Auto, 1..20) ... */
    uint8_t at;                    /* ... and the one chosen */
    uint8_t moved;                 /* by a finger or a knob */
    uint8_t out;                   /* a finger went down beside the box */
    uint8_t _r;
    uint32_t knob[6];              /* stock's stepper: the choice as the knobs move it */
    int32_t step[4];               /* the four knobs' own steps, put back at the end */
};

void cm_open(struct colmenu *c, uint8_t *view, unsigned id);
void cm_hold(struct colmenu *c);            /* the box is up: the page's knobs are the menu's */
void cm_close(struct colmenu *c);           /* ... the page's again. As often as one likes */
int cm_frame(struct colmenu *c);            /* once a frame: 1 = to be drawn again */
int cm_touch(struct colmenu *c, const int32_t *box, const int32_t *pt, int down);   /* 1 = to be drawn again */
void cm_draw(const struct colmenu *c, const int32_t *box, const char *name, void *canvas);
void cm_apply(const struct colmenu *c);     /* YES */

#endif
