import type { AtsMatch, AtsScore, KeywordHit } from "../api/http";
import { keywordsOf } from "../studio/keywords";

const tone = (score: number) =>
  score >= 75 ? "bg-emerald-500" : score >= 50 ? "bg-amber-500" : "bg-red-500";

function Bar({ label, score }: { label: string; score: number }) {
  return (
    <div className="flex items-center gap-2" aria-label={`${label}: ${String(score)} out of 100`}>
      <span className="w-12 text-xs text-slate-500">{label}</span>
      <div className="h-2 flex-1 overflow-hidden rounded bg-slate-200">
        <div className={`h-full ${tone(score)}`} style={{ width: `${String(score)}%` }} />
      </div>
      <span className="w-8 text-right font-semibold tabular-nums">{score}</span>
    </div>
  );
}

function Mark({ hit, added }: { hit: KeywordHit; added: boolean }) {
  if (hit.found === "exact") {
    return (
      <span className={added ? "text-emerald-700" : "text-slate-700"}>
        ✓ {hit.matched.join(", ")}
        {added && <span className="ml-1 rounded bg-emerald-100 px-1 text-[10px]">added</span>}
      </span>
    );
  }
  if (hit.found === "equivalent") {
    return (
      <span className="text-amber-700" title="Shown under another spelling; half credit">
        ≈ {hit.terms.join(" / ")}
      </span>
    );
  }
  return <span className="text-slate-400">✗ {hit.terms.join(" / ")}</span>;
}

function Counts({ score }: { score: AtsScore }) {
  return (
    <p className="text-xs text-slate-600">
      Must-have keywords {score.must_found} of {score.must_total}
      {score.nice_total > 0 &&
        `, nice-to-have ${String(score.nice_found)} of ${String(score.nice_total)}`}
      . Sections and contact details {score.parse_score}%.
      {score.title !== undefined && score.title !== null && (
        <>
          {" "}
          Job title “{score.title}”{" "}
          {score.title_found === true ? "on the page ✓" : "not on the page ✗"}.
        </>
      )}
    </p>
  );
}

/**
 * The ATS match meter: the original's score while tailoring runs, then before → after. The score is
 * computed in code from the resume's text and the job's own wording (backend tailor/ats.py), never by
 * a model, so the same resume and job always give the same number.
 */
export function AtsMeter({ match, compact = false }: { match: AtsMatch; compact?: boolean }) {
  const { before, after } = match;
  const shown = after ?? before;
  const delta = after === undefined ? null : after.score - before.score;
  const added = new Set(
    keywordsOf(match)
      .filter((k) => k.added)
      .map((k) => k.term),
  );
  return (
    <section
      className="rounded-md border border-slate-200 bg-white p-3 text-sm"
      aria-label="ATS match"
    >
      <h3 className="mb-2 flex items-baseline gap-2 font-medium">
        ATS match
        {delta !== null && (
          <span
            className={`text-xs ${delta > 0 ? "text-emerald-700" : delta < 0 ? "text-red-700" : "text-slate-500"}`}
          >
            {delta > 0 ? `+${String(delta)}` : delta === 0 ? "no change" : String(delta)}
          </span>
        )}
      </h3>
      <div className="space-y-1">
        <Bar label={after === undefined ? "Now" : "Before"} score={before.score} />
        {after !== undefined && <Bar label="After" score={after.score} />}
      </div>
      <div className="mt-2">
        <Counts score={shown} />
      </div>
      {!compact && shown.keywords.length > 0 && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs">The job's keywords</summary>
          <ul className="mt-1 space-y-0.5 text-xs">
            {shown.keywords.map((hit) => (
              <li key={hit.requirement_id} title={hit.requirement}>
                <span className="mr-1 text-[10px] uppercase text-slate-400">{hit.priority}</span>
                <Mark hit={hit} added={hit.matched.some((t) => added.has(t))} />
              </li>
            ))}
          </ul>
          <p className="mt-1 text-[11px] text-slate-500">
            A missing keyword is something your resume doesn't show yet. We only add what you have
            shown or confirmed, never a skill you didn't claim.
          </p>
        </details>
      )}
      <p className="mt-2 text-[11px] text-slate-500">
        How an applicant tracking system&apos;s keyword search sees this resume: 80% the job&apos;s
        keywords found word for word, 20% standard sections and contact details. A guide, not a
        guarantee.
      </p>
    </section>
  );
}
