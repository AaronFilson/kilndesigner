import type { Design, Simulation } from "@kilndesigner/api-client";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useState } from "react";

import {
  api,
  ApiError,
  downloadTextFile,
  fetchDesign,
  fetchV2CatalogItem,
  hasV2Report,
  needsSignIn,
  useBuild,
  useDesigns,
  useSimulation,
  useV2BuildReportByKey,
  useV2Catalog,
  useV2Firing,
  useV2ResolvedCad,
  type V2Band,
  type V2Report,
} from "../api";
import { CadApproximationBanner } from "../components/CadApproximationBanner";
import { KilnViewer3D } from "../components/KilnViewer3D";
import { V2FiringChart } from "../components/V2FiringChart";
import { encodeShareSnapshot } from "../share";
import { formatBand, formatNumber, formatValue, tempUnit, type UnitSystem, useUnits } from "../units";

function standingText(value: boolean | null | undefined): string {
  if (value === true) return "stands";
  if (value === false) return "does not stand";
  return "not modelled";
}

function heatStatusText(completed: boolean | null | undefined): string {
  if (completed === true) return "complete";
  if (completed === false) return "incomplete";
  return "partial / unmodelled";
}

function humanizeKey(key: string): string {
  const text = key.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function orderedUnion(a: string[], b: string[], priority: string[] = []): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const key of priority) {
    if ((a.includes(key) || b.includes(key)) && !seen.has(key)) {
      seen.add(key);
      out.push(key);
    }
  }
  for (const key of [...a, ...b]) {
    if (!seen.has(key)) {
      seen.add(key);
      out.push(key);
    }
  }
  return out;
}

function formatDelta(
  leftVal: number | undefined,
  rightVal: number | undefined,
  unit: string | undefined,
  system: UnitSystem,
): string {
  if (
    leftVal === undefined ||
    rightVal === undefined ||
    !Number.isFinite(leftVal) ||
    !Number.isFinite(rightVal)
  ) {
    return "—";
  }
  const rawDiff = rightVal - leftVal;
  if (unit === "K" || unit === "°C" || unit === "degC") {
    // A difference between two temperatures: degrees apart, never shifted by a scale's zero
    const diff = system === "imperial" ? (rawDiff * 9) / 5 : rawDiff;
    const prefix = diff > 0 ? "+" : "";
    return `${prefix}${formatNumber(diff)} ${tempUnit(system)}`;
  }
  if (rawDiff === 0) {
    return formatValue(0, unit, system);
  }
  const sign = rawDiff > 0 ? "+" : "-";
  return `${sign}${formatValue(Math.abs(rawDiff), unit, system)}`;
}

interface CompareRow {
  section: string;
  label: string;
  left: string;
  right: string;
  delta: string;
}

