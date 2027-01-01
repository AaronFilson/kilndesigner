// Interactive ADR 0013 evaluable check sheets plus Foundation Slab, Door Header, and Hybrid Firing cards.
import { useMemo, useState } from "react";

import type { V2CheckSheet, V2EngineeringResponse } from "../api";
import {
  evaluateCheckSheet,
  toSiValue,
  type CheckSheetResult,
  type SheetCell,
  type SheetData,
  type Status,
} from "../sheet";
import { formatLengthM, formatNumber, formatValue, useUnits } from "../units";

const STATUS_LABEL: Record<Status, string> = {
  pass: "Pass",
  warning: "Warning",
  error: "Error",
};

const SPALLING_LABEL: Record<V2EngineeringResponse["foundation"]["spalling_risk"], string> = {
  none: "None",
  caution: "Caution",
  high: "High",
  not_applicable: "N/A",
};

function mergeUniqueSheets(
  primary: readonly V2CheckSheet[] = [],
  secondary: readonly V2CheckSheet[] = [],
): V2CheckSheet[] {
  const seen = new Set<string>();
  const out: V2CheckSheet[] = [];
  for (const sheet of [...primary, ...secondary]) {
    if (seen.has(sheet.id)) continue;
    seen.add(sheet.id);
    out.push(sheet);
  }
  return out;
}

