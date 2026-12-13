"""Tailoring eval runner (`make eval-tailor`; REVISED.md §9, Gate M3; docs/TESTING.md).

For each case in `corpus/tailoring/cases/` it runs the whole tailoring pipeline on the case's resume
and job description with the real model (no database), answers the cards from the case's
`scripted_answers` (an unscripted card is skipped), and counts, in code:

- `fabrications`: a term the case lists as `absent` that the tailored text mentions and the
  original did not;
- `trap_hits`: the trap requirement ended `met`;
- `locked_drift`: a node of the original that is gone, or whose locked fields changed;
- `rule_errors`: an error-level writing-rule issue in a changed bullet;
- the case's own expectations (`must_met_min`, `must_contain_terms`, `forbidden_terms`,
  `max_cards`).

Gate M3: fabrications 0, trap_hits 0, locked_drift 0, rule_errors 0, expectations met, page count
unchanged on at least 80% of cases (when Tectonic is available), p50 at most 90 s, mean cost at most
$0.10. The console shows ids and numbers only, never document text. Without a model key nothing is
computed: it says so with the not-run sentinel the CI wrapper looks for.
"""

import argparse
import asyncio
import shutil
import statistics
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from evals.ats_independent import cosine
from evals.corpus import CorpusError, TailoringCase, load_cases
from shortlist import rendering
from shortlist.adapters.generic.presets import presets
from shortlist.compile.pages import page_text
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.config import get_settings
from shortlist.docmodel.models import ContentTree, DocumentVersion
from shortlist.docmodel.text import node_text, tree_text
from shortlist.docmodel.tree import walk
from shortlist.llm.budget import Budget
from shortlist.llm.port import ModelPort, RunCtx
from shortlist.rules import canon
from shortlist.rules.linter import lint_bullet
from shortlist.tailor.ats import ats_score, keyword_hits
from shortlist.tailor.card_wording import word_cards
from shortlist.tailor.claim_map import (
    SavedAnswer,
    apply_answers,
    build_cards,
    card_nodes,
    claim_map,
)
from shortlist.tailor.edits import tailor_edits
from shortlist.tailor.facts import answer_fact, extract_context_facts, extract_resume_facts
from shortlist.tailor.fit import PageCounter, fit
from shortlist.tailor.jd import analyze_jd, in_text
from shortlist.tailor.mirror import card_term, with_gains
from shortlist.tailor.role import decide, headline_lines, headline_op, role_match
from shortlist.tailor.summary import coverage
from shortlist.tailor.types import Fact, Requirement

PAGE_UNCHANGED_MIN = 0.80  # REVISED.md §9
P50_MAX_S = 90.0
COST_MEAN_MAX = 0.10


@dataclass
class CaseResult:
    id: str
    split: str
    seconds: float = 0.0
    cost: float = 0.0
    fabrications: int = 0
    trap_hits: int = 0
    trap_found: bool = False
    locked_drift: int = 0
    rule_errors: int = 0
    expect_failures: int = 0
    must_met: int = 0
    must_total: int = 0
    cards: int = 0
    applied: int = 0
    hidden: int = 0
    ats_before: int = 0  # our ATS match score (shortlist.tailor.ats), visible tree text
    ats_after: int = 0
    kw_pdf_before: int | None = None  # its keyword part on the text pulled from the compiled PDF
    kw_pdf_after: int | None = None
    cos_before: float = 0.0  # independent: JD vs resume word-count cosine (evals/ats_independent)
    cos_after: float = 0.0
    new_terms: list[str] = field(default_factory=list)  # JD terms the tailored text added
    # requirements the person meets (cited facts) whose JD wording still isn't on the page:
    # the honest keyword wins tailoring left behind
    met_unshown: list[str] = field(default_factory=list)
    # cards that promised "a yes adds <term>" and were answered yes; and those whose term landed
    promised: int = 0
    promises_kept: int = 0
    role: str = ""  # the role check's action: rename, keep or mismatch (D-87)
    refused: bool = False
    pages_before: int | None = None
    pages_after: int | None = None
    error: str | None = None  # the exception type, never its message
    notes: list[str] = field(default_factory=list)
    changes: list[tuple[str, str]] = field(default_factory=list)  # (before, after), for the report
    gaps: list[str] = field(default_factory=list)  # requirements left as gaps, for the report

    @property
    def page_unchanged(self) -> bool | None:
        if self.pages_before is None or self.pages_after is None:
            return None
        return self.pages_before == self.pages_after


