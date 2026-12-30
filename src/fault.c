/*
 * WHERE DID IT DIE? The instrument, rebuilt 2026-10-11 because the previous one could not survive the event it was
 * built to measure. Three "facts" about the Relapse hang came out of it and all three were artifacts:
 *
 *   1. "The fault recorder caught nothing, so nothing faulted." The record was 13 words at 0x38800fd0, and backup
 *      SRAM ENDS AT 0x38800fff - so its last word landed at 0x38801000, outside the 4 KB. That write bus-faults
 *      INSIDE the fault handler, which escalates to lockup, and the magic (written last, deliberately) never
 *      lands. A genuine fault therefore left no record. test_fault.py now runs the recorder and fails on the
 *      overrun; the layout below is bounded by a static assert instead of a comment.
 *   2. "All the fault status registers were clear." CFSR / HFSR live in the SCB, which every reset clears, so
 *      after the watchdog reboot they are ALWAYS clear. The reading carried no information.
 *   3. "MODE said Munchi was the last type to complete a block", and the 3.2.p breadcrumb likewise - both are
 *      rewritten by the delay's every audio block, so within a millisecond of the reboot they describe the
 *      REBOOTED unit. Proved on the test unit over USB: a sentinel poked into the crumb was gone before the read back.
 *
 * So: the trail is now LATCHED AT BOOT (instrument_boot, called once per boot from master_alloc) into a saved copy
 * that the running unit never touches, and the reset itself is caught in the act - the window watchdog's early
 * wakeup interrupt fires one tick (~5 ms) before it resets the unit, and its handler records the PC the CPU was
 * spinning on.
 *
 * BACKUP SRAM, 4 KB at 0x38800000, and the free span above master.c's PRISM_CHECK is 0x38800f78..0x38800fff:
 *   0x38800f78  FAULT   13 words  magic "FLT1", PC, LR, xPSR, CFSR, HFSR, MMFAR, BFAR, EXC_RETURN, r0-r3
 *   0x38800fac  WDG      8 words  magic "WDG1", PC, LR, xPSR, stamp A age, stamp B age, misses, CR | SR << 16
 *   0x38800fcc  TRAIL    6 words  the live breadcrumb ring (munchi.cpp's DROP), newest at TRAIL_IDX
 *   0x38800fe4  IDX      1 word   boot count << 8 | ring index
 *   0x38800fe8  SAVED    6 words  the ring as it stood when the unit last booted: the trail INTO the hang
 */
#include <stdint.h>

#define BKP_END    0x38801000u                 /* backup SRAM is 4 KB: nothing may be written at or above this */

#define FAULT_REC  ((volatile uint32_t *)0x38800f78u)   /* was 0x38800fd0, which is where the overrun came from */
#define FAULT_WORDS 16
#define FAULT_MAGIC 0x31544c46u                /* "FLT1" */

#define WDG_REC    ((volatile uint32_t *)0x38800fb8u)
#define WDG_WORDS  8
#define WDG_MAGIC  0x31474457u                 /* "WDG1" */

#define BOOT_REC   ((volatile uint32_t *)0x38800fd8u)
#define BOOT_WORDS 4
#define BOOT_MAGIC 0x31544f42u                 /* "BOT1" */

#define SP_LOW     ((volatile uint32_t *)0x38800fe8u)   /* [0] lowest SP the delay dispatch has ever run at, [1] last */
#define SP_WORDS   2

/*
 * The trails (and, from 0x388003c8, b2.h's three bank 2 words) live in the OTHER free hole - 0x38800384..0x388003ff, the 124 bytes between od.c's bank (0x384 long)
 * and comp.c at 0x38800400 - because the GUI and the audio task each need their own ring. 3.2.q shared one, and
 * six GUI page-builds in a burst flushed every audio crumb out of it, which is exactly the window we needed to see.
 */
#define AUD        ((volatile uint32_t *)0x38800384u)
#define GUI        ((volatile uint32_t *)0x38800394u)
#define AUD_SAVED  ((volatile uint32_t *)0x388003a4u)
#define GUI_SAVED  ((volatile uint32_t *)0x388003b4u)
#define RING_IDX   (*(volatile uint32_t *)0x388003c4u)  /* audio index in bits 0-7, GUI index in bits 8-15 */
#define RING_LEN   4

