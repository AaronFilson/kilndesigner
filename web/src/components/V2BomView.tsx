// Pure-KilnSpec Bill of Materials, Castable Batch Sheet, USD pricing, and blueprint/build-plan export panel.
import { QueryClient, QueryClientContext, QueryClientProvider } from "@tanstack/react-query";
import { useContext, useMemo, useState } from "react";

import {
  downloadTextFile,
  fetchV2PlanDxf,
  fetchV2PlanHtml,
  fetchV2PlanSvg,
  useV2Bricks,
  type V2BomResponse,
  type V2BrickScheduleResponse,
} from "../api";
import { KilnCoursesView } from "./KilnCoursesView";
import {
  buildPricedBomCsv,
  estimateBomCosts,
  loadSavedPrices,
  savePrices,
} from "../pricing";
import {
  cRateToDisplay,
  cToTemp,
  formatLengthM,
  formatNumber,
  formatValue,
  type UnitSystem,
  useUnits,
} from "../units";

type V2BomItem = V2BomResponse["items"][number];

const LITERS_TO_GALLONS = 0.264172;

function csvCell(value: string | number | null | undefined): string {
  if (typeof value === "number") return String(value);
  let text = value == null ? "" : String(value);
  if (/^[=+\-@\t\r]/.test(text) && !/^-\d+(\.\d+)?$/.test(text)) {
    text = `'${text}`;
  }
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function buildBomCsv(bom: V2BomResponse): string {
  const header = [
    "Section",
    "Part",
    "Role",
    "Material",
    "Kind",
    "Thickness (m)",
    "Area (m2)",
    "Volume (m3)",
    "Net Bricks",
    "Bricks (+10% Waste)",
    "Courses",
    "Fibre Rolls",
    "Mass (kg)",
  ];
  const rows: string[][] = [header];

  for (const total of bom.totals_by_material) {
    rows.push([
      "Material total",
      "",
      "",
      total.material_name ? `${total.material_name} (${total.material})` : total.material,
      total.material_kind ?? "",
      "",
      String(total.area_m2),
      String(total.volume_m3),
      String(total.net_bricks),
      String(total.bricks_with_waste),
      "",
      "",
      total.mass_kg != null ? String(total.mass_kg) : "",
    ]);
  }

  for (const item of bom.items) {
    rows.push([
      "Part",
      item.part,
      item.role ?? "",
      item.material,
      item.material_kind ?? "",
      String(item.thickness_m),
      String(item.area_m2),
      String(item.volume_m3),
      String(item.net_bricks),
      String(item.bricks_with_waste),
      item.courses != null ? String(item.courses) : "",
      item.fibre_rolls != null ? String(item.fibre_rolls) : "",
      item.mass_kg != null ? String(item.mass_kg) : "",
    ]);
  }

  for (const castable of bom.castables) {
    rows.push([
      "Castable",
      castable.part,
      "",
      castable.mix_name ?? castable.material,
      "castable",
      "",
      "",
      String(castable.volume_m3),
      "",
      "",
      "",
      "",
      String(castable.dry_mass_kg),
    ]);
  }

  const cad = bom.exact_cad_bom;
  if (cad) {
    for (const s of cad.steel_cut_list) {
      rows.push([
        "Steel cut list",
        s.role,
        "",
        s.section,
        "steel",
        String(s.length_m),
        "",
        "",
        String(s.count),
        "",
        "",
        "",
        String(s.mass_kg),
      ]);
    }
    for (const d of cad.door_hardware) {
      rows.push([
        "Door hardware",
        d.label,
        d.note,
        d.unit,
        "hardware",
        "",
        "",
        "",
        String(d.quantity),
        "",
        "",
        "",
        "",
      ]);
    }
    for (const p of cad.plumbing_train) {
      rows.push([
        "Plumbing train",
        p.label,
        p.spec,
        p.unit,
        "plumbing",
        "",
        "",
        "",
        String(p.quantity),
        "",
        "",
        "",
        "",
      ]);
    }
  }

  return rows.map((row) => row.map(csvCell).join(",")).join("\n");
}

function formatWaterRange(loLiters: number, hiLiters: number, units: UnitSystem): string {
  if (units === "imperial") {
    const loGal = formatNumber(loLiters * LITERS_TO_GALLONS);
    const hiGal = formatNumber(hiLiters * LITERS_TO_GALLONS);
    return `${loGal}–${hiGal} gal`;
  }
  return `${formatNumber(loLiters)}–${formatNumber(hiLiters)} L`;
}

function formatCoursesOrRolls(item: V2BomItem): string {
  const parts: string[] = [];
  if (item.courses != null) parts.push(`${formatNumber(item.courses)} courses`);
  if (item.fibre_rolls != null) parts.push(`${formatNumber(item.fibre_rolls)} rolls`);
  return parts.length > 0 ? parts.join(" · ") : "—";
}

function V2BomBricksQuery({ source, resolve }: { source: string; resolve?: boolean }) {
  const bricks = useV2Bricks(source, true, Boolean(resolve));
  if (bricks.isPending) {
    return <p className="muted">Computing masonry courses &amp; arch taper schedule…</p>;
  }
  if (bricks.isError) {
    return (
      <p className="muted">
        Masonry schedule unavailable: {bricks.error.message}
      </p>
    );
  }
  return <KilnCoursesView schedule={bricks.data} />;
}

function V2BomBricksStandalone({ source, resolve }: { source: string; resolve?: boolean }) {
  const existingClient = useContext(QueryClientContext);
  const [fallbackClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  if (existingClient) {
    return <V2BomBricksQuery source={source} resolve={resolve} />;
  }
  return (
    <QueryClientProvider client={fallbackClient}>
      <V2BomBricksQuery source={source} resolve={resolve} />
    </QueryClientProvider>
  );
}

/** Render a schema-2 Bill of Materials, Castable Batch Sheet, USD pricing, masonry courses, and plan exports. */
export function V2BomView({
  bom,
  source,
  slug,
  bricks,
  bricksLoading,
  bricksError,
  showCourses,
  onToggleCourses,
  resolve,
}: {
  bom: V2BomResponse;
  source: string;
  slug?: string;
  bricks?: V2BrickScheduleResponse | null;
  bricksLoading?: boolean;
  bricksError?: unknown;
  showCourses?: boolean;
  onToggleCourses?: () => void;
  resolve?: boolean;
}) {
  const { units } = useUnits();
  const [downloading, setDownloading] = useState<"svg" | "html" | "dxf" | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [internalShowCourses, setInternalShowCourses] = useState(false);
  const [priceOverrides, setPriceOverrides] = useState<Record<string, number>>(() =>
    loadSavedPrices(),
  );

  const parentManagesBricks = onToggleCourses !== undefined;
  const coursesVisible = showCourses ?? internalShowCourses;
  const toggleCourses = onToggleCourses ?? (() => setInternalShowCourses((v) => !v));

  const fileSlug = slug || bom.id || "kiln";

  const costEstimate = useMemo(
    () => estimateBomCosts(bom.items, priceOverrides),
    [bom.items, priceOverrides],
  );

  const handlePriceChange = (key: string, rawValue: string) => {
    setPriceOverrides((prev) => {
      const next = { ...prev };
      if (rawValue.trim() === "") {
        delete next[key];
      } else {
        const parsed = Number(rawValue);
        if (!Number.isFinite(parsed) || parsed < 0) return prev;
        next[key] = parsed;
      }
      savePrices(next);
      return next;
    });
  };

  const handleResetPrices = () => {
    setPriceOverrides({});
    savePrices({});
  };

  const handlePlanDownload = async (kind: "svg" | "html" | "dxf") => {
    setDownloading(kind);
    setDownloadError(null);
    try {
      const resolveFlag = resolve ? { resolve: true } : {};
      const planUnits = units === "imperial" ? "imperial" : "metric";
      if (kind === "svg") {
        const svg = await fetchV2PlanSvg({ source, units: planUnits, ...resolveFlag });
        downloadTextFile(`${fileSlug}-blueprint.svg`, svg, "image/svg+xml;charset=utf-8");
      } else if (kind === "dxf") {
        const dxf = await fetchV2PlanDxf({ source, units: planUnits, ...resolveFlag });
        downloadTextFile(`${fileSlug}-blueprint.dxf`, dxf, "application/dxf;charset=utf-8");
      } else {
        const html = await fetchV2PlanHtml({ source, units: planUnits, ...resolveFlag });
        downloadTextFile(`${fileSlug}-build-plan.html`, html, "text/html;charset=utf-8");
      }
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : String(err));
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div className="bom-panel">
      <h3>{bom.name} — Bill of Materials</h3>

      <div className="plan-actions">
        <button
          type="button"
          className="secondary"
          onClick={() => downloadTextFile(`${fileSlug}-bom.csv`, buildBomCsv(bom), "text/csv;charset=utf-8")}
        >
          Download BOM CSV
        </button>
        <button
          type="button"
          className="secondary"
          onClick={() =>
            downloadTextFile(
              `${fileSlug}-priced-bom.csv`,
              buildPricedBomCsv(bom.items, priceOverrides, bom.name),
              "text/csv;charset=utf-8",
            )
          }
        >
          Download Priced CSV
        </button>
        <button
          type="button"
          className="secondary"
          disabled={downloading !== null}
          onClick={() => void handlePlanDownload("svg")}
        >
          {downloading === "svg" ? "Preparing SVG…" : "Download SVG Blueprint"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={downloading !== null}
          onClick={() => void handlePlanDownload("dxf")}
        >
          {downloading === "dxf" ? "Preparing DXF…" : "Download DXF Blueprint"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={downloading !== null}
          onClick={() => void handlePlanDownload("html")}
        >
          {downloading === "html" ? "Preparing Build Plan…" : "Download Build Plan (HTML)"}
        </button>
        <button type="button" className="secondary" onClick={() => window.print()}>
          Print
        </button>
        <button
          type="button"
          className="secondary"
          aria-expanded={coursesVisible}
          onClick={toggleCourses}
        >
          {coursesVisible ? "Hide Masonry Courses" : "Masonry Courses & Arch Taper"}
        </button>
        {bom.items.length > 0 && (
          <button type="button" className="secondary" onClick={handleResetPrices}>
            Reset Prices
          </button>
        )}
      </div>

      {downloadError && (
        <p className="error" role="alert">
          {downloadError}
        </p>
      )}

      {coursesVisible && (
        <section className="courses-section">
          {!parentManagesBricks ? (
            <V2BomBricksStandalone source={source} resolve={resolve} />
          ) : bricksLoading ? (
            <p className="muted">Computing masonry courses &amp; arch taper schedule…</p>
          ) : bricksError != null ? (
            <p className="muted">
              Masonry schedule unavailable:{" "}
              {bricksError instanceof Error ? bricksError.message : String(bricksError)}
            </p>
          ) : bricks ? (
            <KilnCoursesView schedule={bricks} />
          ) : null}
        </section>
      )}

      <dl className="rows">
        <div>
          <dt>Net bricks</dt>
          <dd>{formatNumber(bom.total_bricks)}</dd>
        </div>
        <div>
          <dt>Bricks (+10% waste)</dt>
          <dd>{formatNumber(bom.total_bricks_with_waste)}</dd>
        </div>
        <div>
          <dt>Total mass</dt>
          <dd>{formatValue(bom.total_mass_kg, "kg", units)}</dd>
        </div>
        <div>
          <dt>Total volume</dt>
          <dd>{formatValue(bom.total_volume_m3, "m³", units)}</dd>
        </div>
      </dl>

      <h4>Material Totals</h4>
      {bom.totals_by_material.length === 0 ? (
        <p className="muted">No material totals.</p>
      ) : (
        <table className="bom-table">
          <thead>
            <tr>
              <th>Material</th>
              <th>Kind</th>
              <th className="number">Area</th>
              <th className="number">Volume</th>
              <th className="number">Net bricks</th>
              <th className="number">+10% Waste</th>
              <th className="number">Mass</th>
            </tr>
          </thead>
          <tbody>
            {bom.totals_by_material.map((row, idx) => (
              <tr key={`${row.material}-${idx}`}>
                <td>
                  {row.material_name && row.material_name !== row.material
                    ? `${row.material_name} (${row.material})`
                    : (row.material_name ?? row.material)}
                </td>
                <td>{row.material_kind ?? "—"}</td>
                <td className="number">{formatValue(row.area_m2, "m²", units)}</td>
                <td className="number">{formatValue(row.volume_m3, "m³", units)}</td>
                <td className="number">{formatNumber(row.net_bricks)}</td>
                <td className="number">{formatNumber(row.bricks_with_waste)}</td>
                <td className="number">
                  {row.mass_kg != null ? formatValue(row.mass_kg, "kg", units) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {bom.castables.length > 0 && (
        <section>
          <h4>Castable Batch Sheet</h4>
          {bom.castables.map((castable, idx) => (
            <div key={`${castable.part}-${castable.material}-${idx}`} className="castable-card">
              <h4>
                {castable.mix_name ?? castable.material} — {castable.part}
              </h4>
              <dl className="rows">
                <div>
                  <dt>Volume</dt>
                  <dd>{formatValue(castable.volume_m3, "m³", units)}</dd>
                </div>
                <div>
                  <dt>Dry mass</dt>
                  <dd>{formatValue(castable.dry_mass_kg, "kg", units)}</dd>
                </div>
                <div>
                  <dt>25 kg bags</dt>
                  <dd>{formatNumber(castable.bags_25kg)}</dd>
                </div>
                <div>
                  <dt>Water range</dt>
                  <dd>{formatWaterRange(castable.water_liters_lo, castable.water_liters_hi, units)}</dd>
                </div>
              </dl>
              {castable.ingredients.length > 0 && (
                <p className="muted">
                  <strong>Ingredients:</strong> {castable.ingredients.join(", ")}
                </p>
              )}
              {castable.dryout_schedule && (
                <div className="dryout-schedule">
                  <p className="muted">
                    <strong>First-fire dry-out (HWI UR-14):</strong>{" "}
                    max ramp{" "}
                    {formatNumber(
                      Number(cRateToDisplay(castable.dryout_schedule.ramp_c_per_hr, units).toFixed(1)),
                    )}{" "}
                    {units === "imperial" ? "°F/hr" : "°C/hr"} ·{" "}
                    {castable.dryout_schedule.steam_hold_hours} h @{" "}
                    {Math.round(cToTemp(castable.dryout_schedule.steam_hold_c, units))}
                    {units === "imperial" ? " °F" : " °C"} ·{" "}
                    {castable.dryout_schedule.dehydration_hold_hours} h @{" "}
                    {Math.round(cToTemp(castable.dryout_schedule.dehydration_hold_c, units))}
                    {units === "imperial" ? " °F" : " °C"}
                    {castable.dryout_schedule.burnout_hold_c != null
                      ? ` · ${castable.dryout_schedule.burnout_hold_hours} h burnout @ ${Math.round(cToTemp(castable.dryout_schedule.burnout_hold_c, units))}${units === "imperial" ? " °F" : " °C"}`
                      : ""}{" "}
                    · {castable.dryout_schedule.high_temp_hold_hours} h @{" "}
                    {Math.round(cToTemp(castable.dryout_schedule.high_temp_hold_c, units))}
                    {units === "imperial" ? " °F" : " °C"} · total{" "}
                    <strong>{castable.dryout_schedule.total_hours_to_600c} h</strong> to{" "}
                    {Math.round(cToTemp(600, units))}
                    {units === "imperial" ? " °F" : " °C"}
                  </p>
                </div>
              )}
            </div>
          ))}
        </section>
      )}

      <h4>Part Breakdown</h4>
      {bom.items.length === 0 ? (
        <p className="muted">No part breakdown items.</p>
      ) : (
        <>
          <table className="bom-table">
            <thead>
              <tr>
                <th>Part</th>
                <th>Role</th>
                <th>Material</th>
                <th className="number">Thickness</th>
                <th className="number">Area</th>
                <th className="number">Net bricks</th>
                <th className="number">Courses / Rolls</th>
                <th className="number">Priced Qty</th>
                <th className="number">Unit Price ($)</th>
                <th className="number">Line Total ($)</th>
              </tr>
            </thead>
            <tbody>
              {bom.items.map((item, idx) => {
                const priced = costEstimate.lines[idx]!;
                return (
                  <tr key={`${item.part}-${item.material}-${idx}`}>
                    <td>{item.part}</td>
                    <td>{item.role ?? "—"}</td>
                    <td>{item.material}</td>
                    <td className="number">{formatLengthM(item.thickness_m, units)}</td>
                    <td className="number">{formatValue(item.area_m2, "m²", units)}</td>
                    <td className="number">{formatNumber(item.net_bricks)}</td>
                    <td className="number">{formatCoursesOrRolls(item)}</td>
                    <td className="number">
                      {formatNumber(priced.quantity)} {priced.unit}
                    </td>
                    <td className="number">
                      <input
                        className="cost-input"
                        type="number"
                        min="0"
                        step="0.01"
                        aria-label={`Unit price (USD) for ${priced.name}`}
                        value={priced.unitPrice}
                        onChange={(e) => handlePriceChange(priced.key, e.target.value)}
                      />
                    </td>
                    <td className="number">${priced.lineTotal.toFixed(2)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="cost-total">
            <span>Estimated Total (USD)</span>
            <span>${costEstimate.totalUsd.toFixed(2)}</span>
          </div>
        </>
      )}

      {bom.exact_cad_bom && (
        <section className="cad-bom-overlay">
          <h4>
            Exact CAD Breakdown ({bom.exact_cad_bom.model_id ?? bom.exact_cad_bom.kind})
          </h4>
          <dl className="rows">
            <div>
              <dt>CAD solid parts</dt>
              <dd>{formatNumber(bom.exact_cad_bom.part_count)}</dd>
            </div>
            <div>
              <dt>Whole / Cut / Special bricks</dt>
              <dd>
                {formatNumber(bom.exact_cad_bom.masonry.whole_bricks)} /{" "}
                {formatNumber(bom.exact_cad_bom.masonry.cut_bricks)} /{" "}
                {formatNumber(bom.exact_cad_bom.masonry.special_bricks)}
              </dd>
            </div>
            <div>
              <dt>Castable parts / Gaskets</dt>
              <dd>
                {formatNumber(bom.exact_cad_bom.masonry.castable_parts)} /{" "}
                {formatNumber(bom.exact_cad_bom.masonry.gaskets)}
              </dd>
            </div>
            {bom.exact_cad_bom.delta && (
              <div>
                <dt>CAD vs analytical volume</dt>
                <dd>
                  {formatValue(bom.exact_cad_bom.delta.cad_volume_m3, "m³", units)}
                  {bom.exact_cad_bom.delta.volume_ratio != null
                    ? ` (${bom.exact_cad_bom.delta.volume_ratio.toFixed(2)}×)`
                    : ""}
                </dd>
              </div>
            )}
          </dl>

          {bom.exact_cad_bom.steel_cut_list.length > 0 && (
            <>
              <h5>Steel Cut List</h5>
              <table className="bom-table">
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Section</th>
                    <th className="number">Count</th>
                    <th className="number">Length</th>
                    <th className="number">Mass</th>
                  </tr>
                </thead>
                <tbody>
                  {bom.exact_cad_bom.steel_cut_list.map((row, idx) => (
                    <tr key={`${row.role}-${row.section}-${idx}`}>
                      <td>{row.role}</td>
                      <td>{row.section}</td>
                      <td className="number">{formatNumber(row.count)}</td>
                      <td className="number">{formatLengthM(row.length_m, units)}</td>
                      <td className="number">{formatValue(row.mass_kg, "kg", units)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}

          {bom.exact_cad_bom.door_hardware.length > 0 && (
            <>
              <h5>Door Hardware</h5>
              <table className="bom-table">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th className="number">Qty</th>
                    <th>Unit</th>
                    <th>Note</th>
                  </tr>
                </thead>
                <tbody>
                  {bom.exact_cad_bom.door_hardware.map((row, idx) => (
                    <tr key={`${row.label}-${idx}`}>
                      <td>{row.label}</td>
                      <td className="number">{formatNumber(row.quantity)}</td>
                      <td>{row.unit}</td>
                      <td>{row.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}

          {bom.exact_cad_bom.plumbing_train.length > 0 && (
            <>
              <h5>Burner Plumbing Train</h5>
              <table className="bom-table">
                <thead>
                  <tr>
                    <th>Component</th>
                    <th className="number">Qty</th>
                    <th>Unit</th>
                    <th>Spec</th>
                  </tr>
                </thead>
                <tbody>
                  {bom.exact_cad_bom.plumbing_train.map((row, idx) => (
                    <tr key={`${row.label}-${idx}`}>
                      <td>{row.label}</td>
                      <td className="number">{formatNumber(row.quantity)}</td>
                      <td>{row.unit}</td>
                      <td>{row.spec}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </section>
      )}

      {bom.missing.length > 0 && (
        <section>
          <h4>Missing / Unquantified</h4>
          <ul className="v2-missing">
            {bom.missing.map((item, idx) => (
              <li key={`${item.path}-${idx}`}>
                <code>{item.path}</code> — {item.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
