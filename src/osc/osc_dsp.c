/*
 * Oscillator pad mode: the engine (osc.h). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf DSP: it calls
 * nothing but wt_decay_ms (wt_dsp.c, bank 2), no library, no memset / memcpy. Also built for the Mac (test_osc.py).
 *
 * BAND LIMIT, WITH NO TABLE OF WAVES. Every shape but Noise is drawn as it would be in continuous time - straight
 * pieces (Saw, Square, Triangle) or a sine - and each place where it jumps (Saw's fall, Square's two edges, the sync
 * restart) or turns a corner (Triangle's peaks) gets a band-limited correction: the difference between an ideal step
 * (or corner) and the same one through a low-pass kernel, added over 8 samples either side of the exact (fractional)
 * time it happens. The kernel: a Kaiser-windowed sinc (gen_tables.py), flat to 16 kHz, -1.5 dB at 18 kHz, -6 dB at
 * 20 kHz, and at least 46 dB down everywhere from 24 kHz up, so what would fold back over the Nyquist frequency is
 * 46 dB more under the harmonic's own fall: every fold-back is 60 dB or more under the fundamental for notes up to C7
 * (test_osc.py: Saw -69 dB at C7). Straight pieces through that kernel stay exactly what they were, so the output IS
 * the continuous shape filtered by the kernel and then sampled: Saw, Square at any width and Triangle, with or without
 * sync. Two tables (33 rows of 16 taps, linearly interpolated between rows): the step's correction and the corner's
 * (its integral), 4.2 KB.
 * Corrections are scattered: an edge costs 16 multiply-adds a channel once a cycle, not a test on every sample, so a
 * low note costs little more than its straight pieces. Without FM the edge times are known ahead from the phase (the
 * pitch is fixed for a block), so a block works out the edges up to 8 samples past its end (their lead-in falls in
 * it) and from 8 samples before its start (their tail does): no state carried between blocks but the phases, and a
 * note renders the same whatever the block length. The pitch is taken as the block's for those 8 samples past its end:
 * when the next block's differs, an edge there lands off by (its distance past the end) x the change (test_osc.py:
 * vibrato +-50 cents at 6 Hz, the error stays under 0.001; +-200 cents at 6 Hz on C6, 1.2 % a block, up to 0.07 on
 * a sample, -56 dB RMS).
 *
 * SYNC. The note's own phase (the master) restarts the heard oscillator at every cycle: the heard phase is R x the
 * master's (R = 1.0..8.0), its edges at the master phases k / R, and at the restart it jumps from wherever R left it to
 * its start - a step, plus a corner for Triangle and Sine.
 * FM. Phase modulation: the heard phase plus I / 2pi x sin(a modulator at Ratio x the note), I = 0..5 rad. The edges
 * can no longer be worked out ahead, so with FM on a block runs sample by sample: the phase between two samples is the
 * cubic through their values and their speeds (exact, from the modulator's cosine), its crossings found on that
 * (bracketed Newton) and its turns split off, so a phase that FM bends hard, runs backwards or dips over an edge and back
 * between two samples still gets its edges at the right time. (Its pieces are curved now, which the kernel does not
 * straighten: near enough while the modulator is well under the Nyquist frequency.)
 * The heard phase never moves faster than MAXCYC (0.40 cycles a sample, 19.2 kHz; the kernel has little left there):
 * R is held under it at high notes, I so that R + I x Ratio stays under it, and FM is off once the modulator itself
 * would be over it. That bounds the phase's speed, not FM's sidebands, which reach (I + 1) x the modulator past the
 * heard frequency (Carson's rule): so I is also held to where that stays under CARSON (20 kHz). Plain phase modulation
 * still folds some back at FM 100 % and high ratios (Sine, Ratio 8, at C5: the J_k lines past 24 kHz fold to -24 dB
 * and lower under the strongest - test_osc.py measures it); every shape but FM's own sidebands stays band-limited.
 * SUB. A square an octave under the centre oscillator: it changes sign at every one of its cycles, mono, centred, never
 * synced or modulated (an analog sub: Juno, SH-101). Square, not sine: it is the classic one, adds the odd harmonics
 * between the main's, and it has the lowest peak for its level (the sum keeps more headroom).
 * UNISON. Detune > 0: two more oscillators, Detune cents under and over, each a whole oscillator (sync, FM); the
 * centre in both outputs, the one under on the left, the one over on the right, at wt_render's gains. Mono (r = 0):
 * the average of the two sides.
 * NOISE. xorshift32, each sample the mean of two successive draws (a zero at the Nyquist frequency: -3 dB at 12 kHz, a
 * touch softer than raw white). Detune spreads it: the right side takes a second generator's sample instead, more
 * often the wider (always from 25 cents), which keeps both sides' level and peak.
 * LEVELS. Each shape at -12 dBFS RMS (the Wavetable's tables' level): Saw and Triangle at 0.435 peak, Square 0.251, Sine
 * 0.355, Noise 0.615. A narrower pulse keeps the square's height, so it thins and quietens as on an analog one (no
 * DC), except that under 16 % / over 84 % its height eases off (at most -0.9 dB, at 5 %) so its band-limited peak is
 * held to a Saw's (0.508). Sub at 100 % is a 0.20 square (-14 dBFS). Several narrow pulses inside the kernel's 16
 * samples (a pulse with sync and unison, no FM needed) can sum to the kernel's positive part, 1.34 x a step: the
 * output is clamped to +-0.97 (vmaxnm / vminnm), which engages on a rare sample of such settings (test_osc.py counts it).
 * The note: wt_render's 2 ms fade-in, then its quarter-cosine over the Decay; Hold holds 1 (its end: wt_voice.c).
 * LITE (wt_voice.c's CPU guard, OSC_LITE): the centre oscillator only, with its sub, at the level the three would have
 * had - no unison sides, no sync, no FM. osc_cost estimates either form's instructions a sample.
 * STACK. About 560 bytes at most (osc_render -> one -> interval -> edge, with FM; 490 without): the output buffers are
 * the scratch, the slow FM path one flat function. test_oscvoice.py pins the depth of the whole reader chain.
 * CPU (Unicorn instructions a sample, one voice, test_osc.py): 25..60 for one plain oscillator at any pitch; unison
 * x2.2; FM 70..200; the heaviest settings (unison + Sync + FM 100 %) 700..850 at C6 / C7 and, over a sweep of 4,000
 * notes, ~1,300 at most - about 1,600 M7 cycles with its VDIVs and double maths, 16 % of the CPU at 48 kHz for ONE voice
 * (before Carson's cap held FM's index it was ~1,600 instructions, 20 %). Hence the guard.
 */
#include <stdint.h>
#include "osc/osc.h"
#include "wavetable/wt.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")

_Static_assert(sizeof(struct osc_voice) == 48, "a voice's state is 48 bytes (wt_voice.c: a slot of 0x40, its header 16)");

#define H       8                     /* a correction reaches H samples either side of its edge */
#define TAPS    (2 * H)
#define Q       32                    /* table rows a sample */
#define FADE    96                    /* the 2 ms fade-in */
#define TWO32   4294967296.0
#define K32     (1.0f / 16777216.0f)  /* (phase >> 8) x K32: 0 .. 1 - 2^-24, never 1.0 */
#define MAXCYC  0.40f                 /* the fastest a heard phase may move, cycles a sample (19.2 kHz: the
                                         kernel is -6 dB at 20 kHz, so faster only costs time) */

#define LVL_SAW   0.435072f           /* -12 dBFS RMS: 0.251189 x sqrt 3 */
#define LVL_SQ    0.251189f
#define LVL_TRI   0.435072f
#define LVL_SINE  0.355234f           /* x sqrt 2 */
#define LVL_NOISE (0.615289f / 4294967296.0f)   /* x sqrt 6, the mean of two uniform draws: on the sum of two int32 */
#define LVL_SUB   (0.20f / 100.0f)    /* Sub 100 %: a 0.20 square (-14 dBFS RMS) */
#define PEAK_ONE  0.5084f             /* the most one Saw reaches, band-limited (its fall's overshoot, test_osc.py) */
#define IMAX      1.1707f             /* the most the kernel sums to over any one stretch: a pulse its width peaks
                                         at low + IMAX x (high - low) */
#define CEIL      0.97f               /* the output never goes past this */
#define FM_INDEX  (5.0f / 6.2831853f / 100.0f)  /* FM 100 % = 5 rad, in cycles */
#define CARSON    (20000.0f / 48000.0f)   /* FM's sidebands, (I + 1) x the modulator past the heard frequency, end here */

#define FLOORF(x) __builtin_floorf(x)
#define CLAMP(x)  __builtin_fminf(__builtin_fmaxf(x, -CEIL), CEIL)   /* vmaxnm / vminnm */
#define FABSF(x)  __builtin_fabsf(x)

