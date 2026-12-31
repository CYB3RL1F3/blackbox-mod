"""The examples of scripts/ and the README's first one, read and run by the built image's own language (scriptrig.py):
each is read without an error, two bars of it give what a JavaScript engine gives for the same text (stored below), and
none is near the most steps a call may take. fill.ts has dice: what is true of all its bars is looked at."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import glob
import os

from scriptrig import Rig, check, done, number_of

BLOCK = 120 / 60 * 128 / 48000             # beats, at 120 BPM
FILES = {os.path.basename(path): open(path).read() for path in glob.glob("scripts/*.ts") if not path.endswith(".d.ts")}
LIGHT, WHOLE = 1, 2                        # the language's two levels: what an instance costs in memory
LEVELS = {"wobble": LIGHT, "follower": LIGHT, "drop48": LIGHT, "strange-lfo": LIGHT, "shapes": LIGHT,
          "bounce": WHOLE, "fill": WHOLE}
CALLS, FIRST, EVERY = 1500, 37, 60         # the stored ones: call 37, 97, 157 ..
WANT = {
    "wobble": [0.945746, -0.108693, -0.853187, 0.175023, 0.414376, 0.627691, 0.995363, -0.708586, -0.092023, 0.224271,
               0.666012, 0.942991, 0.806548, 0.429566, -0.967533, -0.06697, 0.150226, -0.272952, 0.391374, 0.980683,
               -0.983823, 0.848787, 0.158503, 0.659739, -0.99957],
    "follower": [0.8, 0.8, 0.8, 0.568303, 0.197198, 0.086775, 0.053918, 0.8, 0.8, 0.8, 0.392699, 0.144947, 0.071227,
                 0.799924, 0.8, 0.8, 0.8, 0.275465, 0.110063, 0.060848, 0.8, 0.8, 0.8, 0.568303, 0.197198],
    "drop48": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -0.225308, -1.242482, -3.078855],
    "strange-lfo": [0.068747, 0.529296, 0.180115, -0.486445, -0.601421, -0.288074, -0.246257, 0.866832, 0.665958,
                    0.081307, -0.315596, 0.018554, 0.46512, 0.360565, -0.000159, -0.12933, -0.086824, 0.040612,
                    0.328036, -0.385092, -0.470195, -0.101728, 0.535817, 0.164397, -0.730671],
    "bounce": [0.704917, 0.47447, 0.457745, 0.391939, 0.065614, 0.156048, 0.108513, 0.010721, 0.03657, 0.012271,
               0.000819, 0.000172, 0.985664, 0.202155, 0.645308, 0.224154, 0.359206, 0.269637, 0.143082, 0.104992,
               0.038056, 0.010459, 0.003669, 0.000172, 0.000172],
    "shapes": [0.344337, 0.996478, 0.248658, 0.779399, 0.999996, 0.874947, 0.012923, 0.669157, 0.11432,
               0.583824, 1.048301, 1.099455, 0.015893, 0.802216, 0.711861, 8.5e-05, 0.982186, 0.994309,
               0.300075, 0.170646, 0.522308, 0.004519, 1.077715, 1.018282, 0.807729],
}


def world(call):
    """what the unit gives the function at that block: a pad that is loud for 200 blocks, then quiet for 200"""
    beats, level = call * BLOCK, 0.01 if call // 200 % 2 else 0.2
    return dict(beats=beats, bars=beats / 4, steps=beats * 4, block=BLOCK, tempo=120, playing=1, seconds=beats / 2,
                now=100 + beats / 2, level=level, peak=level)


def play(rig, files, name, calls=CALLS):
    """-> what went wrong while it was read, its values, the most steps a call has taken"""
    wrong = rig.load(files, main=name + ".ts")
    values, most = [], 0
    for call in range(0 if wrong else calls):
        value = rig.call(**world(call))
        if isinstance(value, str):
            return rig.where(value), values, most
        values.append(value)
        most = max(most, rig.used)
    return wrong, values, most


def with_values(rig):
    for name, want in WANT.items():
        wrong, values, most = play(rig, FILES, name)
        got = values[FIRST::EVERY]
        near = len(got) == len(want) and all(abs(a - b) < 2e-5 for a, b in zip(got, want))
        check(f"{name}.ts: as on a computer, {most} steps at most, {rig.size:,} + {rig.inst:,} bytes",
              not wrong and near and rig.level == LEVELS[name] and most < number_of("SC_CALL_STEPS") // 4,
              (wrong, rig.level, got[:6]))


def with_dice(rig):
    """Four bars; then two bars, and Play is pressed again"""
    wrong, values, most = play(rig, FILES, "fill", 2 * CALLS)
    beats = [[] for _ in range(16)]
    for call, value in enumerate(values):
        beats[int(call * BLOCK + 1e-9)].append(value)
    inside = [beat[2:-2] for beat in beats]              # (a wait ends with a block, not in it)
    calm = [beat for number, beat in enumerate(inside) if number % 4 < 3]
    held = all(len(set(beat)) == 1 and abs(beat[0]) <= 0.3 for beat in calm)
    hits = [len(set(inside[number])) for number in (3, 7, 11, 15)]
    check(f"fill.ts: calm for three beats, then its fill, {most} steps at most",
          not wrong and rig.level == WHOLE and held and hits == [8, 6, 12, 16], (wrong, held, hits))
    rig.load(FILES, main="fill.ts")
    for call in range(CALLS):
        rig.call(**world(call))
    again = [rig.call(**world(call) | dict(now=200 + call * BLOCK / 2)) for call in range(int(8 / BLOCK))]
    first, second = again[int(3 / BLOCK) + 3:int(4 / BLOCK) - 3], again[int(7 / BLOCK) + 3:]
    hits = [len(set(first)), len(set(second[:-3]))]
    check("Play is pressed again: its bars begin with the sequencer's", hits == [8, 6], hits)


def of_the_readme(rig):
    text = open("README.md").read()
    first = text[text.index("```ts", text.index("## SCRIPT")) + 5:]
    wrong, values, _ = play(rig, {"first.ts": first[:first.index("```")]}, "first", 100)
    check("the README's first script: a sine, one wave a beat", not wrong and abs(values[47] - 1) < 1e-3 and
          abs(values[0]) < 1e-9, (wrong, values[45:49]))


if __name__ == "__main__":
    unit = Rig()
    check("every example is looked at", set(FILES) == {name + ".ts" for name in LEVELS}, sorted(FILES))
    with_values(unit)
    with_dice(unit)
    of_the_readme(unit)
    done()
