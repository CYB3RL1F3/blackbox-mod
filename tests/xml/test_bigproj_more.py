"""test_bigproj.py's comparison (a file read as a whole and in pieces: every byte the firmware holds, 200 blocks of sound, the file
saved again, the memory free) on four more files:
  takes     LIVE REC takes on four pads
  between   comments, CDATA, text, other elements and quotes that hold tags between and around the <cell>s, a <cell> in a <cell>,
            a second <session> and a second <document>
  zones     576 Multisample zones, all the engine has
  old       a version 1 project, which the loader upgrades once the last <cell> is in"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import test_bigproj

if __name__ == "__main__":
    test_bigproj.main(sys.argv[1:] or ["takes", "between", "zones", "old"])
