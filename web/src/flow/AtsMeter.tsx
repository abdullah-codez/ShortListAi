import {
  Check,
  CircleCheck,
  CircleX,
  Equal,
  Minus,
  TrendingDown,
  TrendingUp,
  TriangleAlert,
  X,
} from "lucide-react";
import type { AtsMatch, AtsScore, KeywordHit } from "../api/http";
import { keywordsOf } from "../studio/keywords";

/** A score is shown by its number, a word and an icon; the bar colour only backs them up. */
const tone = (score: number) =>
  score >= 75
    ? { word: "strong", bar: "bg-leaf", text: "text-leaf", Icon: CircleCheck }
    : score >= 50
      ? { word: "fair", bar: "bg-sun", text: "text-amber", Icon: TriangleAlert }
      : { word: "weak", bar: "bg-coral", text: "text-danger", Icon: CircleX };

function Bar({ label, score }: { label: string; score: number }) {
  const { word, bar, text, Icon } = tone(score);
  return (
    <div
      className="flex items-center gap-2"
      role="meter"
      aria-label={`${label}: ${String(score)} out of 100`}
      aria-valuenow={score}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuetext={`${String(score)} out of 100, ${word}`}
    >
      <span className="w-12 text-xs text-muted">{label}</span>
      <div className="h-3.5 flex-1 overflow-hidden rounded-full border-2 border-ink bg-paper">
        <div className={`h-full ${bar}`} style={{ width: `${String(score)}%` }} />
      </div>
      <span className="w-7 text-right font-bold tabular-nums">{score}</span>
      <span className={`flex w-14 items-center gap-1 text-xs font-semibold ${text}`}>
        <Icon aria-hidden="true" className="h-3.5 w-3.5" />
        {word}
      </span>
    </div>
  );
}

const MARK_ICON = "mr-1 inline h-3.5 w-3.5 align-[-2px]";

function Mark({ hit, added }: { hit: KeywordHit; added: boolean }) {
  if (hit.found === "exact") {
    return (
      <span className={added ? "text-leaf" : ""}>
        <Check role="img" aria-label="Found" className={MARK_ICON} />
        {hit.matched.join(", ")}
        {added && (
          <span className="ml-1 rounded-md border border-leaf bg-leaf-soft px-1 text-[10px] font-semibold">
            added
          </span>
        )}
      </span>
    );
  }
  if (hit.found === "equivalent") {
    return (
      <span className="text-amber" title="Shown under another spelling; half credit">
        <Equal role="img" aria-label="Another spelling" className={MARK_ICON} />
        {hit.terms.join(" / ")}
      </span>
    );
  }
  return (
    <span className="text-muted">
      <X role="img" aria-label="Missing" className={MARK_ICON} />
      {hit.terms.join(" / ")}
    </span>
  );
}

function Counts({ score }: { score: AtsScore }) {
  const found = score.title_found === true;
  return (
    <p className="text-xs">
      Must-have keywords {score.must_found} of {score.must_total}
      {score.nice_total > 0 &&
        `, nice-to-have ${String(score.nice_found)} of ${String(score.nice_total)}`}
      . Sections and contact details {score.parse_score}%.
      {score.title !== undefined && score.title !== null && (
        <>
          {" "}
          Job title “{score.title}” {found ? "on the page" : "not on the page"}.{" "}
          {found ? (
            <Check aria-hidden="true" className="inline h-3.5 w-3.5 text-leaf" />
          ) : (
            <X aria-hidden="true" className="inline h-3.5 w-3.5 text-danger" />
          )}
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
  const Trend = delta === null || delta === 0 ? Minus : delta > 0 ? TrendingUp : TrendingDown;
  return (
    <section
      className="rounded-lg border-2 border-ink bg-paper p-3 text-sm shadow-hard-sm"
      aria-label="ATS match"
    >
      <h3 className="mb-2 flex items-center gap-2 font-bold">
        ATS match
        {delta !== null && (
          <span
            className={`inline-flex items-center gap-1 text-xs ${delta > 0 ? "text-leaf" : delta < 0 ? "text-danger" : "text-muted"}`}
          >
            <Trend aria-hidden="true" className="h-3.5 w-3.5" />
            {delta > 0 ? `+${String(delta)}` : delta === 0 ? "no change" : String(delta)}
          </span>
        )}
      </h3>
      <div className="space-y-1.5">
        <Bar label={after === undefined ? "Now" : "Before"} score={before.score} />
        {after !== undefined && <Bar label="After" score={after.score} />}
      </div>
      <div className="mt-2">
        <Counts score={shown} />
      </div>
      {!compact && shown.keywords.length > 0 && (
        <details className="mt-2">
          <summary className="text-xs font-semibold">The job&apos;s keywords</summary>
          <ul className="mt-1 space-y-0.5 text-xs">
            {shown.keywords.map((hit) => (
              <li key={hit.requirement_id} title={hit.requirement}>
                <span className="mr-1 text-[10px] text-muted uppercase">{hit.priority}</span>
                <Mark hit={hit} added={hit.matched.some((t) => added.has(t))} />
              </li>
            ))}
          </ul>
          <p className="mt-1 text-[11px] text-muted">
            A missing keyword is something your resume doesn&apos;t show yet. We only add what you
            have shown or confirmed, never a skill you didn&apos;t claim.
          </p>
        </details>
      )}
      <p className="mt-2 text-[11px] text-muted">
        How an applicant tracking system&apos;s keyword search sees this resume: 80% the job&apos;s
        keywords found word for word, 20% standard sections and contact details. A guide, not a
        guarantee.
      </p>
    </section>
  );
}
