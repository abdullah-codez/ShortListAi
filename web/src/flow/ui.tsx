import { AlertTriangle, Check, CircleAlert, FileText, Info, LogOut } from "lucide-react";
import {
  useRef,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { ApiError } from "../api/client";
import { getToken, setToken } from "../api/http";
import { buttonClass, type ButtonSize, type ButtonTone } from "./styles";

export function Button({
  tone = "primary",
  size = "md",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: ButtonTone; size?: ButtonSize }) {
  return (
    <button
      type="button"
      {...props}
      className={`${buttonClass(tone, size)} ${props.className ?? ""}`}
    />
  );
}

export function Card({ className = "", ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      {...props}
      className={`rounded-lg border-2 border-ink bg-paper p-4 shadow-hard ${className}`}
    />
  );
}

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";
const BADGES: Record<BadgeTone, string> = {
  neutral: "bg-paper text-ink",
  accent: "bg-sun text-ink",
  success: "bg-leaf-soft text-leaf",
  warning: "bg-sun-soft text-amber",
  danger: "bg-coral-soft text-danger",
};

/** A small label. Its words (and icon) carry the meaning; the colour only backs them up. */
export function Badge({
  tone = "neutral",
  icon,
  children,
}: {
  tone?: BadgeTone;
  icon?: ReactNode;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-lg border-2 border-ink px-2 py-0.5 text-xs font-semibold ${BADGES[tone]}`}
    >
      {icon}
      {children}
    </span>
  );
}

/** A marker stroke behind a few words of a headline. */
export function Marker({ children }: { children: ReactNode }) {
  return <span className="box-decoration-clone bg-sun px-1">{children}</span>;
}

export type NoticeTone = "info" | "warning" | "danger";
const NOTICES: Record<NoticeTone, string> = {
  info: "bg-sea-soft",
  warning: "bg-sun-soft",
  danger: "bg-coral-soft",
};

export function Notice({
  tone = "info",
  className = "",
  children,
  ...props
}: HTMLAttributes<HTMLDivElement> & { tone?: NoticeTone }) {
  const Icon = tone === "info" ? Info : tone === "warning" ? AlertTriangle : CircleAlert;
  return (
    <div
      {...props}
      className={`flex items-start gap-2 rounded-lg border-2 border-ink p-3 text-sm ${NOTICES[tone]} ${className}`}
    >
      <Icon aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border-2 border-dashed border-line bg-paper p-6 text-center">
      <FileText aria-hidden="true" className="mx-auto mb-2 h-6 w-6 text-muted" />
      <p className="font-semibold">{title}</p>
      <p className="text-sm text-muted">{children}</p>
    </div>
  );
}

/** Placeholder blocks while something loads. */
export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div aria-hidden="true" className="space-y-2 motion-safe:animate-pulse">
      {Array.from({ length: lines }, (_, i) => (
        <div
          key={i}
          className="h-4 rounded-lg bg-line"
          style={{ width: `${String(90 - i * 12)}%` }}
        />
      ))}
    </div>
  );
}

const STEPS = ["Upload", "Check replica", "Job description", "Questions", "Studio"] as const;
export type Step = 0 | 1 | 2 | 3 | 4;

/** Where the user is in the flow. It only shows progress; it doesn't navigate. */
export function Stepper({ current }: { current: Step }) {
  return (
    <ol aria-label="Progress" className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs">
      {STEPS.map((label, i) => {
        const done = i < current;
        const here = i === current;
        return (
          <li
            key={label}
            aria-current={here ? "step" : undefined}
            className="flex items-center gap-1.5"
          >
            {i > 0 && <span aria-hidden="true" className="h-0.5 w-3 bg-ink xl:w-6" />}
            <span
              aria-hidden="true"
              className={`flex h-6 w-6 items-center justify-center rounded-full border-2 border-ink font-bold ${
                here ? "bg-sun shadow-hard-sm" : done ? "bg-ink text-cream" : "bg-paper"
              }`}
            >
              {done ? <Check className="h-3.5 w-3.5" /> : i + 1}
            </span>
            {/* Narrow screens name only the current step; the others stay readable aloud. */}
            <span className={here ? "font-bold" : "text-muted max-lg:sr-only"}>
              {label}
              {done && <span className="sr-only"> (done)</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** A tab strip: arrow keys, Home and End move between tabs. */
export function Tabs<T extends string>({
  label,
  tabs,
  current,
  onSelect,
}: {
  label: string;
  tabs: readonly { id: T; label: string; icon?: ReactNode }[];
  current: T;
  onSelect: (id: T) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  const onKeyDown = (e: KeyboardEvent) => {
    const at = tabs.findIndex((t) => t.id === current);
    const moves: Record<string, number> = {
      ArrowRight: (at + 1) % tabs.length,
      ArrowLeft: (at - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    const to = moves[e.key];
    const next = to === undefined ? undefined : tabs[to];
    if (to === undefined || next === undefined) return;
    e.preventDefault();
    onSelect(next.id);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[to]?.focus();
  };
  return (
    <div
      ref={list}
      role="tablist"
      aria-label={label}
      className="flex gap-1 rounded-lg border-2 border-ink bg-paper p-1"
      onKeyDown={onKeyDown}
    >
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={current === t.id}
          tabIndex={current === t.id ? 0 : -1}
          className={`flex flex-1 items-center justify-center gap-1.5 rounded-md border-2 px-2 py-1 text-sm font-semibold ${
            current === t.id ? "border-ink bg-sun" : "border-transparent hover:bg-sun-soft"
          }`}
          onClick={() => {
            onSelect(t.id);
          }}
        >
          {t.icon}
          {t.label}
        </button>
      ))}
    </div>
  );
}

/** The same header on every screen: home, where you are in the flow, and sign out. */
export function AppHeader({ step }: { step?: Step }) {
  const signedIn = getToken() !== null;
  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b-2 border-ink bg-paper px-4 py-2">
      <a href="#/" className="text-lg font-extrabold tracking-tight">
        ShortList<span className="ml-0.5 rounded-md border-2 border-ink bg-sun px-1">AI</span>
      </a>
      {signedIn && (
        <nav aria-label="Main">
          <a href="#/" className="text-sm font-semibold underline-offset-4 hover:underline">
            Your resumes
          </a>
        </nav>
      )}
      <div className="order-last w-full md:order-none md:flex md:w-auto md:flex-1 md:justify-center">
        {step !== undefined && <Stepper current={step} />}
      </div>
      {signedIn && (
        <button
          type="button"
          className={`${buttonClass("ghost", "sm")} ml-auto md:ml-0`}
          onClick={() => {
            setToken(null);
            window.location.reload();
          }}
        >
          <LogOut aria-hidden="true" className="h-3.5 w-3.5" />
          Sign out
        </button>
      )}
    </header>
  );
}

export function Page({
  title,
  step,
  lead,
  wide = false,
  children,
}: {
  title: ReactNode;
  step?: Step;
  lead?: ReactNode;
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="min-h-[100dvh]">
      <AppHeader {...(step === undefined ? {} : { step })} />
      <main className={`mx-auto px-4 py-8 sm:px-6 ${wide ? "max-w-5xl" : "max-w-2xl"}`}>
        <h1 className="mb-2 text-3xl leading-tight font-extrabold tracking-tight">{title}</h1>
        {lead !== undefined && <p className="mb-6 max-w-[65ch] text-muted">{lead}</p>}
        {children}
      </main>
    </div>
  );
}

/** What went wrong, in words. A quota error says so; every other error shows the server's message. */
export function ErrorNote({ error }: { error: Error | null }) {
  if (error === null) return null;
  const text =
    error instanceof ApiError && error.limitReached
      ? "You've used today's tailoring runs. Try again tomorrow."
      : error.message;
  return (
    <Notice role="alert" tone="danger" className="my-3">
      {text}
    </Notice>
  );
}