function buildComparisonRows(
  left: V2Report | undefined,
  right: V2Report | undefined,
  system: UnitSystem,
): CompareRow[] {
  const rows: CompareRow[] = [];
  const ls = left?.statics;
  const rs = right?.statics;

  if (ls || rs) {
    rows.push({
      section: "Statics",
      label: "Statics kind",
      left: ls?.kind ?? "—",
      right: rs?.kind ?? "—",
      delta: "—",
    });

    const standKeys = orderedUnion(
      Object.keys(ls?.stands ?? {}),
      Object.keys(rs?.stands ?? {}),
      ["cold", "hot"],
    );
    for (const key of standKeys) {
      rows.push({
        section: "Statics",
        label: `${humanizeKey(key)} state`,
        left: ls && key in ls.stands ? standingText(ls.stands[key]) : "—",
        right: rs && key in rs.stands ? standingText(rs.stands[key]) : "—",
        delta: "—",
      });
    }
    rows.push({
      section: "Statics",
      label: "All states",
      left: ls ? standingText(ls.all_stand) : "—",
      right: rs ? standingText(rs.all_stand) : "—",
      delta: "—",
    });

    for (const key of orderedUnion(
      Object.keys(ls?.numbers ?? {}),
      Object.keys(rs?.numbers ?? {}),
    )) {
      const lv = ls?.numbers[key];
      const rv = rs?.numbers[key];
      const lu = ls?.units[key];
      const ru = rs?.units[key];
      const unit = lu ?? ru;
      rows.push({
        section: "Statics",
        label: humanizeKey(key),
        left: lv !== undefined ? formatValue(lv, lu, system) : "—",
        right: rv !== undefined ? formatValue(rv, ru, system) : "—",
        delta: formatDelta(lv, rv, unit, system),
      });
    }

    for (const key of orderedUnion(
      Object.keys(ls?.bands ?? {}),
      Object.keys(rs?.bands ?? {}),
    )) {
      const lb: V2Band | undefined = ls?.bands[key];
      const rb: V2Band | undefined = rs?.bands[key];
      rows.push({
        section: "Statics",
        label: humanizeKey(key),
        left: lb ? formatBand(lb, ls?.units[key], system) : "—",
        right: rb ? formatBand(rb, rs?.units[key], system) : "—",
        delta: "—",
      });
    }
  }

  const lh = left?.heat;
  const rh = right?.heat;
  if (lh || rh) {
    rows.push({
      section: "Heat",
      label: "Heat kind",
      left: lh?.kind ?? "—",
      right: rh?.kind ?? "—",
      delta: "—",
    });
    rows.push({
      section: "Heat",
      label: "Heat status",
      left: lh ? heatStatusText(lh.completed) : "—",
      right: rh ? heatStatusText(rh.completed) : "—",
      delta: "—",
    });

    for (const key of orderedUnion(
      Object.keys(lh?.numbers ?? {}),
      Object.keys(rh?.numbers ?? {}),
    )) {
      const lv = lh?.numbers[key];
      const rv = rh?.numbers[key];
      const lu = lh?.units[key];
      const ru = rh?.units[key];
      const unit = lu ?? ru;
      rows.push({
        section: "Heat",
        label: humanizeKey(key),
        left: lv !== undefined ? formatValue(lv, lu, system) : "—",
        right: rv !== undefined ? formatValue(rv, ru, system) : "—",
        delta: formatDelta(lv, rv, unit, system),
      });
    }

    for (const key of orderedUnion(
      Object.keys(lh?.bands ?? {}),
      Object.keys(rh?.bands ?? {}),
    )) {
      const lb: V2Band | undefined = lh?.bands[key];
      const rb: V2Band | undefined = rh?.bands[key];
      rows.push({
        section: "Heat",
        label: humanizeKey(key),
        left: lb ? formatBand(lb, lh?.units[key], system) : "—",
        right: rb ? formatBand(rb, rh?.units[key], system) : "—",
        delta: "—",
      });
    }
  }

  return rows;
}

function useVersionSource(design: Design, selectedVersion: number | undefined) {
  const versionMeta =
    design.versions.find((v) => v.number === selectedVersion) ?? design.latest;
  const isLatest = versionMeta.number === design.latest.number;
  const versionQuery = useQuery({
    queryKey: ["designs", design.id, "versions", versionMeta.number],
    enabled: !isLatest,
    queryFn: async () => {
      const { data, error, response } = await api.GET(
        "/api/designs/{design_id}/versions/{number}",
        { params: { path: { design_id: design.id, number: versionMeta.number } } },
      );
      if (!data) {
        const detail = (error as { detail?: unknown } | undefined)?.detail;
        throw new ApiError(
          response.status,
          typeof detail === "string" ? detail : response.statusText,
        );
      }
      return data;
    },
  });
  return {
    versionNumber: versionMeta.number,
    buildKey: versionMeta.build_key,
    source: isLatest ? design.latest.source : versionQuery.data?.source,
  };
}

function simStatusLabel(
  isPending: boolean,
  isError: boolean,
  error: Error | null,
  sim: Simulation | null | undefined,
): string {
  if (isPending) return "Checking simulation…";
  if (isError && error) return error.message;
  if (!sim) return "Not started";
  if (sim.status === "failed") return sim.error ? `Failed: ${sim.error}` : "Failed";
  if (sim.status === "done") return "Complete";
  return sim.status === "queued" ? "Queued" : "Running";
}

