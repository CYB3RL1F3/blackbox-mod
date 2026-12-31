"""A Granular pad's Insert and Input settings (2.12): test_insgran_file.py's second part ("hand"), on its rig, in a run of its own: the page's
.clipgrp and its UNDO, COPY and PASTE, the pad's Mode changed to every other and back, CLR."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

sys.argv[1:] = ["hand"]
exec(compile(open("tests/insert/test_insgran_file.py").read(), "tests/insert/test_insgran_file.py", "exec"), globals())
