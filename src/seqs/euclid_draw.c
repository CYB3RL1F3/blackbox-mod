/*
 * The EUCLID editor's drawing (flash bank 2, GUI task only): eu_palette, eu_draw and eu_hit (euclid.h). Original
 * 1010music Blackbox, firmware 3.1.9. Leaf code: it calls only stock's own functions at their fixed addresses (the fill,
 * the text call, the DMA2D's CLUT load) and its own, never the cave, memset or memcpy (test_bank2.py).
 *
 * THE BOX. The piano roll's box, 320 x 182 at the bottom of the screen: rows 58..239 counted from the top. Every draw
 * paints it whole: one fill (stock's, colour 2, opaque: a partial frame's layer then hides the last full frame's
 * rings), then direct L8 pixel writes. Coordinates here count from the top: the frame's surface (GUI + 0x274, 320 x
 * 240, format 5, orientation 1) keeps buffer row r at screen row r. Nothing is written outside the box: the rings, the
 * polygons, the hand and the ticks stay within 89 px of the centre (92, 149), i.e. columns 3..181 and rows 60..238;
 * the small shapes around a dot (radius 5 at most, 92 px from the centre) are clipped to rows 58..239 and reach columns
 * 0..184; the panel's texts start at column 190.
 *
 * THE SURFACE IS ONLY EVER WRITTEN, NEVER READ, as stock's set-pixel does. The surface is in SDRAM, MPU region 8
 * (0xC0000000, 64 MB, RASR 0x13030033: TEX 0, C 1, B 1 = write-back, no write-allocate, set at boot by 0x08078d06), so
 * a line comes into the D-cache only through a read: stores go to memory, and the DMA2D's clear, fill and conversion of
 * the same surface never meet a stale cache line.
 *
 * THE RINGS (the owner's v5 / v7 reference, e26/mock/euclid_rings_hdr.py): one ring per shown pad (euclid.h: ring[] in
 * pad order, pad 1 innermost), centred at (92, 149), radii from 13 to 87 (spacing 74 / (rings - 1), 14 at most, the
 * outer ring kept at 87). Step 1 at 12 o'clock, clockwise; step i at angle i x 4096 / n (rounded) of a 4096-step turn,
 * from a quarter-wave sine table (Q15), x = 92 + round(R sin), y = 149 - round(R cos), rounded half away from 0.
 *  - other rings: guide circle in grey 25 when the option is on (v5), none when off (v7); polygon (hits joined in step
 *    order) in the pad colour's dark shade; hits as radius-2 discs in the pad's colour;
 *  - the current ring, drawn over the others: white circle; polygon in the pad's colour; hits as radius-3 discs in the
 *    colour's light tint with a white edge; the cursor as a white circle of radius 5 around its step;
 *  - empty steps: 1 px grey (9) points; a hit under the playhead: a circle 2 px out in the pad's playing shade;
 *  - a ratcheted step of the current ring (2.6, the scene's rt / rt_hit): a hole in the box's colour (2) at its centre,
 *    a plus in a dot, the centre pixel of a 3 x 3 square, the middle pixel of a tick;
 *  - the playhead: a white hand from the centre to radius 89 (none when stopped); a white centre dot (radius 2);
 *  - dense rings (dot pitch 2 pi R / n): under 5 px the hits are 3 x 3 squares (the one playing in the playing shade, the
 *    cursor radius 3); under 3 px they are radial ticks (5 px, 3 px when the rings are under 7 px apart) and the empty
 *    steps are not drawn.
 * Circles and discs: the midpoint circle (x = r, y = 0, d = 1 - r); lines: Bresenham (err = dx + dy). The Python model
 * in test_euclid_draw.py draws the same pixels in the same order.
 *
 * THE PANEL (x 190, small font): "Pad N: name" (core's name; a name that already begins "Pad " is drawn as it is) and
 * the pattern (1 / 0, groups of 8, n <= 32) in the pad's colour, the type (core's text; a bare "E(k,n)" gets
 * " rot +r" from rot), "Step N: on / off" (the tap target eu_hit answers 2 for), the length line (core's text), the
 * knob legend, "FULL" in red. Glyphs: stock's small font (the text call FUN_0808f23c's font, its per-glyph
 * FUN_0808f158 and set-pixel FUN_0808f524 for this surface), written here a glyph row at a time: the same pixels, about
 * a fifth of stock's instructions (test_euclid_draw.py holds them against stock's call); any other font width goes to
 * stock's call.
 *
 * THE SHADES: 42 CLUT entries after padcolour.c's 34..73. No screen draws an index above 73 but the boot splash's view
 * (screens 1 / 7: its graphic, 34..255, with its own 256-entry load each time it is drawn); theme.c loads 0..33,
 * padcolour.c 0..73 (test_euclid_draw.py). 74..93 the dark shade (x 90 / 256) of idle shades 34..53, 94..113 their light
 * tint (+ (255 - v) x 115 / 256; both eu_shade below), 114 / 115 Auto's (stock 5, whatever the theme makes it).
 * eu_palette reads the DMA2D's two CLUTs back (idle) and, when they do not hold the shades, loads 0..115 for both layers
 * with stock's sequence (theme.c), built in the box's first rows (the draw that follows paints over them; a load inside
 * a draw, as splash.c's); eu_draw calls it first, so a theme change or a splash refreshes them on the next draw.
 */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

