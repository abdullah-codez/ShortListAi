"""Hand-written LaTeX (`raw` nodes and `raw_preamble`): an allow-list (D-55, docs/SECURITY.md).

`--untrusted` stops shell escape but not file access, and a deny-list of primitives can be dodged
(`\\begin{input}`, expl3 names, `\\@@input`, packages that read files). So user-written LaTeX may
use only the formatting commands, environments and packages listed here, plus commands it defines
itself with `\\newcommand`. Anything else makes the tree or style invalid, so it can't be stored,
rendered or compiled. Generated text never reaches this check: adapters escape it.

The tokenizer is shared with the compile worker's whole-document scan (`compile/scan.py`).
"""

import re
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass

# \word, \<one character>, or a comment. Names are read as ASCII letters only: those always have
# catcode 11 (catcode changes are refused), whereas Unicode letters, digits and symbols vary
# (`\input²` is `\input` then `²` to XeTeX). Reading `\inputé` as `\input` errs on the safe side.
_TOKEN = re.compile(r"\\([A-Za-z]+|.|\n|\Z)|%[^\n]*", re.DOTALL)
_HATS = re.compile(r"\^\^")
_ENV_ARG = re.compile(r"[ \t]*(?:\n[ \t]*)?\{([A-Za-z]+\*?)\}")
_PACKAGE_ARG = re.compile(r"[ \t]*(?:\[[A-Za-z0-9=,.\- ]*\])?[ \t]*\{([A-Za-z0-9\-, ]+)\}")
_DEFINED_NAME = re.compile(r"[ \t]*\*?[ \t]*(?:\{\\([A-Za-z]+)\}|\\([A-Za-z]+))")
_FONTAWESOME = re.compile(r"fa[A-Z][A-Za-z]*")


@dataclass(frozen=True)
class ControlSequence:
    name: str  # without the backslash; one character for a control symbol
    line: int  # 1-based
    end: int  # offset just after the control sequence in the source


COMMENT = "%comment"  # never a real control-sequence name (letters, or one character)


def control_sequences(src: str) -> Iterator[ControlSequence | int]:
    """Control sequences in `src`, in order, including those inside comments: `\\url`, `\\href` and
    `\\verb` read `%` as a character, so text after it may well be read by TeX. A bare `int` is the
    line of a `^^` (a character code such as `^^5c` can spell a backslash, so callers refuse it).
    An unescaped `%` is yielded as a ControlSequence named `COMMENT`.

    Every `^^` anywhere is reported first, whatever surrounds it: `\\^^69nput` is `\\input` to TeX
    (it decodes `^^69` while reading the name), though a tokenizer sees the symbol `\\^`."""
    newlines = [i for i, ch in enumerate(src) if ch == "\n"]
    for m in _HATS.finditer(src):
        yield bisect_left(newlines, m.start()) + 1
    yield from _tokens(src, newlines)


def _tokens(src: str, newlines: list[int]) -> Iterator[ControlSequence | int]:
    for m in _TOKEN.finditer(src):
        lexeme = m.group(0)
        line = bisect_left(newlines, m.start()) + 1
        if lexeme.startswith("%"):
            yield ControlSequence(COMMENT, line, m.start() + 1)
            # scan the rest of the line as code
            rest = lexeme[1:]
            found = _tokens(rest, [i for i, ch in enumerate(rest) if ch == "\n"])
            yield from _offset(found, line - 1, m.start() + 1)
        else:
            yield ControlSequence(m.group(1), line, m.end())


def _offset(
    found: Iterator[ControlSequence | int], lines: int, chars: int
) -> Iterator[ControlSequence | int]:
    for cs in found:
        if isinstance(cs, int):
            yield cs + lines
        else:
            yield ControlSequence(cs.name, cs.line + lines, cs.end + chars)


def environment_name(src: str, cs: ControlSequence) -> str | None:
    """The literal `{name}` after `\\begin`/`\\end`, or None if the argument isn't literal."""
    m = _ENV_ARG.match(src, cs.end)
    return m.group(1) if m else None


