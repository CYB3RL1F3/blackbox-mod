"""UNDO on the Pads page, on the sound: test_undopads_snd.py's scenes "pad" (a .clip over one pad and back while the others play) and "stop"
(a .clipgrp that stops for the question while all play), on its rig, in a run of their own.
Written to catch: what test_undopads_snd.py names for them.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["pad"]
exec(compile(open("tests/pads/test_undopads_snd.py").read(), "tests/pads/test_undopads_snd.py", "exec"), globals())
