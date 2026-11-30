"""TJ-DF-080 — the modify path proves the tier loader's own read in-launch.

The board's repro: a scratch-HOME install whose install root sits under a
``~/.hermes``-shaped credential surface (never granted by the tier's allowlist,
``landlock.py`` ``build_layout``). The engine preflights its loader only in its
own UNRESTRICTED context (``_loader_readable_by_launch``), the wrapper's
``test -r`` probe runs before any domain exists, and the TJ-REVIEW-074 head
proof only executes the head interpreter (``-c pass`` reads no script file).
The launch therefore passed every preflight, applied the domain, and died INSIDE
it at the payload's first open: ``/usr/bin/python3: can't open file
'<install>/landlock-loader.py': [Errno 13] Permission denied`` — rc=2 after a
clean ``Command modified by auto-sandbox`` verdict, with no named terminal-jail
surface. The fix proves that OPEN inside the exact launch (the wrapper's loader
applies the domain, the rewrite's prefix creates the namespace, a bash inside
both opens the file) and refuses through the named ``auto-sandbox modify
unavailable`` verdict when it fails, naming the loader path, the fs-tier cause,
command-not-run, and both remedies. The sibling class (the tier attach skipped
because the loader is unreadable in the namespace context while the rewrite
still carries the engine's tail) refuses named instead of exec'ing a launch
whose payload cannot start.

Layers, mirroring the TJ-REVIEW-074 module:

* seam tests (deterministic, no host tier): the helper block is extracted and
  driven with the proofs stubbed, pinning the WIRING — ``prepare`` proves the
  ENGINE-spliced loader path (not the wrapper's own) and refuses named on a
  failed proof, with an adversarial negative control in both directions;
* live-rig tests (host-tier-gated, no live install dependency): ``install.sh``
  builds a real scratch-HOME install under a ``.hermes`` root inside tmp_path
  and the real wrapper + real bridge run all three acceptance arms.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from refusal_test_support import skip_namespace_refusal

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CLI_SCRIPT = PROJECT_ROOT / "standalone" / "terminal-jail"
BRIDGE_SCRIPT = PROJECT_ROOT / "plugin" / "terminal_jail" / "interruptor_bridge.py"
INSTALLER = PROJECT_ROOT / "install.sh"

MARKER = "TJDF080-MARKER"
PAYLOAD = f"echo {MARKER} rc-inner=$?\n"


# ── seam tests: the prepare wiring, deterministic, no host tier ──────────────


def _helper_block() -> str:
    """The modify-tier helper block, extracted verbatim from the wrapper."""
    source = CLI_SCRIPT.read_text(encoding="utf-8")
    start = source.index("_tj_modify_tier_tail() {")
    end = source.index("_tj_launch_composed() {")
    return source[start:end]


def _driver(
    proof_body: str, cmd_str: str, pin: str = ""
) -> subprocess.CompletedProcess[str]:
    """Drive the REAL ``_tj_modify_tier_head_prepare`` with the proofs stubbed.

    ``proof_body`` replaces ``_tj_modify_tier_loader_readable`` — the launch
    boundary this module's live rigs exercise for real. The stub records its
    argument so the tests can assert prepare proved the ENGINE's loader path.
    """
    script = (
        _helper_block()
        + f"""