#include <stdint.h>
#include "seqs/euclid.h"
#include "padcolour/padcolour_table.inc"   /* padcol_argb: the shades 34..73, as padcol_draw.c loads them */

#define FN(addr) ((addr) | 1u)
typedef void (*fill_fn)(const int32_t *rect, int colour, void *surf);
typedef void (*text_fn)(const char *t, const int32_t *rect, int colour, void *surf);
typedef int (*clut_cfg_fn)(void *dma2d, const volatile uint32_t *clut, int mode, int size, int layer);
typedef int (*clut_on_fn)(void *dma2d, int layer);
typedef int (*dma_wait_fn)(void *dma2d, uint32_t ms);
#define fw_fill     ((fill_fn)FN(0x0808ea22))
#define fw_text     ((text_fn)FN(0x0808f23c))
#define fw_clut_cfg ((clut_cfg_fn)FN(0x0807af64))
#define fw_clut_on  ((clut_on_fn)FN(0x0807ab8c))
#define fw_dma_wait ((dma_wait_fn)FN(0x0807abc2))
#define DMA2D_HANDLE ((void *)(0x24001facu + 0xa8u))
#define DCCMVAC     (*(volatile uint32_t *)0xe000ef68u)
#define PALETTE     ((const volatile uint32_t *)0x24000000u)
#define FG_CLUT     ((const volatile uint32_t *)0x52001400u)
#define BG_CLUT     ((const volatile uint32_t *)0x52001800u)
#define GUI_PTR     (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_SURFACE 0x274u
#define SMALL_FONT  ((const struct eu_font *)0x240000d0u)   /* the text call's font (literal @0x0808f2ac) */

#define W 320
#define BOX_Y0 58
#define BOX_Y1 239
#define CX 92
#define CY 149
#define R_OUT 87
#define R_IN 13
#define R_HAND 89
#define SP_MAX 14
#define PANEL_X 190
#define PANEL_W 130
#define HIT_R2 36                 /* a tap within 6 px of a step's position */

#define C_BG 2
#define C_TEXT 3
#define C_AUTO 5
#define C_FULL 6
#define C_DIM 9
#define C_WHITE 15
#define C_GUIDE 25
#define C_IDLE 34
#define C_PLAY 54
#define EU_DARK 74
#define EU_LIGHT 94
#define EU_AUTO_DARK 114
#define EU_AUTO_LIGHT 115
#define EU_SHADES 42
#define EU_CLUT 116

struct eu_surf { uint8_t *buf; uint16_t w, h; uint8_t fmt, orient; };
struct eu_font { const uint8_t *bits; uint16_t w, h; };

