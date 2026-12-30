"""A Granular pad's Insert and Input settings (2.12): test_insgran_file.py's second part ("hand"), on its rig, in a run of its own: the page's
.clipgrp and its UNDO, COPY and PASTE, the pad's Mode changed to every other and back, CLR."""
import sys

sys.argv[1:] = ["hand"]
exec(compile(open("test_insgran_file.py").read(), "test_insgran_file.py", "exec"), globals())
