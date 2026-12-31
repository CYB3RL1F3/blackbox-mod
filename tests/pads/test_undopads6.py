"""UNDO on the Pads page (saveload.c, clipgrp.c): test_undopads.py's scene "other" (the other pads' mutes, a load refused at its
start), on its rig, in a run of its own.
Written to catch: every pad's mute set as in UNDO's file (clipgrp.c, its mask), UNDO's file taken before the load is let in (saveload.c
keep_old).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["other"]
exec(compile(open("tests/pads/test_undopads.py").read(), "tests/pads/test_undopads.py", "exec"), globals())
