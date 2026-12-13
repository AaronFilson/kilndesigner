import type { Design, Simulation } from "@kilndesigner/api-client";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearch } from "@tanstack/react-router";
import { useState } from "react";

import {
  api,
  ApiError,
  downloadTextFile,
  fetchDesign,
  hasV2Report,
  needsSignIn,
  useBuild,
  useDesigns,
  useSimulation,
  useV2BuildReportByKey,
  useV2Firing,
  useV2Geometry,
  type V2Band,
  type V2Report,
} from "../api";
import { KilnDrawing2D } from "../components/KilnDrawing2D";
import { V2FiringChart } from "../components/V2FiringChart";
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

  const leftResolved = useVersionSource(leftDesign, leftSelectedVersion);
  const rightResolved = useVersionSource(rightDesign, rightSelectedVersion);

  const leftBuild = useBuild(leftResolved.buildKey);
  const rightBuild = useBuild(rightResolved.buildKey);

  const leftReport = useV2BuildReportByKey(leftResolved.buildKey, hasV2Report(leftBuild.data));
  const rightReport = useV2BuildReportByKey(rightResolved.buildKey, hasV2Report(rightBuild.data));

  const leftGeometry = useV2Geometry(leftResolved.source, true, true);
  const rightGeometry = useV2Geometry(rightResolved.source, true, true);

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
        <h2>2D Drawings</h2>
        <div className="compare-grid">
          <div className="compare-pane">
            <h3>{leftLabel}</h3>
            {leftGeometry.isPending && <p className="muted">Loading 2D drawing…</p>}
            {leftGeometry.isError && <p className="muted">2D drawing unavailable.</p>}
            {leftGeometry.data && <KilnDrawing2D preview={leftGeometry.data} compact />}
          </div>
          <div className="compare-pane">
            <h3>{rightLabel}</h3>
            {rightGeometry.isPending && <p className="muted">Loading 2D drawing…</p>}
            {rightGeometry.isError && <p className="muted">2D drawing unavailable.</p>}
            {rightGeometry.data && <KilnDrawing2D preview={rightGeometry.data} compact />}
          </div>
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

/** Side-by-side comparison of two saved designs or two versions of the same design. */
export function ComparePage() {
  const designs = useDesigns();
  const search = useSearch({ from: "/compare" });
  const searchKey = `${search.left ?? ""}|${search.right ?? ""}`;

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

  const leftDesignQuery = useQuery({
    queryKey: ["designs", leftId],
    enabled: Boolean(leftId),
    queryFn: () => fetchDesign(leftId),
  });
  const rightDesignQuery = useQuery({
    queryKey: ["designs", rightId],
    enabled: Boolean(rightId),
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

      {designs.isPending && <p className="muted">Loading…</p>}
      {designs.isError &&
        (needsSignIn(designs.error) ? (
          <div className="auth-callout">
            <p>
              Compare sets two of your saved designs side by side, so it needs an account. Without
              one you can still try the builder in <Link to="/designs/new">New design</Link> and
              browse the <Link to="/reference">reference kilns</Link>.
            </p>
            <div className="auth-callout-actions">
              <Link to="/signin" search={{ redirect: "/compare" }} className="button">
                Sign in
              </Link>
              <Link to="/signup" search={{ redirect: "/compare" }} className="button secondary">
                Create account
              </Link>
            </div>
          </div>
        ) : (
          <p className="error">{designs.error.message}</p>
        ))}

      {designs.data && designs.data.length === 0 && !search.left && !search.right && (
        <p className="muted">
          No saved designs yet. Create one in <Link to="/designs/new">New design</Link> or fork a
          reference kiln from <Link to="/reference">Reference &amp; Library</Link>.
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
    </main>
  );
}
