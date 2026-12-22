/* The reverb's High Cut (fx2_room.c, bank 2): what fx2.c, fxout.c, munchi.cpp, chopmode.c (bank 1) and chopmode_b2.c
   share with it. */
#ifndef HICUT_H
#define HICUT_H

/* A list setting in the reverb cell's store: entries 0 .. 14 = 500 Hz .. 12 kHz, HICUT_OFF = Off (the top of the knob,
   the default). Always in the reverb's store (fx2_defaults_last) and always registered under "fxouthicut": by bank 2
   with its names (hicut_register), without bank 2 as a plain number labelled "---" (chopmode.c none_rows), so a
   project keeps its value either way. On a page only with bank 2 live (munchi_list, fxout_list). */
#define P_HICUT   0x14b          /* clean id (unregistered by stock, no other of ours): test_param_ids.py checks it */
#define HICUT_OFF 15

#ifdef __cplusplus
extern "C" {
#endif
/* bank 2: the registration (chopmode_b2.c chop_rows_register, bank 2 present, the app being built) and the reverb core
   call with bank 2 live (hicut_thunk.S rv_core: Room or the plate, then the High Cut on the core's stereo out) */
void hicut_register(void *table);
void rv_core_b2(float *state, const float *in, float *outl, float *outr, int n);
#ifdef __cplusplus
}
#endif

#endif
