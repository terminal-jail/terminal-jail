"""Rule evaluation engine for the interruptor.

Evaluates parsed command segments against built-in and user-defined rules
in priority order. Algorithm:

1. Check against CRITICAL blocklist (always first)
2. Check against ALLOW list (skip further eval if matched)
3. Check against AUTO-SANDBOX patterns (wrap in unshare)
4. Evaluate user-defined rules in priority order

Error-envelope boundary (REVIEW-TJ-008):
ch:trace row=REVIEW-TJ-008 evidence=plugin/test_bridge_fail_closed.py::TestTransportEnvelopeModeAware witness=none:documentation-only boundary note, behavior pinned by the bridge-level tests
This module never answers a transport error — failures here (rule-load
refusals, evaluation exceptions) propagate out of ``intercept()`` and the
BRIDGE (terminal_jail/interruptor_bridge.py) converts them into the
fail-closed ``[bridge-error]`` verdict. The transport-level classes (stdin
read/empty, invalid JSON, payload shape, engine import) never reach this
module; the bridge handles them itself and — since REVIEW-TJ-008 — is
mode-aware about them: fail-closed BLOCK in enforce mode (the default),
allow-with-warning in warn mode.
"""

from __future__ import annotations

from pathlib import Path

from .allowlist import BUILTIN_ALLOWLIST
from .blocklist import BUILTIN_BLOCKLIST
from .config import Config
from .matcher import Matcher
from .parser import (
    Segment,
    SegmentType,
    rebuild_command,
    segment_texts,
    structure_preserved,
)
from .rules import Rule, RuleLoader, RuleSet, inherit_override_message
from .sandbox import BUILTIN_SANDBOX
from .types import Action, InterceptResult, Layer
from .userns import unshare_prefix

# The unshare namespace prefix used by both the built-in auto-sandbox
# layer and user-defined modify rules (identical wrap semantics). Capability
# prefixes are resolved lazily so importing the decider does not execute host
# probes on the allow path. Probe order remains user namespace, filesystem
# Landlock, then network Landlock, and values remain cached once.
_CAPABILITY_PREFIXES: tuple[str, str, str] | None = None


def _capability_prefixes() -> tuple[str, str, str]:
    global _CAPABILITY_PREFIXES
    if _CAPABILITY_PREFIXES is None:
        # The Landlock tier modules are imported HERE rather than at module
        # scope, for the same reason PERF-001 made the PROBES lazy: the allow
        # path never reaches a capability prefix, so importing the decider
        # must not pull the tier implementations either. A one-shot bridge
        # invocation paid their import cost (ctypes / glob / importlib.util,
        # measured PERF-003) on every allow verdict it produced. Probe order
        # and caching are unchanged: user namespace, filesystem Landlock,
        # then network Landlock, resolved once.
        from .landlock import sandbox_prefix as landlock_sandbox_prefix
        from .landlock_net import sandbox_prefix as landlock_net_sandbox_prefix

        _CAPABILITY_PREFIXES = (
            unshare_prefix(),
            landlock_sandbox_prefix(),
            landlock_net_sandbox_prefix(),
        )
    return _CAPABILITY_PREFIXES


# TJ-GAP-082: the kernel-enforced Landlock filesystem tier, composed onto
# the SAME seam as the namespace prefix — ``landlock_sandbox_prefix()``
# returns "python3 <loader> -- " when the host supports Landlock and the
# tier applies (proven by the fork-isolated EACCES preflight), "" other-
# wise, so every wrap's payload becomes ``python3 <loader> -- <command>``
# (the loader applies the ruleset INSIDE the final namespace and execs
# the command). When it does not apply, wraps run EXACTLY as before (a
# degradation prints ONE loud warning naming the cause; behavior
# unchanged). Single-sourced here: no literal tier prefix anywhere else
# in the engine.

# TJ-GAP-083: the kernel-enforced Landlock TCP-connect (network egress)
# tier, composed AFTER the fs tier's tail — the wrap's payload becomes
# ``python3 <fs-loader> -- python3 <net-loader> -- <command>``, so the
# egress ruleset stacks INSIDE the filesystem domain (Landlock
# restrictions accumulate across restrict_self; the net tier can only
# shrink what the payload may do). OPT-IN: ``landlock_net_sandbox_prefix()``
# is empty unless TERMINAL_JAIL_LANDLOCK_NET is truthy, so wraps stay
# byte-identical to the pre-tier engine unless the operator enables it;
# when enabled but not applicable, degradation is loud (one warning) and
# the tail is empty. Single-sourced here: no literal tier prefix anywhere
# else in the engine.