function SideHeaderCard({
  sideLabel,
  design,
  versionNumber,
  source,
  build,
}: {
  sideLabel: string;
  design: Design;
  versionNumber: number;
  source: string | undefined;
  build: ReturnType<typeof useBuild>;
}) {
  return (
    <section className="compare-card">
      <div className="compare-card-head">
        <div>
          <span className="pill">{sideLabel}</span>
          <h3>
            {design.name} <code>v{versionNumber}</code>
          </h3>
        </div>
        <div className="design-actions">
          <Link to="/designs/$designId" params={{ designId: design.id }} className="button secondary">
            Open design
          </Link>
          <button
            type="button"
            className="secondary"
            disabled={!source}
            onClick={() =>
              source &&
              downloadTextFile(
                `${design.id}-v${versionNumber}.yaml`,
                source,
                "text/yaml;charset=utf-8",
              )
            }
          >
            Download YAML
          </button>
        </div>
      </div>
      {build.isPending && <p className="muted">Checking build…</p>}
      {build.isError && <p className="error">{build.error.message}</p>}
      {!build.isPending && !build.isError && build.data === null && (
        <p className="muted">Build has not been started.</p>
      )}
      {build.data && build.data.status !== "done" && (
        <p className={build.data.status === "failed" ? "error" : "muted"}>
          Build {build.data.status}
          {build.data.error ? `: ${build.data.error}` : ""}
        </p>
      )}
    </section>
  );
}

type CompareCadView = "cad-3d" | "cad-sheet";

function CompareCadPane({
  label,
  cad,
  view,
}: {
  label: string;
  cad: ReturnType<typeof useV2ResolvedCad>;
  view: CompareCadView;
}) {
  return (
    <div className="compare-pane">
      <h3>{label}</h3>
      {cad.isLoading && <p className="muted">Building brick-by-brick CAD…</p>}
      {cad.isError && <p className="muted">Brick-by-brick CAD unavailable.</p>}
      {cad.data && (
        <>
          <CadApproximationBanner notes={cad.data.snapping_notes} />
          {view === "cad-3d" ? (
            <KilnViewer3D resolvedMesh={cad.data.mesh} compact />
          ) : (
            <img
              src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(cad.data.sheet_svg)}`}
              alt={`CAD sheet for ${label}`}
              style={{ width: "100%", height: "auto", background: "#fff", borderRadius: "6px" }}
            />
          )}
        </>
      )}
    </div>
  );
}

function CompareWorkspace({
  leftDesign,
  leftSelectedVersion,
  rightDesign,
  rightSelectedVersion,
}: {
  leftDesign: Design;
  leftSelectedVersion: number | undefined;
  rightDesign: Design;
  rightSelectedVersion: number | undefined;
}) {
  const { units } = useUnits();
  const [cadView, setCadView] = useState<CompareCadView>("cad-3d");

  const leftResolved = useVersionSource(leftDesign, leftSelectedVersion);
  const rightResolved = useVersionSource(rightDesign, rightSelectedVersion);

  const leftBuild = useBuild(leftResolved.buildKey);
  const rightBuild = useBuild(rightResolved.buildKey);

  const leftReport = useV2BuildReportByKey(leftResolved.buildKey, hasV2Report(leftBuild.data));
  const rightReport = useV2BuildReportByKey(rightResolved.buildKey, hasV2Report(rightBuild.data));

  const leftCad = useV2ResolvedCad(leftResolved.source, true, 4.0);
  const rightCad = useV2ResolvedCad(rightResolved.source, true, 4.0);

  const leftSim = useSimulation(leftResolved.buildKey);
  const rightSim = useSimulation(rightResolved.buildKey);

  const leftFiring = useV2Firing(leftResolved.buildKey, leftSim.data?.status === "done");
  const rightFiring = useV2Firing(rightResolved.buildKey, rightSim.data?.status === "done");

  const leftLabel = `${leftDesign.name} (v${leftResolved.versionNumber})`;
  const rightLabel = `${rightDesign.name} (v${rightResolved.versionNumber})`;

  const rows = buildComparisonRows(leftReport.data, rightReport.data, units);
  const bothSimsDone = leftSim.data?.status === "done" && rightSim.data?.status === "done";

  return (
    <>
      <div className="compare-grid">
        <SideHeaderCard
          sideLabel="Left"
          design={leftDesign}
          versionNumber={leftResolved.versionNumber}
          source={leftResolved.source}
          build={leftBuild}
        />
        <SideHeaderCard
          sideLabel="Right"
          design={rightDesign}
          versionNumber={rightResolved.versionNumber}
          source={rightResolved.source}
          build={rightBuild}
        />
      </div>

      <section className="compare-section">
        <div className="geometry-header">
          <h2>Brick-by-Brick CAD</h2>
          <div className="tabs compact" role="group" aria-label="Comparison CAD view">
            <button
              type="button"
              aria-pressed={cadView === "cad-3d"}
              className={`tab${cadView === "cad-3d" ? " active" : ""}`}
              onClick={() => setCadView("cad-3d")}
            >
              Brick CAD 3D
            </button>
            <button
              type="button"
              aria-pressed={cadView === "cad-sheet"}
              className={`tab${cadView === "cad-sheet" ? " active" : ""}`}
              onClick={() => setCadView("cad-sheet")}
            >
              CAD Sheet
            </button>
          </div>
        </div>
        <div className="compare-grid">
          <CompareCadPane label={leftLabel} cad={leftCad} view={cadView} />
          <CompareCadPane label={rightLabel} cad={rightCad} view={cadView} />
        </div>
      </section>

      <section className="compare-section">
        <h2>Metrics &amp; Statics</h2>
        {(leftReport.isLoading || rightReport.isLoading) && (
          <p className="muted">Loading the reports…</p>
        )}
        {leftReport.isError && <p className="error">Left report: {leftReport.error.message}</p>}
        {rightReport.isError && <p className="error">Right report: {rightReport.error.message}</p>}
        {rows.length > 0 ? (
          <div className="sheet-scroll">
            <table className="compare-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>{leftLabel}</th>
                  <th>{rightLabel}</th>
                  <th>Delta (Right − Left)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.section}-${row.label}`}>
                    <th>{row.label}</th>
                    <td>{row.left}</td>
                    <td>{row.right}</td>
                    <td className="number">{row.delta}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          !leftReport.isLoading &&
          !rightReport.isLoading && (
            <p className="muted">No reports to compare yet.</p>
          )
        )}
      </section>

      <section className="compare-section">
        <h2>Transient Firing Overlay</h2>
        {bothSimsDone ? (
          leftFiring.result.isPending ||
          leftFiring.series.isPending ||
          rightFiring.result.isPending ||
          rightFiring.series.isPending ? (
            <p className="muted">Loading firing simulation data…</p>
          ) : leftFiring.result.isError ? (
            <p className="error">{leftFiring.result.error.message}</p>
          ) : leftFiring.series.isError ? (
            <p className="error">{leftFiring.series.error.message}</p>
          ) : rightFiring.result.isError ? (
            <p className="error">{rightFiring.result.error.message}</p>
          ) : rightFiring.series.isError ? (
            <p className="error">{rightFiring.series.error.message}</p>
          ) : (
            <V2FiringChart
              summary={leftFiring.result.data}
              points={leftFiring.series.data}
              compare={{
                label: rightLabel,
                summary: rightFiring.result.data,
                points: rightFiring.series.data,
              }}
            />
          )
        ) : (
          <div className="compare-grid">
            <div className="compare-pane">
              <strong>{leftLabel}</strong>:{" "}
              {simStatusLabel(leftSim.isPending, leftSim.isError, leftSim.error, leftSim.data)}
            </div>
            <div className="compare-pane">
              <strong>{rightLabel}</strong>:{" "}
              {simStatusLabel(rightSim.isPending, rightSim.isError, rightSim.error, rightSim.data)}
            </div>
          </div>
        )}
      </section>
    </>
  );
}

