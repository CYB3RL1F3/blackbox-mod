"""Where things are, for a test: its first lines put this folder on the import path and import this module. From there on it can import
the rigs (this folder), another test, whatever its family, and the tools at the repo's root, and the current folder is the repo's root,
which is what every path in the tests starts from. A test started inside a copy of the tree (out/..., a build with one thing changed)
stays there: it tests that copy."""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if not os.path.isfile("build.sh"):
    os.chdir(ROOT)
sys.path[1:1] = [*sorted(glob.glob(ROOT + "/tests/*/")), ROOT]


def is_source(name):
    """src/ has a file of this name, and only one"""
    return len(glob.glob("src/*/" + name)) == 1


def source(name):
    """a file of src/ from its name: "padfx.c" -> src/padfx/padfx.c"""
    assert is_source(name), name
    return glob.glob("src/*/" + name)[0]


def sources():
    """every C and assembly file of src/ and their headers, Munchi Delay's engine (src/munchi's own folders) not included"""
    return sorted(glob.glob("src/*/*.[chS]"))
