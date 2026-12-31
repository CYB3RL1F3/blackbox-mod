#!/bin/sh
# Parallel version of check.sh: same build and patch steps, then every tests/*/test_*.py at once (JOBS at a time).
# usage: pcheck.sh <tree> [jobs, default 4]   -> prints FAILED lines, per-suite times, and "N suites, M failed"
# options (environment): FIRST="test_a.py test_b.py" runs those suites first (the ones a change touched, so a failure
# shows early); FAILFAST=1 starts no new suite once one has failed (the running ones finish; the rest are reported as
# skipped), for the "fail = stop, fix, restart all" loop; EXCLUDE="test_x.py ..." leaves suites out of this run (say why in
# the report: e.g. a test change waiting for the owner). Without them it behaves as before.
T="$1"; J="${2:-4}"
cd "$T" || exit 2
export PATH=$HOME/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin:$PATH
./build.sh > out_build.log 2>&1 || { tail -30 out_build.log; exit 1; }
python3 patch.py solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave > out_patch.log 2>&1 || { tail -5 out_patch.log; exit 1; }; tail -1 out_patch.log
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
sh host/build.sh > out_host.log 2>&1 || { tail out_host.log; exit 1; }   # always fresh: test_osc and test_oscvoice would race to rebuild libosc
mkdir -p out/plog; rm -f out/plog/res.txt
# longest first, so the slow suites do not end up last
rm -f out/plog/FAILED
{ for t in $FIRST; do ls tests/*/"$t" >/dev/null 2>&1 && echo "$t"; done
  ls tests/*/test_*.py | sed "s|.*/||" | awk '{ s = ($0 ~ /savexml|confetti|munchi|relapse|fx2|wtshape|wtwave|seqclip|oscvoice|osc\.py|wtheap|bootmem|b2load|ratchet|euclid|fx34|livebench/) ? 0 : 1; print s, $0 }' | sort -k1,1n | cut -d' ' -f2 |
    awk -v first="$FIRST" 'BEGIN { n = split(first, a, " "); for (i = 1; i <= n; i++) f[a[i]] = 1 } !($0 in f)'; } |
  awk -v ex="$EXCLUDE" 'BEGIN { n = split(ex, a, " "); for (i = 1; i <= n; i++) x[a[i]] = 1 } !($0 in x)' |
  # the suite's name goes in as $1 (xargs -n 1), not through -I{}: macOS xargs refuses an -I command longer than 255
  # bytes after replacement ("command line cannot be assembled"), and with FAILFAST's test the line got that long, so
  # no suite ran at all
  PY="$PY" FAILFAST="$FAILFAST" xargs -P "$J" -n 1 sh -c 'if [ -n "$FAILFAST" ] && [ -f out/plog/FAILED ]; then echo "skip 0 $1" >> out/plog/res.txt; exit 0; fi; S=$(date +%s); "$PY" tests/*/"$1" > "out/$1.log" 2>&1; R=$?; E=$(date +%s); [ "$R" != 0 ] && touch out/plog/FAILED; echo "$R $((E-S)) $1" >> out/plog/res.txt' sh
bad=0
skipped=0
while read r s t; do
  if [ "$r" = skip ]; then skipped=$((skipped + 1)); continue; fi
  if [ "$r" != 0 ]; then bad=$((bad + 1)); echo "FAILED $t"; grep -v '^PASS' "out/$t.log" | head -20; fi
done < out/plog/res.txt
[ "$skipped" != 0 ] && echo "FAILFAST: $skipped suites skipped after the first failure (fix, then run everything again)"
sort -k2,2nr out/plog/res.txt | head -5 | sed 's/^/slowest: /'
n=$(ls tests/*/test_*.py | wc -l | tr -d ' '); got=$(wc -l < out/plog/res.txt | tr -d ' ')
rm -f out/plog/res.txt out/plog/FAILED
echo "$n suites ($((got - skipped)) ran), $bad failed"
# every suite must have a result line (ran or skipped): a harness that runs nothing must not read as "0 failed"
[ "$got" = "$n" ] || { echo "INCOMPLETE: $got of $n suites reported a result"; exit 1; }
[ "$bad" = 0 ]
