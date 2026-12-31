"""SCRIPT's reader lets the other tasks work (2.13, script_files.c, let_others_work): on the unit it shares its task
with the card's streams, so it calls card->work at least every 100,000 instructions (script.h), a quarter of a
millisecond, however long and whatever the script. Measured in the built image: 500 KB of functions, of classes, of one
table, of one type; and sc_init, with loops among the files' own lines.
(Before, the end of one long type took 5.8 million at once.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from multiprocessing import Pool

from scriptrig import ROOM, SOUND, TEXT_MAX, Rig, check, done

MOST = 100000
AT_ONCE = 3                                                  # processes, each with a rig of its own
WHOLE_ROOM = SOUND - ROOM                                    # more than any script needs: each is read to its end
INIT_STEPS = 60000

FUNCTION = """export function part{i}(phase: number, amount = 0.{digit}): number {{
  const wrapped = phase - Math.floor(phase);
  return wrapped < 0.5 ? wrapped * amount : {i} - wrapped;
}}
"""
CLASS = """class Voice{i} {{
  phase = {digit};
  next(step: number): number {{
    this.phase = (this.phase + step) % 1;
    return this.phase;
  }}
}}
"""
# what it is: its first line, the piece that is repeated, its last lines
LONG = {
    "functions": ("", FUNCTION, "export default (audio, clock) => part3(clock.beats) + part5(clock.beats);\n"),
    "classes": ("", CLASS, "const one = new Voice3();\nexport default () => one.next(0.1);\n"),
    "one table": ("const table = [\n", "  {i}.5, 0.{digit},\n",
                  "];\nexport default (audio, clock) => table[Math.floor(clock.beats * 4) % table.length];\n"),
    "one type": ("type Every =\n", "  | {{ name: 'n{i}'; at: number; next?: Every[] }}\n",
                 ";\nexport default () => 1;\n"),
}
# .. lines of a file that go on for ever
ENDLESS = {
    "a list made again": "const list = Array.from({ length: 200 }, (x, i) => i); while (true) list.entries();",
    "small objects": "const keep: any[] = []; for (let i = 0; ; i++) { keep[i % 150] = { i }; }",
    "promises": "for (;;) Promise.reject(1).catch(() => 0);",
    "numbers": "let k = 0; for (;;) k = 1e300 | 0;",
}


def long_script(kind):
    """500 KB of it"""
    first, piece, last = LONG[kind]
    pieces, length = [first], len(first) + len(last)
    for i in range(TEXT_MAX):
        pieces.append(piece.format(i=i, digit=i % 9 + 1))
        length += len(pieces[-1])
        if length > TEXT_MAX:
            break
    return "".join(pieces[:-1]) + last


def read_long(kind):
    """-> how the reading of 500 KB of it ended, its longest pause, all its instructions"""
    rig, text, ended = Rig(), long_script(kind), []
    pause = rig.longest_pause(lambda: ended.append(rig.compile(text, room=WHOLE_ROOM)))
    return kind, ended[0], pause, rig.counter.instructions, len(text)


def run_endless(kind):
    """.. and of the files' own lines"""
    rig, ended = Rig(), []
    assert rig.compile(ENDLESS[kind] + "\nexport default () => 1;\n") == "SC_OK", rig.text
    pause = rig.longest_pause(lambda: ended.append(rig.init(limit=INIT_STEPS)))
    return kind, ended[0], pause, len(rig.worked)


def main():
    with Pool(AT_ONCE) as pool:
        files = pool.map(read_long, LONG, chunksize=1)
        lines = pool.map(run_endless, ENDLESS, chunksize=1)
    for kind, ended, pause, total, length in files:
        check(f"500 KB, {kind}: {pause:,} instructions at the most without a pause ({total / length:.0f} a byte)",
              pause <= MOST and ended == "SC_OK", (ended, pause))
    for kind, ended, pause, pauses in lines:
        check(f"a file's own lines, {kind}: {pause:,}", pause <= MOST and pauses > 1, (ended, pause, pauses))
    done()


if __name__ == "__main__":
    main()