/* sin(k x pi / 2048) x 32768, k = 0..1024 */
static const uint16_t eu_sin[1025] = {
    0, 50, 101, 151, 201, 251, 302, 352, 402, 452, 503, 553, 603, 653, 704, 754,
    804, 854, 905, 955, 1005, 1055, 1106, 1156, 1206, 1256, 1307, 1357, 1407, 1457, 1507, 1558,
    1608, 1658, 1708, 1758, 1809, 1859, 1909, 1959, 2009, 2060, 2110, 2160, 2210, 2260, 2310, 2360,
    2411, 2461, 2511, 2561, 2611, 2661, 2711, 2761, 2811, 2861, 2912, 2962, 3012, 3062, 3112, 3162,
    3212, 3262, 3312, 3362, 3412, 3462, 3512, 3562, 3612, 3662, 3712, 3762, 3812, 3861, 3911, 3961,
    4011, 4061, 4111, 4161, 4211, 4260, 4310, 4360, 4410, 4460, 4510, 4559, 4609, 4659, 4709, 4758,
    4808, 4858, 4907, 4957, 5007, 5057, 5106, 5156, 5205, 5255, 5305, 5354, 5404, 5453, 5503, 5553,
    5602, 5652, 5701, 5751, 5800, 5850, 5899, 5948, 5998, 6047, 6097, 6146, 6195, 6245, 6294, 6343,
    6393, 6442, 6491, 6541, 6590, 6639, 6688, 6737, 6787, 6836, 6885, 6934, 6983, 7032, 7081, 7130,
    7180, 7229, 7278, 7327, 7376, 7425, 7473, 7522, 7571, 7620, 7669, 7718, 7767, 7816, 7864, 7913,
    7962, 8011, 8059, 8108, 8157, 8206, 8254, 8303, 8351, 8400, 8449, 8497, 8546, 8594, 8643, 8691,
    8740, 8788, 8836, 8885, 8933, 8982, 9030, 9078, 9127, 9175, 9223, 9271, 9319, 9368, 9416, 9464,
    9512, 9560, 9608, 9656, 9704, 9752, 9800, 9848, 9896, 9944, 9992, 10040, 10088, 10135, 10183, 10231,
    10279, 10326, 10374, 10422, 10469, 10517, 10565, 10612, 10660, 10707, 10755, 10802, 10850, 10897, 10945, 10992,
    11039, 11087, 11134, 11181, 11228, 11276, 11323, 11370, 11417, 11464, 11511, 11558, 11605, 11652, 11699, 11746,
    11793, 11840, 11887, 11934, 11980, 12027, 12074, 12121, 12167, 12214, 12261, 12307, 12354, 12400, 12447, 12493,
    12540, 12586, 12633, 12679, 12725, 12772, 12818, 12864, 12910, 12957, 13003, 13049, 13095, 13141, 13187, 13233,
    13279, 13325, 13371, 13417, 13463, 13508, 13554, 13600, 13646, 13691, 13737, 13783, 13828, 13874, 13919, 13965,
    14010, 14056, 14101, 14146, 14192, 14237, 14282, 14327, 14373, 14418, 14463, 14508, 14553, 14598, 14643, 14688,
    14733, 14778, 14823, 14867, 14912, 14957, 15002, 15046, 15091, 15136, 15180, 15225, 15269, 15314, 15358, 15402,
    15447, 15491, 15535, 15580, 15624, 15668, 15712, 15756, 15800, 15844, 15888, 15932, 15976, 16020, 16064, 16108,
    16151, 16195, 16239, 16282, 16326, 16369, 16413, 16456, 16500, 16543, 16587, 16630, 16673, 16717, 16760, 16803,
    16846, 16889, 16932, 16975, 17018, 17061, 17104, 17147, 17190, 17233, 17275, 17318, 17361, 17403, 17446, 17488,
    17531, 17573, 17616, 17658, 17700, 17743, 17785, 17827, 17869, 17911, 17953, 17995, 18037, 18079, 18121, 18163,
    18205, 18247, 18288, 18330, 18372, 18413, 18455, 18496, 18538, 18579, 18621, 18662, 18703, 18745, 18786, 18827,
    18868, 18909, 18950, 18991, 19032, 19073, 19114, 19155, 19195, 19236, 19277, 19317, 19358, 19399, 19439, 19479,
    19520, 19560, 19601, 19641, 19681, 19721, 19761, 19801, 19841, 19881, 19921, 19961, 20001, 20041, 20081, 20120,
    20160, 20200, 20239, 20279, 20318, 20357, 20397, 20436, 20475, 20515, 20554, 20593, 20632, 20671, 20710, 20749,
    20788, 20827, 20865, 20904, 20943, 20981, 21020, 21059, 21097, 21136, 21174, 21212, 21251, 21289, 21327, 21365,
    21403, 21441, 21479, 21517, 21555, 21593, 21631, 21668, 21706, 21744, 21781, 21819, 21856, 21894, 21931, 21968,
    22006, 22043, 22080, 22117, 22154, 22191, 22228, 22265, 22302, 22339, 22375, 22412, 22449, 22485, 22522, 22558,
    22595, 22631, 22668, 22704, 22740, 22776, 22812, 22848, 22884, 22920, 22956, 22992, 23028, 23064, 23099, 23135,
    23170, 23206, 23241, 23277, 23312, 23348, 23383, 23418, 23453, 23488, 23523, 23558, 23593, 23628, 23663, 23697,
    23732, 23767, 23801, 23836, 23870, 23905, 23939, 23973, 24008, 24042, 24076, 24110, 24144, 24178, 24212, 24246,
    24279, 24313, 24347, 24380, 24414, 24448, 24481, 24514, 24548, 24581, 24614, 24647, 24680, 24713, 24746, 24779,
    24812, 24845, 24878, 24910, 24943, 24976, 25008, 25041, 25073, 25105, 25138, 25170, 25202, 25234, 25266, 25298,
    25330, 25362, 25394, 25425, 25457, 25489, 25520, 25552, 25583, 25615, 25646, 25677, 25708, 25739, 25771, 25802,
    25833, 25863, 25894, 25925, 25956, 25986, 26017, 26048, 26078, 26108, 26139, 26169, 26199, 26229, 26259, 26290,
    26320, 26349, 26379, 26409, 26439, 26468, 26498, 26528, 26557, 26586, 26616, 26645, 26674, 26704, 26733, 26762,
    26791, 26820, 26848, 26877, 26906, 26935, 26963, 26992, 27020, 27049, 27077, 27105, 27133, 27162, 27190, 27218,
    27246, 27273, 27301, 27329, 27357, 27384, 27412, 27440, 27467, 27494, 27522, 27549, 27576, 27603, 27630, 27657,
    27684, 27711, 27738, 27765, 27791, 27818, 27844, 27871, 27897, 27924, 27950, 27976, 28002, 28028, 28054, 28080,
    28106, 28132, 28158, 28183, 28209, 28234, 28260, 28285, 28311, 28336, 28361, 28386, 28411, 28436, 28461, 28486,
    28511, 28536, 28560, 28585, 28610, 28634, 28658, 28683, 28707, 28731, 28755, 28779, 28803, 28827, 28851, 28875,
    28899, 28922, 28946, 28970, 28993, 29016, 29040, 29063, 29086, 29109, 29132, 29155, 29178, 29201, 29224, 29247,
    29269, 29292, 29314, 29337, 29359, 29381, 29404, 29426, 29448, 29470, 29492, 29514, 29535, 29557, 29579, 29600,
    29622, 29643, 29665, 29686, 29707, 29729, 29750, 29771, 29792, 29813, 29833, 29854, 29875, 29895, 29916, 29936,
    29957, 29977, 29997, 30018, 30038, 30058, 30078, 30098, 30118, 30137, 30157, 30177, 30196, 30216, 30235, 30254,
    30274, 30293, 30312, 30331, 30350, 30369, 30388, 30407, 30425, 30444, 30462, 30481, 30499, 30518, 30536, 30554,
    30572, 30590, 30608, 30626, 30644, 30662, 30680, 30697, 30715, 30732, 30750, 30767, 30784, 30801, 30819, 30836,
    30853, 30869, 30886, 30903, 30920, 30936, 30953, 30969, 30986, 31002, 31018, 31034, 31050, 31067, 31082, 31098,
    31114, 31130, 31146, 31161, 31177, 31192, 31207, 31223, 31238, 31253, 31268, 31283, 31298, 31313, 31328, 31342,
    31357, 31372, 31386, 31400, 31415, 31429, 31443, 31457, 31471, 31485, 31499, 31513, 31527, 31540, 31554, 31568,
    31581, 31594, 31608, 31621, 31634, 31647, 31660, 31673, 31686, 31699, 31711, 31724, 31737, 31749, 31761, 31774,
    31786, 31798, 31810, 31822, 31834, 31846, 31858, 31870, 31881, 31893, 31904, 31916, 31927, 31938, 31950, 31961,
    31972, 31983, 31994, 32005, 32015, 32026, 32037, 32047, 32058, 32068, 32078, 32088, 32099, 32109, 32119, 32129,
    32138, 32148, 32158, 32167, 32177, 32186, 32196, 32205, 32214, 32224, 32233, 32242, 32251, 32259, 32268, 32277,
    32286, 32294, 32303, 32311, 32319, 32328, 32336, 32344, 32352, 32360, 32368, 32376, 32383, 32391, 32398, 32406,
    32413, 32421, 32428, 32435, 32442, 32449, 32456, 32463, 32470, 32477, 32483, 32490, 32496, 32503, 32509, 32515,
    32522, 32528, 32534, 32540, 32546, 32551, 32557, 32563, 32568, 32574, 32579, 32585, 32590, 32595, 32600, 32605,
    32610, 32615, 32620, 32625, 32629, 32634, 32638, 32643, 32647, 32651, 32656, 32660, 32664, 32668, 32672, 32675,
    32679, 32683, 32686, 32690, 32693, 32697, 32700, 32703, 32706, 32709, 32712, 32715, 32718, 32721, 32723, 32726,
    32729, 32731, 32733, 32736, 32738, 32740, 32742, 32744, 32746, 32748, 32749, 32751, 32753, 32754, 32756, 32757,
    32758, 32759, 32760, 32761, 32762, 32763, 32764, 32765, 32766, 32766, 32767, 32767, 32767, 32768, 32768, 32768,
    32768,
};