def _unshare_prefix() -> str:
    return _capability_prefixes()[0]


def _wrap_payload(raw: str) -> str:
    """The payload a wrap runs: the tier loaders ahead of the command.

    With the fs tier active the payload becomes
    ``python3 <loader> -- <command>`` — one quoted payload string (the
    loader must parse as part of the payload, never as loose argv of the
    outer ``bash -c``). With the egress tier ALSO active (TJ-GAP-083,
    opt-in) the net loader composes after the fs one:
    ``python3 <fs-loader> -- python3 <net-loader> -- <command>`` — the
    egress domain stacks inside the filesystem domain. Without the tiers
    the payload is the command unchanged.
    """
    _, landlock_tail, landlock_net_tail = _capability_prefixes()
    return f"{landlock_tail}{landlock_net_tail}{raw}"


# The file name install.sh gives every rule pack it installs into a
# rules.d directory (install.sh: "terminal-jail-pack-<name>.yaml").
_PACK_FILE_PREFIX = "terminal-jail-pack-"

# The shipped rules mirror's file name. Loaded from the system rules dir
# it IS the shipped mirror; loaded from the user rules dir it is
# TJ-GAP-051's silent-downgrade shape (mirror entries REPLACING builtins).
_SHIPPED_MIRROR_NAMES = frozenset({"00-builtins.yaml"})


