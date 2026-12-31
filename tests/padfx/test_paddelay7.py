"""2.9's projects and .clip files in 2.10 (eqx.c pf_load, padfx.c old_name): whole firmware, noise at power-on. 2.9 kept the pad
delay's Sync as "pdsync", a list of ten, and its Ping-Pong switch as "pdpingpong"; they are "pddiv", a list of seventeen, and "pdtype", the
Mode, whose first name is Off: a file with something of the delay and no Mode is an older one, its delay on. (2.10's test build: test_paddelay8.py.)
- each of the ten Syncs, Ping-Pong Off and On: the same time by its name, on Sync and PP Sync; a pad that said nothing: 1/4, Sync;
- their slots (LFO, a CC, MOD SEQ) are on the settings that took their place, the others where they were;
- the sound, notes on eight pads, is the one of the same project written in 2.10's words, sample for sample;
- saved again: the new names, none of the old; loaded again, the same; a file that has both: the new ones; numbers out of the range: held;
- a .clip made by 2.9 (below, as it wrote it), on a pad of another kind that has settings of its own: the same."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import base64
import zlib

from padfxrig import *

TEN = ["1/64", "1/32", "1/16", "1/8", "1/4", "1/2", "1 bar", "2 bar", "4 bar", "8 bar"]            # 2.9's
CLIP = zlib.decompress(base64.b85decode(b"""c-oCtJCfrz5Y6`#D(1T*k~5xh)y!_@#HpQ40s$=wH6Q@vBTBxS10Ts(a087G*X1f(Q9q!+uNzJM^~ayD-)^fqT)}y1^xH6gISvQV+z6?cx8c`ce){|}eEa(8RTv&u(BbQ+1O8q;_+-!x
r-5$rEeE9z&TMZ3dgDgLRcBGLJGd;Jr2@@XcpKi|f0p6>eK~&F*cC5svj;6m>Gs&<aJQ)J*=iN+LgjFlIkx)4!lV|btZilB7m}E^#%B?YgOdw+O4%4=S0la$q`FEW+m(Y<CCRC>b^-dz
LSX!(A_1J;EASD0jmIM)2MS3#QW`!m7ivyO1l~Mm#gs+AOeoi1ZhwnR2QPoe=rfw$HK$shh6CflE6EXz!@<O0V>m^s#Ts>QDOXUGQwB-$0Xh}@Vm@GTHUklv!e;Rp%=ujCK)+8ZA7@O^
CXm$$Sl}k=P+B+c+Bh}YAeF+&E7`131&I{2&{79*7VA`$Ee=e$xY!eQI}XOV9wsVEw?#`Rv3F(yu<L}+1}6-v>{!wpkA&DtsZ+o3-~;YySgLlau0<)<-<>TEr!VDY!Qsh#Y-gN>u7Ts|
3Kba(K%;;&^TV;0*hdl;7EFU_yuEjPle*hGV8UAfQB!xoEp`Y(9xFP?oaLE8fH}laZz3vQTp4=A8Q{bDjFVcttwx(ZOj!CvEItw-8lMR48Jlok(0he5S-lV-s{+VsB(Sr>a?iIa*$eY!
ccgR0^wJ@@n`c4-Y`_|xp9ro@=XuH_n{1J-Q+~8_(eO6Wh|jEA$Xi#hl)MzYd+~@aMv0aMC}3$%Of?dYV9T-do}9YWR@Gtk`dFhnTpxjzR?`8sx#i`s!%Hf(pU}hK1xba_Tp)tF6FsQi
2Ewe%M535yx^4lB<<S<{LVG$}sQYvaegm*I!WPQ<`;p`jHCY(X{e{^EHYq4=x{9Z!RUZ?|=e0}7jx>2fHgqbz(e=Yp=uKaeu}M>tW?Bm8y1kx{8A=t>>`W*Nius(xJ{b8i;$0@@g@DBm
qBS~C>cc-iK-f%gqT_JD&5E>=TO>5Cg7g;B(>BC+-85-K{I{PPwfIWkC610)eqn_Kt|L-4jWxvBL*%~vk6f|L;{OWDaNI}L+0>m)|Kf|j9lO)lhxCCg{}CR_p9K8(@X-H0{0+p^rDp""".replace(b"\n", b"")))
cc = lambda n, ch=0: f'midicc" mchan="{ch}" ccnum="{n}'
u = Unit()
s = u.s
was = lambda k, ping: {SYNC: SYNCS.index(TEN[k]), HOW: PPSYNC if ping else SYNCED}


def old(k, ping, more={}, slots=(), mode=0, wav=0):
    return mode, {"pdsync": k, "pdpingpong": ping, "samtrigtype": 1, "polymode": 2, **more}, list(slots), wav


# ---- the ten, On and Off
for ping in (0, 1):
    u.load(u.project({k: old(k, ping, {"pdsend": 500}, mode=k & 3, wav=k & 3) for k in range(10)}))
    got = [{**{SYNC: DEF[SYNC], HOW: DEF[HOW]}, **u.ours(k)} for k in range(10)]
    check(f"2.9's ten Syncs with Ping-Pong {'On' if ping else 'Off'}: the same times on {HOWS[was(0, ping)[HOW]]}, nothing else moved",
          got == [{**was(k, ping), SEND: 500} for k in range(10)] and all(u.vals(k) == heard([1000, 500, 0, 0, was(k, ping)[SYNC], 400, 500, was(k, ping)[HOW], 235]) for k in range(10)), got)
u.load(u.project({0: (0, {"pdsend": 500}, [], 0), 1: (0, {"pdsync": 4, "pdpingpong": 0}, [], 0), 2: old(77, 5), 3: old(-3, -1), 4: old(3, 1, {"pddiv": 9, "pdtype": 2, "pdtime": 40})}))
check("a pad that said neither, or both at 2.9's defaults: 1/4, Sync, the Mode said and nothing else", (u.ours(0), u.ours(1)) == ({SEND: 500, HOW: SYNCED}, {HOW: SYNCED}), (u.ours(0), u.ours(1)))
check("numbers no 2.9 knob could give: held to its range", (u.ours(2), u.ours(3)) == ({SYNC: 16, HOW: PPSYNC}, {SYNC: 0, HOW: SYNCED}), (u.ours(2), u.ours(3)))
check("a file with the new names too: those", u.ours(4) == {SYNC: 9, HOW: 2, TIME: 40}, u.ours(4))

# ---- the slots, the file
SL = [("pdsync", "lfo2", 0, 300), ("pdpingpong", cc(21), 1, 1000), ("pdsend", "velocity", 2, 200), ("pdsync", "seq1g0", 1, -400)]
u.load(u.project({0: old(7, 1, {"pdsend": 800}, SL), 5: old(2, 0, {}, [("pdpingpong", "lfo3", 0, 1000)], mode=2, wav=1)}))
want = [(300, 5, IDS[SYNC], 0), (1000, 0x8000 | 21, IDS[HOW], 1), (200, 0x0D, IDS[SEND], 2)]
sl = [u.slots(0), u.slots(5)]
check("their slots: on the settings that took their place, with their sources and Amounts", sl[0][:3] == want and sl[0][3][0] == -400 and sl[0][3][2:] == (IDS[SYNC], 1) and
      [a[2] for a in sl[1]] == [IDS[HOW]] and u.ours(0) == {SYNC: SYNCS.index("2 bar"), SEND: 800, HOW: PPSYNC}, (sl, u.ours(0)))
u.cc(0, 21, 0)
low = u.ours(0)[HOW]
u.cc(0, 21, 127)
check("...the CC that was on Ping-Pong moves the Mode: its ends Off and PP Sync", (low, u.ours(0)[HOW]) == (OFF, PPSYNC), (low, u.ours(0)))
x = u.save()
dest = sorted(re.findall(r'<modsource dest="(p[fd]\w+)"', x))
check("saved again: the new names, none of 2.9's", "pdsync" not in x and "pdpingpong" not in x and dest == sorted(["pddiv", "pdtype", "pdsend", "pddiv", "pdtype"]) and
      f'pddiv="{SYNCS.index("2 bar")}"' in x, dest)
u.load(x)
check("...loaded: the same", [u.slots(0), u.slots(5)] == sl and u.ours(0) == {SYNC: SYNCS.index("2 bar"), SEND: 800, HOW: PPSYNC} and u.ours(5) == {SYNC: 2, HOW: SYNCED}, (u.slots(0), u.ours(0), u.ours(5)))

# ---- a .clip of 2.9's
check("(the .clip below is 2.9's)", b'pdsync="7"' in CLIP and b'dest="pdpingpong"' in CLIP and b"pddiv" not in CLIP)
u.load(u.project({6: (2, {"pfcutoff": 100, "pfres": 900, "pddiv": 9, "pdtype": 2, "pdtime": 40}, [("pdtime", "lfo3", 0, 500)], 2)}))
st = u.clip_load(6, CLIP)
u.steps(3)
check("2.9's .clip on a Slicer pad with settings of its own: its settings and its slots, nothing of the old", st == 0 and
      u.ours(6) == {CUT: 700, FILT: 2, SYNC: SYNCS.index("2 bar"), FB: 600, SEND: 800, HOW: PPSYNC} and [a for a in u.slots(6) if a[2] in IDS] == want, (st, u.ours(6), u.slots(6)))
again = u.clip_save(6)
check("...saved: the new names", b"pdsync" not in again and b"pdpingpong" not in again and b'pddiv="14"' in again and b'dest="pddiv"' in again and b'dest="pdtype"' in again, again[-900:])

# ---- the sound
u.e.stubs.pop(u.sym["pfx_tick"] & ~1)           # (the sound part itself from here on)
u.uc.ctl_flush_tb()
A = {k: old(k, k & 1, {"pdsend": 700, "pfilter": k % 3, "pfcutoff": 600, "pdfeedback": 550}, mode=k & 1, wav=k & 3) for k in range(8)}
B = {k: (m, {**{a: b for a, b in at.items() if a not in ("pdsync", "pdpingpong")}, "pddiv": was(k, k & 1)[SYNC], "pdtype": was(k, k & 1)[HOW]}, sl_, w) for k, (m, at, sl_, w) in A.items()}
out = []
for pr in (A, B, {k: (m, {**at, "pdsend": 0}, sl_, w) for k, (m, at, sl_, w) in B.items()}):
    u.load(u.project(pr))
    u.steps(30)
    y = []
    for n in range(240):
        if n in (4, 130):
            for k in range(8):
                s.pad_msg(0x42, k >> 2, k & 3, 60, 100)
        if n in (40, 160):
            for k in range(8):
                s.pad_msg(0x43, k >> 2, k & 3, 60, 0)
        assert s.audio_block(), s.b.crashes
        y.append(s.out())
    out.append(b"".join(y))
check("eight pads of a 2.9 project, notes on them: sample for sample what the same settings of 2.10 give, and their delays are heard", out[0] == out[1] != out[2],
      [len(o) for o in out])
check("no crash, no wild read", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
done()
