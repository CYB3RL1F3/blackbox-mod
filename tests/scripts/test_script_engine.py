"""SCRIPT's engine (2.13; scr_eng.c, scr_curve.c, its hook in seqsrc.c) in the whole firmware, scrrig.py.
  idle      no script: not one instruction more than 2.12 in a block, the engine is never called
  ways      a script on the clock, one made ahead, one with a memory: how each runs, what each costs in a block
  clock     what a script reads of the clock, against the engine's own tick: stopped, played, played again, another
            tempo, a lead-in
  midi      .. the unit following a MIDI clock whose tempo moves
  song      .. Song mode
  curve     a curve made ahead against the same script called in every block; Play from the first block on; the disk
            task late
  tempo     a curve that reads the tempo, and one that reads clock.playing: made again when they must be
  ceiling   too much for a block: 8,000 steps, each in its turn, none left out
  endless, no_number   a script that goes wrong, called in every block or made ahead; the file loaded again
  slots     which scripts are in use, by the project's slots; the last one gone: PF_GATE closed, nothing read any more
  owners    .. of every cell that may hold one
  frames    .. looked at in every GUI frame: a project without scripts is loaded, no other call
    test_script_engine.py [scene ..]
NOT run: the unit's real time, the card (scr_load.c's tests)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import random
import re
import statistics

from scrrig import *  # noqa: F401,F403
from scrrig import (ALL, BLOCK_STEPS, C, CALL_STEPS, ENGINE_BASE_TICK, ENGINE_BPM, ENGINE_PLAYING, HAS_SCRIPT,
                    PF_SCR, PLACES, SET_TEMPO, SOURCE, APP, row, Scr, check, done, par, struct)
from unicorn import UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_S0

NOTE = dict(samtrigtype=1, loopmode=1)
PADS = {0: (0, dict(NOTE, pfilter=1, pfcutoff=600), [], 0),
        1: (0, dict(NOTE, pdtype=1, pdsend=600, pdtime=20, insinput=1), [], 1),
        2: (0, dict(NOTE, insfx=1, insinput=3), [], 2),
        3: (0, NOTE, [("reverse", "lfo2", 0, 900)], 3)}
IDLE_2_12 = {"seqsrc_tick": 41404, "ins_render": 1096838}   # 60 blocks of that project in 2.12, instructions
RAMP = "export default (audio, clock) => clock.beats * 0.5 - Math.floor(clock.beats * 0.5)"
SUM = """const sum = (b: number): number => {
  let s = 0; for (let i = 1; i <= 12; i++) s += Math.sin(b * i * 0.7) / i; return s };