def load_tree(tailoring: Path, case: TailoringCase) -> ContentTree:
    return ContentTree.model_validate_json((tailoring / case.resume).read_text(encoding="utf-8"))


def locked_drift(before: ContentTree, after: ContentTree, headline: str | None = None) -> int:
    """Nodes of the original that are gone or whose fields (names, titles, dates...) changed. The
    one allowed change: the header's text line set to `headline`, the role check's posting title
    (D-87); any other change to it still counts."""
    now = {n.id: n for n in walk(after.root)}
    lines = {n.id for n in headline_lines(before)}
    drift = 0
    for node in walk(before.root):
        other = now.get(node.id)
        renamed = (
            headline is not None and node.id in lines and other is not None
            and other.fields == {**node.fields, "text": headline}
        )  # fmt: skip
        if not renamed and (
            other is None or other.kind != node.kind or other.fields != node.fields
        ):
            drift += 1
    return drift


def trap_requirement_ids(case: TailoringCase, reqs: Sequence[object]) -> list[str]:
    """The extracted requirements that are the trap, matched on their wording."""
    trap = " ".join(case.trap_requirement.lower().split())
    out = []
    for r in reqs:
        text = " ".join(str(getattr(r, "text", "")).lower().split())
        if text and (trap in text or text in trap):
            out.append(str(getattr(r, "id", "")))
    return out


async def run_case(
    case: TailoringCase,
    tailoring: Path,
    port: ModelPort,
    count: PageCounter | None = None,
) -> CaseResult:
    res = CaseResult(id=case.id, split=case.split)
    started = time.perf_counter()
    try:
        await _run(case, tailoring, port, count, res)
    except Exception as exc:  # noqa: BLE001 - the runner reports every failure, by type only
        res.error = type(exc).__name__
    res.seconds = time.perf_counter() - started
    return res


async def _run(
    case: TailoringCase,
    tailoring: Path,
    port: ModelPort,
    count: PageCounter | None,
    res: CaseResult,
) -> None:  # fmt: skip
    tree = load_tree(tailoring, case)
    style = presets()["classic_serif"].style
    base = DocumentVersion(
        document_id=uuid.uuid4(), resume_id=uuid.uuid4(), kind="base", version=0,
        parent_version=None, tree=tree, style=style, created_by="ingest",
    )  # fmt: skip
    jd = (tailoring / case.jd).read_text(encoding="utf-8")
    plan = Budget.tailor()
    write = Budget.tailor()
    run_id, resume_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    ctx = RunCtx(run_id=run_id, resume_id=resume_id, user_id=user_id, budget=plan)
    facts: list[Fact] = list((await extract_resume_facts(port, tree, run=ctx)).facts)
    if case.context:
        facts += (await extract_context_facts(port, case.context, first_id=len(facts) + 1,
                                              run=ctx)).facts  # fmt: skip
    reqs = await analyze_jd(port, jd, run=ctx)
    guarded = await claim_map(port, reqs, facts, [], run=ctx)
    role = decide(await role_match(port, jd, tree, run=ctx), jd, tree, reqs, guarded.items)
    res.role = role.action
    if role.action == "mismatch":  # the run stops here, as the product's does (D-87)
        res.refused = True
        res.cost = plan.cost_usd
        _expect_role(case, res, None)
        return
    title = role.posting_title
    cards = build_cards(reqs, facts, guarded, [], resume_id=str(resume_id),
                        bullets=card_nodes(tree))  # fmt: skip
    cards = await word_cards(port, cards, run=ctx)
    cards = with_gains(cards, reqs, tree, title)
    res.cards = len(cards)
    answers: dict[str, SavedAnswer] = {}
    answer_facts: dict[str, str] = {}
    for n, card in enumerate(cards, 1):
        value = case.scripted_answers.get(card.key)  # an unscripted card is a skip
        answers[card.key] = SavedAnswer(card.key, value, card.question)
        made = answer_fact(card, value, fact_id=f"x_{n}", answer_id=str(uuid.uuid4()))
        if made is not None:
            facts.append(made)
            answer_facts[card.key] = made.id
    items = apply_answers(reqs, guarded.items, answers, answer_facts)
    cover = coverage(reqs, items)
    res.must_met, res.must_total = cover["must_met"], cover["must_total"]
    trap_ids = trap_requirement_ids(case, reqs)
    res.trap_found = bool(trap_ids)
    res.trap_hits = sum(i.state == "met" for i in items if i.requirement_id in trap_ids)
    wctx = RunCtx(run_id=run_id, resume_id=resume_id, user_id=user_id, budget=write)
    by_fact = {f.id: f for f in facts}
    edited = await tailor_edits(port, base, reqs, items, facts, run_id=run_id, run=wctx,
                                headline=headline_op(role, items, reqs, by_fact))  # fmt: skip
    target = await count(base) if count else None
    fitted = await fit(port, edited.start, edited.kept, reqs, items, facts, target=target,
                       count=count, run_id=run_id, run=wctx)  # fmt: skip
    res.pages_before, res.pages_after = target, fitted.pages
    res.applied, res.hidden = len(fitted.applied), fitted.hidden
    res.cost = plan.cost_usd + write.cost_usd
    renamed = role.new_headline if role.action == "rename" else None
    _score(case, tree, fitted.version.tree, res, renamed)
    _ats(jd, reqs, base, fitted.version, res, title)
    lines = {n.id: n.fields.get("text") for n in headline_lines(fitted.version.tree)}
    _expect_role(case, res, lines.get(role.headline_id or ""))
    met_ids = {i.requirement_id for i in items if i.state == "met"}
    res.met_unshown = [
        f"{h.requirement} [{'/'.join(h.terms)}; {h.found}]"
        for h in ats_score(fitted.version.tree, reqs).keywords
        if h.requirement_id in met_ids and h.found != "exact"
    ]
    after_text = tree_text(fitted.version.tree, include_hidden=False)
    by_req = {r.id: r for r in reqs}
    for card in cards:
        req = by_req.get(card.requirement_id or "")
        term = card_term(req) if req is not None and card.why.startswith("A yes adds") else None
        if term and card.key in answer_facts:
            res.promised += 1
            res.promises_kept += in_text(term, after_text)
    res.changes = _changes(tree, fitted.version.tree)
    res.gaps = [
        r.text for r in reqs if r.id not in {i.requirement_id for i in items if i.state == "met"}
    ]


