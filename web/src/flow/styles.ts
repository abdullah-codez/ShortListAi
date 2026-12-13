/** Class names for the shared primitives, so a link or a file label can look like a button. */

export type ButtonTone = "primary" | "plain" | "ghost" | "danger";
export type ButtonSize = "md" | "sm";

const BUTTON_BASE =
  "inline-flex items-center justify-center gap-1.5 rounded-lg font-semibold text-ink " +
  "disabled:cursor-not-allowed disabled:opacity-45";
const BOXED =
  "border-2 border-ink shadow-hard-sm motion-safe:transition-transform " +
  "enabled:hover:-translate-px enabled:active:translate-0.5 enabled:active:shadow-none";
const TONES: Record<ButtonTone, string> = {
  primary: `${BOXED} bg-coral`,
  plain: `${BOXED} bg-paper enabled:hover:bg-sun-soft`,
  ghost: "border-2 border-transparent underline-offset-4 enabled:hover:underline",
  danger: `${BOXED} bg-coral-soft text-danger`,
};
const SIZES: Record<ButtonSize, string> = {
  md: "px-4 py-2 text-sm",
  sm: "px-2.5 py-1 text-xs",
};

export function buttonClass(tone: ButtonTone = "primary", size: ButtonSize = "md"): string {
  return `${BUTTON_BASE} ${TONES[tone]} ${SIZES[size]}`;
}

/** A small square button that holds only an icon (give it an `aria-label`). */
export const ICON_BUTTON =
  "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted " +
  "hover:bg-sun-soft hover:text-ink";

/** The dashed "add something" button used in the outline. */
export const ADD_BUTTON =
  "inline-flex items-center gap-1 rounded-lg border-2 border-dashed border-line px-2 py-0.5 " +
  "text-xs font-semibold text-ink hover:border-ink hover:bg-sun-soft";

/** A formatting toggle (bold, italic, ...); `on` is also announced with aria-pressed. */
export function toggleClass(on: boolean): string {
  return `h-7 min-w-7 rounded-lg border-2 px-1.5 text-xs disabled:opacity-40 ${
    on ? "border-ink bg-sun text-ink" : "border-transparent text-muted hover:bg-sun-soft"
  }`;
}
