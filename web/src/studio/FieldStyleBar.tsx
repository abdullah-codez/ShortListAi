import type { MouseEvent } from "react";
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
        className={`h-6 min-w-6 rounded px-1 text-xs ${cls} ${value === true ? "bg-indigo-100 text-indigo-800" : value === false ? "text-slate-400 line-through" : "text-slate-600 hover:bg-slate-100"}`}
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
        className={`h-6 min-w-6 rounded px-1 text-xs underline ${style?.underline === true ? "bg-indigo-100 text-indigo-800" : "text-slate-600 hover:bg-slate-100"}`}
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
        className={`h-6 rounded px-1 text-xs ${subtitle ? "bg-indigo-100 text-indigo-800" : "text-[#666666] hover:bg-slate-100"}`}
        onMouseDown={keep}
        onClick={() => {
          set({ color: subtitle ? null : "subtitle" });
        }}
      >
        Subtitle
      </button>
      <span className="mx-1 h-4 w-px bg-slate-200" />
      <button
        type="button"
        aria-label="Default colour"
        aria-pressed={style?.color === undefined || style.color === null}
        title="Default colour"
        className="h-4 w-4 rounded-full border border-slate-400 bg-white"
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
          className={`h-4 w-4 rounded-full ${style?.color === name ? "ring-2 ring-indigo-400" : ""}`}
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
