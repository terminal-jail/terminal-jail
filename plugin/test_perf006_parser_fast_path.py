"""PERF-006: the guarded single-segment fast path in parse_command.

parse_command() used to route EVERY input through the per-character
_tokenize()/_split_parts() scan. When an input cannot contain a shell
operator, a quote, ``$``/backtick substitution syntax, a newline, or any
separator str.split() honours but the scanner does not, the shipped chain
provably reduces to "split on space/tab, classify each word, join with
single spaces" — so parse_command() takes a str.split() fast path for
exactly those inputs and the shipped path for everything else.

These tests pin all four sides of that contract:

* eligibility — guard-admitted inputs never reach _tokenize(), and every
  excluded class (operators, quotes, ``$``/backticks, LF, CR, and every
  exotic Unicode separator) still does;
* equivalence — parse_command() output is value-identical to the shipped
  chain on a 13-case corpus covering safe, assignment, quote, pipe,
  redirect, substitution, backtick, semicolon/newline, dangerous, and
  64/8192/20480-byte padded shapes;
* load-bearing exclusions — LF, CR, and the exotic separators really do
  ride INSIDE tokens on the shipped path, so a naive str.split() fast
  path would corrupt them (the guard is not decorative);
* fail-open and exact token shapes — empty/bytes inputs, cumulative
  token positions, whitespace-collapsed raws, and identical decider
  verdicts through the fast path.
"""

from __future__ import annotations

import sys

import pytest
from terminal_jail.interruptor import parser as parser_mod
from terminal_jail.interruptor.config import Config
from terminal_jail.interruptor.decider import Decider
from terminal_jail.interruptor.parser import (
    Segment,
    SegmentType,
    TokenType,
    parse_command,
)

# The PERF-006 benchmark input: a 20,480-byte single-segment safe command.
_PADDED_20KB = "ls -la " + "#" * 20473

# The prototype equivalence corpus (PERF-006 board reasoning), kept
# case-for-case: safe single commands, assignments, quoted text, pipes,
# redirects, command substitutions, backticks, semicolon/newline, a
# dangerous command, and 64/8192/20480-byte padded commands.
CORPUS = [
    "ls -la",
    "echo hello world",
    'VAR=value echo "$VAR"',
    "cat /etc/passwd | grep root",
    "printf '%s' \"quoted text\" > /tmp/out",
    "echo $(printf nested) && echo done",
    "echo `date` ; printf ok",
    "cat < input 2>&1 | tee output",
    "echo one\necho two",
    "rm -rf /",
    "ls -la " + "#" * 64,
    "ls -la " + "#" * 8192,
    "ls -la " + "#" * 20480,
]


def _shipped_parse(command: str) -> list[Segment]:
    """The shipped parse_command() chain, built from its own primitives.

    This is the exact pre-PERF-006 algorithm; the equivalence tests compare
    parse_command() against it so a drift in the fast path fails loudly.
    """
    tokens = parser_mod._tokenize(command.strip())
    if not tokens:
        return []
    groups = parser_mod._group_by_operator(tokens)
    if not groups:
        return []
    return [
        Segment(
            type=SegmentType.SIMPLE,
            tokens=group,
            raw=parser_mod._reconstruct_text(group),
            pos=group[0].pos if group else 0,
        )
        for group in groups
    ]


def _isolated_decider(tmp_path) -> Decider:
    """A Decider seeing only the built-in rules (no host rules leak in)."""
    system_dir = tmp_path / "system-rules.d"
    user_dir = tmp_path / "user-rules.d"
    system_dir.mkdir()
    user_dir.mkdir()
    return Decider(
        Config(system_rules_dir=str(system_dir), user_rules_dir=str(user_dir))
    )


def _verdict(decider: Decider, segments, command: str) -> tuple:
    """The decision-relevant fields of an InterceptResult (it has no __eq__)."""
    result = decider.evaluate(segments, command)
    return (result.action, result.rule_id, result.modified, result.reason, result.layer)


