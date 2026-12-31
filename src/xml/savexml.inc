/*
 * The preset writer's own text: the printer's calls, a cell's settings, modulation and events. Compiled twice, so a
 * project and a .clip / .seq cannot differ: in savexml.c (bank 1, the project's save) and, with SX_BANK2, in fragxml.c
 * (bank 2, one pad or one sequence: saveload.h), where every value is written, CYBERBOX's defaults too.
 */
typedef void (*print_fn)(void *prn, const char *fmt, ...);
typedef void (*pstring_fn)(void *prn, const char *s, int restricted);
typedef void (*open_el_fn)(void *prn, const char *name, int compact);
typedef void (*close_el_fn)(void *prn, int compact);
typedef void *(*printer_fn)(void *prn, void *fil, int compact, int depth);
typedef int (*f_open_fn)(void *fil, const char *path, int mode);
typedef int (*f_close_fn)(void *fil);
typedef void (*memset_fn)(void *dst, int c, uint32_t n);
typedef void (*free_fn)(void *p);
typedef void (*printf_fn)(const char *fmt, ...);
typedef const char *(*cstr_fn)(void *str);
typedef int (*empty_fn)(void *str);
typedef void (*stamp_fn)(void *wdg);
typedef const char *(*name_fn)(uint32_t code);
typedef int (*get_fn)(void *list, uint32_t i, void *out);
typedef uint32_t (*vfn)(void *obj);

#define fw_print ((print_fn)FN(0x0804b1c4))          /* XMLPrinter::Print(fmt, ...) */
#define fw_print_string ((pstring_fn)FN(0x0804b6e8)) /* XMLPrinter::PrintString(p, restricted) */
#define fw_open_el ((open_el_fn)FN(0x0804b810))      /* XMLPrinter::OpenElement(name, compact) */
#define fw_close_el ((close_el_fn)FN(0x0804b30c))    /* XMLPrinter::CloseElement(compact) */
#define fw_printer ((printer_fn)FN(0x0804b148))      /* XMLPrinter(FILE *, compact, depth) */
#define fw_f_open ((f_open_fn)FN(0x08086534))
#define fw_f_close ((f_close_fn)FN(0x08086d76))
#define fw_memset ((memset_fn)FN(0x080c8d5e))
#define fw_free ((free_fn)FN(0x08044470)) /* the SDRAM heap's free */
#define fw_printf ((printf_fn)FN(0x08043de4))
#define fw_cstr ((cstr_fn)FN(0x080460ba)) /* string object -> char * (terminates at [0xff]) */
#define fw_empty ((empty_fn)FN(0x08046070))
#define fw_wdg_stamp ((stamp_fn)FN(0x080469c4))
#define fw_param_name ((name_fn)FN(0x0808e33c)) /* setting id -> xml name (the registry), 0 if none */
#define fw_src_name ((name_fn)FN(0x0808e3d0))   /* modulation source code -> xml name */
#ifndef SX_BANK2
const char *sx_src_name(uint32_t code);         /* ... with SEQ's "seq<N>g<G>" (rename_thunk.S -> seqpage.c) */
#else
const char *sx_src_name_b2(uint32_t code);      /* seqpage.c: the same, called directly; a long LIVE REC take goes straight
                                                   to the file there (liverec_xml.c), so what the printer holds goes first */
#include "scripts/scr.h"                                /* a script by its whole path, in a project from its folder on */
#define sx_src_name(code) (sl_put(prn, 1), SCR_IS_LISTED(code) ? scr_xml_whole(code) : sx_src_name_b2(code))
#endif
#define fw_enum_name ((name_fn)FN(0x0808e45c))  /* jack / output code -> xml name */
#define fw_mod_get ((get_fn)FN(0x08094a30))     /* cell's modulation slot i -> 12-byte record */
#define fw_slice_get ((get_fn)FN(0x08093c9e))   /* slice list i -> u32 */
#define fw_event_get ((get_fn)FN(0x08063d08))   /* event list i -> 0x18-byte event */

#define FIL_PTR (*(void *volatile *)0x24020084u) /* the FIL FUN_08097148 and the reader share */
#define WDG_STAMPS ((void *)0x2400a584u)
#define CELL_TYPES ((const uint8_t *)0x2401fcacu) /* 0x52 x {u8 code, pad, const char *name, ...}, 12 bytes */
#define N_TYPES 0x52
#define ENUM_F8 ((const uint8_t *)0x080eaf9cu) /* value -> code, for the settings 0xf8 / 0xf9 */
#define ENUM_F9 ((const uint8_t *)0x080eaf80u)
#define PRINTER_VT 0x080cff78u
#define FA_WRITE_CREATE 10

