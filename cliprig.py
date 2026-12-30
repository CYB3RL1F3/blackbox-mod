"""The .clip tests' shared rig (test_clipfile*.py): the whole firmware (fwrig.Sim) with a project that has a pad of every
kind (test_liverec_snd.py's own head: its boot, its project(), its takes), and a .clip saved and loaded as the unit does
it: sl_save / sl_load on the GUI task, the disk task's command, cf_frame once a GUI frame, the note at the bar from the
audio task. Only the screens' part (slu_frame) is left out: the results are taken here."""
import collections
import os
import pickle
import re
import struct
import sys
import time

sys.path.insert(0, os.getcwd())
_src = open("test_liverec_snd.py").read()
_head = _src[:_src.index("# ------------------------------------------------------------------------------------------------ hooks\n")]
exec(compile(_head, "test_liverec_snd.py (its head)", "exec"), globals())
import numpy as np  # noqa: E402
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
from unicorn import UC_HOOK_BLOCK  # noqa: E402

APP, DISK, ENG = fwrig.APP, fwrig.DISK_OBJ, fwrig.ENGINE    # noqa: F821
OK, WAIT, BUSY, ROOM, CARD, FULL, BAD, WAV, ZONES = range(9)
STAT = "OK WAIT BUSY ROOM CARD FULL BAD WAV ZONES".split()
KEY_TAG = 0x080CFBA4
HAVE = "sl_load" in e.sym and "cf_tick" in e.sym            # noqa: F821  (2.7 has neither)
if HAVE:
    e.stub(sym("slu_frame"))                                # noqa: F821
e.stub(0x0804C714)                                          # noqa: F821  the GUI's stop-all: here only the rig's faked card change sends it
uc.ctl_flush_tb()                                           # noqa: F821
RES = SCR + 0xE00                                           # noqa: F821

_md, _nc, CNT = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}, collections.Counter()