/* BEGIN TABLES */
/* generated by gen_tables.py: H = 8, Q = 32, cutoff 0.41612, Kaiser beta 4.15 */
static const float res_step[(Q + 1) * TAPS] = {
    0.0f, 0.00205210696f, -0.00595179658f, 0.010644879f, -0.012326316f, 0.00609018936f, 0.015497531f, -0.0703373454f,
    -0.5f, 0.0703373454f, -0.015497531f, -0.00609018936f, 0.012326316f, -0.010644879f, 0.00595179658f, -0.00205210696f,
    8.83882741e-05f, 0.00190974969f, -0.00591993645f, 0.0110602142f, -0.013628382f, 0.0086593234f, 0.0115165394f, -0.0650487053f,
    -0.474004455f, 0.0747827995f, -0.019225412f, -0.00355978038f, 0.0109805646f, -0.0101715439f, 0.00594159249f, -0.00217351944f,
    0.000183452832f, 0.00174647765f, -0.00584455839f, 0.0114125852f, -0.0148761936f, 0.0112504674f, 0.00730029202f, -0.0588958746f,
    -0.448068146f, 0.0784088098f, -0.0226846107f, -0.00108402763f, 0.00960167158f, -0.0096454158f, 0.00589102706f, -0.00227411945f,
    0.00028484798f, 0.00156249034f, -0.00572447839f, 0.0116973155f, -0.0160592308f, 0.0138462106f, 0.00286890147f, -0.0518607286f,
    -0.42225006f, 0.0812417021f, -0.0258618505f, 0.0013220028f, 0.00820008438f, -0.00907190018f, 0.00580203061f, -0.0023541935f,
    0.000392144798f, 0.0013581627f, -0.00555880126f, 0.0119100594f, -0.0171670985f, 0.0164285431f, -0.00175530053f, -0.043928152f,
    -0.396608682f, 0.0833102216f, -0.0287461492f, 0.00364418285f, 0.00678608469f, -0.0084565558f, 0.00567673832f, -0.00241417324f,
    0.000504830584f, 0.00113404994f, -0.00534693831f, 0.0120468452f, -0.0181896037f, 0.0189789576f, -0.00654781509f, -0.0350861547f,
    -0.371201751f, 0.0846453583f, -0.0313288052f, 0.00586938743f, 0.00536972287f, -0.00780505043f, 0.00551746681f, -0.00245462555f,
    0.00062230908f, 0.000890890953f, -0.00508862319f, 0.0121041161f, -0.0191168335f, 0.0214785594f, -0.0114820415f, -0.0253259746f,
    -0.346086018f, 0.0852801643f, -0.0336033714f, 0.00798555086f, 0.00396075564f, -0.00712311691f, 0.00532669021f, -0.00247624202f,
    0.000743901493f, 0.000629610473f, -0.00478392586f, 0.0120787697f, -0.0199392338f, 0.0239081805f, -0.0165293557f, -0.0146421643f,
    -0.321317004f, 0.0852495629f, -0.0355656174f, 0.00998171477f, 0.00256858769f, -0.00641651019f, 0.0051070159f, -0.00247982772f,
    0.00086884836f, 0.000351319656f, -0.00443326442f, 0.0119681958f, -0.0206476872f, 0.0262484997f, -0.0216592017f, -0.00303266337f,
    -0.296948773f, 0.0845901513f, -0.0372134793f, 0.0118480675f, 0.00120221733f, -0.00569096555f, 0.0048611601f, -0.00246628964f,
    0.000996312248f, 5.73152207e-05f, -0.00403741474f, 0.0117703109f, -0.0212335908f, 0.0284801676f, -0.026839196f, 0.00950114611f,
    -0.273033706f, 0.0833399986f, -0.0385469999f, 0.0135759745f, -0.000129813309f, -0.00495215825f, 0.00459192347f, -0.00243662466f,
    0.00112538132f, -0.000250923006f, -0.00359751757f, 0.0114835908f, -0.0216889326f, 0.0305839349f, -0.0320352439f, 0.0229543996f,
    -0.249622284f, 0.0815384385f, -0.0395682569f, 0.0151580009f, -0.00141946362f, -0.00420566498f, 0.00430216696f, -0.00239190733f,
    0.00125507378f, -0.000571736138f, -0.00311508323f, 0.0111070997f, -0.0220063652f, 0.0325407836f, -0.0372116679f, 0.0373187274f,
    -0.226762889f, 0.0792258598f, -0.0402812826f, 0.0165879244f, -0.00265923492f, -0.00345692715f, 0.00399478814f, -0.00233327755f,
    0.00138434311f, -0.000903291916f, -0.00259199356f, 0.0106405156f, -0.0221792786f, 0.0343320622f, -0.042331348f, 0.0525822485f,
    -0.204501602f, 0.0764434943f, -0.0406919736f, 0.0178607408f, -0.00384220595f, -0.00271121642f, 0.00367269798f, -0.00226192813f,
    0.00151208426f, -0.00124359204f, -0.0020305011f, 0.010084153f, -0.0222018685f, 0.0359396204f, -0.0473558718f, 0.068729582f,
    -0.182882023f, 0.0732332048f, -0.0408079927f, 0.0189726607f, -0.00496206333f, -0.00197360247f, 0.00333879849f, -0.00217909256f,
    0.00163714056f, -0.00159048113f, -0.00143322542f, 0.0094389806f, -0.0220692017f, 0.0373459465f, -0.0522456953f, 0.0857418753f,
    -0.161945103f, 0.0696372726f, -0.0406386628f, 0.0199210986f, -0.0060131268f, -0.00124892339f, 0.00299596117f, -0.00208603286f,
    0.00175831151f, -0.00194165737f, -0.000803146552f, 0.00870663547f, -0.0217772779f, 0.038534304f, -0.0569603135f, 0.103596849f,
    -0.141728985f, 0.0656981872f, -0.0401948545f, 0.0207046541f, -0.00699036943f, -0.000541758581f, 0.00264700651f, -0.00198402776f,
    0.00187436123f, -0.00229468468f, -0.000143595449f, 0.00788943252f, -0.0213230857f, 0.0394888668f, -0.0614584387f, 0.122268862f,
    -0.122268862f, 0.0614584387f, -0.0394888668f, 0.0213230857f, -0.00788943252f, 0.000143595449f, 0.00229468468f, -0.00187436123f,
    0.00198402776f, -0.00264700651f, 0.000541758581f, 0.00699036943f, -0.0207046541f, 0.0401948545f, -0.0656981872f, 0.141728985f,
    -0.103596849f, 0.0569603135f, -0.038534304f, 0.0217772779f, -0.00870663547f, 0.000803146552f, 0.00194165737f, -0.00175831151f,
    0.00208603286f, -0.00299596117f, 0.00124892339f, 0.0060131268f, -0.0199210986f, 0.0406386628f, -0.0696372726f, 0.161945103f,
    -0.0857418753f, 0.0522456953f, -0.0373459465f, 0.0220692017f, -0.0094389806f, 0.00143322542f, 0.00159048113f, -0.00163714056f,
    0.00217909256f, -0.00333879849f, 0.00197360247f, 0.00496206333f, -0.0189726607f, 0.0408079927f, -0.0732332048f, 0.182882023f,
    -0.068729582f, 0.0473558718f, -0.0359396204f, 0.0222018685f, -0.010084153f, 0.0020305011f, 0.00124359204f, -0.00151208426f,
    0.00226192813f, -0.00367269798f, 0.00271121642f, 0.00384220595f, -0.0178607408f, 0.0406919736f, -0.0764434943f, 0.204501602f,
    -0.0525822485f, 0.042331348f, -0.0343320622f, 0.0221792786f, -0.0106405156f, 0.00259199356f, 0.000903291916f, -0.00138434311f,
    0.00233327755f, -0.00399478814f, 0.00345692715f, 0.00265923492f, -0.0165879244f, 0.0402812826f, -0.0792258598f, 0.226762889f,
    -0.0373187274f, 0.0372116679f, -0.0325407836f, 0.0220063652f, -0.0111070997f, 0.00311508323f, 0.000571736138f, -0.00125507378f,
    0.00239190733f, -0.00430216696f, 0.00420566498f, 0.00141946362f, -0.0151580009f, 0.0395682569f, -0.0815384385f, 0.249622284f,
    -0.0229543996f, 0.0320352439f, -0.0305839349f, 0.0216889326f, -0.0114835908f, 0.00359751757f, 0.000250923006f, -0.00112538132f,
    0.00243662466f, -0.00459192347f, 0.00495215825f, 0.000129813309f, -0.0135759745f, 0.0385469999f, -0.0833399986f, 0.273033706f,
    -0.00950114611f, 0.026839196f, -0.0284801676f, 0.0212335908f, -0.0117703109f, 0.00403741474f, -5.73152207e-05f, -0.000996312248f,
    0.00246628964f, -0.0048611601f, 0.00569096555f, -0.00120221733f, -0.0118480675f, 0.0372134793f, -0.0845901513f, 0.296948773f,
    0.00303266337f, 0.0216592017f, -0.0262484997f, 0.0206476872f, -0.0119681958f, 0.00443326442f, -0.000351319656f, -0.00086884836f,
    0.00247982772f, -0.0051070159f, 0.00641651019f, -0.00256858769f, -0.00998171477f, 0.0355656174f, -0.0852495629f, 0.321317004f,
    0.0146421643f, 0.0165293557f, -0.0239081805f, 0.0199392338f, -0.0120787697f, 0.00478392586f, -0.000629610473f, -0.000743901493f,
    0.00247624202f, -0.00532669021f, 0.00712311691f, -0.00396075564f, -0.00798555086f, 0.0336033714f, -0.0852801643f, 0.346086018f,
    0.0253259746f, 0.0114820415f, -0.0214785594f, 0.0191168335f, -0.0121041161f, 0.00508862319f, -0.000890890953f, -0.00062230908f,
    0.00245462555f, -0.00551746681f, 0.00780505043f, -0.00536972287f, -0.00586938743f, 0.0313288052f, -0.0846453583f, 0.371201751f,
    0.0350861547f, 0.00654781509f, -0.0189789576f, 0.0181896037f, -0.0120468452f, 0.00534693831f, -0.00113404994f, -0.000504830584f,
    0.00241417324f, -0.00567673832f, 0.0084565558f, -0.00678608469f, -0.00364418285f, 0.0287461492f, -0.0833102216f, 0.396608682f,
    0.043928152f, 0.00175530053f, -0.0164285431f, 0.0171670985f, -0.0119100594f, 0.00555880126f, -0.0013581627f, -0.000392144798f,
    0.0023541935f, -0.00580203061f, 0.00907190018f, -0.00820008438f, -0.0013220028f, 0.0258618505f, -0.0812417021f, 0.42225006f,
    0.0518607286f, -0.00286890147f, -0.0138462106f, 0.0160592308f, -0.0116973155f, 0.00572447839f, -0.00156249034f, -0.00028484798f,
    0.00227411945f, -0.00589102706f, 0.0096454158f, -0.00960167158f, 0.00108402763f, 0.0226846107f, -0.0784088098f, 0.448068146f,
    0.0588958746f, -0.00730029202f, -0.0112504674f, 0.0148761936f, -0.0114125852f, 0.00584455839f, -0.00174647765f, -0.000183452832f,
    0.00217351944f, -0.00594159249f, 0.0101715439f, -0.0109805646f, 0.00355978038f, 0.019225412f, -0.0747827995f, 0.474004455f,
    0.0650487053f, -0.0115165394f, -0.0086593234f, 0.013628382f, -0.0110602142f, 0.00591993645f, -0.00190974969f, -8.83882741e-05f,
    0.00205210696f, -0.00595179658f, 0.010644879f, -0.012326316f, 0.00609018936f, 0.015497531f, -0.0703373454f, 0.5f,
    0.0703373454f, -0.015497531f, -0.00609018936f, 0.012326316f, -0.010644879f, 0.00595179658f, -0.00205210696f, 0.0f,
};
static const float res_ramp[(Q + 1) * TAPS] = {
    0.0f, 0.00159505424f, -0.000616979397f, 0.000174539985f, 0.00492617375f, -0.00995924164f, 0.0195511267f, -0.0306831727f,
    0.123532582f, -0.0306831727f, 0.0195511267f, -0.00995924164f, 0.00492617375f, 0.000174539985f, -0.000616979397f, 0.00159505424f,
    1.36329875e-06f, 0.00165701283f, -0.000802586783f, 0.000513839695f, 0.00452050406f, -0.00972885994f, 0.0199738585f, -0.0328008042f,
    0.10831384f, -0.0284135043f, 0.0190079002f, -0.0101099004f, 0.00529044376f, -0.000150860987f, -0.000431037756f, 0.00152897438f,
    5.59384076e-06f, 0.00171419567f, -0.000986522016f, 0.000865147389f, 0.00407496505f, -0.00941780442f, 0.020268459f, -0.0347397137f,
    0.0939066864f, -0.0260177846f, 0.0183523381f, -0.0101822976f, 0.00561211384f, -0.000460631507f, -0.000246050379f, 0.00145942612f,
    1.28950738e-05f, 0.00176595184f, -0.00116740593f, 0.00122642156f, 0.00359141675f, -0.00902565761f, 0.0204278849f, -0.0364726045f,
    0.0803083488f, -0.0235212163f, 0.01759305f, -0.0101783788f, 0.0058903119f, -0.000753205797f, -6.32489621e-05f, 0.00138705578f,
    2.34583449e-05f, 0.00181163937f, -0.00134382684f, 0.00159547961f, 0.00307204621f, -0.00855255578f, 0.0204457562f, -0.0379716599f,
    0.0675142167f, -0.0209481413f, 0.0167390247f, -0.0101005462f, 0.0061244899f, -0.00102718951f, 0.000116198386f, 0.00131249839f,
    3.74602883e-05f, 0.00185063084f, -0.00151434979f, 0.00197000889f, 0.00251936239f, -0.00799920602f, 0.0203164246f, -0.0392086396f,
    0.0555178637f, -0.0183219676f, 0.0157995585f, -0.00995162788f, 0.00631441769f, -0.00128136383f, 0.000291193175f, 0.0012363734f,
    5.50602095e-05f, 0.00188231903f, -0.00167752648f, 0.00234757899f, 0.00193618857f, -0.00736690014f, 0.0200350408f, -0.0401549789f,
    0.0443110735f, -0.0156651022f, 0.0147841844f, -0.00973484571f, 0.00646017473f, -0.00151468819f, 0.000460711834f, 0.00115928054f,
    7.63974874e-05f, 0.0019061227f, -0.00183190547f, 0.00272565537f, 0.00132565243f, -0.00665752497f, 0.0195976184f, -0.0407818907f,
    0.0338838753f, -0.0129988893f, 0.0137026019f, -0.00945378135f, 0.00656214005f, -0.00172630163f, 0.000623810255f, 0.00108179614f,
    0.000101589022f, 0.00192149243f, -0.00197604293f, 0.00310161412f, 0.00069117359f, -0.00587356908f, 0.0190010958f, -0.0410604703f,
    0.0242245853f, -0.0103435552f, 0.0125646089f, -0.00911234115f, 0.00662098035f, -0.00191552283f, 0.000779627573f, 0.00100446972f,
    0.000130726755f, 0.00192791643f, -0.00210851366f, 0.00347275792f, 3.64487533e-05f, -0.00501812557f, 0.0182433953f, -0.0409618026f,
    0.0153198559f, -0.00771815887f, 0.0113800346f, -0.00871471971f, 0.00663763651f, -0.00208184886f, 0.000927389188f, 0.00092782105f,
    0.000163875283f, 0.0019249263f, -0.00222792239f, 0.00383633298f, -0.000634565576f, -0.00409489099f, 0.0173234782f, -0.0404570698f,
    0.00715473163f, -0.00514054949f, 0.0101586749f, -0.00826536277f, 0.00661330867f, -0.0022249527f, 0.00106640903f, 0.000852337495f,
    0.000201069604f, 0.00191210269f, -0.00233291528f, 0.00418954701f, -0.00131767271f, -0.00310816018f, 0.0162413965f, -0.039517661f,
    -0.000287288015f, -0.0026273299f, 0.00891022997f, -0.00776892949f, 0.00654943982f, -0.0023446796f, 0.00119609105f, 0.000778471782f,
    0.000242313007f, 0.00188908083f, -0.00242219147f, 0.00452958801f, -0.0020084577f, -0.00206281689f, 0.0149983396f, -0.0381152815f,
    -0.00702418014f, -0.000193827119f, 0.00764424468f, -0.00723025446f, 0.00644769837f, -0.00244104225f, 0.00131593004f, 0.00070664016f,
    0.000287575147f, 0.0018555558f, -0.00249451471f, 0.00485364381f, -0.00270231144f, -0.000964320285f, 0.013596678f, -0.0362220628f,
    -0.0130753236f, 0.00214593077f, 0.00637005172f, -0.00665430963f, 0.0063099596f, -0.00251421505f, 0.00142551167f, 0.000637220933f,
    0.000336790321f, 0.00181128764f, -0.00254872491f, 0.00515892223f, -0.00339445689f, 0.000181312927f, 0.0120400005f, -0.0338106714f,
    -0.0184614186f, 0.00437923097f, 0.00509671808f, -0.00604616652f, 0.00613828625f, -0.00256452724f, 0.00152451186f, 0.000570553383f,
    0.000389855972f, 0.00175610603f, -0.00258374948f, 0.0054426718f, -0.00407997727f, 0.00136753053f, 0.0103331469f, -0.0308544164f,
    -0.0232044019f, 0.00649468577f, 0.00383299496f, -0.0054109589f, 0.00593490838f, -0.0025924553f, 0.00161269555f, 0.000506937063f,
    0.000446631453f, 0.00168991473f, -0.00259861445f, 0.00570220277f, -0.00475384609f, 0.00258727118f, 0.0084822358f, -0.0273273563f,
    -0.0273273563f, 0.0084822358f, 0.00258727118f, -0.00475384609f, 0.00570220277f, -0.00259861445f, 0.00168991473f, 0.000446631453f,
    0.000506937063f, 0.00161269555f, -0.0025924553f, 0.00593490838f, -0.0054109589f, 0.00383299496f, 0.00649468577f, -0.0232044019f,
    -0.0308544164f, 0.0103331469f, 0.00136753053f, -0.00407997727f, 0.0054426718f, -0.00258374948f, 0.00175610603f, 0.000389855972f,
    0.000570553383f, 0.00152451186f, -0.00256452724f, 0.00613828625f, -0.00604616652f, 0.00509671808f, 0.00437923097f, -0.0184614186f,
    -0.0338106714f, 0.0120400005f, 0.000181312927f, -0.00339445689f, 0.00515892223f, -0.00254872491f, 0.00181128764f, 0.000336790321f,
    0.000637220933f, 0.00142551167f, -0.00251421505f, 0.0063099596f, -0.00665430963f, 0.00637005172f, 0.00214593077f, -0.0130753236f,
    -0.0362220628f, 0.013596678f, -0.000964320285f, -0.00270231144f, 0.00485364381f, -0.00249451471f, 0.0018555558f, 0.000287575147f,
    0.00070664016f, 0.00131593004f, -0.00244104225f, 0.00644769837f, -0.00723025446f, 0.00764424468f, -0.000193827119f, -0.00702418014f,
    -0.0381152815f, 0.0149983396f, -0.00206281689f, -0.0020084577f, 0.00452958801f, -0.00242219147f, 0.00188908083f, 0.000242313007f,
    0.000778471782f, 0.00119609105f, -0.0023446796f, 0.00654943982f, -0.00776892949f, 0.00891022997f, -0.0026273299f, -0.000287288015f,
    -0.039517661f, 0.0162413965f, -0.00310816018f, -0.00131767271f, 0.00418954701f, -0.00233291528f, 0.00191210269f, 0.000201069604f,
    0.000852337495f, 0.00106640903f, -0.0022249527f, 0.00661330867f, -0.00826536277f, 0.0101586749f, -0.00514054949f, 0.00715473163f,
    -0.0404570698f, 0.0173234782f, -0.00409489099f, -0.000634565576f, 0.00383633298f, -0.00222792239f, 0.0019249263f, 0.000163875283f,
    0.00092782105f, 0.000927389188f, -0.00208184886f, 0.00663763651f, -0.00871471971f, 0.0113800346f, -0.00771815887f, 0.0153198559f,
    -0.0409618026f, 0.0182433953f, -0.00501812557f, 3.64487533e-05f, 0.00347275792f, -0.00210851366f, 0.00192791643f, 0.000130726755f,
    0.00100446972f, 0.000779627573f, -0.00191552283f, 0.00662098035f, -0.00911234115f, 0.0125646089f, -0.0103435552f, 0.0242245853f,
    -0.0410604703f, 0.0190010958f, -0.00587356908f, 0.00069117359f, 0.00310161412f, -0.00197604293f, 0.00192149243f, 0.000101589022f,
    0.00108179614f, 0.000623810255f, -0.00172630163f, 0.00656214005f, -0.00945378135f, 0.0137026019f, -0.0129988893f, 0.0338838753f,
    -0.0407818907f, 0.0195976184f, -0.00665752497f, 0.00132565243f, 0.00272565537f, -0.00183190547f, 0.0019061227f, 7.63974875e-05f,
    0.00115928054f, 0.000460711834f, -0.00151468819f, 0.00646017473f, -0.00973484571f, 0.0147841844f, -0.0156651022f, 0.0443110735f,
    -0.0401549789f, 0.0200350408f, -0.00736690014f, 0.00193618857f, 0.00234757899f, -0.00167752648f, 0.00188231903f, 5.50602095e-05f,
    0.0012363734f, 0.000291193175f, -0.00128136383f, 0.00631441769f, -0.00995162788f, 0.0157995585f, -0.0183219676f, 0.0555178637f,
    -0.0392086396f, 0.0203164246f, -0.00799920602f, 0.00251936239f, 0.00197000889f, -0.00151434979f, 0.00185063084f, 3.74602883e-05f,
    0.00131249839f, 0.000116198386f, -0.00102718951f, 0.0061244899f, -0.0101005462f, 0.0167390247f, -0.0209481413f, 0.0675142167f,
    -0.0379716599f, 0.0204457562f, -0.00855255578f, 0.00307204621f, 0.00159547961f, -0.00134382684f, 0.00181163937f, 2.34583449e-05f,
    0.00138705578f, -6.32489622e-05f, -0.000753205797f, 0.0058903119f, -0.0101783788f, 0.01759305f, -0.0235212163f, 0.0803083488f,
    -0.0364726045f, 0.0204278849f, -0.00902565761f, 0.00359141675f, 0.00122642156f, -0.00116740593f, 0.00176595184f, 1.28950739e-05f,
    0.00145942612f, -0.00024605038f, -0.000460631507f, 0.00561211384f, -0.0101822976f, 0.0183523381f, -0.0260177846f, 0.0939066864f,
    -0.0347397137f, 0.020268459f, -0.00941780442f, 0.00407496505f, 0.000865147389f, -0.000986522016f, 0.00171419567f, 5.59384079e-06f,
    0.00152897438f, -0.000431037756f, -0.000150860987f, 0.00529044376f, -0.0101099004f, 0.0190079002f, -0.0284135043f, 0.10831384f,
    -0.0328008042f, 0.0199738585f, -0.00972885994f, 0.00452050406f, 0.000513839695f, -0.000802586783f, 0.00165701283f, 1.36329878e-06f,
    0.00159505424f, -0.000616979397f, 0.000174539985f, 0.00492617375f, -0.00995924164f, 0.0195511267f, -0.0306831727f, 0.123532582f,
    -0.0306831727f, 0.0195511267f, -0.00995924164f, 0.00492617375f, 0.000174539985f, -0.000616979397f, 0.00159505424f, 2.51326737e-14f,
};
/* END TABLES */

