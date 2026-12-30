"""UNDO on the Pads page, on the sound: test_undopads_snd.py's scenes "pad" (a .clip over one pad and back while the others play) and "stop"
(a .clipgrp that stops for the question while all play), on its rig, in a run of their own.
Written to catch: what test_undopads_snd.py names for them.
"""
import sys

sys.argv[1:] = ["pad"]
exec(compile(open("test_undopads_snd.py").read(), "test_undopads_snd.py", "exec"), globals())
