"""UNDO on the Pads page (src/saveload.c, src/clipgrp.c): test_undopads.py's scene "under" (UNDO, loads and project loads on top of
each other), on its rig, in a run of its own.
Written to catch: what test_undopads.py names for it.
"""
import sys

sys.argv[1:] = ["under"]
exec(compile(open("test_undopads.py").read(), "test_undopads.py", "exec"), globals())
