"""An SD card in memory behind the firmware's own FatFs, for the suites that need its real answers (test_saveload.py):
names already taken, folders, a full card, a cut file. fwrig.Card replaces FatFs's calls; here they run, on an exFAT
volume (the owner's format) made below, and only the SD driver under them (the five functions of stock's Diskio_drv
table at 0x080cfc1c: initialize, status, read, write, ioctl) is a sector store.

    sim = fwrig.Sim(...); card = cardrig.RealCard(sim, files={"\\\\Clips\\\\Bass.clip": b"..."})
    card.tree()   {path: bytes, a folder: None}, read back by this file's own exFAT reader, and card.check(): the bitmap
                  and the chains agree (no cluster lost, none used twice)

Every transfer is recorded in card.ops (kind, sector, count, buffer). card.bad: transfers whose buffer the SD's DMA could
not take as the CPU left it: an address that is not a word's (IDMABASE has no low bits: the bytes go to the word below), or memory that is cached (all but
the MPU's uncached 0x24060000..0x2407ffff; stock's driver cleans no cache). card.fail_after = n: the n-th write from now
and all after it fail; card.out = True: the card is not there.
"""
import struct

import fwrig

SEC = 512
FAT_AT, HEAP_AT = 24, 64                      # sectors
SD_INIT, SD_STATUS, SD_READ, SD_WRITE, SD_IOCTL = 0x080458DC, 0x08045AB4, 0x08045974, 0x080459E8, 0x08045A5C
F_MOUNT, SD_DEINIT = 0x080864E8, 0x0807FDE4
VOLUME = 0x24009C78                           # {FATFS *, char path[]}
UNCACHED = range(0x24060000, 0x24080000)


def _sum16(entries):
    s = 0
    for i, b in enumerate(entries):
        if i not in (2, 3):
            s = ((s & 1) << 15 | s >> 1) + b & 0xFFFF
    return s


def _name_hash(name):
    h = 0
    for b in name.upper().encode("utf-16le"):
        h = ((h & 1) << 15 | h >> 1) + b & 0xFFFF
    return h


