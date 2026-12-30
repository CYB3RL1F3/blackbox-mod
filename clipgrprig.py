"""The .clipgrp tests' shared rig (test_clipgrp*.py): cliprig.py's (the whole firmware, a project with a pad of every kind,
noise in RAM, FZ + DN) and the Pads page's own save and load: sl_save / sl_load of the 16 pads, the disk task's passes, cg_frame
once a GUI frame, the notes at the bar from the audio task."""
from cliprig import *   # noqa: F401,F403
import cliprig as K

CLIPS = 2                                                 # saveload.h SL_K_CLIPS
SOME = 10
STAT = "OK WAIT BUSY ROOM CARD FULL BAD WAV ZONES EXISTS SOME".split()
HAVE = "cg_late" in e.sym                                 # noqa: F821  (2.9 has none of it)
CG = 0x1000                                               # SL_CLIPS: struct cg's phase, full, give, lanes
IDLE, BEGIN, FADE, CLOSE, TAKES, PUT, READ = range(7)
ALLP = [(r, c) for r in range(4) for c in range(4)]


def need(name):
    if not HAVE:
        check("the firmware can save and load the Pads page", False, "no cg_late")   # noqa: F821
        K.finish_file(name)


def cg():
    a = w32(J3 + 8) + CG                                  # noqa: F821
    return dict(zip(("phase", "full", "give", "lanes"), bytes(uc.mem_read(a, 4))))   # noqa: F821


def gsave(stem="g", folder="0:\\Clips"):
    r = tcall(sym("sl_save"), CLIPS, 0, K._str(0x900, folder), K._str(0xA00, stem), 1)   # noqa: F821
    if r != WAIT:                                         # noqa: F821
        return r, None
    r = K.finish()
    return r["status"], s.card.written.pop((folder + "\\" + r["name"].decode()).encode(), None)   # noqa: F821


def gstart(data, name="x.clipgrp"):
    if data is not None:
        s.card.files[name.lower()] = data                 # noqa: F821
    return tcall(sym("sl_load"), CLIPS, 0, K._str(0x900, "0:\\Clips\\" + name))   # noqa: F821


def gload(data, name="x.clipgrp", each=None, limit=1500):
    r = gstart(data, name)
    return dict(status=r) if r != WAIT else K.finish(limit, each)   # noqa: F821


def sends(rc):
    """the pad's FX 3 and FX 4 sends (a setting per pad in the FX cells)"""
    p = s.call(sym("fx34_send_id"), pidx(rc))[1]          # noqa: F821
    return tuple(K.store_dump(K.APP + 0x2FC0 + 0x18 * r)[1][p] for r in (3, 4))


def set_sends(rc, a, b):
    s.call(sym("fx34_send_set"), pidx(rc), 0, a), s.call(sym("fx34_send_set"), pidx(rc), 1, b)   # noqa: F821


def grid():
    """what the app holds of the 16 pads: cells, zones, sends (a take's slot by its text: test_clipgrp.py)"""
    out = {}
    for rc in ALLP:
        d = K.cell_dump(K.pad_cell(rc))
        d["mods"] = [m if m[1] & 0xE000 != 0x2000 else (m[0], "LREC", m[2], m[3]) for m in d["mods"]]
        out[rc] = d, sends(rc)
    return out, K.zones()


def cells(d):
    """a .clipgrp's <cell>s"""
    return re.findall(r"<cell .*?</cell>", d.decode("utf-8-sig"), re.S)   # noqa: F821


def wrap(cs):
    return b"\xef\xbb\xbf" + ('<?xml version="1.0" encoding="UTF-8"?>\n<document>\n<session version="2">\n' + "\n".join(cs)
                              + "\n</session>\n</document>\n").encode()


def sub(d, rc, f):
    """pad rc's <cell> of a .clipgrp changed"""
    cs = cells(d)
    i = rc[0] * 4 + rc[1]
    assert cs[i].startswith(f'<cell row="{rc[0]}" column="{rc[1]}" layer="0"')
    cs[i] = f(cs[i])
    return wrap(cs)


def psave(label="savexml"):
    """the project as the unit saves it: this build's savexml on the app's own cells (fwrig's save_project: the load block's)"""
    a1, a2 = w32(DISK + 0x2B0), w32(DISK + 0x2B4)         # noqa: F821
    path = b"0:/Projects/Boot/preset.xml"
    uc.mem_write(SCR + 0x100, path + b"\0")               # noqa: F821
    ok, r = s.call(sym("savexml"), SCR + 0x100, a1, a2, APP + 0x1840, on="disk", count=2_000_000_000, stage=label)   # noqa: F821
    assert ok and r == 1
    return s.card.written.pop(path, b"")                  # noqa: F821


# ---- grids that sound
LONG = 48000 * 8
KIND = dict(PADS)                                         # noqa: F405
at_rc = lambda c, rc: re.sub(r'row="\d" column="\d"', f'row="{rc[0]}" column="{rc[1]}"', c, count=1)   # noqa: E731, F821
SEQ_HITS, MINE = [], []


def grid_of(raw, wav, bus=2, **more):
    """a .clipgrp `raw` whose 12 pads sound for good, each kind as it does, on output `bus`: WAV `wav`, a Clip bar.wav"""
    d = raw
    for rc, kind in KIND.items():
        p = dict(outputbus=bus, fx1send=0, fx2send=0, res=0, dualfilcutoff=0, envattack=0, envsus=1000, envrel=0, samtrigtype=0, gaindb=-12000)
        if kind in ("Sample", "Granular", "Multi"):
            p["loopmode"] = 1
        if kind in ("Sample", "Granular", "Slicer"):
            p.update(samlen=LONG, loopend=LONG)
        if kind == "Slicer":
            p["loopmodes"] = 1
        if kind == "Clip":
            p["quantsize"] = 3
        p.update(more)
        d = sub(d, rc, lambda c: K.setp(c, **p).replace("s.wav", wav if kind != "Clip" else "bar.wav"))
        if kind == "Slicer":                              # one slice, 8 seconds long
            d = sub(d, rc, lambda c: re.sub(r"<slices>.*?</slices>", '<slices><slice pos="0"/></slices>', c, flags=re.S))   # noqa: F821
    return d