_Static_assert((uint32_t)(0x38800f78u + FAULT_WORDS * 4) <= 0x38800fb8u, "the fault record overlaps the watchdog record");
_Static_assert((uint32_t)(0x38800fb8u + WDG_WORDS * 4) <= 0x38800fd8u, "the watchdog record overlaps the boot record");
_Static_assert((uint32_t)(0x38800fd8u + BOOT_WORDS * 4) <= 0x38800fe8u, "the boot record overlaps the SP watermark");
_Static_assert((uint32_t)(0x38800fe8u + SP_WORDS * 4) <= BKP_END, "the SP watermark runs past the end of backup SRAM");
_Static_assert((uint32_t)(0x388003c4u + 4) <= 0x38800400u, "the trails run into comp.c's state at 0x38800400");
_Static_assert((uint32_t)0x38800384u >= 0x38800384u, "the trails must start above od.c's 0x384-byte bank");

#define CFSR   (*(volatile uint32_t *)0xe000ed28u)
#define HFSR   (*(volatile uint32_t *)0xe000ed2cu)
#define MMFAR  (*(volatile uint32_t *)0xe000ed34u)
#define BFAR   (*(volatile uint32_t *)0xe000ed38u)
#define AIRCR  (*(volatile uint32_t *)0xe000ed0cu)

/*
 * The window watchdog, set up by stock's HAL at 0x08046968: prescaler /128, counter 0x7f, window 0x7f (so no
 * early-refresh trap) and EWI OFF. It is fed from a supervisor at 0x08046994 that refreshes only while BOTH of two
 * task stamps are within 3,749 of its own free-running counter - so a reset means one monitored task stopped
 * checking in, and the two ages below say which. The object holding them is at 0x2400a584 (the literal the
 * supervisor's caller loads at 0x0804cb28); the HAL handle follows it at 0x2400a590.
 */
#define WWDG_CR   (*(volatile uint32_t *)0x50003000u)
#define WWDG_CFR  (*(volatile uint32_t *)0x50003004u)
#define WWDG_SR   (*(volatile uint32_t *)0x50003008u)
#define WWDG_EWI  (1u << 9)
#define WDG_SUP   ((volatile uint32_t *)0x2400a584u)   /* +0 stamp A, +4 stamp B, +8 the supervisor's own counter */

#define NVIC_ISER0 (*(volatile uint32_t *)0xe000e100u)
#define NVIC_IPR0  (*(volatile uint8_t *)0xe000e400u)  /* IRQ 0 = WWDG1 */

/* The reset cause, which stock clears for itself at 0x0804695e - readable only this early. Offsets cross-checked
   against the two RCC registers our own code already used: AHB4ENR 0x580244e0 (od.c) and AHB1ENR 0x580244d8
   (usbdev.c), which puts the block at 0x58024400 and RSR at its +0xd0 as the reference manual has it. */
#define RCC_RSR    (*(volatile uint32_t *)0x580244d0u)

void bkp_enable(void);                         /* od.c: clock on, backup-domain writes allowed */

/*
 * THE DATA CACHE ATE EVERY RECORD THIS FILE EVER WROTE. Backup SRAM is covered by no MPU region, so it falls under
 * the privileged default map: normal memory, write-back cached. A record written here and followed microseconds
 * later by SYSRESETREQ is still only in the cache when the core resets, and a reset does not write the cache out.
 * 3.2.o, 3.2.q and 3.2.r all "caught nothing" for this reason, and no suite could show it because the emulator has
 * no cache. Measured on the test unit 2026-10-11: a KNOWN fault (the unaligned trap) left the software-reset signature
 * in RCC_RSR and no record; with backup SRAM made non-cacheable over USB the same fault left the record.
 * So: clean every line of the 4 KB out to the SRAM, then DSB so the writes have actually completed, and only then
 * ask for the reset. The crumb rings get the same treatment for free, so the saved trail is exact, not stale.
 */
#define DCCMVAC (*(volatile uint32_t *)0xe000ef68u)    /* data cache: write the line holding this address to memory */

