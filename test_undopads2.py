"""UNDO on the Pads page (src/saveload.c, src/clipgrp.c): test_undopads.py's scene "single" (a .clip over a pad of each kind and
back), on its rig, in a run of its own.
Written to catch: what test_undopads.py names for it.
"""
import sys

sys.argv[1:] = ["single"]
exec(compile(open("test_undopads.py").read(), "test_undopads.py", "exec"), globals())
