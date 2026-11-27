"""Hand-written LaTeX allow-list (D-55) and the worker's whole-document scan (D-54)."""

import pytest
from pydantic import ValidationError

from shortlist.compile.scan import scan
from shortlist.docmodel.models import Node, StyleSpec
from shortlist.docmodel.rawtex import raw_latex_problem
from tests import jakes_sample

# Every route the M1-T4 review found or listed around the old deny-list.
BYPASSES = [
    r"\makeatletter\@@input{../secret.txt}",
    r"\ExplSyntaxOn \file_input:n {../secret.txt}",
    r"\ExplSyntaxOn \use:c {input} {x}",
    r"\begin{input}{../secret.txt}\endgroup",
    r"\begin{special}{pdf:fstream @x (../s)}\end{special}",
    r"\UseName{input}{x}",
    r"\makeatletter\@makeother\%",
    r"\ExplSyntaxOn \iow_open:Nn \g_p_iow {../pwned.txt}",
    r"\VerbatimInput{../secret.txt}",
    r"\CatchFileDef\x{../secret.txt}{}\x",
    r"\font\x=[../secret.txt]",
    r"\includepdf{../x.pdf}",
    r"\newcommand{\x}{\begin}\x{input}{y}",
    r"\newcommand{\x}[1]{\begin{#1}}\x{input}",
    "x ^^5cinput{y}",
    # from the re-review: a % that \url/\href/\verb read as a character, \providecommand on
    # an existing command, and an encoding switch
    r"\url{a%}\input{../secret.txt}",
    r"\href{a%}{b}\input{../secret.txt}",
    r"\providecommand{\verb}{}\verb|%|\input{../secret.txt}",
    r"\providecommand{\input}{}\input{../secret.txt}",
    r"\renewcommand{\XeTeXinputencoding}{}",
    "\\XeTeXinputencoding UTF-7\n+AFw-input{../secret.txt}",
    # third re-review: renewing a definer, and building a backslash from characters
    r"\newcommand{\xx}{a}\renewcommand{\newcommand}[2]{}\newcommand{\edef}{}"
    r"\edef\mm{\meaning\xx}",
    r"\edef\cmd{\Uchar92 input{../s.txt}}\addtocontents{toc}{\cmd}\tableofcontents",
    r"\section{x\Uchar125\Uchar125\Uchar92 input{../s}\Uchar123\Uchar123}",
    # fifth re-review: a non-ASCII letter extends the name to TeX, not to the tokenizer
    "\\newcommand\\XeTeXpdfpagecounté{}\\newcommand\\numberé{}"
    'pages=\\number\\XeTeXpdfpagecount "../x.pdf" end',
    "\\newcommand\\inputé{}\\input{../secret.txt}",
    # fourth re-review: ^^ after a control symbol, and non-letters that end a name in TeX
    r"\^^69nput{../secret.txt}",
    r"\^^5c",
    r"\^^^^0069nput{../secret.txt}",
    "\\ExplSyntaxOn² \\file_input:n {../s.txt} \\ExplSyntaxOff²",
    "\\input²/../secret.txt ",
]
# Harmless to TeX on their own, so only the allow-list (the real gate) has to refuse them: they
# would switch it off or let a real command pass as the user's own.
RAW_ONLY = [
    r"\renewcommand{\renewcommand}[2]{}",
    r"\renewcommand{\newcommand}[2]{}",
    r"\renewcommand{\begin}{}",
    r"\renewcommand{\textbf}[1]{#1}",
    r"\newcommand{\textbf}{}",
]
REFUSED = r"allowed|needs|can only|already exists|non-ASCII letter"
PREAMBLE_BYPASSES = [
    r"\usepackage{catchfile}",
    r"\usepackage{fancyvrb}",
    r"\usepackage{embedfile}",
    r"\usepackage{attachfile}",
    r"\usepackage{pdfpages}",
    r"\usepackage{csvsimple}",
    r"\usepackage{etoolbox}",
    r"\usepackage{xcolor,catchfile}",
    r"\newcommand{\x}[1]{\usepackage{#1}}",
    r"\usepackage[../x]{babel}",
]


