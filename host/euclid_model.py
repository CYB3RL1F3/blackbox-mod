"""EUCLIDEAN sequencer: reference model (research only, CYBER2.5).

Pure Python, no firmware. What it pins down:
  - E(k, n): Bjorklund (Toussaint 2005), rotated so step 1 is a hit.
  - the top-right knob's type list for a given n (data-driven: NAMED below is the only table to edit when the
    owner's image arrives);
  - detection of a row's type + rotation (so nothing about the type has to be stored or saved);
  - the row operations on stock PADS events: type rewrite, rotate, toggle, Step Count change.

Steps are 0-based here (step 1 of the UI = index 0). A row bitmap is an int, bit i = step i.
"""

MAXN = 256   # stock Step Count range 1..256 (FUN_0808c12c(.., 0x86, 1, .., 1, 0x100, ..))
MAX_EVENTS = 511  # a pattern's list: 0x400-byte handle array, add refused when count + 1 >= 0x200 (0x08063b28)


# ---------------------------------------------------------------- E(k, n)

def bjorklund(k, n):
    """Bjorklund as Toussaint describes it (pairing remainders), rotated to start on a hit. NOT used: its phase
    breaks E(k*d, n*d) = E(k, n) x d (e.g. E(6,16) = x..x.x..x..x.x.. instead of tresillo twice)."""
    if not 0 <= k <= n or n < 1:
        raise ValueError((k, n))
    if k == 0:
        return [0] * n
    a = [[1] for _ in range(k)]
    b = [[0] for _ in range(n - k)]
    while len(b) > 1:
        m = min(len(a), len(b))
        a, b = [a[i] + b[i] for i in range(m)], a[m:] + b[m:]
    p = [x for g in a + b for x in g]
    f = p.index(1)
    return p[f:] + p[:f]