static const float fm_ratio[OSC_FM_RATIOS] = {0.5f, 1.0f, 1.41421356f, 2.0f, 3.0f, 3.5f, 4.0f, 5.0f, 6.0f, 7.0f, 8.0f};

/* ---- small maths ---- */

/* sin(2 pi x), x in cycles (any): folded to a quarter, then a degree-9 odd polynomial (error 2e-7, float's own; its
   own, not wt_dsp.c's m_sin, which is double and static: wt_dsp.c is used as it is, for wt_decay_ms only) */
static inline float sin_cyc(float x)
{
    float y = x - FLOORF(x + 0.5f);                   /* -0.5 .. 0.5 */
    float z = 0.25f - FABSF(0.25f - FABSF(y));        /* 0 .. 0.25: sin(2 pi z) = |sin(2 pi y)| */
    float z2 = z * z;
    float s = z * (6.28318516f + z2 * (-41.341655f + z2 * (81.6010041f + z2 * (-76.5497825f + z2 * 39.5367068f))));
    return y < 0.0f ? -s : s;
}

static float rsqrt1(float y)                          /* 1 / sqrt(y), y in 1 .. 2 (Newton from 1) */
{
    float x = 1.0f;
    for (int i = 0; i < 6; i++)
        x *= 1.5f - 0.5f * y * x * x;
    return x;
}

