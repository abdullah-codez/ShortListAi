/** Card answer checks, as the API applies them (API.md → Tailor runs). */

/** The largest number answer the API takes (API.md → Tailor runs). */
const METRIC_MAX = 1_000_000_000;

/** A number answer the API takes: finite, above zero, not absurd. */
export function numberOk(raw: string): boolean {
  if (raw.trim() === "") return false;
  const n = Number(raw);
  return Number.isFinite(n) && n > 0 && n <= METRIC_MAX;
}

/** A "something else" note the API takes: not empty, and not a negative number. */
export function noteOk(raw: string): boolean {
  const note = raw.trim();
  return note !== "" && note.length <= 300 && !/^[-−]\s*\d/.test(note);
}

/** Units a number answer can have (backend `CARD_UNITS`). A bare number is never sent. */
export const UNITS = ["%", "x", "$", "users", "people", "teams", "hours", "days"] as const;

/** A number and its unit as the user's own words: "40%", "3x", "$500", "12 teams". */
export function withUnit(raw: string, unit: string): string {
  const n = String(Number(raw));
  if (unit === "$") return "$" + n;
  if (unit === "%" || unit === "x") return n + unit;
  return n + " " + unit;
}
