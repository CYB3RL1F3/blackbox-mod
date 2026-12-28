/*
 * The preset writer, streamed. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Stock: Save, Save As and Pack all end in FUN_08096754, which builds the whole project as a tinyxml2 XMLDocument
 * (about 6.4x the size of the preset.xml it makes) from the SDRAM top-down heap, and only then prints it to the file
 * (FUN_08097148). A big project runs the heap into the permanent allocations; the allocator then spins at `b .`
 * (0x0808a37c) and stock's watchdog resets the unit ~10 s later, at "Saving: 95%" (tester report, 10-24).
 *
 * This writes the same file with no document at all: it walks the same data in the same order and prints each
 * element straight through stock's own XMLPrinter (the printer FUN_08097148 makes, FIL set, Print = f_write per
 * fragment), with the calls stock's printer would make while visiting the document:
 *   element open  = OpenElement FUN_0804b810 (compact 0), what XMLPrinter::VisitEnter calls
 *   attribute     = Print(" %s=\"", name), PrintString(value, 0), Print("\""), VisitEnter's loop, inlined there
 *   element close = CloseElement FUN_0804b30c (compact 0), what VisitExit runs
 * Values are formatted as tinyxml2 stores them (SetAttribute: "%d" / "%u", strings copied as they are), so the
 * bytes are stock's; test_savexml.py runs both writers on the same loaded project and compares the files.
 *
 * The one thing a document does that a stream does not: tinyxml2 adds an attribute with FindOrCreateAttribute, so
 * setting a name twice on one element keeps ONE attribute, where the name first appeared, with the value set last.
 * Only <params> can meet that (its names come from the settings store, which does not refuse a repeated id), and
 * params() below reproduces it.
 *
 * Heap: none. The printer lives on this stack (as it does in FUN_08097148); Print's 0x200 buffer is inside it.
 * Errors: as FUN_08097148. No FIL -> 0; f_open fails -> "Unable to open %s for writing" (an empty printf stub) and 0;
 * otherwise 1, whatever f_write said (Print never looks at it).
 * Watchdog: the disk task's stamp (FUN_080469c4, one store: stamp A = the supervisor's block counter) is refreshed at
 * every element, so a slow card cannot starve it while elements are still being written. A write that stops coming
 * back still trips it: the stamp only moves when the next element starts.
 */
#include <stdint.h>

#define FN(addr) ((addr) | 1u)

#include "savexml.inc"

int b2_live(void);
void eqx_save_b2(void *prn);   /* eqx.c: <eqpoint .../> x the EQ's points 5-60 */

static void session(void *prn, uint8_t *d)
{
    open_el(prn, S_DOCUMENT);
    open_el(prn, S_SESSION);
    attr_int(prn, S_VERSION, 2);
    for (int col = 0; col < 5; col++)
        for (int row = 0; row < 4; row++)
        {
            uint8_t *pad = PAD(d, row, col);
            open_el(prn, S_CELL);
            attr_int(prn, S_ROW, row);
            attr_int(prn, S_COLUMN, col);
            attr_int(prn, S_LAYER, 0);
            attr_str(prn, S_FILENAME, fw_cstr(pad + PAD_NAME));
            params(prn, pad);
            modsources(prn, pad);
            open_el(prn, S_SLICES);
            uint32_t pos;
            for (uint32_t i = 0; fw_slice_get(pad + PAD_SLICES, i, &pos); i++)
            {
                open_el(prn, S_SLICE);
                attr_int(prn, S_POS, pos);
                close_el(prn);
            }
            close_el(prn);
            close_el(prn);
        }
    for (int col = 0; col < 5; col++)
        for (int row = 0; row < 4; row++)
            for (int sub = 0; sub < 4; sub++)
            {
                open_el(prn, S_CELL);
                sequence(prn, SEQ(d, row, col, sub), row, col, 1, sub);
                close_el(prn);
            }
    for (int i = 0; i < 32; i++)
    {
        open_el(prn, S_CELL);
        sequence(prn, SECTION(d, i), i, 0, 2, 0);
        close_el(prn);
    }
    for (int i = 0; i < 5; i++)
    {
        open_el(prn, S_CELL);
        attr_int(prn, S_ROW, i);
        attr_int(prn, S_LAYER, 3);
        params(prn, FX(d, i));
        modsources(prn, FX(d, i));
        if (i == 2 && b2_live())
            eqx_save_b2(prn);                      /* the EQ record: its points 5-60 (eqx.c, bank 2) */
        close_el(prn);
    }
    for (int i = 0; i < N_ASSETS; i++)
    {
        uint8_t *name = ASSET_NAME(d, i);
        if (fw_empty(name))
            continue;
        open_el(prn, S_CELL);
        attr_int(prn, S_ROW, i);
        attr_str(prn, S_FILENAME, fw_cstr(name));
        params(prn, name - 0x10);
        close_el(prn);
    }
    open_el(prn, S_CELL);
    params(prn, GLOBAL(d));
    close_el(prn);
    close_el(prn);
    close_el(prn);
}

/* Called where stock calls FUN_08096754(path, buf, size, data); the same arguments, the same result. */
int savexml(const char *path, void *buf, uint32_t size, uint8_t *data)
{
    (void)buf;
    (void)size;
    void *fil = FIL_PTR;
    if (!fil)
        return 0;
    fw_memset(fil, 0, 0x58);
    if (fw_f_open(fil, path, FA_WRITE_CREATE))
    {
        fw_printf(MSG_OPEN, path);
        return 0;
    }
    uint32_t prn[PRN_WORDS];
    fw_printer(prn, fil, 0, 0);
    /* XMLPrinter::VisitEnter(document): entities on (the document's flag), the BOM (the writer sets it) */
    ((uint8_t *)prn)[0x4c] = 1;
    fw_print(prn, FMT_S, BOM);
    /* Visit(declaration), the first node: nothing before it, so no newline */
    ((uint8_t *)prn)[0x3c] = 0;
    fw_print(prn, FMT_DECL, DECL);
    session(prn, data);
    fw_f_close(fil);
    /* ~XMLPrinter: its two arrays, if either outgrew its own storage */
    prn[0] = PRINTER_VT;
    if (prn[0xd4 / 4] != (uint32_t)&prn[0xd8 / 4])
        fw_free((void *)prn[0xd4 / 4]);
    if (prn[2] != (uint32_t)&prn[3])
        fw_free((void *)prn[2]);
    return 1;
}
