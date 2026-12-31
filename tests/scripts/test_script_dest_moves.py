"""SCRIPT on the settings, what moves (2.13; src/seqs/seqsrc.c, fxsend.c): the whole firmware (scrdestrig.py), noise at
power-on.
  together   three slots on one setting: three scripts, three MOD SEQs, two of one and one of the other are the same
  loaded     slots that come with a project, not from the MOD page: as with MOD SEQs there
  octaves    a script at -4 on Pitch, Amount 100 %: 48 semitones down on every kind of pad, played; at -5 as at -4
  sends      a smooth curve comes as it is; a jump, a script that ends: in 10 ms, never at once
  followers  the pads and the FX that the slots make a script run for, and none once they are gone
  times      a sequence's steps, by a script and by a real MOD SEQ: the blocks in which each is first heard
  needles    the knobs' pictures with a script, frame by frame, as with a MOD SEQ
  without    no BBEXTRA.BIN: a slot on a script moves nothing
    test_script_dest_moves.py [scene ..]"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import numpy as np

import revrig
import seqrig
from scrdestrig import (ALL, APP, DELAY, EQ, FX_CELL, KINDS, MOD_SEQ, NO_FILE, NOTE, REVERB, SOURCE, STEPS, Dest,
                        Glass, fxcell, par, run_scenes, scene, unit)

AMOUNTS = (400, -300, 250)
THREE = ((STEPS, 8), (STEPS[::-1], 2), (STEPS[4:], 13))     # (the second's next step comes within a send's 10 ms)
TONE = 3000.0


# ---- three slots
def three(kind, setting, codes):
    for slot, (code, amount) in enumerate(zip(codes, AMOUNTS)):
        u.put(0, setting, code, amount, slot)
    u.steps(6)
    if kind == "Clip":
        u.play()
    u.key(0, KINDS[kind][3])
    return [u.blocks(6) for _ in range(8)]


def three_of(kind, settings):
    u.tables = THREE
    u.load(u.one_pad(kind))
    u.count_blocks()
    scripts, sequences = [SOURCE, SOURCE + 1, SOURCE + 2], [MOD_SEQ | 1, MOD_SEQ | 2, MOD_SEQ | 3]
    mixed = [(scripts[0], sequences[1], scripts[2]), (sequences[0], scripts[1], sequences[2])]
    ways = [sequences, scripts, *mixed, [sequences[0], 0, 0]]
    got = par(three, [(kind, setting, way) for setting in settings for way in ways], 1)
    plays = [got[i * len(ways):(i + 1) * len(ways)] for i in range(len(settings))]
    return [setting for setting, (want, *same, alone) in zip(settings, plays)
            if any(play != want for play in same) or alone == want]


@scene
def together():
    jobs = [("Sample", ("pitch", "panpos", "pfcutoff", "fx3send")), ("Clip", ("pitch", "clipscat"))]
    bad = par(three_of, jobs)
    return [("three slots on Pitch, Pan, Main+'s Cutoff, a send, a Clip's Pitch and Scatter: three scripts, three MOD "
             "SEQs and both mixes the same to the bit", not any(bad), bad)]


# ---- slots of a project
def loaded_with(kind, source):
    """a project whose pad 1, Reverb and MAC1 have slots on this source (None: no slot), as the unit loads it, then a
    note -> its sound"""
    amounts = {"pitch": 300, "panpos": -400, "pfcutoff": -500, "fx3send": 600}
    slots = [(name, source, 1, amount) for name, amount in amounts.items() if source]
    x = u.one_pad(kind, {"fx2send": 500}, slots + [("res", "mod5", 0, 500)])
    x = fxcell(x, REVERB, {"decay": 300}, [("decay", source, 0, 500)] if source else [])
    u.load(fxcell(x, EQ, {}, [("macro1", source, 2, 900)] if source else []))
    u.count_blocks()
    u.steps(24)
    if kind == "Clip":
        u.play()
    u.key(0, KINDS[kind][3])
    return [u.blocks(6) for _ in range(8)]


@scene
def loaded():
    kinds = ("Sample", "Clip", "Oscillator")
    got = par(loaded_with, [(kind, source) for kind in kinds for source in ("seq1g0", "js0", None)])
    plays = {kind: got[3 * i:3 * i + 3] for i, kind in enumerate(kinds)}
    bad = [kind for kind, (sequence, script, none) in plays.items() if script != sequence or script == none]
    return [("a project with slots on Pitch, Pan, Main+'s Cutoff, a send, the Reverb's Decay and MAC1, on three kinds "
             "of pad: to the bit as with MOD SEQs, heard", not bad, bad)]


# ---- 48 semitones down
def tone(kind, value):
    """the tone that this kind of pad plays with a script at this value on Pitch, Hz; its sound"""
    if value is not None:
        u.begin(0, f"export default () => {value}")
        u.put(0, "pitch", SOURCE, 1000)
    u.steps(4)
    if kind in ("Clip", "Slicer"):
        u.play()
    note = KINDS[kind][3]
    u.key(0, 84 if kind in ("Wavetable", "Oscillator") else note)
    u.blocks(8)
    sound, digests = [], []
    for _ in range(140):
        digests.append(u.blocks(1))
        sound.append(u.sides()[0])
    x = np.concatenate(sound)
    rises = np.nonzero((x[:-1] < 0) & (x[1:] >= 0))[0]
    # the period in the middle: a Clip begins again at every step, a period is cut there
    return 48000 / float(np.median(np.diff(rises))), digests


def octaves_of(kind):
    flat = {"pfilter": 0, "pdtype": 0, "fx3send": 0, "loopmodes": 0, "stretch": 0}
    x = u.one_pad(kind, {**flat, **({"graincount": 2, "grainsizeperc": 1000} if kind == "Granular" else {})})
    if kind == "Slicer":
        x = x.replace("<slices/>", '<slices><slice pos="0"/></slices>', 1)
    u.load(x)
    (plain, _), (down, sound), (_, further) = par(tone, [(kind, None), (kind, -4), (kind, -5)], 1)
    return round(plain, 1), round(down, 2), round(plain / down, 3), further == sound


@scene
def octaves():
    for k in range(4):
        u.s.card.files[f"g{k}.wav"] = revrig.wav(revrig.sine(96000, TONE))
    kinds = [kind for kind in KINDS if kind != "Multisample"]
    got = dict(zip(kinds, par(octaves_of, [(kind,) for kind in kinds])))
    print(f"   {'':12}{'as it is':>10}{'at -4':>10}  (Hz)")
    for kind, (plain, down, ratio, _) in got.items():
        print(f"   {kind:12}{plain:10.1f}{down:10.2f}  1/{ratio}")
    return [("a script at -4 on Pitch, Amount 100 %: 48 semitones down (a sixteenth of the tone) on every kind of pad",
             all(abs(ratio - 16) < 0.16 for _, _, ratio, _ in got.values()), got),
            ("... at -5 as at -4: the limit that was there stays", all(same for *_, same in got.values()), got)]


# ---- a send's law
def send_follows(text, blocks):
    """pad 1's send to FX 3 on this script -> the script's value and the send's own, block by block"""
    u.begin(0, text)
    u.put(0, "fx3send", SOURCE, 1000, steps=2)
    at = u.s.call(u.sym["seqsrc_send_at"] | 1, u.j3() + u.header("J3_FXS"), 1)[1]
    follow = []
    for block in range(blocks):
        u.blocks(1)
        follow.append((u.value(0), u.rf(at)))
        if block == blocks - 20:
            u.end(0)
    return follow


