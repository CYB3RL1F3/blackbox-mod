/*
 * Rename's hooks in bank 1 (the names themselves are in bank 2: rename.c). Original 1010music Blackbox, firmware 3.1.9.
 *
 * Each hook the image is patched to (patches/padcolour.py: the keyboard's and the pad view's notifies, the pad header,
 * the Pads screen's cell name and every other screen's pad name (NAME_SITES, and the Waveform screen's header copies:
 * WAVE_SITES), the two status bar titles, the Sequence Grid's step-dot overlay; and pianofold.c's notify, for the EDIT
 * menu's Rename id; and the empty pad screen's notify / message handler and the four "no file" tests that open it,
 * emptypad.c) goes, with bank 2 live, to its body in bank 2, and otherwise to the stock function it replaced - with
 * every argument register, the stack (seq_title_roll's fifth argument is on it) and lr exactly as the caller left
 * them, so a unit without its bank 2 runs stock's own call: JOEBOX 2's behaviour (JOEBOX 2
 * hooked none of the seven, and its pf_view_msg gives stock's handler every id that is not its own). Only r12 and the
 * flags differ, which a call may clobber (AAPCS). One shared dispatcher, so each hook costs 6 bytes and its pair 8.
 * THE SAME DISPATCHER serves wavetable.c's four hooks (after wave_name): voice start's sample lookup, the GUI frame's
 * table poll, the pad editing view's draw and the disk task's file command step, whose bodies are in bank 2
 * (wavetable_b2.c). They were C hooks in bank 1 that asked b2_live() and called stock's function without it; as stubs
 * here they cost bank 1 14 bytes each instead (cave.ld.in: what the SD installer verifies), and run the same way.
 * wt_poll's stock half is stock's "return 0" (0x080708f4): without bank 2 the poll did nothing.
 * And fxsend.c's two (14 bytes each): the FX button's three page steps, and the pads' four FX-send mixes (the audio
 * task: b2_live and this dispatcher touch no VFP register, so the send's gain in s0 reaches stock's mix as it was).
 * And eqx.c's one (14 bytes): the project loader's FX cells, whose EQ record carries points 5-60 (without bank 2:
 * stock's reader alone, which never asks for those elements).
 * And fx34.c's two (14 bytes each): stock's "bus += bus" where a pad's mix goes into its output bus (meter.c's thunk)
 * and where the delay / reverb returns go into Out 1 (fxout.c fxret_mix), which feeds FX3 / FX4 and adds their wet;
 * and the loader's "type and defaults" of a cell, after which FX cell rows 3 / 4 get FX3's / FX4's settings. The
 * audio-side one passes r2 / r3 on untouched (fx34_mix_b2's tag and the bus table) and touches no VFP register.
 * And seqsrc.c's three (14 bytes each, audio task): the slot setups of Sample / Multi pads (envmod.c's calls of
 * FUN_08056810), of Clip / Slicer pads (envmod.c's call of FUN_08067018) and of the delay / reverb (bl @0x0805218c),
 * where a SEQ slot gets its state; without bank 2 stock's own setup (which drops a SEQ code: the slot does nothing).
 * And seqpage.c's two (14 bytes each): a modulation source's name in preset.xml (savexml.c) and the loader's name to
 * code, which add the SEQ source's "seq<N>g<G>" (without bank 2: stock's names alone, as before).
 */
    .syntax unified
    .thumb
    .text

/* r12 = the hook's pair {stock, bank 2}. Pushes six words (sp stays 8-aligned for b2_live) and takes them all back.
   Global for the hooks kept in their own files (hicut_thunk.S: their pairs stay out of rn_pairs' numbered list). */
    .global rn_hook
    .thumb_func
    .type rn_hook, %function
