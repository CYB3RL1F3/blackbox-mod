"""CYBER2.8, .seq files (seqfile.c): what the file holds, how it is read, what is refused, what the biggest costs.

The whole firmware runs (seqrig.py). The exchange itself: test_seqfile_play.py, test_seqfile_edge.py; what may happen
meanwhile, and UNDO: test_seqfile_life.py; the names and the card: test_saveload.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import seqrig
from seqrig import *  # noqa: F403

u = Unit()
if not u.live:
    check("seqfile.c is in this build", False)
    end()
T, IDLE = (0, 0), (3, 3)
CELLS = {n: (1 + i // 4, i % 4) for i, n in enumerate(SEQS)}
CELLS["cc"] = (0, 1)
SEQS["cc"] = [(dict(SEQS["keys"][0][0], euclid=0), *SEQS["keys"][0][1:3], [cc("notesteplen", 21, chan=3, slot=0, amount=500), cc("dutycyc", 22, slot=1)]),
              lay(K(1, notesteplen=9), [], None, [cc("notestepcount", 99, amount=-1000)])]
SEQS["circles"] = [lay({"notestepcount": 64, "euclid": 2, "color": 15, "name1": 0x41}, SEQS["euclid"][0][1])]
CELLS["circles"] = (0, 2)
u.load(project(u.base, {T: OLD, **{CELLS[n]: SEQS[n] for n in SEQS}}, 240))
sys.stdout.flush()

# ------------------------------------------------------------------------------------------------ the text
proj = u.s.save_project()[2].decode("utf-8")
CELL = r'<cell row="{}" column="{}" layer="1" seqsublayer="{}".*?</cell>'
files, extra = {}, set()
for n, rc in CELLS.items():
    st, txt = u.seq_save(rc)
    t = txt.decode("utf-8")
    files[n] = txt
    got = re.findall(r"<cell .*?</cell>", t, re.S)
    bad = [] if len(got) == 4 and st == OK else ["cells"]
    if t != HEAD + "".join("        " + g + "\n" for g in got) + "    </session>\n</document>\n":
        bad.append("frame")
    for l, g in enumerate(got):
        want = re.search(CELL.format(*rc, l), proj, re.S).group(0)
        a, b = (re.search(r"<params ([^\n]*)/>", x).group(1).split() for x in (g, want))
        more = [x for x in a if x not in b]
        extra |= set(more)
        if [x for x in a if x in b] != b or g.replace(" ".join(a), "") != want.replace(" ".join(b), ""):
            bad.append((l, a, b))
    check(f"{n}: the file is the 4 <cell>s the project has, with every value written", not bad, bad[:2])
check("... the values a project leaves out are CYBERBOX's defaults", {x.split("=")[0] for x in extra} == {"color", "name1", "name2", "name3", "euclid"}
      and all(x.endswith('="0"') for x in extra), extra)

# ------------------------------------------------------------------------------------------------ back
mem = u.r32(fwrig.TOP), u.r32(fwrig.LOW)
pools = lambda: (u.r32(0x24047300), u.r32(APP + 0x1840 + 0x7240))  # noqa: E731
idle0 = u.cell(IDLE)
for n, rc in CELLS.items():
    r0, r = u.seq_load(IDLE, files[n], n + ".seq"), u.finish()
    a, b = u.cell(IDLE), u.cell(rc)
    st, txt = u.seq_save(IDLE)
    same = txt == files[n].replace(b'row="%d" column="%d"' % rc, b'row="%d" column="%d"' % IDLE)
    e1, e2 = u.engine(IDLE), u.engine(rc)
    for e_, q in ((e1, IDLE), (e2, rc)):                      # (a stopped one's pattern may still be the one it will start with)
        e_[1]["pat"], e_[1]["next"] = (e_[1]["next"] - u.seq[q] - 0x320) / 0x48 if e_[1]["next"] else e_[1]["pat"], 0
    check(f"{n}: read back into another cell: settings, notes and CC records, in the cell and in the engine; saved again: the same text",
          r0 == WAIT and r["status"] == OK and a == b and same and e1[0][:4] == e2[0][:4] and {**e1[1], 0x5F: 0} == {**e2[1], 0x5F: 0},
          (r, diff(a, b), same, diff(e1[0][:4], e2[0][:4]), diff(e1[1], e2[1])))
check("the heap is as it was", (u.r32(fwrig.TOP), u.r32(fwrig.LOW)) == mem)
r = u.seq_load(IDLE, doc(SEQS["empty"])), u.finish()
check("an empty one empties the cell", not any(x[1] for x in u.cell(IDLE)) and u.cell(IDLE) == idle0)

# ------------------------------------------------------------------------------------------------ what is refused
good = files["keys"].decode("utf-8")
cells = re.findall(r"        <cell .*?</cell>\n", good, re.S)
wrap = lambda c: (HEAD + "".join(c) + "    </session>\n</document>\n").encode()  # noqa: E731
sub = lambda a, b, k=0: wrap([c.replace(a, b, 1) if i == k else c for i, c in enumerate(cells)])  # noqa: E731
NEST = "<a>" * 400 + "</a>" * 400
ev = "".join(f"                <seqevent {note(i % 256, pitch=i % 100, chan=0)}/>\n" for i in range(512))
bad = {
    "a pad's cell": wrap([re.search(r'        <cell row="0" column="0" layer="0".*?</cell>\n', proj, re.S).group(0)]),
    "3 patterns": wrap(cells[:3]), "5": wrap(cells + cells[:1]), "one twice": wrap(cells[:3] + cells[:1]),
    "a pattern 4": sub('seqsublayer="3"', 'seqsublayer="4"', 3), "another layer": sub('layer="1"', 'layer="0"'),
    "another kind": sub('"noteseq"', '"section"'), "cut in a note": good.encode()[:len(good) // 3], "cut at the end": good.encode()[:-60],
    "a cell in a cell": wrap([cells[0].replace("<sequence>", cells[1] + "<sequence>", 1)] + cells[2:]),
    "512 notes": sub(re.search(r"<sequence>.*?</sequence>", cells[0], re.S).group(0), f"<sequence>\n{ev}</sequence>"),
    "Step Count 0": sub('notestepcount="16"', 'notestepcount="0"'), "Step Count 9999": sub('notestepcount="16"', 'notestepcount="9999"', 2),
    "Step Len 99": sub('notesteplen="10"', 'notesteplen="99"', 1), "Quant 40": sub('quantsizeseq="1"', 'quantsizeseq="40"'),
    "pattern 9": sub('activeseqlayer="0"', 'activeseqlayer="9"'), "Play Pad 16": sub('seqpadmapdest="6"', 'seqpadmapdest="16"'),
    "mode 7": sub('dispmode="1"', 'dispmode="7"'), "MIDI channel 16": sub('midiseqcellchan="0"', 'midiseqcellchan="16"'),
    "MIDI out -1": sub('midioutchan="0"', 'midioutchan="-1"'), "nested 30 deep": sub("<sequence>", "<a>" * 30 + "</a>" * 30 + "<sequence>"),
    # 400 levels that a count of the marks takes for a few (26 KB of the disk task's 8 KB stack)
    **{f"nested, hidden {n}": sub("<sequence>", t + "<sequence>") for n, t in {
        "in a value": '<a b="/>">' * 400 + "</a>" * 400, "in a value ''": "<a b='\"/>'>" * 400 + "</a>" * 400,
        "in a comment": "<!-- </ </ </ </ -->" * 200 + NEST, "in a CDATA": "<![CDATA[</a></a></a></a>]]>" * 100 + NEST,
        "in a <? ?>": "<? </ </ </ </ ?>" * 200 + NEST, "after a <?>": "<?></a></a></a></a>?>" * 100 + NEST,
        "by a </a/>": "<a></a/>" * 400 + "</a>" * 400}.items()},
    "nested, hidden before the cells": wrap(["<? </ </ </ </ ?>" * 200] + [cells[0].replace("<sequence>", NEST + "<sequence>", 1)] + cells[1:]),
    "no text": b"", "words": b"hello " * 900, "zeros": bytes(4000), "a <cell in no session": cells[0].encode() * 4 + b"<",
}
before = (u.cell(T), u.engine(T), u.dump(UNDO), u.cell(IDLE), pools(), mem)
wrong = {}
for n, data in bad.items():
    r0, r = u.seq_load(T, data, "bad.seq"), u.finish()
    now = (u.cell(T), u.engine(T), u.dump(UNDO), u.cell(IDLE), pools(), (u.r32(fwrig.TOP), u.r32(fwrig.LOW)))
    if r["status"] != BAD or r["name"] != "bad.seq" or now != before or u.state():
        wrong[n] = (STAT[r["status"]], now == before)
check(f"{len(bad)} files that are not one of ours, cut or out of range: refused, nothing touched", not wrong, wrong)
r = u.seq_load(T, None, "gone.seq"), u.finish()
check("a file that is not there: the card's error", r[1]["status"] == CARD)
r0, r = u.seq_load(T, files["pads"], "pads.seq"), u.finish()
check("a good one after all of them", r["status"] == OK and u.cell(T) == u.cell(CELLS["pads"]), diff(u.cell(T), u.cell(CELLS["pads"])))

# ------------------------------------------------------------------------------------------------ what the exchange costs
def cost():
    """the audio task: instructions inside sf_wrap at each call, and how deep its stack goes"""
    from unicorn.arm_const import UC_ARM_REG_LR
    w, back, n, calls = u.S["sf_wrap"] & ~1, [0], [0], []

    def block(uc, a, sz, d):
        if a == w:
            back[0], n[0] = uc.reg_read(UC_ARM_REG_LR) & ~1, 0
        elif a == back[0]:
            calls.append(n[0])
            back[0] = 0
        if back[0]:
            n[0] += sum(1 for _ in seqrig._md.disasm_lite(bytes(uc.mem_read(a, sz)), a))
    sp = u.s.audio_sp - 0x40

    def deep():
        """bytes of the audio task's stack used since it was painted"""
        b = bytes(u.uc.mem_read(sp - 0x1000, 0x1000))
        u.uc.mem_write(sp - 0x1000, b"\xA5" * 0x1000)
        return 0x1000 - next((i for i, x in enumerate(b) if x != 0xA5), 0x1000)
    u.seq_load(T, doc(OLD))
    u.finish()
    u.play([T, (1, 1)])
    u.uc.hook_add(UC_HOOK_BLOCK, block)
    u.uc.ctl_flush_tb()
    deep()
    u.step(200)
    idle, d0 = max(calls), deep()
    calls.clear()
    r0, r = u.seq_load(T, files["cc"]), u.finish()
    return idle, max(calls), d0, deep(), r["status"]