/* stock's own strings, the very pointers its writer passes */
#define STR(a) ((const char *)(a))
#define FMT_S STR(0x080cf3e8)     /* "%s" */
#define BOM STR(0x080cffac)       /* EF BB BF */
#define FMT_DECL STR(0x080cb084)  /* "<?%s?>" */
#define DECL STR(0x080cafd8)      /* xml version="1.0" encoding="UTF-8" */
#define FMT_ATTR STR(0x080cb0bc)  /* " %s=\"" */
#define FMT_QUOTE STR(0x080cb0c0) /* "\"" */
#define MSG_OPEN STR(0x080cf220)  /* "Unable to open %s for writing" */
#define S_DOCUMENT STR(0x080ceb50)
#define S_SESSION STR(0x080cf1b4)
#define S_VERSION STR(0x080cf1fc)
#define S_CELL STR(0x080cf204)
#define S_ROW STR(0x080cf11c)
#define S_COLUMN STR(0x080cf120)
#define S_LAYER STR(0x080cf128)
#define S_FILENAME STR(0x080cf1cc)
#define S_SLICES STR(0x080cf1f4)
#define S_SLICE STR(0x080cb1cc)
#define S_POS STR(0x080cbde0)
#define S_TYPE STR(0x080cc1b0)
#define S_PARAMS STR(0x080ceb68)
#define S_MODSOURCE STR(0x080cbe1c)
#define S_DEST STR(0x080cf0fc)
#define S_SRC STR(0x080cc024)
#define S_MCHAN STR(0x080cf104)
#define S_CCNUM STR(0x080cf10c)
#define S_SLOT STR(0x080cf114)
#define S_AMOUNT STR(0x080cbf18)
#define S_SEQSUB STR(0x080cf130)
#define S_NAME STR(0x080cf1d0)
#define S_SEQUENCE STR(0x080cf13c)
#define S_SEQEVENT STR(0x080cf148)
#define S_STEP STR(0x080cf154)
#define S_CHAN STR(0x080cbe90)
#define S_NOTE STR(0x080cb998)
#define S_STRTKS STR(0x080cf15c)
#define S_PITCH STR(0x080cbd24)
#define S_LENCOUNT STR(0x080cf164)
#define S_LENTKS STR(0x080cf170)
#define S_VELOCITY STR(0x080cccdc)
#define S_COND STR(0x080cf178)
#define S_SCENEITEM STR(0x080cf180)
#define S_SILAYER STR(0x080cf18c)
#define S_AUTO STR(0x080cf194)
#define S_VALUE STR(0x080cf19c)
#define S_VALUE2 STR(0x080cf1a4)
#define S_XYVALUE STR(0x080cf1ac)
#define S_STEPLEN STR(0x080cc04c)

/* the project data block (FUN_08096754's 4th argument) */
#define PAD(d, row, col) ((d) + (col) * 0x30 + (row) * 0xf0)
#define SEQ(d, row, col, sub) ((d) + 0x3c0 + (col) * 0xb0 + (row) * 0x370 + (sub) * 0x2c)
#define SECTION(d, i) ((d) + 0x1180 + (i) * 0x30)
#define FX(d, i) ((d) + 0x1780 + (i) * 0x18)
#define GLOBAL(d) ((d) + 0x17f8)
#define ASSET_NAME(d, i) ((d) + 0x1848 + (i) * 0x28) /* its settings cell is 0x10 below */
#define N_ASSETS 0x240
#define PAD_NAME 0x18      /* string object */
#define PAD_SLICES 0x28    /* {u32 *, count} */
#define SEQ_EVENTS 0x18    /* event list */
#define STORE_ENTRIES 0x04 /* settings store: {u16 id, u32 value} x count, 8 bytes each */
#define STORE_COUNT 0x0a
#define TICKS_PER_STEP 960u

#define PRN_WORDS (0x2f4 / 4) /* sizeof(XMLPrinter) here: FUN_08097148's frame */

static void open_el(void *prn, const char *name)
{
    fw_wdg_stamp(WDG_STAMPS);
#ifdef SX_BANK2
    sl_put(prn, 0);              /* saveload.c: the text so far, on to the file */
#endif
    fw_open_el(prn, name, 0);
}

static void close_el(void *prn)
{
    fw_close_el(prn, 0);
}

