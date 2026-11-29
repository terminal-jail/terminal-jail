#!/usr/bin/env python3
"""File the three dogfood findings for tick terminal-jail-dogfood-2026-11-29-21-23-01."""

import subprocess
import sys

ROOT = "-C"
REPO = "/home/kara/terminal-jail"


def bc(*args):
    r = subprocess.run(
        ["boardctl", ROOT, REPO] + list(args), capture_output=True, text=True
    )
    print("rc=%d %s" % (r.returncode, " ".join(args[:2])))
    if r.stdout.strip():
        print(r.stdout.strip()[:600])
    if r.stderr.strip():
        print("STDERR:", r.stderr.strip()[:600])
    return r.returncode


TICK = "terminal-jail-dogfood-2026-11-29-21-23-01"

# ---------------------------------------------------------------- TJ-DF-079
r1 = bc(
    "create",
    "--id",
    "TJ-DF-079",
    "--type",
    "bug",
    "--priority",
    "P1",
    "--complexity",
    "3",
    "--title",
    "[P1] bunker-qa.sh sync_repo E2BIG on this repo: the tracked-but-ignored re-add list is base64'd TWICE into one ssh argv word (142,865 chars > MAX_ARG_STRLEN 131,072), so every fresh-machine install leg dies before any install cell (reproduced 2026-11-26 agent 5225eba4 and 2026-11-29 agent c24df780)",
    "--capability-tags",
    "qa-harness,bunker,sync,install,fresh-machine",
    "--acceptance-criteria",
    "1) After the fix, `bash ~/.hermes/scripts/bunker-qa.sh launch /home/kara/terminal-jail` on any reachable host completes the repo-sync cell: the launch output no longer carries `/home/kara/.hermes/scripts/bunker-qa.sh: line 979: /usr/bin/timeout: Argument list too long`, and the run's evidence ledger carries no `run_battery FAIL ... repo sync failed` row for the fresh-install cell.\n"
    "2) Red-proof of the current shape, no host needed: build the exact remote-script argv word the harness builds today, `[ -n '<b64>' ] && printf %s '<b64>'` with b64 = base64 -w0 of `git -C /home/kara/terminal-jail ls-files --cached --ignored --exclude-standard` (measured 2026-11-29: 53,564 raw bytes, 71,420 b64 chars, argv word 142,865 chars) and show it dies rc=126 with `Argument list too long` while the SAME b64 embedded ONCE (71,420 chars) executes rc=0. Quote both rcs.\n"
    "3) The fix transports the list without a duplicated inline copy (stdin channel like the run-script fix at bunker-qa.sh:5626-5636, or a single reference), and sync semantics are preserved: the agent snapshot still force-adds exactly the tracked-but-ignored paths (QA-DIGEST-20260933 behavior), demonstrated by a fixture repo whose ignored-but-tracked file must appear in the agent tree's `git ls-files`.\n"
    "4) Threshold math is stated in the fix: raw list > 49,152 bytes (131072*3/8) triggers the failure; the current list grows monotonically with .gitreins/history (1,050 of 1,056 entries on 2026-11-29).\n"
    "GATE ARM: Run the literal launch command above; expect the fresh-install cell to reach SYNC-OK instead of the E2BIG FAIL row.",
    "--reasoning",
    "DOGFOOD TICK {TICK}. Reproduced live this tick AND on 2026-11-26 (then unfiled because that fire ran under a board-write-prohibited lane).\n"
    "EVIDENCE 2026-11-29: launch output: `TARGET-BINDING ... verdict=bound` then `-> agent=c24df780 @ bunker-mvp (tailscale)`, `-> CELL fresh-install: sync repo -> ~/qa-terminal-jail`, `ERROR: repo sync failed - /home/kara/.hermes/scripts/bunker-qa.sh: line 979: /usr/bin/timeout: Argument list too long`, `-> destroying temp agent c24df780`, `TEARDOWN-GONE`, exit 1. Evidence rows at /home/kara/.hermes/cache/scratch/tj-df-20261129-2123/evidence/qa-evidence.jsonl. The 2026-11-26 fire recorded the identical failure for agent 5225eba4 at ~/.hermes/qa/terminal-jail-dogfood-20261126-192023/evidence.jsonl line 2 (`repo sync failed in launch phase (server=bunker-mvp agent=5225eba4): ... line 979: /usr/bin/timeout: Argument list too long`).\n"
    "MECHANISM (verified by direct exec, rig H at /home/kara/.hermes/cache/scratch/tj-df-20261129-2123/): sync_repo computes sync_readd_b64 = base64 of `git ls-files --cached --ignored --exclude-standard` (bunker-qa.sh:1855-1856) and splices it TWICE into the remote script string at :1876 and :1923 (`if [ -n '<b64>' ]; then printf %s '<b64>' | ...`). One ssh argv word therefore carries 2x71,420 = 142,865 chars > MAX_ARG_STRLEN 131,072 (getconf ARG_MAX 2,097,152; a 140,000-char single arg reproduces the identical `line N: /usr/bin/timeout: Argument list too long` rc=126). Single copy (71,420) executes rc=0. The harness already fixed this exact class for the run script (QA-BUNKER-40 comment at :5626-5632, stdin not argv) but the sync re-add list still rides argv.\n"
    "GROWTH DRIVER: 1,050 of 1,056 list entries are .gitreins/history (tracked-but-ignored gitreins verdict dirs), which grows with every judge run; 2026-11-23 synced fine, the 2026-11-26 and 2026-11-29 fires both fail. Also note this row is host-independent: las-02/03 are alive and bunker-mvp spawned agent c24df780 fine; the failure is in the controller-side sync transport.\n"
    "IMPACT: the fresh-machine install leg (mandatory in every dogfood tick and the QA lane) is deterministically dead for this repo until either the transport is fixed or the tracked .gitreins/history set is trimmed; TJ-DF-081 records this tick's SKIPPED-install verdict.".replace(
        "{TICK}", TICK
    ),
)

