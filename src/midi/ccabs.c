/*
 * A MIDI CC slot moves the knob itself (2.7). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code: it
 * calls stock only (at fixed addresses) and bank 2.
 *
 * STOCK (2.6). A cell's mod slot whose source is a MIDI CC (src 0x8000 | channel << 7 | cc) is a modulation the engine
 * adds to the knob's setting: clamp(setting + Amount x CC), the CC read from stock's CC table (the MIDI object
 * *0x240445d0: per channel a 0..1 copy at + 0x2b4 and a -1..1 copy at + 0x2f4, CC 0..119), bound by stock's binder
 * FUN_0804e7fc, which asks the MIDI object (vtable 0x080d0128, its lookup at + 0x3c = FUN_0804f534) for the entry.
 *
 * THIS. A CC slot on one of the knobs below MOVES THE KNOB over its whole range, through stock's set path (FUN_0809fa50,
 * app message 0x6e, as a knob turn and the FX sends' CC do): CC 0 = the bottom, 64 = the centre (0 on a range across
 * 0, 0 dB on Level and Gain, the middle elsewhere), 127 = the top; a negative Amount reverses (CC 0 = the top, 63 = the
 * centre); its size is not used (but on one knob, Main+'s Filter: below). The engine plays the knob: the slot's engine
 * entry reads a constant 0. The needle, the screens, LIVE REC and the save follow the setting as they follow a turn. MIDI
 * Vol and MIDI Pan slots do the same from CC 7 / CC 10 on the pad's MIDI In channel. FX 1-4 sends are not touched (fxsend.c moves them, as before); Mod
 * Wheel and pitch bend stay modulations.
 *   2.9, Main+'s (padfx.h: the pad's second filter and its delay), on every pad kind. Cutoff, Res, Feedback, Send: as Res.
 *   Time (2.10): so too, over its list: 5 ms, 64 its middle (660 ms), 4 s. The lists: their names on even stretches of the
 *   0..127 (the two Modes' four from 0, 32, 64, 96; Sync's seventeen 7 or 8 apart); Filter 0 = Off, 1 and up = On, Filter
 *   Delay once CC x Amount is half way up: a fader reaches the three, a button (0 / 127) is Off / Filter Delay at Amount
 *   100 % and Off / On at 50 % or less. A negative Amount turns the CC round first (0 = 127).
 *   Knobs: a pad's Level, Filter, Pitch (whole semitones), Res, Pan, Attack, Decay, Release, LFO Rate (free and
 *   synced), LFO Depth, Grain Speed, and the Wavetable / Oscillator knobs Position, Sweep, Detune, Width, Sub, FM
 *   (Sample, Multi, Clip, Slicer, Granular, Wavetable and Oscillator pads alike: the same settings); Start, Length, Loop
 *   Start and Loop End of a Sample or a Granular pad with its sample (pos_ok: both play them from the same ints of the
 *   engine's pad, class A + 0xf8 / 0x104 / 0xfc / 0x100), over the range stock's knobs have on it: 0 .. the sample's frames
 *   (CC 0 = its start, a Length of 0; 64 = its middle; 127 = its end, the whole Length); Loop Start stops at Loop End and
 *   Loop End at Loop Start, as the Waveform screen's two knobs (with a Loop Start past Loop End stock's draw of that
 *   screen starts a DMA2D fill of a negative width, over the memory after the picture); a Slicer pad's (ChopShop's too)
 *   Slice, 1 .. its slices as the Waveform screen's knob has it (CC 0 = the first, 64 = the middle one, 127 = the last;
 *   none: 1), and Slice Seq (its list); a sequence's Step Len and
 *   Step Count (its active layer, as the set path picks it; Step Count 1 .. 256, 1 .. 64 while the sequence is EUCLID,
 *   euclid.c's rule: its Mode changed after the CC, the knob is where euclid.c leaves it until the CC moves). Transpose
 *   has no setting (the set path drops it): its
 *   slots' sum is the transpose itself, so its CC reads the -1..1 copy (CC 64 = none, 0 = -48, 127 = +47 semitones at
 *   Amount +-100 %). The Delay's, the Reverb's, FX3's and FX4's knobs keep 2.6's CC law (the owner, 27 Dec), as every
 *   other target, and Start / Length / Loop on any other pad (Clip, Slicer, Multisample, Wavetable, Oscillator, no
 *   sample), Slice and Slice Seq on one that is not a Slicer: not played there.
 *
 * HOW, without one byte of bank 1:
 *  - The engine side. Once a boot, from the GUI frame, the MIDI object's vtable is copied (here, in D2 RAM) with its
 *    lookup replaced by cca_src, and the object pointed at the copy: the RAM-vtable trick, no stock byte changed. Only
 *    stock's binder calls the lookup (its blx @0x0804e836, lr 0x0804e839; cca_src checks it, anything else goes to stock's
 *    lookup with every register as it was). At that call the binder holds the slot's cell (its engine id: layer << 16 |
 *    row << 8 | column) in r5 (`mov r5, r3` @0x0804e828) and its target in r6 (`ldrh.w r6, [sp, #0x28]` @0x0804e808).
 *    A slot this file registered (key[] below: its cell, target, channel and CC) gets the entry `zero` (reads 0 at + 4:
 *    Amount x 0 adds nothing, the setting's own sum unchanged); any other gets stock's entry. MIDI Vol / MIDI Pan slots
 *    are not bound by the binder: seqsrc.c's pad slot setups (stock's FUN_08056810 / FUN_08067018 behind envmod.c) ask
 *    cca_ctl, and a registered one is set up with no source. So a slot is zeroed only once it is moved here, and a slot
 *    this file does not register (another target, the table full) plays as before.
 *  - The GUI side (cca_frame). A bind of a slot that is no key yet (a load, an edit, a paste: the binder or cca_ctl says
 *    so, unk) makes the next frame read every store, kept as a hash; once more 30 frames later (a store the
 *    loader emptied after that read); the MOD page's cell every frame while it is up; one pad's MIDI In a frame (a
 *    change: that pad read again - its MIDI Vol / Pan keys follow its channel; a pad with a slot on Start / Length / Loop
 *    / Slice / Slice Seq: its sample in or gone, its mode another, its slices more or fewer looked at too: a Slice still
 *    where its controller put it goes to that place among the new ones); one sequence's active layer a frame, once a
 *    sequence has a CC slot (another picked: its slots are the keys; its knobs stay where they are until their CCs move).
 *    A load binds the pads' slots only (stock's FUN_0809cb4c sends no sequence's): cca_seq sees it send the sequences,
 *    their stores are read at the next frame and their knobs take their controllers' values as the pads' do. A store
 *    whose hash moved is read again:
 *    its slots on the knobs above become keys. A new key is bound again at once (stock's own slot command 0x3a for that
 *    slot, sent by the app's own sender): the binder's call comes back here and finds it, so
 *    the slot reads 0 from that block on - a project bound before the swap (a load at power-on) is re-bound the same
 *    way. Every bind of a key is counted (bcnt, the audio task's only write); the GUI acts on a new count: the knob
 *    jumps to the controller's value if the CC table holds one above 0 (a CC at 0 is a controller never moved since boot,
 *    or at its bottom: the knob stays), and the key is live from then on: each frame its CC is compared with the value
 *    last seen, a move sets the knob (the last move wins when two slots share a knob), after a look at its slot (still
 *    there, its direction as it says now; gone - a paste or a Clear outside the MOD page - the key goes and its slot, if
 *    any, is bound again). Before its first bind a key never sets anything (the engine still adds its CC then).
 *  - RAM: struct cca at 0x30047c00 (D2 SRAM1-3, its last KB): stock never uses D2 (wt_voice.c), wt_voice.c's copy ends
 *    at 0x30027c00 and fx2_room.c's plate lines at 0x30047c00. Written whole with 64-bit stores (its ECC words set)
 *    before anything reads it, whenever the MIDI object still has stock's vtable: at the first frame of a boot, and
 *    after a warm reset (the RAM keeps old bytes; the object is built again with stock's vtable). Nothing reads it
 *    before the object points at the copy (ccabs.h cca_running: then it is written), and a stale copy is never jumped
 *    through: the object points at it only once it was written this boot.
 *  - The screen (hush). Stock's set path ends with the message 0x66 {cell} for the screen shown, which it gets at the
 *    next frame (only it: FUN_080ab570; a screen that opens reads the settings itself: its 0xd4, then a 0x66 of its own).
 *    Most of stock's screens then build everything again whatever the cell is: a CC on one pad redrew another pad's knob
 *    page or the MOD page (~70,000 to 330,000 instructions a move). So that message is made an empty one (id 0, which no
 *    screen takes) when the screen shown has nothing of this knob; and of two that wait for the same cell (two knobs of
 *    the pad shown moved in one frame) only the last is left. The setting, the engine, the project's changed mark: set
 *    as before. Two screens turn their knobs from a number of their own that no message sets: the Mixer's Level and Pan
 *    (the picked pad's) and a sequence's Step Len and Step Count get the value here (turned), so the hand goes on from it.
 * CPU: GUI task, a quiet frame: no key - a few compares and one pad's MIDI In (~45 instructions; with a CC slot on a
 * sequence, one sequence's layer too, ~20); a key - a load, a convert and two compares (~25). A move: a look at its slot,
 * then stock's set path, as a knob turn. Audio task: nothing per block (the same entries, Amount x 0); a bind runs a pass
 * over the keys.
 * Without bank 2 none of this runs: the MIDI object keeps stock's vtable, the CC adds as in 2.6.
 */
#include <stdint.h>
#include "padfx/padfx.h"
#include "midi/ccabs.h"
#include "macro/macro.h"
#include "wavetable/wt.h"

#define FN(addr) ((addr) | 1u)
struct ref {
    uint32_t tag;
    uint16_t id, _r;
};
typedef int (*set_param_fn)(uint8_t *app, const struct ref *ref, int id, int value, int extra);
typedef uint32_t (*lookup_fn)(const uint8_t *midi, unsigned src, unsigned bi);
typedef void (*slot_cmd_fn)(uint8_t *eng, uint32_t cell, unsigned dest, unsigned slot, unsigned src, int amount,
                            uint32_t w4);