def bjorklund_house(k, n):
    """The other common form (counts / remainders, recursive build; e.g. B. House's bjorklund.py): cross-check."""
    if k == 0:
        return [0] * n
    counts, rem = [], [k]
    divisor, level = n - k, 0
    while True:
        counts.append(divisor // rem[level])
        rem.append(divisor % rem[level])
        divisor = rem[level]
        level += 1
        if rem[level] <= 1:
            break
    counts.append(divisor)
    out = []

    def build(lv):
        if lv == -1:
            out.append(0)
        elif lv == -2:
            out.append(1)
        else:
            for _ in range(counts[lv]):
                build(lv - 1)
            if rem[lv]:
                build(lv - 2)
    build(level)
    f = out.index(1)
    return out[f:] + out[:f]


def to_bits(p):
    v = 0
    for i, x in enumerate(p):
        if x:
            v |= 1 << i
    return v


def from_str(s):
    return to_bits([1 if c == 'x' else 0 for c in s])


def show(bits, n):
    return ''.join('x' if bits >> i & 1 else '.' for i in range(n))


def euclid(k, n):
    """E(k, n) as the program uses it: Bjorklund's recursive form (bjorklund_house), rotated to start on a hit.
    Same necklaces as the pairing form and the closed form (i*k) % n < k; phases differ (checks.py). This one keeps
    E(3,8) = tresillo and E(5,8) = cinquillo as notated, and E(k*d, n*d) = E(k, n) repeated d times."""
    return to_bits(bjorklund_house(k, n))


def euclid_closed(k, n):
    """the one-line alternative (no recursion): same necklace, other phase for 6,921 of the 8,385 pairs n <= 128"""
    return sum(1 << i for i in range(n) if (i * k) % n < k)


def rot(bits, n, r):
    """every hit moves r steps later (r < 0: earlier), wrapping inside n steps"""
    r %= n
    mask = (1 << n) - 1
    return ((bits << r) | (bits >> (n - r))) & mask if r else bits


def popcount(v):
    return bin(v).count('1')


def gaps(bits, n):
    h = [i for i in range(n) if bits >> i & 1]
    return [((h[(j + 1) % len(h)] - h[j]) % n) or n for j in range(len(h))] if h else []


# ---------------------------------------------------------------- the type list (data-driven)

# Named rhythms: (label, native pattern). PLACEHOLDER = Toussaint 2005's table ("The Euclidean algorithm generates
# traditional musical rhythms"); the owner's image replaces it. A pattern need not be Euclidean (claves work too).
NAMED = [
    ("AFROCUBA",   "x.x"),                  # E(2,3)
    ("KHAFIF",     "x.x.."),                # E(2,5)
    ("CUMBIA",     "x.xx"),                 # E(3,4)
    ("KHALIF",     "x.x.x"),                # E(3,5)
    ("RUCHENITZA", "x.x.x.."),              # E(3,7)
    ("TRESILLO",   "x..x..x."),             # E(3,8)
    ("BULGARIA",   "x.x.x.x"),              # E(4,7)
    ("AKSAK",      "x.x.x.x.."),            # E(4,9)
    ("ZAPPA",      "x..x..x..x."),          # E(4,11)
    ("YORKSAMAI",  "x.xxxx"),               # E(5,6)
    ("NAWAKHAT",   "x.xx.xx"),              # E(5,7)
    ("CINQUILLO",  "x.xx.xx."),             # E(5,8)
    ("AGSAGSAMAI", "x.x.x.x.x"),            # E(5,9)
    ("MARS",       "x.x.x.x.x.."),          # E(5,11)
    ("VENDA",      "x..x.x..x.x."),         # E(5,12)
    ("BOSSANOVA",  "x..x..x...x..x.."),     # E(5,16), started on another onset
    ("TUAREG",     "x.xxxxxx"),             # E(7,8)
    ("ASHANTI",    "x.xx.x.xx.x."),         # E(7,12)
    ("SAMBA",      "x..x.x.x..x.x.x."),     # E(7,16)
    ("W.AFRICA",   "x.xx.x.x.xx.x.x."),     # E(9,16)
    ("AKA",        "x..x.x.x.x.x..x.x.x.x.x."),   # E(11,24)
    ("AKA 2",      "x.xx.x.x.x.x.xx.x.x.x.x."),   # E(13,24)
]
NAMED_PHASE = True       # a plain entry that a named rhythm merges into takes the rhythm's notated phase
WITH_OFF = True          # index 0 = OFF (0 hits: the knob can empty a circle); the owner may drop it


def stretch(bits, m, n):
    """a native m-step pattern laid on the n-step circle by angle: step i -> i * n / m (only when m divides n)"""
    d = n // m
    v = 0
    for i in range(m):
        if bits >> i & 1:
            v |= 1 << (i * d)
    return v


def necklace_eq(a, b, n):
    return popcount(a) == popcount(b) and any(rot(a, n, r) == b for r in range(n))


def type_list(n, named=NAMED, with_off=WITH_OFF):
    """[(label, hits, bits)] in knob order: by hits; for each k the plain E(k, n) first, then the named rhythms with
    k hits that fit n (native length m divides n, laid on by angle) and are not just a rotation of an entry already
    listed (those give their name to that entry instead: "E(3,8) TRESILLO")."""
    out = [["OFF", 0, 0]] if with_off else []
    nb = [(label, stretch(from_str(s), len(s), n)) for label, s in named if n % len(s) == 0]
    for k in range(1, n + 1):
        out.append(["E(%d,%d)" % (k, n), k, euclid(k, n)])
        for label, b in nb:
            if popcount(b) != k:
                continue
            dup = next((x for x in out if x[1] == k and necklace_eq(x[2], b, n)), None)
            if dup is None:
                out.append([label, k, b])
            elif dup[0].startswith("E("):
                first = dup[0].endswith(")")
                dup[0] += (" " if first else "/") + label
                if NAMED_PHASE and first:
                    dup[2] = b                  # the first name's own phase becomes the entry's rotation 0
    return [tuple(x) for x in out]


# ---------------------------------------------------------------- detection

def detect(row, n, tl=None, hint_rot=None):
    """(index into the type list, rotation) of the row, or (None, None) = CUSTOM. The rotation is the smallest r with
    rot(entry, r) == row, unless the editor's remembered rotation (hint) also matches (symmetric patterns)."""
    tl = tl or type_list(n)
    h = popcount(row)
    for i, (_, k, b) in enumerate(tl):
        if k != h:
            continue
        if hint_rot is not None and rot(b, n, hint_rot) == row:
            return i, hint_rot % n
        for r in range(n):
            if rot(b, n, r) == row:
                return i, r
    return None, None


def snap(row, n, tl=None):
    """CUSTOM row, first top-right detent: E(h, n) (h = the row's hit count, at least 1) at the rotation that keeps
    the most of the row's steps (ties: the smallest rotation)."""
    tl = tl or type_list(n)
    h = max(1, popcount(row))
    i = next(j for j, x in enumerate(tl) if x[1] == h and x[0].startswith("E("))
    b = tl[i][2]
    best = max(range(n), key=lambda r: (popcount(rot(b, n, r) & row), -r))
    return i, best


def turn_type(row, n, d, hint_rot=None, tl=None):
    """one top-right detent (d = +1 / -1): the new bitmap, its index, its rotation. Clamped at both ends."""
    tl = tl or type_list(n)
    i, r = detect(row, n, tl, hint_rot)
    if i is None:
        i, r = snap(row, n, tl)                 # first detent from CUSTOM lands on the snap, either direction
    else:
        i = min(max(i + d, 0), len(tl) - 1)
        if r is None:
            r = 0
    return rot(tl[i][2], n, r), i, r


# ---------------------------------------------------------------- rows of stock PADS events

class Ev:
    """a stock note event (0x18 B): type, cond, sub(+2), start, length, id, pitch (= pad), velocity, x14"""
    __slots__ = ("type", "cond", "sub", "start", "length", "id", "pitch", "vel", "x14")

    def __init__(self, start, pitch, length, vel=0, cond=0, sub=0, id=0, x14=0):
        self.type, self.cond, self.sub, self.start, self.length = 1, cond, sub, start, length
        self.id, self.pitch, self.vel, self.x14 = id, pitch, vel, x14

    def key(self):
        return (self.type, self.cond, self.sub, self.start, self.length, self.id, self.pitch, self.vel, self.x14)


class Pattern:
    """one layer (A-D) of a PADS sequence: the app's sorted event list + the id counter (app + 0xe808)"""

    def __init__(self, n, unit, events=(), next_id=1000):
        self.n, self.unit = n, unit
        self.ev = sorted(events, key=lambda e: e.start)   # stable, as the firmware's sorted insert
        self.next_id = next_id

    def loop(self):
        return self.n * self.unit

    def row_bits(self, pad):
        v = 0
        for e in self.ev:
            if e.type == 1 and e.pitch == pad and e.start < self.loop():
                v |= 1 << (e.start // self.unit)
        return v

    def add_tap(self, pad, step):
        """what a tap on the PADS grid makes (FUN_08097f1c): 1 step long, cond 0, the id from the app's counter"""
        if len(self.ev) + 1 >= 0x200:
            return False
        e = Ev(step * self.unit, pad, self.unit, vel=0, id=self.next_id)
        self.next_id += 1
        self._insert(e)
        return True

    def write_row(self, pad, target):
        """the type rewrite: steps in target keep every event they have (all its fields), steps not in it lose the
        pad's events, steps in it with none get a tap's event. Events past the loop and other pads: untouched.
        All or nothing: refused (False, nothing changed) when the pattern would pass 511 events."""
        have = self.row_bits(pad)
        add = target & ~have
        drop = [e for e in self.ev if e.type == 1 and e.pitch == pad and e.start < self.loop()
                and not target >> (e.start // self.unit) & 1]
        if len(self.ev) - len(drop) + popcount(add) > MAX_EVENTS:
            return False
        for e in drop:
            self.ev.remove(e)
        for s in range(self.n):
            if add >> s & 1:
                self.add_tap(pad, s)
        return True

    def _insert(self, e):
        """stock's sorted insert (FUN_08063938): after every event whose start is <= the new one's"""
        i = len(self.ev)
        while i and self.ev[i - 1].start > e.start:
            i -= 1
        self.ev.insert(i, e)

    def rotate_row(self, pad, d):
        """bottom-left detent: the pad's events inside the loop move d steps (wrap), every other field kept. Each moved
        event is taken out and put back as stock's insert would (after the events already at its new start), in list
        order: the same list a delete + re-add of those events gives."""
        L = self.loop()
        if d % self.n == 0:
            return
        moved = [e for e in self.ev if e.type == 1 and e.pitch == pad and e.start < L]
        self.ev = [e for e in self.ev if not (e.type == 1 and e.pitch == pad and e.start < L)]
        for e in moved:
            e.start = (e.start + d * self.unit) % L
            self._insert(e)

    def toggle(self, pad, step):
        """touch on a dot: on -> a tap's event; off -> every event of the pad in that step goes"""
        if self.row_bits(pad) >> step & 1:
            lo = step * self.unit
            self.ev = [e for e in self.ev if not (e.type == 1 and e.pitch == pad and lo <= e.start < lo + self.unit)]
            return True
        return self.add_tap(pad, step)


if __name__ == "__main__":
    import sys
    for n in [int(a) for a in sys.argv[1:]] or [8, 12, 16, 32]:
        tl = type_list(n)
        print("n = %d: %d entries" % (n, len(tl)))
        for i, (label, k, b) in enumerate(tl):
            print("  %3d  %-22s %3d  %s  gaps %s" % (i, label, k, show(b, n), gaps(b, n)))
