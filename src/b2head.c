/*
 * The first 16 bytes of flash bank 2, and the bank 1 side that checks them.
 *
 * Bank 2 holds leaf DSP now (prism.c, confetti.c, insert_dsp.c), programmed to 0x08100000 over the USB poke and
 * persisting across bank 1 flashes and power cycles - all proven on his unit, see BANK2.md. What does NOT persist
 * is the pairing: a bank 1 image expects the bank 2 payload built beside it, and if the two drift apart the
 * engine would call into the wrong code. So build.sh stamps one id into both banks and fills in the length and a
 * sum over the payload after the link, and bank 1 checks all three before trusting any of it.
 *
 * The check is ADVISORY in this build, not protective: the audio engine can reach a relocated effect before the
 * GUI has ever drawn, so a bad bank 2 is reported (the version label gains a trailing "!") rather than prevented.
 * Making it protective means gating the registration of these three effect types on b2_ok(), which is where the
 * public loader will have to go, since a user with only BLACKBOX.bin and no extension file must still boot.
 *
 * 3.2.z: this comment is the whole change to bank 2. The id is a hash of the bank 2 sources and this file, so the
 * payload's body is byte for byte the 3.2.u one and only its id word differs - the smallest thing the card loader
 * (b2load.c) can be given to write, for its first write on hardware.
 * 3.3.b: and again, for the same reason - a new id makes his unit a "fresh" one whose bank 2 belongs to another
 * build, which is how a first install looks. The body is still the 3.2.u payload's.
 */
#include <stdint.h>

#define B2_MAGIC 0x21324242u             /* "BB2!" */
#define BANK2    0x08100000u
/* B2_ID from a literal word (ldr =, as b2.h): for some ids GCC builds the value from B2_MAGIC with up to three adds instead
   (4 B more for each check), so the cave's size followed the id. The same value, 6 B whatever the id. */
#define B2_ID_LIT() ({ uint32_t id_; __asm__("ldr %0, =%c1" : "=r"(id_) : "i"(B2_ID)); id_; })

__attribute__((used, section(".b2head")))
const uint32_t b2_header[4] = { B2_MAGIC, B2_ID, 0, 0 };   /* length and checksum are filled in after the link */

/* Bank 1: is the payload up there the one this image was built with, and is all of it there? */
int b2_ok(void)
{
    const volatile uint32_t *h = (const volatile uint32_t *)BANK2;
    if (h[0] != B2_MAGIC || h[1] != B2_ID_LIT())
        return 0;
    uint32_t len = h[2];
    if (len < 32u || len > 0xE0000u || (len & 31u))
        return 0;                        /* not a whole number of flash words, or past sector 6 */
    /* 2.6: 4 instructions a word (ldr with post-increment, add, cmp, branch) where GCC made 7 of the volatile loop. The
       same reads - one 32-bit load of each word from 0x08100010 up, in order, none cached away (asm volatile, memory
       clobber) - and the same sum; len >= 32 here, so the loop's first test was always true. It matters once a boot:
       the first b2_live after the meter's start scans the whole payload in whichever task asks first (test_wtdraw.py:
       a GUI frame; it grows with bank 2).
       2.6 again: 7 instructions per 4 words (one ldmia of 4, 4 adds, cmp, branch). ldmia loads its registers from
       ascending addresses, so the reads are still each payload word once, 32 bits wide, from 0x08100010 up, in order
       (test_b2scan.py traces them). len is a multiple of 32 and at least 32, so len - 16 is a whole number of 16-byte
       groups and the loop ends exactly at the payload's end; a 16-byte group starting 16-byte aligned never spans
       two flash words. Fixed registers keep the frame at 12 bytes (push r4, r5, lr), which is b2_step's: the
       deepest point of b2_paired and b2_present stays where it was. */
    register uint32_t chk __asm__("r12") = 0;
    register const uint32_t *p __asm__("r4") = (const uint32_t *)(BANK2 + 16u);
    register const uint32_t *end __asm__("lr") = (const uint32_t *)(BANK2 + len);
    __asm__ volatile("1:\n\t"
                     "ldmia %0!, {r0, r1, r2, r3}\n\t"
                     "add %1, r0\n\t"
                     "add %1, r1\n\t"
                     "add %1, r2\n\t"
                     "add %1, r3\n\t"
                     "cmp %0, %2\n\t"
                     "bcc 1b"
                     : "+l"(p), "+r"(chk) : "r"(end) : "r0", "r1", "r2", "r3", "cc", "memory");
    return chk == h[3];
}
