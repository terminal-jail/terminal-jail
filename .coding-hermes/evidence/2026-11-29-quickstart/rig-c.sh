#!/usr/bin/env bash
# tj-df-20261129 rig C: canary + modify arms with the CORRECT fs-tier knob (TERMINAL_JAIL_LANDLOCK).
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
REPO=/home/kara/terminal-jail
H=$R/home
TJ="$H/.local/bin/terminal-jail"
cd "$REPO" || exit 9

echo "== C0: install lib dir shape (symlink? mode?)"
ls -la "$H/.local/lib/" 2>&1 | head -4
ls -la "$H/.local/lib/terminal-jail/" 2>&1 | head -6
readlink -f "$H/.local/lib/terminal-jail/landlock-loader.py" 2>&1
stat -c '%A %U:%G %n' "$(readlink -f "$H/.local/lib/terminal-jail/landlock-loader.py")" 2>&1

echo "== C1: canary pair with CORRECT knob"
"$TJ" cat /run/user/1000/tj-canary > "$E/c1-on.out" 2>&1
echo "C1 tier-on rc=$? (expect deny)"
tail -1 "$E/c1-on.out"
env TERMINAL_JAIL_LANDLOCK=0 "$TJ" cat /run/user/1000/tj-canary > "$E/c1-off.out" 2>&1
echo "C1 tier-off rc=$? (expect readable)"
tail -1 "$E/c1-off.out"

echo "== C2: make-canary auto-sandbox pair (11-20 flagship shape)"
mkdir -p "$R/make-rig"
printf 'canary:\n\t@cat /run/user/1000/tj-canary\n' > "$R/make-rig/Makefile"
cd "$R/make-rig" || exit 9
"$TJ" make canary > "$E/c2-on.out" 2>&1
echo "C2 tier-on rc=$? (expect deny)"
grep -E "APPLIED|not applied|Permission" "$E/c2-on.out" | head -4
env TERMINAL_JAIL_LANDLOCK=0 "$TJ" make canary > "$E/c2-off.out" 2>&1
echo "C2 tier-off rc=$? (expect SECRET-CANARY)"
grep -E "APPLIED|not applied|SECRET|Permission" "$E/c2-off.out" | head -4
cd "$REPO" || exit 9

echo "== C3: modify-script remedy arm with CORRECT knob"
env TERMINAL_JAIL_LANDLOCK=0 "$TJ" bash "$E/modify-script.sh"; echo "C3 rc=$?"

echo "== C4: modify with pin + tier on (redo B4 with tier notice watch)"
env TERMINAL_JAIL_PYTHON=/usr/bin/python3 "$TJ" bash "$E/modify-script.sh" > "$E/c4-pin.out" 2>&1
echo "C4 rc=$?"
cat "$E/c4-pin.out"

echo "== DONE rig C"
