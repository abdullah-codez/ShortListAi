import { useEffect, useState } from "react";
import { api, type CardInfo, type CardValue } from "../api/http";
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
  return (
    <section>
      <h2 className="mb-1 text-lg font-medium">{card.question}</h2>
      <p className="mb-4 text-sm text-slate-600">{card.why}</p>
      {card.type === "yes_no" && (
        <div className="space-y-3">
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
            <Button
              tone="plain"
              disabled={disabled}
              onClick={() => {
                setChoice(choice === "other" ? null : "other");
              }}
            >
              Something else
            </Button>
          </div>
          {choice === "other" && (
            <div>
              <label className="mb-1 block text-sm" htmlFor="note">
                Tell us in your own words (it can only go in your skills list)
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
                disabled={disabled || text.trim() === ""}
                onClick={() => {
                  onAnswer(text.trim());
                }}
              >
                Use this answer
              </Button>
            </div>
          )}
        </div>
      )}
      {card.type === "number" && (
        <div className="flex items-center gap-2">
          <input
            type="number"
            aria-label="Number"
            className="w-32 rounded-md border border-slate-300 p-2 text-sm"
            value={number}
            onChange={(e) => {
              setNumber(e.target.value);
            }}
          />
          {card.unit !== null && <span className="text-sm text-slate-600">{card.unit}</span>}
          <Button
            disabled={disabled || number.trim() === "" || !Number.isFinite(Number(number))}
            onClick={() => {
              onAnswer(Number(number));
            }}
          >
            Save
          </Button>
        </div>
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