_tj_modify_tier_head_startable() {{ return 0; }}
_tj_modify_tier_loader_readable() {{
    printf '%s\\n' "$1" >> "$TJ80_PROOF_LOG"
    {proof_body}
}}
CMD_STR={cmd_str}
MODIFIED_COMMAND=bash
TERMINAL_JAIL_PYTHON={pin}
_TJ_BRIDGE_PY={{"${{TERMINAL_JAIL_PYTHON:-python3}}"}}
_tj_modify_tier_head_prepare
printf 'PREFLIGHT_PASSED\\n'
"""
    )
    return subprocess.run(
        ["/bin/bash", "-c", script],
        env={
            **os.environ,
            "TJ80_PROOF_LOG": os.environ["TJ80_PROOF_LOG"],
        },
        text=True,
        capture_output=True,
        check=False,
    )


# A rewrite whose tail names an ENGINE loader DIFFERENT from the wrapper's own
# (the mixed-layout adversarial case): the refusal must name the file the
# payload actually opens.
CMD_STR_ENGINE_LOADER = (
    "unshare --user --pid --fork --kill-child=SIGKILL bash -c "
    "'/usr/bin/python3 /rig/engine-install/lib/landlock-loader.py -- bash payload.sh'"
)
CMD_STR_NO_TAIL = (
    "unshare --user --pid --fork --kill-child=SIGKILL bash -c 'bash payload.sh'"
)
WRAPPER_LOADER = "/rig/wrapper-install/lib/landlock-loader.py"


def _bash_quoted(cmd_str: str) -> str:
    """The assignment value the driver script needs: a double-quoted string."""
    return '"' + cmd_str + '"'


@pytest.fixture
def proof_log(tmp_path: Path) -> Path:
    os.environ["TJ80_PROOF_LOG"] = str(tmp_path / "proof.log")
    yield Path(os.environ["TJ80_PROOF_LOG"])
    os.environ.pop("TJ80_PROOF_LOG", None)


@pytest.mark.standalone_cli
def test_failed_loader_proof_refuses_named_naming_the_engine_loader(
    proof_log: Path,
) -> None:
    result = _driver("return 1", _bash_quoted(CMD_STR_ENGINE_LOADER))

    assert result.returncode == 2, result.stderr
    assert "PREFLIGHT_PASSED" not in result.stdout
    verdicts = [
        line
        for line in result.stderr.splitlines()
        if "auto-sandbox modify unavailable" in line
    ]
    assert len(verdicts) == 1, result.stderr  # exactly ONE named line
    # Names the file the PAYLOAD opens (the engine-spliced path), never the
    # wrapper's own loader from a different install.
    assert "/rig/engine-install/lib/landlock-loader.py" in verdicts[0], verdicts[0]
    assert "/rig/wrapper-install" not in verdicts[0], verdicts[0]
    # The fs-tier cause, command-not-run, and both remedies.
    assert "command not run" in verdicts[0], verdicts[0]
    assert "read allowlist" in verdicts[0], verdicts[0]
    assert "TERMINAL_JAIL_LANDLOCK=0" in verdicts[0], verdicts[0]
    assert "Graceful Degradation" in verdicts[0], verdicts[0]
    # The proof was asked about the ENGINE's loader, not the wrapper's.
    assert proof_log.read_text().splitlines() == [
        "/rig/engine-install/lib/landlock-loader.py"
    ]


@pytest.mark.standalone_cli
def test_green_loader_proof_proceeds_to_launch(proof_log: Path) -> None:
    result = _driver("return 0", _bash_quoted(CMD_STR_ENGINE_LOADER))

    assert result.returncode == 0, result.stderr
    assert "PREFLIGHT_PASSED" in result.stdout
    assert "auto-sandbox modify unavailable" not in result.stderr
    assert proof_log.exists()  # the proof ran (and passed), not a no-op


@pytest.mark.standalone_cli
def test_prepare_without_a_tier_tail_skips_the_proof(proof_log: Path) -> None:
    """A payload that starts with the command itself has no loader to prove."""
    result = _driver("return 1", _bash_quoted(CMD_STR_NO_TAIL))

    assert result.returncode == 0, result.stderr
    assert "PREFLIGHT_PASSED" in result.stdout
    assert not proof_log.exists(), "the proof ran without a tier tail in the payload"


@pytest.mark.standalone_cli
def test_loader_proof_proves_the_open_inside_the_real_launch_shape() -> None:
    """The REAL proof (unstubbed) launches the wrapper's own loader — the
    domain installer — through the namespace prefix, and OPENS the file; a
    ``test -r``-style access() probe cannot see a Landlock denial."""
    text = _helper_block()
    proof = text[text.index("_tj_modify_tier_loader_readable() {") :]
    proof = proof[: proof.index("}", proof.index(">/dev/null 2>&1"))]
    assert '"$LANDLOCK_LOADER"' in proof, proof
    assert "unshare ${_tj_prefix_flags:-}" in proof, proof
    assert ": < " in proof, proof


# ── live rigs: the three acceptance arms through the real installer ─────────


def _host_permits_landlock() -> bool:
    """True when this host can attach the filesystem tier (else skip marker)."""
    probe = PROJECT_ROOT / "scripts" / "landlock-capability-probe.py"
    try:
        proc = subprocess.run(
            [sys.executable, str(probe), "--json"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if proc.returncode != 0:
        return False
    try:
        return json.loads(proc.stdout).get("verdict") == "FULL"
    except json.JSONDecodeError:
        return False


def _install_pin() -> str | None:
    """The head pin the arms use: a system interpreter the tier's /usr grant
    covers. None when this host has none (the arms would trip the TJ-REVIEW-074
    interpreter refusal instead — a different, already-covered contract)."""
    pin = "/usr/bin/python3"
    if not os.path.isfile(pin):
        return None
    if os.path.realpath(pin).startswith(("/usr/", "/bin/")):
        return pin
    return None


def _make_rig(tmp_path: Path, *, under_hermes: bool) -> dict[str, str]:
    """A scratch-HOME install built by install.sh inside tmp_path.

    ``under_hermes=True`` reproduces the board's shape: the scratch home lives
    under ``<home>/.hermes`` (a credential surface ``build_layout`` never
    grants), so the install root is outside the tier's grant set. No live
    install is involved — everything is copied from this checkout into
    tmp_path and the run's HOME/TMPDIR/cwd are all rig-local.
    """
    home = tmp_path / "realhome"
    scratch_home = (
        home / ".hermes" / "rig-home" if under_hermes else home / "covert-home"
    )
    scratch_home.mkdir(parents=True)
    (tmp_path / "tmp").mkdir()
    (tmp_path / "workdir").mkdir()
    bin_dir = scratch_home / ".local" / "bin"
    env = {k: v for k, v in os.environ.items() if not k.startswith("TERMINAL_JAIL_")}
    env["HOME"] = str(scratch_home)
    env["TERMINAL_JAIL_INSTALL_DIR"] = str(bin_dir)
    install = subprocess.run(
        ["bash", str(INSTALLER)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert install.returncode == 0, install.stderr
    wrapper = bin_dir / "terminal-jail"
    assert wrapper.is_file(), install.stderr
    return {
        "home": str(home),
        # The run's HOME: for the .hermes shape the board's rig ran with the
        # AMBIENT home (the install root sat under its credential surface);
        # for the covered shape the run's HOME is the scratch home itself —
        # the default-install shape (`$HOME/.local`).
        "run_home": str(home) if under_hermes else str(scratch_home),
        "wrapper": str(wrapper),
        "loader": str(
            scratch_home / ".local" / "lib" / "terminal-jail" / "landlock-loader.py"
        ),
        "tmpdir": str(tmp_path / "tmp"),
        "workdir": str(tmp_path / "workdir"),
    }


def _run_rig(rig: dict[str, str], *extra_env: str) -> subprocess.CompletedProcess[str]:
    payload = Path(rig["tmpdir"]) / "payload.sh"
    payload.write_text(PAYLOAD, encoding="utf-8")
    payload.chmod(0o644)  # the tier's grants, not mode bits, decide readability
    env = {k: v for k, v in os.environ.items() if not k.startswith("TERMINAL_JAIL_")}
    env.update(
        PATH=os.environ.get("PATH", "/usr/bin:/bin"),
        HOME=rig["run_home"],
        TMPDIR=rig["tmpdir"],
        TERMINAL_JAIL_PYTHON=_install_pin() or "",
        LANG="C.UTF-8",
    )
    for item in extra_env:
        key, _, value = item.partition("=")
        env[key] = value
    return subprocess.run(
        [rig["wrapper"], "bash", str(payload)],
        cwd=rig["workdir"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _assert_board_permitted_uncovered_arm(
    result: subprocess.CompletedProcess[str], rig: dict[str, str]
) -> None:
    """The uncovered-rig arm accepts BOTH board-permitted post-fix outcomes.

    (i) rc=0: the launch's own grant set covered the loader path (observed on
        the exact-head CI runner, run 46335193008 — payload marker on stdout,
        the ``filesystem tier APPLIED`` note on stderr, no leak). The payload
        marker must prove the command actually ran and the raw loader
        traceback must be absent.
    (ii) rc=2: the named ``auto-sandbox modify unavailable`` refusal fired
        before any exec — exactly one line naming the loader path, the
        fs-tier cause, command-not-run, and both remedies.

    Everything else is rejected — any other returncode, the pre-fix raw
    ``can't open file … landlock-loader.py: [Errno 13] Permission denied``
    traceback (with or without a clean verdict), the refusal verdict, or an
    rc=0 launch that never ran the payload.
    """
    raw_traceback = "can't open file" in result.stderr
    refusal_lines = [
        line
        for line in result.stderr.splitlines()
        if "auto-sandbox modify unavailable" in line
    ]

    if result.returncode == 0:
        assert MARKER in result.stdout, (
            f"rc=0 without the payload marker — a launch that did not run:\n{result.stdout}"
        )
        assert not raw_traceback, (
            f"the raw loader leak in an rc=0 run:\n{result.stderr}"
        )
        assert not refusal_lines, (
            f"the named refusal verdict next to an rc=0 run:\n{result.stderr}"
        )
        return

    assert result.returncode == 2, (
        f"neither permitted outcome (rc={result.returncode}):\n{result.stderr}"
    )
    assert MARKER not in result.stdout, result.stdout  # the command did NOT run
    assert not raw_traceback, f"the raw leak the ticket was filed on:\n{result.stderr}"
    assert "Permission denied" not in result.stderr, result.stderr
    assert len(refusal_lines) == 1, result.stderr  # exactly ONE named line
    assert rig["loader"] in refusal_lines[0], refusal_lines[0]  # names the loader path
    assert "command not run" in refusal_lines[0], refusal_lines[0]
    # Both remedies, as the wrapper's verdict emitter spells them.
    assert "read allowlist" in refusal_lines[0], refusal_lines[0]
    assert "TERMINAL_JAIL_LANDLOCK=0" in refusal_lines[0], refusal_lines[0]
    assert "Graceful Degradation" in refusal_lines[0], refusal_lines[0]


@pytest.mark.standalone_cli
def test_uncovered_arm_contract_accepts_both_permitted_outcomes_only() -> None:
    """Deterministic, host-tier-free controls for the dual-outcome arm: both
    board-permitted shapes pass, and the pre-fix raw loader traceback — the
    shape CI would regress to if the fix's in-launch proof vanished — fails."""
    rig = {"loader": "/rig/uncovered/.local/lib/terminal-jail/landlock-loader.py"}
    prefix_stderr = (
        '{"event":"verdict","reason":"Command modified by auto-sandbox"}\n'
        "/usr/bin/python3: can't open file '" + rig["loader"] + "': "
        "[Errno 13] Permission denied\n"
    )

    # Pre-fix: a clean modify verdict followed by the raw python loader death.
    with pytest.raises(AssertionError):
        _assert_board_permitted_uncovered_arm(
            subprocess.CompletedProcess([], 2, stdout="", stderr=prefix_stderr),
            rig,
        )
    # The leak with the payload marker present is still the leak.
    with pytest.raises(AssertionError):
        _assert_board_permitted_uncovered_arm(
            subprocess.CompletedProcess(
                [], 2, stdout=f"{MARKER} rc-inner=0\n", stderr=prefix_stderr
            ),
            rig,
        )
    # A bare rc=0 with no marker proves nothing ran — not the covered arm.
    with pytest.raises(AssertionError):
        _assert_board_permitted_uncovered_arm(
            subprocess.CompletedProcess([], 0, stdout="", stderr=""), rig
        )
    # A refusal verdict next to a payload that ran is contradictory.
    refusal_stderr = (
        f"terminal-jail: auto-sandbox modify unavailable — loader {rig['loader']} "
        "unreadable under the fs tier; command not run; remedies: read allowlist, "
        "TERMINAL_JAIL_LANDLOCK=0, Graceful Degradation\n"
    )
    with pytest.raises(AssertionError):
        _assert_board_permitted_uncovered_arm(
            subprocess.CompletedProcess(
                [], 0, stdout=f"{MARKER}\n", stderr=refusal_stderr
            ),
            rig,
        )

    # Permitted outcome (i): the covered-loader rc=0 arm.
    _assert_board_permitted_uncovered_arm(
        subprocess.CompletedProcess(
            [],
            0,
            stdout=f"{MARKER} rc-inner=0\n",
            stderr="terminal-jail: landlock: kernel filesystem tier APPLIED\n",
        ),
        rig,
    )
    # Permitted outcome (ii): the named-refusal rc=2 arm.
    _assert_board_permitted_uncovered_arm(
        subprocess.CompletedProcess([], 2, stdout="", stderr=refusal_stderr),
        rig,
    )