static float cents_ratio(unsigned cents)              /* 2^(cents / 1200), cents 0..50 */
{
    float y = cents * (0.69314718f / 1200.0f);
    return 1.0f + y * (1.0f + y * (0.5f + y * (1.0f / 6.0f + y * (1.0f / 24.0f))));
}

static int ceil_d(double t)                           /* the first whole sample at or after t */
{
    int j = (int)t;
    return (double)j < t ? j + 1 : j;
}

/* ---- the shapes: pieces a + b u over a cycle (u = 0..1), and what changes where each ends ---- */

struct shp {
    int kind;                         /* OSC_SAW .. OSC_SINE, 0 = none (Noise's sub) */
    int np;                           /* pieces */
    float end[3], a[3], b[3];         /* piece k: u in [end[k - 1], end[k]) */
    float dv[3], ds[3];               /* the jump in value, in slope (a unit of phase), where piece k ends */
    float v0, s0, vr, sr;             /* value and slope at u = 0, and just before u = frac(R) (the restart) */
};

static void shape_init(struct shp *s, int kind, float width, float R)
{
    for (int k = 0; k < 3; k++)
        s->end[k] = 1.0f, s->a[k] = s->b[k] = s->dv[k] = s->ds[k] = 0.0f;
    s->kind = kind;
    s->np = 1;
    switch (kind) {
    case OSC_SAW:
        s->a[0] = -1.0f, s->b[0] = 2.0f, s->dv[0] = -2.0f;
        break;
    case OSC_SQUARE:                                  /* no DC: high 2 (1 - d), low -2 d */
        s->np = 2;
        s->end[0] = width;
        s->a[0] = 2.0f * (1.0f - width), s->a[1] = -2.0f * width;
        s->dv[0] = -2.0f, s->dv[1] = 2.0f;
        break;
    case OSC_TRIANGLE:                                /* 0 rising, as Sine */
        s->np = 3;
        s->end[0] = 0.25f, s->end[1] = 0.75f;
        s->a[0] = 0.0f, s->b[0] = 4.0f, s->a[1] = 2.0f, s->b[1] = -4.0f, s->a[2] = -4.0f, s->b[2] = 4.0f;
        s->ds[0] = -8.0f, s->ds[1] = 8.0f;
        break;
    default:
        break;
    }
    float u = R - FLOORF(R);                          /* the left limit at the restart: u = 0 means u -> 1 */
    if (u <= 0.0f)
        u = 1.0f;
    if (kind == OSC_SINE) {
        s->v0 = 0.0f, s->s0 = 6.2831853f;
        s->vr = sin_cyc(u), s->sr = 6.2831853f * sin_cyc(u + 0.25f);
    } else {
        int k = 0;
        while (k < s->np - 1 && u > s->end[k])
            k++;
        s->v0 = s->a[0], s->s0 = s->b[0];
        s->vr = s->a[k] + s->b[k] * u, s->sr = s->b[k];
    }
}