sys.stdout.flush()
idle, land, d0, d1, st = forked(cost)
print(f"   sf_wrap: {idle} instructions at a loop's start with nothing waiting, {land:,} for an exchange; audio stack {d0} -> {d1} B")
check("the exchange: under 6,000 instructions, once (a block has about a million cycles), 60 when nothing waits; the audio task's stack no deeper",
      st == OK and idle <= 60 and land < 6000 and d1 <= d0, (idle, land, d0, d1))

# ------------------------------------------------------------------------------------------------ the biggest, and no room
big = [lay(K(1, notestepcount=256), [note(i % 256, pitch=30 + i % 60, vel=60, off=i * 7 % 900) for i in range(511)]) for _ in range(4)]
BIG = doc(big)


def biggest():
    u.play([T, (1, 1)])
    u.step(4)
    base = []
    with Count(u) as c:
        for _ in range(24):
            u.step()
            base.append(c.take())
        rows = []
        low = [mem[0]]
        h = u.uc.hook_add(fwrig.UC_HOOK_MEM_WRITE, lambda uc, a, ad, z, v, d: low.append(v & 0xFFFFFFFF), begin=fwrig.TOP, end=fwrig.TOP + 3)
        r0 = u.seq_load(T, BIG, "big.seq")
        c.take()
        u.gui("sl_busy")
        r = u.finish(2500, each=lambda i: rows.append((u.state(), c.take())))
        u.uc.hook_del(h)
        for _ in range(80):
            u.step()
            rows.append((u.state(), c.take()))
    m = lambda k, q: max(x.get(k, 0) for x in q)  # noqa: E731
    return dict(r0=r0, r=r, gui0=m("gui", base), gui=[(s, x.get("gui", 0)) for s, x in rows], disk=[x.get("disk", 0) for _, x in rows], audio0=m("audio", base),
                audio=[x.get("audio", 0) for _, x in rows], low=mem[0] - min(low), n=[len(p[4]) for p in u.engine(T)[0]],
                same=sorted(sum((p[4] for p in u.engine(T, True)[0]), [])) == sorted(sum((x[1] for x in u.cell(T, True)), [])), state=u.state())