# ---------------------------------------------------------------- TJ-DF-080
r2 = bc(
    "create",
    "--id",
    "TJ-DF-080",
    "--type",
    "bug",
    "--priority",
    "P2",
    "--complexity",
    "3",
    "--title",
    "[P2] auto-sandbox modify dies with a RAW `/usr/bin/python3: can't open file '<install>/landlock-loader.py': [Errno 13]` (rc=2, no named terminal-jail verdict) when the documented TERMINAL_JAIL_PYTHON remedy meets an install root outside the fs-tier grant set - loader readability is preflighted only in the UNRESTRICTED engine context",
    "--capability-tags",
    "landlock,fs-tier,wrapper,interpreter-resolution,graceful-degradation",
    "--acceptance-criteria",
    "1) Reproduce both arms from a scratch-HOME install whose install root is under ~/.hermes (deliberately not granted by the tier layout, landlock.py:836-840): (a) `env TERMINAL_JAIL_PYTHON=/usr/bin/python3 <install>/terminal-jail bash <script>` -> today rc=2 with the raw line `/usr/bin/python3: can't open file '<install>/landlock-loader.py': [Errno 13] Permission denied` and NO `terminal-jail:` named line; (b) same arm + `TERMINAL_JAIL_LANDLOCK=0` -> rc=0, payload runs. Quote both outputs.\n"
    "2) Post-fix, arm (a) must either (i) run rc=0 (the loader path covered by the launch's own grant set), or (ii) refuse with the named `terminal-jail: auto-sandbox modify unavailable (...)` verdict naming the loader path, that it is outside the fs tier grant set, command-not-run, and the remedies - never a bare python3 subprocess error.\n"
    "3) Negative arm: whatever grant is widened, the credential deny must survive - `terminal-jail cat <home>/.ssh/<any file>` stays denied (rc != 0, permission-denied), and build_layout must not grant HOME wholesale.\n"
    "4) The plain-allow tier pair stays honest: `terminal-jail cat /run/user/1000/tj-canary` denied under the default tier and readable with TERMINAL_JAIL_LANDLOCK=0 (measured 2026-11-29 rc=1 / rc=0).\n"
    "5) Regression test covers the uncovered-install-root shape (CI-runnable, no live install dependency).\n"
    "GATE ARM: Run arm (a); expect no bare `can't open file '...landlock-loader.py'` line - either rc=0 or the named auto-sandbox verdict.",
    "--reasoning",
    "DOGFOOD TICK {TICK}, HEAD d1f02867, fresh checkout install 1.3.4 into a scratch HOME at /home/kara/.hermes/cache/scratch/tj-df-20261129-2123/home (ambient PATH python3 on this host is the harness uv venv /home/kara/.hermes/installs/b0e47ae07995f891/.../venv/bin/python3, which the fs tier cannot cover).\n"
    "ARMS (all quoted in the run log; rig scripts rig-a.sh/rig-b.sh/rig-c.sh in the same scratch dir): (a8) unpinned `terminal-jail bash script.sh` -> the documented named refusal `auto-sandbox modify unavailable (the rewrite's payload starts with the interpreter 'python3' (<venv>), which the filesystem tier's Landlock domain cannot execute for 'bash')` rc=2 - CORRECT (TJ-REVIEW-074-R2/077 contract, TJ-DF-077 complete). Following the refusal's OWN remedy #1 (`point TERMINAL_JAIL_PYTHON at an interpreter that lives under a prefix the grant set covers`) with TERMINAL_JAIL_PYTHON=/usr/bin/python3 -> preflight passes, the tail starts, and dies RAW: `/usr/bin/python3: can't open file '<install>/landlock-loader.py': [Errno 13] Permission denied`, rc=2, no named verdict. Remedy #2 (TERMINAL_JAIL_LANDLOCK=0) -> rc=0, payload runs (one variable: the tier is the denier and the refusal shape is the tier, not the interpreter).\n"
    "MECHANISM: the wrapper's `_loader_readable_by_launch()` check (standalone/terminal-jail:1338, plugin/terminal_jail/interruptor/landlock.py:1238) validates the loader in the UNRESTRICTED engine context, where it is readable; the launch's attached domain (allowlist model, ~/.hermes deliberately NOT granted - landlock.py:836-840 'The documented config exception does not grant the rest of ~/.hermes') then denies the loader's OWN in-namespace re-attach read. Distinction from TJ-DF-077 (fixed 3278b392, complete): there the PAYLOAD interpreter was the deny; here the payload is `bash` (coverable) and the denied file is the tier's own loader - one stage later in the same launch.\n"
    "WHY IT MATTERS: install.sh documents scratch installs and skips the PATH block for /tmp prefixes (temp dirs ARE granted, so /tmp rigs worked in 2026-11-20/23); a scratch HOME under HOME (e.g. ~/.hermes/... or any .hermes-adjacent dir) hits this. The remedy text the refusal prints leads the user straight into a raw crash with no named cause - the exact contract class TJ-DF-077 was filed for.".replace(
        "{TICK}", TICK
    ),
)

