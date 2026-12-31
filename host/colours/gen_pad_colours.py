"""Write padcolour_table.inc, the pad / sequence colours: python3 host/colours/gen_pad_colours.py [preview.html]

The screen is a 3.5" 320 x 240 LCD. The GUI draws 8-bit palette indices; the DMA2D turns them into ARGB1555 for the
LTDC (both layers, PFCR = 3, fault.c), so every colour the glass can show is 5 bits a channel. Each colour here is
snapped to one of those 32 levels a channel and stored the way the LTDC expands it back to 8 bits ((v << 3) | (v >> 2)),
so what the table says is exactly what lights up.

Every colour has two shades: the cell's fill when idle, and a brighter one while the pad or sequence plays. Stock draws
its own marks on top of the fill in its own colours, so the fills are DEEP (CYBERBOX, after a render of the Sequence
Grid: light fills hid them): each colour keeps its hue (OKLCH) at a luminance picked for it, low enough that on BOTH
shades stock's white (note dots, the pattern letter, the playing outline, the label) reads at 3.5:1 or better (4.5 on
the idle shade) and stock's cyan (the playhead, the progress bar) at 2.0 or better (2.5 idle); stock's own grey cell
gives 7.3 and 4.2. The luminances differ from colour to colour so that the 20 stay apart from each other and from
Auto's grey (OKLab distance), and the playing shade is 1.6 x the idle one in (Y + 0.05), at most Y 0.22. The label
colour is still chosen per shade (white throughout, with fills this deep). The mute bar (red, #bb2222) is not checked
here: on a coloured muted pad, padcol_draw.c lays a dark band under it.

Order = the list on the Conf page: Auto (stock's look, entry 0, not stored here) and then the 20 colours by hue."""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

COLOURS = [            # name (8 characters at most: a list entry), the hue (its colour at full strength), idle luminance
    ("Red",      "#d32f2f", 0.100),
    ("Crimson",  "#b0123b", 0.065),
    ("Maroon",   "#7a1f2b", 0.035),
    ("Orange",   "#ef6c00", 0.120),
    ("Amber",    "#ffa000", 0.155),
    ("Gold",     "#a98200", 0.090),
    ("Yellow",   "#d8b800", 0.165),
    ("Lime",     "#9ccc20", 0.150),
    ("Green",    "#2e9e44", 0.100),
    ("Forest",   "#1b5e20", 0.040),
    ("Teal",     "#00897b", 0.085),
    ("Sky",      "#29a8e0", 0.135),
    ("Blue",     "#1e5bd8", 0.080),
    ("Navy",     "#1a237e", 0.035),
    ("Violet",   "#6a3de8", 0.075),
    ("Purple",   "#7b1fa2", 0.055),
    ("Lavender", "#b39ddb", 0.125),
    ("Magenta",  "#c2188f", 0.080),
    ("Pink",     "#f06292", 0.120),
    ("Brown",    "#795548", 0.050),
]
PLAY_RATIO, PLAY_MAX = 1.6, 0.22    # the playing shade: (Y + 0.05) x 1.6, Y at most 0.22
CYAN, GREY = (0x0C, 0xD6, 0xF7), (0x56, 0x56, 0x5A)   # stock palette 5 (#09d7f5 as ARGB1555 shows it) and 1 (the cell)
WHITE_IDLE, WHITE_PLAY, CYAN_IDLE, CYAN_PLAY, APART = 4.5, 3.5, 2.5, 2.0, 0.045
TEXT_LIGHT, TEXT_DARK = (0xFF, 0xFF, 0xFF), (0x14, 0x14, 0x14)    # stock palette 15 and 2
PAL_LIGHT, PAL_DARK = 15, 2
FLOOR = 3.0


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def snap(c):
    """The nearest colour ARGB1555 can show, as the LTDC expands it to 8 bits."""
    out = []
    for v in c:
        q = min(31, max(0, round(v * 31 / 255)))
        out.append((q << 3) | (q >> 2))
    return tuple(out)