def package_names(src: str, cs: ControlSequence) -> list[str] | None:
    """The literal package list after `\\usepackage[...]`, or None if it isn't literal."""
    m = _PACKAGE_ARG.match(src, cs.end)
    return [p.strip() for p in m.group(1).split(",") if p.strip()] if m else None


WORDS = frozenset({
    # type style and size
    "textbf", "textit", "textsl", "textsc", "textup", "textmd", "textnormal", "textrm", "textsf",
    "texttt", "emph", "underline", "bfseries", "mdseries", "itshape", "slshape", "scshape",
    "upshape", "normalfont", "rmfamily", "sffamily", "ttfamily", "em", "tiny", "scriptsize",
    "footnotesize", "small", "normalsize", "large", "Large", "LARGE", "huge", "Huge", "fontsize",
    "selectfont",
    # spacing and layout
    "hspace", "vspace", "hfill", "vfill", "hfil", "vfil", "quad", "qquad", "enspace",
    "thinspace", "negthinspace", "smallskip", "medskip", "bigskip", "newline", "linebreak",
    "nolinebreak", "pagebreak", "nopagebreak", "newpage", "clearpage", "noindent", "indent", "par",
    "centering", "raggedright", "raggedleft", "nobreak", "mbox", "makebox", "fbox", "framebox",
    "raisebox", "parbox", "rule", "strut", "phantom", "hphantom", "vphantom", "leavevmode",
    "item", "titlerule", "section", "subsection", "subsubsection",
    # lengths (as arguments of \setlength and in dimensions)
    "setlength", "addtolength", "parindent", "parskip", "itemsep", "topsep", "parsep",
    "partopsep", "tabcolsep", "baselineskip", "leftmargin", "rightmargin", "labelsep",
    "labelwidth", "columnsep", "textwidth", "linewidth", "columnwidth", "fill", "stretch",
    "extracolsep", "fboxsep", "fboxrule", "arraystretch",
    # tables
    "hline", "cline", "multicolumn", "tabularnewline", "toprule", "midrule", "bottomrule",
    # links and colour
    "href", "url", "textcolor", "color", "colorbox",
    # symbols and logos
    "LaTeX", "TeX", "ldots", "dots", "cdots", "textbullet", "textbar", "textendash",
    "textemdash", "textasciitilde", "textasciicircum", "textbackslash", "textless",
    "textgreater", "textregistered", "texttrademark", "textcopyright", "copyright",
    "textperiodcentered", "textdegree", "S", "P", "dag", "ddag", "cdot", "bullet", "times",
    "div", "pm", "leq", "geq", "neq", "le", "ge", "approx", "sim", "infty", "to", "rightarrow",
    "leftarrow", "Rightarrow", "ast", "star", "circ", "diamond", "alpha", "beta", "gamma",
    "delta", "mu", "pi", "sigma", "lambda", "mathbf", "mathrm", "mathit", "text", "frac",
    "sqrt", "Mundus", "Letter", "Mobilefone", "Telefon", "Email",
    # Jake's template macros
    "resumeItem", "resumeSubheading", "resumeSubSubheading", "resumeProjectHeading",
    "resumeSubItem", "resumeSubHeadingListStart", "resumeSubHeadingListEnd",
    "resumeItemListStart", "resumeItemListEnd",
    # defining commands (see DEFINERS)
    "newcommand", "renewcommand",
    "begin", "end",
})  # fmt: skip
PREAMBLE_WORDS = frozenset({
    "usepackage", "definecolor", "titleformat", "titlespacing", "urlstyle", "hypersetup",
    "setlist", "pagestyle", "thispagestyle", "fancyhf", "fancyhead", "fancyfoot",
    "headrulewidth", "footrulewidth", "raggedbottom", "geometry",
})  # fmt: skip
SYMBOLS = frozenset("\\,;:! %&$#_{}-/'`\"^~=.|()[]\n")
ENVIRONMENTS = frozenset({
    "itemize", "enumerate", "description", "center", "flushleft", "flushright", "tabular",
    "tabular*", "tabularx", "minipage", "multicols", "quote", "quotation",
})  # fmt: skip
PACKAGES = frozenset({
    "xcolor", "color", "hyperref", "url", "titlesec", "enumitem", "geometry", "fullpage",
    "tabularx", "array", "booktabs", "multicol", "fancyhdr", "marvosym", "latexsym", "amsmath",
    "amssymb", "fontawesome5", "babel", "ulem", "calc", "ragged2e", "setspace", "parskip",
    "textcomp", "microtype",
})  # fmt: skip
# Only \newcommand creates a name: LaTeX refuses it for a name that already exists, so a real
# command can't be passed off as the user's own. \renewcommand may only redefine a name that
# is already allowed. (\providecommand is left out: it silently keeps an existing command.)
DEFINERS = frozenset({"newcommand", "renewcommand"})
# What \renewcommand may change besides the user's own \newcommand names: formatting macros
# only. Never a definer or anything structural, or the allow-list could be switched off
# (`\renewcommand{\newcommand}[2]{}` would make every later \newcommand a no-op that this
# check still counted as a definition).
RENEWABLE = frozenset({
    "arraystretch", "baselinestretch", "labelitemi", "labelitemii", "labelitemiii",
    "headrulewidth", "footrulewidth", "resumeItem", "resumeSubheading", "resumeSubSubheading",
    "resumeProjectHeading", "resumeSubItem", "resumeSubHeadingListStart",
    "resumeSubHeadingListEnd", "resumeItemListStart", "resumeItemListEnd",
})  # fmt: skip


