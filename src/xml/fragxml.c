/*
 * savexml.c's writer text compiled for bank 2 (which may not call bank 1's copy): what clipfile.c and seqfile.c write
 * their <cell>s with. Disk task, on the printer saveload.c opens. Flash bank 2, leaf code: stock at fixed addresses.
 */
#include <stdint.h>
#include "files/saveload.h"
#define SX_BANK2 1
#define FN(addr) ((addr) | 1u)
#pragma GCC diagnostic ignored "-Wunused-function"
#include "xml/savexml.inc"

void fx_open(void *prn, const char *name) { open_el(prn, name); }
void fx_close(void *prn) { close_el(prn); }
void fx_str(void *prn, const char *name, const char *value) { attr_str(prn, name, value); }
void fx_int(void *prn, const char *name, int32_t v) { attr_int(prn, name, v); }
void fx_params(void *prn, uint8_t *cell) { params(prn, cell); }
void fx_mods(void *prn, uint8_t *cell) { modsources(prn, cell); }
void fx_sequence(void *prn, uint8_t *seq, int row, int column, int layer, int sub)
{
    sequence(prn, seq, row, column, layer, sub);
}