sys.stdout.flush()
d = forked(biggest)
frames = [x for x in d["gui"] if x[1] > 0]
top = sorted(((g, s) for s, g in frames), reverse=True)[:6]
print(f"   {len(BIG):,} bytes: disk at most {max(d['disk']):,} a pass, {d['low']:,} B of heap; GUI frame {d['gui0']:,} before, at most "
      f"{top} (instructions, state); audio block {d['audio0']:,}, then at most",
      {st: max(a for a, g in zip(d["audio"], d["gui"]) if g[0] == st) for st in {g[0] for g in d["gui"]}})
check("the biggest file (4 x 511 notes): loaded whole", d["r"]["status"] == OK and d["n"] == [511] * 4 + [0] * 4 and d["same"] and d["state"] == 0, (d["r"], d["n"]))
heavy = max(a for a, g in zip(d["audio"], d["gui"]) if g[0])
check("... no pass of the disk task over 12 M instructions, no GUI frame over 400,000 (a full redraw takes 1.17 M), no audio block heavier by "
      "more than 30,000 while it goes in", max(d["disk"]) < 12_000_000 and sorted((g for s_, g in d["gui"] if s_ and g < 1_100_000))[-1] < 400_000
      and heavy < d["audio0"] + 30_000, (max(d["disk"]), top, heavy - d["audio0"]))

