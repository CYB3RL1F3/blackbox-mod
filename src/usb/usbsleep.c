/*
 * The USB host's thread sleeps where stock spins. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code
 * (it calls only stock, at fixed addresses). No audio code and no MIDI path is touched.
 *
 * Stock: the host of the USB-A jack is a thread (0x08089B58) one priority ABOVE the GUI and disk tasks. Outside its
 * class state it can stay awake for ever: a control transfer that does not end posts to the thread's own queue on every
 * pass (0x08089F18), an attached device that does not answer is enumerated again without end, and its waits are
 * HAL_Delay, a busy loop. GUI and disk then get no processor time at all, while the audio task (higher) plays on, until
 * stock's supervisor resets the unit after 10 s (CYBERBOX: the WDG1 screen).
 *
 * This (rename_thunk.S's dispatcher, bank 2 live):
 *   usbh_wait_b2: the thread's four waits (USBH_Delay, the port reset's 100 + 10 ms) sleep as long as stock's spun;
 *   usbh_step_b2: a pass outside the class state (gState 0xB: a MIDI device up and running) comes after one tick of
 *                 sleep. In the class state the pass is stock's at once: notes and clock keep their timing. But a device
 *                 that refuses what it is sent is asked again at the bus's speed: once the GUI task has not come round for
 *                 0.1 s (stock's supervisor has its stamp), such a pass comes after a tick of sleep too, until it has.
 *   cfg_bound:    stock's walk through the device's configuration (0x0808A01C) adds each descriptor's length to its
 *                 place, and never ends on a length of 0: a device that says one, or that sends less than it announced.
 *                 It is cut there first; and at the 768 bytes stock has for it (more ran over the host's own state).
 */
#include <stdint.h>

#define FN(addr) ((addr) | 1u)
#define fw_suspend  ((void (*)(void))FN(0x08088d10u))                    /* vTaskSuspendAll */
#define fw_to_sleep ((void (*)(uint32_t, uint32_t))FN(0x08088a44u))      /* prvAddCurrentTaskToDelayedList */
#define fw_resume   ((int (*)(void))FN(0x08088e7cu))                     /* xTaskResumeAll: 1 = it has yielded */
#define fw_process  ((int (*)(uint8_t *))FN(0x0808953eu))                /* USBH_Process */
#define ICSR        (*(volatile uint32_t *)0xe000ed04u)

/* FreeRTOS's vTaskDelay, which stock never links */
static void nap(uint32_t ticks)
{
    fw_suspend();
    fw_to_sleep(ticks, 0);
    if (!fw_resume()) {
        ICSR = 1u << 28;
        __asm volatile("dsb\n isb");
    }
}

void usbh_wait_b2(uint32_t ms)
{
    nap(ms + 1u);                       /* HAL_Delay's own length: a tick more, so never less than ms */
}

#define CFG_RAW   0x1cu                         /* what the device sent: bLength, bType, u16 the whole length, ... */
#define CFG_ROOM  0x300u                        /* to the device's address at 0x31c */
#define CFG_TOTAL 0x33au                        /* u16: the whole length its first 9 bytes gave, asked for next */

/* the whole configuration is asked for (gState 5, enumeration state 4) */
static void cfg_bound(uint8_t *h)
{
    uint16_t *ask = (uint16_t *)(h + CFG_TOTAL);
    if (*ask > CFG_ROOM)
        *ask = CFG_ROOM;
    if (h[0x18] != 10u)                         /* the transfer's last step: this pass ends it, then walks */
        return;
    uint8_t *raw = h + CFG_RAW;
    unsigned said = raw[2] | (unsigned)raw[3] << 8, end = said < CFG_ROOM ? said : CFG_ROOM, at = 0;
    while (at < end && raw[at])
        at += raw[at];
    if (at < end)
        end = at;
    if (end != said) {
        raw[2] = (uint8_t)end;
        raw[3] = (uint8_t)(end >> 8);
    }
}

#define SUP      ((const volatile uint32_t *)0x2400a584u)   /* the supervisor's: the disk's stamp, the GUI's, the audio blocks */
#define STARVED  37u                                        /* blocks of 2.67 ms; a GUI frame is about 6 */

int usbh_step_b2(uint8_t *phost)
{
    if (phost[0] != 0xbu || SUP[2] - SUP[1] > STARVED)
        nap(1u);
    if (phost[0] == 5u && phost[1] == 4u)       /* (read after the sleep: the port's interrupts write here too) */
        cfg_bound(phost);
    return fw_process(phost);
}
