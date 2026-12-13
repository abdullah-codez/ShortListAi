import { useEffect, useState } from "react";
import { api, type CardInfo, type CardValue } from "../api/http";
import { UNITS, noteOk, numberOk, withUnit } from "./answers";
import { Button, ErrorNote, Page } from "./ui";

type Choice = "yes" | "no" | "other";

/** One question at a time. Skip and Skip all are always there: a skipped card means "don't claim". */
export function Cards({ runId }: { runId: string }) {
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
      <Page title="A few questions">
        <ErrorNote error={error} />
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
    <Page title="A few questions">
      <ErrorNote error={error} />
      <p className="mb-2 text-xs text-slate-500">
        {index + 1} of {cards.length}
      </p>
      <CardForm key={card.id} card={card} disabled={sending} onAnswer={answer} />
      <div className="mt-6 flex gap-4 text-sm">
        <button
          className="underline"
          disabled={sending}
          onClick={() => {
            answer(null);
          }}
        >
          Skip
        </button>
        <button className="underline" disabled={sending} onClick={skipAll}>
          Skip all
        </button>
      </div>
      <p className="mt-2 text-xs text-slate-500">
        If you skip, we won't claim it. It shows up in your gap note instead.
      </p>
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
      <label className="mb-1 block text-sm" htmlFor="note">
        {card.type === "number"
          ? "Tell us in your own words, e.g. 'about 12 teams' or '~40% faster'"
          : "Tell us in your own words (it can only go in your skills list)"}
      </label>
      <textarea
        id="note"
        maxLength={300}
        className="mb-2 h-20 w-full rounded-md border border-slate-300 p-2 text-sm"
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
      <h2 className="mb-1 text-lg font-medium">{card.question}</h2>
      {card.context != null && card.context !== "" && (
        <blockquote className="mb-2 border-l-4 border-slate-300 pl-3 text-sm italic text-slate-700">
          {card.context}
        </blockquote>
      )}
      <p className="mb-1 text-sm text-slate-600">{card.why}</p>
      {card.hint != null && card.hint !== "" && (
        <p className="mb-4 text-xs text-slate-500">{card.hint}</p>
      )}
      {card.type === "yes_no" && (
        <div>
          <div className="flex gap-2">
            <Button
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
        <div>
          <div className="flex items-center gap-2">
            <input
              type="number"
              inputMode="decimal"
              min="0"
              step="any"
              aria-label="Number"
              className="w-32 rounded-md border border-slate-300 p-2 text-sm"
              value={number}
              onChange={(e) => {
                setNumber(e.target.value);
              }}
            />
            <select
              aria-label="Unit"
              className="rounded-md border border-slate-300 p-2 text-sm"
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
            <p className="mt-1 text-xs text-red-700">Use a number above zero.</p>
          )}
          {note}
        </div>
      )}
      {card.type === "keywords" && (
        <KeywordPicker card={card} disabled={disabled} onAnswer={onAnswer} />
      )}
      {card.type === "short_text" && (
        <div>
          <textarea
            aria-label="Your answer"
            maxLength={300}
            className="mb-2 h-20 w-full rounded-md border border-slate-300 p-2 text-sm"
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
    <div>
      <ul className="mb-3 grid grid-cols-1 gap-1 sm:grid-cols-2">
        {options.map((o) => (
          <li key={o.term}>
            <label className="flex items-center gap-2 rounded border border-slate-200 px-2 py-1 text-sm">
              <input
                type="checkbox"
                checked={picked.includes(o.term)}
                disabled={disabled}
                onChange={(e) => {
                  setPicked(
                    e.target.checked ? [...picked, o.term] : picked.filter((t) => t !== o.term),
                  );
                }}
              />
              <span className="flex-1">{o.term}</span>
              <span className="text-xs text-slate-500">
                {o.priority === "must" ? "must-have" : "nice"}
                {o.gain > 0 && ` · +${String(o.gain)}`}
              </span>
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
      <p className="mt-2 text-xs text-slate-500">
        None of these? Press Skip. Points are each term on its own; together they can add a little
        less.
      </p>
    </div>
  );
}
