"""UNDO on the Pads page (src/saveload.c, src/clipgrp.c): test_undopads.py's scene "full" (a card that takes no more: the question,
what stays, what goes in), on its rig, in a run of its own.
Written to catch: what test_undopads.py names for it.
"""
import sys

sys.argv[1:] = ["full"]
exec(compile(open("test_undopads.py").read(), "test_undopads.py", "exec"), globals())