/* The value at heard phase x (any, cycles), right-continuous, and its slope (a unit of phase). Every edge test is
   floor(x - edge), the very test interval() counts crossings with, so a sample and the crossings next to it never disagree
   about which side of an edge it is on. Even the cycle: floor(x - 1) + 1, not floor(x), which for x = -1e-8 would
   give u = x + 1 = 1.0 in float (before the fall) where interval() has counted it (x - 1 = -1.0: after). */
static inline float shape_val(const struct shp *s, float x)
{
    float k = FLOORF(x - 1.0f), u = x - k - 1.0f;    /* u: -1 ulp .. 1 */
    switch (s->kind) {
    case OSC_SAW:
        return 2.0f * u - 1.0f;
    case OSC_SQUARE:
        return FLOORF(x - s->end[0]) <= k ? s->a[0] : s->a[1];
    case OSC_TRIANGLE:
        return u < 0.25f ? 4.0f * u : u < 0.75f ? 2.0f - 4.0f * u : 4.0f * u - 4.0f;
    case OSC_SINE:
        return sin_cyc(u);
    default:
        return 0.0f;
    }
}

static inline float shape_slope(const struct shp *s, float x)
{
    float u = x - FLOORF(x - 1.0f) - 1.0f;
    switch (s->kind) {
    case OSC_SAW:
        return 2.0f;
    case OSC_TRIANGLE:
        return u < 0.25f || u >= 0.75f ? 4.0f : -4.0f;
    case OSC_SINE:
        return 6.2831853f * sin_cyc(u + 0.25f);
    default:
        return 0.0f;
    }
}

/* ---- the corrections ---- */

/* An edge between samples j - 1 and j, g = j - its time (0 .. 1): a x the residual (step or corner table) into o1
   (and o2), samples j - H .. j + H - 1 as far as they fall in [0, n) */
static void edge(float *o1, float *o2, int n, int j, float g, float a, const float *tab)
{
    float fp = g * Q;
    int p = (int)fp;
    if (p > Q - 1)
        p = Q - 1;
    if (p < 0)
        p = 0;
    float a1 = a * (fp - p), a0 = a - a1;
    const float *r0 = tab + p * TAPS, *r1 = r0 + TAPS;
    int k0 = j - H, i0 = k0 < 0 ? -k0 : 0, i1 = n - k0 < TAPS ? n - k0 : TAPS;
    float *x = o1 + k0;
    if (o2) {
        float *y = o2 + k0;
        for (int i = i0; i < i1; i++) {
            float v = a0 * r0[i] + a1 * r1[i];
            x[i] += v;
            y[i] += v;
        }
    } else {
        for (int i = i0; i < i1; i++)
            x[i] += a0 * r0[i] + a1 * r1[i];
    }
}

static void edge_at(float *o1, float *o2, int n, double t, float a, const float *tab)   /* at time t */
{
    int j = ceil_d(t);                                /* the first sample at or after it */
    edge(o1, o2, n, j, (float)(j - t), a, tab);
}

static void fill_lin(float *o1, float *o2, int j0, int j1, float v, float dv)
{
    if (o2) {
        for (int j = j0; j < j1; j++, v += dv) {
            o1[j] += v;
            o2[j] += v;
        }
    } else {
        for (int j = j0; j < j1; j++, v += dv)
            o1[j] += v;
    }
}

static void fill_sine(float *o1, float *o2, int j0, int j1, float g, float u, float du, float sub)
{
    for (int j = j0; j < j1; j++, u += du) {
        float v = g * sin_cyc(u) + sub;
        o1[j] += v;
        if (o2)
            o2[j] += v;
    }
}

/* ---- one oscillator, no FM: master cycle by master cycle, piece by piece, over [-H, n + H) ----
   m, dm: its phase at sample 0 and its step; R: sync; S: the sub's level (the centre only, else 0), par its half at
   sample 0. g: this oscillator's gain into o1 (and o2). A piece's samples and the edge that ends it are placed by the
   same time (tb), so they always agree. */
static void run_lin(const struct shp *s, float *o1, float *o2, int n, float g, uint32_t m, uint32_t dm, float R,
                    float S, unsigned par)
{
    double P = TWO32 / (double)dm;                    /* samples a master cycle */
    double Ts = -(double)m * (1.0 / TWO32) * P;       /* when the cycle sample 0 is in began */
    while (Ts > -H) {
        Ts -= P;
        par ^= 1u;
    }
    double sp = P / R;                                /* samples a cycle of the heard oscillator */
    float du = (float)(1.0 / sp);
    float jv = g * (s->v0 - s->vr), js = g * (s->s0 - s->sr) * du;   /* the restart's jumps (0 for a whole R) */
    for (; Ts < n + H; Ts += P, par ^= 1u) {
        float sub = par ? -S : S;
        double ta = Ts;
        int c = 0, k = 0;
        for (;;) {
            double ue = (double)c + (double)s->end[k];
            int last = ue >= R;
            if (last)
                ue = R;
            double tb = Ts + ue * sp;
            if (tb > 0.0 && ta < n) {
                int j0 = ta <= 0.0 ? 0 : ceil_d(ta), j1 = tb >= n ? n : ceil_d(tb);
                if (j1 > j0) {
                    float u0 = (float)((j0 - Ts) / sp - c);
                    if (s->kind == OSC_SINE)
                        fill_sine(o1, o2, j0, j1, g, u0, du, sub);
                    else
                        fill_lin(o1, o2, j0, j1, g * (s->a[k] + s->b[k] * u0) + sub, g * s->b[k] * du);
                }
            }
            if (last)
                break;
            if (tb > -H && tb < n + H) {
                if (s->dv[k] != 0.0f)
                    edge_at(o1, o2, n, tb, g * s->dv[k], res_step);
                if (s->ds[k] != 0.0f)
                    edge_at(o1, o2, n, tb, g * s->ds[k] * du, res_ramp);
            }
            ta = tb;
            if (++k == s->np) {
                k = 0;
                c++;
            }
        }
        double tr = Ts + P;                           /* the restart (and the sub's turn) */
        if (tr > -H && tr < n + H) {
            float a = jv + (par ? 2.0f * S : -2.0f * S);
            if (a != 0.0f)
                edge_at(o1, o2, n, tr, a, res_step);
            if (js != 0.0f)
                edge_at(o1, o2, n, tr, js, res_ramp);
        }
    }
}

/* ---- one oscillator with FM: sample by sample, the crossings found between samples ---- */

/* Between samples j - 1 and j the heard phase is taken as the cubic through its values AND speeds at both (the speed
   is exact: the modulator's cosine), tau = 0..1 across the interval. Crossings are found on it (a straight line's
   guess, then bracketed Newton), so their times are right to far under a sample even when FM bends the phase hard,
   and a phase that dips over an edge and back between two samples (the speed changing sign) is seen too. */
struct herm {
    float c0, c1, c2, c3;
};

static inline float hv(const struct herm *h, float t)
{
    return h->c0 + t * (h->c1 + t * (h->c2 + t * h->c3));
}

static inline float hd(const struct herm *h, float t)
{
    return h->c1 + t * (2.0f * h->c2 + t * 3.0f * h->c3);
}

/* Where f (the cubic: what 0, or its speed: what 1) reaches y between lo and hi, which bracket that one crossing and
   f runs one way across (up: rising): Newton from t, any step out of the bracket halving it instead, until a step is
   under 1e-4 sample (2 or 3 steps; up to 10 where the phase barely turns over an edge: a near-double root, where
   Newton only halves its error a step, and unbracketed would stray off it). */
