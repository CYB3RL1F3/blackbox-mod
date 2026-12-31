#!/bin/sh
# Compile the firmware-free DSP cores for the Mac: host/libdsp.dylib, driven from Python (host/dsp.py) to render audio.
set -e
cd "$(dirname "$0")"
clang -O2 -shared -fPIC -I../src -Wno-unknown-pragmas -Wno-ignored-pragmas -o libdsp.dylib $(ls ../src/master/smash.c ../src/fx/confetti.c ../src/master/prism.c ../src/rev/rev4.c ../src/filters/s950.c 2>/dev/null)
# Charles Vestal's TAPESCAM as published, the reference test_tapescam.py holds the firmware port against
clang -O2 -shared -fPIC -w -o libtsref.dylib tapescam_ref/ref.c
# ChopShop's attack scan + placement (chop_dsp.c, chop.c) for host/chop_check.py
clang -O2 -shared -fPIC -I../src -DSTR_HOST -Wno-unknown-pragmas -Wno-ignored-pragmas -Wno-incompatible-library-redeclaration -o libchop.dylib chop_host.c ../src/chop/chop_dsp.c ../src/chop/chop.c ../src/chop/chop_place.c
# The Wavetable pad engine (wt_dsp.c) for host/render_wt.py and test_wt.py
clang -O2 -shared -fPIC -I../src -Wno-unknown-pragmas -Wno-ignored-pragmas -o libwt.dylib ../src/wavetable/wt_dsp.c
# The Oscillator pad engine (osc_dsp.c, with wt_dsp.c's Decay list) for test_osc.py and test_oscvoice.py (both rebuild it
# themselves when a source is newer)
clang -O2 -shared -fPIC -I../src -Wno-unknown-pragmas -Wno-ignored-pragmas -o libosc.dylib ../src/osc/osc_dsp.c ../src/wavetable/wt_dsp.c