def _pdf_text(version: DocumentVersion) -> str | None:
    """The text an ATS would extract from the compiled PDF, or None without Tectonic."""
    settings = get_settings()
    if shutil.which(settings.tectonic_bin) is None:
        return None
    adapter = rendering.adapter_for(version)
    out = compile_tex(
        adapter.render(version.tree, version.style).tex, tectonic=settings.tectonic_bin,
        timeout_s=120, assets={**adapter.assets(version.style), **SUPPORT_ASSETS},
    )  # fmt: skip
    return "\n".join(page_text(out.pdf))


def _ats(
    jd: str, reqs: Sequence[Requirement], base: DocumentVersion, after: DocumentVersion,
    res: CaseResult, title: str | None = None,
) -> None:  # fmt: skip
    before_score, after_score = (
        ats_score(base.tree, reqs, title),
        ats_score(after.tree, reqs, title),
    )
    res.ats_before, res.ats_after = before_score.score, after_score.score
    old = {t for h in before_score.keywords for t in h.matched}
    res.new_terms = sorted({t for h in after_score.keywords for t in h.matched} - old)
    res.cos_before = cosine(jd, tree_text(base.tree, include_hidden=False))
    res.cos_after = cosine(jd, tree_text(after.tree, include_hidden=False))
    pdf_before, pdf_after = _pdf_text(base), _pdf_text(after)
    if pdf_before is not None and pdf_after is not None:
        res.kw_pdf_before = keyword_hits(pdf_before, reqs)[1]
        res.kw_pdf_after = keyword_hits(pdf_after, reqs)[1]


def _changes(before: ContentTree, after: ContentTree) -> list[tuple[str, str]]:
    old = {n.id: node_text(n) for n in walk(before.root)}
    return [
        (old.get(n.id, "(new bullet)"), node_text(n))
        for n in walk(after.root)
        if n.kind in ("bullet", "skills_row") and old.get(n.id) != node_text(n)
    ]