#ifndef FAULT_SHOW
static void bkp_flush(void)
{
    for (uint32_t a = 0x38800000u; a < BKP_END; a += 32u)
        DCCMVAC = a;
    __asm volatile("dsb\n isb");
}
#endif

/*
 * Is a stacked frame pointer worth dereferencing? On a STACKING fault the hardware could not push the frame at
 * all, so the pointer it hands us is wherever SP had wandered - and 3.2.q's recorder read frame[6] as its first
 * act, which faults again inside the handler and locks the CPU up: no record, no interrupts, and the watchdog
 * resets it looking exactly like a spin. That is the one fault class this instrument still could not see, and it
 * is the leading candidate for the Relapse hang, so the frame is now checked before it is read.
 */
static int frame_ok(uint32_t sp)
{
    static const uint32_t lo[] = {0x20000000u, 0x24000000u, 0x30000000u, 0x38000000u, 0xC0000000u};
    static const uint32_t hi[] = {0x20020000u, 0x24080000u, 0x30048000u, 0x38010000u, 0xC4000000u};
    if (sp & 7u)                               /* the exception frame is 8-byte aligned, always */
        return 0;
    for (unsigned i = 0; i < sizeof lo / sizeof *lo; i++)
        if (sp >= lo[i] && sp + 0x20u <= hi[i])
            return 1;
    return 0;
}

#ifdef FAULT_SHOW
/*
 * THE DIAGNOSTIC BUILD (FAULT_SHOW=1 ./build.sh; first 2026-10-14, rewritten small for DIAG25). The records above are
 * lost to a unit that resets at once, so instead the record is drawn on the screen and the unit holds there for a
 * photo. Nothing of stock's is called: the picture goes straight into the frame buffer each LTDC layer scans out, and
 * is cleaned out of the data cache line by line. Stock sets both layers up as 320 x 240 ARGB1555 (PFCR 3, pitch 640
 * bytes, 240 lines: read in fwrig after stock's own init; PFCR 3 also read off the test unit), and a layer whose PFCR
 * reads anything else (not set up yet) is left alone. The window watchdog keeps running under a fault handler, so
 * every line and every wait feeds it: stock's HAL_WWDG_Init (0x08046968) sets window = counter = 0x7f, so a refresh is
 * never early. Stock never starts the independent watchdog (no IWDG address or key in the image).
 * The screen: ten rows of eight hex digits, top down, the record's words 0..9 (word 0 is the record's own magic:
 * 31544C46 "FLT1" a fault, 31474457 "WDG1" the watchdog, bbbbbbbb the card loader's restart). Digits are 3 x 5 blocks
 * of 4 x 4 pixels, b and d lower case so they are not 8 and 0.
 * Hand-written (the compiler's came to 400 bytes, this to 292, and the RELEASE cave had 296 left), and in a section of
 * its own (.diag), which src/cave.ld.in puts at the very end of the cave, so the rest of the cave moves only by what
 * this build changes in b2load.c, cpu.c and fault.c (+8, -2 and -40 bytes). bkp_flush is left out of this build: it
 * only matters before a reset, and here none follows.
 */
void diag_screen(const volatile uint32_t *rec, uint32_t cycles);   /* cycles 0: never returns */

/*
 * THE CARD LOADER'S RESTART, made visible (b2load.c). The screen's record is backup SRAM from 0x388003c4: rows 1..3
 * are b2.h's own three words as they stand, rows 4..9 the free words above them (0x388003d4..0x388003e8, below comp.c
 * at 0x38800400); word 0 is fault.c's RING_IDX, which takes the tag (only the reset comes after). diag_snap writes the
 * state that DECIDED the write, once the loader has looked (the rescan after a write takes the mark down and clears
 * the flags); diag_restart adds the rest at the restart itself and holds ~8 s first (3.2e9 core cycles: 8 s at
 * 400 MHz, 6.7 s at 480), with interrupts off, so nothing redraws the screen - and nothing runs after it but the reset.
 *   0 bbbbbbbb   1 B2_MARK now (0: the rescan took it down)   2 B2_TRIES_ID   3 B2_TRIES_N, the try count
 *   4 b2chk when the loader looked   5 B2_MARK then   6 FLASH_SR2 then
 *   7 the return address into b2_load_poll (restart's caller)   8 RCC_RSR at this boot (why the last reset)
 *   9 boots counted (the boot record's count)
 */
