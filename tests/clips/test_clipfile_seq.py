"""A .clip loaded over a pad that a running sequence plays (clipfile.c seq_plays): test_clipfile_start.py's section
"seq", on its rig and helpers, in a run of its own (it is the longest).
Mutation caught: a KEYS sequence known by its own place in the grid, not by its Play Pad.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["seq"]
exec(compile(open("tests/clips/test_clipfile_start.py").read(), "test_clipfile_start.py", "exec"), globals())
