"""adapters/escape.py: v1 fixes R1, R2, C2 (docs/MIGRATION_FROM_V1.md), link policy D-39/D-45."""

import random
import re

import pytest

from shortlist.adapters.escape import (
    UnrenderableText,
    escape_latex,
    href_display,
    href_target,
    mailto_target,
)

BREAKS = [chr(c) for c in (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029)]
OTHER_CONTROLS = [
    chr(c)
    for c in (*range(0x20), 0x7F, *range(0x80, 0xA0), 0xD800, 0xDBFF, 0xDC00, 0xDFFF)
    if chr(c) not in BREAKS
]

_TEXT_TOKENS = {
    r"\textbackslash{}": "\\",
    r"\textasciitilde{}": "~",
    r"\textasciicircum{}": "^",
    r"\&": "&",
    r"\%": "%",
    r"\$": "$",
    r"\#": "#",
    r"\_": "_",
    r"\{": "{",
    r"\}": "}",
}
_TEXT_TOKEN = re.compile(
    "|".join(re.escape(t) for t in sorted(_TEXT_TOKENS, key=len, reverse=True))
)
_SPECIALS = set("\\&%$#_{}~^")


def _unescape(latex: str) -> str:
    """Inverse of escape_latex. Fails if anything special is left outside a known escape."""
    out, pos = [], 0
    for m in _TEXT_TOKEN.finditer(latex):
        plain = latex[pos : m.start()]
        assert not _SPECIALS & set(plain), f"unescaped special in {latex!r}"
        out += [plain, _TEXT_TOKENS[m.group()]]
        pos = m.end()
    tail = latex[pos:]
    assert not _SPECIALS & set(tail), f"unescaped special in {latex!r}"
    return "".join([*out, tail])


def test_plain_specials_typeset_literally() -> None:
    assert escape_latex("50% & #1 a_b $5 {x}") == r"50\% \& \#1 a\_b \$5 \{x\}"


def test_r1_backslash_renders_as_itself() -> None:
    assert escape_latex("C:\\x") == r"C:\textbackslash{}x"
    # v1 bug: the braces of \textbackslash{} were escaped again into "\{\}".
    assert escape_latex("\\{}") == r"\textbackslash{}\{\}"


def test_c2_any_text_round_trips_with_nothing_left_unescaped() -> None:
    rng = random.Random(20261127)
    alphabet = "\\&%$#_{}~^ aZ0:/." + chr(0x2013) + chr(0xE9) + "".join(BREAKS)
    breaks = re.compile("[" + re.escape("".join(BREAKS)) + "]+")
    for _ in range(2000):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24)))
        out = escape_latex(text)
        assert not set(out) & set(BREAKS)  # one line per node
        assert _unescape(out) == breaks.sub(" ", text)


def test_line_breaks_become_one_space() -> None:
    assert escape_latex("a" + chr(13) + chr(10) + "b" + chr(9) + "c" + chr(0x2028) + "d") == (
        "a b c d"
    )


@pytest.mark.parametrize("char", OTHER_CONTROLS, ids=lambda c: f"U+{ord(c):04X}")
def test_other_control_characters_are_refused_loudly(char: str) -> None:
    with pytest.raises(UnrenderableText):
        escape_latex(f"a{char}b")


def test_r2_link_target_keeps_tilde_and_percent_encodes_tex_specials() -> None:
    target = href_target("https://example.com/~jane/a{b}")
    # Each `%` of the encoding is TeX-escaped too; hyperref turns `\%` back into `%`.
    assert target == r"https://example.com/~jane/a\%7Bb\%7D"
    assert "textasciitilde" not in target


def test_r2_every_reported_character_in_a_link_target() -> None:
    target = href_target("https://x.com/a_b~c{d}e^f$g&h#i%20")
    assert target == r"https://x.com/a\_b~c\%7Bd\%7De\%5Ef\%24g\&h\#i\%20"


def test_backslash_in_url_is_encoded_not_dropped() -> None:
    assert href_target("https://x.com/a\\b") == r"https://x.com/a\%5Cb"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://x.com/p", "https://x.com/p"),
        ("http://x.com/p", "http://x.com/p"),
        ("HTTPS://X.com/p", "https://X.com/p"),
        ("github.com/jane", "https://github.com/jane"),
        ("www.x.com", "https://www.x.com"),
        ("//x.com/a", "https://x.com/a"),
        ("example.com:8080/x", "https://example.com:8080/x"),
        ("  https://x.com/a b  ", r"https://x.com/a\%20b"),
    ],
)
def test_d39_http_kept_and_missing_scheme_gets_https(url: str, expected: str) -> None:
    assert href_target(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "data:text/html,x",
        "ftp://x.com",
        "",
        "  ",
        "https://",
    ],
)
def test_d39_other_schemes_and_empty_urls_get_no_link(url: str) -> None:
    assert href_target(url) is None


def test_mailto_targets() -> None:
    assert href_target("mailto:jane_doe@x.com") == r"mailto:jane\_doe@x.com"
    assert mailto_target("jane_doe@x.com") == r"mailto:jane\_doe@x.com"
    assert mailto_target(" a b@x.com ") == r"mailto:a\%20b@x.com"
    assert mailto_target("") is None
    assert href_target("mailto:") is None


def test_c2_link_targets_never_carry_tex_syntax() -> None:
    rng = random.Random(7)
    alphabet = "\\&%$#_{}~^ <>\"'aZ0:/.?=" + chr(0xE9)
    allowed_escapes = re.compile(r"\\[%#&_]")
    for _ in range(2000):
        url = "https://x.com/" + "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24)))
        target = href_target(url)
        assert target is not None
        # After removing the escapes hyperref understands, no TeX-special character may remain:
        # not even a bare % # & _, since those would be live inside a macro argument.
        rest = allowed_escapes.sub("", target)
        assert not set(rest) & set("\\{}^$ %#&_"), target


def test_href_display_is_readable_and_escaped() -> None:
    assert href_display("https://www.github.com/jane/") == "github.com/jane"
    assert href_display("mailto:a_b@x.com") == r"a\_b@x.com"
    assert href_display("https://x.com/~j") == r"x.com/\textasciitilde{}j"


def test_mailto_query_keeps_its_structure() -> None:
    target = href_target("mailto:jane@x.com?subject=Hi there&cc=b@x.com")
    assert target == r"mailto:jane@x.com?subject=Hi\%20there\&cc=b@x.com"


def test_d45_tel_links_and_bare_emails() -> None:
    assert href_target("tel:+1 (555) 010-0100") == r"tel:+1\%20(555)\%20010-0100"
    assert href_target("tel:") is None
    assert href_target("jane.doe@example.com") == "mailto:jane.doe@example.com"
    assert href_display("tel:+15550100") == "+15550100"


def test_tel_parameters_and_email_like_urls() -> None:
    assert href_target("tel:+1-555-0100;ext=22") == "tel:+1-555-0100;ext=22"
    assert href_target("x.com?ref=a@b.co") == "https://x.com?ref=a@b.co"
    assert href_display("mailto:a@x.com?subject=Hi") == "a@x.com"
