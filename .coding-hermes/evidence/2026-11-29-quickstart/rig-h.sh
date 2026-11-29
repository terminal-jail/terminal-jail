#!/usr/bin/env bash
# rig H: confirm the double-embed E2BIG and the list composition.
set -u
R=/home/kara/.hermes/cache/scratch/tj-df-20261129-2123
E=$R/evidence
REPO=/home/kara/terminal-jail

echo "== H1: double-embed exec (the sync command's actual shape)"
b64=$(git -C "$REPO" ls-files --cached --ignored --exclude-standard | base64 -w0)
echo "single_b64_chars=${#b64}"
both="[ -n '$b64' ] && printf %s '$b64'"
echo "argv_word_chars=${#both} (limit 131072)"
/usr/bin/timeout 5 /bin/echo "$both" > /dev/null 2>"$E/h1.err"
echo "h1 rc=$? (126 with E2BIG = mechanism confirmed)"
cat "$E/h1.err"

echo "== H2: list composition by top dirs (growth attribution)"
git -C "$REPO" ls-files --cached --ignored --exclude-standard | cut -d/ -f1-2 | sort | uniq -c | sort -rn | head -8

echo "== H3: threshold arithmetic"
raw=$(git -C "$REPO" ls-files --cached --ignored --exclude-standard | wc -c)
echo "raw_list_bytes=$raw base64≈$(( raw * 4 / 3 )) argv≈$(( raw * 8 / 3 )) limit=131072"
echo "raw_threshold_for_E2BIG=$(( 131072 * 3 / 8 ))"

echo "== DONE rig H"