class Image:
    """An exFAT volume: spc sectors a cluster, `clusters` of them."""

    def __init__(self, clusters=512, spc=8):
        self.n, self.spc = clusters, spc
        self.fatlen = (clusters + 2) * 4 // SEC + 1
        assert FAT_AT + self.fatlen <= HEAP_AT
        self.d = bytearray((HEAP_AT + clusters * spc) * SEC)
        boot = bytearray(SEC)
        boot[0:11] = b"\xeb\x76\x90EXFAT   "
        struct.pack_into("<QQIIIIIIHHBBBBB", boot, 64, 0, HEAP_AT + clusters * spc, FAT_AT, self.fatlen, HEAP_AT, clusters,
                         4, 0x12345678, 0x0100, 0, 9, spc.bit_length() - 1, 1, 0x80, 0)
        boot[510:512] = b"\x55\xaa"
        self.d[:SEC] = boot
        self.fat(0, 0xFFFFFFF8)
        self.fat(1, 0xFFFFFFFF)
        self.bitmap_bytes = (clusters + 7) // 8
        assert self.bitmap_bytes <= spc * SEC
        for c in (2, 3, 4):                                  # the bitmap, the up-case table, the root folder
            self.take(c)
        root = bytearray(spc * SEC)
        struct.pack_into("<BB18xIQ", root, 0, 0x81, 0, 2, self.bitmap_bytes)
        struct.pack_into("<B3xI12xIQ", root, 32, 0x82, 0, 3, 128)
        self.put(4, root)

    def at(self, c):
        return (HEAP_AT + (c - 2) * self.spc) * SEC

    def cluster(self, c):
        return self.d[self.at(c):self.at(c) + self.spc * SEC]

    def put(self, c, data):
        self.d[self.at(c):self.at(c) + len(data)] = data

    def fat(self, c, v=None):
        o = FAT_AT * SEC + c * 4
        if v is None:
            return struct.unpack_from("<I", self.d, o)[0]
        struct.pack_into("<I", self.d, o, v)

    def used(self, c):
        return self.d[self.at(2) + (c - 2) // 8] >> (c - 2) % 8 & 1

    def take(self, c):
        self.d[self.at(2) + (c - 2) // 8] |= 1 << (c - 2) % 8
        self.fat(c, 0xFFFFFFFF)

    def free(self):
        return sum(not self.used(c) for c in range(2, self.n + 2))

    def alloc(self, n):
        got = [c for c in range(2, self.n + 2) if not self.used(c)][:n]
        assert len(got) == n, "the test's card is too small"
        for c in got:
            self.take(c)
        for a, b in zip(got, got[1:]):
            self.fat(a, b)
        return got

    def chain(self, first, size, contiguous):
        n, out = (size + self.spc * SEC - 1) // (self.spc * SEC), []
        c = first
        while c not in (0, 0xFFFFFFFF) and len(out) < max(n, 1):
            out.append(c)
            c = c + 1 if contiguous else self.fat(c)
        return out

    def _entries(self, chain):
        raw = b"".join(bytes(self.cluster(c)) for c in chain)
        i = 0
        while i < len(raw) and raw[i]:
            if raw[i] == 0x85:
                k = raw[i + 1] + 1
                e = raw[i:i + 32 * k]
                assert _sum16(e) == struct.unpack_from("<H", e, 2)[0], "a folder entry's checksum"
                name = b"".join(e[32 * j + 2:32 * j + 32] for j in range(2, k)).decode("utf-16le")[:e[35]]
                yield (name, struct.unpack_from("<H", e, 4)[0] & 0x10, struct.unpack_from("<I", e, 52)[0],
                       struct.unpack_from("<Q", e, 56)[0], e[33] & 2, struct.unpack_from("<Q", e, 40)[0])
                i += 32 * k
            else:
                i += 32

    def _root(self):
        return self.chain(4, 1 << 40, False)

    def walk(self, chain=None, at=""):
        for name, folder, first, size, contiguous, valid in self._entries(chain or self._root()):
            c = self.chain(first, size, contiguous) if first else []
            yield at + "\\" + name, folder, c, size, valid
            if folder:
                yield from self.walk(c, at + "\\" + name)

    def tree(self):
        out = {}
        for path, folder, c, size, valid in self.walk():
            assert path.lower() not in {p.lower() for p in out}, f"two entries named {path}"
            assert valid == size
            out[path] = None if folder else b"".join(bytes(self.cluster(x)) for x in c)[:size]
        return out

    def check(self):
        """every cluster in use belongs to one file or folder, once; none free is in one"""
        seen = {2, 3} | set(self._root())
        for path, folder, c, size, valid in self.walk():
            assert len(c) == (size + self.spc * SEC - 1) // (self.spc * SEC), f"{path}: {size} bytes, {len(c)} clusters"
            for x in c:
                assert x not in seen, f"{path}: cluster {x} used twice"
                assert self.used(x), f"{path}: cluster {x} is free in the bitmap"
                seen.add(x)
        lost = [c for c in range(2, self.n + 2) if self.used(c) and c not in seen]
        assert not lost, f"lost clusters {lost}"
        return True

    def _find(self, path):
        for p, folder, c, size, valid in self.walk():
            if p.lower() == path.lower():
                return c
        return None

    def add(self, path, data=None):
        """a file, or (data None) a folder, with the folders above it; before the firmware looks at the card"""
        head, _, name = path.rpartition("\\")
        if head and self._find(head) is None:
            self.add(head)
        parent = self._find(head) if head else self._root()
        cs = self.spc * SEC
        size = cs if data is None else len(data)
        c = self.alloc((size + cs - 1) // cs)
        for i, x in enumerate(c):
            self.put(x, bytes(cs) if data is None else data[i * cs:(i + 1) * cs])
        u = name.encode("utf-16le")
        nn = (len(name) + 14) // 15
        ent = bytearray(32 * (2 + nn))
        struct.pack_into("<BBHH", ent, 0, 0x85, 1 + nn, 0, 0x10 if data is None else 0x20)
        struct.pack_into("<BBBBHHQIIQ", ent, 32, 0xC0, 1, 0, len(name), _name_hash(name), 0, size, 0, c[0] if c else 0, size)
        for k in range(nn):
            ent[64 + 32 * k] = 0xC1
            part = u[30 * k:30 * k + 30]
            ent[66 + 32 * k:66 + 32 * k + len(part)] = part
        struct.pack_into("<H", ent, 2, _sum16(ent))
        raw = bytearray(b"".join(bytes(self.cluster(x)) for x in parent))
        i = 0
        while raw[i]:
            i += 32
            if i + len(ent) > len(raw):
                raise AssertionError("the folder of the test's card is full")
        raw[i:i + len(ent)] = ent
        for k, x in enumerate(parent):
            self.put(x, raw[k * cs:(k + 1) * cs])


class RealCard:
    def __init__(self, sim, files=None, clusters=512, spc=8):
        self.s, self.e, self.uc = sim, sim.e, sim.uc
        self.img = Image(clusters, spc)
        for p, data in (files or {}).items():
            self.img.add(p, data)
        self.ops, self.bad, self.fail_after, self.out, self.inited = [], [], None, False, True
        for a in (fwrig.F_OPEN, fwrig.F_READ, fwrig.F_WRITE, fwrig.F_CLOSE, fwrig.F_LSEEK, fwrig.F_STAT, F_MOUNT, 0x08086C28,
                  0x080870F6, 0x0808718C, 0x080871A0, 0x080871F0, 0x0808722E, 0x080873C8, 0x0808748E, 0x08087558,
                  0x080876C8, 0x08087290):
            self.e.stubs.pop(a, None)                        # fwrig.Card's stand-ins: FatFs itself again
        s = self.e.stubs
        s[SD_INIT], s[SD_STATUS], s[SD_READ], s[SD_WRITE], s[SD_IOCTL] = (self.init, self.status, self.read, self.write,
                                                                          self.ioctl)
        self.e.stub(SD_DEINIT, value=0)
        self.mount()

    def mount(self):
        ok, r = self.s.call(F_MOUNT, self.e.r32(VOLUME), VOLUME + 4, 0, on="disk")
        assert ok and r == 0, self.s.b.crashes

    def tree(self):
        return self.img.tree()

    def check(self):
        return self.img.check()

    def init(self):
        self.inited = not self.out
        self.e.ret(0 if self.inited else 1)

    def status(self):
        self.e.ret(0 if self.inited and not self.out else 1)

    def _xfer(self, kind):
        e = self.e
        buf, sec, n = e.arg(1), e.arg(2), e.arg(3)
        self.ops.append((kind, sec, n, buf))
        if buf & 3 or buf not in UNCACHED and not self._win(buf):
            self.bad.append((kind, sec, n, hex(buf)))
        assert (sec + n) * SEC <= len(self.img.d), f"past the end of the card: sector {sec} + {n}"
        return buf & ~3, sec * SEC, n * SEC                  # (what the register keeps of the address)

    def _win(self, buf):
        """FatFs's own sector window, where stock leaves it"""
        return buf == (self.e.r32(VOLUME) & 0xFFFFFFFF) + 0x3C

    def read(self):
        buf, at, n = self._xfer("r")
        if self.out or not self.inited:
            self.e.ret(1)
            return
        self.uc.mem_write(buf, bytes(self.img.d[at:at + n]))
        self.e.ret(0)

    def write(self):
        buf, at, n = self._xfer("w")
        if self.fail_after is not None:
            self.fail_after -= 1
        if self.out or not self.inited or (self.fail_after is not None and self.fail_after <= 0):
            self.e.ret(1)
            return
        self.img.d[at:at + n] = self.uc.mem_read(buf, n)
        self.e.ret(0)

    def ioctl(self):
        e = self.e
        what, buf = e.arg(1), e.arg(2)
        if what == 1:
            e.w32(buf, len(self.img.d) // SEC)
        elif what == 2:
            self.uc.mem_write(buf, struct.pack("<H", SEC))
        elif what == 3:
            e.w32(buf, 1)
        e.ret(0 if self.inited and not self.out else 3)
