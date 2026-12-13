import { useEffect, useState, type ReactNode } from "react";
import { api, type CardInfo, type CardValue } from "../api/http";
import { UNITS, noteOk, numberOk, withUnit } from "./answers";
import { Badge, Button, Card, ErrorNote, Page, Skeleton } from "./ui";

type Choice = "yes" | "no" | "other";

/** One question at a time. Skip and Skip all are always there: a skipped card means "don't claim". */
export function Cards({ runId, children }: { runId: string; children?: ReactNode }) {
  const [cards, setCards] = useState<CardInfo[] | null>(null);
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState<{ card_id: string; value: CardValue }[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    api.getCards(runId).then(
      (r) => {
        setCards(r.cards);
      },
      (caught: unknown) => {
        setError(caught instanceof Error ? caught : new Error(String(caught)));
      },
    );
  }, [runId]);

  const send = async (all: { card_id: string; value: CardValue }[]) => {
    setSending(true);
    try {
      await api.answerCards(runId, all);
    } catch (caught) {
      setError(caught instanceof Error ? caught : new Error(String(caught)));
      setSending(false);
    }
  };

  if (cards === null) {
    return (
      <Page step={3} title="A few questions">
        <ErrorNote error={error} />
        {error === null && <Skeleton />}
      </Page>
    );
  }
  const card = cards[index];
  if (card === undefined) return null;

  const answer = (value: CardValue) => {
    const next = [...answers, { card_id: card.id, value }];
    setAnswers(next);
    if (index + 1 >= cards.length) void send(next);
    else setIndex(index + 1);
  };
  const skipAll = () => {
    const rest = cards.slice(index).map((c) => ({ card_id: c.id, value: null }));
    void send([...answers, ...rest]);
  };

  return (
    <Page
      step={3}
      title="A few questions"
      lead="Answer only what is true. Your answers are what we may add beyond your resume."
    >
      <ErrorNote error={error} />
      <div className="mb-3 flex items-center gap-3">
        <p className="text-sm font-semibold">
          Question {index + 1} of {cards.length}
        </p>
        <div aria-hidden="true" className="flex flex-1 gap-1">
          {cards.map((c, i) => (
            <span
              key={c.id}
              className={`h-2.5 flex-1 rounded-full border-2 border-ink ${i <= index ? "bg-sun" : "bg-paper"}`}
            />
          ))}
        </div>
      </div>
      <Card>
        <CardForm key={card.id} card={card} disabled={sending} onAnswer={answer} />
        <div className="mt-6 flex flex-wrap items-center gap-2 border-t-2 border-line pt-3">
          <Button
            tone="ghost"
            size="sm"
            disabled={sending}
            title="Skip this question: we won't claim it"
            onClick={() => {
              answer(null);
            }}
          >
            Skip
          </Button>
          <Button
            tone="ghost"
            size="sm"
            disabled={sending}
            title="Skip every remaining question"
            onClick={skipAll}
          >
            Skip all
          </Button>
          <p className="min-w-48 flex-1 text-xs text-muted">
            If you skip, we won&apos;t claim it. It shows up in your gap note instead.
          </p>
        </div>
      </Card>
      {children}
    </Page>
  );
}

