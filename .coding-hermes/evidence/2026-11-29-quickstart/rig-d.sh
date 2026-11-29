#!/usr/bin/env bash
# tj-df-20261129 rig D: Step 2b perf at HEAD d1f02867 (PERF-006/007 landed).
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
REPO=/home/kara/terminal-jail
H=$R/home
TJ="$H/.local/bin/terminal-jail"
cd "$REPO" || exit 9

echo "== D0: load context"
cat /proc/loadavg

echo "== D1: warm one-shot verdict (headline user op), hyperfine n=20"
hyperfine --warmup 3 --min-runs 20 --style basic \
  "$TJ" echo perf-probe 2>&1 | tee "$E/d1-warm.txt"

echo "== D2: runtime startup floor (version verb, 3x)"
for i in 1 2 3; do /usr/bin/time -f 'noop %e s' "$TJ" --version > /dev/null; done 2>&1

echo "== D3: cold arms - fresh state roots (fresh HOME per run, runs 2-3 are the real cold repeats)"
mkdir -p "$R/cold1" "$R/cold2" "$R/cold3"
for n in 1 2 3; do
  /usr/bin/time -f "cold$n %e s" env HOME="$R/cold$n" "$H/.local/bin/terminal-jail" echo cold-probe > /dev/null
done 2>&1

echo "== D4: resident bridge p50 (scripts/bench_bridge.py, documented harness)"
ls scripts/bench_bridge.py 2>/dev/null || echo "bench_bridge ABSENT"
python3 scripts/bench_bridge.py --n 30 2>&1 | tail -6

echo "== D5: parser path - simple vs multi-segment warm medians (PERF-006 surface), n=10 each"
hyperfine --warmup 2 --min-runs 10 --style basic \
  -n "simple-echo" "$TJ" echo ok \
  -n "multi-seg" "$TJ" bash -c 'echo a | grep a | sort | uniq -c | head -1' 2>&1 | tee "$E/d5-parser.txt"

cat /proc/loadavg
echo "== DONE rig D"
