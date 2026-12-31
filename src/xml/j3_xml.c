/*
 * CYBERBOX's own settings at their defaults, which savexml.c leaves out of preset.xml. Original 1010music Blackbox, 3.1.9.
 * Bank 1, so the file does not depend on bank 2: with or without it, a project that uses none of CYBERBOX's settings
 * saves byte for byte as JOEBOX 2 saves it (JOEBOX 2's own file does not depend on bank 2 either).
 *
 * Why it is safe (research 12-20, emulated on stock, JOEBOX 2 and CYBERBOX): the only reader of a cell's <params>,
 * FUN_08095910, runs after FUN_08096ad8 has reset EVERY cell of the block to its type's defaults (project load, its
 * fallback, Pack, Clean; New regenerates a reset block), and an attribute it does not find leaves the default. Undo,
 * copy / paste and mode switches copy whole stores and never meet the XML. So a file without these attributes loads to
 * exactly the same stores (no bigger file, so no more heap to load it: a load takes ~4.6 x preset.xml of it). The
 * defaults come from bank-1 hooks whether bank 2 is there or not, and every one of these ids is registered either way
 * (chopmode.c chop_register), so the skip means the same thing on a unit without it.
 *
 * Keyed by the cell's type, never by the id alone (ids 8, 9 and 0xb mean other things, with other defaults, in other
 * cell types). The order matters: a pattern layer reads the first 5 entries, a pad (3) and an empty pad (0x4c) all 17.
 * (0x195, a sequence's EUCLID setting, is among a pad's 17: no pad's store holds it, so a pad is never asked about it.)
 * The values are the ones the defaults hooks add (chopmode.c chop_defaults, padcolour.c padcol_defaults /
 * seq_defaults, name.c name_defaults); test_savexml.py checks the two agree. NEVER change one of these defaults later
 * without writing the value explicitly: an omitted value means "this build's default".
 * LFO 1 on an empty pad is NOT here: stock gives an empty pad none, and an empty Oscillator / Wavetable pad that has
 * one (chopmode.c lfo1_add) must write all six, or the loader would not give it them back (lfo1_load).
 */
#include <stdint.h>

struct j3_def
{
    uint16_t id;
    int16_t value;
};

static const struct j3_def defs[17] = {
    {0x181, 0},
    {0x185, 0},
    {0x187, 0},
    {0x18a, 0}, /* Color, the name: pads and sequences */
    {0x195, 0}, /* EUCLID: sequences (euclid.c) */
    {0x18b, 0},
    {0x192, 0},
    {0x193, 1000},
    {0x163, 9},
    {0x165, 0}, /* Wavetable: Wave, Position, Sweep, Decay,
                   Detune - pads (Decay, Detune: Osc. too) */
    {0x13d, 0},
    {0x13e, 50},
    {0x13f, 0},
    {0x140, 0},
    {0x141, 0},
    {0x142, 1}, /* Oscillator: Shape, Width, Sub, Sync,
                FM, FM Ratio - pads */
    {0x164, 0}, /* Wavetable: Unison - pads */
};

/* CYBERBOX's setting `id` among the first n of the table, else 0 */
static const struct j3_def *j3_def(uint32_t id, unsigned n)
{
    for (const struct j3_def *d = defs; d < defs + n; d++)
        if (d->id == id)
            return d;
    return 0;
}

/* 1 = `id` of a cell of type `type` (vcall slot 0: 3 = a pad, 0x4c = an empty pad, 0x47 = a pattern layer) holds its
   CYBERBOX default, `value`: savexml.c writes nothing for it */
int j3_xml_default(uint32_t type, uint32_t id, int32_t value)
{
    if ((id >> 2) - (0x13du >> 2) > (0x195u >> 2) - (0x13du >> 2)) /* the table's ids are all in 0x13d .. 0x195
                                    (this takes 0x13c .. 0x197): any other id, most of a save's (stock's own), is
                                    answered without the scan (test_wtrender.py) */
        return 0;
    const struct j3_def *d = j3_def(id, type == 0x47u ? 5u : type == 3u || type == 0x4cu ? 17u
                                                                                         : 0u);
    return d && d->value == value;
}

/* 1 = `id` is one of CYBERBOX's own settings (chopmode.c chop_set: only a pad or a pattern layer is given one) */
int j3_setting(uint32_t id)
{
    return j3_def(id, 17u) != 0;
}