static float root(const struct herm *h, int what, float y, float lo, float hi, float t, int up)
{
    for (int it = 0; it < 10; it++) {
        float f = (what ? hd(h, t) : hv(h, t)) - y, d = what ? 2.0f * h->c2 + 6.0f * h->c3 * t : hd(h, t);
        if ((f < 0.0f) == (up != 0))
            lo = t;
        else
            hi = t;
        float tn = d != 0.0f ? t - f / d : lo;
        tn = tn >= lo && tn <= hi ? tn : 0.5f * (lo + hi);   /* (on an end it may: that end is the root) */
        if (FABSF(tn - t) < 1e-4f)
            return tn;
        t = tn;
    }
    return t;
}

struct mpart {
    float t0, t1, p0, p1, off;
};

/* The part t0..t1 of the interval (the phase there p0, p1 as the samples read it; the cubic stands `off` above):
   split where the speed turns, if it does, into parts it runs one way through. */
static inline int split(const struct herm *h, struct mpart *m, float t0, float t1, float p0, float p1, float off)
{
    float d0 = hd(h, t0), d1 = hd(h, t1);
    if ((d0 < 0.0f) == (d1 < 0.0f)) {
        m[0] = (struct mpart){t0, t1, p0, p1, off};
        return 1;
    }
    float tm = root(h, 1, 0.0f, t0, t1, t0 + (t1 - t0) * d0 / (d0 - d1), d1 > d0);   /* where the speed is 0 */
    float pm = hv(h, tm) - off;
    m[0] = (struct mpart){t0, tm, p0, pm, off};
    m[1] = (struct mpart){tm, t1, pm, p1, off};
    return 2;
}

/* The interval (j - 1, j]: the phase from a (speed sa) to b (speed sb), b as the sample reads it; restart: the master
   turned at tau tr (0..1), the phase then fell by R. Its crossings, each part run one way: an edge at every crossing of
   a piece's end (a straight line's guess, then root() on the cubic); a corner's slope change is ds x |the speed
   there| whichever way it crosses. And the restart's own jump. One flat function: the audio task's stack. */
static void interval(const struct shp *s, float *o1, float *o2, int n, int j, float g, float a, float b, float sa,
                     float sb, float R, float tr, float S, unsigned par)
{
    if (j <= -H || j >= n + H)
        return;
    float bu = tr >= 0.0f ? b + R : b;                /* the end, unwrapped: the cubic runs on through the restart */
    struct herm h = {a, sa, 3.0f * (bu - a) - 2.0f * sa - sb, 2.0f * (a - bu) + sa + sb};
    struct mpart m[4];
    int np;
    if (tr < 0.0f) {
        np = split(&h, m, 0.0f, 1.0f, a, b, 0.0f);
    } else {
        float top = hv(&h, tr), br = top - R;
        np = split(&h, m, 0.0f, tr, a, top, 0.0f);
        np += split(&h, m + np, tr, 1.0f, br, b, R);
        float gj = 1.0f - tr;
        gj = gj < 0.0f ? 0.0f : gj > 0.999999f ? 0.999999f : gj;
        float jv = g * (shape_val(s, br) - shape_val(s, top)) + (par ? 2.0f * S : -2.0f * S);
        float js = g * (shape_slope(s, br) - shape_slope(s, top)) * hd(&h, tr);
        if (jv != 0.0f)
            edge(o1, o2, n, j, gj, jv, res_step);
        if (js != 0.0f)
            edge(o1, o2, n, j, gj, js, res_ramp);
    }
    for (int q = 0; q < np; q++) {
        float t0 = m[q].t0, t1 = m[q].t1, p0 = m[q].p0, p1 = m[q].p1, off = m[q].off;
        if (p0 == p1)
            continue;
        for (int k = 0; k < s->np; k++) {
            float dv = s->dv[k], ds = s->ds[k];
            if (dv == 0.0f && ds == 0.0f)
                continue;
            float e = s->end[k], fa = FLOORF(p0 - e), fb = FLOORF(p1 - e);
            if (fa == fb)
                continue;
            float dir = fb > fa ? 1.0f : -1.0f, c = fb > fa ? fa + 1.0f : fa, rate = (t1 - t0) / (p1 - p0);
            int cnt = (int)(fb > fa ? fb - fa : fa - fb);
            for (int i = 0; i < cnt; i++, c += dir) {
                float x = e + c, t = root(&h, 0, x + off, t0, t1, t0 + (x - p0) * rate, p1 > p0);
                float gj = 1.0f - t;
                gj = gj < 0.0f ? 0.0f : gj > 0.999999f ? 0.999999f : gj;
                if (dv != 0.0f)
                    edge(o1, o2, n, j, gj, dir * g * dv, res_step);
                if (ds != 0.0f)
                    edge(o1, o2, n, j, gj, g * ds * FABSF(hd(&h, t)), res_ramp);
            }
        }
    }
}

/* Sample by sample over (-H, n + H). The edge tests are inline, one floor an edge, and agree exactly with interval()'s:
   floor(x - 1) for the fall at 1, floor(x - d) for the pulse's, floor(2x - 0.5) for both of Triangle's corners
   (2 (x - 0.25), exact). Only a sample whose floors moved, where the speed turned or where the master did goes the
   slow way (interval()), out of the inner loop, so that loop holds everything in registers. The modulator turns by a
   rotation, started each block from its exact phase. KIND is a constant: one copy a shape. */
static inline __attribute__((always_inline)) void fm_loop(const int KIND, const struct shp *s, float *o1, float *o2,
                                                          int n, float g, uint32_t m, uint32_t dm, uint32_t q,
                                                          uint32_t dq, float ic, float R, float S, unsigned par)
{
    float inc = (float)dm * (1.0f / 4294967296.0f), rinc = 1.0f / inc;
    int64_t back = (int64_t)m - (int64_t)H * dm;      /* the master's turns in (-H, 0] */
    if (back < 0)
        par ^= (unsigned)((uint64_t)(-back + 0xffffffffll) >> 32) & 1u;
    float sub = par ? -S : S;
    uint32_t mm = m - H * dm;
    float q0 = (float)((q - H * dq) >> 8) * K32, w = (float)(dq >> 8) * K32;
    float sn = sin_cyc(q0), cs = sin_cyc(q0 + 0.25f), sr = sin_cyc(w), cr = sin_cyc(w + 0.25f);
    float lin = R * inc, kd = ic * 6.2831853f * w;    /* the heard phase's speed, a sample: lin + kd cos */
    float turns = kd > lin ? 1.0f : 0.0f;             /* can it run backwards at all (else no turn to look for) */
    float mfp = (float)(mm >> 8) * K32, pp = R * mfp + ic * sn, spd = lin + kd * cs;
    float d = s->end[0], hi = g * s->a[0], lo = g * s->a[1];
    float k1p = FLOORF(pp - 1.0f), k2p = KIND == OSC_SQUARE ? FLOORF(pp - d) : FLOORF(2.0f * pp - 0.5f);
    int j = -H + 1, end = n + H;
    while (j < end) {
        float psi, sp1, k1, k2 = 0.0f, mf;
        uint32_t m1;
        for (;;) {                                    /* the fast way: no call in here */
            m1 = mm + dm;
            float t = sn * cr + cs * sr;
            cs = cs * cr - sn * sr;
            sn = t;
            mf = (float)(m1 >> 8) * K32;
            psi = R * mf + ic * sn;
            sp1 = lin + kd * cs;
            k1 = FLOORF(psi - 1.0f);                  /* the cycle - 1, as interval() and shape_val() count it */
            if (KIND == OSC_SQUARE)
                k2 = FLOORF(psi - d);
            else if (KIND == OSC_TRIANGLE)
                k2 = FLOORF(2.0f * psi - 0.5f);
            if (m1 < mm || turns * spd * sp1 < 0.0f || (KIND == OSC_SAW && k1 != k1p) ||
                (KIND == OSC_SQUARE && (k1 != k1p || k2 != k2p)) || (KIND == OSC_TRIANGLE && k2 != k2p))
                break;
            if ((unsigned)j < (unsigned)n) {
                float v;
                if (KIND == OSC_SAW)
                    v = g * (2.0f * (psi - k1) - 3.0f);
                else if (KIND == OSC_SQUARE)
                    v = k2 <= k1 ? hi : lo;
                else if (KIND == OSC_TRIANGLE) {
                    float x = g * (4.0f * psi - 2.0f * k2 - 2.0f);
                    v = (int)k2 & 1 ? x : -x;
                } else
                    v = g * sin_cyc(psi);
                v += sub;
                o1[j] += v;
                if (o2)
                    o2[j] += v;
            }
            mm = m1, mfp = mf, pp = psi, k1p = k1, k2p = k2, spd = sp1;
            if (++j >= end)
                return;
        }
        if (m1 < mm) {                                /* the slow way: the master turned in (j - 1, j]: the restart */
            float tau = (1.0f - mfp) * rinc;
            interval(s, o1, o2, n, j, g, pp, psi, spd, sp1, R, tau > 1.0f ? 1.0f : tau, S, par);
            par ^= 1u;
            sub = -sub;
        } else {
            interval(s, o1, o2, n, j, g, pp, psi, spd, sp1, R, -1.0f, S, par);
        }
        if ((unsigned)j < (unsigned)n) {
            float v = g * shape_val(s, psi) + sub;    /* (Sine has no edge: k1, k2 go unused) */
            o1[j] += v;
            if (o2)
                o2[j] += v;
        }
        mm = m1, mfp = mf, pp = psi, k1p = k1, k2p = k2, spd = sp1;
        j++;
    }
}

