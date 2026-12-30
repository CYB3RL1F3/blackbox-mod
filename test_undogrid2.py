"""UNDO on the Sequence Grid when there is nothing of this project's to undo (src/seqclip_b2.c, src/seqfile.c MARK_NONE): test_undogrid.py's
scenes "new", "step", "own", "kept", "mode", "group", "seq" and "nob2", on its rig, in a run of their own.
Written to catch: what test_undogrid.py names for them.
"""
import sys

sys.argv[1:] = ["new", "step", "group", "seq", "nob2", "own", "kept", "mode"]
exec(compile(open("test_undogrid.py").read(), "test_undogrid.py", "exec"), globals())
