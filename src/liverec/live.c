/*
 * Live mode: the keyboard plays the pad selected on the Pads screen. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Stock: notes on the MIDI Seq channel go into the selected sequence and sound on the pad that sequence is mapped to
 * (a Keys sequence) or go out as MIDI (a MIDI sequence). To play a different pad from a keyboard you go to SEQS,
 * pick the square, and make sure it is a Keys sequence mapped to that pad. On stage that is too many steps.
 *
 * With Live Mode on, notes on the MIDI Seq channel play the selected pad instead, chromatically and with their
 * velocity, the same way the Keys screen plays it. Touch another pad and the keyboard follows. Other channels (Global
 * In, a pad's own MIDI In) are untouched, and with Live Mode Off the bus gets every note as JOEBOX 2 posts it.
 *
 * How: the audio task's MIDI parser (FUN_0804cb1c) turns each note on / note off / poly pressure into an engine
 * event (type 5 / 6 / 0xc: channel 0-based at +8, note +0xc, velocity +0x10) and posts it to the engine's input bus
 * (FUN_080518dc @0x0804cbf0, the one call all three share). live_post replaces that call. For a note on the MIDI Seq
 * channel it posts the engine's own pad note message instead, the one the Keys screen sends (FUN_0804c61c builds it:
 * 0x42 on / 0x43 off, pad +8 as col | row << 8 | layer << 16, note +0xc, velocity +0x10 (0 = 100), +0x14 = 1). The
 * bus distributor (0x080507a6) turns that into the pad's note on with the velocity, exactly as for a Keys key.
 * The selected pad is the app's current cell (app +0x14, u16 layer << 8 | row << 4 | col), written by FUN_080978e4
 * whenever a pad is selected.
 *
 * Each held note remembers the pad it started and the channel it came on, so its note off reaches that pad even after
 * the selection moved on, Live Mode was switched off or MIDI Seq was changed (or set to None) with the key down. With
 * Live Mode Off every note on / note off still goes to the bus exactly as JOEBOX 2 posts it; the release of a key that
 * Live Mode started adds the pad's own note off before it. A note on that Live Mode plays on another channel than the
 * held ones first ends those (the table follows one channel). That table is in backup SRAM, switched on before every
 * write (bkp_enable here, its copy in live_b2.c): the first cut touched it with the clock possibly off, and a note on
 * the MIDI Seq channel at boot could fault. Backup SRAM outlives a reset, the notes it held do not: live_register,
 * which runs once per boot, in main before the scheduler starts (comp_register, the app's construction), so before any
 * MIDI is parsed, empties it.
 *
 * Setting: "Live Mode:" Off / On on Tools > MIDI, after USB Dev Out (global, saved with the other Tools settings as
 * "midilivemode").
 *
 * From upstream pull request #31, merged into CYBERBOX with these changes: the held-note table moved to backup SRAM
 * 0x38800aa0 (the PR had it at 0x38800990, on top of the delay type Motion's state: with Motion running, held notes
 * were wiped and stuck, and any note on the MIDI Seq channel restarted Motion's LFOs, Live Mode on or off), it is
 * emptied at every boot and keeps the held notes' channel, and the note handling is in flash bank 2 (live_b2.c, for
 * bank-1 room). This file keeps the setting; the hook is live_thunk.S. The hook looks at the event first: poly
 * pressure, and a note on another channel than MIDI Seq's while no Live Mode note is held, go to the bus at once (no
 * bank 2 check, no backup SRAM switch-on); the rest go to bank 2 with bank 2 live, and to the bus as stock did
 * otherwise. The table's layout: live.h.
 */
#include <stdint.h>
#include "liverec/live.h"

/* stock, as absolute Thumb symbols (live_thunk.S), so a call is one `bl` / `b.w` */
void live_fw_register(void *table, int param, const char *label, const char *const *names, int count, const char *xml);
void live_fw_store_add(void *store, int param, int value);
void bkp_enable(void); /* od.c: backup SRAM clock + write access, which nothing guarantees is on yet */

static const char *const live_names[2] = {"Off", "On"};
static const char *const live_names_none[2] = {"Off", "---"}; /* no bank 2 (the note handling is there): cpu.c's
                                                                 b2_present, JOEBOX 2's pattern */
int b2_present(void);                                         /* cpu.c: app build only */

void live_register(void *table)
{
    bkp_enable();
    *(volatile uint32_t *)LIVE_STATE = 0; /* once per boot, before any MIDI is parsed: no note is held */
    live_fw_register(table, PARAM_LIVE, "Live Mode:", b2_present() ? live_names : live_names_none, 2, "midilivemode");
}

void live_defaults(void *store)
{
    live_fw_store_add(store, PARAM_LIVE, 0);
}

/* live_post, the hook on the MIDI parser's bus post (bl @0x0804cbf0), is in live_thunk.S */