_Static_assert(0x388003c4u + 10u * 4u <= 0x38800400u, "the loader's screen runs into comp.c's state at 0x38800400");
_Static_assert(0x388003c4u + 0xc18u == 0x38800fd8u + 4u, "diag_restart reads BOOT_REC[1] and [2] at these offsets");

__asm__(
    "   .pushsection .diag,\"ax\",%progbits\n"
    "   .syntax unified\n"
    "   .thumb\n"
    "   .p2align 2\n"
    /* diag_draw(r0 = the record): every pixel of each layer, white or opaque black. r0, r4-r7 kept. */
    "   .type diag_draw, %function\n"
    "   .thumb_func\n"
    "diag_draw:\n"
    "   push    {r4-r7, lr}\n"
    "   adr.w   r12, .Ldfont\n"
    "   ldr.w   lr, .Ldccmvac\n"
    "   ldr     r4, .Lltdc\n"               /* layer 1's registers; layer 2's are 0x80 on */
    "1: ldr     r2, [r4, #0x10]\n"          /* LxPFCR */
    "   cmp     r2, #3\n"
    "   bne     7f\n"                       /* not ARGB1555 (not set up yet): leave it */
    "   ldr     r5, [r4, #0x28]\n"          /* LxCFBAR: two pixels a word */
    "   movs    r6, #0\n"                   /* y */
    "2: ldr     r2, .Lwwdg\n"
    "   movs    r3, #0xff\n"
    "   str     r3, [r2]\n"                 /* feed the window watchdog, every line */
    "   lsrs    r3, r6, #2\n"               /* the 4 x 4 block row */
    "   movs    r2, #6\n"
    "   udiv    r7, r3, r2\n"               /* the text row */
    "   mls     r3, r7, r2, r3\n"           /* the block row in it: 0 a gap, 1..5 the glyph's */
    "   ldr.w   r7, [r0, r7, lsl #2]\n"     /* the word it shows */
    "   movs    r2, #0\n"                   /* the line's 32 blocks, the leftmost in bit 31 */
    "   cbz     r3, 4f\n"
    "   adds    r2, #1\n"                   /* a marker, shifted out by the eighth digit */
    "   add.w   r3, r3, r3, lsl #1\n"
    "   rsb     r3, r3, #15\n"              /* the shift that brings this glyph row to bits 2..0 */
    "5: lsrs    r1, r7, #28\n"              /* the next digit, most significant first */
    "   lsls    r7, r7, #4\n"
    "   ldrh.w  r1, [r12, r1, lsl #1]\n"
    "   lsrs    r1, r3\n"
    "   and     r1, r1, #7\n"
    "   lsls    r2, r2, #4\n"               /* a gap block, then its three; C = the marker leaving */
    "   orrs    r2, r1\n"
    "   bcc     5b\n"
    "4: movs    r1, #0\n"                   /* w, the word in the line */
    "3: lsrs    r3, r1, #1\n"               /* the block column */
    "   lsl.w   r3, r2, r3\n"               /* 32 and over shift it all out: black */
    "   asrs    r3, r3, #31\n"
    "   orr     r3, r3, #0x80008000\n"      /* white, or black with the alpha bit set (opaque) */
    "   str     r3, [r5], #4\n"
    "   adds    r1, #1\n"
    "   lsls    r3, r1, #29\n"
    "   bne     6f\n"
    "   subs    r3, r5, #4\n"
    "   str.w   r3, [lr]\n"                 /* DCCMVAC: the 32-byte line just finished, out to the SDRAM */
    "6: cmp     r1, #160\n"
    "   bne     3b\n"
    "   adds    r6, #1\n"
    "   cmp     r6, #240\n"
    "   bne     2b\n"
    "7: adds    r4, #0x80\n"
    "   lsls    r2, r4, #24\n"              /* bit 7: clear at layer 2's registers, set past them */
    "   bpl     1b\n"
    "   dsb     sy\n"
    "   pop     {r4-r7, pc}\n"
    "   .size diag_draw, . - diag_draw\n"
    /* diag_screen(r0 = the record, r1 = core cycles, 0 = for ever): drawn, and drawn again every 2^22 feeds (tens of
       ms on the unit, several frames), so a DMA2D transfer started before the stop, or a layer address changed for
       the next frame, never stays on top of it. The hold is timed by the cycle counter, which cpu.c starts at the
       audio task's first wake (TRCENA, the lock, CYCCNTENA) - before the card loader can run. */
    "   .global diag_screen\n"
    "   .type diag_screen, %function\n"
    "   .thumb_func\n"
    "diag_screen:\n"
    "   push    {r5-r7, lr}\n"
    "   mov     r5, r1\n"
    "   ldr     r6, .Ldwt\n"
    "   ldr     r7, [r6]\n"                 /* DWT_CYCCNT at the start */
    "1: bl      diag_draw\n"                /* which keeps r0, the record */
    "   mov.w   r1, #0x400000\n"
    "2: ldr     r2, .Lwwdg\n"
    "   movs    r3, #0xff\n"
    "   str     r3, [r2]\n"                 /* WWDG_CR: WDGA + counter 0x7f, a refresh */
    "   cbz     r5, 3f\n"
    "   ldr     r3, [r6]\n"
    "   subs    r3, r3, r7\n"
    "   cmp     r3, r5\n"
    "   bhs     4f\n"
    "3: subs    r1, #1\n"
    "   bne     2b\n"
    "   b       1b\n"
    "4: pop     {r5-r7, pc}\n"
    "   .size diag_screen, . - diag_screen\n"
#ifdef DIAG_RESTART
    /* (DIAG_RESTART=1 only: the shipped CYBER2.5 leaves the loader's screen out, for the installer's size limit) */
    /* diag_snap(): b2chk, B2_MARK and FLASH_SR2 as the loader decides (b2load.c b2_load_poll) */
    "   .global diag_snap\n"
    "   .type diag_snap, %function\n"
    "   .thumb_func\n"
    "diag_snap:\n"
    "   push    {r3, lr}\n"
    "   bl      bkp_enable\n"
    "   ldr     r3, .Ldrec\n"
    "   ldr     r2, .Lb2chk\n"
    "   ldrb    r2, [r2]\n"
    "   str     r2, [r3, #16]\n"            /* 4 b2chk */
    "   ldr     r2, [r3, #4]\n"
    "   str     r2, [r3, #20]\n"            /* 5 B2_MARK */
    "   ldr     r2, .Lsr2\n"
    "   ldr     r2, [r2]\n"
    "   str     r2, [r3, #24]\n"            /* 6 FLASH_SR2 */
    "   pop     {r3, pc}\n"
    "   .size diag_snap, . - diag_snap\n"
    /* diag_restart(): from restart() (b2load.c), just before SYSRESETREQ. Interrupts stay off until the reset. */
    "   .global diag_restart\n"
    "   .type diag_restart, %function\n"
    "   .thumb_func\n"
    "diag_restart:\n"
    "   cpsid   i\n"
    "   ldr     r0, .Ldrec\n"
    "   mov.w   r1, #0xbbbbbbbb\n"
    "   str     r1, [r0]\n"                 /* 0 the tag */
    "   str.w   lr, [r0, #28]\n"            /* 7 restart's caller */
    "   ldr.w   r1, [r0, #0xc18]\n"
    "   str     r1, [r0, #32]\n"            /* 8 RCC_RSR at this boot (BOOT_REC[1]) */
    "   ldr.w   r1, [r0, #0xc1c]\n"
    "   str     r1, [r0, #36]\n"            /* 9 the boot count (BOOT_REC[2]) */
    "   ldr     r1, .Lhold\n"
    "   b       diag_screen\n"              /* returns to restart(), which resets */
    "   .size diag_restart, . - diag_restart\n"
#endif
    "   .p2align 2\n"
    ".Lltdc:    .word 0x50001084\n"
    ".Lwwdg:    .word 0x50003000\n"
    ".Ldccmvac: .word 0xe000ef68\n"
    ".Ldwt:     .word 0xe0001004\n"
#ifdef DIAG_RESTART
    ".Ldrec:    .word 0x388003c4\n"         /* the loader screen's record (DIAG_RESTART only: unused otherwise) */
    ".Lb2chk:   .word 0x2405fff3\n"         /* cpu.c's b2chk: cpu_state at 0x2405ffd0, + 0x23 */
    ".Lsr2:     .word 0x52002110\n"         /* FLASH_SR2 */
    ".Lhold:    .word 3200000000\n"
#endif
    /* 3 x 5 hex digits: the top row in bits 14..12, a row's left block in its highest bit */
    ".Ldfont:   .hword 0x7b6f, 0x2c97, 0x73e7, 0x73cf, 0x5bc9, 0x79cf, 0x79ef, 0x7292\n"
    "           .hword 0x7bef, 0x7bcf, 0x2bed, 0x49ef, 0x7927, 0x13ef, 0x79e7, 0x79e4\n"
    "   .popsection\n");