def none_of(raw):
    """16 empty pads: (3, 3)'s cell"""
    return wrap([at_rc(cells(raw)[15], rc) for rc in ALLP])


def seqxml(rc, notes, **p):
    d = dict(notesteplen=10, notestepcount=16, dutycyc=1000, quantsizeseq=1, dispmode=0, seqpadmapdest=0, seqplayenable=0, activeseqlayer=0,
             midioutchan=0, seqstepmode=1, midiseqcellchan=0)
    d.update(p)
    chan = lambda c: f'chan="{c}" ' if c else ""   # noqa: E731
    ev = "".join(f'<seqevent step="{st}" {chan(ch)}type="note" strtks="{st * 960}" pitch="{pi}" lencount="1" lentks="960" velocity="100"/>\n'
                 for st, ch, pi in notes)
    return (f'<cell row="{rc[0]}" column="{rc[1]}" layer="1" seqsublayer="0" type="noteseq">\n<params ' +
            " ".join(f'{k}="{v}"' for k, v in d.items()) + f'/>\n<sequence>\n{ev}</sequence>\n</cell>')


def project_with(x, d, seqs):
    """project x with a .clipgrp's cells for its pads and zones, and sequences"""
    x = re.sub(r' *<cell [^>]*type="asset">.*?</cell>\n', "", x, flags=re.S)   # noqa: F821
    cs = cells(d)
    for c, rc in zip(cs, ALLP):
        x = K.cellsub(x, rc, lambda _: c)
    x = x.replace("</session>", "\n".join(cs[16:]) + "\n</session>")
    for rc, q in seqs.items():
        x, k = re.subn(rf'<cell row="{rc[0]}" column="{rc[1]}" layer="1" seqsublayer="0" type="noteseq">.*?</cell>', lambda _: q, x, flags=re.S)   # noqa: F821
        assert k == 1
    return x


def playing(x, d, seqs, quiet=(), more=0):
    """that project loaded, the transport on, its sequences and every pad with something but `quiet` sounding, 40 blocks and `more`
    after the bar they started at"""
    load(project_with(x, d, seqs).encode())               # noqa: F405
    s.settle(10)                                          # noqa: F405
    K.KEEP["rows"] = False
    step(310, gui=False)                                  # noqa: F405  (the rig's own faked stop-all comes some 320 blocks after a load)
    K.KEEP["rows"] = True
    K.play()
    step(4, gui=False)                                    # noqa: F405
    align(3650)                                           # noqa: F405  (16 blocks before the bar at 3840)
    for rc in seqs:
        tcall(0x0804C59C, ENG, 0x10000 | rc[0] << 8 | rc[1], 0xBE, 1, 0, 0)   # noqa: F405
    for rc in KIND:
        if rc not in quiet:
            note(rc)                                      # noqa: F405
    step(52 + more, gui=False)                            # noqa: F405
    step(4)                                               # noqa: F405
    got = [rc for rc in ALLP if K.pad_status(rc)["play"]]
    ROWS.clear(), SEQ_HITS.clear(), MINE.clear()          # noqa: F405
    return got


def watch():
    """SEQ_HITS: the notes the sequences send (block, r1, r2); MINE: the notes cf_tick posts at a bar (block, sample, pad)"""
    uc.hook_add(UC_HOOK_CODE, lambda u, a, z, _: SEQ_HITS.append((len(ROWS), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2))),   # noqa: F405
                begin=0x0805CEF4, end=0x0805CEF4)
    lo, hi = sym("cf_tick"), sym("cf_tick") + 0x400       # noqa: F405

    def post(u, a, sz, _):
        if lo <= (u.reg_read(UC_ARM_REG_LR) & ~1) < hi:   # noqa: F405
            MINE.append((len(ROWS),) + struct.unpack("<4I", u.mem_read(u.reg_read(UC_ARM_REG_R1), 16))[1:3])   # noqa: F405

    uc.hook_add(UC_HOOK_CODE, post, begin=0x080518DC, end=0x080518DC)   # noqa: F405
    uc.ctl_flush_tb()                                     # noqa: F405


def over(new, n, at=4, limit=900):
    """a .clipgrp loaded over what plays -> the blocks its phases began at, how it ended, what was heard up to block n"""
    ph, res = {}, None
    step(at)                                              # noqa: F405
    r = gstart(new)
    assert r == WAIT, r                                   # noqa: F405
    while len(ROWS) < n or not (res or len(ROWS) > limit):   # noqa: F405
        step(gui="end" not in ph or len(ROWS) % 4 == 0)   # noqa: F405
        q = cg()["phase"]
        if q:
            ph.setdefault(q, len(ROWS))                   # noqa: F405
        elif ph:
            ph.setdefault("end", len(ROWS))               # noqa: F405
        res = res or K.result()
    return dict(ph=ph, res=res and STAT[res["status"]], full=res, rows=list(ROWS), hits=list(SEQ_HITS), mine=list(MINE),   # noqa: F405
                crash=list(s.b.crashes), pos=pos())       # noqa: F405


bits = lambda rows: np.stack([np.where((w := np.frombuffer(o[:4096], dtype="<u4")) == 0x80000000, 0, w) for o in rows])   # noqa: E731, F405