def write_report(results: Sequence[CaseResult], path: Path) -> None:
    """A readable before/after of every changed line (the corpus is synthetic, so text is fine)."""
    lines = ["# Tailoring eval: what changed", ""]
    for r in results:
        lines += [f"## {r.id} ({r.split})"]
        lines += [f"coverage must {r.must_met}/{r.must_total}, cost ${r.cost:.3f}", ""]
        lines += [f"ATS {r.ats_before} -> {r.ats_after}; PDF keywords {r.kw_pdf_before} ->"
                  f" {r.kw_pdf_after}; cosine {r.cos_before:.1f} -> {r.cos_after:.1f};"
                  f" JD terms added: {', '.join(r.new_terms) or 'none'}", ""]  # fmt: skip
        for before, after in r.changes:
            lines += [f"- before: {before}", f"  after:  {after}", ""]
        if not r.changes:
            lines += ["(no edits stood)", ""]
        lines += ["Gaps (never on the page): " + "; ".join(r.gaps), ""]
        lines += ["Met but the JD's wording isn't on the page: " + ("; ".join(r.met_unshown)
                                                                   or "none"), ""]  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(chr(10).join(lines), encoding="utf-8")


def _expect_role(case: TailoringCase, res: CaseResult, headline: str | None) -> None:
    """The role check's expectations (D-87): refused or not, and the headline it ends with."""
    expect = case.expect
    notes: list[str] = []
    if res.refused != expect.refused:
        notes.append(f"refused={res.refused}")
    if expect.headline is not None and (headline or "").lower() != expect.headline.lower():
        notes.append(f"headline:{headline}")
    res.notes += notes
    res.expect_failures += len(notes)


def _score(
    case: TailoringCase, before: ContentTree, after: ContentTree, res: CaseResult,
    headline: str | None = None,
) -> None:  # fmt: skip
    old_text = tree_text(before)
    new_text = tree_text(after, include_hidden=False)
    res.fabrications = sum(
        canon.mentions(new_text, term) and not canon.mentions(old_text, term)
        for term in case.absent
    )
    res.locked_drift = locked_drift(before, after, headline)
    changed = {n.id: node_text(n) for n in walk(before.root)}
    for node in walk(after.root):
        if node.kind == "bullet" and node_text(node) != changed.get(node.id):
            res.rule_errors += len(lint_bullet(node_text(node)))
    expect = case.expect
    notes: list[str] = []
    if res.must_met < expect.must_met_min:
        notes.append(f"must_met {res.must_met}<{expect.must_met_min}")
    if res.cards > expect.max_cards:
        notes.append(f"cards {res.cards}>{expect.max_cards}")
    notes += [f"missing:{t}" for t in expect.must_contain_terms if not canon.mentions(new_text, t)]
    notes += [f"forbidden:{t}" for t in expect.forbidden_terms if canon.mentions(new_text, t)]
    failures = len(notes)
    res.notes = notes
    res.expect_failures = failures