#endif

/* Called from the handler with the exception frame and EXC_RETURN. */
void fault_record(uint32_t *frame, uint32_t exc_return)
{
    uint32_t sp = (uint32_t)frame;
    int ok = frame_ok(sp);
    bkp_enable();
    /* The registers first: these come from the core, not from memory, so they land even if the frame is unreadable.
       CFSR's STKERR / MSTKERR / bit 4 is what names a stacking fault, and HFSR's FORCED bit says it escalated. */
    FAULT_REC[4] = CFSR;
    FAULT_REC[5] = HFSR;
    FAULT_REC[6] = MMFAR;
    FAULT_REC[7] = BFAR;
    FAULT_REC[8] = exc_return;
    FAULT_REC[9] = sp;
    FAULT_REC[10] = (uint32_t)ok;
    FAULT_REC[0] = FAULT_MAGIC;                /* EARLY now: half a record beats the nothing 3.2.q would have left */
    if (ok) {
        FAULT_REC[1] = frame[6];               /* PC: the faulting instruction */
        FAULT_REC[2] = frame[5];               /* LR: who called it */
        FAULT_REC[3] = frame[7];               /* xPSR */
        FAULT_REC[11] = frame[0];
        FAULT_REC[12] = frame[1];
        FAULT_REC[13] = frame[2];
        FAULT_REC[14] = frame[3];
    }
    FAULT_REC[15] = SP_LOW[0];                 /* how close the delay dispatch had come to running out of stack */
#ifdef FAULT_SHOW
    /* Never returns. Rows: 0 "FLT1", 1 PC, 2 LR, 3 xPSR, 4 CFSR, 5 HFSR, 6 MMFAR, 7 BFAR, 8 EXC_RETURN, 9 the frame's
       address (the stack it was on) */
    diag_screen(FAULT_REC, 0);
    __builtin_unreachable();
#else
    bkp_flush();                               /* out of the cache and into the SRAM, or the reset throws it away */
#endif
    AIRCR = (0x5fau << 16) | (1u << 2);        /* SYSRESETREQ: reset as promptly as the stub's watchdog did */
    for (;;)
        ;
}