def lum(c):
    ch = [v / 255 for v in c]
    ch = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def contrast(a, b):
    lo, hi = sorted((lum(a), lum(b)))
    return (hi + 0.05) / (lo + 0.05)


def label_for(fill):
    """(palette index, colour, contrast) of the label: stock's white wherever it reads at 3.5:1 (so a name keeps its
    colour when its pad starts playing, and matches stock's white marks), else whichever of the two reads best."""
    light, dark = contrast(fill, TEXT_LIGHT), contrast(fill, TEXT_DARK)
    return (PAL_LIGHT, TEXT_LIGHT, light) if light >= 3.5 or light >= dark else (PAL_DARK, TEXT_DARK, dark)


def to_lin(v):
    v /= 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def from_lin(x):
    x = max(0.0, min(1.0, x))
    return 255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055)


def oklab(c):
    r, g, b = (to_lin(v) for v in c)
    l, m, s_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
                0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    l, m, s_ = (x ** (1 / 3) for x in (l, m, s_))
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s_, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s_,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s_)


def from_oklab(L, a, b):
    l, m, s_ = ((L + 0.3963377774 * a + 0.2158037573 * b) ** 3, (L - 0.1055613458 * a - 0.0638541728 * b) ** 3,
                (L - 0.0894841775 * a - 1.2914855480 * b) ** 3)
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s_, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s_,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s_)


def at_luminance(hexa, y):
    """The hue of `hexa` (OKLCH) at relative luminance y, its chroma cut back only as far as the sRGB gamut needs."""
    _, a0, b0 = oklab(rgb(hexa))
    chroma, hue = math.hypot(a0, b0), math.atan2(b0, a0)
    for k in range(200, -1, -1):
        c = chroma * k / 200
        lo, hi = 0.0, 1.0
        for _ in range(40):
            L = (lo + hi) / 2
            lin = from_oklab(L, c * math.cos(hue), c * math.sin(hue))
            if 0.2126 * max(0, lin[0]) + 0.7152 * max(0, lin[1]) + 0.0722 * max(0, lin[2]) < y:
                lo = L
            else:
                hi = L
        lin = from_oklab(L, c * math.cos(hue), c * math.sin(hue))
        if all(-1e-6 <= x <= 1 + 1e-6 for x in lin):
            return snap(tuple(from_lin(x) for x in lin))
    raise ValueError(hexa)


assert len(COLOURS) == 20 and len({n for n, _, _ in COLOURS}) == 20
assert all(len(n) <= 8 for n, _, _ in COLOURS), "a list entry is 8 characters at most"
WHITE = TEXT_LIGHT
rows, bad = [], []
for name, hexa, y in COLOURS:
    idle = at_luminance(hexa, y)
    play = at_luminance(hexa, min(PLAY_MAX, (y + 0.05) * PLAY_RATIO - 0.05))
    li, lp = label_for(idle), label_for(play)
    for shade, (pal, _, c) in (("idle", li), ("playing", lp)):
        if c < FLOOR:
            bad.append(f"{name} {shade}: best label contrast {c:.2f} < {FLOOR}")
    for shade, fill, w, cy in (("idle", idle, WHITE_IDLE, CYAN_IDLE), ("playing", play, WHITE_PLAY, CYAN_PLAY)):
        if contrast(fill, WHITE) < w:
            bad.append(f"{name} {shade}: stock's white marks at {contrast(fill, WHITE):.2f} < {w}")
        if contrast(fill, CYAN) < cy:
            bad.append(f"{name} {shade}: stock's cyan playhead at {contrast(fill, CYAN):.2f} < {cy}")
    if contrast(idle, play) < 1.25:
        bad.append(f"{name}: playing shade too close to idle ({contrast(idle, play):.2f})")
    rows.append((name, idle, play, li, lp))