@pytest.mark.parametrize("src", BYPASSES + RAW_ONLY)
def test_raw_nodes_refuse_every_known_bypass(src: str) -> None:
    assert raw_latex_problem(src) is not None
    with pytest.raises(ValidationError, match=REFUSED):
        Node.model_validate({"id": "x", "kind": "raw", "latex": src})


@pytest.mark.parametrize("src", BYPASSES + PREAMBLE_BYPASSES)
def test_raw_preamble_refuses_every_known_bypass(src: str) -> None:
    style = jakes_sample.style_data()
    style["raw_preamble"] = src
    with pytest.raises(ValidationError):
        StyleSpec.model_validate(style)


@pytest.mark.parametrize(
    "src",
    [
        r"\item\small{Hand-written \LaTeX, 50\% faster}",
        r"\vspace{-2pt}\textbf{Awards} \hfill 2021 \\[2pt]",
        r"\begin{itemize}[leftmargin=*]\item one\end{itemize}",
        r"\begin{tabular*}{0.97\textwidth}{l@{\extracolsep{\fill}}r} a & b \\ \end{tabular*}",
        r"\href{https://x.com/a\_b}{\underline{x.com}} \faGithub",
        r"\newcommand{\award}[1]{\textit{#1}}\award{Dean's list}",
        r"\resumeSubheading{A}{B}{C}{D}",
        r"$\sim$ 3 \textendash{} 4",
    ],
)
def test_ordinary_formatting_is_allowed(src: str) -> None:
    assert raw_latex_problem(src) is None


@pytest.mark.parametrize(
    "src",
    [
        r"\usepackage[shortlabels]{enumitem}",
        r"\usepackage{xcolor,hyperref}",
        r"\definecolor{accent}{RGB}{0,51,102}",
        r"\titleformat{\section}{\large\bfseries}{}{0em}{}[\titlerule]",
        r"\setlength{\parskip}{0pt}",
        r"\renewcommand{\arraystretch}{1.2}",
    ],
)
def test_ordinary_preamble_is_allowed(src: str) -> None:
    assert raw_latex_problem(src, preamble=True) is None


def test_comments_are_refused() -> None:
    assert "comments" in (raw_latex_problem("ok % note") or "")
    assert raw_latex_problem(r"50\% faster") is None


def test_newcommand_names_are_usable_and_renewcommand_needs_an_allowed_name() -> None:
    assert raw_latex_problem(r"\newcommand{\award}{x}\renewcommand{\award}{y}\award") is None
    assert raw_latex_problem(r"\renewcommand{\arraystretch}{1.2}") is None
    assert raw_latex_problem(r"\renewcommand{\verb}{}") is not None
    assert raw_latex_problem(r"\providecommand{\award}{x}") is not None


def test_one_letter_user_commands_work() -> None:
    assert raw_latex_problem(r"\newcommand{\x}{y}\x") is None


def test_preamble_commands_stay_out_of_the_body() -> None:
    assert raw_latex_problem(r"\usepackage{xcolor}") is not None


def test_problems_name_the_line() -> None:
    assert raw_latex_problem("ok\n\\textbf{a}\n\\input{x}") == (
        r"line 3: \input isn't allowed in hand-written LaTeX"
    )


@pytest.mark.parametrize("src", BYPASSES)
def test_the_worker_scan_also_refuses_every_bypass(src: str) -> None:
    assert scan(src) != []


@pytest.mark.parametrize("src", PREAMBLE_BYPASSES[:-1])
def test_the_worker_scan_refuses_unlisted_packages(src: str) -> None:
    assert scan(src) != []


def test_a_line_break_then_the_word_input_is_not_input() -> None:
    assert scan(r"first line\\input data") == []


def test_names_are_read_as_ascii_letters_the_safe_way() -> None:
    # XeTeX would read \inputé as one (undefined) name; reading it as \input over-refuses, which
    # is the safe mistake. \input² really is \input followed by ², and must be caught.
    assert [v.what for v in scan("\\inputé{x}")] == ["\\input"]
    assert [v.what for v in scan("\\input²x")] == ["\\input"]
