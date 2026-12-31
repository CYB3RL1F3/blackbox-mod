"""UNDO on the Pads page (saveload.c, clipgrp.c): test_undopads.py's scene "full" (a card that takes no more: the question,
what stays, what goes in), on its rig, in a run of its own.
Written to catch: what test_undopads.py names for it.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["full"]
exec(compile(open("tests/pads/test_undopads.py").read(), "tests/pads/test_undopads.py", "exec"), globals())