/* ---- the surface, the shades ---- */

static struct eu_surf *surface(void)
{
    uint8_t *gui = GUI_PTR;
    if (!gui)
        return 0;
    struct eu_surf *s = (struct eu_surf *)(gui + GUI_SURFACE);
    if (!s->buf || ((uint32_t)s->buf & 3u) || s->fmt != 5 || s->orient != 1 || s->w != W || s->h != 240)
        return 0;                                   /* not the surface this was written for */
    return s;
}

static uint32_t shade(uint32_t argb, int light)
{
    uint32_t out = 0xff000000u;
    for (int sh = 0; sh < 24; sh += 8) {
        uint32_t v = (argb >> sh) & 0xffu;
        v = light ? v + (((255u - v) * 115u) >> 8) : (v * 90u) >> 8;
        out |= v << sh;
    }
    return out;
}

/* the dark shades (x 90 / 256) of padcolour.c's idle shades 34..53, then their light tints (+ (255 - v) x 115 / 256),
   per channel (test_euclid_draw.py holds them to the formula and the table) */
static const uint32_t eu_shade[40] = {
    0xff3f0008u, 0xff340011u, 0xff25050bu, 0xff3a1a00u, 0xff362200u,
    0xff251c00u, 0xff2e2800u, 0xff1f2800u, 0xff00250bu, 0xff001702u,
    0xff001f1cu, 0xff002534u, 0xff021742u, 0xff0b0e2eu, 0xff1f0b48u,
    0xff250234u, 0xff251f34u, 0xff360028u, 0xff3f0e22u, 0xff1f140eu,
    0xffd6727fu, 0xffc4728du, 0xffad7b84u, 0xffcd9b72u, 0xffc8a972u,
    0xffad9f72u, 0xffbbb172u, 0xffa4b172u, 0xff72ad84u, 0xff729676u,
    0xff72a49fu, 0xff72adc4u, 0xff7696dau, 0xff8489bbu, 0xffa484e4u,
    0xffad76c4u, 0xffada4c4u, 0xffc872b1u, 0xffd689a9u, 0xffa49189u,
};

/* entries EU_DARK .. EU_DARK + 41: the table, then Auto's two (entry 5 as the theme has it) */
static void shades(uint32_t *out)
{
    for (int i = 0; i < 40; i++)
        out[i] = eu_shade[i];
    out[40] = shade(PALETTE[C_AUTO], 0);
    out[41] = shade(PALETTE[C_AUTO], 1);
}

