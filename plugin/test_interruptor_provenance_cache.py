"""PERF-007: the rule-file provenance parse cache in Decider.

Decider.__init__ builds the rule-id -> layer provenance map by re-walking
the SAME rule directories RuleLoader just parsed, calling
``_rule_ids_in_file`` per YAML file — a second full read+parse of every
rule file on EVERY Decider construction (py-spy base d08ea088: 116/407
samples in ``_build_rule_layers``, 97/407 in its ``_rule_ids_in_file``
caller). The fix memoizes ``_rule_ids_in_file`` under a stat-identity key
(path, st_dev, st_ino, st_mtime_ns, st_size, st_ctime_ns), so the steady
path — second and later constructions over unchanged files — performs zero
provenance parses, while any change to a rule file (mtime, size, inode
replacement, or a same-inode in-place edit with a restored mtime) invalidates
exactly that file's entry.

Pinned sides:

* reuse — a second Decider construction over unchanged files adds zero
  provenance parses (counted at the parse seam and at the yaml seam);
* invalidation — a rewritten rule file is picked up by the next
  construction (no stale ids in either direction), a newly added file is
  seen, and so is an inode replacement with a preserved mtime and size;
* override semantics — a same-ID user override still wins and its
  provenance layer is still attributed to the file that loaded LAST;
* classification — shipped-mirror (YAML) and rule-pack (PACK) file names
  classify exactly as before, and unparseable/missing files still
  contribute no ids through the cache.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import terminal_jail.interruptor.decider as decider_module
from terminal_jail.interruptor import Config, intercept
from terminal_jail.interruptor.decider import Decider, _rule_ids_in_file
from terminal_jail.interruptor.types import Action, Layer


@pytest.fixture()
def clean_cache():
    """Isolate the process-global provenance cache around each test."""
    decider_module._RULE_IDS_CACHE.clear()
    yield
    decider_module._RULE_IDS_CACHE.clear()


def _rule_yaml(rule_id: str, action: str, pattern: str, priority: int = 100) -> str:
    """One YAML rule entry. Callers pass regex escapes as raw strings so the
    FILE carries single backslashes (YAML single-quoted scalar = literal)."""
    return (
        f"  - id: {rule_id}\n"
        f"    description: PERF-007 provenance-cache fixture\n"
        f"    priority: {priority}\n"
        f"    action: {action}\n"
        f"    block_message: PERF-007 fixture message.\n"
        f"    match:\n"
        f"      type: pattern\n"
        f"      pattern: '{pattern}'\n"
    )


def _rules_doc(*rules: str) -> str:
    return "rules:\n" + "".join(rules)


def _make_dirs(tmp_path: Path) -> tuple[Path, Path]:
    system_dir = tmp_path / "system-rules.d"
    user_dir = tmp_path / "user-rules.d"
    system_dir.mkdir()
    user_dir.mkdir()
    return system_dir, user_dir


def _config(system_dir: Path, user_dir: Path) -> Config:
    return Config(system_rules_dir=str(system_dir), user_rules_dir=str(user_dir))


# ── reuse: the steady path performs zero provenance parses ────────────────


def test_second_construction_skips_provenance_parse(
    tmp_path: Path, clean_cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Second Decider over unchanged files: zero uncached id parses."""
    system_dir, user_dir = _make_dirs(tmp_path)
    (user_dir / "99-local.yaml").write_text(
        _rules_doc(_rule_yaml("user-rule-1", "block", "frobnicate-v1"))
    )
    config = _config(system_dir, user_dir)

    first = Decider(config)  # cold cache: pays the provenance parse once

    counter = {"provenance_parses": 0}
    real_parse = decider_module._parse_rule_ids_uncached

    def counting_parse(path: Path) -> list[str]:
        counter["provenance_parses"] += 1
        return real_parse(path)

    monkeypatch.setattr(decider_module, "_parse_rule_ids_uncached", counting_parse)

    second = Decider(config)
    assert counter["provenance_parses"] == 0
    assert (
        second._rule_layers
        == first._rule_layers
        == {
            "user-rule-1": Layer.USER,
        }
    )