def _letter_follows(src: str, at: int) -> bool:
    return at < len(src) and not src[at].isascii() and src[at].isalpha()


def raw_latex_problem(src: str, *, preamble: bool = False) -> str | None:
    """Why `src` can't be used as hand-written LaTeX, or None if it is allowed."""
    words = WORDS | PREAMBLE_WORDS if preamble else WORDS
    defined: set[str] = set()
    skip_to = -1
    for cs in control_sequences(src):
        if isinstance(cs, int):
            return f"line {cs}: ^^ character codes aren't allowed"
        name = cs.name
        if name == COMMENT:  # `\url{a%}` would let TeX read what a comment hides from us
            return f"line {cs.line}: comments aren't allowed in hand-written LaTeX (use \\%)"
        if name.isascii() and name.isalpha() and _letter_follows(src, cs.end):
            # XeTeX reads a Unicode letter as part of the name (`\inputé` is one name), so what we
            # read as `\input` would be a different command to TeX.
            return f"line {cs.line}: \\{name} can't be followed directly by a non-ASCII letter"
        if cs.end <= skip_to:  # the name being defined by \newcommand
            continue
        if name in defined:  # the user's own command (a one-letter name included)
            continue
        if len(name) == 1 or name == "\n" or name == "":
            if name not in SYMBOLS or name == "":
                return f"line {cs.line}: \\{name} isn't allowed in hand-written LaTeX"
            continue
        if name not in words and name not in defined and not _FONTAWESOME.fullmatch(name):
            return f"line {cs.line}: \\{name} isn't allowed in hand-written LaTeX"
        if name in ("begin", "end"):
            env = environment_name(src, cs)
            if env not in ENVIRONMENTS:
                return f"line {cs.line}: \\{name} needs an allowed environment name"
        elif name == "usepackage":
            packages = package_names(src, cs)
            if packages is None or not set(packages) <= PACKAGES:
                return f"line {cs.line}: that package isn't allowed"
        elif name in DEFINERS:
            m = _DEFINED_NAME.match(src, cs.end)
            if not m:
                return f"line {cs.line}: \\{name} needs a plain command name"
            target = m.group(1) or m.group(2)
            if name == "renewcommand" and target not in RENEWABLE and target not in defined:
                return (
                    f"line {cs.line}: \\renewcommand can only change your own commands "
                    "or formatting macros such as \\arraystretch"
                )
            if name == "newcommand" and (target in WORDS or target in PREAMBLE_WORDS):
                return f"line {cs.line}: \\{target} already exists"
            defined.add(target)
            skip_to = m.end()
    return None