static int clut_holds(const volatile uint32_t *c, const uint32_t *want)
{
    for (int i = 0; i < EU_SHADES; i++)
        if (c[EU_DARK + i] != want[i])
            return 0;
    return 1;
}

void eu_palette(void)
{
    struct eu_surf *s = surface();
    if (!s)
        return;
    void *h = DMA2D_HANDLE;
    uint32_t want[EU_SHADES];
    shades(want);
    fw_dma_wait(h, 100);                            /* the CLUT reads back only while the DMA2D is idle */
    if (clut_holds(FG_CLUT, want) && clut_holds(BG_CLUT, want))
        return;
    volatile uint32_t *clut = (volatile uint32_t *)(s->buf + BOX_Y0 * W);   /* the box's rows: painted over next */
    for (int i = 0; i < C_IDLE; i++)
        clut[i] = PALETTE[i];
    for (int i = 0; i < 20; i++) {
        clut[C_IDLE + i] = padcol_argb[0][i];
        clut[C_PLAY + i] = padcol_argb[1][i];
    }
    for (int i = 0; i < EU_SHADES; i++)
        clut[EU_DARK + i] = want[i];
    for (uint32_t a = (uint32_t)clut & ~31u; a < (uint32_t)clut + EU_CLUT * 4u; a += 32u)
        DCCMVAC = a;
    __asm volatile("dsb" ::: "memory");
    for (int layer = 0; layer < 2; layer++) {       /* theme.c's clut_reload, 116 long */
        fw_dma_wait(h, 100);
        fw_clut_cfg(h, clut, 0, EU_CLUT - 1, layer);
        fw_dma_wait(h, 100);
        fw_clut_on(h, layer);
        fw_dma_wait(h, 100);
    }
}

/* ---- geometry ---- */

static int32_t sin_q(uint32_t a)                    /* a: 4096 a turn; Q15 */
{
    uint32_t k = a & 1023u, q = (a >> 10) & 3u;
    int32_t v = (q & 1u) ? eu_sin[1024u - k] : eu_sin[k];
    return (q & 2u) ? -v : v;
}

static int32_t mulr(int32_t r, int32_t v)          /* round(r x v / 32768), halves away from 0 */
{
    return v >= 0 ? (r * v + 16384) >> 15 : -((r * -v + 16384) >> 15);
}

static uint32_t angle(uint32_t i, uint32_t n)
{
    return (i * 4096u + n / 2u) / n;
}

struct layout {
    uint32_t n;
    int count;                                      /* rings shown */
    int sp;                                         /* their spacing (floor) */
    int cur;                                        /* index of the current ring in ring[], -1: none */
    uint8_t rad[16];                                /* each shown ring's radius */
};

static void layout_of(const struct eu_scene *s, struct layout *l)
{
    uint32_t n = s->n;
    l->n = n < 1u ? 1u : n > EU_MAXN ? EU_MAXN : n;
    int count = 0;
    l->cur = -1;
    for (int i = 0; i < 16; i++)
        if (s->ring[i].shown) {
            count++;
            if (l->cur < 0 && s->ring[i].pad == s->cur)
                l->cur = i;
        }
    l->count = count;
    int span = count - 1;
    l->sp = span <= 0 || span * SP_MAX <= R_OUT - R_IN ? SP_MAX : (R_OUT - R_IN) / span;
    for (int i = 0, j = 0; i < 16; i++) {
        int r = 0;
        if (s->ring[i].shown) {
            if (span <= 0)
                r = R_OUT;
            else if (span * SP_MAX <= R_OUT - R_IN)
                r = R_OUT - (span - j) * SP_MAX;
            else
                r = R_IN + (2 * (R_OUT - R_IN) * j + span) / (2 * span);
            j++;
        }
        l->rad[i] = (uint8_t)r;
    }
}

static int level(int r, uint32_t n)                /* 0: dots; 1: 3 x 3; 2: ticks (pitch 2 pi r / n) */
{
    uint32_t p = (uint32_t)r * 6283u;
    return p >= n * 5000u ? 0 : p >= n * 3000u ? 1 : 2;
}

static int hit_at(const struct eu_ring *g, uint32_t i)
{
    return (int)((g->hit[i >> 5] >> (i & 31u)) & 1u);
}

static uint32_t base_colour(const struct eu_ring *g)
{
    uint32_t c = g->colour;
    return c - C_IDLE < 20u ? c : C_AUTO;
}

/* ---- pixels (top-down coordinates; see the header for what is clipped) ---- */

static void circle(uint8_t *b, int r, uint8_t c)    /* around the centre: never clipped */
{
    uint8_t *o = b + CY * W + CX;
    int x = r, y = 0, d = 1 - r;
    while (x >= y) {
        o[y * W + x] = c; o[y * W - x] = c; o[-y * W + x] = c; o[-y * W - x] = c;
        o[x * W + y] = c; o[x * W - y] = c; o[-x * W + y] = c; o[-x * W - y] = c;
        y++;
        if (d < 0)
            d += 2 * y + 1;
        else {
            x--;
            d += 2 * (y - x) + 1;
        }
    }
}