@scene
def sends():
    u.load(u.one_pad("Sample"))
    u.steps(4)
    smooth = "let n = 0; export default () => { n = n + 1; return Math.sin(n * 0.03) }"
    jumps = "let n = 0; export default () => { n = n + 1; return Math.floor(n / 25) % 2 }"
    curve, steps = par(send_follows, [(smooth, 260), (jumps, 160)])
    settled = curve[8:240]
    off = max(abs(send - script) for script, send in settled)
    rises = [k for k in range(1, 140) if steps[k][0] > steps[k - 1][0]]
    lines = [[round(send, 3) for _, send in steps[k - 1:k + 5]] for k in rises[-2:]]
    ends = [[round(send, 3) for _, send in play[-21:-14]] for play in (curve, steps)]
    falls = max(abs(a - b) for play in ends for a, b in zip(play, play[1:]))
    return [("a sine of 1.8 Hz: the send is on it in every block", off < 1e-6, off),
            ("a jump from 0 to 1: in a line of 10 ms, four blocks", lines == [[0, 0.267, 0.533, 0.8, 1, 1]] * 2, lines),
            ("the script gone: 0, in a line of 10 ms too", all(play[-1] == 0 for play in ends) and falls < 0.28, ends)]


# ---- who follows
def places_run():
    """the pads (ALL: no pad) that script 3 runs for"""
    return [place for place in range(ALL + 1) if u.instances(3) >> place & 1]


def follow_places():
    """slots on script 3 come and go -> the places it runs for after each"""
    effect, macro = (FX_CELL + DELAY, "feedback"), (FX_CELL + EQ, "macro1")
    after = []
    for cell, setting in ((5, "pitch"), (5, "fx2send"), (9, "pfcutoff"), macro, effect):
        u.put(cell, setting, SOURCE + 3, 500, steps=2)
        bound = places_run()
        u.look_at_slots()
        after.append(places_run())
        assert bound == after[-1], (setting, bound, after)
    for cell, setting in (effect, (5, "pitch"), macro, (5, "fx2send"), (9, "pfcutoff")):
        u.put(cell, setting, 0, 0, steps=2)
        u.look_at_slots()
        after.append(places_run())
    return after


