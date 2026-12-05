%% shortlist-generic.cls: ShortListAI's generic single-column resume class (M2-T2, D-63).
%% Every look decision comes from the StyleSpec through the macros the generated preamble sets
%% (\slsetbase, \slcell*, lengths); this file only holds the layout machinery. It is shipped to
%% every compile job next to shortlist-marks.sty. No file access, no shell escape.
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{shortlist-generic}[2026/12/04 ShortListAI generic resume class]
\LoadClass[10pt]{article}

\RequirePackage{xcolor}
\RequirePackage{titlesec}
\RequirePackage{enumitem}
\RequirePackage[hidelinks]{hyperref}
\RequirePackage{fontspec}
\RequirePackage{latexsym}
% A character the font can't show stops the compile instead of vanishing.
\tracinglostchars=3
\pagestyle{empty}
\raggedbottom
\raggedright
\setlength{\parindent}{0pt}
\setlength{\tabcolsep}{0pt}
\urlstyle{same}

% ---- sizes: the base size and its leading, in bp, both computed by the adapter.
\makeatletter
\newcommand{\slsetbase}[2]{%
  \renewcommand{\normalsize}{\@setfontsize\normalsize{#1bp}{#2bp}}%
  \let\small\normalsize
  \normalsize}
\newcommand{\slsetsize}[2]{\fontsize{#1bp}{#2bp}\selectfont}
\makeatother

% ---- lengths the preamble sets from the style
\newlength{\slitemsep}
\newlength{\slentrygap}
\newlength{\slbulletindent}
\newlength{\slbulletgap}
\setlength{\slbulletgap}{8bp}
\newcommand{\slbulletsize}{}
\newcommand{\slbulletlabel}{\textbullet}

% ---- entry cells: row a, b, c; left (L) and right (R). The preamble redefines the ones it styles.
\newcommand{\slcellaL}{}\newcommand{\slcellaR}{}
\newcommand{\slcellbL}{}\newcommand{\slcellbR}{}
\newcommand{\slcellcL}{}\newcommand{\slcellcR}{}

\newcommand{\slrow}[4]{{#1#3}\hfill{#2#4}}

\newcommand{\resumeSubHeadingListStart}{\begin{itemize}[leftmargin=0pt, label={}, itemsep=0pt, parsep=0pt, topsep=0pt, partopsep=0pt]}
\newcommand{\resumeSubHeadingListEnd}{\end{itemize}}

\newcommand{\resumeSubheading}[4]{%
  \item[]\vspace{\slentrygap}%
  \noindent\slrow{\slcellaL}{\slcellaR}{#1}{#2}\\
  \noindent\slrow{\slcellbL}{\slcellbR}{#3}{#4}\par}
\newcommand{\resumeSubSubheading}[2]{%
  \item[]\noindent\slrow{\slcellcL}{\slcellcR}{#1}{#2}\par}
% One heading row of an entry whose other rows are empty: #1 is the row (a, b or c) whose cell
% styles apply. The first row printed (Head) takes the entry gap.
\newcommand{\resumeEntryHead}[3]{%
  \item[]\vspace{\slentrygap}%
  \noindent\slrow{\csname slcell#1L\endcsname}{\csname slcell#1R\endcsname}{#2}{#3}\par}
\newcommand{\resumeEntryRow}[3]{%
  \item[]\noindent\slrow{\csname slcell#1L\endcsname}{\csname slcell#1R\endcsname}{#2}{#3}\par}
\newcommand{\resumeProjectHeading}[2]{%
  \item[]\vspace{\slentrygap}%
  \noindent\slrow{\slcellaL}{\slcellaR}{#1}{#2}\par}

% \par inside the group: TeX takes \baselineskip when the paragraph ends, so a smaller bullet size
% must still be in force then.
\newcommand{\resumeItem}[1]{\item{\slbulletsize #1\par}}
\newcommand{\resumeItemListStart}{%
  \begin{itemize}[leftmargin=\dimexpr\slbulletindent+\slbulletgap\relax,
    labelindent=\slbulletindent, labelwidth=\slbulletgap, labelsep=0pt, align=left,
    label=\slbulletlabel, itemsep=\slitemsep, parsep=0pt, topsep=1pt, partopsep=0pt]}
\newcommand{\resumeItemListEnd}{\end{itemize}}
% Numbered bullets (an entry or section with list=number): the item list with arabic labels.
\newcommand{\resumeNumListStart}{%
  \begin{enumerate}[leftmargin=\dimexpr\slbulletindent+\slbulletgap+6bp\relax,
    labelindent=\slbulletindent, labelwidth=\dimexpr\slbulletgap+6bp\relax, labelsep=0pt,
    align=left, label=\arabic*., itemsep=\slitemsep, parsep=0pt, topsep=1pt, partopsep=0pt]}
\newcommand{\resumeNumListEnd}{\end{enumerate}}
