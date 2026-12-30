"""UNDO on the Pads page (src/saveload.c, src/clipgrp.c): test_undopads.py's scene "other" (the other pads' mutes, a load refused at its
start), on its rig, in a run of its own.
Written to catch: every pad's mute set as in UNDO's file (clipgrp.c, its mask), UNDO's file taken before the load is let in (saveload.c
keep_old).
"""
import sys

sys.argv[1:] = ["other"]
exec(compile(open("test_undopads.py").read(), "test_undopads.py", "exec"), globals())
