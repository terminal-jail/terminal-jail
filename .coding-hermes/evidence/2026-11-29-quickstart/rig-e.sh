#!/usr/bin/env bash
# rig E: diagnose hyperfine rc=2 - shell mode vs no-shell mode, show-output reveals stderr.
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
TJ="$R/home/.local/bin/terminal-jail"

echo "== E1: hyperfine SHELL mode, 1 run, show-output (see the exit-2 stderr)"
hyperfine --warmup 0 --min-runs 1 --show-output --style basic "$TJ" echo probe-shell 2>&1 | head -25

echo "== E2: hyperfine NO-SHELL mode (-N exec, no sh -c), 1 run, show-output"
hyperfine -N --warmup 0 --min-runs 1 --show-output --style basic "$TJ" echo probe-noshell 2>&1 | head -25

echo "== E3: plain loop timing via script (no hyperfine), 10 runs, capture rc + stderr of run 1"
for i in 1 2 3 4 5 6 7 8 9 10; do
  t0=$(date +%s%N)
  "$TJ" echo loop-probe > "$E/e3-run.out" 2>&1
  rc=$?
  t1=$(date +%s%N)
  if [ $i -eq 1 ]; then echo "run1 rc=$rc stderr:"; cat "$E/e3-run.out"; fi
  echo "run$i $(( (t1 - t0) / 1000000 ))ms rc=$rc"
done

echo "== DONE rig E"
