import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError } from "../api/client";

export function Button({
  tone = "primary",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: "primary" | "plain" }) {
  const base =
    "rounded-md px-3 py-1.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50";
  const look =
    tone === "primary"
      ? "bg-indigo-600 text-white hover:bg-indigo-500"
      : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50";
  return <button type="button" {...props} className={`${base} ${look} ${props.className ?? ""}`} />;
}

export function Page({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto max-w-3xl p-6">
      <h1 className="mb-4 text-xl font-semibold text-slate-900">{title}</h1>
      {children}
    </main>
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
    <p role="alert" className="my-3 rounded-md bg-red-50 p-3 text-sm text-red-800">
      {text}
    </p>
  );
}
