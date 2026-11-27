"""Pre-compile scan for forbidden TeX primitives (docs/SECURITY.md → Compile sandbox).

`--untrusted` already disables shell escape. This scan is the second layer: it rejects LaTeX that
tries to run commands, read or write files, change how characters are read, or build control
sequence names indirectly (which would get around a name check). It runs on the whole document
before every compile, so it covers user-written `raw` nodes and `raw_preamble`; adapter output
never needs any of these (a test renders the templates through it).
"""

import re
from dataclasses import dataclass

# Control words that are refused outright (D-54).
FORBIDDEN = frozenset({
    # running programs and writing files
    "write", "write18", "immediate", "openout", "closeout", "shellescape", "ShellEscape",
    # reading files outside what the adapter supplies
    "input", "include", "InputIfFileExists", "IfFileExists", "openin", "read", "readline",
    "includegraphics", "verbatiminput", "lstinputlisting", "import", "subimport",
    # changing how input is read, or building names to dodge this list
    "catcode", "lccode", "uccode", "csname", "endcsname", "scantokens", "everyeof",
    "endlinechar", "string", "lowercase", "uppercase", "detokenize", "romannumeral",
    "expandafter", "noexpand", "futurelet",
    # engine-level escapes
    "directlua", "luaexec", "special", "pdfobj", "XeTeXpicfile", "XeTeXpdffile",
    "tex", "primitive",
})  # fmt: skip
_CONTROL_WORD = re.compile(r"\\([A-Za-z@]+)")
_HAT_HAT = re.compile(r"\^\^")  # ^^5c-style character codes can spell a backslash


@dataclass(frozen=True)
class Violation:
    line: int  # 1-based
    what: str


def scan(tex: str) -> list[Violation]:
    """Every forbidden construct in `tex`, in order. Comments (after an unescaped %) are skipped."""
    found: list[Violation] = []
    for number, line in enumerate(tex.splitlines(), start=1):
        code = _strip_comment(line)
        for m in _CONTROL_WORD.finditer(code):
            if m.group(1) in FORBIDDEN:
                found.append(Violation(number, "\\" + m.group(1)))
        if _HAT_HAT.search(code):
            found.append(Violation(number, "^^ character code"))
    return found


def _strip_comment(line: str) -> str:
    """The line up to its first unescaped `%`.

    A `%` after an odd run of backslashes is literal text.
    """
    for i, ch in enumerate(line):
        if ch == "%":
            run = len(line[:i]) - len(line[:i].rstrip("\\"))
            if run % 2 == 0:
                return line[:i]
    return line
