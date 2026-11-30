// Factual no-flags presentation of an Engine v2 V2Report (ADR 0017 decision 3).
import type { V2Band, V2MissingField, V2Report, V2Step } from "../api";

function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return String(value);
  if (value !== 0 && Math.abs(value) < 0.001) return value.toExponential(3);
  return String(Number(value.toFixed(4)));
}

function withUnit(text: string, unit?: string): string {
  return unit && unit !== "1" ? `${text} ${unit}` : text;
}

function formatBand(band: V2Band, unit?: string): string {
  const suffix = unit && unit !== "1" ? ` ${unit}` : "";
  let range = "";
  if (band.lo != null && band.hi != null) {
    range = `${formatNumber(band.lo)}–${formatNumber(band.hi)}${suffix}`;
  } else if (band.lo != null) {
    range = `>= ${formatNumber(band.lo)}${suffix}`;
  } else if (band.hi != null) {
    range = `<= ${formatNumber(band.hi)}${suffix}`;
  }
  const nominal = band.nominal != null ? `nominal ${formatNumber(band.nominal)}${suffix}` : "";
  if (range && nominal) return `${range} (${nominal})`;
  return range || nominal || "not modelled";
}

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
): [string, string][] {
  const rows: [string, string][] = [];
  for (const [key, value] of Object.entries(numbers)) {
    rows.push([humanizeKey(key), withUnit(formatNumber(value), units[key])]);
  }
  for (const [key, band] of Object.entries(bands)) {
    rows.push([humanizeKey(key), formatBand(band, units[key])]);
  }
  return rows;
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

function StepsDetails({ steps, summary }: { steps: V2Step[]; summary: string }) {
  if (steps.length === 0) return null;
  return (
    <details className="working">
      <summary>
        {summary} ({steps.length} {steps.length === 1 ? "step" : "steps"})
      </summary>
      <ol>
        {steps.map((s, i) => (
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
    </details>
  );
}

/** Neutral, no-flags rendering of a v2 statics and heat report (ADR 0017 decision 3). */
export function V2ReportView({ report }: { report: V2Report }) {
  const { statics, heat } = report;
  const missing = collectMissing(report);

  const staticsRows: [string, string][] = statics
    ? [
        ["Kind", statics.kind],
        ...Object.entries(statics.stands).map(
          ([state, value]): [string, string] => [`${humanizeKey(state)} state`, standingText(value)],
        ),
        ["All states", standingText(statics.all_stand)],
        ...metricRows(statics.numbers, statics.bands, statics.units),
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
        ...metricRows(heat.numbers, heat.bands, heat.units),
      ]
    : [];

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
            <StepsDetails steps={heat.steps} summary="Heat provenance" />
          </>
        ) : (
          <p className="muted">Not modelled.</p>
        )}
      </section>

      <section>
        <h3>Missing or unmodelled inputs</h3>
        {missing.length === 0 ? (
          <p className="muted">None.</p>
        ) : (
          <ul className="v2-missing">
            {missing.map((item, i) => (
              <li key={`${item.path}-${i}`}>
                <code>{item.path}</code> — {item.reason}
              </li>
            ))}
          </ul>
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