static void run_fm(const struct shp *s, float *o1, float *o2, int n, float g, uint32_t m, uint32_t dm, uint32_t q,
                   uint32_t dq, float ic, float R, float S, unsigned par)
{
    switch (s->kind) {
    case OSC_SAW:
        fm_loop(OSC_SAW, s, o1, o2, n, g, m, dm, q, dq, ic, R, S, par);
        break;
    case OSC_SQUARE:
        fm_loop(OSC_SQUARE, s, o1, o2, n, g, m, dm, q, dq, ic, R, S, par);
        break;
    case OSC_TRIANGLE:
        fm_loop(OSC_TRIANGLE, s, o1, o2, n, g, m, dm, q, dq, ic, R, S, par);
        break;
    default:
        fm_loop(OSC_SINE, s, o1, o2, n, g, m, dm, q, dq, ic, R, S, par);
        break;
    }
}

/* ---- Noise ---- */

static uint32_t xs(uint32_t x)
{
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return x;
}

/* Left: generator 0. Right, spread w (0..1): each sample generator 1's instead, with chance w (a test on its low
   bits), so the two sides correlate 1 - w and keep both their level and their peak. mono: l gets their average. */
static void run_noise(struct osc_voice *v, float *l, float *r, int n, float w, int mono)
{
    uint32_t x = v->rng[0], y = v->rng[1], wl = (uint32_t)(w * 65536.0f);
    for (int j = 0; j < n; j++) {
        int32_t a = (int32_t)x;
        x = xs(x);
        float nl = ((float)a + (float)(int32_t)x) * LVL_NOISE;
        if (r || mono) {
            int32_t b = (int32_t)y;
            y = xs(y);
            float nr = (y & 0xffffu) < wl ? ((float)b + (float)(int32_t)y) * LVL_NOISE : nl;
            if (r) {
                l[j] += nl;
                r[j] += nr;
            } else {
                l[j] += 0.5f * (nl + nr);
            }
        } else {
            l[j] += nl;
        }
    }
    v->rng[0] = x;
    v->rng[1] = y;
}

/* ---- the note ---- */

static uint32_t mix(uint32_t x)
{
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x ? x : 0x9e3779b9u;
}

void osc_set(struct osc_voice *v, const struct osc_params *p)
{
    v->shape = p->shape >= 1 && p->shape <= OSC_SHAPES ? p->shape : OSC_SAW;
    v->width = p->width < 5 ? 5 : p->width > 95 ? 95 : p->width;
    v->sub = p->sub > 100 ? 100 : p->sub;
    v->sync = p->sync < 10 ? 0 : p->sync > 80 ? 80 : p->sync;
    v->fm = p->fm > 100 ? 100 : p->fm;
    v->fm_ratio = p->fm_ratio < OSC_FM_RATIOS ? p->fm_ratio : OSC_FM_RATIOS - 1;
    v->detune = p->detune > 50 ? 50 : p->detune;
}

void osc_note_on(struct osc_voice *v, const struct osc_params *p, unsigned decay_step)
{
    osc_set(v, p);
    v->ph[0] = 0;
    v->ph[1] = 0x55555555u;
    v->ph[2] = 0xaaaaaaaau;
    v->mod[0] = v->mod[1] = v->mod[2] = 0;
    v->t = 0;
    v->dur = decay_step == OSC_HOLD ? OSC_DUR_HOLD : wt_decay_ms(decay_step) * (WT_SR / 1000);   /* past Hold: 60 s */
    v->rng[0] = mix(p->seed ^ 0x2545f491u);
    v->rng[1] = mix(p->seed ^ 0x9b97e2c3u);
    v->flags = 0;
}

/* The heard oscillator's sync ratio at `c` cycles a sample (plain: none), held so its phase stays under MAXCYC */
static float sync_ratio(const struct osc_voice *v, float c, int plain)
{
    float R = v->sync && !plain ? v->sync * 0.1f : 1.0f;
    if (R * c > MAXCYC)
        R = MAXCYC / c < 1.0f ? 1.0f : MAXCYC / c;
    return R;
}

/* The FM index (cycles) as played at `c`, ratio R, modulator fr x the note: the phase under MAXCYC, the sidebands under
   CARSON, none once the modulator itself is over MAXCYC (plain: none) */
static float fm_index(const struct osc_voice *v, float c, float R, float fr, int plain)
{
    float ic = plain ? 0.0f : v->fm * FM_INDEX, fc = fr * c;
    if (ic > 0.0f) {
        float most = (MAXCYC / c - R) / (6.2831853f * fr);   /* the phase never over MAXCYC a sample */
        float band = ((CARSON - R * c) / fc - 1.0f) * (1.0f / 6.2831853f);   /* Carson: (I + 1) fc + R c <= CARSON */
        most = band < most ? band : most;
        if (fc > MAXCYC || most <= 0.0f)
            ic = 0.0f;
        else if (ic > most)
            ic = most;
    }
    return ic;
}

static float ratio_of(const struct osc_voice *v)
{
    return fm_ratio[v->fm_ratio < OSC_FM_RATIOS ? v->fm_ratio : OSC_FM_RATIOS - 1];
}

/* Oscillator o of the note (0 centre, 1 under, 2 over) into o1 (and o2) at gain g, `c` cycles a sample, the sub (S)
   with the centre; its phases and the sub's half move on by n. Not inlined: the shape and the setup stay off the
   stack the slow FM path runs on. */
static __attribute__((noinline)) void one(struct osc_voice *v, int o, float *o1, float *o2, int n, float g, float c,
                                          float S, unsigned par, int mono, int plain)
{
    c = c > 0.49f ? 0.49f : c;
    uint32_t dm = (uint32_t)(c * TWO32 + 0.5);
    if (dm == 0)
        dm = 1;
    struct shp s;
    if (v->shape == OSC_NOISE) {                      /* the noise, and the sub under it (its master as the centre's) */
        run_noise(v, o1, o2, n, v->detune >= 25 ? 1.0f : v->detune * (1.0f / 25.0f), mono && v->detune);
        if (S != 0.0f) {
            shape_init(&s, 0, 0.5f, 1.0f);
            run_lin(&s, o1, o2, n, 0.0f, v->ph[0], dm, 1.0f, S, par);
        }
        v->flags ^= (uint8_t)((((uint64_t)v->ph[0] + (uint64_t)n * dm) >> 32) & 1u);
        v->ph[0] += (uint32_t)n * dm;
        return;
    }
    float R = sync_ratio(v, c, plain), fr = ratio_of(v), fc = fr * c, ic = fm_index(v, c, R, fr, plain);   /* plain:
                                                                                     OSC_LITE, no sync, no FM */
    shape_init(&s, v->shape, v->width * 0.01f, R);
    if (ic > 0.0f) {
        uint32_t dq = (uint32_t)(fc * TWO32 + 0.5);
        run_fm(&s, o1, o2, n, g, v->ph[o], dm, v->mod[o], dq, ic, R, S, par);
        v->mod[o] += (uint32_t)n * dq;
    } else {
        run_lin(&s, o1, o2, n, g, v->ph[o], dm, R, S, par);
    }
    if (o == 0)
        v->flags ^= (uint8_t)((((uint64_t)v->ph[0] + (uint64_t)n * dm) >> 32) & 1u);
    v->ph[o] += (uint32_t)n * dm;
}

static float level_at(const struct osc_voice *v, uint32_t t)   /* the Decay's quarter cosine */
{
    if (v->dur == OSC_DUR_HOLD)
        return 1.0f;
    if (t >= v->dur)
        return 0.0f;
    return sin_cyc(0.25f - (float)((double)t / (double)v->dur) * 0.25f);
}

