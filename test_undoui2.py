"""UNDO on the Pads page, the button and the words (src/grp_ui.c, saveload_ui.c): the second half of test_undoui.py, on its rig, in a run of
its own: a .clip on one pad and back, UNDO held while the knob turns, pressed while a save runs, after a WAV went, its files in no list.
Written to catch: what test_undoui.py names for them.
"""
import sys

sys.argv[1:] = ["pad"]
exec(compile(open("test_undoui.py").read(), "test_undoui.py", "exec"), globals())
