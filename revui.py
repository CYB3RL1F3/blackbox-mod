"""The screens of the modulated Reverse's tests (test_reverse_ui.py, test_reverse_clip_ui.py): the Pos page and the MOD page of its row."""
from page2rig import *

POS, MOD, LEARN, REV, DIR, CREV = 1, 0x13, 0x9E54, 0x6C, 0x13C, 0x186
LIST, ROW, CYAN = 0xD50, 0x328, 5
SRC = [("reverse", "modwheel", 0, 1000), ("reverse", "midicc\" mchan=\"3\" ccnum=\"40", 2, 1000)]


class Pos(Unit):
    def load(self, x):
        if "midimode" in x:
            x = re.sub(r'(<params (?=[^>]*cellmode))', r'\1midimode="1" ', re.sub(r'midimode="[^"]*"', "", x))
        super().load(x)

    def rows(self):
        """{setting: row}"""
        w = self.pv + LIST
        return {self.r16(w + 0x40C + i * ROW): i for i in range(self.r32(w + 0x9868))}
    def row(self, i): return self.pv + LIST + 0xE8 + i * ROW
    def lit(self): return {k: tuple(self.uc.mem_read(self.pv + LIST + 0x405 + i * ROW, 3)) for k, i in self.rows().items()
                           if self.r8(self.pv + LIST + 0x403 + i * ROW)}
    def says(self, i): return self.cstr(self.row(i) + 0x38 + 0xF4 + 0x31)
    def pick_row(self, i):
        """row i the selected one, by the encoder that goes through them (the list follows)"""
        for _ in range(60):
            d = i - self.r32(self.pv + LIST + 0x986C)
            if not d:
                return
            self.enc(2, 200 if d > 0 else -200)
        assert False, "row not reached"
    def target(self): return self.r16(self.gui + MV + 0x9E50)

    def square(self, p, i):
        x, y, w, h = self.rect(self.row(i))
        return [p[(H - 1 - b) * W + a] for b in range(max(y, 0), min(y + h, H)) for a in range(max(x, 0), min(x + w, W))]


def pages(u, kinds):
    """the Pos page's Reverse of each kind of pad: (kind, its row, the MOD page's title)"""
    for kind, row, title in kinds:
        u.show(kind, POS)
        i = u.rows()[row]
        u.pick_row(i)
        u.key(0xC)
        a = (u.scr(), u.target(), u.title())
        u.key(7)
        b = (u.scr(), row in u.lit())
        u.show(kind, 0)
        u.show(kind, POS)                                         # the row is the selected one still
        c = u.r32(u.pv + LIST + 0x986C) == i
        u.key(0xC)
        c = (c, u.scr())
        u.key(7)
        check(f"{kind}: INFO opens the MOD page of Reverse, its title; BACK: the Pos page, the box there; opened again with the row selected: INFO too",
              a == (MOD, REV, title) and b == (0x19, True) and c == ((True, MOD) if c[0] or row != DIR else (False, 0x19)), (a, b, c))      # (ChopShop's list opens on its own row)
        other = next(k for k in u.rows() if k not in u.lit())
        u.show(kind, POS)
        u.pick_row(u.rows()[other])
        u.key(0xC)
        check(f"{kind}: ...INFO on a row without a box ({other:#x}): nothing", u.scr() == 0x19, hex(u.scr()))
        # ---- the wheel
        u.show(kind, POS)
        i = u.rows()[row]
        u.pick_row(i)
        held, before = u.entries(), u.pic()
        u.midi(0xB0, 1, 127, n=6)
        p, q = u.pic(), u.square(u.pic(), i)
        text = u.says(i)
        fresh = p == u.redrawn()
        u.midi(0xB0, 1, 0, n=6)
        after, kept = u.pic(), u.entries() == held
        cyan = q.count(CYAN) - u.square(before, i).count(CYAN)
        u.enc(3, 400, n=4)                                        # the row itself, by hand, to the same word
        on, said = u.square(u.pic(), i), u.says(i).split()[-1]
        u.enc(3, -400, n=4)
        back = u.pic() == before
        # the same word at the same place: the wheel's in cyan, the hand's in the text's colour
        ink = [k for k in range(len(q)) if q[k] == CYAN and k % 320 < 280]
        same = ink and [k for k in range(len(on)) if on[k] == on[ink[0]] and 150 <= k % 320 < 280] == ink
        check(f"{kind}: Mod Wheel at its top: the row says {'On' if row != DIR else 'Reversed'} in cyan, the setting stays; at 0 as before", cyan > 10 and fresh and
              kept and after == before and said == ("ON" if row != DIR else "Reversed") and text.split()[-1] != said and same and back,
              (cyan, fresh, after == before, text, said, same, back, kept))
        # ---- Learn
        u.key(0xC)
        u.on(u.gui + MV + LEARN)
        u.midi(0xB2, 70, 64)
        got = u.slots()
        u.key(7)
        says = []
        for v in (0, 1, 0, 127):
            u.midi(0xB2, 70, v, n=6)
            e = dict(u.entries())
            says.append((e.get(REV if row == DIR else row, 0), u.says(i).split()[-1], u.square(u.pic(), i).count(CYAN) > 10))
        on = (1, "ON", False) if row != DIR else (0, "Forward", True)
        off = (0, "OFF", False) if row != DIR else (0, "Forward", False)
        check(f"{kind}: Learn: the CC heard is the first slot, and 0, 1, 0, 127 on it: Off, On, Off, On" + ("" if row != DIR else " (heard: Direction's own stays)"),
              got[REV, 0][0] == 0x8000 | 2 << 7 | 70 and says == [off, on, off, on], (got, says))
        u.midi(0xB2, 70, 0)
