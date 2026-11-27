# Writing rules

This is the rulebook for `rules/linter.py`, and the writing guidance embedded in the `tailor_*` prompts. It is condensed from v1's GUIDELINES.md (r/EngineeringResumes conventions).

**Scope.**

- On **AI-written text** (`origin="tailor"`), rules marked **E** are errors (the op fails verification) and **W** rules are warnings.
- On the **user's own text**, every rule is a *suggestion* shown in the studio. It is never auto-fixed.
- Rules never override the user's format: fonts, dates, section names and layout belong to them (`PRODUCT.md`).

## Document conventions win

The linter first detects the document's own conventions from the base version. AI-written text must match them.

| Convention | Detected from | Default if unclear |
| --- | --- | --- |
| Bullets end with a period | majority of user bullets | no period |
| Tense in the current role | verbs of bullets in an entry whose dates end in Present, Current or Now | past tense |
| Bold keywords inside bullets | `style.bullets.bold_keywords` | off |
| Number style ("2M" vs "2 million", "40%" vs "40 percent") | majority usage | digits + `%` |

## Bullet rules

| ID | Sev | Rule |
| --- | --- | --- |
| B1 | E | One sentence. It starts with a strong action verb in the document's tense |
| B2 | E | No personal pronouns (I, me, my, we, our, us) |
| B3 | E | No weak openers: Assisted, Aided, Helped, Worked on, Participated in, Collaborated with, Responsible for, Tasked with, Coded, Ran, Learned |
| B4 | E | No buzzword verbs: Utilized, Leveraged, Spearheaded, Revolutionized, Orchestrated, Synergized, Pioneered |
| B5 | E | No filler adverbs or self-praise: Successfully, Diligently, Innovatively, Expertly, Passionate, Disruptive, Seamlessly, Cutting-edge |
| B6 | E | Numbers as digits (8, 40%), unless the document's convention says otherwise |
| B7 | E | Terminal punctuation follows the document's convention |
| B8 | E | Canonical spellings (below) |
| B9 | W | At most 2 rendered lines. Measured from the layout map in `fit` |
| B10 | W | Last line of the bullet has more than 3 words (no orphans). Measured in `fit` |
| B11 | W | Includes a result or metric when a cited fact has one. Put the metric early |
| B12 | W | No internal acronyms that aren't in the JD or widely known |

**Strong verbs (examples, not an allow-list):** Analyzed, Architected, Automated, Built, Created, Cut, Debugged, Deployed, Designed, Developed, Implemented, Improved, Integrated, Launched, Migrated, Optimized, Reduced, Refactored, Scaled, Shipped, Streamlined.

## Writing guidance (for prompts, not linted)

- **Shape:** accomplished X, measured by Y, by doing Z (Google XYZ). If there's no metric in the facts, write X by doing Z. **Never invent Y**, and never add `[X%]` placeholders. Metrics come only from facts or card answers.
- **Engineering depth over tool listing.** "Designed X in SolidWorks and validated it with FEA, cutting material cost 18%", not "Designed parts in SolidWorks".
- **Mirror the JD's exact term** when the claim map marks the requirement `met` with a direct or allowed-equivalent match.
- **Don't keyword-stuff.** A JD term appears at most twice on the page, counting the skills section.
- **Keep the user's voice.** Rewrite only what improves relevance, impact or clarity. An unchanged bullet is a valid outcome.

## Skills rows

| ID | Sev | Rule |
| --- | --- | --- |
| S1 | E | No soft skills (leadership, teamwork, communication, fast learner) |
| S2 | E | No self-ratings (Expert, Advanced, 5/5, stars) |
| S3 | E | No assumed baseline tools (Microsoft Office, Word, Excel unless the JD asks, VS Code, Windows) |
| S4 | E | Write Git, not GitHub or GitLab, in skills rows only. Never rewrite "GitHub Actions" or URLs (v1 bug F14) |
| S5 | E | Comma or the document's separator, with no duplicates (case-insensitive, after canonicalisation) |

## Canonical spellings (seed for `rules/canon.py`)

C, C++ (never C/C++) · JavaScript, TypeScript · HTML, CSS · React (not React.js) · Node.js · Go (not Golang) · Python · SQL · PostgreSQL · MySQL · MongoDB · Redis · Docker · Kubernetes · Git · Linux · Bash · AWS · GCP · Azure · pandas · NumPy · scikit-learn · PyTorch · TensorFlow · FastAPI · Django · Flask · LangChain · LangGraph · SolidWorks · AutoCAD · MATLAB · CATIA V5.

Matching uses symbol-aware word boundaries: `C++` and `C#` are matched literally, and "Go" doesn't match inside "Google" (v1 bugs F5 and F17). Matching has two directions (D-44). To decide whether a fact *supports* a skill, matching is strict. Single-letter skills (C, R) and skills that are also ordinary words (Go, Rust, Flask, Spring, …) count only as whole items in skills rows or tech lists, never in prose; otherwise the run asks a card. Other short terms need exact case in prose (IT, ML). To check what AI-written text *mentions*, matching is loose (case-insensitive, single letters everywhere, "C-based" mentions C), so an unsupported claim fails verification instead of slipping through. GitHub → Git (S4) is a display rule for skills rows, not part of a skill's identity: GitHub, GitLab and Git are different skills.