for k in (1, 2):                                      # every pair apart, and every colour apart from Auto's grey
    for a in range(20):
        if math.dist(oklab(rows[a][k]), oklab(GREY)) < APART:
            bad.append(f"{rows[a][0]}: too close to Auto's grey")
        for b in range(a + 1, 20):
            d = math.dist(oklab(rows[a][k]), oklab(rows[b][k]))
            if d < APART:
                bad.append(f"{rows[a][0]} / {rows[b][0]} ({'idle' if k == 1 else 'playing'}): {d:.3f} apart < {APART}")
if bad:
    sys.exit("pad colours rejected:\n  " + "\n  ".join(bad))


def word(c):
    return 0xFF000000 | c[0] << 16 | c[1] << 8 | c[2]


out = ["/* generated by host/colours/gen_pad_colours.py - do not edit */",
       f"#define PADCOL_COUNT {len(rows)}             /* the list has Auto first, then these */",
       "#define PADCOL_PAL_IDLE 34          /* CLUT entries: idle shades 34..53, playing shades 54..73 (padcolour.c) */",
       f"#define PADCOL_PAL_PLAY {34 + len(rows)}",
       "/* included by padcolour.c (bank 1: the names, which the list needs at app build) and padcol_draw.c (bank 2: the",
       "   shades and the labels): each uses its own part */",
       "static const char *const padcol_names[PADCOL_COUNT + 1] __attribute__((unused)) = {",
       "    \"Auto\", " + ", ".join(f'"{r[0]}"' for r in rows) + "};",
       "/* ARGB8888, exact ARGB1555 levels: [0] idle fills, [1] playing fills */",
       "static const uint32_t padcol_argb[2][PADCOL_COUNT] __attribute__((unused)) = {"]
for k in (1, 2):
    words = [word(r[k]) for r in rows]
    out.append("    {" + ", ".join(f"0x{w:08x}u" for w in words[:5]) + ",")
    for i in range(5, 20, 5):
        out.append("     " + ", ".join(f"0x{w:08x}u" for w in words[i:i + 5]) + ("}," if i == 15 else ","))
out.append("};")
out.append("/* the label's palette index on each fill: 15 = stock text white, 2 = stock background #141414 */")
out.append("static const uint8_t padcol_label_pal[2][PADCOL_COUNT] __attribute__((unused)) = {")
for k in (3, 4):
    out.append("    {" + ", ".join(str(r[k][0]) for r in rows) + "},")
out.append("};")
open(os.path.join(HERE, "..", "..", "src", "padcolour", "padcolour_table.inc"), "w").write("\n".join(out) + "\n")
print(f"src/padcolour/padcolour_table.inc: {len(rows)} colours, label contrast >= "
      f"{min(min(r[3][2], r[4][2]) for r in rows):.2f}")

if len(sys.argv) > 1:
    # A mock-up of the Pads grid at 2x, every colour idle and playing, with the label each one gets.
    def css(c):
        return "#%02x%02x%02x" % c
    cells = []
    for name, idle, play, li, lp in rows:
        for shade, fill, lab, tag in (("", idle, li, ""), (" playing", play, lp, " &#9654;")):
            cells.append(f'<div class="cell" style="background:{css(fill)};color:{css(lab[1])}">'
                         f'<b>{name}{tag}</b><small>{css(fill)} &middot; {lab[2]:.1f}:1</small></div>')
    html = ("<!doctype html><meta charset=utf-8><title>Pad colours</title><style>"
            "body{background:#141414;color:#fff;font:14px -apple-system,sans-serif;margin:24px}"
            "h1{font-size:18px}.grid{display:grid;grid-template-columns:repeat(8,152px);gap:8px}"
            ".cell{height:96px;border-radius:6px;padding:10px;box-sizing:border-box;display:flex;flex-direction:column;"
            "justify-content:space-between}.cell b{font-size:16px}.cell small{opacity:.8}</style>"
            "<h1>Pad / sequence colours: idle, then playing (&#9654;). Exact ARGB1555 values, label colour chosen "
            "for contrast.</h1><div class=grid>" + "".join(cells) + "</div>")
    open(sys.argv[1], "w").write(html)
    print("preview:", sys.argv[1])
