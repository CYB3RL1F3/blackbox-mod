#!/bin/sh
# Runs one command while holding the one codebase's build lock. Anything that builds or tests INSIDE the repo
# (it writes out/) goes through it; snapshots made with snap.sh need no lock.
# usage: locked.sh <command> [args...]   e.g. locked.sh sh .claude/skills/cyberbox-build-check/pcheck.sh "$PWD" 4
R=$(cd "$(dirname "$0")/../../.." && pwd)
L="$R/.cyb.lock"
while ! mkdir "$L" 2>/dev/null; do
  pid=$(cat "$L/pid" 2>/dev/null)
  if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then rm -rf "$L"; continue; fi   # its holder died
  sleep 10
done
echo $$ > "$L/pid"
trap 'rm -rf "$L"' EXIT INT TERM
"$@"