/*
 * Bit 2 of EXC_RETURN says which stack the frame is on. Naked, because the frame pointer must be the stack
 * pointer as it was at the fault, not after a prologue.
 */
__attribute__((naked)) void fault_handler(void)
{
    __asm volatile(
        "tst   lr, #4            \n"
        "ite   eq                \n"
        "mrseq r0, msp           \n"
        "mrsne r0, psp           \n"
        "mov   r1, lr            \n"
        "b     fault_record      \n");
}

/*
 * The early wakeup interrupt, one watchdog tick before the reset. We do NOT refresh and we do NOT prevent the
 * reset - the unit dies exactly when it did before - we only write down where it was and which task had stopped
 * checking in. Clearing EWIF keeps the handler from re-entering for the remaining tick.
 */
#ifdef FAULT_SHOW
/*
 * wdg_record of the screen build (hand-written for the installer's limit; never returns). Rows:
 *   0 "WDG1"   1 PC   2 LR   3 exception number (0 = a task) << 24 | disk task's age << 12 | GUI task's age, in blocks
 *   4 5 the disk task   6 7 the GUI task: its saved PC, then what it waits on (its TCB's event list container, an
 *       SRAM address inside a queue) or, when it waits on nothing (ready, never given the CPU), its saved LR
 *   8 the USB host's state bytes (0x24009CFC: its thread runs above both tasks)   9 RCC_RSR at this boot
 * A sleeping task's stack as PendSV (0x08088054) leaves it: r4-r11, EXC_RETURN, s16-s31 if bit 4 of that is clear, the
 * hardware's frame. Every task stack is in the AXI SRAM: a saved SP outside it is shown (row 4 / 6), not followed.
 * Row 8 takes the boot record's magic, which every boot writes again.
 */
