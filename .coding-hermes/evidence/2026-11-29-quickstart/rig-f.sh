#!/usr/bin/env bash
# rig E2: hyperfine rc=2 diagnosis - fixed flags (no --style with --show-output).
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
TJ="$R/home/.local/bin/terminal-jail"
cd /home/kara/terminal-jail || exit 9

echo "== F1: hyperfine SHELL mode 1 run + show-output (stderr of the failing run)"
hyperfine --warmup 0 --min-runs 1 --show-output "$TJ" echo probe-shell 2>&1 | head -30

echo "== F2: hyperfine NO-SHELL (-N) 1 run + show-output"
hyperfine -N --warmup 0 --min-runs 1 --show-output "$TJ" echo probe-noshell 2>&1 | head -30

echo "== F3: cwd is REPO now - warm n=10 plain loop for reference"
for i in 1 2 3 4 5 6 7 8 9 10; do
  t0=$(date +%s%N)
  "$TJ" echo repo-probe > /dev/null 2>&1
  rc=$?
  t1=$(date +%s%N)
  echo "run$i $(( (t1 - t0) / 1000000 ))ms rc=$rc"
done

echo "== DONE rig F"