@pytest.mark.standalone_cli
def test_uncovered_install_root_is_a_named_refusal(tmp_path: Path) -> None:
    """Arm (a): the board's repro, end to end through the real installer.

    Pre-fix this died rc=2 with the raw ``can't open file … landlock-loader.py:
    [Errno 13] Permission denied`` line and no named terminal-jail surface.
    Post-fix both board-permitted outcomes are accepted (see
    ``_assert_board_permitted_uncovered_arm``): the named refusal before any
    exec, or — when the launch's own grant set covers the loader path, as
    observed on the exact-head CI runner (run 46335193008) — the payload
    running under the applied tier with no leak.
    """
    if not _host_permits_landlock():
        pytest.skip("HOST-DEGRADED-LANDLOCK: the filesystem tier cannot attach here")
    pin = _install_pin()
    if pin is None:
        pytest.skip("no system interpreter under /usr to pin the loader head with")
    rig = _make_rig(tmp_path, under_hermes=True)

    result = _run_rig(rig, f"TERMINAL_JAIL_PYTHON={pin}")

    skip_namespace_refusal(result)
    _assert_board_permitted_uncovered_arm(result, rig)


@pytest.mark.standalone_cli
def test_knob_off_runs_the_payload_on_the_same_rig(tmp_path: Path) -> None:
    """Arm (b), the adversarial negative control: the SAME uncovered rig with
    ``TERMINAL_JAIL_LANDLOCK=0`` must run the payload — proving the refusal
    above is the tier's doing and the rig itself is sound."""
    if not _host_permits_landlock():
        pytest.skip("HOST-DEGRADED-LANDLOCK: the filesystem tier cannot attach here")
    pin = _install_pin()
    if pin is None:
        pytest.skip("no system interpreter under /usr to pin the loader head with")
    rig = _make_rig(tmp_path, under_hermes=True)

    result = _run_rig(rig, f"TERMINAL_JAIL_PYTHON={pin}", "TERMINAL_JAIL_LANDLOCK=0")

    skip_namespace_refusal(result)
    assert result.returncode == 0, result.stderr
    assert MARKER in result.stdout, result.stdout
    assert "auto-sandbox modify unavailable" not in result.stderr, result.stderr