int osc_render(struct osc_voice *v, float *l, float *r, int n, float cycles, int mode)
{
    if (n <= 0)
        return v->t >= v->dur;
    uint32_t left = v->t < v->dur ? v->dur - v->t : 0;
    int m = left < (uint32_t)n ? (int)left : n;      /* samples still in the note */
    int lite = mode & OSC_LITE, kind = v->shape, oscs = v->detune && !lite ? 3 : 1;
    int sep = r && (oscs == 3 || (kind == OSC_NOISE && v->detune));   /* r drawn on its own, else a copy of l */
    for (int j = 0; j < n; j++)
        l[j] = 0.0f;
    if (sep)
        for (int j = 0; j < n; j++)
            r[j] = 0.0f;
    if (m > 0) {
        float c0 = cycles > 1e-7f ? (cycles < 0.49f ? cycles : 0.49f) : 1e-7f;   /* (a NaN pitch: the lowest) */
        float S = v->sub * LVL_SUB;
        unsigned par = v->flags & 1u;
        if (kind == OSC_NOISE) {
            one(v, 0, l, sep ? r : 0, n, 1.0f, c0, S, par, !r, 0);
        } else {
            float side = oscs == 3 ? 0.7f * (v->detune >= 5 ? 1.0f : v->detune * 0.2f) : 0.0f;
            float gc = rsqrt1(1.0f + side * side), lvl = kind == OSC_SAW ? LVL_SAW : kind == OSC_SQUARE ? LVL_SQ :
                                                        kind == OSC_TRIANGLE ? LVL_TRI : LVL_SINE;
            if (kind == OSC_SQUARE) {                 /* a narrow pulse peaks at 2 LVL_SQ (IMAX - d): held to one Saw's
                                                         (under 16 % / over 84 %, at most -0.9 dB at 5 %) */
                float d = v->width <= 50 ? v->width * 0.01f : 1.0f - v->width * 0.01f, pk = 2.0f * LVL_SQ * (IMAX - d);
                if (pk > PEAK_ONE)
                    lvl *= PEAK_ONE / pk;
            }
            float gs = lvl * side * gc * (r ? 1.0f : 0.5f), ratio = cents_ratio(v->detune);   /* mono: the sides' mean */
            one(v, 0, l, sep ? r : 0, n, lvl * gc, c0, S, par, 0, lite);
            if (oscs == 3) {
                one(v, 1, l, 0, n, gs, c0 / ratio, 0.0f, par, 0, 0);
                one(v, 2, sep ? r : l, 0, n, gs, c0 * ratio, 0.0f, par, 0, 0);
            }
        }
    }
    /* the note's level: the fade-in, the Decay; nothing after its end */
    float a0 = level_at(v, v->t), a1 = level_at(v, v->t + (uint32_t)m);
    float da = m > 0 ? (a1 - a0) / m : 0.0f, e = a0;
    int jf = v->t < FADE ? (FADE - (int)v->t < m ? FADE - (int)v->t : m) : 0;
    float f = v->t * (1.0f / FADE);
    for (int j = 0; j < jf; j++, e += da, f += 1.0f / FADE) {
        float x = e * f;
        l[j] = CLAMP(l[j] * x);
        if (r)
            r[j] = sep ? CLAMP(r[j] * x) : l[j];
    }
    for (int j = jf; j < m; j++, e += da) {
        l[j] = CLAMP(l[j] * e);
        if (r)
            r[j] = sep ? CLAMP(r[j] * e) : l[j];
    }
    for (int j = m; j < n; j++) {
        l[j] = 0.0f;
        if (r)
            r[j] = 0.0f;
    }
    uint32_t t = v->t + (uint32_t)m;
    v->t = v->dur == OSC_DUR_HOLD && t > 0x7fffffffu ? 0x7fffffffu : t;
    return v->t >= v->dur;
}

/* ---- the CPU guard's estimate ---- */

/* Instructions a sample: the upper envelope (linear programming) of the ARM build's Unicorn counts over 4,000 random and
   worst-case notes, full and lite (research 12-21; test_oscvoice.py checks it still holds over a fresh sweep), + 15 %.
   Per oscillator a sample's own work (Sine's polynomial on top) and its edges, each a scattered correction (with FM a
   pass through the slow path), counted from the heard phase's speed: R x the note, plus FM's swing (its mean |speed|
   is at most R c + 4 I x the modulator), the restart and the speed's turns. */
uint32_t osc_cost(const struct osc_voice *v, float cycles, int mode)
{
    float c = cycles > 1e-7f ? (cycles < 0.49f ? cycles : 0.49f) : 1e-7f, est;
    int plain = mode & OSC_LITE, sub = v->sub != 0;
    if (v->shape == OSC_NOISE) {
        est = 60.0f + (sub ? 11.0f + 350.0f * c : 0.0f);
    } else {
        int oscs = v->detune && !plain ? 3 : 1, sine = v->shape == OSC_SINE;
        float R = sync_ratio(v, c, plain), fr = ratio_of(v), fc = fr * c, ic = fm_index(v, c, R, fr, plain);
        float ne = v->shape == OSC_SQUARE || v->shape == OSC_TRIANGLE ? 2.0f : sine ? 0.0f : 1.0f, ev;
        if (ic > 0.0f) {
            ev = ne * (R * c + 4.0f * ic * fc) + c + (ic * 6.2831853f * fc > R * c ? 2.0f * fc : 0.0f);
            est = oscs * (78.0f + 26.0f * sine + 530.0f * ev) + 3.0f * sub;
        } else {
            ev = ne * R * c + (R != 1.0f || sub ? c : 0.0f);
            est = oscs * (22.0f + 69.0f * sine + 410.0f * ev) + 6.0f;
        }
    }
    return (uint32_t)(est * 1.15f) + 1u;
}

/* ---- a picture of the shape ---- */

#if defined(__has_attribute)
#if __has_attribute(noclone)
#define ONE_COPY __attribute__((noinline, noclone))
#endif
#endif
#ifndef ONE_COPY
#define ONE_COPY __attribute__((noinline))   /* (clang, for the Mac build: no noclone) */
#endif

/* n >= 1 points of one cycle (osc.h osc_shape_cycle) into f, or, f = 0, into q as -32767..32767 (y x 32767 rounded half
   away from 0, clamped). ONE loop for both pictures, in one function of the image (noinline, noclone), so the float
   picture and the screens' cannot drift apart: every point of both is worked out by the same code (test_wtshape.py
   holds the screens' points to osc_shape_cycle's, rounded, for every shape at 1..1000 points). */
static ONE_COPY void shape_cycle(const struct osc_params *p, float *f, int16_t *q, int n)
{
    struct osc_voice v;
    osc_set(&v, p);
    float R = v.sync ? v.sync * 0.1f : 1.0f, ic = v.fm * FM_INDEX, fr = fm_ratio[v.fm_ratio], w = v.width * 0.01f;
    float step = 1.0f / (float)n;
    uint32_t x = mix(p->seed ^ 0x2545f491u);
    for (int i = 0; i < n; i++) {
        float m = (float)i * step;                    /* the note's phase, 0 .. 1 - 1/n */
        float psi = R * m + ic * sin_cyc(fr * m), u = psi - FLOORF(psi), y;
        switch (v.shape) {
        case OSC_SQUARE:
            y = u < w ? 1.0f : -1.0f;
            break;
        case OSC_TRIANGLE:
            y = u < 0.25f ? 4.0f * u : u < 0.75f ? 2.0f - 4.0f * u : 4.0f * u - 4.0f;
            break;
        case OSC_SINE:
            y = sin_cyc(u);
            break;
        case OSC_NOISE:
            x = xs(x);
            y = (float)(int32_t)x * (1.0f / 2147483648.0f);
            break;
        default:
            y = 2.0f * u - 1.0f;
            break;
        }
        if (f) {
            f[i] = y;
        } else {
            float s = __builtin_roundf(y * 32767.0f);   /* vrinta: no add for the compiler to fuse with the multiply */
            q[i] = (int16_t)(s > 32767.0f ? 32767 : s < -32767.0f ? -32767 : (int32_t)s);
        }
    }
}

int osc_shape_cycle(const struct osc_params *p, float *pts, int n)
{
    if (n < 2)
        return 0;
    shape_cycle(p, pts, 0, n);
    return n;
}

int osc_shape_points(const struct osc_params *p, int16_t *pts, int n)
{
    if (n < 1)
        return 0;
    shape_cycle(p, 0, pts, n);
    return n;
}

/* ---- the rows' names ---- */

const char *const osc_shape_names[OSC_SHAPES + 1] = {"--", "Saw", "Square", "Triangle", "Sine", "Noise"};
const char *const osc_fm_ratio_names[OSC_FM_RATIOS] = {"0.5", "1", "1.41", "2", "3", "3.5", "4", "5", "6", "7", "8"};
const char *const osc_sync_names[OSC_SYNC_STEPS] = {
    "Off", "1.0x", "1.1x", "1.2x", "1.3x", "1.4x", "1.5x", "1.6x", "1.7x", "1.8x", "1.9x", "2.0x", "2.1x", "2.2x",
    "2.3x", "2.4x", "2.5x", "2.6x", "2.7x", "2.8x", "2.9x", "3.0x", "3.1x", "3.2x", "3.3x", "3.4x", "3.5x", "3.6x",
    "3.7x", "3.8x", "3.9x", "4.0x", "4.1x", "4.2x", "4.3x", "4.4x", "4.5x", "4.6x", "4.7x", "4.8x", "4.9x", "5.0x",
    "5.1x", "5.2x", "5.3x", "5.4x", "5.5x", "5.6x", "5.7x", "5.8x", "5.9x", "6.0x", "6.1x", "6.2x", "6.3x", "6.4x",
    "6.5x", "6.6x", "6.7x", "6.8x", "6.9x", "7.0x", "7.1x", "7.2x", "7.3x", "7.4x", "7.5x", "7.6x", "7.7x", "7.8x",
    "7.9x", "8.0x"};
