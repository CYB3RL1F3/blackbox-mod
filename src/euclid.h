#include <stdint.h>
#define EU_MAXN 256
struct eu_ring  { uint32_t hit[EU_MAXN / 32]; uint8_t colour; uint8_t shown; uint8_t pad; uint8_t spare; };
                /* hit: bit (i & 31) of hit[i >> 5] = step i (0-based) has an event in the shown pattern's loop;
                   colour: the pad's colour as padcolour.c resolves it for drawing (CLUT idle index, 34..53 or Auto's);
                   shown: 1 = draw this ring; pad: 0..15 */
struct eu_scene { uint16_t n; uint16_t cursor; int16_t play; uint8_t cur; uint8_t circles; uint8_t full;
                  uint8_t rt; uint8_t spare[2]; int16_t rot; struct eu_ring ring[16];
                  char name[16]; char type[24]; char len[16];
                  uint32_t rt_hit[EU_MAXN / 32]; };
                /* n 1..256; cursor 0..n-1; play -1 = stopped; cur 0..15; circles 1 = v5, 0 = v7; full 1 = FULL;
                   rot = derived rotation of the current ring; name/type/len = the panel's texts, prepared by core;
                   rt 1 = rt_hit holds the current ring's ratcheted steps (bits as hit[]; ratchet.h), 0 = none (rt_hit
                   is then never read: the first 648 bytes are the whole scene) */
void eu_palette(void);                       /* renderer: load the extra CLUT shades (eu_draw calls it first) */
void eu_draw(const struct eu_scene *s);      /* renderer: full redraw of the roll box y 58..239 */
int  eu_hit(const struct eu_scene *s, int x, int y, int *pad, int *step);
                /* renderer: top-down screen coords; 1 = a dot (pad, step set), 2 = the "Step N" line, 0 = none */
