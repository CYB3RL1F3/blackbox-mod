/*
 * A stock function called from bank 1: FN(0x0808c0d8) is that function's address as a SYMBOL (build.sh gives stk_0x0808c0d8 its
 * value), so a call is one BL (4 bytes) instead of a load from a literal pool and a BLX (8 bytes with the pool's word), and one
 * load less to run. Same function, same arguments. For code only: a table that holds an address keeps the number.
 */
#ifndef STOCK_H
#define STOCK_H
#ifdef __arm__
#define FN(addr) ({ extern void stk_##addr(void) __asm__("stk_" #addr); stk_##addr; })
#else
#define FN(addr) ((addr) | 1u)      /* the Mac builds of these files (host/): never called */
#endif
#endif