static void attr_str(void *prn, const char *name, const char *value)
{
    fw_print(prn, FMT_ATTR, name);
    fw_print_string(prn, value, 0);
    fw_print(prn, FMT_QUOTE);
}

/* XMLUtil::ToStr: "%d", or "%u" when is_unsigned */
static void attr_num(void *prn, const char *name, uint32_t v, int is_unsigned)
{
    char buf[12];
    char *p = buf + sizeof buf;
    int neg = !is_unsigned && (int32_t)v < 0;
    if (neg)
        v = 0u - v;
    *--p = 0;
    do
    {
        *--p = (char)('0' + v % 10u);
        v /= 10u;
    } while (v);
    if (neg)
        *--p = '-';
    attr_str(prn, name, p);
}

static void attr_int(void *prn, const char *name, int32_t v)
{
    attr_num(prn, name, (uint32_t)v, 0);
}

static void attr_uint(void *prn, const char *name, uint32_t v)
{
    attr_num(prn, name, v, 1);
}

static uint32_t vcall(void *obj, int slot)
{
    return ((vfn)(*(uint32_t **)obj)[slot])(obj);
}

struct entry
{
    const char *name;
    const char *text; /* string value (settings 0xf8 / 0xf9), else 0 */
    int32_t value;
    uint32_t id;
};

#ifndef SX_BANK2
int j3_xml_default(uint32_t type, uint32_t id, int32_t v); /* j3_xml.c (bank 1): CYBERBOX's setting at its default */
#endif

/* What FUN_08095328 sets for store entry i: 0 if it sets nothing. */
static int entry(const uint8_t *cell, int i, struct entry *e)
{
    const uint8_t *en = *(const uint8_t *const *)(cell + STORE_ENTRIES) + i * 8;
    uint32_t id = *(const uint16_t *)en;
    int32_t v = *(const int32_t *)(en + 4);
    e->name = fw_param_name(id);
    if (!e->name)
        return 0;
    e->text = 0;
    e->value = v;
    e->id = id;
    if (id == 0xf8 || id == 0xf9)
    {
        e->text = fw_enum_name((id == 0xf8 ? ENUM_F8 : ENUM_F9)[v]);
        if (!e->text)
            return 0;
    }
    return 1;
}

/* tinyxml2 keeps ONE attribute per name. In the registry two ids share a name only in these stock pairs (feedback
   0x38 / 0x39, quantsize 0x45 / 0x47; test_savexml.py checks that against the registry as booted); every other named
   id has a name of its own. So "the same name" is "the same id, or its twin", and the duplicate scan below compares
   16-bit ids, calling entry() (the registry lookup) only for an entry it matches. */
static uint32_t twin(uint32_t id)
{
    switch (id)
    {
    case 0x38:
        return 0x39;
    case 0x39:
        return 0x38;
    case 0x45:
        return 0x47;
    case 0x47:
        return 0x45;
    }
    return id;
}

/* FUN_08095328: the cell's "type" attribute, then <params> with one attribute per setting in the store. */
static void params(void *prn, uint8_t *cell)
{
    uint32_t code = vcall(cell, 0);
    for (int i = 0; i < N_TYPES; i++)
    {
        const uint8_t *t = CELL_TYPES + i * 12;
        if (t[0] == code)
        {
            const char *name = *(const char *const *)(t + 4);
            if (name)
                attr_str(prn, S_TYPE, name);
            break;
        }
    }
    open_el(prn, S_PARAMS);
    /* the store as FUN_080947ec walks it: up to the count, and no further than the first id 0 */
    const uint8_t *en = *(const uint8_t *const *)(cell + STORE_ENTRIES);
    int n = 0, count = *(const uint16_t *)(cell + STORE_COUNT);
    while (n < count && *(const uint16_t *)(en + n * 8))
        n++;
    for (int i = 0; i < n; i++)
    {
        struct entry e, o;
        if (!entry(cell, i, &e))
            continue;
        uint32_t id = e.id, tw = twin(id);
        /* FindOrCreateAttribute: a name already set on this element is not added again ... */
        int seen = 0;
        for (int j = 0; j < i && !seen; j++)
        {
            uint32_t t = *(const uint16_t *)(en + j * 8);
            seen = (t == id || t == tw) && entry(cell, j, &o);
        }
        if (seen)
            continue;
        /* ... and the value it ends up with is the one set last */
        for (int j = i + 1; j < n; j++)
        {
            uint32_t t = *(const uint16_t *)(en + j * 8);
            if ((t == id || t == tw) && entry(cell, j, &o))
                e = o;
        }
#ifndef SX_BANK2
        if (j3_xml_default(code, e.id, e.value))
            continue; /* CYBERBOX's own setting at its default: left out (j3_xml.c),
                         with bank 2 or without it */
#endif
        if (e.text)
            attr_str(prn, e.name, e.text);
        else
            attr_int(prn, e.name, e.value);
    }
    close_el(prn);
}

