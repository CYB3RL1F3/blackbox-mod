/* Pad and sequence names: three settings of four characters each in the cell's store. */
#ifndef NAME_H
#define NAME_H

#define NAME_WORDS 3
#define NAME_MAX   (4 * NAME_WORDS)

/* name.c, bank 1: the words' registration and their defaults (every cell's store holds them, bank 2 or not) */
void name_register(void *table);
void name_defaults(void *store);
/* rename.c, bank 2: call only with b2_live() */
int name_get(const void *store, char *out);       /* out: NAME_MAX + 1 bytes; returns the length, 0 = no name */
void name_set(void *store, const char *text);

#endif