# ---------------------------------------------------------------- TJ-DF-081
r3 = bc(
    "create",
    "--id",
    "TJ-DF-081",
    "--type",
    "chore",
    "--priority",
    "P2",
    "--complexity",
    "1",
    "--title",
    "[dogfood:P2] SKIPPED-install-bunker (2026-11-29 fire): fresh-machine battery could not run - launch on bunker-mvp spawned agent c24df780 and the repo sync died E2BIG (TJ-DF-079) before any install cell; teardown proven GONE",
    "--capability-tags",
    "install,fresh-machine,bunker,evidence-gap,dogfood",
    "--acceptance-criteria",
    "1) Close only when a fresh-machine battery on a reachable host completes for the THEN-current tree: `bash ~/.hermes/scripts/bunker-qa.sh launch /home/kara/terminal-jail` reaches the fresh-install + tests cells and `collect` yields a terminal ledger recording the installed HEAD, `terminal-jail --version`, and the loader path; cite the ledger path and its cells.\n"
    "2) This row is blocked by TJ-DF-079: if `grep -c 'Argument list too long' <launch output>` is non-zero, the row stays open and a new skip row is not needed (cite this id).\n"
    "3) The new ledger's HEAD must satisfy `git merge-base --is-ancestor RECORDED-LEDGER-HEAD HEAD` (exit 0) with an empty product diff under standalone/terminal-jail and plugin/terminal_jail/_bundled/terminal-jail at close time (same identity discipline TJ-DF-069 already carries).\n"
    "GATE ARM: Run the literal launch command; expect a sync that reaches the fresh-install cell (or a named blocker other than TJ-DF-079).",
    "--reasoning",
    "DOGFOOD TICK {TICK}. Install-leg census this tick (read-only probes): bunker-las-02 :10001 http=404 (alive), bunker-las-03 :10001 http=400 (alive) - so this is NOT an unreachable-host skip; `bunker-qa.sh resolve /home/kara/terminal-jail` printed the canonical product root (verdict=bound). The launch spawned a fresh agent c24df780 on bunker-mvp and the controller-side repo sync failed deterministically: `line 979: /usr/bin/timeout: Argument list too long` (root cause and red-proof: TJ-DF-079), then `destroying temp agent c24df780` / `TEARDOWN-GONE` - no install cell ran, no ledger exists for this tree.\n"
    "A re-launch on another host would hit the same controller-side transport failure (host-independent), so the leg was NOT retried blindly; the harness defect is TJ-DF-079's to fix. Prior art: TJ-DF-069 (deferred 2026-11-28 on the OLD bunker-mvp :8765 probe) - that row's documented launch route is the same bunker-qa.sh path this fire exercised end-to-end, so 079 now supersedes its 'host unreachable' framing with a measured harness blocker.\n"
    "No credential minted, no repo visibility/permission change, no disabled project touched; the temp agent was destroyed by the harness and its absence is proven by the TEARDOWN-GONE line plus the per-agent teardown census the harness prints.".replace(
        "{TICK}", TICK
    ),
)

print("ROW-RCS", r1, r2, r3)

# events
for tid, note in [
    (
        "TJ-DF-079",
        "dogfood tick %s: launch of fresh-machine battery reproduced the sync E2BIG (agent c24df780); mechanism red-proved: double-embedded b64 argv word 142,865 chars > 131,072"
        % TICK,
    ),
    (
        "TJ-DF-080",
        "dogfood tick %s: documented TERMINAL_JAIL_PYTHON remedy leads to a raw landlock-loader.py EACCES with no named verdict when install root is outside the tier grant set"
        % TICK,
    ),
    (
        "TJ-DF-081",
        "dogfood tick %s: install leg SKIPPED on harness blocker TJ-DF-079 (hosts reachable, agent spawned, sync E2BIG, teardown GONE)"
        % TICK,
    ),
]:
    bc(
        "event",
        "--type",
        "task_created",
        "--task-id",
        tid,
        "--actor",
        "dogfood-lane",
        "--detail-text",
        note,
    )

sys.exit(0 if (r1 == r2 == r3 == 0) else 1)