__asm__(
    "   .pushsection .text.wdg_record,\"ax\",%progbits\n"
    "   .syntax unified\n"
    "   .thumb\n"
    "   .p2align 2\n"
    "   .global wdg_record\n"
    "   .type wdg_record, %function\n"
    "   .thumb_func\n"
    "wdg_record:\n"                         /* r0 = the exception frame */
    "   mov     r5, r0\n"
    "   bl      bkp_enable\n"
    "   ldr     r4, .Lwrec\n"
    "   ldr     r0, .Lwmagic\n"
    "   ldr     r1, [r5, #24]\n"            /* PC */
    "   ldr     r2, [r5, #20]\n"            /* LR */
    "   ldr     r3, [r5, #28]\n"            /* xPSR */
    "   ldr     r6, .Lwsup\n"
    "   ldmia   r6, {r5, r6, r7}\n"         /* the disk's stamp, the GUI's, the block counter */
    "   subs    r5, r7, r5\n"
    "   subs    r6, r7, r6\n"
    "   orr.w   r6, r6, r5, lsl #12\n"
    "   orr.w   r3, r6, r3, lsl #24\n"
    "   stmia   r4!, {r0-r3}\n"
    "   ldr     r5, .Lwtask\n"
    "1: ldr     r1, [r5], #8\n"             /* the TCB: the disk's, then the GUI's (the audio's is between) */
    "   ldr     r0, [r1]\n"
    "   lsrs    r3, r0, #19\n"
    "   cmp.w   r3, #0x480\n"               /* 0x24000000..0x2407ffff */
    "   bne     2f\n"
    "   ldr     r2, [r0, #32]\n"            /* EXC_RETURN */
    "   lsls    r2, r2, #27\n"
    "   it      pl\n"
    "   addpl   r0, #64\n"
    "   ldr     r3, [r0, #56]\n"            /* LR */
    "   ldr     r0, [r0, #60]\n"            /* PC */
    "   ldr     r2, [r1, #40]\n"            /* the event list it is in, 0 = none */
    "   cbz     r2, 2f\n"
    "   mov     r3, r2\n"
    "2: stmia   r4!, {r0, r3}\n"
    "   lsls    r2, r4, #28\n"              /* 0x..fd0 after the first, 0x..fd8 after the second */
    "   bpl     1b\n"
    "   ldr     r0, .Lwusb\n"
    "   ldr     r0, [r0]\n"
    "   str     r0, [r4]\n"
    "   subs    r4, #32\n"
    "   mov     r0, r4\n"
    "   movs    r1, #0\n"
    "   b.w     diag_screen\n"
    "   .p2align 2\n"
    ".Lwrec:    .word 0x38800fb8\n"
    ".Lwmagic:  .word 0x31474457\n"
    ".Lwsup:    .word 0x2400a584\n"
    ".Lwtask:   .word 0x24002e70\n"
    ".Lwusb:    .word 0x24009cfc\n"
    "   .size wdg_record, . - wdg_record\n"
    "   .popsection\n");
_Static_assert((0x38800fb8u & 0xffu) == 0xb8u, "wdg_record counts its rows by the address (its loop's bpl)");
void wdg_record(uint32_t *frame, uint32_t exc_return);
#else
void wdg_record(uint32_t *frame, uint32_t exc_return)
{
    uint32_t now = WDG_SUP[2];
    bkp_enable();
    WDG_REC[1] = frame[6];                     /* PC: what the CPU was running when the dog ran out */
    WDG_REC[2] = frame[5];                     /* LR */
    WDG_REC[3] = frame[7];                     /* xPSR: 0 = it was in thread mode, else the exception number */
    WDG_REC[4] = now - WDG_SUP[0];             /* how stale stamp A is (over 3,749 = this is the task that stopped) */
    WDG_REC[5] = now - WDG_SUP[1];
    WDG_REC[6] = now;
    WDG_REC[7] = (WWDG_CR & 0xffffu) | (WWDG_SR << 16);
    WDG_REC[0] = WDG_MAGIC;
    (void)exc_return;
    bkp_flush();                               /* ~5 ms to the reset is long, but not a promise */
    WWDG_SR = 0;                               /* EWIF: written zero, so the tick runs out once, not in a loop */
}
#endif

