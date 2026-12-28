/*
 * A MIDI CC slot moves the knob itself (2.7, src/ccabs.c). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2.
 * What the other bank-2 files ask of it.
 */
#ifndef CCABS_H
#define CCABS_H
#include <stdint.h>

/* once a GUI frame (wavetable_b2.c wt_poll_b2, before ccv_frame): the MIDI object's lookup swapped once a
   boot, the cells' CC slots read, a CC that moved sets its knob */
void cca_frame(void);
/* the slot (source src, target dest) of the cell whose settings store is `store` is one this moves the knob for: its
   engine entry reads 0 (GUI task; ccvis.c: no heard value of its own) */
int cca_moves(const uint8_t *store, unsigned dest, unsigned src);
/* seqsrc.c (audio task): the slot command cmd binds a MIDI Vol / MIDI Pan slot this moves the knob for: no source */
int cca_ctl(const uint8_t *cmd);
/* stepmod.c sm_mode_b2: sequence q (row x 4 + column) goes to the engine (GUI task; ccabs.c: a load is told by it) */
void cca_seq(unsigned q);
/* seqfile.c (GUI task), a .seq takes sequence q's place while it plays. cca_seq_at: where a CC slot of it (target dest,
   source src, amount; eu: it is EUCLID) puts its knob by the controller's present value, so that it begins with it; -1:
   not a knob this moves, or the controller was never sent. cca_seq_new: its slots are in the cell and about to be bound:
   its keys are made now, so that the bind finds them */
int cca_seq_at(unsigned dest, unsigned src, int32_t amount, int eu);
void cca_seq_new(unsigned q);

/* struct cca (ccabs.c, D2 SRAM's last KB): the MIDI object's vtable copy, the keys in use, a count that moves whenever a
   slot starts or stops being one ccabs.c moves the knob for. Read only once the MIDI object points at the copy: the
   block is then written (ccabs.c's install), never a word unwritten since power-on. The object is in SDRAM. */
#define CCA_BLOCK  0x30047c00u
#define CCA_VTCOPY (CCA_BLOCK + 0x0cu)
#define CCA_HI     (CCA_BLOCK + 0x75u)
#define CCA_GEN    (CCA_BLOCK + 0x78u)
#define CCA_CTL    (CCA_BLOCK + 0x3f5u)
static inline __attribute__((always_inline)) int cca_running(void)
{
    uint32_t m = *(const volatile uint32_t *)0x240445d0u;
    return m - 0xc0000000u < 0x04000000u - 0x400u && !(m & 3u) && *(const volatile uint32_t *)m == CCA_VTCOPY;
}
/* the keys in use (0: none, or ccabs.c not running: nothing moves a knob) */
static inline __attribute__((always_inline)) unsigned cca_keys(void)
{
    return cca_running() ? *(const volatile uint8_t *)CCA_HI : 0u;
}
/* a MIDI Vol / MIDI Pan key was made since ccabs.c started (0: none, or not running) */
static inline __attribute__((always_inline)) unsigned cca_ctls(void)
{
    return cca_running() ? *(const volatile uint8_t *)CCA_CTL : 0u;
}
/* ccvis.c's signature: moves whenever a slot starts or stops being one ccabs.c moves (0 while it is not running). For
   wt_poll_b2's callees after it only: cca_frame has run this frame, so the MIDI object, once it exists (the word
   0 before), points at the copy only if the block is written */
static inline __attribute__((always_inline)) uint32_t cca_gen(void)
{
    uint32_t m = *(const volatile uint32_t *)0x240445d0u;
    return m && *(const volatile uint32_t *)m == CCA_VTCOPY ? *(const volatile uint32_t *)CCA_GEN : 0u;
}

#endif