class TestFastPathEligibility:
    """Which inputs take the fast path, and which keep the shipped path."""

    def test_eligible_inputs_skip_the_scanner(self, monkeypatch) -> None:
        def _forbidden(cmd):
            raise AssertionError(
                f"shipped scanner reached for a guard-admitted input: {cmd!r}"
            )

        monkeypatch.setattr(parser_mod, "_tokenize", _forbidden)
        # None of these may raise: the fast path must handle them alone.
        assert parse_command("echo hello world")
        assert parse_command("ls -la /tmp/some/path --color=auto")
        assert parse_command("VAR=value echo hi")
        assert parse_command("FOO=bar")
        assert parse_command("echo\thello\tworld")
        assert parse_command("echo   lots    of    spaces")
        assert parse_command("  leading and trailing  ")
        assert parse_command(r"echo a\ b")  # backslash is a plain word char
        assert parse_command(_PADDED_20KB)

    @pytest.mark.parametrize(
        "command",
        [
            pytest.param("echo a | grep b", id="pipe"),
            pytest.param("echo a && echo b", id="boolean_and"),
            pytest.param("echo a || echo b", id="boolean_or"),
            pytest.param("echo a ; echo b", id="semicolon"),
            pytest.param("sleep 5 &", id="background"),
            pytest.param("echo a > out", id="redirect_out"),
            pytest.param("echo a >> out", id="redirect_append"),
            pytest.param("cat < in", id="redirect_in"),
            pytest.param("ls a 2> err", id="redirect_stderr"),
            pytest.param("ls a 2>> err", id="redirect_stderr_append"),
            pytest.param('echo "$HOME"', id="double_quote"),
            pytest.param("echo '$HOME'", id="single_quote"),
            pytest.param("echo $(whoami)", id="command_substitution"),
            pytest.param("echo ${HOME}", id="variable_braces"),
            pytest.param("echo $HOME", id="variable_dollar"),
            pytest.param("echo `date`", id="backtick_substitution"),
            pytest.param("cat <<EOF\nbody\nEOF", id="heredoc"),
            pytest.param("echo one\necho two", id="newline"),
            pytest.param("echo one\recho two", id="carriage_return"),
            pytest.param("echo a\vfoo", id="vertical_tab"),
            pytest.param("echo a\fbar", id="form_feed"),
            pytest.param("echo a\x1cb", id="file_separator"),
            pytest.param("echo a\x1db", id="group_separator"),
            pytest.param("echo a\x1eb", id="record_separator"),
            pytest.param("echo a\x1fb", id="unit_separator"),
            pytest.param("echo a\x85b", id="next_line"),
            pytest.param("echo a\xa0b", id="nbsp"),
            pytest.param("echo a\u3000b", id="ideographic_space"),
        ],
    )
    def test_ineligible_inputs_take_shipped_path(
        self, monkeypatch, command: str
    ) -> None:
        reference = _shipped_parse(command)
        seen = []
        real_tokenize = parser_mod._tokenize

        def spy(cmd):
            seen.append(cmd)
            return real_tokenize(cmd)

        monkeypatch.setattr(parser_mod, "_tokenize", spy)
        assert parse_command(command) == reference
        assert seen == [command.strip()], (
            f"input did not take the shipped path: {command!r}"
        )

    def test_guard_excludes_every_unicode_separator_except_space_and_tab(
        self,
    ) -> None:
        """Machine-derived, not a hand list: sweep every codepoint and require
        the guard to match every str.split() separator except space and tab."""
        all_chars = "".join(map(chr, range(sys.maxunicode + 1)))
        separators = {c for c in all_chars if c.isspace()} - {" ", "\t"}
        matched = set(parser_mod._FAST_PATH_EXCLUDE_RE.findall(all_chars))
        assert separators <= matched, (
            f"str.split() separators the guard misses: {sorted(separators - matched)!r}"
        )
        assert " " not in matched and "\t" not in matched

    @pytest.mark.parametrize(
        "literal",
        [
            pytest.param("|", id="pipe"),
            pytest.param(";", id="semicolon"),
            pytest.param("&", id="background"),
            pytest.param("<", id="redirect_in"),
            pytest.param(">", id="redirect_out"),
            pytest.param('"', id="double_quote"),
            pytest.param("'", id="single_quote"),
            pytest.param("$", id="dollar"),
            pytest.param("`", id="backtick"),
            pytest.param("\n", id="newline"),
            pytest.param("\r", id="carriage_return"),
        ],
    )
    def test_guard_matches_each_danger_character(self, literal: str) -> None:
        assert parser_mod._FAST_PATH_EXCLUDE_RE.search(f"echo {literal} rest"), (
            f"guard does not exclude {literal!r}"
        )


class TestExclusionsAreLoadBearing:
    """The excluded separators must stay excluded: the shipped scanner keeps
    them INSIDE tokens, so a naive str.split() fast path would corrupt the
    parse for exactly the inputs the guard routes to the shipped path."""

    @pytest.mark.parametrize(
        "literal",
        [
            pytest.param("\n", id="newline"),
            pytest.param("\r", id="carriage_return"),
            pytest.param("\v", id="vertical_tab"),
            pytest.param("\f", id="form_feed"),
            pytest.param("\x1c", id="file_separator"),
            pytest.param("\x85", id="next_line"),
            pytest.param("\xa0", id="nbsp"),
            pytest.param("\u3000", id="ideographic_space"),
        ],
    )
    def test_separator_rides_inside_a_token_on_shipped_path(self, literal: str) -> None:
        command = f"echo a{literal}b"
        segments = parse_command(command)
        assert len(segments) == 1
        assert segments[0].tokens == [
            parser_mod.Token(TokenType.WORD, "echo", 0),
            parser_mod.Token(TokenType.WORD, f"a{literal}b", 4),
        ]
        assert segments[0].raw == f"echo a{literal}b"
        # A str.split()-based fast path would have split the word — which is
        # exactly why the guard excludes this character.
        assert " ".join(command.strip().split()) != segments[0].raw


