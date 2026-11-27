"""Pre-compile scan of the whole document (docs/SECURITY.md → Compile sandbox, D-54, D-55).

`--untrusted` disables shell escape but not file access. Hand-written LaTeX (`raw` nodes and
`raw_preamble`) is already held to an allow-list when the tree and style are validated
(`docmodel/rawtex.py`); this scan is the second layer, over the whole document the worker is
about to compile. It refuses commands that run programs, read or write files, change how input
is read, build control-sequence names indirectly, or reach the engine; environments whose name
isn't literal or is one of those; and packages outside the adapters' and the allow-list's.
Adapter output never needs any of these (a test renders the templates through it).

Neither layer replaces OS confinement of the compiler process (SECURITY.md, ROADMAP M5-T1).
"""

from dataclasses import dataclass

from shortlist.docmodel.rawtex import (
    PACKAGES,
    ControlSequence,
    control_sequences,
    environment_name,
    package_names,
)

# Control words that are refused outright.
FORBIDDEN = frozenset({
    # running programs and writing files
    "write", "write18", "immediate", "openout", "closeout", "shellescape", "ShellEscape",
    "filecontents", "newwrite",
    # reading files outside what the adapter supplies
    "input", "include", "InputIfFileExists", "IfFileExists", "openin", "read", "readline",
    "includegraphics", "verbatiminput", "lstinputlisting", "import", "subimport", "font",
    "fontspec", "VerbatimInput", "CatchFileDef", "CatchFileEdef", "includepdf", "embedfile",
    "attachfile", "textattachfile", "notextattachfile", "newread", "endinput",
    "pdffiledump", "pdffilesize", "pdfmdfivesum", "pdffilemoddate", "filesize", "filedump",
    "mdfivesum", "filemoddate", "XeTeXpicfile", "XeTeXpdffile", "XeTeXpdfpagecount",
    # changing how input is read, or building names to dodge this list
    "catcode", "lccode", "uccode", "csname", "endcsname", "scantokens", "everyeof",
    "endlinechar", "string", "lowercase", "uppercase", "detokenize", "romannumeral",
    "expandafter", "noexpand", "futurelet", "makeatletter", "makeatother", "ExplSyntaxOn",
    "ExplSyntaxOff", "UseName", "nameuse", "csuse", "csdef", "cslet", "ifcsname",
    "begingroup", "aftergroup", "afterassignment", "everypar", "everymath",
    # engine-level escapes
    "directlua", "luaexec", "luadirect", "special", "pdfobj", "pdfliteral", "literalps",
    "tex", "primitive",
    # defining or expanding behind the allow-list's back, building a backslash from characters
    # (\meaning, \Uchar), and files LaTeX reads back on its next pass (.toc and friends)
    "def", "gdef", "edef", "xdef", "let", "global", "outer", "meaning", "Uchar", "Ucharcat",
    "unexpanded", "expanded", "escapechar", "newlinechar", "addtocontents", "addcontentsline",
    "tableofcontents", "listoffigures", "listoftables", "providecommand",
    # re-reading the rest of the file in another encoding (UTF-7 can spell a backslash)
    "XeTeXinputencoding", "XeTeXdefaultencoding", "XeTeXinputnormalization",
})  # fmt: skip
# Packages the adapter templates load, on top of those hand-written LaTeX may load.
# (and the worker's own layout marks, compile/layout.py)
TEMPLATE_PACKAGES = frozenset(
    {"fontspec", "verbatim", "shortlist-marks", "zref-savepos", "zref-abspage"}
)
ALLOWED_PACKAGES = PACKAGES | TEMPLATE_PACKAGES
_LOADERS = frozenset({"usepackage", "RequirePackage"})


@dataclass(frozen=True)
class Violation:
    line: int  # 1-based
    what: str


def scan(tex: str) -> list[Violation]:
    """Every forbidden construct in `tex`, in order. Comments are scanned too: `\\url{a%}` and
    `\\verb|%|` make TeX read what follows the `%`."""
    found: list[Violation] = []
    for cs in control_sequences(tex):
        if isinstance(cs, int):
            found.append(Violation(cs, "^^ character code"))
        elif problem := _problem(tex, cs):
            found.append(Violation(cs.line, problem))
    return found


def _problem(tex: str, cs: ControlSequence) -> str | None:
    name = cs.name
    if name in FORBIDDEN:
        return "\\" + name
    if name == "@":  # `\@@input` and friends, once @ is a letter
        return "\\@"
    if name in ("begin", "end"):
        env = environment_name(tex, cs)
        if env is None or env.rstrip("*") in FORBIDDEN or env in ("special", "filecontents*"):
            return f"\\{name} with that environment"
    if name in _LOADERS:
        packages = package_names(tex, cs)
        if packages is None or not set(packages) <= ALLOWED_PACKAGES:
            return f"\\{name} of that package"
    return None