static inline void put(uint8_t *b, int x, int y, uint8_t c)
{
    if ((unsigned)(y - BOX_Y0) <= (unsigned)(BOX_Y1 - BOX_Y0))
        b[y * W + x] = c;
}

static void ring_at(uint8_t *b, int cx, int cy, int r, uint8_t c)   /* small: clipped */
{
    int x = r, y = 0, d = 1 - r;
    while (x >= y) {
        put(b, cx + x, cy + y, c); put(b, cx - x, cy + y, c); put(b, cx + x, cy - y, c); put(b, cx - x, cy - y, c);
        put(b, cx + y, cy + x, c); put(b, cx - y, cy + x, c); put(b, cx + y, cy - x, c); put(b, cx - y, cy - x, c);
        y++;
        if (d < 0)
            d += 2 * y + 1;
        else {
            x--;
            d += 2 * (y - x) + 1;
        }
    }
}

static void span(uint8_t *b, int y, int x0, int x1, uint8_t c)
{
    if ((unsigned)(y - BOX_Y0) <= (unsigned)(BOX_Y1 - BOX_Y0))
        for (uint8_t *p = b + y * W + x0, *e = b + y * W + x1; p <= e; p++)
            *p = c;
}

static void disc_at(uint8_t *b, int cx, int cy, int r, uint8_t c)   /* small: clipped */
{
    int x = r, y = 0, d = 1 - r;
    while (x >= y) {
        span(b, cy + y, cx - x, cx + x, c); span(b, cy - y, cx - x, cx + x, c);
        span(b, cy + x, cx - y, cx + y, c); span(b, cy - x, cx - y, cx + y, c);
        y++;
        if (d < 0)
            d += 2 * y + 1;
        else {
            x--;
            d += 2 * (y - x) + 1;
        }
    }
}

static void line(uint8_t *b, int x0, int y0, int x1, int y1, uint8_t c)   /* inside the rings: never clipped */
{
    int dx = x1 > x0 ? x1 - x0 : x0 - x1, dy = y1 > y0 ? y0 - y1 : y1 - y0;
    int sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? W : -W, err = dx + dy;
    uint8_t *p = b + y0 * W + x0, *e = b + y1 * W + x1;
    for (;;) {
        *p = c;
        if (p == e)
            break;
        int e2 = 2 * err;
        if (e2 >= dy) {
            err += dy;
            p += sx;
        }
        if (e2 <= dx) {
            err += dx;
            p += sy;
        }
    }
}

/* ---- the rings ---- */

/* word w of the ring's steps, the ones past n cleared */
static uint32_t hits_word(const struct eu_ring *g, uint32_t w, uint32_t n)
{
    uint32_t bits = g->hit[w];
    return w == n >> 5 ? bits & ((1u << (n & 31u)) - 1u) : bits;
}

static void polygon(uint8_t *b, const struct eu_ring *g, int r, uint32_t n, uint8_t c)
{
    int fx = 0, fy = 0, px = 0, py = 0, k = 0;
    for (uint32_t w = 0; w < (n + 31u) >> 5; w++)
        for (uint32_t bits = hits_word(g, w, n); bits; bits &= bits - 1u) {
            uint32_t a = angle(32u * w + (uint32_t)__builtin_ctz(bits), n);
            int x = CX + mulr(r, sin_q(a)), y = CY - mulr(r, sin_q(a + 1024u));
            if (k)
                line(b, px, py, x, y, c);
            else {
                fx = x;
                fy = y;
            }
            px = x;
            py = y;
            k++;
        }
    if (k > 2)
        line(b, px, py, fx, fy, c);
}

/* rt (the current ring's, or 0): a ratcheted step's mark, a hole in the box's colour at the dot's centre: a plus
   (radius-1 disc) in a dot, the centre pixel of a 3 x 3 square, the middle pixel of a tick */
static void dots(uint8_t *b, const struct eu_ring *g, int r, const struct layout *l, int play, int current,
                 const uint32_t *rt)
{
    uint32_t n = l->n, base = base_colour(g);
    int lv = level(r, n), half = l->sp >= 7 ? 2 : 1;
    uint8_t idle = (uint8_t)base;
    uint8_t lit = (uint8_t)(base == C_AUTO ? EU_AUTO_LIGHT : base - C_IDLE + EU_LIGHT);
    uint8_t hot = (uint8_t)(base == C_AUTO ? C_WHITE : base - C_IDLE + C_PLAY);
    if (lv == 2) {                                  /* ticks: the hits only (empty steps not drawn) */
        for (uint32_t w = 0; w < (n + 31u) >> 5; w++)
            for (uint32_t bits = hits_word(g, w, n); bits; bits &= bits - 1u) {
                uint32_t i = 32u * w + (uint32_t)__builtin_ctz(bits), a = angle(i, n);
                int32_t sn = sin_q(a), cs = sin_q(a + 1024u);
                uint8_t c = (int)i == play ? hot : current ? lit : idle;
                for (int t = -half; t <= half; t++)
                    b[(CY - mulr(r + t, cs)) * W + CX + mulr(r + t, sn)] = c;
                if (rt && (rt[i >> 5] >> (i & 31u) & 1u))
                    b[(CY - mulr(r, cs)) * W + CX + mulr(r, sn)] = C_BG;
            }
        return;
    }
    for (uint32_t i = 0; i < n; i++) {
        uint32_t a = angle(i, n);
        int x = CX + mulr(r, sin_q(a)), y = CY - mulr(r, sin_q(a + 1024u));
        if (hit_at(g, i)) {
            int on = (int)i == play;
            if (lv == 0) {
                if (current) {
                    disc_at(b, x, y, 3, lit);
                    ring_at(b, x, y, 3, C_WHITE);
                } else
                    disc_at(b, x, y, 2, idle);
                if (on)
                    ring_at(b, x, y, current ? 5 : 4, hot);
            } else {
                uint8_t c = on ? hot : current ? lit : idle;
                span(b, y - 1, x - 1, x + 1, c);
                span(b, y, x - 1, x + 1, c);
                span(b, y + 1, x - 1, x + 1, c);
            }
            if (rt && (rt[i >> 5] >> (i & 31u) & 1u)) {
                if (lv == 0)
                    disc_at(b, x, y, 1, C_BG);
                else
                    put(b, x, y, C_BG);
            }
        } else
            b[y * W + x] = C_DIM;
    }
}