class TestFastPathEquivalence:
    """parse_command() must be value-identical to the shipped chain."""

    @pytest.mark.parametrize("command", CORPUS, ids=lambda c: repr(c)[:48])
    def test_corpus_matches_shipped_chain(self, command: str) -> None:
        assert parse_command(command) == _shipped_parse(command)

    def test_benchmark_shaped_input_is_single_segment_exact(self) -> None:
        assert len(_PADDED_20KB) == 20480
        segments = parse_command(_PADDED_20KB)
        assert len(segments) == 1
        assert segments[0].raw == _PADDED_20KB
        assert segments == _shipped_parse(_PADDED_20KB)


class TestFastPathTokenShape:
    """Exact token values, positions, and raws for guard-admitted input."""

    def test_word_positions_are_cumulative_part_lengths(self) -> None:
        # The shipped _tokenize() advances pos by part lengths, NOT source
        # offsets: whitespace between tokens is skipped without consuming pos.
        segments = parse_command("echo hello world")
        assert segments == [
            Segment(
                type=SegmentType.SIMPLE,
                tokens=[
                    parser_mod.Token(TokenType.WORD, "echo", 0),
                    parser_mod.Token(TokenType.WORD, "hello", 4),
                    parser_mod.Token(TokenType.WORD, "world", 9),
                ],
                raw="echo hello world",
                pos=0,
            )
        ]

    def test_tab_and_space_runs_collapse_like_the_scanner(self) -> None:
        segments = parse_command("echo\tmany   words")
        assert segments[0].raw == "echo many words"
        assert [t.pos for t in segments[0].tokens] == [0, 4, 8]
        assert segments == _shipped_parse("echo\tmany   words")

    def test_assignment_classification_matches_shipped(self) -> None:
        segments = parse_command("VAR=value ls -la")
        assert segments[0].tokens[0].type is TokenType.ASSIGNMENT
        assert segments[0].tokens[1].type is TokenType.WORD
        assert segments == _shipped_parse("VAR=value ls -la")

    def test_leading_digit_is_a_word_not_an_assignment(self) -> None:
        segments = parse_command("1VAR=value echo hi")
        assert all(t.type is TokenType.WORD for t in segments[0].tokens)
        assert segments == _shipped_parse("1VAR=value echo hi")

    def test_strip_behavior_matches_shipped(self) -> None:
        assert parse_command("  echo hi  ") == parse_command("echo hi")
        assert parse_command("  echo hi  ") == _shipped_parse("  echo hi  ")

    def test_backslash_stays_fast_path_and_literal(self) -> None:
        command = r"echo a\ b"
        segments = parse_command(command)
        assert segments[0].raw == "echo a\\ b"
        assert segments == _shipped_parse(command)


class TestFailOpenPreserved:
    """The fast path must keep parse_command()'s fail-open contract."""

    @pytest.mark.parametrize("command", ["", "   ", "\t\n", None])
    def test_empty_and_blank_stay_empty(self, command) -> None:
        assert parse_command(command) == []

    def test_bytes_input_still_fails_open(self) -> None:
        # The guard regex raises TypeError on bytes; parse_command must keep
        # returning [] (the shipped chain hit the same TypeError later, in
        # the assignment match inside _tokenize).
        assert parse_command(b"echo hi") == []

    def test_operator_flood_with_unterminated_quote_fails_open(self) -> None:
        assert parse_command('echo "unterminated') == _shipped_parse(
            'echo "unterminated'
        )


class TestDeciderVerdictsUnchanged:
    """Security matching must be identical through the fast path."""

    @pytest.mark.parametrize(
        "command,rule_id",
        [
            pytest.param("rm -rf /", "builtin-rm-rf-root", id="rm_rf_root"),
            pytest.param("sudo id", "builtin-sudo", id="sudo"),
            pytest.param("mkfs.ext4 /dev/sda", "builtin-mkfs", id="mkfs"),
            pytest.param("kill -9 -1", "builtin-kill-all", id="kill_all"),
        ],
    )
    def test_fast_path_block_verdicts_match_shipped_chain(
        self, tmp_path, command: str, rule_id: str
    ) -> None:
        decider = _isolated_decider(tmp_path)
        fast = _verdict(decider, parse_command(command), command)
        shipped = _verdict(decider, _shipped_parse(command), command)
        assert fast == shipped
        assert fast[0] == "block"
        assert fast[1] == rule_id

    def test_allow_verdict_matches_shipped_chain(self, tmp_path) -> None:
        decider = _isolated_decider(tmp_path)
        command = "echo hello world"
        assert _verdict(decider, parse_command(command), command) == _verdict(
            decider, _shipped_parse(command), command
        )