def _onb(u, a, sz, _):
    k = _nc.get((a, sz))
    if k is None:
        k = _nc[(a, sz)] = sum(1 for _ in _md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    CNT["n"] += k


def counted(f, *a):
    h = uc.hook_add(UC_HOOK_BLOCK, _onb)                    # noqa: F821
    uc.ctl_flush_tb()                                       # noqa: F821
    CNT.clear()
    r = f(*a)
    uc.hook_del(h)                                          # noqa: F821
    uc.ctl_flush_tb()                                       # noqa: F821
    return r, CNT["n"]


# ---- the app's side
def cstr(a, n=256):
    return bytes(uc.mem_read(a, n)).split(b"\0")[0]         # noqa: F821


def pad_cell(rc):
    return APP + 0x1840 + rc[1] * 0x30 + rc[0] * 0xF0


def pad_status(rc):
    a = APP + 0x8A88 + rc[0] * 0x78 + rc[1] * 0x18
    b = bytes(uc.mem_read(a, 0x18))                         # noqa: F821
    return dict(src=struct.unpack_from("<I", b)[0], play=b[8], muted=b[0xD])


def store_dump(a):
    en, n = w32(a + 4), r16(a + 0xA)                        # noqa: F821
    return e.r8(a + 8), {struct.unpack("<HHi", bytes(uc.mem_read(en + 8 * i, 8)))[0]:       # noqa: F821
                         struct.unpack("<HHi", bytes(uc.mem_read(en + 8 * i, 8)))[2] for i in range(n)}   # noqa: F821


def cell_dump(a):
    """a pad cell: type, settings, MOD slots, WAV name, slices"""
    typ, ent = store_dump(a)
    ms, mn = w32(a + 0x10), r16(a + 0x14)                   # noqa: F821
    mods = [struct.unpack("<iHHhH", bytes(uc.mem_read(ms + 12 * i, 12)))[:4] for i in range(mn)] if ms else []   # noqa: F821
    s0 = w32(a + 0x18)                                      # noqa: F821
    sp, sn = w32(a + 0x28), w32(a + 0x2C)                   # noqa: F821
    return dict(type=typ, ent=ent, mods=mods, name=cstr(s0) if s0 else b"",
                slices=[w32(sp + 4 * i) for i in range(sn & 0xFFFF)] if sp else [])   # noqa: F821


def zones(rc=None):
    """the project's zones: [(slot, name, settings)], of one pad or all"""
    out = []
    for i in range(0x240):
        a = APP + 0x3078 + i * 0x28
        nm = cstr(w32(a + 0x10))                            # noqa: F821
        if nm:
            ent = store_dump(a)[1]
            if rc is None or (ent[0xE8], ent[0xE9]) == rc:
                out.append((i, nm, ent))
    return out


def mem():
    return w32(fwrig.TOP), w32(fwrig.LOW)                   # noqa: F821


def lane_states():
    pool = w32(ST)                                          # noqa: F821
    return [e.r8(pool + 32 + k * 128 + 9) for k in range(16)] if pool else [0] * 16   # noqa: F821


# ---- sound: every audio block's buses (those run while the GUI waits in a call too) and the clock at its start
BUS = [w32(ENG + 0x8FE4 + 4 * i) for i in range(8)]         # noqa: F821
ROWS, POSL = [], []
_ab1 = s.audio_block                                        # noqa: F821
KEEP = {"rows": True}


def _ab2(*a, **k):
    if KEEP["rows"]:
        POSL.append(pos())                                  # noqa: F821
    r = _ab1(*a, **k)
    if KEEP["rows"]:
        ROWS.append(b"".join(bytes(uc.mem_read(x, 512)) for x in BUS) + s.out())   # noqa: F821
    return r


s.audio_block = _ab2                                        # noqa: F821


def bus_f(rows, *which):
    """(blocks, 128) of the buses named (0..7), side by side"""
    return np.stack([np.concatenate([np.frombuffer(o[512 * i:512 * i + 512], dtype="<f4") for i in which]) for o in rows])


def step(n=1, gui=True):
    for _ in range(n):
        assert s.step(gui=gui), s.b.crashes                 # noqa: F821


def note(rc, on=True, n=60, v=100):
    assert s.pad_msg(0x42 if on else 0x43, rc[0], rc[1], n, v)[0]   # noqa: F821


# ---- the feature
def _str(at, t):
    uc.mem_write(SCR + at, t.encode() + b"\0")              # noqa: F821
    return SCR + at                                         # noqa: F821


def pid(rc):
    return rc[0] << 4 | rc[1]


def result():
    if not tcall(sym("sl_result"), RES):                    # noqa: F821
        return None
    b = bytes(uc.mem_read(RES, 0x108))                      # noqa: F821
    return dict(kind=b[0], op=b[1], status=b[2], id=struct.unpack_from("<H", b, 4)[0],
                more=struct.unpack_from("<H", b, 6)[0], name=b[8:].split(b"\0")[0])


def finish(limit=400, each=None):
    """steps until the request ends -> its result"""
    for i in range(limit):
        r = result()
        if r:
            return r
        if each:
            each(i)
        step()
    raise AssertionError("no result")


def save(rc, stem="x", folder="0:\\Clips"):
    r = tcall(sym("sl_save"), 0, pid(rc), _str(0x900, folder), _str(0xA00, stem), 1)   # SL_KEEP  # noqa: F821
    if r != WAIT:
        return r, None
    r = finish()
    return r["status"], s.card.written.pop((folder + "\\" + r["name"].decode()).encode(), None)   # noqa: F821


def load_start(rc, data, name="x.clip"):
    """the file on the card and LOAD pressed -> what sl_load said"""
    if data is not None:
        s.card.files[name.lower()] = data                   # noqa: F821
    return tcall(sym("sl_load"), 0, pid(rc), _str(0x900, "0:\\Clips\\" + name))      # noqa: F821


def load_clip(rc, data, name="x.clip", each=None):
    r = load_start(rc, data, name)
    return dict(status=r) if r != WAIT else finish(each=each)


def waiting(rc):
    return tcall(sym("cf_waiting"), pid(rc))                # noqa: F821


# ---- project and clip text
def cellsub(x, rc, f):
    m = re.search(rf'<cell row="{rc[0]}" column="{rc[1]}" layer="0".*?</cell>', x, re.S)
    return x.replace(m.group(0), f(m.group(0)))


def setp(c, **kw):
    """settings of a <cell> (or a .clip) text"""
    b = isinstance(c, bytes)
    c = c.decode("utf-8") if b else c
    for k, v in kw.items():
        c, n = re.subn(rf'(?<=[ "]){k}="[^"]*"', f'{k}="{v}"', c, count=1)
        if not n:
            c = c.replace("<params ", f'<params {k}="{v}" ', 1)
    return c.encode() if b else c


def with_take(c, t=0xC8, take=None, slot=1):
    """a clip with a LIVE REC take on target t"""
    take = take or take20(t)                                # noqa: F821
    return c.replace(b"<slices", b'<modsource dest="' + NAME[t].encode() + b'" src="' + take.encode() +   # noqa: F821
                     b'" slot="%d" amount="1000"/>\n            <slices' % slot, 1)


def sine(frames, hz, amp=16000):
    a = (np.sin(2 * np.pi * hz * np.arange(frames) / 48000 + 0.5) * amp).astype("<i2")
    pcm = np.stack([a, a], 1).tobytes()
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 2, 48000, 48000 * 4, 4, 16)
    body = b"WAVE" + fmt + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


def play(on=True):
    """PLAY from the start, no count-in / STOP (the rig holds stock's own stop off while it plays: the faked card)"""
    e.stubs.pop(TRANSPORT_STOP, None)                       # noqa: F821
    uc.ctl_flush_tb()                                       # noqa: F821
    s.call(0x08052010, CLK, on="audio")                     # noqa: F821
    step()
    if on:
        uc.mem_write(CLK + 0x128D4, b"\0")                  # noqa: F821
        e.stub(TRANSPORT_STOP)                              # noqa: F821
        uc.ctl_flush_tb()                                   # noqa: F821
        s.call(0x08051EB8, CLK, on="audio")                 # noqa: F821
        step()
    assert e.r8(CLK + 0x38) == int(on)                      # noqa: F821


def forked(fn, *a, **k):
    """fn in a child of this process, from the state here -> what it returned"""
    r, w = os.pipe()
    p = os.fork()
    if not p:
        os.close(r)
        try:
            d = fn(*a, **k)
        except BaseException as x:   # noqa: BLE001
            import traceback
            d = ("DIED", repr(x), traceback.format_exc())
        with os.fdopen(w, "wb") as f:
            f.write(pickle.dumps(d))
        os._exit(0)
    os.close(w)
    with os.fdopen(r, "rb") as f:
        d = f.read()
    os.waitpid(p, 0)
    d = pickle.loads(d)
    assert not (isinstance(d, tuple) and d and isinstance(d[0], str) and d[0] == "DIED"), d[2]
    return d


def finish_file(name):
    log(f"\n{name}: {'FAILED ' + ', '.join(FAILS) if FAILS else 'all checks pass'} ({time.time() - T0:.0f} s)")   # noqa: F821
    sys.exit(1 if FAILS else 0)                             # noqa: F821