@scene
def followers():
    u.load(u.project({p: (0, {**NOTE, "pfilter": 1}, [], 1) for p in (5, 9)}))
    u.begin(3, "export default (audio) => audio.level", places=())
    got = par(follow_places, [()])[0]
    want = [[5], [5], [5, 9], [5, 9, ALL], [5, 9, ALL], [5, 9, ALL], [5, 9, ALL], [5, 9], [9], []]
    return [("a script that hears its pad runs for the pads that have a slot on it (their sends too), once for the FX "
             "and the macros; no longer once the slots are gone", got == want, got)]


# ---- the times of a clock
ALTERNATE = r'<cell row="0" column="1" layer="1" seqsublayer="0".*?</cell>'


def heard_steps(code):
    """the blocks after Play in which the pan is heard to go left, or back to the middle"""
    u.put(0, "panpos", code, -1000, steps=4)
    u.key(0, 60)
    u.blocks(4)
    u.play()
    is_left = []
    for _ in range(420):
        u.blocks(1)
        left, right = (np.abs(side).sum() for side in u.sides())
        is_left.append(bool(right < left * 0.3))
    return [k for k in range(1, len(is_left)) if is_left[k] != is_left[k - 1]]


@scene
def times():
    layer = seqrig.lay({"dispmode": 3, "seqplayenable": 1}, [seqrig.note(k, pitch=127) for k in range(1, 16, 2)])
    whole = {"samstart": 0, "samlen": 20000, "loopstart": 0, "loopend": 20000}
    x = u.one_pad("Sample", {"pfilter": 0, "pdtype": 0, "fx3send": 0, **whole})
    u.load(re.sub(ALTERNATE, lambda _: seqrig.cell_text(0, 1, 0, layer), x, count=1, flags=re.S))
    del u.e.stubs[u.sym["stepmod_value"] & ~1]
    u.uc.ctl_flush_tb()
    u.begin(0, "export default (audio, clock) => Math.floor(clock.steps) % 2")
    sequence, script = par(heard_steps, [(MOD_SEQ | 2,), (SOURCE,)])
    late = {b - a for a, b in zip(script, sequence)}
    print(f"   steps of 1/16 at 120, heard in the blocks: script {script[:5]}, MOD SEQ {sequence[:5]}")
    return [("the steps of a sequence by a script's clock: each heard one block (2.67 ms) before a real MOD SEQ's",
             len(script) == len(sequence) > 6 and late == {1}, (script, sequence))]


# ---- the needles
def pictures(cell, settings, code, screen):
    for setting in settings:
        u.put(cell, setting, code, 700)
    if cell < FX_CELL:
        u.show(cell)
        u.key(cell, 60)
    else:
        u.uc.mem_write(APP + 0x28, u.record(cell)[1].to_bytes(2, "little"))
        u.screen(screen)
    shown = []
    for _ in range(24):
        u.steps(1)
        shown.append(hash(u.pic()))
    return shown


@scene
def needles():
    global u
    u = Glass()
    u.load(u.one_pad("Sample"))
    u.count_blocks()
    places = {"a pad's Main page": (0, ("gaindb", "pitch", "panpos", "dualfilcutoff"), 0x18),
              "the Reverb's page": (FX_CELL + REVERB, ("decay", "damping"), 0x23)}
    out = []
    for name, (cell, settings, screen) in places.items():
        jobs = [(cell, settings, code, screen) for code in (MOD_SEQ | 1, SOURCE, MOD_SEQ | 9, NO_FILE)]
        sequence, script, still, no_file = par(pictures, jobs)
        out.append((f"{name}: {len(settings)} needles, frame by frame the same picture as with a MOD SEQ; with no file "
                    "they stand still", script == sequence and len(set(script)) > 3 and no_file == still,
                    (script == sequence, len(set(script)), no_file == still, len(set(still)))))
    return out


# ---- without bank 2
def bare(code):
    for setting in ("pitch", "panpos", "pfcutoff", "fx3send") if code else ():
        u.put(0, setting, code, 700)
    u.steps(6)
    u.key(0, 60)
    return u.blocks(60)


@scene
def without():
    global u
    u = Dest(b2live=False)
    u.load(u.project({0: (0, NOTE, [("panpos", "lfo1", 1, 300)], 1)}))
    none, sequence, script, no_file = par(bare, [(0,), (MOD_SEQ | 1,), (SOURCE,), (NO_FILE,)])
    return [("without BBEXTRA.BIN: slots on a script sound as none", script == no_file == none == sequence,
             (none, sequence, script, no_file))]


if __name__ == "__main__":
    u = unit()
    run_scenes()
