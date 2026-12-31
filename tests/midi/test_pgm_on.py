"""PGM Out (2.12, pgm.c) at power-on, after New, and on a unit without BBEXTRA.BIN. The rows and the file: test_pgm.py.

Real: the whole firmware switched on with a card in it (stock's own FatFs on cardrig.py's exFAT volume): its settings.tml, its one
project, the app's New; what leaves the unit read as what is plugged there would (pgmrig.py).
  power-on    the project the unit comes up on is sent once, with the Tools settings of the card already in force
  New         Off, channel 1, nothing sent; an older project: the same
  no BBEXTRA  the page is stock's seven rows, nothing registered, nothing sent, such a project loads"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from pgmrig import MIDI_ROWS, P_PGM, P_PGMCH, P_USBOUT, On, Unit, check, end, forked, said, together, with_pgm

PRESET = "\\Presets\\Live\\preset.xml"


def card():
    """a project, and a settings.tml with USB Dev Out on, as the unit writes them"""
    u = Unit()
    x = u.saved()
    u.tools()
    u.turn(P_USBOUT, 1)
    u.step(8, 1)
    return x, u.s.card.written.get(b"settings.tml")


def on(files):
    """switched on with that card, then New -> the project, what was sent and where, the rows; and the same after New"""
    u = On({p: x for p, x in files.items() if x is not None})
    u.step(140, 1)
    got = u.project(), u.programs(), [s[3:] for s in u.sends if s[2][0] & 0xF0 == 0xC0], [w.replace(b"\xf8", b"").replace(b"\xfc\xfa", b"") for w in u.went()], u.two()
    u.quiet()
    u.new()
    return got + ((u.project(), u.programs(), u.two(), u.eq()[22:]),)


def without(x):
    u = Unit(b2live=False).listen()
    page = [i for i, _ in u.tools()]
    regs = [u.reg(p) for p in (P_PGM, P_PGMCH)]
    u.gets(x)
    return page, regs, [i for i, _ in u.tools()], u.programs(), said(u.saved()), u.went()


def main():
    base, toml = forked(card)
    check("(a settings.tml with USB Dev Out on)", isinstance(toml, bytes) and b'midiusbouten="1"' in toml, toml)
    one, all_, old, no_b2 = together([(on, ({PRESET: with_pgm(base, 90, 3)},)), (on, ({PRESET: with_pgm(base, 90, 3), "\\settings.tml": toml},)),
                                      (on, ({PRESET: base},)), (without, (with_pgm(base, 90, 3),))])
    m = b"\xc2\x59"
    check("switched on with a project that holds 90 on channel 3: sent once, to both jacks", one[:2] == ("Live", [(3, 90)]) and one[2] == [(1, 0)]
          and one[3] == [m, m, b"", b""] and one[4] == [90, 3], one)
    check("... with USB Dev Out on in the card's settings: to the USB-A jack and the computer too, once each", all_[:2] == ("Live", [(3, 90)]) and all_[2] == [(1, 1)]
          and all_[3] == [m, m, b"\x0c" + m + b"\0", b"\x0c" + m + b"\0"], all_)
    check("New then: Off, channel 1, nothing sent", one[5] == ("Fresh", [], [0, 1], []) == all_[5], (one[5], all_[5]))
    check("... with an older project: nothing", old[0] == "Live" and old[1] == [] and old[4] == [0, 1] and not any(old[3]), old)

    page, regs, after, sent, kept, went = no_b2
    check("without bank 2: the page is its seven rows, neither id is registered", page == after == MIDI_ROWS and regs == [None, None], ([hex(i) for i in page], regs))
    check("... such a project loads, nothing is sent, its two values are not kept in the next save", sent == [] and kept == {} and b"\xc2" not in b"".join(went), (sent, kept))
    end()


if __name__ == "__main__":
    sys.exit(main())