@pytest.mark.standalone_cli
def test_covered_install_root_still_runs_the_payload(tmp_path: Path) -> None:
    """The succeed arm: the same install under a granted prefix (``.local/lib``
    is in the tier's read allowlist) must RUN — the proof is a gate, not a new
    denial."""
    if not _host_permits_landlock():
        pytest.skip("HOST-DEGRADED-LANDLOCK: the filesystem tier cannot attach here")
    pin = _install_pin()
    if pin is None:
        pytest.skip("no system interpreter under /usr to pin the loader head with")
    rig = _make_rig(tmp_path, under_hermes=False)

    result = _run_rig(rig, f"TERMINAL_JAIL_PYTHON={pin}")

    skip_namespace_refusal(result)
    assert result.returncode == 0, result.stderr
    assert MARKER in result.stdout, result.stdout
    assert "auto-sandbox modify unavailable" not in result.stderr, result.stderr


_UNSHARE_TEST_DENY_STUB = """#!/usr/bin/env bash
# Denies ONLY the wrapper's `test -r` loader probe (the namespace-context
# readability check); every other shape behaves like a working unshare:
# a flag probe (`unshare <flags> true`) exits 0, a `bash -c` payload execs.
for a in "$@"; do
    [ "$a" = "test" ] && exit 1
done
args=("$@")
bash_idx=-1
for i in "${!args[@]}"; do
    [ "${args[$i]}" = "bash" ] && bash_idx=$i
done
if [ "$bash_idx" -ge 0 ]; then
    exec "${args[@]:$bash_idx}"
fi
exit 0
"""


