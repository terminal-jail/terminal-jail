#!/usr/bin/env bash
# rig G: attribute the E2BIG precisely - kernel arg limits vs actual payload sizes.
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
REPO=/home/kara/terminal-jail

echo "== G1: kernel limits"
getconf ARG_MAX
getconf PAGESIZE 2>/dev/null || getconf PAGE_SIZE 2>/dev/null

echo "== G2: exact sync payload sizes"
b64=$(git -C "$REPO" ls-files --cached --ignored --exclude-standard | base64 -w0)
echo "readd_b64_chars=${#b64}"
git -C "$REPO" ls-files --cached --ignored --exclude-standard | wc -c

echo "== G3: exec with the real 71KB b64 as ONE argv word"
/usr/bin/timeout 5 /bin/echo "$b64" > /dev/null
echo "g3 rc=$? (0 = 71KB arg executes fine)"

echo "== G4: exec with 140KB single arg (expect E2BIG if MAX_ARG_STRLEN=128KB)"
big=$(printf 'x%.0s' $(seq 1 140000))
/usr/bin/timeout 5 /bin/echo "$big" > /dev/null 2>"$E/g4.err"
echo "g4 rc=$?"
cat "$E/g4.err"

echo "== G5: harness env at exec - is anything exported large by the script?"
bash -c 'env | wc -c' 2>/dev/null || echo "inline bash -c blocked; skip"

echo "== DONE rig G"
