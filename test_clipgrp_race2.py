"""Clean or Pack asked for in the middle of a .clipgrp load (src/clipgrp.c cg_cancel): test_clipgrp_race.py's cases "clean" and
"pack", on its rig and helpers, in a run of their own (they are the longest).
Written to catch: cg_cancel lets the command go at once.
"""
import sys

sys.argv[1:] = ["clean", "pack"]
exec(compile(open("test_clipgrp_race.py").read(), "test_clipgrp_race.py", "exec"), globals())