@pytest.mark.standalone_cli
def test_namespace_unreadable_loader_refuses_named(tmp_path: Path) -> None:
    """The sibling class: the tier attach is skipped (the wrapper's loader is
    unreadable in the namespace context) while the rewrite still carries the
    ENGINE's tail — refuse named instead of exec'ing a launch whose payload
    cannot start. The stub denies only the ``test -r`` probe, so this arm is
    deterministic on any host that can attach the tier."""
    if not _host_permits_landlock():
        pytest.skip("HOST-DEGRADED-LANDLOCK: the filesystem tier cannot attach here")
    pin = _install_pin()
    if pin is None:
        pytest.skip("no system interpreter under /usr to pin the loader head with")
    rig = _make_rig(tmp_path, under_hermes=True)
    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    stub = stub_dir / "unshare"
    stub.write_text(_UNSHARE_TEST_DENY_STUB, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    payload = Path(rig["tmpdir"]) / "payload.sh"
    payload.write_text(PAYLOAD, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("TERMINAL_JAIL_")}
    env.update(
        PATH=os.pathsep.join([str(stub_dir), os.environ.get("PATH", "/usr/bin:/bin")]),
        HOME=rig["run_home"],
        TMPDIR=rig["tmpdir"],
        TERMINAL_JAIL_PYTHON=pin,
        LANG="C.UTF-8",
    )
    result = subprocess.run(
        [rig["wrapper"], "bash", str(payload)],
        cwd=rig["workdir"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    skip_namespace_refusal(result)
    assert result.returncode == 2, result.stderr
    assert MARKER not in result.stdout, result.stdout
    verdicts = [
        line
        for line in result.stderr.splitlines()
        if "auto-sandbox modify unavailable" in line
    ]
    assert len(verdicts) == 1, result.stderr
    assert rig["loader"] in verdicts[0], verdicts[0]
    assert "command not run" in verdicts[0], verdicts[0]
    assert "can't open file" not in result.stderr, result.stderr
