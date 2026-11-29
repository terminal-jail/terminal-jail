# Dogfood 2026-11-29 — fresh-user quickstart at the PERF-006/007 head, and why the install leg is dead

Tick: `terminal-jail-dogfood-2026-11-29-21-23-01` (first delivery; gateway count 1)
HEAD: `d1f02867b0175635daf112605a0b0646bb0a1acd` (= origin/main, clean tree, 0/0 parity after fetch)
Host: dev host, loadavg 11.8-15.9 / 16 cores at the measured times
Rig: `/home/kara/.hermes/cache/scratch/tj-df-20261129-2123/` (scripts `rig-a.sh` … `rig-h.sh`, installed
scratch HOME `home/`, outputs `evidence/`). Nothing in the repo was modified by any arm.

## Promise (null hypothesis)

A fresh user can install terminal-jail from the documented checkout (`./install.sh`, no root), classify
the host, run contained commands through the CLI with an honest allow/block/modify firewall and
kernel-tiered filesystem containment, and drive the same verdicts from the JSON bridge — all while the
product's own remedies lead to working states rather than dead ends.

## What a user actually did

1. Installed from the checkout into a scratch HOME: `env HOME=<rig>/home bash ./install.sh` → rc=0,
   `done.`, and the containment-ceiling line `fs tier CAN engage and net (egress) tier CAN engage
   (Landlock ABI 8 >= 4)`.
2. `terminal-jail --version` → `terminal-jail 1.3.4`.
3. Classified the host: `pidns-capability-probe.py` → `FULL (backend: bwrap)`;
   `fs-isolation-probe.py` → `DEGRADED: mapped launch failed (unshare: setgroups failed: Operation not
   permitted)` — the AppArmor `unprivileged_userns` host class; `landlock-capability-probe.py` → fs-tier
   enforcement **denied** under the empty domain (probe healthy), and net egress denied.
4. Real verdicts through the CLI (all with the installed binary):
   - allow: `terminal-jail echo …` rc=0, `proc_view=private (bwrap backend)`, jail PID inode
     `pid:[4026534436]` vs host `pid:[4026531836]`, `NSpid 6`, `NoNewPrivs 1`.
   - block: `terminal-jail rm -rf /` → rc=126, boxed `COMMAND BLOCKED — builtin-rm-rf-root`, provenance
     `layer: yaml`.
   - identity scrub: `--user sh -c 'echo "$USER $LOGNAME $HOME"'` → `nobody nobody /nonexistent`.
   - auto-sandbox modify: unpinned → the documented named refusal naming the uv-venv `python3`
     (`auto-sandbox modify unavailable … which the filesystem tier's Landlock domain cannot execute`),
     rc=2 — correct, fail-closed (TJ-REVIEW-074-R2 contract).
   - JSON bridge: `echo hello` → `{"action":"allow","rule_id":"allow-echo","layer":"engine"}`;
     `rm -rf /` → `{"action":"block","rule_id":"builtin-rm-rf-root"}` — byte-for-byte the documented
     transcripts.
   - documented verify step `python3 scripts/rules-drift-probe.py` → `RESULT: drift=0 overridden=55
     corrupt=0 …`, rc=0.
5. Fs-tier canary pair (mode-600 `/run/user/1000/tj-canary`, one variable):
   - default tier: `cat` denied (rc=1, `Permission denied`);
   - `TERMINAL_JAIL_LANDLOCK=0`: readable (rc=0, `SECRET-CANARY`).
   Auto-sandbox shape (`make canary`): default tier rc=2, `TERMINAL_JAIL_LANDLOCK=0` rc=0 readable.
   **The fs tier is genuinely enforced on the plain-allow and auto-sandbox paths.**
6. Net egress tier: `TERMINAL_JAIL_LANDLOCK_NET=1 terminal-jail curl …` → `Immediate connect fail for
   127.0.0.1: Permission denied` (errno 13 EACCES from the kernel tier), one-shot banner
   `kernel egress tier APPLIED — TCP connect() restricted to ports [22, 53, 80, 443]`.

### Rig corrections (probe errors, NOT product failures — disclosed for the next fire)

- `LANDLOCK=0` is the WRONG knob; the wrapper reads `TERMINAL_JAIL_LANDLOCK` (`standalone/terminal-jail:184`).
  Two early "tier-off" arms that used `LANDLOCK=0` stayed tiered and read as "denied both ways" — that
  was the rig, and re-running with the correct variable produced the clean pair above.
- `hyperfine <binary> echo probe` passes THREE positional args = three benchmark commands; hyperfine
  benchmarked the bare binary, got the usage banner (rc=2). Correct shape: one quoted command string.
- Running from `cwd == $HOME` makes the wrapper decline the workdir grant on purpose
  (`refuse to grant HOME wholesale as the workdir`) and print the TRUE warning
  `Landlock filesystem tier not applied (working directory or HOME unavailable)` — rc=0, commands run.
  Not a false warning; run from a workdir for tiered launches.

## Errors found (both filed, both new — no prior row for either premise)

### TJ-DF-079 (P1) — fresh-machine install leg is deterministically dead (harness)

