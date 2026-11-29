#!/usr/bin/env bash
# tj-df-20261129 rig B: disambiguate a8 (modify refusal), a11 (canary), a12 (net errno).
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
REPO=/home/kara/terminal-jail
H=$R/home
TJ="$H/.local/bin/terminal-jail"
cd "$REPO" || exit 9

echo "== B1: a11 fixture state"
ls -la /run/user/1000/tj-canary 2>&1
echo "-- host cat (no jail):"
cat /run/user/1000/tj-canary; echo "host-cat rc=$?"
echo "-- stored a11 tier-on output:"
cat "$E/a11-canary.out" 2>/dev/null
echo "-- stored a11 tier-off output:"
cat "$E/a11-canary-off.out" 2>/dev/null

echo "== B2: a11 redo with stderr visible, fresh copy of fixture under \$XDG_RUNTIME_DIR"
printf 'canary-%s\n' "$(date +%s)" > /run/user/1000/tj-canary2 2>/dev/null || echo "cannot write tj-canary2 rc=$?"
chmod 600 /run/user/1000/tj-canary2 2>/dev/null
if [ -f /run/user/1000/tj-canary2 ]; then
  "$TJ" cat /run/user/1000/tj-canary2; echo "B2 tier-on rc=$?"
  env LANDLOCK=0 "$TJ" cat /run/user/1000/tj-canary2; echo "B2 tier-off rc=$?"
  rm -f /run/user/1000/tj-canary2
fi

echo "== B3: a8 remedy arm - modify with LANDLOCK=0 (remedy #2 from the refusal text)"
env LANDLOCK=0 "$TJ" bash "$E/modify-script.sh"; echo "B3 rc=$?"

echo "== B4: a8 pin arm - modify with TERMINAL_JAIL_PYTHON pinned to /usr/bin/python3 (remedy #1)"
env TERMINAL_JAIL_PYTHON=/usr/bin/python3 "$TJ" bash "$E/modify-script.sh"; echo "B4 rc=$?"

echo "== B5: net tier errno capture (curl -v, control + tier-on)"
echo "-- control (no net tier):"
"$TJ" curl -sv -o /dev/null -m 5 http://127.0.0.1:9090/ 2>&1 | grep -E "Failed|refused|denied|Connected" | head -3
echo "-- tier-on:"
env TERMINAL_JAIL_LANDLOCK_NET=1 "$TJ" curl -sv -o /dev/null -m 5 http://127.0.0.1:9090/ 2>&1 | grep -E "Failed|refused|denied|Connected" | head -3

echo "== DONE rig B"
