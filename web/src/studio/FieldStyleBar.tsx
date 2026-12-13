import type { MouseEvent } from "react";
import { toggleClass } from "../flow/styles";
import type { FieldStyle } from "../api/types.gen";
import { nextTri, withStyle } from "./fieldStyle";
import { PALETTE, SWATCH_COLORS } from "./runs";

const triLabel = (name: string, value: boolean | null | undefined) =>
  value === true ? `${name}: on` : value === false ? `${name}: off` : `${name}: as the template`;

/**
 * Style a whole field (a heading, a title, a contact): bold and italic cycle through the
 * template's look, on and off; underline, Subtitle and the colours toggle. Each press sends the
 * new style at once; the buttons keep the text box focused.
 */
export function FieldStyleBar({
  style,
  onStyle,
}: {
  style: FieldStyle | undefined;
  onStyle: (style: FieldStyle) => void;
}) {
  const keep = (e: MouseEvent) => {
    e.preventDefault();
  };
  const set = (patch: Partial<FieldStyle>) => {
    onStyle(withStyle(style, patch));
  };
  const tri = (key: "bold" | "italic", text: string, cls: string) => {
    const value = style?.[key];
    return (
      <button
        type="button"
        aria-label={triLabel(key === "bold" ? "Bold" : "Italic", value)}
        title={triLabel(key === "bold" ? "Bold" : "Italic", value)}
        className={`${toggleClass(value === true)} ${cls} ${value === false ? "line-through" : ""}`}
        onMouseDown={keep}
        onClick={() => {
          set({ [key]: nextTri(value) });
        }}
      >
        {text}
      </button>
    );
  };
  const subtitle = style?.color === "subtitle";
  return (
    <div
      role="toolbar"
      aria-label="Field formatting"
      className="mb-1 flex flex-wrap items-center gap-1"
    >
      {tri("bold", "B", "font-bold")}
      {tri("italic", "I", "italic")}
      <button
        type="button"
        aria-label="Underline"
        aria-pressed={style?.underline === true}
        className={`${toggleClass(style?.underline === true)} underline`}
        onMouseDown={keep}
        onClick={() => {
          set({ underline: style?.underline !== true });
        }}
      >
        U
      </button>
      <button
        type="button"
        aria-label="Subtitle"
        aria-pressed={subtitle}
        title="Subtitle: light gray"
        className={toggleClass(subtitle)}
        onMouseDown={keep}
        onClick={() => {
          set({ color: subtitle ? null : "subtitle" });
        }}
      >
        Subtitle
      </button>
      <span className="mx-1 h-4 w-0.5 bg-line" />
      <button
        type="button"
        aria-label="Default colour"
        aria-pressed={style?.color === undefined || style.color === null}
        title="Default colour"
        className={`h-5 w-5 rounded-full border-2 border-ink bg-white ${style?.color === undefined || style.color === null ? "ring-2 ring-sea ring-offset-1" : ""}`}
        onMouseDown={keep}
        onClick={() => {
          set({ color: null });
        }}
      />
      {SWATCH_COLORS.map((name) => (
        <button
          key={name}
          type="button"
          aria-label={`Colour ${name}`}
          aria-pressed={style?.color === name}
          title={name}
          className={`h-5 w-5 rounded-full ${style?.color === name ? "ring-2 ring-sea ring-offset-1" : ""}`}
          style={{ backgroundColor: PALETTE[name] }}
          onMouseDown={keep}
          onClick={() => {
            set({ color: name });
          }}
        />
      ))}
    </div>
  );
}