rn_hook:
    push    {r0-r3, r12, lr}
    bl      b2_live
    ldr     r2, [sp, #16]
    cbz     r0, .Lstock
    adds    r2, #4
.Lstock:
    ldr     r3, [r2]
    str     r3, [sp, #16]
    pop     {r0-r3, r12, lr}
    bx      r12

    .macro HOOK name
    .global \name
    .thumb_func
    .type \name, %function
\name:
    adr.w   r12, .L\name
    b       rn_hook
    .endm

    HOOK rn_kb_notify
    HOOK pn_header
    HOOK pn_notify
    HOOK pad_info
    HOOK seq_title
    HOOK seq_title_roll
    HOOK seqov_draw
    HOOK rn_edit
    HOOK rec_notify
    HOOK rec_msg
    HOOK pad_empty
    HOOK wave_name
    HOOK wt_find
    HOOK wt_poll
    HOOK padview_draw
    HOOK file_cmd
    HOOK fx_order
    HOOK fx_send
    HOOK eqx_cell
    HOOK fx34_mix
    HOOK fx34_type
    HOOK seq_setup
    HOOK seq_setup_b
    HOOK seq_fx
    HOOK sx_src_name
    HOOK sx_src_code
    HOOK dfill
    HOOK usbh_step
    HOOK usbh_wait
    HOOK step_set
    HOOK mix_msg

    .balign 4
    .global rn_pairs             /* (for test_rename.py) */
rn_pairs:
.Lrn_kb_notify:   .word 0x080c4305, rn_kb_notify_b2     /* the naming keyboard's notify (vtable word 0x080f1814) */
.Lpn_header:      .word 0x080a3ded, pn_header_b2        /* the label setter (bl @0x080b89fe: the pad view's header) */
.Lpn_notify:      .word 0x080b9405, pn_notify_b2        /* the pad editing view's notify (vtable word 0x080f12b4) */
.Lpad_info:       .word 0x0809ad75, pad_info_b2         /* the cell info (bl @0x080b3f3e: the Pads screen; and
                                                           padcolour.py NAME_SITES: FX grid, Mixer, pad headers) */
.Lseq_title:      .word 0x080c89f5, seq_title_b2        /* snprintf (bl @0x0809c0da: "Seq %d") */
.Lseq_title_roll: .word 0x080c89f5, seq_title_roll_b2   /* snprintf (bl @0x0809c0ca: "Seq %d: %c") */
.Lseqov_draw:     .word 0x080c18f3, seqov_draw_b2       /* the step-dot overlay's draw (vtable word 0x080f169c) */
.Lrn_edit:        .word 0x080c0a41, rn_edit_b2          /* the roll view's notify (pianofold.c: the Rename id) */
.Lrec_notify:     .word 0x080beeb9, rec_notify_b2       /* the Record view's notify (vtable word 0x080f1588: emptypad.c) */
.Lrec_msg:        .word 0x080bf175, rec_msg_b2          /* ... and its message handler (vtable word 0x080f158c) */
.Lpad_empty:      .word 0x08046071, pad_empty_b2        /* "no file" (bl @0x0809f320, @0x0809fa0c, @0x080a3006, @0x080a316c) */
.Lwave_name:      .word 0x080c8b87, wave_name_b2        /* strncpy (padcolour.py WAVE_SITES: the Waveform header's labels) */
.Lwt_find:        .word 0x08055055, wt_find_b2          /* the pad's sample (bl @0x080588ca: voice start) */
.Lwt_poll:        .word 0x080708f5, wt_poll_b2          /* stock's "return 0" (theme.c, once a GUI frame) */
.Lpadview_draw:   .word 0x080aeaf9, padview_draw_b2     /* a view's draw, its children (vtable word 0x080f1288) */
.Lfile_cmd:       .word 0x08092f5d, file_cmd_b2         /* the file command step (wavetable.c file_step, after the
                                                           card loader) */
.Lfx_order:       .word 0x0809eaed, fx_order_b2         /* set_screen (bl @0x080a32b2 / be / ca: the FX button's pages;
                                                           fxsend.c) */
.Lfx_send:        .word 0x0804db4d, fx_send_b2          /* a pad's mix into an FX bus (bl @0x0805aa2a / 0x0805aa42 /
                                                           0x08068bb0 / 0x08068c04: the FX 1 / FX 2 sends; fxsend.c) */
.Leqx_cell:       .word 0x08095afd, eqx_cell_b2         /* the loader's FX cell <modsource> reader (bl @0x08096f76):
                                                           then the EQ record's points 5-60 (eqx.c); and the pad
                                                           cells' (bl @0x08096e7c): a Slicer's slice Directions */
.Lfx34_mix:       .word 0x0804da6d, fx34_mix_b2         /* bus += bus (meter.c meter_add: a pad's mix into its output
                                                           bus; fxout.c fxret_mix: the returns into Out 1) */
.Lfx34_type:      .word 0x08093f21, fx34_type_b2        /* a cell's type + defaults (bl @0x08095986, the loader): then
                                                           FX3 / FX4's defaults in rows 3 / 4 (fx34.c) */
.Lseq_setup:      .word 0x08056811, seqsrc_setup_b2     /* a Sample / Multi pad's slot setup (envmod.c env_mod_setup) */
.Lseq_setup_b:    .word 0x08067019, seqsrc_setup_b_b2   /* a Clip / Slicer pad's (envmod.c env_mod_setup_b) */
.Lseq_fx:         .word 0x080519e1, seqsrc_fx_b2        /* the engine's FX cell slot setup (bl @0x0805218c: delay,
                                                           reverb) */
.Lsx_src_name:    .word 0x0808e3d1, sx_src_name_b2      /* a modulation source's xml name (savexml.c modsources):
                                                           SEQ as "seq<N>g<G>" (seqpage.c) */
.Lsx_src_code:    .word 0x0808e3f5, sx_src_code_b2      /* ... and back (bl @0x08095b9a / 0x0809632c, the loader's
                                                           <modsource> readers) */
.Ldfill:          .word 0x08041c69, dfill_b2            /* a rect fill's DMA2D set-up (bl @0x0808f95e, FUN_0808f920 on
                                                           an orientation 1 surface): small L8 rects on the CPU (dfill.c) */
.Lusbh_step:      .word 0x0808953f, usbh_step_b2        /* USBH_Process (bl @0x08089b78, the USB host's thread) */
.Lusbh_wait:      .word 0x08077959, usbh_wait_b2        /* HAL_Delay, that thread's four waits (usbsleep.c) */
.Lstep_set:       .word 0x08098729, step_set_b2         /* a sequence's Step Mode changes (bl @0x080a02aa): then what UNDO's
                                                           copy, its scratch, is worth (seqfile.c) */
.Lmix_msg:        .word 0x080b5c71, mix_msg_b2          /* the Mixer view's message handler (vtable word 0x080f0f44): on Mute and
                                                           Solo the knobs can turn the macros (macro.c) */