def test_second_construction_adds_no_yaml_parses_beyond_loader(
    tmp_path: Path, clean_cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Red-provable at the yaml seam: construction 2 = loader parses only.

    With one rule file, construction 1 costs 2 yaml parses (loader +
    provenance); construction 2 costs 1 (loader) once the cache serves
    provenance. Before the cache BOTH constructions cost 2 and the
    assertion below fails.
    """
    pytest.importorskip("yaml")
    system_dir, user_dir = _make_dirs(tmp_path)
    (user_dir / "99-local.yaml").write_text(
        _rules_doc(_rule_yaml("user-rule-1", "block", "frobnicate-v1"))
    )
    config = _config(system_dir, user_dir)

    import yaml

    calls = {"n": 0}
    real_load = yaml.load
    real_safe_load = yaml.safe_load

    def counting_load(*args: object, **kwargs: object):
        calls["n"] += 1
        return real_load(*args, **kwargs)  # type: ignore[arg-type]

    def counting_safe_load(*args: object, **kwargs: object):
        calls["n"] += 1
        return real_safe_load(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(yaml, "load", counting_load)
    monkeypatch.setattr(yaml, "safe_load", counting_safe_load)

    first = Decider(config)
    after_first = calls["n"]
    second = Decider(config)
    second_cost = calls["n"] - after_first

    assert first._rule_layers == second._rule_layers
    assert second_cost == after_first - 1


# ── invalidation: a changed file is re-read, an unchanged one is not ──────


def test_modified_rule_file_invalidates_cache(tmp_path: Path, clean_cache) -> None:
    """Rewriting a rule file: the next Decider sees the new ids, not stale ones."""
    system_dir, user_dir = _make_dirs(tmp_path)
    rule_file = user_dir / "99-local.yaml"
    rule_file.write_text(_rules_doc(_rule_yaml("user-evict-v1", "block", "evictme-v1")))
    config = _config(system_dir, user_dir)

    first = Decider(config)
    assert first._rule_layers == {"user-evict-v1": Layer.USER}
    blocked_v1 = intercept("evictme-v1", config=config)
    assert blocked_v1.action == Action.BLOCK
    assert blocked_v1.rule_id == "user-evict-v1"

    # Same path, new content with a different byte length (so the
    # invalidation cannot depend on mtime granularity alone).
    rule_file.write_text(
        _rules_doc(_rule_yaml("user-evict-v2-renamed", "block", "evictme-v2"))
    )

    second = Decider(config)
    assert "user-evict-v1" not in second._rule_layers
    assert second._rule_layers["user-evict-v2-renamed"] == Layer.USER
    blocked_v2 = intercept("evictme-v2", config=config)
    assert blocked_v2.action == Action.BLOCK
    assert blocked_v2.rule_id == "user-evict-v2-renamed"


def test_added_rule_file_is_seen_by_new_decider(tmp_path: Path, clean_cache) -> None:
    """A file added after the cache warmed up is parsed by the next Decider."""
    system_dir, user_dir = _make_dirs(tmp_path)
    (user_dir / "99-local.yaml").write_text(
        _rules_doc(_rule_yaml("user-first", "block", "first-target"))
    )
    config = _config(system_dir, user_dir)

    Decider(config)
    (user_dir / "98-added.yaml").write_text(
        _rules_doc(_rule_yaml("user-added", "block", "added-target"))
    )

    second = Decider(config)
    assert second._rule_layers["user-first"] == Layer.USER
    assert second._rule_layers["user-added"] == Layer.USER


def test_inode_replacement_with_preserved_mtime_invalidates(
    tmp_path: Path, clean_cache
) -> None:
    """Replace-by-rename with equal size AND mtime_ns still invalidates.

    This pins the st_dev/st_ino half of the cache key: a mtime+size-only
    key would serve the OLD ids for a cp -p / rsync -t / install -p style
    replacement.
    """
    system_dir, user_dir = _make_dirs(tmp_path)
    rule_file = user_dir / "99-local.yaml"
    original = _rules_doc(_rule_yaml("user-ino-a", "block", "inoa-target"))
    rule_file.write_text(original)
    config = _config(system_dir, user_dir)

    first = Decider(config)
    assert first._rule_layers == {"user-ino-a": Layer.USER}

    # Build a replacement with EXACTLY the original byte size (pad the
    # description value with spaces — trailing spaces in a YAML plain
    # scalar are stripped at parse time, so the loaded rule is unchanged
    # apart from id/pattern) and the original stat times, on a NEW inode.
    replacement = _rules_doc(_rule_yaml("user-ino-b", "block", "inob-target"))
    if len(replacement) < len(original):
        head, tail = replacement.split("PERF-007 provenance-cache fixture", 1)
        replacement = (
            head
            + "PERF-007 provenance-cache fixture"
            + " " * (len(original) - len(replacement))
            + tail
        )
    assert len(replacement) == len(original)
    assert replacement != original
    old_stat = rule_file.stat()
    staging = tmp_path / "staging-replacement.yaml"
    staging.write_text(replacement)
    os.utime(staging, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    os.replace(staging, rule_file)

    second = Decider(config)
    assert "user-ino-a" not in second._rule_layers
    assert second._rule_layers["user-ino-b"] == Layer.USER


def test_same_inode_inplace_edit_with_restored_mtime_invalidates(
    tmp_path: Path, clean_cache
) -> None:
    """Same-inode in-place edit that restores mtime_ns AND byte size.

    This pins the st_ctime_ns half of the cache key (PERF-008): a write +
    os.utime write-back on the SAME inode can rebuild the old (path,
    st_dev, st_ino, st_mtime_ns, st_size) identity exactly — touch -r
    style — and a key without ctime would serve the OLD ids. st_ctime_ns
    is bumped by the kernel on any inode metadata/content change and
    cannot be set back by os.utime, so it is the only component that
    distinguishes the edited file.
    """
    system_dir, user_dir = _make_dirs(tmp_path)
    rule_file = user_dir / "99-local.yaml"
    original = _rules_doc(_rule_yaml("user-ct-a", "block", "cta-target"))
    rule_file.write_text(original)
    config = _config(system_dir, user_dir)

    first = Decider(config)
    assert first._rule_layers == {"user-ct-a": Layer.USER}

    # Build an in-place replacement with EXACTLY the original byte size
    # (pad the description value with spaces — trailing spaces in a YAML
    # plain scalar are stripped at parse time, so the loaded rule is
    # unchanged apart from id/pattern) and the original stat times.
    replacement = _rules_doc(_rule_yaml("user-ct-b", "block", "ctb-target"))
    if len(replacement) < len(original):
        head, tail = replacement.split("PERF-007 provenance-cache fixture", 1)
        replacement = (
            head
            + "PERF-007 provenance-cache fixture"
            + " " * (len(original) - len(replacement))
            + tail
        )
    assert len(replacement) == len(original)
    assert replacement != original

    old_stat = rule_file.stat()
    # Truncating write: SAME inode, mtime/ctime move forward.
    rule_file.write_text(replacement)
    written = rule_file.stat()
    assert written.st_ino == old_stat.st_ino  # in place, not a replacement
    assert written.st_size == old_stat.st_size  # size restored by padding
    os.utime(rule_file, ns=(written.st_atime_ns, old_stat.st_mtime_ns))

    restored = rule_file.stat()
    # Every key component the pre-PERF-008 cache used is identical again:
    assert (
        restored.st_dev,
        restored.st_ino,
        restored.st_mtime_ns,
        restored.st_size,
    ) == (
        old_stat.st_dev,
        old_stat.st_ino,
        old_stat.st_mtime_ns,
        old_stat.st_size,
    )
    # ... and the component the fix adds cannot be restored by utime:
    assert restored.st_ctime_ns != old_stat.st_ctime_ns

    second = Decider(config)
    assert "user-ct-a" not in second._rule_layers
    assert second._rule_layers["user-ct-b"] == Layer.USER


# ── override semantics and file-name classification stay byte-identical ───


def test_same_id_override_wins_with_attributed_layer(
    tmp_path: Path, clean_cache
) -> None:
    """A user rule overriding a builtin id still wins, layer = its own file."""
    system_dir, user_dir = _make_dirs(tmp_path)
    (user_dir / "99-local.yaml").write_text(
        _rules_doc(_rule_yaml("builtin-kill-all", "warn", r"kill\s+-9\s+-1"))
    )
    config = _config(system_dir, user_dir)

    decider = Decider(config)
    # Provenance: the id resolved from the file that loaded LAST (user dir).
    assert decider._rule_layers["builtin-kill-all"] == Layer.USER

    result = intercept("kill -9 -1", config=config)
    assert result.action == Action.ALLOW
    assert result.rule_id == "builtin-kill-all"
    assert result.layer == Layer.USER
    assert result.reason.startswith("would have blocked")


def test_mirror_and_pack_classification_unchanged(tmp_path: Path, clean_cache) -> None:
    """Shipped-mirror (YAML) and rule-pack (PACK) names classify as before."""
    system_dir, user_dir = _make_dirs(tmp_path)
    (system_dir / "00-builtins.yaml").write_text(
        _rules_doc(_rule_yaml("mirror-rule", "block", "mirror-target"))
    )
    (user_dir / "terminal-jail-pack-fixtures.yaml").write_text(
        _rules_doc(_rule_yaml("pack-rule", "block", "pack-target"))
    )
    (user_dir / "99-local.yaml").write_text(
        _rules_doc(_rule_yaml("local-rule", "block", "local-target"))
    )
    config = _config(system_dir, user_dir)

    decider = Decider(config)
    assert decider._rule_layers["mirror-rule"] == Layer.YAML
    assert decider._rule_layers["pack-rule"] == Layer.PACK
    assert decider._rule_layers["local-rule"] == Layer.USER

    pack_result = intercept("pack-target", config=config)
    assert pack_result.action == Action.BLOCK
    assert pack_result.rule_id == "pack-rule"
    assert pack_result.layer == Layer.PACK


# ── the cache preserves the loader's leniency classes ─────────────────────


def test_cache_preserves_loader_leniency(tmp_path: Path, clean_cache) -> None:
    """Missing/unparseable/schema-free files contribute no ids, hit or miss."""
    assert _rule_ids_in_file(tmp_path / "missing.yaml") == []

    garbage = tmp_path / "garbage.yaml"
    garbage.write_text("rules: [unclosed\n  bad: : :\n")
    assert _rule_ids_in_file(garbage) == []

    scalar_doc = tmp_path / "scalar.yaml"
    scalar_doc.write_text("just-a-string\n")
    assert _rule_ids_in_file(scalar_doc) == []

    rules_not_list = tmp_path / "notalist.yaml"
    rules_not_list.write_text("rules: not-a-list\n")
    assert _rule_ids_in_file(rules_not_list) == []

    # Cached misses serve the same empty contribution on repeat reads.
    assert _rule_ids_in_file(garbage) == []
    assert _rule_ids_in_file(tmp_path / "missing.yaml") == []


def test_cache_hit_returns_fresh_list_per_call(tmp_path: Path, clean_cache) -> None:
    """Hits hand out copies so no caller can mutate shared cache state."""
    rule_file = tmp_path / "a.yaml"
    rule_file.write_text(
        _rules_doc(
            _rule_yaml("r-one", "block", "alpha"),
            _rule_yaml("r-two", "allow", "beta"),
        )
    )
    first = _rule_ids_in_file(rule_file)
    second = _rule_ids_in_file(rule_file)
    assert first == second == ["r-one", "r-two"]
    assert first is not second