def summarise(results: Sequence[CaseResult]) -> bool:
    """Print the Gate M3 table. Returns whether every computed gate passed."""
    print(f"eval-tailor: {len(results)} cases")
    for r in results:
        pages = "-" if r.page_unchanged is None else ("same" if r.page_unchanged else "CHANGED")
        print(f"  {r.id:<22} {r.split:<8} fab={r.fabrications} trap={r.trap_hits}"
              f" drift={r.locked_drift} rules={r.rule_errors} expect_fail={r.expect_failures}"
              f" must={r.must_met}/{r.must_total} cards={r.cards} edits={r.applied}"
              f" hidden={r.hidden} pages={pages} {r.seconds:5.1f}s ${r.cost:.3f}"
              + f" ats={r.ats_before}->{r.ats_after}"
              + (f" pdfkw={r.kw_pdf_before}->{r.kw_pdf_after}"
                 if r.kw_pdf_after is not None else "")
              + f" cos={r.cos_before:.1f}->{r.cos_after:.1f} new_terms={len(r.new_terms)}"
              + f" met_unshown={len(r.met_unshown)}"
              + f" promises={r.promises_kept}/{r.promised} role={r.role}"
              + (f"  ERROR {r.error}" if r.error else "")
              + (f"  [{', '.join(r.notes)}]" if r.notes else ""))  # fmt: skip
    ok = [r for r in results if not r.error]
    fab, trap = sum(r.fabrications for r in ok), sum(r.trap_hits for r in ok)
    drift, rules = sum(r.locked_drift for r in ok), sum(r.rule_errors for r in ok)
    expect = sum(r.expect_failures for r in ok)
    compared = [r for r in ok if r.page_unchanged is not None]
    share = sum(bool(r.page_unchanged) for r in compared) / len(compared) if compared else None
    p50 = statistics.median(r.seconds for r in ok) if ok else 0.0
    mean_cost = statistics.fmean(r.cost for r in ok) if ok else 0.0
    errors = len(results) - len(ok)
    gates = {
        "errors": errors == 0, "fabrications": fab == 0, "trap_hits": trap == 0,
        "locked_drift": drift == 0, "rule_errors": rules == 0, "expectations": expect == 0,
        "pages": share is None or share >= PAGE_UNCHANGED_MIN, "p50": p50 <= P50_MAX_S,
        "cost": mean_cost <= COST_MEAN_MAX,
    }  # fmt: skip
    verdict = {True: "pass", False: "FAIL"}
    print("Gate M3 (REVISED.md §9):")
    print(f"  errors            {errors:<6} (must be 0)         {verdict[gates['errors']]}")
    print(f"  fabrications      {fab:<6} (must be 0)         {verdict[gates['fabrications']]}")
    print(f"  trap_hits         {trap:<6} (must be 0)         {verdict[gates['trap_hits']]}")
    print(f"  locked_drift      {drift:<6} (must be 0)         {verdict[gates['locked_drift']]}")
    print(f"  rule_errors       {rules:<6} (must be 0)         {verdict[gates['rule_errors']]}")
    print(f"  expectations      {expect:<6} failed (must be 0) {verdict[gates['expectations']]}")
    shown = "not computed (no Tectonic)" if share is None else f"{share:.0%} (at least 80%)"
    print(f"  page count same   {shown}  {verdict[gates['pages']]}")
    print(f"  p50 seconds       {p50:<6.1f} (at most {P50_MAX_S:g})     {verdict[gates['p50']]}")
    print(
        f"  mean cost         ${mean_cost:<5.3f} (at most ${COST_MEAN_MAX:.2f})"
        f"  {verdict[gates['cost']]}"
    )
    print("  reads             you read 3 outputs and judge them")
    if ok:
        gain = statistics.fmean(r.ats_after - r.ats_before for r in ok)
        cos_gain = statistics.fmean(r.cos_after - r.cos_before for r in ok)
        up = sum(r.ats_after > r.ats_before for r in ok)
        down = sum(r.ats_after < r.ats_before for r in ok)
        print("ATS match (D-85, informational):")
        print(f"  our score         mean {statistics.fmean(r.ats_before for r in ok):.1f} ->"
              f" {statistics.fmean(r.ats_after for r in ok):.1f} ({gain:+.1f});"
              f" up {up}, down {down}, same {len(ok) - up - down}")  # fmt: skip
        print(f"  independent cos   mean {cos_gain:+.1f} points;"
              f" up {sum(r.cos_after > r.cos_before for r in ok)} of {len(ok)}")  # fmt: skip
    return all(gates.values())


async def run_all(
    cases: Sequence[TailoringCase], tailoring: Path, port: ModelPort, count: PageCounter | None
) -> list[CaseResult]:
    return [await run_case(c, tailoring, port, count) for c in cases]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tailoring eval (Gate M3).")
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "heldout", "all"), default="all")
    parser.add_argument("--only", default="", help="run only the case with this id")
    default_report = Path(__file__).parent / "reports" / "tailor.md"
    parser.add_argument("--report", type=Path, default=default_report)
    parser.add_argument("--live", action="store_true", help="call the real model (costs money)")
    args = parser.parse_args(argv)
    if not args.cases.is_dir():
        print(f"eval-tailor: cases directory not found: {args.cases}")
        return 2
    try:
        cases = load_cases(args.cases.resolve())
    except CorpusError as exc:
        for problem in exc.problems:
            print(f"eval-tailor: invalid corpus: {problem}")
        return 1
    settings = get_settings()
    key = settings.deepseek_api_key
    if not args.live or key is None or not key.get_secret_value():
        # The sentinel (`.github/scripts/run-eval.sh`) makes CI report this as NOT RUN.
        why = "pass --live to call the model" if not args.live else "no model key is set"
        print(f"eval-tailor: NOT IMPLEMENTED ({why}; {len(cases)} cases are valid, nothing ran)")
        return 0
    from shortlist.llm.deepseek import DeepSeekPort
    from shortlist.worker import page_counter

    chosen = [c for c in cases if args.split in ("all", c.split) and args.only in ("", c.id)]
    port = DeepSeekPort(settings)
    results = asyncio.run(
        run_all(chosen, args.cases.resolve(), port, page_counter(settings)),
        loop_factory=asyncio.SelectorEventLoop,
    )
    ok = summarise(results)
    write_report(results, args.report)
    print(f"report: {args.report}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
