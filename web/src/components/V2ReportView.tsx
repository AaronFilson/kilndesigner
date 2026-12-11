// Factual no-flags presentation of an Engine v2 V2Report (ADR 0017 decision 3).
import { useState } from "react";

import type { V2Band, V2MissingField, V2Report, V2Step } from "../api";
import { formatBand, formatValue, type UnitSystem, useUnits } from "../units";

function standingText(value: boolean | null): string {
  if (value === true) return "stands";
  if (value === false) return "does not stand";
  return "not modelled";
}

function humanizeKey(key: string): string {
  const text = key.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function metricRows(
  numbers: Record<string, number>,
  bands: Record<string, V2Band>,
  units: Record<string, string>,
  system: UnitSystem,
): [string, string][] {
  const rows: [string, string][] = [];
  for (const [key, value] of Object.entries(numbers)) {
    rows.push([humanizeKey(key), formatValue(value, units[key], system)]);
  }
  for (const [key, band] of Object.entries(bands)) {
    rows.push([humanizeKey(key), formatBand(band, units[key], system)]);
  }
  return rows;
}

function energyBreakdownEntries(
  numbers: Record<string, number>,
  units: Record<string, string>,
): [string, number, string | undefined][] {
  const items: [string, number, string | undefined][] = [];
  for (const [key, value] of Object.entries(numbers)) {
    const unit = units[key];
    if (
      Number.isFinite(value) &&
      value >= 0 &&
      (unit === "J" || unit === "W" || /(?:energy|loss)/i.test(key))
    ) {
      items.push([key, value, unit]);
    }
  }
  if (items.length < 2) return [];
  const total = items.reduce((sum, [, v]) => sum + v, 0);
  return total > 0 ? items : [];
}

function collectMissing(report: V2Report): V2MissingField[] {
  const all = [
    ...report.missing,
    ...(report.statics?.missing ?? []),
    ...(report.heat?.missing ?? []),
  ];
  const seen = new Set<string>();
  const out: V2MissingField[] = [];
  for (const item of all) {
    const key = `${item.path}\0${item.reason}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

/** How many open values are listed before the rest fold away: a starter leaves a few, a kiln
 * transcribed from a book can leave hundreds. */
const MISSING_SHOWN = 6;

/** An open value as it is listed: its place in the design, when the reason does not say it. */
interface OpenValue {
  path: string | null;
  reason: string;
}

/**
 * The open values as sentences, each once. The engine's reason often starts by repeating the
 * path, and two paths (a wall, and that wall's first layer) can carry the same reason.
 */
function openValues(items: V2MissingField[]): OpenValue[] {
  const seen = new Set<string>();
  const out: OpenValue[] = [];
  for (const item of items) {
    const reason = item.reason === "missing from KilnSpec" ? "not given in the design" : item.reason;
    const path = reason.startsWith(item.path) ? null : item.path;
    const key = `${path ?? ""}\0${reason}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push({ path, reason });
    }
  }
  return out;
}

function MissingList({ items }: { items: OpenValue[] }) {
  return (
    <ul className="v2-missing">
      {items.map(({ path, reason }, i) => (
        <li key={i}>
          {path && (
            <>
              <code>{path}</code> —{" "}
            </>
          )}
          {reason}
        </li>
      ))}
    </ul>
  );
}

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="rows">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function stepMatches(step: V2Step, query: string): boolean {
  if (!query) return true;
  const q = query.toLowerCase();
  if (
    step.name.toLowerCase().includes(q) ||
    step.value.toLowerCase().includes(q) ||
    (step.formula?.toLowerCase().includes(q) ?? false) ||
    (step.reference?.toLowerCase().includes(q) ?? false) ||
    (step.note?.toLowerCase().includes(q) ?? false)
  ) {
    return true;
  }
  if (step.inputs) {
    return Object.entries(step.inputs).some(
      ([k, v]) => k.toLowerCase().includes(q) || v.toLowerCase().includes(q),
    );
  }
  return false;
}

