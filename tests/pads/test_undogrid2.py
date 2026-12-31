"""UNDO on the Sequence Grid when there is nothing of this project's to undo (seqclip_b2.c, seqfile.c MARK_NONE): test_undogrid.py's
scenes "new", "step", "own", "kept", "mode", "group", "seq" and "nob2", on its rig, in a run of their own.
Written to catch: what test_undogrid.py names for them.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["new", "step", "group", "seq", "nob2", "own", "kept", "mode"]
exec(compile(open("tests/pads/test_undogrid.py").read(), "tests/pads/test_undogrid.py", "exec"), globals())