function useCatalogAnalysis(source: string | undefined) {
  const trimmed = source?.trim() ?? "";
  return useQuery({
    queryKey: ["v2", "compare-catalog-analysis", source],
    enabled: trimmed.length > 0,
    staleTime: 60_000,
    retry: false,
    queryFn: async ({ signal }): Promise<V2Report> => {
      const { data, error, response } = await api.POST("/api/v2/design", {
        body: { source: source ?? "", resolve: true, run_firing: false },
        signal,
      });
      if (!data) {
        const detail = (error as { detail?: unknown } | undefined)?.detail;
        throw new ApiError(
          response.status,
          typeof detail === "string" ? detail : response.statusText,
        );
      }
      return data as unknown as V2Report;
    },
  });
}

function CatalogCompareWorkspace({
  leftId,
  rightId,
}: {
  leftId: string;
  rightId: string;
}) {
  const { units } = useUnits();
  const [cadView, setCadView] = useState<CompareCadView>("cad-3d");

  const leftItem = useQuery({
    queryKey: ["v2", "catalog", leftId],
    enabled: Boolean(leftId),
    staleTime: Infinity,
    retry: false,
    queryFn: () => fetchV2CatalogItem(leftId),
  });
  const rightItem = useQuery({
    queryKey: ["v2", "catalog", rightId],
    enabled: Boolean(rightId),
    staleTime: Infinity,
    retry: false,
    queryFn: () => fetchV2CatalogItem(rightId),
  });

  const leftSource = leftItem.data?.source;
  const rightSource = rightItem.data?.source;

  const leftCad = useV2ResolvedCad(leftSource, true, 4.0);
  const rightCad = useV2ResolvedCad(rightSource, true, 4.0);
  const leftReport = useCatalogAnalysis(leftSource);
  const rightReport = useCatalogAnalysis(rightSource);

  const leftLabel = leftItem.data?.name ?? leftId;
  const rightLabel = rightItem.data?.name ?? rightId;
  const rows = buildComparisonRows(leftReport.data, rightReport.data, units);

  const renderCatalogCard = (
    sideLabel: string,
    id: string,
    name: string,
    category: string | undefined,
    source: string | undefined,
  ) => {
    let snapshotToken: string | undefined;
    if (source) {
      try {
        snapshotToken = encodeShareSnapshot({ name, source, units });
      } catch {
        snapshotToken = undefined;
      }
    }
    return (
      <section className="compare-card">
        <div className="compare-card-head">
          <div>
            <span className="pill">{sideLabel}</span>
            <h3>
              {name} {category ? <span className="muted">({category})</span> : null}
            </h3>
          </div>
          <div className="design-actions">
            {snapshotToken && (
              <Link
                to="/designs/new"
                search={{ snapshot: snapshotToken }}
                className="button secondary"
              >
                Open in Editor
              </Link>
            )}
            <button
              type="button"
              className="secondary"
              disabled={!source}
              onClick={() =>
                source && downloadTextFile(`${id}.yaml`, source, "text/yaml;charset=utf-8")
              }
            >
              Download YAML
            </button>
          </div>
        </div>
      </section>
    );
  };

  return (
    <>
      {leftItem.isError && <p className="error">Left kiln: {leftItem.error.message}</p>}
      {rightItem.isError && <p className="error">Right kiln: {rightItem.error.message}</p>}

      <div className="compare-grid">
        {renderCatalogCard("Left", leftId, leftLabel, leftItem.data?.category, leftSource)}
        {renderCatalogCard("Right", rightId, rightLabel, rightItem.data?.category, rightSource)}
      </div>

      <section className="compare-section">
        <div className="geometry-header">
          <h2>Brick-by-Brick CAD</h2>
          <div className="tabs compact" role="group" aria-label="Catalog comparison CAD view">
            <button
              type="button"
              aria-pressed={cadView === "cad-3d"}
              className={`tab${cadView === "cad-3d" ? " active" : ""}`}
              onClick={() => setCadView("cad-3d")}
            >
              Brick CAD 3D
            </button>
            <button
              type="button"
              aria-pressed={cadView === "cad-sheet"}
              className={`tab${cadView === "cad-sheet" ? " active" : ""}`}
              onClick={() => setCadView("cad-sheet")}
            >
              CAD Sheet
            </button>
          </div>
        </div>
        <div className="compare-grid">
          <CompareCadPane label={leftLabel} cad={leftCad} view={cadView} />
          <CompareCadPane label={rightLabel} cad={rightCad} view={cadView} />
        </div>
      </section>

      <section className="compare-section">
        <h2>Metrics &amp; Statics (resolved defaults)</h2>
        {(leftReport.isLoading || rightReport.isLoading) && (
          <p className="muted">Running analysis…</p>
        )}
        {leftReport.isError && <p className="error">Left analysis: {leftReport.error.message}</p>}
        {rightReport.isError && <p className="error">Right analysis: {rightReport.error.message}</p>}
        {rows.length > 0 ? (
          <div className="sheet-scroll">
            <table className="compare-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>{leftLabel}</th>
                  <th>{rightLabel}</th>
                  <th>Delta (Right − Left)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.section}-${row.label}`}>
                    <th>{row.label}</th>
                    <td>{row.left}</td>
                    <td>{row.right}</td>
                    <td className="number">{row.delta}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          !leftReport.isLoading &&
          !rightReport.isLoading && <p className="muted">No metrics to compare yet.</p>
        )}
      </section>
    </>
  );
}

/** Side-by-side comparison of saved designs or public catalog & reference kilns. */
export function ComparePage() {
  const navigate = useNavigate();
  const search = useSearch({ from: "/compare" });
  const mode: "saved" | "catalog" = search.mode === "catalog" ? "catalog" : "saved";
  const designs = useDesigns();
  const catalog = useV2Catalog(mode === "catalog");
  const searchKey = `${mode}|${search.left ?? ""}|${search.right ?? ""}`;

  const [selection, setSelection] = useState<{
    searchKey: string;
    left?: string;
    right?: string;
    leftVer?: number;
    rightVer?: number;
  }>({ searchKey });

  const active = selection.searchKey === searchKey ? selection : { searchKey };
  const list = designs.data ?? [];
  const leftId = active.left ?? search.left ?? list[0]?.id ?? "";
  const rightId = active.right ?? search.right ?? list[1]?.id ?? list[0]?.id ?? "";

  const catalogList = catalog.data ?? [];
  const urlCatLeft =
    mode === "catalog" && search.left && catalogList.some((c) => c.id === search.left)
      ? search.left
      : undefined;
  const urlCatRight =
    mode === "catalog" && search.right && catalogList.some((c) => c.id === search.right)
      ? search.right
      : undefined;
  const catLeftId =
    (mode === "catalog" ? (urlCatLeft ?? search.left) : undefined) ?? catalogList[0]?.id ?? "";
  const catRightId =
    (mode === "catalog" ? (urlCatRight ?? search.right) : undefined) ??
    catalogList[1]?.id ??
    catalogList[0]?.id ??
    "";

  const switchMode = (nextMode: "saved" | "catalog") => {
    void navigate({
      to: "/compare",
      search: nextMode === "catalog" ? { mode: "catalog" } : {},
      replace: true,
    });
  };

  const setCatalogLeft = (nextLeft: string) => {
    void navigate({
      to: "/compare",
      search: {
        mode: "catalog",
        ...(nextLeft ? { left: nextLeft } : {}),
        ...(catRightId ? { right: catRightId } : {}),
      },
      replace: true,
    });
  };

  const setCatalogRight = (nextRight: string) => {
    void navigate({
      to: "/compare",
      search: {
        mode: "catalog",
        ...(catLeftId ? { left: catLeftId } : {}),
        ...(nextRight ? { right: nextRight } : {}),
      },
      replace: true,
    });
  };

  const leftDesignQuery = useQuery({
    queryKey: ["designs", leftId],
    enabled: mode === "saved" && Boolean(leftId),
    queryFn: () => fetchDesign(leftId),
  });
  const rightDesignQuery = useQuery({
    queryKey: ["designs", rightId],
    enabled: mode === "saved" && Boolean(rightId),
    queryFn: () => fetchDesign(rightId),
  });

  const leftDesign = leftDesignQuery.data;
  const rightDesign = rightDesignQuery.data;
  const leftVersion = active.leftVer ?? leftDesign?.latest.number;
  const rightVersion = active.rightVer ?? rightDesign?.latest.number;

  return (
    <main className="page">
      <header className="page-header">
        <h1>Compare</h1>
        <span className="muted">Side-by-side geometry, statics, heat, and firing curves</span>
      </header>

      <div className="tabs" role="tablist" aria-label="Comparison source">
        <button
          type="button"
          role="tab"
          aria-selected={mode === "saved"}
          className={`tab${mode === "saved" ? " active" : ""}`}
          onClick={() => switchMode("saved")}
        >
          Saved designs
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "catalog"}
          className={`tab${mode === "catalog" ? " active" : ""}`}
          onClick={() => switchMode("catalog")}
        >
          Catalog &amp; reference kilns
        </button>
      </div>

      {mode === "catalog" ? (
        <>
          {catalog.isPending && <p className="muted">Loading catalog…</p>}
          {catalog.isError && <p className="error">{catalog.error.message}</p>}
          {catalogList.length > 0 && (
            <section className="compare-controls">
              <div className="compare-picker">
                <label className="field">
                  <span>Left catalog kiln</span>
                  <select
                    aria-label="Left catalog kiln"
                    value={catLeftId}
                    onChange={(e) => setCatalogLeft(e.target.value)}
                  >
                    {catalogList.map((entry) => (
                      <option key={entry.id} value={entry.id}>
                        {entry.name} ({entry.category})
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="compare-picker">
                <label className="field">
                  <span>Right catalog kiln</span>
                  <select
                    aria-label="Right catalog kiln"
                    value={catRightId}
                    onChange={(e) => setCatalogRight(e.target.value)}
                  >
                    {catalogList.map((entry) => (
                      <option key={entry.id} value={entry.id}>
                        {entry.name} ({entry.category})
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </section>
          )}
          {catLeftId && catRightId && (
            <CatalogCompareWorkspace leftId={catLeftId} rightId={catRightId} />
          )}
        </>
      ) : (
        <>
          {designs.isPending && <p className="muted">Loading…</p>}
          {designs.isError &&
            (needsSignIn(designs.error) ? (
              <div className="auth-callout">
                <p>
                  Compare sets two of your saved designs side by side, so it needs an account.
                  Without one you can still try the builder in{" "}
                  <Link to="/designs/new">New design</Link>, browse the{" "}
                  <Link to="/reference">reference kilns</Link>, or compare published kilns below.
                </p>
                <div className="auth-callout-actions">
                  <Link to="/signin" search={{ redirect: "/compare" }} className="button">
                    Sign in
                  </Link>
                  <Link
                    to="/signup"
                    search={{ redirect: "/compare" }}
                    className="button secondary"
                  >
                    Create account
                  </Link>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => switchMode("catalog")}
                  >
                    Compare catalog &amp; reference kilns
                  </button>
                </div>
              </div>
            ) : (
              <p className="error">{designs.error.message}</p>
            ))}

          {designs.data && designs.data.length === 0 && !search.left && !search.right && (
            <p className="muted">
              No saved designs yet. Create one in <Link to="/designs/new">New design</Link> or fork
              a reference kiln from <Link to="/reference">Reference &amp; Library</Link>.
            </p>
          )}

          {(list.length > 0 || leftId || rightId) && (
            <section className="compare-controls">
              <div className="compare-picker">
                <label className="field">
                  <span>Left design</span>
                  <select
                    aria-label="Left design"
                    value={leftId}
                    onChange={(e) =>
                      setSelection({
                        ...active,
                        searchKey,
                        left: e.target.value,
                        leftVer: undefined,
                      })
                    }
                  >
                    {list.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>Left version</span>
                  <select
                    aria-label="Left version"
                    disabled={!leftDesign}
                    value={leftVersion ?? ""}
                    onChange={(e) =>
                      setSelection({
                        ...active,
                        searchKey,
                        leftVer: Number(e.target.value),
                      })
                    }
                  >
                    {leftDesign &&
                      [...leftDesign.versions].reverse().map((v) => (
                        <option key={v.number} value={v.number}>
                          v{v.number} ({new Date(v.created_at).toLocaleString()})
                        </option>
                      ))}
                  </select>
                </label>
              </div>

              <div className="compare-picker">
                <label className="field">
                  <span>Right design</span>
                  <select
                    aria-label="Right design"
                    value={rightId}
                    onChange={(e) =>
                      setSelection({
                        ...active,
                        searchKey,
                        right: e.target.value,
                        rightVer: undefined,
                      })
                    }
                  >
                    {list.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>Right version</span>
                  <select
                    aria-label="Right version"
                    disabled={!rightDesign}
                    value={rightVersion ?? ""}
                    onChange={(e) =>
                      setSelection({
                        ...active,
                        searchKey,
                        rightVer: Number(e.target.value),
                      })
                    }
                  >
                    {rightDesign &&
                      [...rightDesign.versions].reverse().map((v) => (
                        <option key={v.number} value={v.number}>
                          v{v.number} ({new Date(v.created_at).toLocaleString()})
                        </option>
                      ))}
                  </select>
                </label>
              </div>
            </section>
          )}

          {leftDesignQuery.isError && <p className="error">{leftDesignQuery.error.message}</p>}
          {rightDesignQuery.isError && <p className="error">{rightDesignQuery.error.message}</p>}

          {leftDesign && rightDesign && (
            <CompareWorkspace
              leftDesign={leftDesign}
              leftSelectedVersion={leftVersion}
              rightDesign={rightDesign}
              rightSelectedVersion={rightVersion}
            />
          )}
        </>
      )}
    </main>
  );
}
