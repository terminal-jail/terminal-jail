#!/usr/bin/env bash
# tj-df-20261129 rig A: fresh-user documented install + quickstart workflow at HEAD.
# Dogfood lane - user seat only. No repo mutation. Outputs under evidence/.
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
REPO=/home/kara/terminal-jail
H=$R/home
TJ="$H/.local/bin/terminal-jail"
cd "$REPO" || exit 9

echo "== context: loadavg=$(cat /proc/loadavg) HEAD=$(git rev-parse --short HEAD)"
echo "== context: hyperfine=$(command -v hyperfine || echo ABSENT) canary=$(ls /run/user/1000/tj-canary 2>/dev/null || echo ABSENT)"

echo "== ARM a1: documented install (./install.sh) into scratch HOME"
env HOME="$H" bash ./install.sh > "$E/install.log" 2>&1
rc=$?
echo "a1 install rc=$rc"
grep -E "containment ceiling|done\.|PATH block|skipped|WARNING" "$E/install.log" | head -8

echo "== ARM a2: version smoke"
"$TJ" --version; echo "a2 rc=$?"

echo "== ARM a3: host classification (documented Step 1)"
python3 scripts/pidns-capability-probe.py 2>&1 | tail -2
python3 scripts/fs-isolation-probe.py 2>&1 | tail -2
python3 scripts/landlock-capability-probe.py 2>&1 | tail -2

echo "== ARM a4: PID namespace inequality (host vs jail inode)"
echo "host: $(readlink /proc/self/ns/pid)"
"$TJ" sh -c 'readlink /proc/self/ns/pid'; echo "a4 jail rc=$?"

echo "== ARM a5: block shape (rm -rf / -> exit 126)"
"$TJ" rm -rf / > "$E/a5-block.out" 2>&1
echo "a5 rc=$? (expect 126)"
cat "$E/a5-block.out"

echo "== ARM a6: --user identity scrub"
"$TJ" --user sh -c 'echo "$USER $LOGNAME $HOME"'; echo "a6 rc=$?"

echo "== ARM a7: --user PID namespace + proc view"
"$TJ" --user sh -c 'readlink /proc/self/ns/pid; cat /proc/self/status | grep -E "NSpid|NoNewPrivs" | head -2'; echo "a7 rc=$?"

echo "== ARM a8: auto-sandbox modify path (bash script runs)"
printf 'echo modify-ran rc-inner=$?\n' > "$E/modify-script.sh"
"$TJ" bash "$E/modify-script.sh"; echo "a8 rc=$?"

echo "== ARM a9: JSON bridge - allow/block shapes"
mkdir -p "$R/empty-rules"
printf '{"command": "echo hello"}\n' | env TERMINAL_JAIL_INTERRUPTOR_RULES_DIR="$R/empty-rules" TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR="$R/empty-rules" python3 plugin/terminal_jail/interruptor_bridge.py
printf '{"command": "rm -rf /"}\n' | env TERMINAL_JAIL_INTERRUPTOR_RULES_DIR="$R/empty-rules" TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR="$R/empty-rules" python3 plugin/terminal_jail/interruptor_bridge.py

echo "== ARM a10: rules drift probe (documented verify step)"
python3 scripts/rules-drift-probe.py 2>&1 | tail -3; echo "a10 rc=$?"

echo "== ARM a11: Landlock fs tier canary (if fixture present)"
if [ -f /run/user/1000/tj-canary ]; then
  "$TJ" cat /run/user/1000/tj-canary > "$E/a11-canary.out" 2>&1
  echo "a11 tier-on rc=$?"
  env LANDLOCK=0 "$TJ" cat /run/user/1000/tj-canary > "$E/a11-canary-off.out" 2>&1
  echo "a11 tier-off rc=$?"
else
  echo "a11 SKIPPED: no canary fixture"
fi

echo "== ARM a12: net egress tier opt-in denial control"
env TERMINAL_JAIL_LANDLOCK_NET=1 "$TJ" curl -s -o /dev/null -m 5 http://127.0.0.1:9090/ > "$E/a12-net.out" 2>&1
echo "a12 rc=$?"
tail -3 "$E/a12-net.out"

echo "== DONE rig A"