function CardForm({
  card,
  disabled,
  onAnswer,
}: {
  card: CardInfo;
  disabled: boolean;
  onAnswer: (value: CardValue) => void;
}) {
  const [choice, setChoice] = useState<Choice | null>(null);
  const [text, setText] = useState("");
  const [number, setNumber] = useState("");
  const [unit, setUnit] = useState<string>(card.unit ?? "");
  const other = (
    <Button
      tone="plain"
      disabled={disabled}
      onClick={() => {
        setChoice(choice === "other" ? null : "other");
      }}
    >
      Something else
    </Button>
  );
  const note = choice === "other" && (
    <div className="mt-3">
      <label className="mb-1 block text-sm font-semibold" htmlFor="note">
        {card.type === "number"
          ? "Tell us in your own words, e.g. 'about 12 teams' or '~40% faster'"
          : "Tell us in your own words (it can only go in your skills list)"}
      </label>
      <textarea
        id="note"
        maxLength={300}
        className="field mb-2 block h-24 w-full text-sm"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
        }}
      />
      <Button
        disabled={disabled || !noteOk(text)}
        onClick={() => {
          onAnswer(text.trim());
        }}
      >
        Use this answer
      </Button>
    </div>
  );
  return (
    <section>
      <h2 className="mb-2 text-xl leading-snug font-bold">{card.question}</h2>
      {card.context != null && card.context !== "" && (
        <blockquote className="mb-2 border-l-4 border-sun pl-3 text-sm italic">
          {card.context}
        </blockquote>
      )}
      <p className="mb-1 text-sm text-muted">{card.why}</p>
      {card.hint != null && card.hint !== "" && <p className="text-xs text-muted">{card.hint}</p>}
      {card.type === "yes_no" && (
        <div className="mt-4">
          <div className="flex flex-wrap gap-2">
            <Button
              tone="plain"
              disabled={disabled}
              onClick={() => {
                onAnswer(true);
              }}
            >
              Yes
            </Button>
            <Button
              tone="plain"
              disabled={disabled}
              onClick={() => {
                onAnswer(false);
              }}
            >
              No
            </Button>
            {other}
          </div>
          {note}
        </div>
      )}
      {card.type === "number" && (
        <div className="mt-4">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="number"
              inputMode="decimal"
              min="0"
              step="any"
              aria-label="Number"
              className="field w-32 text-sm"
              value={number}
              onChange={(e) => {
                setNumber(e.target.value);
              }}
            />
            <select
              aria-label="Unit"
              className="field text-sm"
              value={unit}
              onChange={(e) => {
                setUnit(e.target.value);
              }}
            >
              <option value="">unit…</option>
              {UNITS.map((u) => (
                <option key={u} value={u}>
                  {u}
                </option>
              ))}
            </select>
            <Button
              disabled={disabled || !numberOk(number) || unit === ""}
              onClick={() => {
                onAnswer(withUnit(number, unit)); // "40%", "12 teams": never a bare number
              }}
            >
              Save
            </Button>
            {other}
          </div>
          {number.trim() !== "" && !numberOk(number) && (
            <p className="mt-1 text-xs font-semibold text-danger">Use a number above zero.</p>
          )}
          {note}
        </div>
      )}
      {card.type === "keywords" && (
        <KeywordPicker card={card} disabled={disabled} onAnswer={onAnswer} />
      )}
      {card.type === "short_text" && (
        <div className="mt-4">
          <textarea
            aria-label="Your answer"
            maxLength={300}
            className="field mb-2 block h-24 w-full text-sm"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
            }}
          />
          <Button
            disabled={disabled || text.trim() === ""}
            onClick={() => {
              onAnswer(text.trim());
            }}
          >
            Save
          </Button>
        </div>
      )}
    </section>
  );
}

/**
 * The keyword picker (D-88): tick every term you have really used, in one go. Nothing is ticked
 * for you: an unticked term is never written.
 */
export function KeywordPicker({
  card,
  disabled,
  onAnswer,
}: {
  card: CardInfo;
  disabled: boolean;
  onAnswer: (value: CardValue) => void;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const options = card.options ?? [];
  const gain = options.filter((o) => picked.includes(o.term)).reduce((n, o) => n + o.gain, 0);
  return (
    <div className="mt-4">
      <p className="mb-2 text-sm font-semibold">
        Tick only what you have really used. Nothing is ticked for you.
      </p>
      <ul className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
        {options.map((o) => (
          <li key={o.term}>
            <label className="flex h-full cursor-pointer items-center gap-2 rounded-lg border-2 border-line px-2 py-1.5 text-sm hover:border-ink has-checked:border-ink has-checked:bg-sun-soft">
              <input
                type="checkbox"
                className="h-4 w-4"
                checked={picked.includes(o.term)}
                disabled={disabled}
                onChange={(e) => {
                  setPicked(
                    e.target.checked ? [...picked, o.term] : picked.filter((t) => t !== o.term),
                  );
                }}
              />
              <span className="flex-1 font-semibold">{o.term}</span>
              {o.priority === "must" ? (
                <Badge tone="accent">must-have</Badge>
              ) : (
                <span className="text-xs text-muted">nice to have</span>
              )}
              {o.gain > 0 && (
                <span className="text-xs text-muted" title="Points added to the ATS match">
                  +{o.gain}
                </span>
              )}
            </label>
          </li>
        ))}
      </ul>
      <Button
        disabled={disabled || picked.length === 0}
        onClick={() => {
          onAnswer(picked);
        }}
      >
        {picked.length === 0
          ? "Tick the ones you have"
          : `Add ${String(picked.length)} to my resume${gain > 0 ? ` (about +${String(gain)})` : ""}`}
      </Button>
      <p className="mt-2 text-xs text-muted">
        None of these? Press Skip. Points are each term on its own; together they can add a little
        less.
      </p>
    </div>
  );
}
