/* The High Cut of the reverb and of the delay (fx2_room.c, bank 2): what fx2.c, fxout.c, munchi.cpp, chopmode.c (bank 1),
   chopmode_b2.c and fx34.c share with it. */
#ifndef HICUT_H
#define HICUT_H

/* A list setting in the reverb's and the delay's cell store: entries 0 .. 14 = 500 Hz .. 12 kHz, HICUT_OFF = Off (the top
   of the knob, the default). Always in both stores (fxout_defaults, after FX OUT's three) and always registered under
   "fxouthicut": by bank 2 with its names (hicut_register), without bank 2 as a plain number labelled "---" (chopmode.c
   none_rows), so a project keeps its value either way. On one page only, the effect's OUT page, and only with bank 2
   live (munchi_list takes it off every other page, fxout_list). */
#define P_HICUT   0x14b          /* clean id (unregistered by stock, no other of ours): test_param_ids.py checks it */
#define HICUT_OFF 15
/* the delay's High Cut state (4 floats + a tag word, fx2_room.c hicut_ret) in master.c's SDRAM block: the tail of comp.c's
   clipper area (0x100 bytes at 0x2d000; struct clip_state is 0xdc, fx2_room.c checks it), which nothing else uses */
#define HICUT_DLY_OFFSET (0x56800u + 0x2d0e0u)

#ifdef __cplusplus
extern "C" {
#endif
/* bank 2: the registration (chopmode_b2.c chop_rows_register, bank 2 present, the app being built) and the reverb core
   call with bank 2 live (hicut_thunk.S rv_core: Room or the plate, then the High Cut on the core's stereo out) */
void hicut_register(void *table);
void rv_core_b2(float *state, const float *in, float *outl, float *outr, int n);
/* bank 2: the delay's return, a stock bus {cap, len, l, r, silent, stereo}, before stock mixes it into its output
   (fx34.c fx34_mix_b2, tag 1) */
void hicut_ret(void *bus);
/* bank 2: an effect's stereo wet at 48 kHz, in place, the store's Hi Cut (Off: untouched); z: L z1, z2, R z1, z2, the tag
   (fx34.c out_stage's FX3 / FX4, after their Level) */
void hicut_wet48(const void *store, float *l, float *r, int n, float *z);
#ifdef __cplusplus
}
#endif

#endif