"""
CURVE = SUM + "export default (audio, clock) => sum(clock.beats)"
EVERY_BLOCK = SUM + "let n = 0;\nexport default (audio, clock) => { n = n + 1; return sum(clock.beats) }"
HEAVY = """let n = 0;
export default (audio, clock) => { n = n + 1; let s = 0; for (let i = 0; i < %d; i++) s = s + i * 0.5; return n }"""
MIDI_RING, MIDI_WRITTEN, MIDI_CLOCK, MIDI_START = 0x24002E88, 0x204, 0xF8, 0xFA
BLOCK_SECONDS = 128 / 48000
HALF_TICK = 0.51 / 960                                      # in beats, and a hair for the rounding
SCENES = {}


def scene(f):
    SCENES[f.__name__.removesuffix("_scene")] = f
    return f


def start(project):
    """the project loaded, the transport stopped (the rig's own load leaves it in a lead-in)"""
    u.load(project)
    u.stop()


def near(a, b, off):
    return abs(a - b) <= off


def block_beats(bpm):
    return BLOCK_SECONDS * bpm / 60


# ---- what it costs
@scene
def idle():
    for p in range(4):
        u.note(p)
    u.blocks(8)
    called = [u.calls(name) for name in ("scr_tick", "scr_tap", "scr_ahead")]
    u.count(*IDLE_2_12)
    u.blocks(60)
    took = {k: sum(v) for k, v in u.fn.items()}
    return [("no script: seqsrc_tick and the pads' inserts take no instruction more than in 2.12",
             all(0 < took[k] <= IDLE_2_12[k] for k in took), (took, IDLE_2_12)),
            ("... and nothing of SCRIPT is called, PF_GATE's bit is closed",
             not any(called) and not u.gate() & PF_SCR, (called, u.gate()))]


def tick_cost():
    """seqsrc_tick in a block, the script's part with it"""
    u.fn["seqsrc_tick"].clear()
    u.blocks(9)
    return statistics.median(u.fn["seqsrc_tick"])


@scene
def ways():
    u.play()
    u.blocks(20)
    u.count("seqsrc_tick")
    out, costs, without = [], {}, tick_cost()
    for name, most, scripts in (("one light script on the clock", 400, [RAMP]), ("one made ahead", 270, [CURVE]),
                                ("four made ahead", 400, [CURVE] * 4)):
        for i, text in enumerate(scripts):
            u.begin(i, text)
        u.ahead(200)
        u.blocks(4)
        costs[name] = tick_cost() - without
        out.append((f"{name}: at most {most} instructions a block", 0 < costs[name] <= most, costs))
        for i in range(len(scripts)):
            u.end(i)
        u.blocks(2)
    called = u.calls("sc_call", lambda: u.s.b.stage)
    u.begin(0, CURVE)
    u.ahead(100)
    u.blocks(50)
    out.append(("a script made ahead is never called in the audio task", called and "audio" not in called, len(called)))
    called.clear()
    u.begin(0, EVERY_BLOCK)
    u.blocks(50)
    out.append(("one that keeps a value is called once a block", called == ["audio"] * 50, len(called)))
    return out


# ---- the clock
CLOCK = {"beats": "clock.beats", "bars": "clock.bars", "steps": "clock.steps", "tempo": "clock.tempo",
         "block": "clock.block", "seconds": "clock.seconds", "playing": "clock.playing ? 1 : 0"}


def begin_clock():
    for n, text in enumerate(CLOCK.values()):
        u.begin(n, f"export default (audio, clock) => {text}")


def read_clock():
    """a block, and what the scripts were told for it"""
    u.blocks(1)
    return {k: u.value(n) for n, k in enumerate(CLOCK)}


def follow_clock(blocks):
    """-> their beats are the engine's own in all these blocks, and half a tick at most from its tick; how far off"""
    words = tick = 0
    for _ in range(blocks):
        want = u.next_beats()
        got = read_clock()
        words = max(words, abs(got["beats"] - want))
        tick = max(tick, abs(got["beats"] - u.tick() / 960))
        assert near(got["bars"], want / 4, 1e-5) and near(got["steps"], want * 4, 1e-4) and got["playing"] == 1, got
    return words < 1e-5 and tick <= HALF_TICK, (words, tick)


def set_tempo(bpm):
    u.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", bpm))[0])
    assert u.s.call(SET_TEMPO | 1, u.eng(), on="audio")[0]


def play_and_again():
    """Stop, Play, Play again"""
    a, b = read_clock(), [read_clock() for _ in range(100)][-1]
    out = [("stopped: the beats go on at the tempo, playing is false",
            near(b["beats"] - a["beats"], 100 * block_beats(120), 1e-4) and b["playing"] == 0 and
            near(b["block"], block_beats(120), 1e-7), (a, b))]
    u.play()
    good, off = follow_clock(400)
    at = read_clock()
    out += [("played: every block's place is the engine's own, half a tick at most from its tick", good, off),
            ("... seconds since Play, the tempo",
             near(at["seconds"], 401 * BLOCK_SECONDS, 1e-4) and at["tempo"] == 120, at)]
    u.play()
    good, off = follow_clock(50)
    at = read_clock()
    out.append(("Play again without a Stop (a MIDI Start): from 0 again, the seconds too",
                good and near(at["beats"], 51 * block_beats(120), 1e-5) and
                near(at["seconds"], 51 * BLOCK_SECONDS, 1e-4), at))
    return out


@scene
def clock():
    begin_clock()
    out = play_and_again()
    before = read_clock()
    set_tempo(173.0)
    good, off = follow_clock(300)
    after = read_clock()
    out.append(("another tempo while it plays: the same, no jump, the seconds go on",
                good and after["tempo"] == 173 and
                near(after["beats"] - before["beats"], 301 * block_beats(173), 1e-3) and
                near(after["seconds"] - before["seconds"], 301 * BLOCK_SECONDS, 1e-3), (off, before, after)))
    u.stop()
    last = read_clock()
    then = [read_clock() for _ in range(50)][-1]
    out.append(("stopped again: it goes on from there", then["playing"] == 0 and last["beats"] > after["beats"] and
                near(then["beats"] - after["beats"], 51 * block_beats(173), 1e-3), (after, last, then)))
    u.play()
    u.uc.mem_write(u.eng() + ENGINE_BASE_TICK, struct.pack("<q", -2 * 960))
    first = read_clock()
    good, off = follow_clock(100)
    out.append(("a lead-in of two beats: from -2 on, the seconds too, both 0 at the first beat",
                good and near(first["beats"], -2, 0.01) and
                near(first["seconds"], first["beats"] * 60 / 173, 1e-4), (first, off)))
    for n in range(len(CLOCK)):
        u.end(n)
    u.blocks(300)
    begin_clock()
    u.blocks(2)
    back = read_clock()
    out.append(("no script for 300 blocks while it plays, then the same again: the seconds have not stood still",
                back["beats"] > 1 and near(back["seconds"], back["beats"] * 60 / 173, 1e-3), back))
    return out


def send_midi(byte):
    written = u.r32(MIDI_RING + MIDI_WRITTEN)
    u.uc.mem_write(MIDI_RING + (written & 0x1FF), bytes([byte]))
    u.w32(MIDI_RING + MIDI_WRITTEN, written + 1)


@scene
def midi():
    begin_clock()
    u.keep_playing()
    rnd, due, now, off = random.Random(1), 0.0, 0, []
    for k in range(1500):
        if k == 100:
            send_midi(MIDI_START)
        while now >= due:
            send_midi(MIDI_CLOCK)
            due += 60 * 48000 / (118 if k < 600 else 131) / 24 + rnd.uniform(-40, 40)
        want = u.next_beats()
        got = read_clock()
        u.steps(1)
        now += 2 * 128
        if u.r8(u.eng() + ENGINE_PLAYING) and k > 110:
            off.append(abs(got["beats"] - want))
    bpm = u.rf(u.eng() + ENGINE_BPM)
    return [("a MIDI clock whose tempo moves: every block's place is the engine's own",
             len(off) > 300 and max(off) < 1e-4 and near(bpm, 131, 3), (len(off), max(off or [9]), bpm))]


@scene
def song():
    items = "".join(f'<seqevent step="{step}" chan="0" type="sceneitem" silayer="{layer}" cond="1"/>'
                    for step, layer in ((0, 0), (16, 1), (32, 0)))
    x = u.project(PADS)
    old = re.search(r'<cell type="song">\s*<params ([^/]*)/>', x)
    section = ('<cell row="0" column="0" layer="2" seqsublayer="0" type="section"><params/>'
               f'<sequence>{items}</sequence></cell>\n')
    params = re.sub(r'songmode="\d"', 'songmode="1"', old.group(1))
    start(x.replace(old.group(0), f'{section}<cell type="song"><params {params}/>'))
    begin_clock()
    u.play()
    return [("Song mode, over its sections: every block's place is the engine's own", *follow_clock(1200))]


# ---- the curves made ahead
def compare(blocks, passes):
    """script 0, made ahead, and script 1, the same in every block -> the most they are apart"""
    off = 0
    for _ in range(blocks):
        u.ahead(passes)
        u.blocks(1)
        off = max(off, abs(u.value(0) - u.value(1)))
    return off


@scene
def curve_scene():
    u.begin(0, CURVE)
    u.begin(1, EVERY_BLOCK)
    u.blocks(2)
    u.ahead(120)
    off = compare(300, 1)
    out = [("made ahead, stopped: within a line of the script called in every block", off < 1e-3, off)]
    u.play()
    first = [compare(1, 0) for _ in range(40)]
    out.append(("... from the first block of Play on, the disk task not yet back", max(first) < 1e-3, first[:8]))
    off = compare(1200, 1)
    out.append(("... for the beats that follow", off < 1e-3, off))
    beat = u.next_beats()
    u.blocks(1)
    want = sum(math.sin(beat * i * 0.7) / i for i in range(1, 13))
    out.append(("... and it is the curve itself", near(u.value(1), want, 1e-4), (u.value(1), want)))
    compare(1600, 0)
    held = u.value(0)
    u.blocks(20)
    out.append(("the disk task away for longer than 8 beats: the last value stays",
                u.value(0) == held, (held, u.value(0))))
    u.ahead(40)
    u.blocks(2)
    off = compare(100, 1)
    out.append(("... and it is right again as soon as it is back", off < 1e-3, off))
    u.stop()
    u.blocks(50)
    u.ahead(3)
    u.play()
    off = compare(700, 0)
    out.append(("Play again with no disk task at all: the first 4 beats are there", off < 1e-3, off))
    return out


@scene
def tempo():
    u.begin(0, SUM + "export default (audio, clock) => sum(clock.beats) + clock.tempo")
    u.begin(1, CURVE)
    u.begin(2, SUM + "export default (audio, clock) => sum(clock.beats) + (clock.playing ? 10 : 20)")

    def more(n):
        return u.value(n) - u.value(1)
    for _ in range(100):
        u.ahead(6)
        u.blocks(1)
    out = [("stopped: clock.playing is false in the curve",
            near(more(2), 20, 2e-3) and near(more(0), 120, 2e-3), (more(2), more(0)))]
    u.play()
    u.blocks(2)
    out.append(("Play: true from the first block on", near(more(2), 10, 2e-3), more(2)))
    for _ in range(1000):
        u.ahead(2)
        u.blocks(1)
    u.ahead(60)
    called = u.calls("sc_call", lambda: u.uc.reg_read(UC_ARM_REG_R0))
    set_tempo(90.0)
    u.blocks(1)
    u.ahead(60)
    made = [called.count(u.programs[n]) for n in range(3)]
    out.append(("another tempo: made again only for the script that reads it",
                made[0] > 700 and max(made[1:]) < 10, made))
    u.blocks(2)
    out.append(("... which then has it", near(more(0), 90, 2e-3), more(0)))
    return out


# ---- too much, and what goes wrong
@scene
def ceiling():
    scripts = [HEAVY % k for k in (990, 300, 1200, 90, 1140, 750, 360, 180)]   # 3 steps a turn of the loop
    scripts[2] = scripts[2].replace("n + 1", "n + clock.block")         # adds up the time between its calls
    scripts.append("let n = 0;\nexport default (audio, clock) => { n = n + 1; return n }")
    for n, text in enumerate(scripts):
        u.begin(n, text)
    numbers = {p: n for n, p in u.programs.items()}
    called = u.calls("sc_call", lambda: numbers[u.uc.reg_read(UC_ARM_REG_R0)])
    u.blocks(20)
    steps, waits, last, time = [], dict.fromkeys(u.programs, 0), dict.fromkeys(u.programs, 0), []
    for b in range(200):
        called.clear()
        u.blocks(1)
        steps.append(sum(u.steps_of(n) for n in called))
        for n in called:
            waits[n], last[n] = max(waits[n], b - last[n]), b
        if 2 in called:
            time.append((b, u.value(2)))
    counted = [u.value(n) for n in waits if n != 2]
    beats = block_beats(u.rf(u.eng() + ENGINE_BPM))
    off = [abs(value - time[0][1] - (b - time[0][0]) * beats) for b, value in time]
    return [("more than a block has room for: never over 8,000 steps",
             max(steps) <= BLOCK_STEPS and min(steps) > BLOCK_STEPS / 2, (max(steps), min(steps))),
            ("... each of them has its turn: no one waits longer than the others take",
             1 < max(waits.values()) <= 4, waits),
            ("... clock.block is the time since its last call, the blocks it has waited too",
             waits[2] > 1 and len(time) > 50 and max(off) < 1e-4, (waits[2], len(time), max(off))),
            ("... none of them is refused", not u.stopped and min(counted) > 50, (u.stopped, counted))]


@scene
def endless():
    u.begin(0, RAMP)
    u.begin(1, "let n = 0;\nexport default (audio, clock) => { n = n + 1; while (n > 5) n = n + 1; return 0.7 }")
    u.blocks(4)
    before = u.value(1)
    u.blocks(4)
    out = [("an endless loop: stopped at its 4,000 steps, said once, the setting back on its knob",
            near(before, 0.7, 1e-6) and u.stopped == [(1, C["SC_E_LONG"])] and u.value(1) == 0,
            (before, u.stopped, u.value(1))),
           ("... the others go on", 0 < u.value(0) < 1, u.value(0))]
    called = u.calls("sc_call", lambda: u.uc.reg_read(UC_ARM_REG_R0))
    u.w32(u.ready + 4, u.programs[1])                       # (the disk task has not let go of it yet)
    u.blocks(5)
    out.append(("... no other call of it", called == [u.programs[0]] * 5, called))
    u.begin(1, "export default (audio, clock) => clock.playing ? 1 : 0.125")
    u.blocks(2)
    out.append(("the file repaired and loaded again: it plays", u.value(1) == 0.125, u.value(1)))
    return out


@scene
def no_number():
    u.begin(2, "let n = 0;\nexport default (audio, clock) => { n = n + 1; return n < 10 || n > 200 ? 0.25 : 0 / 0 }")
    u.blocks(150)
    out = [("no number for less than a second: the last good value",
            u.value(2) == 0.25 and not u.stopped, (u.value(2), u.stopped))]
    u.begin(3, "let n = 0;\nexport default (audio, clock) => { n = n + 1; return n < 10 ? 0.5 : 1 / 0 }")
    u.blocks(370)
    held = u.value(3)
    u.blocks(20)
    out.append(("infinite for a second: stopped then, not before",
                held == 0.5 and u.stopped == [(3, C["SC_E_RESULT"])] and u.value(3) == 0, (held, u.stopped)))
    text = "export default (audio, clock) => { let s = 0; for (let i = 0; i < %s; i++) s += clock.beats; return s%s }"
    for name, k, script in (("infinite", "SC_E_RESULT", text % (20, " / 0")),
                            ("endless", "SC_E_LONG", text % ("1e9", ""))):
        u.stopped.clear()
        u.begin(4, script)
        for _ in range(40):
            u.blocks(1)
            u.ahead(4)
        out.append((f"a curve made ahead that goes wrong ({name}): the same",
                    u.stopped == [(4, C[k])] and u.value(4) == 0, (u.stopped, u.value(4))))
    return out


# ---- the project's slots
def put_slots(cell, *sources):
    """a cell's slots (a pad's, a pattern's, an FX's), on these scripts"""
    at = u.room(12 * 4, clear=True)
    for i, source in enumerate(sources):
        u.uc.mem_write(at + 12 * i, struct.pack("<iHHhH", 1000, source, 0x15, 0, 0))
    u.w32(cell + 0x10, at)
    u.w16(cell + 0x14, len(sources))


@scene
def slots():
    def put(*sources):
        put_slots(u.cell(2), *sources)
        u.look_at_slots()
    u.begin(0, RAMP, [5])
    u.begin(1, RAMP, [2, ALL])
    u.blocks(3)
    out = [("a slot asks for its value: there on the next block, for its own pad",
            0 < u.value(1, 2) == u.value(1, ALL) == u.value(0, 5), "")]
    put(SOURCE + 1, SOURCE + 9)
    u.blocks(2)
    out.append(("the project's slots looked at: the scripts they name are kept, the others let go",
                u.kept == [1 << 1 | 1 << 9], u.kept))
    out.append(("... and their values go back to 0", u.value(0, 5) == 0 == u.value(1, ALL) and u.value(1, 2) > 0,
                (u.value(0, 5), u.value(1, ALL), u.value(1, 2))))
    gone, instance, reads = u.programs[1], u.r32(u.instance_at(1, ALL)), []
    put()
    u.end(1)
    u.blocks(1)
    for at, size in ((gone, u.r32(gone + 4)), (instance, 100)):
        u.uc.hook_add(UC_HOOK_MEM_READ, lambda uc, t, a, *b: reads.append(hex(a)), begin=at, end=at + size - 1)
    called = u.calls("scr_tick")
    u.blocks(20)
    u.ahead(4)
    out.append(("the last one gone: PF_GATE closed, the engine asleep, nothing of the script is read any more",
                not u.gate() & PF_SCR and not called and not reads and u.value(1, 2) == 0,
                (u.gate(), len(called), reads[:4])))
    ok, nowhere = u.s.call(u.sym["scr_value"] | 1, SOURCE + 16, 0)
    out.append(("a source that is no script: a 0 that nobody writes",
                ok and u.rf(nowhere) == 0 and nowhere < 0x09000000, hex(nowhere)))
    return out


def pattern(row, column, layer):
    """the cell of a sequence's pattern"""
    return APP + 0x1C00 + row * 0x370 + column * 0xB0 + layer * 0x2C


@scene
def owners():
    """every cell that may hold a slot"""
    cells = [(u.cell(q), q) for q in range(16)] + [(row(r), ALL) for r in range(5)]
    cells += [(pattern(r, c, layer), ALL) for r in range(4) for c in range(4) for layer in range(4)]
    wrong = []
    for i, (cell, place) in enumerate(cells):
        n = i % 16
        before = u.r32(cell + 0x10), u.r16(cell + 0x14)
        put_slots(cell, SOURCE + 32, 0x15, SOURCE + n)
        u.look_at_slots()
        followers = u.r32(u.engine_word("followers") + 4 * n)
        if followers != 1 << place or u.kept[-1] != 1 << n:
            wrong.append((i, place, hex(followers), u.kept[-1]))
        u.w32(cell + 0x10, before[0])
        u.w16(cell + 0x14, before[1])
    return [("a script is found on each of the 16 pads, the 64 patterns, the 5 FX cells", not wrong, wrong[:5])]


@scene
def frames():
    """the GUI's own frames, no call by hand"""
    seen = u.calls("scr_slots")
    del u.e.stubs[u.sym["scr_slots"] & ~1]
    u.steps(4)
    out = [("no slot has ever followed a script: a GUI frame does not look at them", not seen, seen)]
    u.begin(1, RAMP, [2])
    put_slots(u.cell(2), SOURCE + 1)
    u.steps(4)
    out.append(("from the first one on, each frame finds them by itself",
                len(seen) >= 3 and set(u.kept) == {1 << 1} and u.value(1, 2) > 0, (len(seen), u.kept, u.value(1, 2))))
    u.count("scr_slots")
    lists = u.engine_word("lists_due")
    due = []
    for _ in range(8):
        u.steps(1)
        due.append(u.r32(lists))
    took = u.fn["scr_slots"]
    out.append(("... in at most 1,500 instructions, the lists left alone while nothing has moved",
                0 < max(took) <= 1500 and not any(due), (took, due)))
    u.kept.clear()
    u.load(u.project(PADS))
    u.steps(2)
    out.append(("a project without scripts is loaded: none is kept, its value goes back to 0, PF_GATE's bit is closed",
                u.kept[-1:] == [0] and u.value(1, 2) == 0 and not u.gate() & PF_SCR,
                (u.kept[-4:], u.value(1, 2), u.gate())))
    return out


def run(name):
    return [(label, bool(ok), str(detail)[:500]) for label, ok, detail in SCENES[name]()]


if __name__ == "__main__":
    u = Scr()
    if not (HAS_SCRIPT and u.has):
        check("the firmware has SCRIPT's engine", False, "scr_tick is not there")
        done()
    assert BLOCK_STEPS == 2 * CALL_STEPS and PLACES == ALL + 1
    start(u.project(PADS))
    for results in par(run, [(k,) for k in SCENES if not sys.argv[1:] or k in sys.argv[1:]]):
        for result in results:
            check(*result)
    done()