/* ---- the panel: stock's small font, its pixels written here ---- */

/* stock's text call (FUN_0808f23c) for the 320 x 240 L8 surface of orientation 1: n = strlen, cut to rect w / font w;
   glyph k at x + k x fw (16 bits), its rows from y + fh - 1 down (16 bits), bit 7 = its left column; a pixel only on
   a row y < h (set-pixel's test), at buffer row h - 1 - y, x unchecked; characters outside 0x20..0x7f draw nothing */
static void text(struct eu_surf *s, int ytop, const char *t, uint32_t c)
{
    int32_t rect[4] = {PANEL_X, 232 - ytop, PANEL_W, 8};
    const struct eu_font *f = SMALL_FONT;
    uint32_t fw = f->w, fh = f->h;
    if (fw - 1u >= 8u || fh == 0) {
        fw_text(t, rect, (int)c, s);                /* not the 6 x 8 font: stock's own call */
        return;
    }
    int32_t n = 0;
    while (t[n])
        n++;
    if (rect[2] < n * (int32_t)fw)
        n = rect[2] / (int32_t)fw;
    uint32_t sh = s->h;
    for (int32_t k = 0; k < n; k++) {
        uint32_t g = (uint8_t)t[k] - 0x20u;
        if (g > 0x5fu)
            continue;
        uint32_t x = (uint16_t)(rect[0] + (int32_t)(uint16_t)(k * (int32_t)fw));
        const uint8_t *row = f->bits + fh * g;
        for (uint32_t j = 0; j < fh; j++) {
            uint32_t bits = (uint32_t)row[j] >> (8u - fw), y = (uint16_t)((uint32_t)rect[1] - 1u + fh - j);
            if (!bits || y >= sh)
                continue;
            uint8_t *p = s->buf + (sh - 1u - y) * s->w + x + fw - 1u;   /* bit b: column fw - 1 - b */
            do {
                uint32_t b = 31u - (uint32_t)__builtin_clz(bits);
                p[-(int32_t)b] = (uint8_t)c;
                bits &= ~(1u << b);
            } while (bits);
        }
    }
}

static char *put_s(char *p, const char *t, int max)
{
    while (max-- > 0 && *t)
        *p++ = *t++;
    return p;
}

static char *put_d(char *p, int v)
{
    char d[8];
    int k = 0;
    uint32_t u = v < 0 ? (uint32_t)-v : (uint32_t)v;
    do
        d[k++] = (char)('0' + u % 10u);
    while ((u /= 10u) && k < 8);
    while (k)
        *p++ = d[--k];
    return p;
}

/* the panel's rows (top of the text): pattern lines, then "Step N", then the rest */
static int pattern_lines(uint32_t n)
{
    return n <= 16u ? 1 : n <= 32u ? 2 : 0;
}

static int step_row(uint32_t n)
{
    int k = pattern_lines(n);
    return k ? 97 + 10 * k : 93;
}

