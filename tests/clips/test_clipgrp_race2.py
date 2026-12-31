"""Clean or Pack asked for in the middle of a .clipgrp load (clipgrp.c cg_cancel): test_clipgrp_race.py's cases "clean" and
"pack", on its rig and helpers, in a run of their own (they are the longest).
Written to catch: cg_cancel lets the command go at once.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["clean", "pack"]
exec(compile(open("tests/clips/test_clipgrp_race.py").read(), "tests/clips/test_clipgrp_race.py", "exec"), globals())