Following the product's mandatory install leg (`bash ~/.hermes/scripts/bunker-qa.sh launch
/home/kara/terminal-jail`) on this tick: target binding `verdict=bound`, agent `c24df780` spawned on
bunker-mvp, then

```
ERROR: repo sync failed — /home/kara/.hermes/scripts/bunker-qa.sh: line 979: /usr/bin/timeout: Argument list too long
→ destroying temp agent c24df780
TEARDOWN-GONE
```

Identical failure on 2026-11-26 (agent `5225eba4`, evidence in `~/.hermes/qa/terminal-jail-dogfood-20261126-192023/`).
Mechanism (red-proved by direct exec): `sync_repo` base64s the tracked-but-ignored path list and splices
it **twice** into one ssh argv word (`bunker-qa.sh:1855-1856`, `:1876`, `:1923`). 53,564 raw bytes →
71,420 b64 chars → argv word 142,865 chars > `MAX_ARG_STRLEN` 131,072 → E2BIG at `:979` (rc=126,
identical text reproduced with a 140,000-char test arg; the single 71,420-char copy executes rc=0).
1,050 of 1,056 list entries are tracked-but-ignored `.gitreins/history` dirs — the list grows with every
judge run; 2026-11-23 synced fine, 2026-11-26 and 2026-11-29 both fail. Hosts are NOT the blocker:
bunker-las-02 `:10001` → 404 (alive), bunker-las-03 `:10001` → 400 (alive), and bunker-mvp spawned the
agent successfully — the failure is controller-side transport. Fix direction: embed the list once or
ship it over stdin (the harness already did exactly this for the run script at `:5626-5636`).

### TJ-DF-080 (P2) — the documented remedy leads into a raw crash (product)

Unpinned auto-sandbox correctly refuses with a named cause. The refusal's OWN remedy #1 — "point
`TERMINAL_JAIL_PYTHON` at an interpreter that lives under a prefix the filesystem tier's grant set
covers" — with `TERMINAL_JAIL_PYTHON=/usr/bin/python3` + tiers on produces:

```
/usr/bin/python3: can't open file '<install>/landlock-loader.py': [Errno 13] Permission denied
```

rc=2, **no** `terminal-jail:` named verdict line. `TERMINAL_JAIL_LANDLOCK=0` runs rc=0 — one variable.
Mechanism: the loader-readability preflight (`standalone/terminal-jail:1338`,
`plugin/terminal_jail/interruptor/landlock.py:1238`) checks the UNRESTRICTED engine context; the
attached domain's allowlist (HOME file reads are per-path; `~/.hermes` is deliberately not granted —
`landlock.py:836-840`) then denies the loader's own in-namespace re-attach read. The install at
`~/.hermes/cache/scratch/...` is exactly the uncovered shape (`/tmp` installs work — temp dirs are
granted, which is why 2026-11-20/23 rigs never hit this). Distinct stage from TJ-DF-077 (payload
interpreter; fixed 3278b392): here the payload is `bash` and the denied file is the tier's own loader.

## Perf (Step 2b) — nothing user-noticeable, no PERF row

| arm | result | loadavg |
|---|---|---|
| warm one-shot `echo` (plain loop, repo workdir, tier on), n=10 | 243-319 ms rc=0 (median ≈279) | 15.2-16.0/16c |
| same from `cwd=$HOME` (tier declines), n=10 | 216-275 ms rc=0 | 11.8-14.5/16c |
| cold arms, fresh state roots (runs 2-3) | 0.40 s / 0.32 s | 14.1-15.3/16c |
| runtime floor (`--version`, 3×) | 0.03 s | — |
| resident bridge p50, `scripts/bench_bridge.py --n 30` | small 4.3 ms / 8 KB 4.5 ms / 20 KB 5.9 ms; one-shot p50 87-103 ms; cost guard OK | 14-16 |
| bridge one-shot p50 (harness ceiling 200 ms) | 103.2 ms worst — inside guard | — |

The headline number matches the recorded tier-on level (2026-11-23 measured 352 ms at loadavg 48-49;
this window 243-319 ms at loadavg ~15 — same floor, different contention). Resident p50 4-6 ms is at or
below the PERF-006 implementation figure (6.64 ms). Nothing a user would feel; **no PERF row filed**,
per the standing rule that a win nobody can feel is not a finding.

## Install leg — SKIPPED (explicit, harness-blocked): TJ-DF-081

Hosts reachable, `bunker-qa.sh resolve` bound to the canonical root, agent spawned and destroyed — but
the sync E2BIG (TJ-DF-079) killed the leg before any install cell. No battery PASS is claimed, and none
silently skipped. `TJ-DF-069` (deferred on "bunkerd unreachable") now has a measured replacement
blocker: the harness transport, not the host.

## Verdict

🟡 **PROMISING-BUT-ROUGH** — the product itself worked on every documented surface tested (install,
containment, block/allow/modify, bridge, drift probe, both Landlock tiers), and its own failure modes
stayed fail-closed and named, with one exception: the documented remedy #1 for an un-coverable
interpreter leads into a raw loader EACCES instead of a working state or a named refusal (TJ-DF-080).
The mandatory fresh-machine install leg cannot run at all until the harness sync transport is fixed
(TJ-DF-079) — and that is a harness defect, not a product one.

## Unverified / carried

- No fresh-machine battery or install ledger for this tree (TJ-DF-081 records the skip).
- A true page-cache-cold timing was not attempted (the ~0.3 s cold vs ~0.28 s warm spread is inside the
  bwrap-launch noise band; the startup floor is 0.03 s).
- The 2026-11-26 fire's `--detail` E2BIG finding was always the same defect filed here as TJ-DF-079;
  its "harness finding UNFILED due to lane board-write prohibition" line is now superseded.
- The fs-tier canary fixture `/run/user/1000/tj-canary` predates this run (Nov 20) and is still mode-600
  kara-owned; both arms were re-proved against it this run.
