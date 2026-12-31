/* SCRIPT (2.13): what its files use of the firmware's FatFs (scr_file.c, scr_pack.c, scr_xml.c). Disk task. */
#ifndef SCR_CARD_H
#define SCR_CARD_H
#include <stdint.h>
#include "scripts/scr_load.h"

#define fw_f_open ((int (*)(void *, const char *, int))FW_FUNCTION(0x08086534))
#define fw_f_read ((int (*)(void *, void *, uint32_t, uint32_t *))FW_FUNCTION(0x08086866))
#define fw_f_close ((int (*)(void *))FW_FUNCTION(0x08086d76))
#define fw_f_stat ((int (*)(const char *, void *))FW_FUNCTION(0x0808724a))
#define CARD ((void *)0x240021a4u)         /* stock's object for the card */
#define FIL_SIZE_LOW 4u                    /* words of the FIL: the file's bytes */
#define FIL_SIZE_HIGH 5u
#define FA_READ 1
enum { FR_OK, FR_NO_FILE = 4, FR_NO_PATH, FR_INVALID_NAME, FR_DENIED };
#endif
