"""The big projects' tests' shared rig (test_bigproj*.py, src/bigproj.c): seqrig.py's unit (the whole firmware: boot, the
three tasks), projects of every kind of <cell> written here, a load forced into pieces, and everything the firmware holds
in RAM compared byte for byte between two loads of one file."""
import base64
import os
import random
import re
import select
import struct
import subprocess

import numpy as np
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R5, UC_ARM_REG_SP

import cardrig
import fwrig
from seqrig import *  # noqa: F401,F403
from seqrig import HEAD, Unit, cexpr, project

REGISTRY, HEAP_TOP, PERM_LOW = 0x2401F4FC, 0x24000088, 0x2400008C
LOADER, LOADER_END = 0x08096AD8, 0x08096C94
HANG = 0x0808A37C


class Big(Unit):
    """force: 0 a load as it comes; X: the file is taken for one that does not fit, and the heap for one with at most X
    bytes free (src/bigproj.c room(): its first look says next to nothing, the others no more than X)"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._watch()

    def _watch(self):
        self.force, self.looks, self.pieces, self.answers = 0, 0, [], []
        self.has = "bp_open_b2" in self.S
        hook = lambda at, fn: self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: fn(), begin=at, end=at)  # noqa: E731,F405
        hook(LOADER, self._start)
        hook(LOADER_END, self._end)
        if self.has:
            self.room_at = self.b2static("room")
            self.parse_at = self.b2static("parse")
            self.e.stubs[self.room_at] = self._room
            hook(self.parse_at, lambda: self.pieces.append(0))
        self.uc.ctl_flush_tb()

    def b2static(self, name):
        """a static of bigproj.c: its place in the object, from bp_open_b2's in both"""
        out = subprocess.run(["arm-none-eabi-nm", "out/obj/bigproj.o"], capture_output=True, text=True, check=True).stdout
        at = {l.split()[-1]: int(l.split()[0], 16) for l in out.splitlines() if len(l.split()) == 3}
        return (self.S["bp_open_b2"] & ~1) - (at["bp_open_b2"] & ~1) + (at[name] & ~1)

    def _start(self):
        self.looks, self.pieces = 0, []

    def _end(self):
        self.answers.append(self.uc.reg_read(UC_ARM_REG_R5))
        lo, hi = self.r32(PERM_LOW), self.r32(HEAP_TOP)                       # free memory: what a tree leaves there is no
        self.uc.mem_write(lo, bytes(hi - lo))                                 # difference (a block taken next is not cleared)

    def _room(self):
        n = max(0, self.r32(HEAP_TOP) - self.r32(PERM_LOW))
        self.looks += 1
        if self.force:
            n = 1000 if self.looks == 1 else min(n, self.force)
        self.e.ret(n)

    def free(self):
        return self.r32(HEAP_TOP) - self.r32(PERM_LOW)

    def open(self, xml, steps=60, gui=1):
        """the project asked for as the Projects screen does -> (the loader's answers, the documents it was read from)"""
        self.answers.clear()
        self.e.stubs.pop(TRANSPORT_STOP, None)  # noqa: F405
        self.uc.ctl_flush_tb()
        assert self.s.request_load(xml)[0]
        self.step(steps, gui)
        return list(self.answers), len(self.pieces)

    def find(self):
        """the engine's sequences by their place (seqrig.py engine())"""
        self.eng = self.r32(ENGINE + 0x9A74)  # noqa: F405
        self.seq, o = {}, self.r32(self.eng + 0xFC08)
        while o:
            i = self.r32(o + 0x18)
            if i & ~0x303 == 0x10000:
                self.seq[(i >> 8 & 3, i & 3)] = o
            o = self.r32(o + 0x10)
        self.name = {a: k for k, a in self.seq.items()}

    def sound(self, blocks=200):
        """PLAY from the start, no count-in -> every byte the three outputs get, and how much of it is not silence"""
        eng = self.r32(ENGINE + 0x9A74)  # noqa: F405
        self.uc.mem_write(eng + 0x128D4, b"\0")
        assert self.s.call(0x08051EB8, eng, on="audio")[0]
        self.e.stub(TRANSPORT_STOP)  # noqa: F405   (the rig's faked card change stops everything once)
        self.uc.ctl_flush_tb()
        out = b""
        for _ in range(blocks):
            self.step()
            out += self.s.out()
        return out

    def said(self):
        """the lines of a message, on the glass or on their way there (saveload_ui.c struct ui: lines, big, line[])"""
        st = self.r32(self.s.call(self.S["j3_block"])[1] + cexpr("J3_SL"))
        text = bytes(self.uc.mem_read(st + 0x300, 0x400)) if st else b""
        at = text.find(b"Project not")
        return None if at < 0 else tuple(text[at + 53 * i:].split(b"\0")[0].decode() for i in range(2))

    def ram(self):
        """everything in RAM but free memory and what no task reads again: {(address, bytes)}"""
        out = {}
        for a, n in ((0x20000000, 0x20000), (0x24000000, 0x60000), (0x30000000, 0x48000), (0x38000000, 0x10000), (0x38800000, 0x1000)):
            out[a] = np.frombuffer(bytes(self.uc.mem_read(a, n)), np.uint32).copy()
        saved = self.uc.context_save()
        for h in fwrig.THREAD_HANDLES:            # below a task's stack pointer: nothing
            tcb = self.r32(h)
            base, top = self.r32(tcb + 0x30), self.r32(tcb)
            for t in self.s.tasks.values():
                self.uc.context_restore(t["ctx"])
                at = self.uc.reg_read(UC_ARM_REG_SP)
                top = at if base <= at <= top + 0x44 else top
            for a in out:
                if a <= base < a + 4 * len(out[a]):
                    out[a][(base - a) // 4:(top - a) // 4] = 0
        self.uc.context_restore(saved)
        lo, hi = self.r32(PERM_LOW), self.r32(HEAP_TOP)
        out[0xC0000000] = np.frombuffer(bytes(self.uc.mem_read(0xC0000000, (lo - 0xC0000000) & ~3)), np.uint32)
        out[hi] = np.frombuffer(bytes(self.uc.mem_read(hi, 0xC4000000 - hi)), np.uint32)
        return out


class Booted(Big):
    """the same, switched on with this card in it: stock's own FatFs on a card in memory (cardrig.py), {path: bytes}"""

    def __init__(self, files, image=None):  # noqa: super().__init__ boots without one
        self.s = s = fwrig.Sim(image or fwrig.IMAGE, True, {})
        assert s.ok, s.b.crashes
        self.e, self.uc, self.S = s.e, s.uc, s.e.sym
        self.uc.mem_map(SCR, 0x10000)  # noqa: F405
        self.card = cardrig.RealCard(s, files)
        self.log, self.hooked = [], False
        self._watch()

    def project(self):
        """the project the app has"""
        at = self.r32(fwrig.DISK_OBJ + 0x394)
        return self.e.cstr(at) if at else ""


def differs(a, b):
    """-> [(address, words)] of what two ram()s do not share"""
    if a.keys() != b.keys() or any(len(a[k]) != len(b[k]) for k in a):
        return [("sizes", {hex(k): len(v) for k, v in a.items()}, {hex(k): len(v) for k, v in b.items()})]
    out = []
    for k in a:
        d = np.nonzero(a[k] != b[k])[0]
        if len(d):
            cut = np.nonzero(np.diff(d) > 8)[0]
            for s, t in zip(np.r_[0, cut + 1], np.r_[cut, len(d) - 1]):
                out.append((k + 4 * int(d[s]), int(d[t] - d[s]) + 1))
    return out


# ---- projects
def registry(u):
    """every setting: xml name -> (min, max) or a list's length"""
    reg, out = u.r32(REGISTRY), {}
    for i in range(500):
        r = reg + i * 0x1C
        if u.e.r16(r):
            typ, lst, cnt, lo, hi, xml = u.r8(r + 2), *(u.r32(r + o) for o in (8, 12, 16, 20, 24))
            sg = lambda v: v - (1 << 32) if v >> 31 else v  # noqa: E731
            if xml:
                out[u.e.cstr(xml)] = (0, cnt - 1) if typ == 5 else (sg(lo), sg(hi))
    return out


MOD = """color name1 name2 name3 wtwave wtpos wtsweep wtdecay wtdetune oscshape oscwidth oscsub oscsync oscfm oscfmratio wtunison
pfcutoff pfres pfmode pfilter pdsync pdfeedback pdsend pdpingpong chopshop slicersync lforate lfowave lfokeytrig stretch""".split()
SOURCES = "velocity midivol midipan env1 lfo1 lfo2 lfo3 key modwheel pitchbend seq1g0 seq10g1 macrox".split()
NOT = {"dispmode", "notestepcount", "seqplayenable", "cellmode"}       # (given below)


def take(rng, events=32):
    """a LIVE REC take as a modsource's src (liverec.h; test_livebench.py's)"""
    def varint(v):
        out = b""
        while v >= 0x80:
            out += bytes([v & 0x7F | 0x80])
            v >>= 7
        return out + bytes([v])
    b, pp, pb = bytes([0x11, 16]) + varint(3840) + varint(0) + varint(events), 0, 0
    for k in range(events):
        pos, bits = k * 100 + (rng.randrange(60) if k else 0), struct.unpack("<I", struct.pack("<f", round(rng.uniform(-1, 1), 4)))[0]
        d = (bits - pb + 0x80000000) % 0x100000000 - 0x80000000
        b, pp, pb = b + varint(pos - pp) + varint(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF), pos, bits
    b += struct.pack("<H", sum(b) & 0xFFFF)
    t = base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    return "lv" + "'".join(t[k:k + 448] for k in range(0, len(t), 448))


def rich(base, reg, seed=1, notes=20, zones=0, takes=0, odd=False):
    """a project with something of everything: settings anywhere in their range, the mod's own among them, slices, sources of
    every kind, takes, sequences of the four kinds with conditions, ratchets, names and EUCLID, sections, FX, the song.
    notes: a pattern's at most (4 patterns a sequence). odd: what stands between the <cell>s too"""
    rng = random.Random(seed)
    x = base.decode("utf-8-sig")

    def value(name, old):
        lo, hi = reg.get(name, (0, 1))
        return old if rng.random() < .4 or hi <= lo else str(rng.choice((lo, hi, rng.randint(lo, hi))))

    def settings(line, more=(), **kw):
        line = re.sub(r'(\w+)="(-?\d+)"', lambda m: f'{m[1]}="{kw.pop(m[1]) if m[1] in kw else m[2] if m[1] in NOT else value(m[1], m[2])}"', line)
        have = set(re.findall(r'(\w+)="', line))
        add = {k: value(k, "1") for k in more if k not in have and rng.random() < .5}
        add.update({k: v for k, v in kw.items() if k not in have})
        return line.replace("<params", "<params" + "".join(f' {k}="{v}"' for k, v in add.items()), 1)

    def sources(names, n, takes=0):
        o = []
        for k in range(n):
            src = rng.choice(SOURCES + ["midicc"] * 3)
            o.append(f'<modsource dest="{rng.choice(names)}" src="{src}" ' + (f'mchan="{rng.randrange(16)}" ccnum="{rng.randrange(128)}" '
                     if src == "midicc" else "") + f'slot="{rng.randrange(4)}" amount="{rng.randint(-1000, 1000)}"/>')
        o += [f'<modsource dest="{("fx2send", "overdrive", "envrel")[k]}" src="{take(rng)}" slot="{k}" amount="1000"/>' for k in range(takes)]
        return "\n".join(o) + "\n" if o else ""

    def cell(m):
        c, head = m.group(0), m.group(0)[:m.group(0).index(">")]
        r, col, layer = int(re.search(r'row="(\d+)"', head)[1] if "row=" in head else 0), re.search(r'column="(\d+)"', head), re.search(r'layer="(\d)"', head)
        p = re.search(r"<params[^>]*/>", c)
        if layer and layer[1] == "0" and int(col[1]) < 4 and r < 4:
            k = r * 4 + int(col[1])
            kind = k % 5                                   # Sample, Clip, Slicer, Granular, empty / Osc / Wavetable
            c = c.replace('filename="" type="samtempl"', f'filename="\\Kit\\h{k}.wav" type="sample"') if kind < 4 else c
            line = settings(p[0], MOD + [f"slicedir{i}" for i in range(2)], cellmode=kind if kind < 4 else 0)
            c = c.replace(p[0], line + "\n" + sources(["dualfilcutoff", "res", "gaindb", "fx1send", "pfcutoff", "pdsend", "panpos"], rng.randrange(5),
                                                      takes if k < 4 else 0))
            if kind == 2:
                c = c.replace("<slices/>", "<slices>" + "".join(f'<slice pos="{p_}"/>' for p_ in sorted(rng.sample(range(6000), 40))) + "</slices>")
        elif layer and layer[1] == "1":
            q, sub = r * 4 + int(col[1]), int(re.search(r'seqsublayer="(\d)"', head)[1])
            disp = (0, 1, 2, 3)[q % 4]
            line = settings(p[0], ("color", "name1", "name2", "name3", "modglide"), dispmode=disp, notestepcount=16, seqplayenable=int(q < 12),
                            **({"euclid": 1} if q in (0, 8) else {}))
            n = rng.randrange(notes // 2, notes + 1)
            ev = [note(rng.randrange(16), rng.randrange(1, 128), 0x100 | rng.randrange(16) if not disp else 0, rng.randrange(1, 4), rng.randrange(1, 128),  # noqa: F405
                       rng.choice((0, 0, rng.randrange(1, 60))), rng.choice((0, 0, 2, 4, 8)), i % 900) for i in range(n)]
            ev.sort(key=lambda t: int(re.search(r'strtks="(\d+)"', t)[1]))
            c = c.replace(p[0], line + "\n" + sources(["midiccout"], rng.randrange(2)))
            c = c.replace("<sequence/>", "<sequence>\n" + "".join(f"<seqevent {e}/>\n" for e in ev) + "</sequence>")
        elif layer and layer[1] == "2":
            c = c.replace('name=""', f'name="Part &amp; {r}"').replace(p[0], settings(p[0]))
            c = c.replace("<sequence/>", "<sequence>" + "".join(f'<seqevent row="{i // 4}" column="{i % 4}" seqsublayer="{rng.randrange(4)}"/>' for i in range(rng.randrange(6))) + "</sequence>")
        elif layer and layer[1] == "3":
            fx = {3: dict(fx3bits=8, fx3crush=500, fx3drive=300), 4: dict(fx4depth=600, fx4feedback=500)}.get(r, {})
            if fx:
                fx.update({f"fx34s{i}": rng.randrange(1000) for i in range(1, 17, 3)})
            c = c.replace(p[0], settings(p[0], ("fx1algo",), **fx) + "\n" + sources(["feedback", "decay", "delaymustime"], rng.randrange(3)))
        elif 'type="song"' in head:
            c = c.replace(p[0], settings(p[0], globtempo=137, songmode=0))
        return c
    x = re.sub(r"<cell .*?</cell>", cell, x, flags=re.S)
    if zones:
        z = "".join(f'<cell row="{i}" filename="\\Kit\\h{rng.randrange(16)}.wav" type="asset">\n<params rootnote="{rng.randrange(128)}" '
                    f'keyrangebottom="{rng.randrange(60)}" keyrangetop="{rng.randrange(60, 128)}" velrangebottom="0" velrangetop="127" '
                    f'asssrcrow="{rng.randrange(4)}" asssrccol="{rng.randrange(4)}"/>\n</cell>\n' for i in range(zones))
        x = x.replace("    </session>", z + "    </session>")
    if odd:
        bits = ['<!-- <cell row="1"> in a comment, a ">" -->', "<![CDATA[</session> <cell/> ]] ]>]]>", "<cell/>", '<other a="<cell>" b=\'"/>\'><cell row="9"/><cell row="0" column="0" layer="0"/></other>',
                "text & more", '<cell row="0" column="0" layer="0" filename="a>b/" type="samtempl"><!-- </cell> --><params gaindb="-6000"/><cell row="1" column="1" layer="0" type="sample"/></cell>',
                "<!DOCTYPE x>", "<cell\n  row='3'\tcolumn = '3' layer='0' filename='' type='samtempl'  ><params\npitch='1000'/></cell >", "\r\n\t \n"]
        n = [0]

        def between(m):
            n[0] += 1
            return m[0] + (bits[n[0] // 7 % len(bits)] if n[0] % 7 == 0 else "")
        x = re.sub(r"</cell>", between, x)
        x = x.replace("</session>", '</session>\n<session version="1"><cell row="0" column="0" layer="0" type="sample"/></session>')
        x += '<document><session><cell row="0"/></session></document>\n<!-- the end -->\n'
    return x.encode()


def side(xml, force, u=None, blocks=200):
    """one load of a file and what it leads to: (the loader's answers, the documents), RAM, the sound, the file saved again"""
    u.force = force
    got = u.open(xml)
    u.force = 0
    ram, saved = u.ram(), u.s.save_project()
    return got, ram, u.sound(blocks), saved, u.free()


def together(jobs, most=2):
    """[(function, arguments)] in children of this process, at most `most` at once -> their results, in order"""
    out, live = [None] * len(jobs), {}
    todo = list(range(len(jobs)))
    while todo or live:
        while todo and len(live) < most:
            k = todo.pop(0)
            sys.stdout.flush()  # noqa: F405
            r, w = os.pipe()
            p = os.fork()
            if not p:
                os.close(r)
                try:
                    d = jobs[k][0](*jobs[k][1])
                except BaseException:   # noqa: BLE001
                    import traceback
                    d = ("DIED", traceback.format_exc())
                with os.fdopen(w, "wb") as f:
                    f.write(pickle.dumps(d))  # noqa: F405
                sys.stdout.flush()  # noqa: F405
                os._exit(0)
            os.close(w)
            live[r] = (k, p, bytearray())
        for r in select.select(list(live), [], [])[0]:
            d = os.read(r, 1 << 20)
            if d:
                live[r][2].extend(d)
                continue
            k, p, data = live.pop(r)
            os.close(r)
            os.waitpid(p, 0)
            out[k] = pickle.loads(bytes(data))  # noqa: F405
            assert not (isinstance(out[k], tuple) and out[k] and isinstance(out[k][0], str) and out[k][0] == "DIED"), out[k][1]
    return out


def same(name, a, b, pieces):
    """the two sides of one file are one"""
    (ga, ra, sa, wa, fa), (gb, rb, sb, wb, fb) = a, b
    check(f"{name}: read as a whole ({ga[1]} pieces) and in {gb[1]} pieces, both loaded", ga == ([1], 0) and gb[0] == [1] and pieces(gb[1]), (ga, gb))  # noqa: F405
    d = differs(ra, rb)
    check(f"{name}: every byte the firmware holds is the same ({sum(4 * len(v) for v in ra.values()):,} bytes)", d == [], d[:12])  # noqa: F405
    check(f"{name}: {len(sa) // 0x1000} blocks of sound the same, and not silent", sa == sb and len(set(sa)) > 200, (len(set(sa)), next((i // 0x1000 for i, (p, q) in enumerate(zip(sa, sb)) if p != q), None)))  # noqa: F405
    check(f"{name}: saved again, the same file ({len(wa[2]):,} bytes)", wa == wb and wa[1], (len(wa[2]), len(wb[2])))  # noqa: F405
    check(f"{name}: the same memory free after it ({fa:,} bytes)", fa == fb, (fa, fb))  # noqa: F405


# ---- the two calls in the loader (patches/bigproj.py), and what the "read the file, parse it" one calls
SITES = {0x08096C86: 0x080971CC, 0x08096FA4: 0x08049F10}
CALLS = {0x080C8D5E: ("memset", 3), 0x08086534: ("f_open", 3), 0x08044404: ("halloc", 1), 0x08086866: ("f_read", 3), 0x080C8D0C: ("memcpy", 3),
         0x0804B018: ("parse", 3), 0x08044470: ("hfree", 1), 0x08086D76: ("f_close", 1), 0x08086D96: ("f_lseek", 3)}


def stock_sites(u):
    """the loader's two calls as they are in stock's image: this build's bank 2 code out of it"""
    img = open(fwrig.STOCK, "rb").read()
    for a in SITES:
        u.uc.mem_write(a, img[a - 0x08040000:a - 0x08040000 + 4])
    u.uc.ctl_flush_tb()


def calls(u, xml):
    """a load -> every call "read the file, parse it" makes, with its arguments, and the loader's answers"""
    regs, out, on = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), [], [0]  # noqa: F405

    def see(uc, a, sz, d):
        if on[0] == 1 and uc.reg_read(UC_ARM_REG_LR) >> 16 not in (0x0804, 0x0808):       # (the parser's own calls are its own)
            out.append((CALLS[a][0],) + tuple(uc.reg_read(r) for r in regs[:CALLS[a][1]]))
    hooks = [u.uc.hook_add(UC_HOOK_CODE, see, begin=a, end=a) for a in CALLS]  # noqa: F405
    hooks += [u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, v: on.__setitem__(0, v), v, begin=a, end=a) for a, v in ((0x08096C86, 1), (0x08096C8A, 2))]  # noqa: F405
    u.uc.ctl_flush_tb()
    got = u.open(xml, 3)
    for h in hooks:
        u.uc.hook_del(h)
    return out, got