class Decider:
    """Evaluates commands against the full rule set.

    Applies rules in the correct precedence order:
    1. Critical blocklist (always evaluated first)
    2. Allowlist (skip further evaluation if matched)
    3. Auto-sandbox (wrap in unshare)
    4. User-defined rules

    User rules are loaded once per Decider via RuleLoader (system then
    user rules.d directories; missing directories pass through). A user
    rule whose id matches a built-in rule id REPLACES that built-in entry
    in its layer (same-ID override, per blocklist.py's contract and spec
    T-I38); user rules with brand-new ids are evaluated in Layer 4 after
    auto-sandbox, highest priority first, first match wins (spec §4(d)).

    Rule provenance (TJ-GAP-085): every matched rule carries a ``layer``
    saying which source it came from — engine builtin, the shipped YAML
    mirror, an operator rule, or an installed rule pack. The mapping is
    built once per Decider by re-walking the same directories the
    RuleLoader walked, in the same order, so a same-id override resolves
    to the source that LOADED LAST — exactly the rule the loader kept.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.matcher = Matcher()
        user_rules = RuleLoader(
            system_dir=config.system_rules_dir,
            user_dir=config.user_rules_dir,
        ).load_all()
        self._user_rules = user_rules
        self._rule_layers = self._build_rule_layers(
            system_rules_dir=config.system_rules_dir,
            user_rules_dir=config.user_rules_dir,
        )
        (
            self._blocklist,
            self._allowlist,
            self._sandbox,
            self._layer4,
        ) = self._build_layers(user_rules)
        # PERF-004: true when the effective blocklist holds ONLY block-action
        # rules. In that state evaluate()'s whole-command pass and the
        # per-segment pass's Layer-1 walk are the same first-match scan in the
        # same priority order (see evaluate()); any non-block same-ID override
        # in the list keeps the whole-command pass alive for its BLOCK-only
        # precedence.
        self._blocklist_all_block = all(
            rule.action == Action.BLOCK for rule in self._blocklist
        )

    @staticmethod
    def _build_rule_layers(
        system_rules_dir: str, user_rules_dir: str
    ) -> dict[str, str]:
        """Map each loaded rule id → the layer string it was loaded from.

        Re-walks the loader's directory pair in the loader's own order
        (system then user, lexical file order within each), classifying
        every file by name. ``dict`` assignment gives same-id rules the
        LAST loaded source — the loader's own override keeps exactly that
        rule (``load_all`` replaces earlier same-id entries), so the map
        and the RuleSet always agree on provenance.

        A rule id that is in NO file — i.e. it resolved from a BUILTIN_*
        engine constant — is simply absent from the map; callers treat a
        missing id as ``Layer.ENGINE``.

        Pack files load under the installer's ``terminal-jail-pack-*.yaml``
        name; the shipped mirror is ``00-builtins.yaml`` (TJ-GAP-051: that
        file loaded as a USER rule is precisely the silent downgrade this
        field makes visible). Anything else in a rules dir is operator
        territory → ``Layer.USER``.

        PERF-007: the per-file id scan (``_rule_ids_in_file``) is memoized
        module-level under a stat-identity key, so this re-walk over
        unchanged files costs one ``stat()`` per file — no second parse of
        what ``RuleLoader`` just parsed.
        """
        layers: dict[str, str] = {}
        for directory, is_user_dir in (
            (system_rules_dir, False),
            (user_rules_dir, True),
        ):
            path = Path(directory)
            if not path.is_dir():
                continue
            for file_path in sorted(path.iterdir()):
                if file_path.suffix not in (".yaml", ".yml"):
                    continue
                if file_path.name in _SHIPPED_MIRROR_NAMES:
                    layer = Layer.YAML
                elif file_path.name.startswith(_PACK_FILE_PREFIX):
                    layer = Layer.PACK
                elif is_user_dir:
                    layer = Layer.USER
                else:
                    # A hand-authored file in the system rules dir: not the
                    # shipped mirror and not a pack — operator-managed.
                    layer = Layer.USER
                for rule_id in _rule_ids_in_file(file_path):
                    layers[rule_id] = layer
        return layers

    def _build_layers(
        self, user_rules: RuleSet
    ) -> tuple[list[Rule], list[Rule], list[Rule], list[Rule]]:
        """Build the per-layer effective rule lists once.

        Same-ID override semantics: any user rule whose id matches a
        built-in rule id replaces that built-in entry in its layer (the
        built-in is removed and the user rule is evaluated in its place).
        User rules with new ids are collected into the Layer 4 list,
        already sorted by priority descending (RuleSet order is preserved).

        An overriding rule that declares no ``block_message`` inherits the
        replaced rule's message, so a downgrade to ``warn`` still tells the
        operator which policy it is deciding on (DF-TERMINAL-JAIL-25).
        """
        user_by_id = {r.id for r in user_rules.rules}

        def effective(builtins: list[Rule], layer_ids: set[str]) -> list[Rule]:
            replaced_by_id = {r.id: r for r in builtins if r.id in user_by_id}
            rules = [r for r in builtins if r.id not in user_by_id]
            rules.extend(
                inherit_override_message(r, replaced_by_id.get(r.id))
                for r in user_rules.rules
                if r.id in layer_ids
            )
            rules.sort(key=lambda r: r.priority, reverse=True)
            return rules

        block_ids = {r.id for r in BUILTIN_BLOCKLIST}
        allow_ids = {r.id for r in BUILTIN_ALLOWLIST}
        sandbox_ids = {r.id for r in BUILTIN_SANDBOX}
        blocklist = effective(BUILTIN_BLOCKLIST, block_ids)
        allowlist = effective(BUILTIN_ALLOWLIST, allow_ids)
        sandbox = effective(BUILTIN_SANDBOX, sandbox_ids)
        layer4 = [
            r
            for r in user_rules.rules
            if r.id not in block_ids | allow_ids | sandbox_ids
        ]
        return blocklist, allowlist, sandbox, layer4

    def evaluate(self, segments: list[Segment], original: str) -> InterceptResult:
        """Evaluate all segments of a command through the rule engine.

        Args:
            segments: Parsed command segments.
            original: The original command string.

        Returns:
            An InterceptResult with the final action decision. An aggregate
            MODIFY keeps the ORIGINAL command's shell structure (operators,
            redirections, whitespace) and carries the rule id that rewrote the
            first modified segment (TJ-GAP-066); see ``_rebuild_modified``.
            Every rule-decided verdict also carries the ``layer`` naming the
            rule source that decided (TJ-GAP-085); a verdict with NO rule_id
            (default-allow) keeps the ``engine`` default.
        """
        if not segments:
            return InterceptResult(action=Action.ALLOW, command=original)

        # Check the full command against the blocklist first (catches pipe
        # chains). Same-ID user overrides apply here too: only rules whose
        # action is block take part — an allow/modify replacement must not
        # block the full command before segment evaluation.
        #
        # PERF-004: this pass is SKIPPED when it would be pure duplicate work.
        # The per-segment pass below already walks the SAME blocklist, in the
        # same priority order, in its Layer 1. When the command parses to
        # exactly ONE simple segment whose raw text is byte-identical to
        # ``original`` AND the effective blocklist holds only block-action
        # rules, the matcher sees identical input both times (every handler
        # reads only ``segment.raw`` and ``segment.type`` — never ``tokens`` —
        # and parse_command emits SIMPLE segments), so the segment pass reaches
        # the byte-identical verdict on its own and this extra full-payload
        # scan is duplicated work proportional to the command size (measured
        # 1.19–1.20x one-shot wall clock on a 20 KB payload). The all-block
        # condition preserves this pass's documented precedence: with a
        # non-block same-ID override in the list, Layer 1 is first-match-wins
        # over ALL actions, so a higher-priority allow override could shadow a
        # lower-priority BLOCK rule here — the whole-command pass must keep
        # running in that state. Pipelines, multi-segment commands and
        # whitespace-stripped originals (segment raw != original) keep the
        # pass as well.
        #
        # DF-TERMINAL-JAIL-16 (unchanged): when the pass runs, it is what keeps
        # the always-allow layer from APPROVING a pipeline whose sink is a raw
        # network client. The file-exfiltration rules
        # (builtin-net-file-exfil-pipe / -redirect) are BLOCK rules, so they are
        # matched HERE — before the Layer-2 allowlist can short-circuit on the
        # pipeline's reader segment and return `rule_id=allow-cat-safe` for
        # `cat <secret> | nc <host> <port>`. Segment-level allow rules are
        # unaffected for every shape these rules do not match.
        if not (
            self._blocklist_all_block
            and len(segments) == 1
            and segments[0].type == SegmentType.SIMPLE
            and segments[0].raw == original
        ):
            full_segment = Segment(
                type=SegmentType.SIMPLE,
                tokens=[],
                raw=original,
                pos=0,
            )
            for rule in self._blocklist:
                if rule.action != Action.BLOCK:
                    continue
                match_result = self.matcher.match_segment(full_segment, rule.match)
                if match_result:
                    return self._result_for(rule, action=Action.BLOCK, command=original)

        # Then check each segment individually
        replacements: dict[int, str] = {}
        any_modified = False
        any_warn_reason = ""
        warn_rule_id: str | None = None
        # DF-TERMINAL-JAIL-12: the FIRST allow rule that matched a segment
        # (segment order) is carried onto the aggregate ALLOW result, so an
        # allow verdict names its provenance instead of looking identical to
        # a default-allow (no rule matched at all).
        allow_rule_id: str | None = None
        # TJ-GAP-066: the aggregate MODIFY used to drop rule_id entirely, so
        # callers had to replay the sandbox layer just to learn which rule
        # rewrote the command. It now carries the rule that rewrote the FIRST
        # segment (segment order) — for the built-in auto-sandbox layer that is
        # the first matching sandbox rule.
        modify_rule_id: str | None = None
        # TJ-GAP-085: the layer of the rule behind the aggregate verdict,
        # tracked next to its rule id through the same precedence.
        allow_layer: str | None = None
        modify_layer: str | None = None
        warn_layer: str | None = None

        for index, segment in enumerate(segments):
            result = self._evaluate_segment(segment)
            if result.action == Action.BLOCK:
                return result
            if result.action in (Action.MODIFY, Action.SANDBOX):
                any_modified = True
                replacements[index] = result.modified or segment.raw
                if modify_rule_id is None:
                    modify_rule_id = result.rule_id
                    modify_layer = result.layer
            elif result.action == Action.ALLOW:
                # Preserve a would-have-blocked warn reason (TJ-DF-012): a
                # same-ID user rule with action=warn replaces a builtin and
                # evaluates to ALLOW with a warn reason. Without this the
                # reason was dropped here, so the CLI printed nothing and
                # the override ran silently.
                if result.reason and not any_warn_reason:
                    any_warn_reason = result.reason
                    warn_rule_id = result.rule_id
                    warn_layer = result.layer
                # DF-TERMINAL-JAIL-12: a plain allowlist match (no warn
                # reason) also carries its rule id here. Determinism: the
                # first matched allow rule in segment order wins; a warn
                # reason + its own rule_id still takes precedence at the
                # return below.
                elif result.rule_id and allow_rule_id is None:
                    allow_rule_id = result.rule_id
                    allow_layer = result.layer
            else:
                # WARN / LOG — allow through
                if getattr(result, "reason", "") and not any_warn_reason:
                    any_warn_reason = result.reason
                    warn_rule_id = result.rule_id
                    warn_layer = result.layer

        if any_modified:
            return InterceptResult(
                action=Action.MODIFY,
                command=original,
                modified=self._rebuild_modified(original, segments, replacements),
                rule_id=modify_rule_id,
                reason="Command modified by auto-sandbox",
                layer=modify_layer or Layer.ENGINE,
            )

        if any_warn_reason:
            return InterceptResult(
                action=Action.ALLOW,
                command=original,
                rule_id=warn_rule_id,
                reason=any_warn_reason,
                layer=warn_layer or Layer.ENGINE,
            )

        # DF-TERMINAL-JAIL-12: the aggregate allow carries the first matched
        # allow rule's id (segment order). rule_id stays None when NO rule
        # matched — that is default-allow (the blocklist is a deny-list), not
        # an approved decision; the layer keeps its ``engine`` default there.
        return InterceptResult(
            action=Action.ALLOW,
            command=original,
            rule_id=allow_rule_id,
            layer=allow_layer or Layer.ENGINE,
        )

    def _rebuild_modified(
        self,
        original: str,
        segments: list[Segment],
        replacements: dict[int, str],
    ) -> str:
        """Rebuild the original command with the rewritten segments in place.

        TJ-GAP-066: the aggregate MODIFY path used to join the rewritten
        segments with a plain space, which DROPPED every shell operator of a
        pipeline — ``go test ./... | tee /tmp/log`` came back as
        ``unshare … bash -c 'go test ./...' tee /tmp/log``, i.e. ``tee`` became
        an argument of the sandboxed first stage and the second stage never
        ran. The rebuild now replaces each rewritten segment wholesale inside
        the ORIGINAL text, so operators, redirections and whitespace survive.

        Two guards run before the rebuilt string is trusted:

        1. the segments handed in must be the ones this command parses to
           (count and raw text), and
        2. the rebuilt string must keep the same segment count and operator
           sequence (``structure_preserved``) — the escaping of a segment that
           carries a quoted operator is not always round-trip safe.

        When either fails, the verdict degrades to a whole-command wrap: the
        original command as ONE quoted argument. That keeps the sandbox (the
        command still runs under namespace isolation) while making it
        structurally impossible to drop or re-bind an operator.
        """
        derived = segment_texts(original)
        if len(derived) == len(segments) and all(
            text == segment.raw for text, segment in zip(derived, segments)
        ):
            rebuilt = rebuild_command(original, replacements)
            if rebuilt is not None and structure_preserved(original, rebuilt):
                return rebuilt
        return (
            f"{_unshare_prefix()}{_escape_for_shell(_wrap_payload(original.strip()))}"
        )

    def _evaluate_segment(self, segment: Segment) -> InterceptResult:
        """Evaluate a single command segment against all rule layers."""
        raw = segment.raw
        unknown_match_result: InterceptResult | None = None

        def evaluate_rules(rules: list[Rule]) -> InterceptResult | None:
            nonlocal unknown_match_result
            for rule in rules:
                match_result = self.matcher.match_segment(segment, rule.match)
                if match_result:
                    return self._rule_result(rule, raw)
                if match_result.details.startswith("Unknown match type"):
                    if unknown_match_result is None:
                        unknown_match_result = InterceptResult(
                            action=Action.ALLOW,
                            command=raw,
                            rule_id=rule.id,
                            reason=f"User rule {rule.id!r} has {match_result.details}",
                            layer=self._layer_for(rule),
                        )
            return None

        # Layer 1: Critical blocklist (builtins + same-ID user overrides)
        result = evaluate_rules(self._blocklist)
        if result is not None:
            return result

        # Layer 2: Allowlist — if matched, skip further evaluation
        result = evaluate_rules(self._allowlist)
        if result is not None:
            return result

        # Layer 3: Auto-sandbox — wrap in unshare
        result = evaluate_rules(self._sandbox)
        if result is not None:
            return result

        # Layer 4: User-defined rules (new ids) — priority order, first match wins
        result = evaluate_rules(self._layer4)
        if result is not None:
            return result
        if unknown_match_result is not None:
            return unknown_match_result

        return InterceptResult(action=Action.ALLOW, command=raw)

    def _layer_for(self, rule: Rule) -> str:
        """The provenance layer of ``rule``: from the loaded-files map, or engine.

        A rule id absent from the map is a BUILTIN_* engine constant — either
        no rules file loaded, or no same-id override replaced it. The unknown-
        action fail-safe branch passes ``layer=None`` straight through so the
        InterceptResult keeps its ``engine`` default there too.
        """
        return self._rule_layers.get(rule.id, Layer.ENGINE)

    def _rule_result(self, rule: Rule, raw: str) -> InterceptResult:
        """Build the InterceptResult for a matched rule (any layer).

        Dispatch by the rule's action:
        - block: BLOCK with the rule's id and block_message
        - modify/sandbox: MODIFY wrapping the command in the unshare
          namespace (the same prefix the built-in auto-sandbox layer uses)
        - warn: ALLOW carrying a would-have-blocked reason (TJ-DF-012) —
          the command runs, but the wrapper surfaces the warning on stderr.
          Same-ID user rules may override a builtin to warn; an ``allow``
          replacement disables that critical block outright (blocklist.py
          contract). Previously this fell into the unknown-action branch with
          a misleading "unknown action 'warn'" reason and the reason was
          dropped, so the override ran silently.
        - allow: ALLOW (rule id retained for traceability)
        - anything else: fail-safe ALLOW with a warning reason (never block
          on an unknown action value)
        """
        layer = self._layer_for(rule)
        if rule.action == Action.BLOCK:
            return InterceptResult(
                action=Action.BLOCK,
                command=raw,
                rule_id=rule.id,
                reason=rule.block_message,
                layer=layer,
            )
        if rule.action in (Action.MODIFY, Action.SANDBOX):
            modified = f"{_unshare_prefix()}{_escape_for_shell(_wrap_payload(raw))}"
            return InterceptResult(
                action=Action.MODIFY,
                command=raw,
                modified=modified,
                rule_id=rule.id,
                reason="Auto-sandbox: wrapped command in namespace isolation",
                layer=layer,
            )
        if rule.action == Action.WARN:
            return InterceptResult(
                action=Action.ALLOW,
                command=raw,
                rule_id=rule.id,
                reason=f"would have blocked: {rule.block_message}",
                layer=layer,
            )
        if rule.action == Action.ALLOW:
            return InterceptResult(
                action=Action.ALLOW, command=raw, rule_id=rule.id, layer=layer
            )
        return InterceptResult(
            action=Action.ALLOW,
            command=raw,
            rule_id=rule.id,
            reason=(
                f"User rule {rule.id!r} has unknown action {rule.action!r} "
                "— allowing (fail-safe)"
            ),
            layer=layer,
        )

    def _result_for(self, rule: Rule, action: str, command: str) -> InterceptResult:
        """The whole-command BLOCK path's result (evaluate()'s blocklist pass).

        This pass runs before ``_rule_result``'s action dispatch matters: the
        loop only admits BLOCK rules, so the result is a plain BLOCK naming
        the rule's id, message, and (TJ-GAP-085) provenance layer.
        """
        return InterceptResult(
            action=action,
            command=command,
            rule_id=rule.id,
            reason=rule.block_message,
            layer=self._layer_for(rule),
        )


# PERF-007: Decider.__init__ walks the SAME rule files the RuleLoader just
# parsed (_build_rule_layers -> _rule_ids_in_file per YAML file), a second
# full read+parse of every rule file on EVERY Decider construction —
# measured 5.2ms -> 2.9ms p50 per one-shot verdict when removed (paired
# harness, 1000 pairs, output_mismatches 0/1000). The memo below serves the
# provenance id scan from a stat-identity key, so the steady path (unchanged
# files) costs one stat() per file instead of a read+parse.
#
# Key shape: (path, st_dev, st_ino, st_mtime_ns, st_size, st_ctime_ns).
# mtime_ns+size invalidates any in-place edit; dev+ino additionally invalidate a
# file REPLACED by rename/copy with a preserved mtime and equal size (cp -p /
# rsync -t / install -p), which a mtime+size key alone would serve stale.
# st_ctime_ns (PERF-008) closes the remaining hole: a write + os.utime
# write-back on the SAME inode that restores the old mtime_ns and byte size
# (touch -r style) reproduces every other component, but the kernel bumps ctime
# on any inode metadata/content change and os.utime CANNOT set it back — so the
# edited file can never present a cached identity. The cost is a spurious cache
# miss (one re-parse) after chmod/chown, never staleness.
#
# Concurrency: safe under concurrent Decider construction WITHOUT a lock.
# Every dict operation here (get / __setitem__ / clear) is atomic under
# CPython's GIL, and a value is only ever stored under the stat key
# observed BEFORE its content was read. Racing constructions may both miss
# and both parse the same file — the parse is a pure function of the file
# content — and the last __setitem__ wins with a value that is correct for
# that key. The worst case is one duplicate parse (the pre-PERF-007 steady
# state), never a torn or stale entry: a stale entry would require the same
# (path, dev, ino, mtime_ns, size, ctime_ns) identity to denote two different
# contents. Hits return a fresh list copy so no caller can mutate shared
# cache state.
#
# The cap bounds memory in a long-lived resident process whose operator
# rewrites rule files repeatedly: past the cap the cache clears wholesale
# and later constructions repopulate it (a clear can only cause re-parses,
# never staleness).
_RULE_IDS_CACHE: dict[tuple[str, int, int, int, int, int], list[str]] = {}
_RULE_IDS_CACHE_MAX_ENTRIES = 1024


def _rule_ids_in_file(file_path: Path) -> list[str]:
    """The rule ids a rules file contributes (PERF-007 memoized).

    Same result as ``_parse_rule_ids_uncached`` (the loader's leniency
    semantics — see there), served from ``_RULE_IDS_CACHE`` when this file
    version was parsed before. A caller re-reading an unchanged file — the
    provenance walk re-reading what ``RuleLoader`` just parsed — pays one
    ``stat()`` instead of a full read+parse.
    """
    try:
        stat = file_path.stat()
    except OSError:
        # The file vanished between the caller's directory walk and here:
        # the uncached read returns [] for the same reason (open -> OSError),
        # so a missing file contributes no ids either way.
        return []
    key = (
        str(file_path),
        stat.st_dev,
        stat.st_ino,
        stat.st_mtime_ns,
        stat.st_size,
        stat.st_ctime_ns,
    )
    cached = _RULE_IDS_CACHE.get(key)
    if cached is not None:
        return list(cached)
    ids = _parse_rule_ids_uncached(file_path)
    if len(_RULE_IDS_CACHE) >= _RULE_IDS_CACHE_MAX_ENTRIES:
        _RULE_IDS_CACHE.clear()
    _RULE_IDS_CACHE[key] = ids
    return list(ids)


def _parse_rule_ids_uncached(file_path: Path) -> list[str]:
    """The rule ids a rules file contributes, read with the loader's semantics.

    Mirrors ``RuleLoader._parse_file``'s leniency: PyYAML when importable,
    the stdlib JSON fallback otherwise, and ANY parse failure (or a document
    that is not a mapping, or a non-list ``rules``) contributes nothing —
    exactly what ``RuleLoader`` would load from this file, so the
    provenance map can never name a rule the loader does not actually hold.
    Schema-refused files raise inside the loader's ``_load_file``; the ids
    this helper returns for such a file are the ones the REFUSAL conversation
    is about, and the loader loads none of them — the map may name ids the
    engine never evaluates, which is harmless (provenance is only read for
    rules that matched). Since TJ-DF-040 the same is true of the
    PyYAML-less JSON-fallback class: the loader REFUSES it (fail closed)
    before any map is built, so this helper's empty-contribution result is
    never consulted for a file of that class either.
    """
    try:
        with open(file_path) as f:
            content = f.read()
    except OSError:
        return []
    data = None
    try:
        import yaml  # type: ignore[import-untyped]

        if hasattr(yaml, "CSafeLoader"):
            data = yaml.load(content, Loader=yaml.CSafeLoader)
        else:
            data = yaml.safe_load(content)
    except Exception:  # noqa: BLE001 — same leniency as the loader
        import json

        try:
            data = json.loads(content)
        except Exception:  # noqa: BLE001 — unparseable → no ids
            return []
    if not isinstance(data, dict):
        return []
    raw_rules = data.get("rules", [])
    if not isinstance(raw_rules, list):
        return []
    return [raw.get("id") for raw in raw_rules if isinstance(raw, dict)]


def _escape_for_shell(cmd: str) -> str:
    """Escape a command string for shell embedding.

    Uses single-quote wrapping with proper handling of embedded quotes.
    """
    # Replace single quotes with '\'' sequence
    escaped = cmd.replace("'", "'\\''")
    return f"'{escaped}'"
