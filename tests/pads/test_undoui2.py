"""UNDO on the Pads page, the button and the words (grp_ui.c, saveload_ui.c): the second half of test_undoui.py, on its rig, in a run of
its own: a .clip on one pad and back, UNDO held while the knob turns, pressed while a save runs, after a WAV went, its files in no list.
Written to catch: what test_undoui.py names for them.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["pad"]
exec(compile(open("tests/pads/test_undoui.py").read(), "tests/pads/test_undoui.py", "exec"), globals())