#define fw_set_param ((set_param_fn)FN(0x0809fa50))   /* the app's set handler (message 0x6e) */
#define fw_lookup    ((lookup_fn)FN(0x0804f534))      /* the MIDI object's lookup (vtable + 0x3c) */
typedef int (*setting_fn)(const void *store, int param);
#define fw_setting   ((setting_fn)FN(0x08093e9c))     /* a store's setting (its first entry with the id) */
#define fw_slot_cmd  ((slot_cmd_fn)FN(0x0804c6d4))    /* the app's slot command to the engine (message 0x3a {cell,
                                                         target, slot, source, Amount} into its ring, FUN_08051738) */

#define APP          ((uint8_t *)0x24020088u)
#define APP_SCREEN   0x8ca4
#define APP_PADS     0x1840u       /* + row x 0xf0 + col x 0x30 */
#define APP_FX       0x2fc0u       /* + row x 0x18 */
#define APP_SEQS     0x1c00u       /* + row x 0x370 + col x 0xb0, its layer x 0x2c */
#define ST_ENTS      0x04          /* a store's settings {id u16, _, value i32}, their count (u16) at + 0x0a */
#define ST_MODS      0x10          /* its mod slots (12 bytes each), their count (u16) at + 0x14 */
#define P_SEQLAYER   0xc0          /* a sequence's active layer (layer 0's store), as the set path reads it */
#define P_TRANSPOSE  0x87          /* a sequence's Transpose: no setting (the set path drops it), its slots' sum is the
                                      transpose itself (x 48 semitones, FUN_0805d27c..0x0805d2a2): its CC reads the -1..1
                                      copy, so CC 64 = none, 0 = -48, 127 = +47 (Amount +-100 %) */
#define REF_TAG      0x080eaf38u
#define ENGINE       ((uint8_t *)0x2400a9c0u)
#define ENGINE_OBJ   (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))
#define MIDI_OBJ     (*(uint8_t *volatile *)0x240445d0u)
#define MIDI_VT      0x080d0128u   /* stock's MIDI object vtable: 24 entries, the offset and type words before them */
#define VT_N         24u
#define VT_LOOKUP    15u           /* + 0x3c */
#define BINDER_LR    0x0804e839u   /* the binder's blx r3 @0x0804e836 returns here */
#define GUI_PTR      (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW     0x2b4
#define MODV         0x83f58u      /* the MOD view; its cell ref (u16) at + 0x9e4c */
#define MODV_REF     0x9e4cu
#define SCR_MOD      0x13
#define RCC_AHB2ENR  (*(volatile uint32_t *)0x580244dcu)
#define SRAM123EN    0xe0000000u

/* the cells: 0..15 pads (row x 4 + col), 16..20 FX rows 0..4, 21..36 sequences (row x 4 + col) */
#define S_FX         16u
#define S_MAC        (S_FX + MAC_ROW)   /* the EQ's row: the macros' four settings (macro.h) */
#define S_SEQ        21u
#define NSTORES      37u
#define KEY_ON       0x80000000u
#define KEY(s, d, ch, cc) (KEY_ON | (uint32_t)(s) << 20 | (uint32_t)(d) << 11 | (uint32_t)(ch) << 7 | (uint32_t)(cc))
#define KEY_S(k)     ((unsigned)((k) >> 20) & 0x3fu)   /* (bit 30: KEY_CTL) */
#define KEY_D(k)     ((unsigned)((k) >> 11) & 0x1ffu)
#define KEY_CH(k)    ((unsigned)((k) >> 7) & 0xfu)
#define KEY_CC(k)    ((unsigned)(k) & 0x7fu)
#define KEY_CHMASK   0x780u
#define KEY_CTL      0x40000000u   /* a MIDI Vol / MIDI Pan slot's key: CC 7 / 10 on the pad's MIDI In (its channel) */
#define CC_VOL       7u
#define CC_PAN       10u
#define SRC_VOL      0x1cu
#define SRC_PAN      0x1du
#define P_MIDICH     0x6a          /* a pad's MIDI In: 0 None, 1..16 */
#define P_MODE       0x8b          /* its Pad Mode */
#define P_MULTISAM   0xea          /* a Multisample (its Start and Length knobs are not played: 0x08056f0c) */
#define P_LOOPSTART  0x91
#define P_LOOPEND    0x92
#define PCH_POS      0x100         /* pad_ch: a Sample or Granular pad with its sample (Start / Length / Loop: pos_ok) */
#define PCH_SLICER   0x200         /* ... a Slicer (Slice / Slice Seq keys) */
#define PCH_REV      0x2000        /* ... one of the first, or a Clip (Reverse) */
#define PCH_HAS      0x40u         /* pch[]: | the pad has a slot on one of the seven, ... */
#define PCH_WAS      0x80u         /* ... | it was such a pad with its sample when last read */
#define P_SLICE      0x4e          /* a Slicer pad's Slice, 1 .. its slices */
#define P_SLICESEQ   0xa2          /* ... and Slice Seq (its list) */
#define MODE_CLIP    1
#define MODE_SLICER  2             /* (ChopShop's too: chopmode.c) */
#define MODE_GRAN    3             /* (a Sample pad's is 0) */
#define SIG_NSH      8u            /* a pad's sig: its slices' count in it, if it has a slot on one of the seven */
#define SIG_N        (0x3ffu << SIG_NSH)
#define SIG_LY       (3u << SIG_NSH)   /* a sequence's sig: the layer it was read from */
#define L_PICK       0x7fu         /* last[]: a key made by a layer picked: its bind sets nothing (no CC value is this) */
#define AT_MIDICH    6u            /* where a Sample pad's defaults put these settings (set_at looks there first) */
#define AT_MODE      8u
#define AT_LOOPSTART 15u
#define AT_MULTISAM  32u
#define P_WT         0x18b
#define AT_WT        94u
#define P_OSC        0x13d
#define AT_OSC       99u
#define I_NEG        0x01u         /* info: Amount < 0 */
#define I_WAIT       0x02u         /* ... not bound since it became a key: sets nothing yet */
#define I_TGT        3u            /* ... >> 3: its knob's row in cca_tgts (a move looks no row up) */
#define MAXSLOTS     64u           /* a store holds 12 (its allocation); more is not a store */

#define CCA_BASE     0x30047c00u
#define CCA_END      0x30048000u   /* the end of SRAM1-3 */
#define CCA_MAGIC    0x43434142u   /* "BACC" */
#define CCA_K        88u

struct cca {
    uint32_t magic;
    uint32_t vt[2u + VT_N];        /* the MIDI object's vtable (its two words before it, then its entries), lookup ours */
    uint32_t zero[2];              /* the entry a moved slot gets: 0 at + 4 */
    uint8_t again, hi;             /* frames to the next look at every store (once after a load: a store the loader
                                      emptied after the look its binds caused), and A_LAYERS, A_SENT; keys in use are below hi */
    uint8_t unk;                   /* a bind of a slot that is no key yet, on one of the knobs (cca_src, audio task):
                                      every store read at the next frame */
    uint8_t tick;                  /* GUI frames: the pad whose MIDI In is looked at */
    uint32_t gen;                  /* + 1 whenever a slot starts or stops being one this moves (ccvis.c: its picture) */
    uint32_t sig[NSTORES];         /* each store's slots as last read (0: not yet) */
    uint8_t lidx[16];              /* a sequence's layer setting: its entry's index in layer 0's store, as last found */
    uint32_t key[CCA_K];           /* 0: free */
    uint8_t last[CCA_K];           /* its CC value last seen | 0x80; 0: none (the controller never sent it since boot) */
    uint8_t info[CCA_K];
    uint8_t bseen[CCA_K];          /* bcnt as last acted on (GUI) */
    uint8_t bcnt[CCA_K];           /* binds of the key (cca_src, audio task) */
    const uint8_t *obj;            /* the MIDI object this was written for */
    uint8_t pch[16];               /* each pad's MIDI In as last seen (one pad a frame: a change, its store read again) */
    uint8_t pidx;                  /* the MIDI In setting's entry in a pad's store, as last found */
    uint8_t ctl;                   /* a MIDI Vol / MIDI Pan key was made since the copy (ccvis.c asks no more without) */
    uint8_t bnd, _r2;              /* a key was bound since the GUI last looked at the counts (cca_src, cca_ctl) */
    uint32_t vq;                   /* the view ring's count after the last message emptied (hush): the same count at the next
                                      set = nothing posted since, the same screen, ... */
    uint16_t only, _r3;            /* ... which can show a knob of this cell only (0xffff: of none) */
};
_Static_assert(sizeof(struct cca) <= CCA_END - CCA_BASE && sizeof(struct cca) % 8u == 0u, "struct cca fits D2's last KB");
_Static_assert(CCA_BASE == CCA_BLOCK && __builtin_offsetof(struct cca, vt) + 8u == CCA_VTCOPY - CCA_BLOCK &&
               __builtin_offsetof(struct cca, hi) == CCA_HI - CCA_BLOCK &&
               __builtin_offsetof(struct cca, gen) == CCA_GEN - CCA_BLOCK &&
               __builtin_offsetof(struct cca, ctl) == CCA_CTL - CCA_BLOCK, "ccabs.h's offsets");
_Static_assert(CCA_BASE >= 0x30027c00u + 4u * 0x8000u, "above fx2_room.c's plate lines (RVF_D2 + 4 x RVF_LINE) and "
               "wt_voice.c's copy (0x30000000 + WT_TABLE_BYTES)");
#define CCA ((struct cca *)CCA_BASE)

