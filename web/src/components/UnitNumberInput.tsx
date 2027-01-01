// Focus-safe unit-converting numeric input and inline `in | ft | m` unit switcher.
import { useEffect, useState } from "react";

import type { LengthUnit } from "../units";

function formatEditable(value: number, precision: number): string {
  if (!Number.isFinite(value)) return "";
  return String(Number(value.toFixed(precision)));
}

/**
 * Controlled numeric input that converts between SI storage values and display units without
 * caret jumping, rounding drift, or eating trailing decimals while focused.
 */
export function UnitNumberInput({
  id,
  ariaLabel,
  valueSI,
  onChangeSI,
  toDisplay,
  fromDisplay,
  min,
  max,
  step,
  precision = 2,
  allowNull = true,
  placeholder,
}: {
  id?: string;
  ariaLabel?: string;
  valueSI: number | null | undefined;
  onChangeSI: (nextSI: number | null) => void;
  toDisplay: (si: number) => number;
  fromDisplay: (display: number) => number;
  min?: string;
  max?: string;
  step?: string;
  precision?: number;
  allowNull?: boolean;
  placeholder?: string;
}) {
  const [focused, setFocused] = useState(false);
  const formatted =
    valueSI != null && Number.isFinite(valueSI) ? formatEditable(toDisplay(valueSI), precision) : "";
  const [draftText, setDraftText] = useState(formatted);

  useEffect(() => {
    if (!focused) {
      setDraftText(formatted);
    }
  }, [formatted, focused]);

  return (
    <input
      id={id}
      aria-label={ariaLabel}
      type="number"
      min={min}
      max={max}
      step={step}
      placeholder={placeholder}
      value={focused ? draftText : formatted}
      onFocus={() => {
        setFocused(true);
        setDraftText(formatted);
      }}
      onBlur={() => {
        setFocused(false);
        const trimmed = draftText.trim();
        if (trimmed === "") {
          if (allowNull) onChangeSI(null);
          return;
        }
        const parsed = Number(trimmed);
        if (Number.isFinite(parsed)) {
          const siVal = fromDisplay(parsed);
          if (Number.isFinite(siVal)) onChangeSI(siVal);
        }
      }}
      onChange={(e) => {
        const raw = e.target.value;
        setDraftText(raw);
        const trimmed = raw.trim();
        if (trimmed === "") {
          if (allowNull) onChangeSI(null);
          return;
        }
        const parsed = Number(trimmed);
        if (Number.isFinite(parsed)) {
          const siVal = fromDisplay(parsed);
          if (Number.isFinite(siVal)) onChangeSI(siVal);
        }
      }}
    />
  );
}

const LENGTH_OPTIONS: readonly [LengthUnit, string][] = [
  ["in", "in"],
  ["ft", "ft"],
  ["m", "m"],
];

/** Segmented inline `in | ft | m` unit switcher shared by Wizard, Form Editor, and Synthesizer. */
export function LengthUnitSwitcher({
  value,
  onChange,
}: {
  value: LengthUnit;
  onChange: (next: LengthUnit) => void;
}) {
  return (
    <div className="tabs" role="group" aria-label="Dimension units">
      {LENGTH_OPTIONS.map(([unit, label]) => {
        const active = value === unit;
        return (
          <button
            key={unit}
            type="button"
            className={`tab${active ? " active" : ""}`}
            aria-pressed={active}
            onClick={() => onChange(unit)}
          >
            {label}
          </button>
        );
      })}
    </div>
  );
}