static void panel(struct eu_surf *s, const struct eu_scene *sc, const struct layout *l)
{
    char t[40], *p;
    const struct eu_ring *g = l->cur >= 0 ? &sc->ring[l->cur] : 0;
    uint32_t pc = g ? base_colour(g) : C_AUTO, n = l->n;
    p = t;
    if (sc->name[0] == 'P' && sc->name[1] == 'a' && sc->name[2] == 'd' && sc->name[3] == ' ')
        p = put_s(p, sc->name, 16);                 /* core's whole line */
    else {
        p = put_s(p, "Pad ", 4);
        p = put_d(p, sc->cur + 1);
        p = put_s(p, ": ", 2);
        p = put_s(p, sc->name, 16);
    }
    *p = 0;
    text(s, 65, t, pc);
    p = put_s(t, sc->type, 24);
    int bare = sc->type[0] == 'E' && sc->type[1] == '(';
    for (const char *q = t; q < p; q++)
        if (*q == ' ')
            bare = 0;
    if (bare) {                                     /* a plain E(k,n): its rotation */
        p = put_s(p, " rot ", 5);
        *p++ = sc->rot < 0 ? '-' : '+';
        p = put_d(p, sc->rot);
    }
    *p = 0;
    text(s, 79, t, C_TEXT);
    int lines = pattern_lines(n);
    for (int k = 0; k < lines && g; k++) {
        p = t;
        for (uint32_t i = 16u * (uint32_t)k; i < n && i < 16u * (uint32_t)k + 16u; i++) {
            if (i & 7u ? 0 : i != 16u * (uint32_t)k)
                *p++ = ' ';
            *p++ = hit_at(g, i) ? '1' : '0';
        }
        *p = 0;
        text(s, 93 + 10 * k, t, pc);
    }
    int y = step_row(n);
    p = put_s(t, "Step ", 5);
    p = put_d(p, sc->cursor + 1);
    p = put_s(p, g && sc->cursor < n && hit_at(g, sc->cursor) ? ": on" : ": off", 5);
    *p = 0;
    text(s, y, t, C_TEXT);
    p = put_s(t, sc->len, 16);
    *p = 0;
    text(s, y + 20, t, C_DIM);
    static const char *const legend[4] = {"TL  pad", "TR  type", "BL  rotate", "BR  step"};
    for (int k = 0; k < 4; k++)
        text(s, y + 40 + 14 * k, legend[k], C_DIM);
    if (sc->full)
        text(s, y + 102, "FULL", C_FULL);
}

/* ---- the three calls ---- */

void eu_draw(const struct eu_scene *sc)
{
    struct eu_surf *s = surface();
    if (!s || !sc)
        return;
    eu_palette();
    static const int32_t box[4] = {0, 0, W, BOX_Y1 - BOX_Y0 + 1};   /* y counts up: rows 58..239 */
    fw_fill(box, C_BG, s);
    uint8_t *b = s->buf;
    struct layout l;
    layout_of(sc, &l);
    uint32_t n = l.n;
    int play = sc->play >= 0 && (uint32_t)sc->play < n ? sc->play : -1;
    for (int i = 0; i < 16; i++)
        if (sc->ring[i].shown && i != l.cur) {
            uint32_t c = base_colour(&sc->ring[i]);
            if (sc->circles)
                circle(b, l.rad[i], C_GUIDE);
            polygon(b, &sc->ring[i], l.rad[i], n, (uint8_t)(c == C_AUTO ? EU_AUTO_DARK : c - C_IDLE + EU_DARK));
        }
    if (l.cur >= 0) {
        circle(b, l.rad[l.cur], C_WHITE);
        polygon(b, &sc->ring[l.cur], l.rad[l.cur], n, (uint8_t)base_colour(&sc->ring[l.cur]));
    }
    for (int i = 0; i < 16; i++)
        if (sc->ring[i].shown && i != l.cur)
            dots(b, &sc->ring[i], l.rad[i], &l, play, 0, 0);
    if (l.cur >= 0) {
        int r = l.rad[l.cur];
        dots(b, &sc->ring[l.cur], r, &l, play, 1, sc->rt ? sc->rt_hit : 0);
        if (sc->cursor < n) {
            uint32_t a = angle(sc->cursor, n);
            ring_at(b, CX + mulr(r, sin_q(a)), CY - mulr(r, sin_q(a + 1024u)), level(r, n) ? 3 : 5, C_WHITE);
        }
    }
    if (play >= 0) {
        uint32_t a = angle((uint32_t)play, n);
        line(b, CX, CY, CX + mulr(R_HAND, sin_q(a)), CY - mulr(R_HAND, sin_q(a + 1024u)), C_WHITE);
    }
    disc_at(b, CX, CY, 2, C_WHITE);
    panel(s, sc, &l);
}

int eu_hit(const struct eu_scene *sc, int x, int y, int *pad, int *step)
{
    if (!sc)
        return 0;
    struct layout l;
    layout_of(sc, &l);
    uint32_t n = l.n;
    int row = step_row(n);
    if (x >= PANEL_X - 4 && x < W && y >= row - 4 && y <= row + 11)
        return 2;
    int best = HIT_R2 + 1, bp = -1, bs = -1;
    for (int k = -1; k < 16; k++) {                 /* the current ring first: it wins a tie */
        int i = k < 0 ? l.cur : k;
        if (i < 0 || (k >= 0 && i == l.cur) || !sc->ring[i].shown)
            continue;
        int r = l.rad[i];
        int dr = (x - CX) * (x - CX) + (y - CY) * (y - CY);
        if (dr > (r + 7) * (r + 7) || (r > 7 && dr < (r - 7) * (r - 7)))
            continue;                               /* too far from this ring */
        for (uint32_t j = 0; j < n; j++) {
            uint32_t a = angle(j, n);
            int dx = CX + mulr(r, sin_q(a)) - x, dy = CY - mulr(r, sin_q(a + 1024u)) - y;
            int d2 = dx * dx + dy * dy;
            if (d2 < best) {
                best = d2;
                bp = sc->ring[i].pad;
                bs = (int)j;
            }
        }
    }
    if (bp < 0)
        return 0;
    if (pad)
        *pad = bp;
    if (step)
        *step = bs;
    return 1;
}