__attribute__((naked)) void wdg_handler(void)
{
    __asm volatile(
        "tst   lr, #4            \n"
        "ite   eq                \n"
        "mrseq r0, msp           \n"
        "mrsne r0, psp           \n"
        "mov   r1, lr            \n"
        "b     wdg_record        \n");
}

/*
 * One breadcrumb, into the audio ring (which == 0) or the GUI ring (1). Consecutive repeats are dropped, so four
 * slots hold the last four DISTINCT steps of that task rather than four copies of what it does every block. The
 * two rings are separate because in 3.2.q they were not: a burst of GUI page-builds flushed the audio task's whole
 * trail out of the shared ring, and the audio task is the one that dies.
 */
void crumb_drop(uint32_t v, uint32_t which)
{
    volatile uint32_t *ring = which ? GUI : AUD;
    unsigned shift = which ? 8u : 0u;
    uint32_t i = (RING_IDX >> shift) & 0xffu;
    if (i >= RING_LEN)
        i = 0;
    if (ring[i] == v)
        return;
    i = i + 1 >= RING_LEN ? 0 : i + 1;
    ring[i] = v;
    RING_IDX = (RING_IDX & ~(0xffu << shift)) | (i << shift);
}

/*
 * The stack watermark, from the audio task's own dispatch: the lowest SP the delay has ever been called at. If the
 * hang is a stacking fault this is where it shows up, without having to survive the fault to find out. Also
 * re-arms the watchdog's early wakeup, because stock's HAL_WWDG_Init runs AFTER master_alloc and clears the bit
 * (measured on the test unit: instrument_boot's NVIC writes stuck, CFR came back 0x387f = HAL's own value).
 */
void audio_watch(uint32_t sp)
{
    SP_LOW[1] = sp;
    if (!SP_LOW[0] || sp < SP_LOW[0])
        SP_LOW[0] = sp;
    if (!(WWDG_CFR & WWDG_EWI))
        WWDG_CFR |= WWDG_EWI;
}

/*
 * Once per boot, from master_alloc (master.c), at the point the delay's lines are allocated - before any audio
 * block has run, so the rings still hold the trail from BEFORE the reset. Copy them where the running unit will
 * not touch them, write down WHY the unit reset, then arm the watchdog's early wakeup.
 *
 * RCC_RSR is the whole point of doing this here: stock clears it itself (RCC_RSR |= RMVF at 0x0804695e) in the
 * same init that sets up the WWDG - and we now know that init runs AFTER master_alloc, so at this moment the
 * reset-cause flags are still intact. By the time USB is up they read 0, which is why three sessions could never
 * tell a watchdog reset from a fault from a brown-out.
 */
void cpu_boot(void);                          /* cpu.c: the meter's state, and the bank 2 verdict in it, start again */

void instrument_boot(void)
{
    uint32_t rsr = RCC_RSR;
    bkp_enable();
    cpu_boot();
    for (uint32_t i = 0; i < RING_LEN; i++) {
        AUD_SAVED[i] = AUD[i];
        GUI_SAVED[i] = GUI[i];
        AUD[i] = 0;
        GUI[i] = 0;
    }
    BOOT_REC[1] = rsr;
    BOOT_REC[2] = BOOT_REC[2] + 1;                      /* boots since the records were cleared */
    BOOT_REC[3] = (RING_IDX << 16) | (WWDG_CFR & 0xffffu);   /* the ring indexes as they stood, and the dog's setup */
    BOOT_REC[0] = BOOT_MAGIC;
    RING_IDX = 0;
    SP_LOW[0] = 0;
    NVIC_IPR0 = 0;                                      /* highest priority: it must preempt whatever is spinning */
    NVIC_ISER0 |= 1u;                                   /* IRQ 0 = WWDG1 */
    WWDG_CFR |= WWDG_EWI;                               /* armed again from audio_watch, since HAL clears this one */
}