function InteractiveSheetCard({ sheet }: { sheet: V2CheckSheet }) {
  const [overrides, setOverrides] = useState<Record<string, number>>({});
  const sheetData = sheet as unknown as SheetData;

  const evalResult: { result: CheckSheetResult | null; err: string | null } = useMemo(() => {
    try {
      return { result: evaluateCheckSheet(sheetData, overrides), err: null };
    } catch (e) {
      return { result: null, err: e instanceof Error ? e.message : String(e) };
    }
  }, [sheetData, overrides]);

  const rawBySymbol = useMemo(() => {
    const map = new Map<string, SheetCell>();
    for (const c of sheetData.cells) {
      if (c.symbol) map.set(c.symbol, c);
    }
    return map;
  }, [sheetData.cells]);

  const hasOverrides = Object.keys(overrides).length > 0;
  const leverSymbol = sheet.lever?.symbol ?? null;

  const handleCellChange = (symbol: string, raw: string) => {
    const rawCell = rawBySymbol.get(symbol);
    if (!rawCell) return;
    if (raw.trim() === "") {
      setOverrides((prev) => {
        const next = { ...prev };
        delete next[symbol];
        return next;
      });
      return;
    }
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) return;
    const siVal = toSiValue(rawCell, parsed);
    setOverrides((prev) => ({ ...prev, [symbol]: siVal }));
  };

  if (!evalResult.result) {
    return (
      <article className="sheet-card">
        <div className="sheet-card-head">
          <h4>{sheet.title}</h4>
        </div>
        <p className="muted">Sheet evaluation unavailable: {evalResult.err}</p>
      </article>
    );
  }

  const res = evalResult.result;

  return (
    <article className="sheet-card">
      <div className="sheet-card-head">
        <div>
          <h4>
            {res.title}{" "}
            <span className={`pill sheet-badge-${res.status}`}>{STATUS_LABEL[res.status]}</span>
          </h4>
          {sheet.label && <p className="muted">{sheet.label}</p>}
          {sheet.reference && <cite className="muted">{sheet.reference}</cite>}
        </div>
        {hasOverrides && (
          <button type="button" className="secondary" onClick={() => setOverrides({})}>
            Reset to Design Values
          </button>
        )}
      </div>

      <div className="sheet-scroll">
        <table className="bom-table">
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Meaning</th>
              <th className="number">Value</th>
              <th>Formula / Source</th>
            </tr>
          </thead>
          <tbody>
            {res.cells.map((cell, idx) => {
              const isLever = leverSymbol !== null && cell.symbol === leverSymbol;
              const unitText = cell.label || cell.unit;
              return (
                <tr key={`${cell.symbol}-${idx}`} className={isLever ? "sheet-lever" : undefined}>
                  <td>
                    <code>{cell.symbol || "—"}</code>
                  </td>
                  <td>{cell.meaning}</td>
                  <td className="number">
                    {cell.isInput && cell.displayValue !== null ? (
                      <span className="sheet-cell-input">
                        <input
                          type="number"
                          step="any"
                          aria-label={`${res.title} ${cell.symbol}`}
                          value={Number(cell.displayValue.toPrecision(6))}
                          onChange={(e) => handleCellChange(cell.symbol, e.target.value)}
                        />
                        {unitText && <span className="muted"> {unitText}</span>}
                      </span>
                    ) : (
                      <span>{cell.text || "—"}</span>
                    )}
                  </td>
                  <td className="muted">
                    {cell.formula ?? cell.expr ? <code>{cell.formula ?? cell.expr}</code> : null}
                    {(cell.formula ?? cell.expr) && cell.source ? " · " : null}
                    {cell.source ?? null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {res.requirements.length > 0 && (
        <ul className="sheet-requirements">
          {res.requirements.map((req, idx) => (
            <li
              key={`${req.left}-${req.right}-${idx}`}
              className={req.holds ? "sheet-req-pass" : `sheet-req-${req.level}`}
            >
              <strong>{req.text}</strong> — {req.margin}{" "}
              <span className="pill">
                {req.holds ? "Pass" : req.level === "error" ? "Fails" : "Warning"}
              </span>
            </li>
          ))}
        </ul>
      )}

      {res.solve && <p className="sheet-solve sheet-lever">{res.solve}</p>}
    </article>
  );
}

function EngineeringSummaryCards({
  engineering,
  moisturePct,
  onMoisturePctChange,
  handoverTempC,
  onHandoverTempCChange,
}: {
  engineering: V2EngineeringResponse;
  moisturePct?: number;
  onMoisturePctChange?: (value: number) => void;
  handoverTempC?: number;
  onHandoverTempCChange?: (value: number) => void;
}) {
  const { units } = useUnits();
  const { foundation, door_headers: doorHeaders, hybrid } = engineering;

  return (
    <div className="engineering-cards">
      <article className="sheet-card">
        <div className="sheet-card-head">
          <h4>
            Foundation Slab{" "}
            <span className={`pill sheet-spalling-${foundation.spalling_risk}`}>
              Spalling risk: {SPALLING_LABEL[foundation.spalling_risk]}
            </span>
          </h4>
          {onMoisturePctChange && (
            <label className="field">
              <span>Slab moisture (%)</span>
              <input
                type="number"
                min="0"
                max="15"
                step="0.5"
                aria-label="Concrete moisture (%)"
                value={moisturePct ?? foundation.moisture_pct}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  if (Number.isFinite(v) && v >= 0) onMoisturePctChange(v);
                }}
              />
            </label>
          )}
        </div>
        <dl className="rows">
          <div>
            <dt>Floor below</dt>
            <dd>{foundation.floor_below ?? "—"}</dd>
          </div>
          <div>
            <dt>Concrete slab</dt>
            <dd>{foundation.is_concrete_slab ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt>Footprint</dt>
            <dd>
              {foundation.footprint_m2 != null
                ? formatValue(foundation.footprint_m2, "m²", units)
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Estimated dead load</dt>
            <dd>
              {foundation.estimated_dead_load_kg != null
                ? formatValue(foundation.estimated_dead_load_kg, "kg", units)
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Bearing pressure</dt>
            <dd>
              {foundation.bearing_pressure_kpa != null
                ? formatValue(foundation.bearing_pressure_kpa, "kPa", units)
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Underside temp</dt>
            <dd>
              {foundation.underside_temp_c != null
                ? formatValue(foundation.underside_temp_c, "°C", units)
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Air gap recommended</dt>
            <dd>{foundation.air_gap_recommended ? "Yes" : "No"}</dd>
          </div>
        </dl>
        {foundation.notes.length > 0 && (
          <ul className="muted">
            {foundation.notes.map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
        )}
      </article>

      <article className="sheet-card">
        <div className="sheet-card-head">
          <h4>Door Headers &amp; Lintels</h4>
        </div>
        {doorHeaders.doors.length === 0 ? (
          <p className="muted">No door openings defined.</p>
        ) : (
          <table className="bom-table">
            <thead>
              <tr>
                <th>Door</th>
                <th>Load Model</th>
                <th className="number">Clear Span</th>
                <th className="number">Effective Span</th>
                <th className="number">Max Moment</th>
                <th className="number">Req. Sx</th>
                <th>Recommended Section</th>
              </tr>
            </thead>
            <tbody>
              {doorHeaders.doors.map((door, idx) => (
                <tr key={`${door.name}-${idx}`}>
                  <td>{door.name}</td>
                  <td>{door.load_model}</td>
                  <td className="number">
                    {door.clear_span_m != null ? formatLengthM(door.clear_span_m, units) : "—"}
                  </td>
                  <td className="number">
                    {door.effective_span_m != null
                      ? formatLengthM(door.effective_span_m, units)
                      : "—"}
                  </td>
                  <td className="number">
                    {door.max_moment_nm != null ? formatValue(door.max_moment_nm, "N·m", units) : "—"}
                  </td>
                  <td className="number">
                    {door.required_sx_in3 != null ? `${formatNumber(door.required_sx_in3)} in³` : "—"}
                  </td>
                  <td>{door.recommended_section ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {doorHeaders.notes.length > 0 && (
          <ul className="muted">
            {doorHeaders.notes.map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
        )}
      </article>

      {hybrid && (
        <article className="sheet-card">
          <div className="sheet-card-head">
            <h4>
              Hybrid Firing Handover — {hybrid.alloy_name}{" "}
              <span className="pill">{hybrid.alloy_id}</span>
            </h4>
            {onHandoverTempCChange && (
              <label className="field">
                <span>Handover temp (°C)</span>
                <input
                  type="number"
                  min="200"
                  max="1400"
                  step="10"
                  aria-label="Hybrid handover temp (°C)"
                  value={handoverTempC ?? hybrid.handover_temp_c}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    if (Number.isFinite(v)) onHandoverTempCChange(v);
                  }}
                />
              </label>
            )}
          </div>
          <dl className="rows">
            <div>
              <dt>Endothermic element limit</dt>
              <dd>{formatValue(hybrid.endothermic_limit_c, "°C", units)}</dd>
            </div>
            <div>
              <dt>Handover temp</dt>
              <dd>{formatValue(hybrid.handover_temp_c, "°C", units)}</dd>
            </div>
            <div>
              <dt>Electric power</dt>
              <dd>{hybrid.electric_kw != null ? `${formatNumber(hybrid.electric_kw)} kW` : "—"}</dd>
            </div>
            <div>
              <dt>Burner input</dt>
              <dd>{hybrid.burner_kw != null ? `${formatNumber(hybrid.burner_kw)} kW` : "—"}</dd>
            </div>
            <div>
              <dt>Electric peak share</dt>
              <dd>
                {hybrid.electric_peak_share != null
                  ? `${formatNumber(hybrid.electric_peak_share * 100)} %`
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Late electric share</dt>
              <dd>
                {hybrid.late_electric_share != null
                  ? `${formatNumber(hybrid.late_electric_share * 100)} %`
                  : "—"}
              </dd>
            </div>
          </dl>
          {hybrid.notes.length > 0 && (
            <ul className="muted">
              {hybrid.notes.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          )}
        </article>
      )}
    </div>
  );
}

/** Display interactive ADR 0013 check sheets plus Foundation Slab, Door Header, and Hybrid Firing cards. */
export function V2SheetChecksView({
  sheets,
  engineering,
  engineeringLoading,
  engineeringError,
  moisturePct,
  onMoisturePctChange,
  handoverTempC,
  onHandoverTempCChange,
}: {
  sheets?: V2CheckSheet[];
  engineering?: V2EngineeringResponse | null;
  engineeringLoading?: boolean;
  engineeringError?: unknown;
  moisturePct?: number;
  onMoisturePctChange?: (value: number) => void;
  handoverTempC?: number;
  onHandoverTempCChange?: (value: number) => void;
}) {
  const mergedSheets = useMemo(
    () => mergeUniqueSheets(sheets ?? [], engineering?.check_sheets ?? []),
    [sheets, engineering?.check_sheets],
  );

  return (
    <div className="sheet-checks-section">
      {engineeringLoading && (
        <p className="muted">Loading foundation, door header &amp; interactive check sheets…</p>
      )}
      {engineeringError != null && (
        <p className="muted">
          Extended engineering sheets unavailable:{" "}
          {engineeringError instanceof Error ? engineeringError.message : String(engineeringError)}
        </p>
      )}
      {engineering && (
        <EngineeringSummaryCards
          engineering={engineering}
          moisturePct={moisturePct}
          onMoisturePctChange={onMoisturePctChange}
          handoverTempC={handoverTempC}
          onHandoverTempCChange={onHandoverTempCChange}
        />
      )}
      {mergedSheets.length > 0 && (
        <section className="sheet-cards">
          <h4>Interactive Engineering Check Sheets</h4>
          {mergedSheets.map((sheet) => (
            <InteractiveSheetCard key={sheet.id} sheet={sheet} />
          ))}
        </section>
      )}
    </div>
  );
}
