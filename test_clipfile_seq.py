"""A .clip loaded over a pad that a running sequence plays (src/clipfile.c seq_plays): test_clipfile_start.py's section
"seq", on its rig and helpers, in a run of its own (it is the longest).
Mutation caught: a KEYS sequence known by its own place in the grid, not by its Play Pad.
"""
import sys

sys.argv[1:] = ["seq"]
exec(compile(open("test_clipfile_start.py").read(), "test_clipfile_start.py", "exec"), globals())