function StepsDetails({ steps, summary }: { steps: V2Step[]; summary: string }) {
  const [filter, setFilter] = useState("");
  if (steps.length === 0) return null;
  const visible = steps.filter((s) => stepMatches(s, filter.trim()));
  return (
    <details className="working">
      <summary>
        {summary} ({steps.length} {steps.length === 1 ? "step" : "steps"})
      </summary>
      <div className="steps-filter">
        <input
          type="search"
          aria-label={`Filter ${summary}`}
          placeholder="Filter steps…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </div>
      {visible.length === 0 ? (
        <p className="muted">No matching steps.</p>
      ) : (
        <ol>
          {visible.map((s, i) => (
            <li key={i}>
              <strong>{s.name}</strong> = {s.value}
              {s.formula && <code>{s.formula}</code>}
              {s.inputs && Object.keys(s.inputs).length > 0 && (
                <span className="muted">
                  {" "}
                  (
                  {Object.entries(s.inputs)
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(", ")}
                  )
                </span>
              )}
              {s.reference && <cite>{s.reference}</cite>}
              {s.note && <span className="muted"> {s.note}</span>}
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}

/** Neutral, no-flags rendering of a v2 statics and heat report (ADR 0017 decision 3). */
export function V2ReportView({ report }: { report: V2Report }) {
  const { units } = useUnits();
  const { statics, heat } = report;
  const missing = openValues(collectMissing(report));

  const staticsRows: [string, string][] = statics
    ? [
        ["Kind", statics.kind],
        ...Object.entries(statics.stands).map(
          ([state, value]): [string, string] => [`${humanizeKey(state)} state`, standingText(value)],
        ),
        ["All states", standingText(statics.all_stand)],
        ...metricRows(statics.numbers, statics.bands, statics.units, units),
      ]
    : [];

  const heatRows: [string, string][] = heat
    ? [
        ["Kind", heat.kind],
        [
          "Status",
          heat.completed === true
            ? "complete"
            : heat.completed === false
              ? "incomplete"
              : "partial / unmodelled",
        ],
        ...(heat.message ? ([["Summary", heat.message]] as [string, string][]) : []),
        ...metricRows(heat.numbers, heat.bands, heat.units, units),
      ]
    : [];

  const energyItems = heat ? energyBreakdownEntries(heat.numbers, heat.units) : [];
  const energyTotal = energyItems.reduce((sum, [, v]) => sum + v, 0);

  return (
    <div className="report v2-report">
      <section>
        <h3>{report.name}</h3>
        <Rows
          rows={[
            ["ID", report.id],
            ["Mode", report.mode],
          ]}
        />
      </section>

      <section>
        <h3>Statics</h3>
        {statics ? (
          <>
            <Rows rows={staticsRows} />
            <StepsDetails steps={statics.steps} summary="Statics provenance" />
          </>
        ) : (
          <p className="muted">Not modelled.</p>
        )}
      </section>

      <section>
        <h3>Heat</h3>
        {heat ? (
          <>
            <Rows rows={heatRows} />
            {energyItems.length > 0 && (
              <div className="energy-breakdown">
                <h4>Energy breakdown</h4>
                <ul className="energy-bars">
                  {energyItems.map(([key, val, unit]) => {
                    const pct = (val / energyTotal) * 100;
                    return (
                      <li key={key}>
                        <div className="energy-bar-head">
                          <span>{humanizeKey(key)}</span>
                          <span>
                            {formatValue(val, unit, units)} ({pct.toFixed(0)}%)
                          </span>
                        </div>
                        <div className="energy-bar-track">
                          <div className="energy-bar-fill" style={{ width: `${pct.toFixed(1)}%` }} />
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            <StepsDetails steps={heat.steps} summary="Heat provenance" />
          </>
        ) : (
          <p className="muted">Not modelled.</p>
        )}
      </section>

      <section>
        <h3>Missing or unmodelled inputs</h3>
        {missing.length === 0 ? (
          <p className="muted">None: the design gives everything this analysis asks for.</p>
        ) : (
          <>
            <p className="guide-note">
              {missing.length === 1
                ? "One value is left open in this design, so the part of the analysis that needs it is skipped."
                : `${missing.length} values are left open in this design, so the parts of the analysis that need them are skipped.`}{" "}
              Give them on the Visual Form or in the YAML and save, and those parts are worked out.
            </p>
            <MissingList items={missing.slice(0, MISSING_SHOWN)} />
            {missing.length > MISSING_SHOWN && (
              <details className="v2-missing-details">
                <summary>Show the other {missing.length - MISSING_SHOWN}</summary>
                <MissingList items={missing.slice(MISSING_SHOWN)} />
              </details>
            )}
          </>
        )}
      </section>

      {report.steps.length > 0 && (
        <section>
          <h3>Provenance</h3>
          <StepsDetails steps={report.steps} summary="All steps" />
        </section>
      )}
    </div>
  );
}