/* the knobs, their range as the registry gives it (test_ccabs.py holds the two to each other) */
#define K_PAD 1u
#define K_SEQ 4u
#define K_MAC 2u                   /* a macro: 0..1000, as Res (tgt_of) */
#define R_SEMIS 1u
#define R_POS   2u                 /* (bits: needs() and map() test them) */
#define R_SLICER 4u                /* a Slicer pad's: its list, ... */
#define R_SLICE  (4u | 8u)         /* ... its slices */
#define R_STEPS  8u                /* a sequence's Step Count: 64 at most while it is EUCLID */
#define R_LIST   16u               /* a list, its names on even stretches of the 0..127, ... */
#define R_ONOFF  32u               /* ... or 0 = its first name, 1 and up = the second, the third (if any) from half way up of
                                      CC x Amount (Main+'s Filter). With R_LIST: 0 = its first name, the others on even
                                      stretches of the 0..127 */
#define R_REV    64u               /* Reverse: a Sample or Granular pad with its sample, or a Clip (its own setting: moved_own) */
#define R_TOP    (2u | 8u)         /* the pad (the sequence) gives the range's top */
#define EU_TOP   64                /* euclid.c's EU_STEPS */
#define P_SEQMODE 0xb7             /* a sequence's Mode (0 PADS), its EUCLID flag (bits 0..7): layer 0's settings */
#define P_EUCLID 0x195
#define A_COUNT  0x3fu             /* again: the frames, ... */
#define A_LAYERS 0x40u             /* ... a sequence's layer (any of the 64) has a CC slot: another picked is looked for, ... */
#define A_SENT   0x80u             /* ... sequence (0,0) was sent to the engine since the last frame (cca_seq) */
#define REC_SLICES 0x2cu           /* a pad's record: its slices' count (its list at + 0x28, copied by FUN_0809a830) */
#define REC_FRAMES 0x20u           /* a pad's record (its store, 0x30 bytes): its sample's frames (u64 at + 0x20, as stock's
                                      Pos page ranges its rows: FUN_08098fd0's ldrd @0x08099138) */
struct tgt {
    uint16_t id;
    uint8_t kind, semis;           /* semis: Pitch, whole semitones (R_SEMIS); R_POS: the range is the pad's sample, 0 ..
                                      its frames, as stock's knobs have it (the Pos page's rows, the Waveform screen's
                                      four: test_ccabs.py turns them to both ends; lo, hi: the registry's, unused).
                                      R_SLICE: 1 .. the pad's slices, the Waveform screen's Slice knob (FUN_080a54a0
                                      ranges it so, 1 .. 1 without slices; hi: unused - the Pos page's row goes on to 128,
                                      where the engine plays the last slice: 0x08064a60) */
    int32_t lo, hi;
};
static const struct tgt cca_tgts[] = {
    {0x004, K_PAD, 0, -96000, 12000},   /* Level (mdB) */
    {0x0c8, K_PAD, 0, -1000, 1000},     /* Filter */
    {0x05c, K_PAD, R_SEMIS, -24000, 24000},   /* Pitch */
    {0x011, K_PAD, 0, 0, 1000},         /* Res */
    {0x062, K_PAD, 0, -1000, 1000},     /* Pan */
    {0x03c, K_PAD, 0, 0, 1000},         /* Attack */
    {0x03e, K_PAD, 0, 0, 1000},         /* Decay */
    {0x040, K_PAD, 0, 0, 1000},         /* Release */
    {0x009, K_PAD, 0, 0, 1000},         /* LFO Rate */
    {0x00a, K_PAD, 0, 0, 14},           /* LFO Rate, synced (its list) */
    {0x00b, K_PAD, 0, 0, 1000},         /* LFO Depth */
    {0x05d, K_PAD, 0, 0, 2000},         /* Grain Speed (1000 = the sample's speed) */
    {0x192, K_PAD, 0, 0, 1000},         /* Wavetable Position */
    {0x193, K_PAD, 0, -1000, 1000},     /* Wavetable Sweep */
    {0x165, K_PAD, 0, 0, 50},           /* Wavetable Detune */
    {0x13e, K_PAD, 0, 5, 95},           /* Oscillator Width */
    {0x13f, K_PAD, 0, 0, 1000},         /* Oscillator Sub */
    {0x141, K_PAD, 0, 0, 1000},         /* Oscillator FM */
    {0x08f, K_PAD, R_POS, 0, 1000},     /* Start (frames: the pad's sample's, pos_ok) */
    {0x090, K_PAD, R_POS, 0, 1000},     /* Length */
    {P_LOOPSTART, K_PAD, R_POS, 0, 1000},
    {P_LOOPEND, K_PAD, R_POS, 0, 1000}, /* (the two never cross: moved) */
    {P_SLICE, K_PAD, R_SLICE, 1, 128},  /* Slice */
    {P_SLICESEQ, K_PAD, R_SLICER, 0, 4},      /* Slice Seq (its list) */
    /* the Delay's, the Reverb's, FX3's and FX4's knobs keep 2.6's CC law (the owner, 27 Dec: "it already works as I
       would for CC") */
    {0x085, K_SEQ, 0, 0, 14},           /* Step Len (its list) */
    {0x086, K_SEQ, R_STEPS, 1, 256},    /* Step Count (Transpose, 0x87, has no setting: the set path drops it, so it
                                           stays a modulation) */
    {0x0ed, K_PAD, R_LIST, 0, 3},       /* Main+ (padfx.h): Mode */
    {0x182, K_PAD, R_LIST, 0, 16},      /* Sync */
    {0x0ee, K_PAD, R_ONOFF, 0, 2},      /* Filter: Off, On, Delay */
    {0x17d, K_PAD, R_LIST | R_ONOFF, 0, 4},   /* the delay's Mode: Off, then the four */
    {0x05a, K_PAD, R_LIST, 0, 7},       /* a Granular pad's Pitch Mode (grain.h) */
    {0x06c, K_PAD, R_REV | R_ONOFF, 0, 1},    /* Reverse (revmod.c): 0 Off, 1 and up On. Where Start's CC moves Start, and on a Clip; on a
                                                 Slicer pad the slot is Direction's: a source (revmod.c) */
};                                      /* (Cutoff, Res, Feedback, Send, Time: Res's row, tgt_of) */
#define NT (sizeof cca_tgts / sizeof cca_tgts[0])
_Static_assert(NT <= 256u >> I_TGT, "a row fits in info");
_Static_assert(R_POS << 7 == PCH_POS && R_SLICER << 7 == PCH_SLICER && R_REV << 7 == PCH_REV, "needs()");

uint8_t *j3_block_b2(void);        /* padshape.c */

static const struct tgt *tgt_of(unsigned id, unsigned kind)
{
    if (kind == K_MAC) {
        if (mac_index(id) < 0)
            return 0;
        id = 0x011u;
        kind = K_PAD;
    }
    int f = pf_index(id);                                  /* Main+'s Cutoff, Res, Feedback, Send: Res's range; Time: moved_own */
    if (f >= 0 && !(PF_LISTS >> f & 1u))
        id = 0x011u;
    for (unsigned i = 0; i < NT; i++)
        if (cca_tgts[i].id == id && (cca_tgts[i].kind & kind))
            return &cca_tgts[i];
    if ((kind & K_PAD) && ((gr_maybe(id) && gr_index(id) >= 0) ||   /* 2.12: a Granular pad's grains (grain.h), 0 .. 1000: Res's row */
                           txm_index(id) >= 0))            /* .. Texture's Scatter; its Grain Size (moved_own) */
        return tgt_of(0x011u, K_PAD);
    return 0;
}

static unsigned kind_of(unsigned s)
{
    return s < S_FX ? K_PAD : s >= S_SEQ ? K_SEQ : s == S_MAC ? K_MAC : 0u;   /* (the other FX rows: none of these knobs) */
}

/* CC 0..127 onto t's range: 64 = the centre (0 across 0, else the middle), reversed by a negative Amount; each half
   rounded to the nearest (its numerator is never negative; no 32-bit overflow up to a range of 2^31 - 1 frames: the
   upper half divides first, the lower multiplies in 64 bits; test_ccabs.py) */
static int32_t map(const struct tgt *t, unsigned cc, unsigned neg, int32_t top)
{
    int32_t lo = t->lo, hi = t->hi, c, v;
    if (neg)
        cc = 127u - cc;
    if (t->semis & R_TOP)
        hi = top;
    c = lo < 0 && hi > 0 ? 0 : (int32_t)(((uint32_t)lo + (uint32_t)hi) >> 1);
    if (cc >= 64u) {                                       /* (hi - c) = 63 q + r: no 64-bit divide (bank 2) */
        uint32_t d = (uint32_t)(hi - c), m = cc - 64u;
        v = c + (int32_t)(d / 63u * m + (d % 63u * m + 31u) / 63u);
    } else
        v = lo + (int32_t)(((uint64_t)(uint32_t)(c - lo) * cc + 32u) >> 6);
    if (t->semis == R_SEMIS)
        v = (v >= 0 ? v + 500 : v - 500) / 1000 * 1000;
    return (int32_t)v;
}

/* pad s's sample frames (its record), 0: none, or past an int (no Start / Length / Loop move) */
static int32_t frames_of(unsigned s)
{
    const uint8_t *r = APP + APP_PADS + (s >> 2) * 0xf0u + (s & 3u) * 0x30u + REC_FRAMES;
    uint32_t lo = *(const uint32_t *)r, hi = *(const uint32_t *)(r + 4);
    return s < S_FX && !hi && lo < 0x80000000u ? (int32_t)lo : 0;
}

/* n slices: the last one's number, as the knob has it (none: 1) */
static int32_t last_slice(unsigned n)
{
    return n - 1u < 0x7fffffffu ? (int32_t)n : 1;
}

/* sequence q's layer 0 store (its row x 0x370 + its column x 0xb0: 5 columns a row) */
static const uint8_t *layer0_of(unsigned q)
{
    return APP + APP_SEQS + (q + (q >> 2)) * 0xb0u;
}

/* the top of t's range on store s, where its pad or its sequence gives it (t: R_POS, R_SLICE or R_STEPS; the sequence:
   euclid.c flag_of's rule) */
static int32_t top_of(unsigned s, const struct tgt *t)
{
    if (t->semis == R_STEPS) {
        const uint8_t *l0 = layer0_of(s - S_SEQ);
        return !fw_setting(l0, P_SEQMODE) && (fw_setting(l0, P_EUCLID) & 0xff) ? EU_TOP : t->hi;
    }
    return t->semis != R_SLICE ? frames_of(s)
                               : last_slice(*(const uint32_t *)(APP + APP_PADS + (s >> 2) * 0xf0u + (s & 3u) * 0x30u + REC_SLICES));
}

/* store s's settings store (a sequence: its active layer's; 0: none) */
static const uint8_t *store_of(struct cca *c, unsigned s)
{
    if (s < S_FX)
        return APP + APP_PADS + (s >> 2) * 0xf0u + (s & 3u) * 0x30u;
    if (s < S_SEQ)
        return APP + APP_FX + (s - S_FX) * 0x18u;
    unsigned q = s - S_SEQ;
    const uint8_t *st = APP + APP_SEQS + (q >> 2) * 0x370u + (q & 3u) * 0xb0u;
    const uint8_t *e = *(const uint8_t *const *)(st + ST_ENTS);
    unsigned n = *(const uint16_t *)(st + ST_ENTS + 6), i = c->lidx[q];
    if (!e)
        return 0;
    if (i >= n || *(const uint16_t *)(e + 8u * i) != P_SEQLAYER) {   /* the first entry with the id (fw_setting's) */
        for (i = 0; i < n && *(const uint16_t *)(e + 8u * i) != P_SEQLAYER; i++)
            ;
        if (i >= n || i > 0xffu)
            return st;                                   /* no layer setting: layer 0 */
        c->lidx[q] = (uint8_t)i;
    }
    unsigned layer = *(const uint32_t *)(e + 8u * i + 4u);
    return layer < 4u ? st + layer * 0x2cu : 0;
}

/* the cell ref the set path takes (u16 layer << 8 | row << 4 | col) and the engine's id of the cell */
static unsigned ref_of(unsigned s)
{
    return s < S_FX ? (s >> 2) << 4 | (s & 3u) : s < S_SEQ ? 0x300u | (s - S_FX) << 4 : 0x100u | ((s - S_SEQ) >> 2) << 4 | ((s - S_SEQ) & 3u);
}
static uint32_t cell_of(unsigned s)
{
    return s < S_FX ? (s >> 2) << 8 | (s & 3u) : s < S_SEQ ? 0x30000u | (s - S_FX) << 8 : 0x10000u | ((s - S_SEQ) >> 2) << 8 | ((s - S_SEQ) & 3u);
}
static int store_of_cell(uint32_t id)
{
    unsigned layer = id >> 16, row = (id >> 8) & 0xffu, col = id & 0xffu;
    if (layer == 0u && row < 4u && col < 4u)
        return (int)(row * 4u + col);
    if (layer == 3u && row < 5u && col == 0u)
        return (int)(S_FX + row);
    if (layer == 1u && row < 4u && col < 4u)
        return (int)(S_SEQ + row * 4u + col);
    return -1;
}

struct mslot {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _r;
};

/* store st's setting id, looked for at its usual place first (fw_setting's answer: no store holds an id twice) */
static int set_at(const uint8_t *st, unsigned id, unsigned at)
{
    const uint8_t *e = *(const uint8_t *const *)(st + ST_ENTS);
    if (e && at < *(const uint16_t *)(st + ST_ENTS + 6) && *(const uint16_t *)(e + 8u * at) == id)
        return *(const int32_t *)(e + 8u * at + 4u);
    return fw_setting(st, (int)id);
}

/* the pad with store st plays Start / Length / Loop from its knobs: a Sample pad (not a Multisample, whose zones play
   theirs) or a Granular one, with a sample (frames_of's answer), ... */
static inline __attribute__((always_inline)) int pos_mode(int mode, int multi)
{
    return !(mode && mode != MODE_GRAN) && !multi;
}
static inline __attribute__((always_inline)) int pos_pad(const uint8_t *st)
{
    const uint8_t *e = *(const uint8_t *const *)(st + ST_ENTS);
    if (*(const uint32_t *)(st + REC_FRAMES + 4) || *(const int32_t *)(st + REC_FRAMES) <= 0 || !e)
        return 0;
    if (*(const uint16_t *)(st + ST_ENTS + 6) > AT_MULTISAM && *(const uint16_t *)(e + 8u * AT_MODE) == P_MODE &&
        *(const uint16_t *)(e + 8u * AT_MULTISAM) == P_MULTISAM)
        return pos_mode(*(const int32_t *)(e + 8u * AT_MODE + 4u), *(const int32_t *)(e + 8u * AT_MULTISAM + 4u));
    return pos_mode(fw_setting(st, P_MODE), fw_setting(st, P_MULTISAM));
}
/* ... and no Oscillator (its Shape 0) or Wavetable (no table: wt_voice.c's rule on such a pad), which have none of the
   four. Any other pad keeps 2.6's CC on them */
static int pos_ok(const uint8_t *st)
{
    return pos_pad(st) && !set_at(st, P_OSC, AT_OSC) && (unsigned)set_at(st, P_WT, AT_WT) - 1u >= WT_TABLES;
}

/* what a knob needs of its pad (pad_ch's flag; 0: nothing) */
static inline __attribute__((always_inline)) int needs(const struct tgt *t)
{
    return (int)((t->semis & (R_POS | R_SLICER | R_REV)) << 7);
}

/* slot e's key if this moves its knob, else 0 (pch: the pad's MIDI In, 0 None: MIDI Vol / Pan slots; s a pad) */
static uint32_t key_of(unsigned s, const struct mslot *e, int pch)
{
    unsigned src = e->src;
    const struct tgt *t = e->amount ? tgt_of(e->dest, kind_of(s)) : 0;
    if (!t || (needs(t) & ~pch))
        return 0;                                          /* (Start / Length / Loop: pos_ok; Slice,
                                                              Slice Seq: a Slicer) */
    pch &= 0xff;
    if (src & 0x8000u)
        return (src & 0x7fu) > 119u ? 0u : KEY(s, e->dest, (src >> 7) & 0xfu, src & 0x7fu);
    if ((src | 1u) == SRC_PAN && s < S_FX && pch - 1 < 16 && pch >= 1)
        return KEY_CTL | KEY(s, e->dest, (unsigned)(pch - 1), src == SRC_VOL ? CC_VOL : CC_PAN);
    return 0;
}

/* the source a key's slot has (a CC, MIDI Vol, MIDI Pan) */
static unsigned src_of(uint32_t k)
{
    unsigned cc = KEY_CC(k);
    return !(k & KEY_CTL) ? 0x8000u | KEY_CH(k) << 7 | cc : cc == CC_VOL ? SRC_VOL : SRC_PAN;
}

/* store s's MIDI In and Pad Mode (a pad's; 0 elsewhere): pch, and the store's signature part. pos: it has a slot on
   Start / Length / Loop / Reverse / Slice / Slice Seq (asked only then: pos_ok, or a Slicer) */
static int pad_ch(const uint8_t *st, unsigned s, unsigned pos, uint32_t *sig)
{
    if (s >= S_FX || !st)
        return 0;
    int ch = set_at(st, P_MIDICH, AT_MIDICH), mode = set_at(st, P_MODE, AT_MODE);
    unsigned p = !pos ? 0u : mode == MODE_SLICER ? PCH_SLICER : mode == MODE_CLIP ? PCH_REV : pos_ok(st) ? PCH_POS | PCH_REV : 0u;
    *sig ^= (uint32_t)ch << 24 ^ (uint32_t)mode << 28 ^ (p & PCH_POS) << 15;   /* (PCH_SLICER: the mode says it) */
    return ch | (int)p;
}

/* ---- the engine side: the MIDI object's lookup (audio task, at a bind) ---- */
uint32_t cca_src_c(const uint8_t *midi, unsigned src, unsigned bicell, unsigned dest);
__attribute__((naked)) uint32_t cca_src(void)
{
    __asm__ volatile(
        "ldr   r12, 1f\n\t"
        "cmp   lr, r12\n\t"
        "bne   2f\n\t"
        "orr   r2, r2, r5, lsl #1\n\t"       /* bi | the cell << 1 (r5, the binder's) */
        "mov   r3, r6\n\t"                   /* the target (r6, the binder's) */
        "b     cca_src_c\n"
        "2:\n\t"
        "ldr   r12, 3f\n\t"                  /* any other caller: stock's lookup, every register as it was */
        "bx    r12\n\t"
        ".p2align 2\n"
        "1: .word 0x0804e839\n"
        "3: .word 0x0804f535\n");
}

uint32_t cca_src_c(const uint8_t *midi, unsigned src, unsigned bicell, unsigned dest)
{
    struct cca *c = CCA;
    int s = store_of_cell(bicell >> 1);
    if (s >= 0 && (src & 0x8000u) && (src & 0x7fu) < 120u && dest < 0x200u) {
        uint32_t k = KEY((unsigned)s, dest, (src >> 7) & 0xfu, src & 0x7fu);
        for (unsigned i = 0, n = c->hi; i < n; i++)
            if (c->key[i] == k) {
                c->bcnt[i]++;
                c->bnd = 1;
                return (uint32_t)c->zero;
            }
        if (tgt_of(dest, kind_of((unsigned)s)))
            c->unk = 1;                                    /* a load or an edit: the GUI reads every store next frame */
    }
    return fw_lookup(midi, src, (bicell & 1u) | (dest == P_TRANSPOSE && (unsigned)(s - (int)S_SEQ) < 16u));
}

/* ---- the GUI side ---- */
/* the MIDI object on stock's vtable: this block written whole (64-bit stores), the copy made, the object pointed at it */
static struct cca *install(uint8_t *midi)
{
    if (!(RCC_AHB2ENR & SRAM123EN)) {                     /* already on from stock's SystemInit (wt_voice.c) */
        RCC_AHB2ENR |= SRAM123EN;
        (void)RCC_AHB2ENR;
    }
    volatile uint64_t *w = (volatile uint64_t *)CCA_BASE;
    for (unsigned i = 0; i < (CCA_END - CCA_BASE) / 8u; i++)
        w[i] = 0;
    struct cca *c = CCA;
    const uint32_t *vt = (const uint32_t *)(MIDI_VT - 8u);
    for (unsigned i = 0; i < 2u + VT_N; i++)
        c->vt[i] = vt[i];
    c->vt[2u + VT_LOOKUP] = (uint32_t)cca_src;
    c->magic = CCA_MAGIC;
    c->obj = midi;
    c->vq = ~0u;
    c->unk = 1;                                            /* a project bound before the swap: every store read now */
    __asm__ volatile("dsb" ::: "memory");
    *(uint32_t *)midi = (uint32_t)&c->vt[2];
    return c;
}

/* slot e of store s sent to the engine again, as the app sends it (the loader, a MOD page edit: FUN_0804c6d4 from
   @0x0809a590 / 0x0809a644 / 0x0809a718): the same command, so the same bind; GUI task, the app's own sender */
static void rebind(unsigned s, const struct mslot *e)
{
    if (ENGINE_OBJ)
        fw_slot_cmd(ENGINE, cell_of(s), e->dest, (unsigned)(uint16_t)e->slot, e->src, (int16_t)e->amount, 0);
}

static void set_knob(struct cca *c, unsigned s, unsigned dest, int32_t v);

/* key i (k) on a Slice knob, the pad's slices n before and another count now: the knob still where the controller put it
   goes to the controller's place among the new ones; a knob turned by hand since stays (until the controller moves) */
static int follow(struct cca *c, unsigned i, uint32_t k, const uint8_t *st, unsigned n)
{
    const struct tgt *t = &cca_tgts[c->info[i] >> I_TGT];
    unsigned u = c->last[i] & 0x7fu, neg = c->info[i] & I_NEG;
    if (!c->last[i] || (c->info[i] & I_WAIT) || fw_setting(st, P_SLICE) != map(t, u, neg, last_slice(n)))
        return 0;
    set_knob(c, KEY_S(k), P_SLICE, map(t, u, neg, top_of(KEY_S(k), t)));
    return 1;
}

/* store s read again if its slots moved: its keys made what they say (a key it keeps is never off meanwhile) */
static void read_store(struct cca *c, unsigned s)
{
    const uint8_t *st = store_of(c, s);
    const struct mslot *e = st ? *(const struct mslot *const *)(st + ST_MODS) : 0;
    unsigned n = e ? *(const uint16_t *)(st + ST_MODS + 4) : 0u;
    if (n > MAXSLOTS)
        return;
    uint32_t sig = (n + 1u) ^ (uint32_t)st;
    unsigned pos = 0;
    for (unsigned i = 0; i < n; i++) {
        sig = (sig ^ (uint32_t)e[i].amount ^ ((uint32_t)e[i].src << 16 | e[i].dest) ^ (uint32_t)e[i].slot << 8) * 0x01000193u;
        pos |= e[i].dest - 0x8fu < 4u || e[i].dest == P_SLICE || e[i].dest == P_SLICESEQ || e[i].dest == P_REVERSE;
    }
    int pch = pad_ch(st, s, pos, &sig);
    if (s >= S_SEQ)
        sig = (sig & ~SIG_LY) | ((uint32_t)st - (uint32_t)layer0_of(s - S_SEQ)) / 0x2cu << SIG_NSH;
    else if (s < S_FX && pos)
        sig = (sig & ~SIG_N) | (*(const uint32_t *)(st + REC_SLICES) << SIG_NSH & SIG_N);
    sig |= 1u;
    uint32_t was = c->sig[s];
    if (sig == was)
        return;
    c->sig[s] = sig;
    unsigned none = s >= S_SEQ && was && ((sig ^ was) & SIG_LY) ? L_PICK : 0u;
    int resliced = s < S_FX && was && ((sig ^ was) & SIG_N);   /* (if a key on Slice is kept: more or fewer slices) */
    if (s < S_FX && (pos || (c->pch[s] & PCH_HAS)))        /* (0x3f: no MIDI In, the pad's next turn takes it) */
        c->pch[s] = pos ? (uint8_t)((pch & 0x3f) | PCH_HAS | (pch & PCH_POS ? PCH_WAS : 0u)) : 0x3fu;
    for (unsigned i = 0, hi = c->hi; i < hi; i++) {        /* keys no slot says any more */
        uint32_t k = c->key[i];
        if (!k || KEY_S(k) != s)
            continue;
        unsigned j = 0;
        while (j < n && key_of(s, &e[j], pch) != k)
            j++;
        if (j == n) {
            c->key[i] = 0;
            if (!(c->info[i] & I_WAIT))
                c->gen++;                                  /* it played the knob: ccvis.c adds it again */
            for (j = 0; j < n; j++)                       /* its slot still there (a MIDI In changed, or None):
                                                              bound again, stock's source back */
                if (e[j].dest == KEY_D(k) && e[j].src == src_of(k))
                    rebind(s, &e[j]);
        }
    }
    for (unsigned j = 0; j < n; j++) {
        uint32_t k = key_of(s, &e[j], pch);
        if (!k)
            continue;                                      /* (Start / Length / Loop, its sample not in yet - a load
                                                              reads the samples after the slots: cca_frame) */
        unsigned i, hi = c->hi, f = CCA_K;
        for (i = 0; i < hi && c->key[i] != k; i++)
            if (!c->key[i] && f == CCA_K)
                f = i;
        if (i < hi) {                                      /* kept: its direction as the slot says now */
            c->info[i] = (uint8_t)((c->info[i] & ~I_NEG) | (e[j].amount < 0 ? I_NEG : 0u));
            if (resliced && e[j].dest == P_SLICE && follow(c, i, k, st, (was & SIG_N) >> SIG_NSH))
                resliced = 0;
            continue;
        }
        if (f == CCA_K && hi < CCA_K)
            f = hi;
        if (f == CCA_K)
            continue;                                      /* full: this slot plays as before */
        c->last[f] = (uint8_t)none;
        c->info[f] = (uint8_t)(I_WAIT | (e[j].amount < 0 ? I_NEG : 0u) |
                               (unsigned)(tgt_of(e[j].dest, kind_of(s)) - cca_tgts) << I_TGT);
        c->bseen[f] = c->bcnt[f];
        __asm__ volatile("" ::: "memory");
        c->key[f] = k;                                     /* the audio side finds it from here on */
        if (k & KEY_CTL)
            c->ctl = 1;
        if (f >= hi)
            c->hi = (uint8_t)(f + 1u);
        rebind(s, &e[j]);                                  /* its bind comes back as a count */
        for (unsigned q = j + 1u; q < n; q++)              /* the same CC on the same knob in another slot */
            if (key_of(s, &e[q], pch) == k)
                rebind(s, &e[q]);
    }
    while (c->hi && !c->key[c->hi - 1u])
        c->hi--;
}

/* the screens by their view's place in the GUI object (built there once, at boot), and what each shows of these knobs
   when stock tells it a cell changed (test_ccabs.py: a refresh forced after a message left out changes no pixel) */
#define V_PADS       0x00490u      /* the pad / sequence grid: names, colours, states */
#define V_REC        0x03010u      /* the recording screens */
#define V_WAVE       0x0f4d0u      /* a pad's Waveform screen */
#define V_PRESETS    0x17ae8u      /* the presets (its handler FUN_080c7024 takes no 0x66) */
#define V_SEQ        0x1b640u      /* a sequence's screen */
#define V_SONG       0x1fa58u
#define V_STEP       0x2a040u      /* the step screens; a pad's: Start, Length, Loop Start / End (0x8f..0x92) */
#define V_FXKNOBS    0x36910u      /* an FX cell's knobs */
#define FK_REF       0x367cu       /* (built for any cell: its cell, FUN_080ab900) */
#define V_SEQS       0x39f90u      /* the sequences' overview */
#define V_MIXER      0x3e258u      /* Level and Pan of every pad */
#define V_ROLL       0x45e40u      /* the piano roll */
#define V_KEYS       0x59008u
#define V_FXGRID     0x6bd40u      /* the sends */
#define V_KNOBS      0x732d8u      /* a pad's knob pages */
#define MX_PICKED    0x1e08u       /* the Mixer's picked pad (its cell), the knobs the encoders turn on it: no message but */
#define MX_LEVEL     0x2408u       /* the pick's (0x63) sets them (FUN_080b5c70) */
#define MX_PAN       0x26e8u
#define SQ_REF       0x12acu       /* a sequence's screen: its cell, its four corner knobs: set when it is built only */
#define SQ_KNOB0     0x728u        /* (FUN_080b72f4) */
#define SQ_KNOB_N    0x2e0u
#define TK_ID        0x14          /* such a knob: its setting's id, its kind (4, 5: a list) */
#define TK_KIND      0x31
#define KN_REF       0xd814u       /* its cell; its page's knobs: their count, the first one's id, a knob's size */
#define KN_COUNT     (0xd50u + 0x9868u)
#define KN_ID        (0xd50u + 0xe8u + 0x324u)
#define KN_SIZE      0x328u
#define KN_STORE     0x7d8u        /* its own copy of the pad's settings */
#define WV_REF       0x29cu        /* the Waveform screen's pad (stock's handler compares it), its own copy of the pad's */
#define WV_STORE     0x2370u       /* settings: read for Start .. Loop End and a shape's knobs (FUN_080a54a0, wtknob.c) */
#define WV_SEL       0x47e4u       /* its Slice knob: its own number (stock's screen never reads the setting back) ... */
#define WV_SLICES    0x2398u       /* ... among its copy of the pad's slices, their count at + 4 */
#define WV_FRAMES    0x2390u
#define WV_WAVE      0x38u         /* the picture of the wave: slice.c's focus() */
#define ANCHOR_END   (*(const volatile uint8_t *)0x2405ffa0u)   /* slice.c's */
#define P_START      0x08fu
#define P_LEVEL      0x004u
#define P_PAN        0x062u
#define P_FILTER     0x0c8u
#define MSG_CHANGED  0x66u
#define VIEWQ        (APP + 0x30)  /* the app's message ring for the views: 128 x 24 bytes, then its counts */
#define VQ_READ      (*(volatile uint32_t *)(VIEWQ + 0xc00))
#define VQ_WRITE     (*(volatile uint32_t *)(VIEWQ + 0xc04))
#define VQ_MSG(n)    (VIEWQ + ((n) & 127u) * 24u)
typedef void (*put_fn)(void *store, int param, int32_t v);
#define fw_put       ((put_fn)FN(0x08093ecc))        /* a store's setting written (nothing without the id) */
typedef void (*kvalue_fn)(uint8_t *knob, int32_t v);
typedef int (*klist_fn)(uint8_t *knob, int32_t i, int set);
#define fw_knob_value ((kvalue_fn)FN(0x080b0790))    /* a turned knob's value: its number, its text, where a turn goes on */
#define fw_knob_list  ((klist_fn)FN(0x080b08f4))     /* the same of a list's */
#define SH_NO        0
#define SH_YES       1
#define SH_ANY       2             /* a screen not listed: as before */
#define ONLY_NONE    0xffffu
#define ONLY_ASK     0x10000u

typedef void (*slice_get_fn)(const uint8_t *list, int idx, int32_t *out);
#define fw_slice_get ((slice_get_fn)FN(0x08093cb4))

/* the Waveform screen (w) of a Slicer pad whose Slice a CC moves to v: its knob's number and the wave's place, as a hand's
   turn there leaves them (stock's FUN_080a66dc, slice.c slice_selected: a slice off the screen is scrolled to); the
   message 0x66 that follows draws the rest */
static __attribute__((noinline)) void wave_slice(uint8_t *w, int32_t v)
{
    uint8_t *wave = w + WV_WAVE;
    int32_t n = *(const int32_t *)(w + WV_SLICES + 4), pos = *(const int32_t *)(w + WV_FRAMES);
    *(int32_t *)(w + WV_SEL) = v;
    if (v < 1 || v > n || *(const int32_t *)(wave + 0x178))    /* no slices; fingers on the wave */
        return;
    if (ANCHOR_END != 1)
        fw_slice_get(w + WV_SLICES, v - 1, &pos);
    else if (v < n)
        fw_slice_get(w + WV_SLICES, v, &pos);
    int x = (int)((float)(pos - *(const int32_t *)(wave + 0x244)) / *(const float *)(wave + 0x168)) + *(const int32_t *)(wave + 0x240);
    if (x >= 8 && x < *(const int32_t *)(wave + 0x0c) - 8)
        return;
    *(int32_t *)(wave + 0x244) = pos;
    wave[0x1e0] = 2;
    *(int32_t *)(wave + 0x180) = 300;
    wave[0x32] = 1;
}

/* a knob the encoders turn from its own number (FUN_080b0d54), no message sets it: v, as stock's builder FUN_080a7ee0
   ends (the next turn goes on from there) */
static __attribute__((noinline)) void turned(uint8_t *k, int32_t v)
{
    if ((unsigned)k[TK_KIND] - 4u < 2u)
        fw_knob_list(k, v, 1);
    else
        fw_knob_value(k, v);
}

/* has the screen shown something of knob dest of store s (cell ref)? *only: the one cell whose knobs it can show
   (ONLY_NONE: no cell's, ONLY_ASK: it hangs on the knob). A knob of its own that no message sets gets the value here */
static int shows(unsigned s, unsigned ref, unsigned dest, int32_t v, uint32_t *only)
{
    uint8_t *gui = GUI_PTR, *w = gui ? *(uint8_t *const *)(gui + GUI_VIEW) : 0;
    *only = ONLY_ASK;
    if (!w)
        return SH_ANY;
    switch ((uint32_t)(w - gui)) {
    case V_KNOBS:
        if ((*only = *(const uint16_t *)(w + KN_REF)) != ref)
            return SH_NO;
        for (const uint8_t *k = w + KN_ID, *e = k + (*(const uint32_t *)(w + KN_COUNT) & 63u) * KN_SIZE; k != e; k += KN_SIZE)
            if (*(const uint16_t *)k == dest)
                return SH_YES;
        fw_put(w + KN_STORE, (int)dest, v);                /* another page's knob: the view's copy kept up */
        return SH_NO;
    case V_WAVE:
        if ((*only = *(const uint16_t *)(w + WV_REF)) != ref)
            return SH_NO;
        if (dest == P_SLICE)
            wave_slice(w, v);
        else if (dest < P_START || dest == P_FILTER || dest == P_SLICESEQ) {
            fw_put(w + WV_STORE, (int)dest, v);
            return SH_NO;
        }
        return SH_YES;
    case V_PADS:
    case V_REC:
    case V_PRESETS:
    case V_SONG:
    case V_KEYS:
    case V_FXGRID:
    case MODV:
        *only = ONLY_NONE;
        return SH_NO;
    case V_FXKNOBS:
        return (*only = *(const uint16_t *)(w + FK_REF)) == ref;
    case V_MIXER:
        if (s >= S_FX || (dest != P_LEVEL && dest != P_PAN))
            return SH_NO;
        if (*(const uint16_t *)(w + MX_PICKED) == ref)
            turned(w + (dest == P_LEVEL ? MX_LEVEL : MX_PAN), v);
        return SH_YES;
    case V_STEP:
        return s >= S_FX || dest - P_START < 4u;
    case V_SEQ:
        if (s >= S_FX && *(const uint16_t *)(w + SQ_REF) == ref)
            for (uint8_t *k = w + SQ_KNOB0, *e = k + 4u * SQ_KNOB_N; k != e; k += SQ_KNOB_N)
                if (*(const uint32_t *)(k + TK_ID) == dest)
                    turned(k, v);
        return s >= S_FX;
    case V_SEQS:
    case V_ROLL:
        return s >= S_FX;
    default:
        return SH_ANY;
    }
}

/* stock's set path has just posted its message for cell ref (its last one, above count w0): made empty if the screen
   shown has nothing of the knob; else one for the same cell that still waits just before it is. The entry is changed
   where it is (the GUI task is the ring's only reader; the disk task may add to it meanwhile). A message of another
   kind waiting before it (a screen about to open): left as stock posted it */
static __attribute__((noinline)) void hush(struct cca *c, unsigned s, unsigned ref, unsigned dest, int32_t v, uint32_t w0)
{
    uint32_t w1 = VQ_WRITE, i = w1, r = VQ_READ, only;
    uint8_t *m;
    do {
        if (i-- == w0)
            return;
        m = VQ_MSG(i);
    } while (*(uint16_t *)m != MSG_CHANGED || *(uint16_t *)(m + 8) != ref);
    int show = shows(s, ref, dest, v, &only);
    if (show == SH_ANY)
        return;
    c->only = (uint16_t)only;
    c->vq = only != ONLY_ASK && i + 1u == w1 ? w1 : ~0u;   /* (kept too when this one is left: same screen, same cell) */
    while (i != r) {
        uint8_t *p = VQ_MSG(--i);
        unsigned id = *(uint16_t *)p;
        if (id == MSG_CHANGED) {
            if (show && *(uint16_t *)(p + 8) == ref) {
                *(volatile uint16_t *)p = 0;
                return;
            }
        } else if (id) {
            c->vq = ~0u;
            return;
        }
    }
    if (!show)
        *(volatile uint16_t *)m = 0;
}

static void set_knob(struct cca *c, unsigned s, unsigned dest, int32_t v)
{
    struct ref r = {REF_TAG, (uint16_t)ref_of(s), 0};
    uint32_t w0 = VQ_WRITE;
    fw_set_param(APP, &r, (int)dest, v, 0);
    if (VQ_WRITE == w0 + 1u && c->vq == w0 && c->only != r.id) {   /* its one message, the last one's screen */
        *(volatile uint16_t *)VQ_MSG(w0) = 0;
        c->vq = w0 + 1u;
    } else
        hush(c, s, r.id, dest, v, w0);
}

/* Main+'s and Reverse: knob dest of pad s by CC u, its slot's Amount amt (1000 = 100 %). Its row t: a list's own, or Res's */
static __attribute__((noinline)) void moved_own(struct cca *c, unsigned s, unsigned dest, const struct tgt *t, unsigned u, int32_t amt)
{
    static const struct tgt time = {0x184, K_PAD, 0, 0, TIME_TOP}, grain = {P_TXSIZE, K_PAD, 0, TX_SIZE_MIN, TX_SIZE_MAX};
                                                           /* (none in cca_tgts: no other knob's search is longer) */
    unsigned neg = amt < 0, cc = neg ? 127u - u : u, size = neg ? 0u - (unsigned)amt : (unsigned)amt;
    if (dest == time.id)
        t = &time;
    if (dest == grain.id)
        t = &grain;
    uint8_t *st = (uint8_t *)(APP + APP_PADS + (s >> 2) * 0xf0u + (s & 3u) * 0x30u);
    if (dest == P_REVERSE && set_at(st, P_MODE, AT_MODE) == MODE_CLIP)
        dest = P_CREV;
    int32_t v = (t->semis & (R_LIST | R_ONOFF)) == (R_LIST | R_ONOFF) ? (!cc ? 0 : 1 + (int32_t)(cc * (uint32_t)t->hi >> 7))
              : t->semis & R_LIST ? (int32_t)(cc * (uint32_t)(t->hi + 1) >> 7)
              : t->semis & R_ONOFF ? (!cc ? 0 : t->hi > 1 && cc * size >= 64000u ? 2 : 1) : map(t, u, neg, 0);
    pf_ensure(st, dest);
    set_knob(c, s, dest, v);
    pf_now(s);                                             /* the pad's settings to the audio side in this frame */
}

/* a word-aligned address in SDRAM or the AXI SRAM (where stock keeps the MIDI object and its CC tables) */
static int in_ram(uint32_t a)
{
    return !(a & 3u) && (a - 0xc0000000u < 0x04000000u - 0x400u || a - 0x24000000u < 0x80000u - 0x400u);
}

static int store_of_ref(unsigned ref)
{
    unsigned layer = ref >> 8, row = (ref >> 4) & 0xfu, col = ref & 0xfu;
    return store_of_cell(layer << 16 | row << 8 | col);
}

/* key i (k) about to move its knob: its slot still says so (no frame looks at the stores while nothing is bound: a slot
   taken off outside the MOD page - a paste, a Clear - is found here, at its CC's next move), its direction as the slot
   says now, its Amount the answer. Gone, 0: the key goes (its slot, if any, bound again: stock's source back) */
static inline __attribute__((always_inline)) int still(struct cca *c, unsigned i, uint32_t k, int need)
{
    unsigned s = KEY_S(k);
    const uint8_t *st = store_of(c, s);
    const struct mslot *e = st ? *(const struct mslot *const *)(st + ST_MODS) : 0;
    unsigned n = e ? *(const uint16_t *)(st + ST_MODS + 4) : 0u;
    uint32_t want = (uint32_t)KEY_D(k) << 16 | src_of(k);  /* (the slot's src and dest, one word) */
    int ok = 1;                                            /* key_of's answer is still k: a CC on a knob every pad has: dest
                                                              and source say it */
    if (need)
        ok = need == PCH_SLICER ? set_at(st, P_MODE, AT_MODE) == MODE_SLICER
                                : pos_ok(st) || (need == PCH_REV && set_at(st, P_MODE, AT_MODE) == MODE_CLIP);
    if (k & KEY_CTL)
        ok = ok && (unsigned)(set_at(st, P_MIDICH, AT_MIDICH) & 0xff) - 1u == KEY_CH(k);
    if (ok && n <= MAXSLOTS)
        for (const uint32_t *q = (const uint32_t *)(const void *)e, *z = q + 3u * n; q != z; q += 3)
            if (q[1] == want && q[0]) {
                c->info[i] = (uint8_t)((c->info[i] & ~I_NEG) | ((int32_t)q[0] < 0 ? I_NEG : 0u));
                return (int32_t)q[0];
            }
    c->sig[s] &= ~1u;                                      /* (no signature is even; its slices' count kept) */
    c->unk = 1;                                            /* its store read again next frame (the key goes there) */
    return 0;
}

static void look(struct cca *c, const uint8_t *midi, unsigned i, uint32_t k, unsigned bnd);

/* key i (k) bound again since last looked at, or its CC another value than last seen (code: 0x80 | the value, 0 none): a
   new bind makes the key live and the knob takes the controller's value; a move (the first value the controller sends
   included, 0 too) sets the knob (GUI task) */
static __attribute__((noinline)) void moved(struct cca *c, const uint8_t *midi, unsigned i, uint32_t k, unsigned code)
{
    unsigned u = code & 0x7fu;
    uint8_t b = c->bcnt[i], was = c->last[i];
    if (b == c->bseen[i] && (c->info[i] & I_WAIT))
        return;
    c->last[i] = (uint8_t)code;
    if (b != c->bseen[i]) {
        c->bseen[i] = b;
        if (c->info[i] & I_WAIT)
            c->gen++;                                      /* from now on its engine entry reads 0 */
        c->info[i] &= (uint8_t)~I_WAIT;
        if (!code || was == L_PICK)
            return;                                        /* (the controller never sent it, a layer picked: the knob stays) */
    }
    const struct tgt *t = &cca_tgts[c->info[i] >> I_TGT];
    int need = needs(t), amt = still(c, i, k, need);
    if (!amt)
        return;                                            /* (its sample gone, another mode: the key goes, the slot is
                                                              bound again: it adds as before) */
    unsigned s = KEY_S(k);
    if (s == S_MAC) {                                      /* a macro: eased from here on by macro.c */
        mac_set((unsigned)mac_index(KEY_D(k)), map(t, u, c->info[i] & I_NEG, 0));
        return;
    }
    if (KEY_D(k) != t->id || t->semis & (R_LIST | R_ONOFF)) {   /* (under Res's row: tgt_of) */
        moved_own(c, s, KEY_D(k), t, u, amt);
        return;
    }
    int32_t v = map(t, u, c->info[i] & I_NEG, t->semis & R_TOP ? top_of(s, t) : 0);
    unsigned d2 = t->id == P_LOOPSTART ? P_LOOPEND : t->id == P_LOOPEND ? P_LOOPSTART : 0u;
    if (d2) {                                              /* the loop's two points never cross: one stops at the other,
                                                              as on the Waveform screen */
        const uint8_t *st = store_of(c, s);
        int32_t o = set_at(st, d2, AT_LOOPSTART + d2 - P_LOOPSTART), up = d2 == P_LOOPSTART;
        if (up ? v < o : v > o) {                          /* the other's own CC first (both moved in one frame, a load:
                                                              each lands where its controller says, whichever slot comes
                                                              first; this key's last is set: it is not looked at again) */
            for (unsigned j = 0; j < c->hi; j++)
                if (KEY_S(c->key[j]) == s && KEY_D(c->key[j]) == d2)
                    look(c, midi, j, c->key[j], 1);
            o = set_at(st, d2, AT_LOOPSTART + d2 - P_LOOPSTART);
            v = up ? (v < o ? o : v) : v > o ? o : v;
        }
    }
    set_knob(c, s, t->id, v);
}

/* the CC of key k (or of a slot's source: the same places) as last sent: 0x80 | its value, 0: never */
static inline __attribute__((always_inline)) unsigned code_of(const uint8_t *midi, uint32_t k)
{
    /* the -1..1 copy, 2 x cc x 128 / 16383 - 1: 0.0 until the controller first sends this CC (stock's constructor
       FUN_0804f578 zeroes every entry @0x0804f6a0..0x0804f6aa; a sent value is never 0.0: -1 at 0, 6.1e-5 at 64),
       and every cc 0..127 taken back exactly (test_ccabs.py) */
    uint32_t bits = *(const volatile uint32_t *)(*(const uint32_t *)(midi + 0x2f4u + ((k >> 5) & 0x3cu)) +
                                                 8u * KEY_CC(k) + 4u);
    unsigned code = 0;
    if (bits) {                                            /* (+0.0: never sent; -0.0 never written) */
        union {
            uint32_t u;
            float f;
        } x = {bits};
        code = 0x80u | ((unsigned)(int)((x.f + 1.0f) * 63.99609375f + 0.5f) & 0x7fu);   /* (0..127 by the writer) */
    }
    return code;
}

int cca_seq_at(unsigned dest, unsigned src, int32_t amount, int eu)
{
    const struct tgt *t = amount && (src & 0x8000u) && (src & 0x7fu) < 120u && cca_running() ? tgt_of(dest, K_SEQ) : 0;
    unsigned code = t && CCA->hi < CCA_K - 8u ? code_of(MIDI_OBJ, src) : 0u;   /* (a full table: it adds, as before) */
    return code ? (int)map(t, code & 0x7fu, amount < 0, eu ? EU_TOP : t->hi) : -1;
}

void cca_seq_new(unsigned q)
{
    if (q > 15u || !cca_running())
        return;
    read_store(CCA, S_SEQ + q);
    CCA->unk = 1;                                          /* (every store at the next frame, as after any bind) */
}

/* key i (k): its CC against the value last seen (a load, a convert, two compares), its binds if there was one (bnd) */
static inline __attribute__((always_inline)) void look1(struct cca *c, const uint8_t *midi, unsigned i, uint32_t k,
                                                        unsigned bnd)
{
    unsigned code = code_of(midi, k);
    if (c->last[i] != code || (bnd && c->bcnt[i] != c->bseen[i]))
        moved(c, midi, i, k, code);
}

static __attribute__((noinline)) void look(struct cca *c, const uint8_t *midi, unsigned i, uint32_t k, unsigned bnd)
{
    look1(c, midi, i, k, bnd);
}

/* the keys' CCs against the values last seen (each frame: a load, a convert, two compares a key) */
static inline __attribute__((always_inline)) void watch(struct cca *c, const uint8_t *midi)
{
    if (!c->hi)
        return;
    unsigned bnd = c->bnd;
    if (bnd)
        c->bnd = 0;                                        /* (before the counts are read: a bind meanwhile sets it again) */
    for (unsigned i = 0, hi = c->hi; i < hi; i++) {
        uint32_t k = c->key[i];
        if (k)
            look1(c, midi, i, k, bnd);
    }
}

static void frame(struct cca *c, const uint8_t *midi);

/* the keys moved down into the holes keys taken off left (each frame looks at every entry below hi): a live key only (a
   key that waits for its first bind keeps its place: its count must come back to it); the per-key bytes first, then the
   key, then the old entry off - the audio task finds it at one place or the other (a bind counted at the old place
   meanwhile is lost: a live key's entry is 0 either way). A bind not acted on yet (a load binds a kept key in the frame
   other keys go) moves with it: its knob still takes the controller's value */
static void compact(struct cca *c)
{
    unsigned lo = 0, hi = c->hi;
    for (;;) {
        while (lo < hi && c->key[lo])
            lo++;
        while (hi > lo && !c->key[hi - 1u])
            hi--;
        if (lo + 1u >= hi || (c->info[hi - 1u] & I_WAIT))
            break;
        unsigned j = hi - 1u;
        c->last[lo] = c->last[j];
        c->info[lo] = c->info[j];
        c->bseen[lo] = c->bseen[j];
        c->bcnt[lo] = c->bcnt[j];
        __asm__ volatile("" ::: "memory");
        c->key[lo] = c->key[j];
        __asm__ volatile("" ::: "memory");
        c->key[j] = 0;
        hi = j;
    }
    while (c->hi && !c->key[c->hi - 1u])
        c->hi--;
}

/* the MIDI object's vtable not (yet) the copy: stock's -> the copy made; anything else: left alone */
static __attribute__((noinline)) void begin(uint8_t *midi)
{
    if (in_ram((uint32_t)midi) && *(const uint32_t *)midi == MIDI_VT) {
        install(midi);
        frame(CCA, midi);
        watch(CCA, midi);
    }
}

/* the stores read again: every one after a bind of a slot that is no key yet (a load, an edit), else a store that holds
   keys every 8th frame (a slot removed outside the MOD page); the MOD page's cell every frame while it is up */
static __attribute__((noinline)) void frame(struct cca *c, const uint8_t *midi)
{
    if (c->unk) {
        unsigned a = c->unk == 1 ? 30u : c->again & A_COUNT;   /* (a bind's: once more, later) */
        c->unk = 0;
        __asm__ volatile("" ::: "memory");
        for (unsigned q = 0; q < NSTORES; q++)
            if (kind_of(q))                                /* (four of the FX rows: none of these knobs) */
                read_store(c, q);
        for (unsigned q = 0; q < 64u; q++) {               /* a CC slot on a sequence, its layer active or not */
            const uint8_t *st = layer0_of(q & 15u) + (q >> 4) * 0x2cu;
            const struct mslot *e = *(const struct mslot *const *)(st + ST_MODS);
            for (unsigned i = 0, n = *(const uint16_t *)(st + ST_MODS + 4); e && i < n && i < MAXSLOTS; i++)
                if (e[i].src & 0x8000u)
                    a |= A_LAYERS;
        }
        c->again = (uint8_t)a;
        compact(c);
    }
    if (APP[APP_SCREEN] == SCR_MOD) {                      /* an edit there counts at once */
        uint8_t *gui = GUI_PTR;
        if (gui && *(uint8_t *const *)(gui + GUI_VIEW) == gui + MODV) {
            int m = store_of_ref(*(const uint16_t *)(gui + MODV + MODV_REF));
            if (m >= 0 && kind_of((unsigned)m))
                read_store(c, (unsigned)m);
        }
    }
    (void)midi;
}

/* the MIDI In setting's entry in a pad's settings (n entries at e); n: none */
static __attribute__((noinline)) unsigned midich_at(const uint8_t *e, unsigned n)
{
    unsigned i = 0;
    while (i < n && *(const uint16_t *)(e + 8u * i) != P_MIDICH)
        i++;
    return i < 0x100u ? i : n;
}

/* once a GUI frame (wavetable_b2.c wt_poll_b2). No key and no bind to look at (no CC slot on these knobs since the last read:
   one comes with its bind, unk): a few compares. The block is read only once the MIDI object points at the copy in it
   (then it is written: no word read unwritten, whatever its ECC held at power-on). */
void cca_frame(void)
{
    uint8_t *midi = MIDI_OBJ;
    struct cca *c = CCA;
    if ((uint32_t)midi - 0xc0000000u < 0x04000000u - 0x400u && !((uint32_t)midi & 3u) &&
        *(const uint32_t *)midi == (uint32_t)&c->vt[2]) {
        static const uint16_t at[16] = {0x000, 0x030, 0x060, 0x090, 0x0f0, 0x120, 0x150, 0x180,
                                        0x1e0, 0x210, 0x240, 0x270, 0x2d0, 0x300, 0x330, 0x360};
        unsigned q = c->tick++ & 15u;                      /* pad q's MIDI In (store q: row q >> 2, column q & 3) */
        const uint8_t *st = APP + APP_PADS + at[q];
        const uint8_t *e = *(const uint8_t *const *)(st + ST_ENTS);
        unsigned n = *(const uint16_t *)(st + ST_ENTS + 6), i = c->pidx;
        if (e && (i < n && *(const uint16_t *)(e + 8u * i) == P_MIDICH ? 1 : (c->pidx = (uint8_t)(i = midich_at(e, n))) < n)) {
            uint8_t ch = (uint8_t)*(const uint32_t *)(e + 8u * i + 4u);
            if (ch != c->pch[q]) {
                if (c->pch[q] & PCH_HAS) {                 /* a slot on Start / Length / Loop: the pad's sample, its mode;
                                                              on Slice / Slice Seq: its slices */
                    if (pos_pad(st) ? c->pch[q] != (ch | PCH_HAS | PCH_WAS)
                                    : c->pch[q] != (ch | PCH_HAS) ||
                                          ((c->sig[q] >> SIG_NSH ^ *(const uint32_t *)(st + REC_SLICES)) & (SIG_N >> SIG_NSH)))
                        read_store(c, q);
                } else {
                    c->pch[q] = ch;                        /* another MIDI In: its MIDI Vol / Pan keys follow */
                    c->sig[q] = 0;
                    c->unk = 1;
                }
            }
        }
        unsigned a = c->again;
        if (a) {
            if (a & A_LAYERS) {                            /* sequence q's active layer */
                e = *(const uint8_t *const *)(layer0_of(q) + ST_ENTS);
                i = 8u * c->lidx[q];
                if (e && *(const uint16_t *)(e + i) == P_SEQLAYER &&
                    (*(const uint32_t *)(e + i + 4u) ^ c->sig[S_SEQ + q] >> SIG_NSH) & 3u)
                    read_store(c, S_SEQ + q);
            }
            a &= ~A_SENT;
            if ((a & A_COUNT) && !(--a & A_COUNT) && !c->unk)
                c->unk = 2;
            c->again = (uint8_t)a;
        }
        if (c->unk || APP[APP_SCREEN] == SCR_MOD)
            frame(c, midi);                                /* a store to read */
        watch(c, midi);
        return;
    }
    begin(midi);
}

/* stepmod.c sm_mode_b2: sequence q (row x 4 + column) goes to the engine (FUN_080985a0; GUI task). (0,0) and (3,3) both
   since the last frame: a project loaded, or New (FUN_0809cb4c sends the 16 in one go; a Mode, a paste, UNDO, an edit: one
   of them). Its sequences' slots have had no bind: every store read at the next frame, and the CCs of the keys that stay
   count as just moved */
void cca_seq(unsigned q)
{
    struct cca *c = CCA;
    uint8_t *j;
    if ((q && q != 15u) || !cca_running())
        return;
    if (!q)
        c->again |= A_SENT;
    else if (c->again & A_SENT) {
        c->again = (c->again & A_LAYERS) | 1u;
        if ((j = j3_block_b2()))
            mac_jump(j);                                   /* its macros' values at once */
        for (unsigned i = 0; i < c->hi; i++)
            if (KEY_S(c->key[i]) >= S_SEQ)
                c->last[i] = 0;
        for (unsigned i = S_SEQ; i < NSTORES; i++)         /* (another layer than before is a load's, not one picked) */
            c->sig[i] = 0;
    }
}

/* ccvis.c: a slot this moves the knob for (a live key: bound since it became one); GUI task */
int cca_moves(const uint8_t *store, unsigned dest, unsigned src)
{
    uint32_t cm = ~0u;
    uint32_t ctl = 0;
    if ((src | 1u) == SRC_PAN) {
        cm = ~KEY_CHMASK;                                  /* MIDI Vol / Pan: the pad's own channel, whichever */
        ctl = KEY_CTL;
        src = src == SRC_VOL ? CC_VOL : CC_PAN;
    } else if (!(src & 0x8000u) || (src & 0x7fu) > 119u)
        return 0;                                          /* not a source this could move a knob for */
    if (dest > 0x1ffu)
        return 0;
    struct cca *c = CCA;
    unsigned hi = cca_keys();
    if (!hi)
        return 0;
    uint32_t a = (uint32_t)store - (uint32_t)(APP + APP_PADS);
    int s = -1;
    if (a < 4u * 0xf0u) {
        unsigned r = a / 0xf0u, o = a - r * 0xf0u;
        if (o < 4u * 0x30u && !(o % 0x30u))
            s = (int)(r * 4u + o / 0x30u);
    } else if ((a = (uint32_t)store - (uint32_t)(APP + APP_FX)) < 5u * 0x18u) {
        if (!(a % 0x18u))
            s = (int)(S_FX + a / 0x18u);
    } else if ((a = (uint32_t)store - (uint32_t)(APP + APP_SEQS)) < 4u * 0x370u) {
        unsigned r = a / 0x370u, col = a % 0x370u / 0xb0u;
        if (col < 4u && store_of(c, S_SEQ + r * 4u + col) == store)
            s = (int)(S_SEQ + r * 4u + col);
    }
    if (s < 0)
        return 0;
    uint32_t k = (ctl | KEY((unsigned)s, dest, (src >> 7) & 0xfu, src & 0x7fu)) & cm;
    for (unsigned i = 0; i < hi; i++)
        if ((c->key[i] & cm) == k)
            return !(c->info[i] & I_WAIT);
    return 0;
}

/* seqsrc.c, a pad's slot setup (audio task; cmd: the app's message 0x3a, its cell at + 8, its target at + 0xc, its source
   at + 0x14): 1 = a MIDI Vol / MIDI Pan slot this moves the knob for - the setup binds no source there (the bind
   counted: its knob takes the controller from now on); 0 = as before (not a key yet: every store read next frame) */
int cca_ctl(const uint8_t *cmd)
{
    unsigned src = *(const uint16_t *)(cmd + 0x14);
    if ((src | 1u) != SRC_PAN || !cca_running())
        return 0;
    struct cca *c = CCA;
    int s = store_of_cell(*(const uint32_t *)(cmd + 8));
    unsigned dest = *(const uint32_t *)(cmd + 0xc) & 0xffffu;
    if (s < 0 || s >= (int)S_FX || dest > 0x1ffu)
        return 0;
    uint32_t k = KEY_CTL | KEY((unsigned)s, dest, 0u, src == SRC_VOL ? CC_VOL : CC_PAN);
    for (unsigned i = 0, hi = c->hi; i < hi; i++)
        if ((c->key[i] & ~KEY_CHMASK) == k) {
            c->bcnt[i]++;
            c->bnd = 1;
            c->sig[s] &= ~1u;                              /* its store looked at again next frame (a paste may have */
            c->unk = 1;                                    /* brought another MIDI In: the key follows it) */
            return 1;
        }
    if (tgt_of(dest, K_PAD))
        c->unk = 1;
    return 0;
}