/* FUN_08095440: one <modsource> per modulation slot record. */
static void modsources(void *prn, uint8_t *cell)
{
    struct
    {
        int32_t amount;
        uint16_t src, dest;
        int16_t slot;
        uint16_t pad;
    } m;
    for (uint32_t i = 0; fw_mod_get(cell, i, &m); i++)
    {
        open_el(prn, S_MODSOURCE);
        const char *s = fw_param_name(m.dest);
        if (s)
            attr_str(prn, S_DEST, s);
        if ((int16_t)m.src < 0)
        {
            s = fw_src_name(0x8000);
            if (s)
                attr_str(prn, S_SRC, s);
            attr_int(prn, S_MCHAN, (m.src & 0x7ff) >> 7);
            attr_int(prn, S_CCNUM, m.src & 0x7f);
        }
        else
        {
            s = sx_src_name(m.src);
            if (s)
                attr_str(prn, S_SRC, s);
        }
        attr_int(prn, S_SLOT, m.slot);
        attr_int(prn, S_AMOUNT, m.amount);
        close_el(prn);
    }
}

/* FUN_0809557c: a sequence cell's attributes, settings, modulation and events (the <cell> is open). */
static void sequence(void *prn, uint8_t *seq, int row, int column, int layer, int sub)
{
    attr_int(prn, S_ROW, row);
    attr_int(prn, S_COLUMN, column);
    attr_int(prn, S_LAYER, layer);
    attr_int(prn, S_SEQSUB, sub);
    const char *name = (const char *)vcall(seq, 2);
    if (name)
        attr_str(prn, S_NAME, name);
    params(prn, seq);
    modsources(prn, seq);
    open_el(prn, S_SEQUENCE);
    struct
    {
        uint8_t type, cond;
        uint16_t chan;
        uint32_t start, len, unused;
        uint16_t pitch, velocity; /* note; also the low / high halves of value */
        uint16_t value2_lo, silayer;
    } ev;
    for (uint32_t i = 0; fw_event_get(seq + SEQ_EVENTS, i, &ev); i++)
    {
        int32_t value = ev.pitch | (int32_t)ev.velocity << 16;
        int32_t value2 = ev.value2_lo | (int32_t)ev.silayer << 16;
        open_el(prn, S_SEQEVENT);
        attr_int(prn, S_STEP, ev.start / TICKS_PER_STEP);
        if (ev.chan)
            attr_int(prn, S_CHAN, ev.chan);
        switch (ev.type)
        {
        case 1:
            attr_str(prn, S_TYPE, S_NOTE);
            attr_uint(prn, S_STRTKS, ev.start);
            attr_int(prn, S_PITCH, ev.pitch);
            attr_uint(prn, S_LENCOUNT, ev.len / TICKS_PER_STEP);
            attr_uint(prn, S_LENTKS, ev.len);
            if (ev.velocity)
                attr_int(prn, S_VELOCITY, ev.velocity);
            if (ev.cond)
                attr_int(prn, S_COND, ev.cond);
            if (value2)
                attr_int(prn, S_VALUE2, value2);   /* a ratchet's hit count (ratchet.h); stock's reader keeps it (seqfix.py) */
            break;
        case 2:
            attr_str(prn, S_TYPE, S_AUTO);
            attr_int(prn, S_VALUE, value);
            attr_int(prn, S_VALUE2, value2);
            if (ev.len >= TICKS_PER_STEP)
                attr_uint(prn, S_LENCOUNT, ev.len / TICKS_PER_STEP);
            break;
        case 3:
            attr_str(prn, S_TYPE, S_XYVALUE);
            attr_int(prn, S_VALUE, value);
            attr_int(prn, S_VALUE2, value2);
            break;
        case 4:
            attr_str(prn, S_TYPE, S_STEPLEN);
            attr_int(prn, S_VALUE, value);
            break;
        case 9:
            attr_str(prn, S_TYPE, S_SCENEITEM);
            attr_int(prn, S_SILAYER, ev.silayer);
            attr_int(prn, S_COND, ev.cond);
            break;
        }
        close_el(prn);
    }
    close_el(prn);
}