room = {}
before = (u.cell(T), u.engine(T), u.dump(UNDO))
lo, hi = 0, mem[0] - mem[1]
real = u.r32(fwrig.TOP)
low = u.r32(fwrig.LOW)
for free in (0x100, 0x4000, 0x8000, 0xC000, 0x10000, 0x20000, 0x40000):
    u.e.w32(fwrig.TOP, low + free)
    r0, r = u.seq_load(T, BIG, "big.seq"), u.finish()
    u.e.w32(fwrig.TOP, real)
    room[free] = STAT[r["status"]]
check("too little memory for its notes: said, nothing touched, nothing hangs", set(room.values()) == {"ROOM"} and (u.cell(T), u.engine(T), u.dump(UNDO)) == before
      and u.r32(fwrig.TOP) == real, room)
for name, at in (("the engine's", 0x24047300), ("the project's", APP + 0x1840 + 0x7240), ("UNDO's", APP + 0xE97C)):
    n = u.r32(at)
    u.e.w32(at, 0x4000 - 600)
    r0, r = u.seq_load(T, BIG, "big.seq"), u.finish()
    u.e.w32(at, n)
    check(f"{name} note pool nearly full: said before anything is posted, nothing touched", r["status"] == ROOM and (u.cell(T), u.engine(T), u.dump(UNDO)) == before
          and u.state() == 0, r)
end()
