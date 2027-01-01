import type { Design, V2CheckResponse } from "@kilndesigner/api-client";
import { Link, useLocation, useNavigate, useParams } from "@tanstack/react-router";
import { useEffect, useState } from "react";

import {
  ApiError,
  api,
  checkV2Design,
  downloadTextFile,
  hasV2Report,
  useBuild,
  useCreateDesign,
  useDeleteDesign,
  useDesign,
  useLibrary,
  useSaveVersion,
  useSimulation,
  useStartBuild,
  useStartSimulation,
  useV2Bom,
  useV2Bricks,
  useV2BuildReport,
  useV2Checks,
  useV2Engineering,
  useV2Firing,
  useV2Geometry,
  useV2Hardware,
  useV2ResolvedCad,
} from "../api";
import { CadApproximationBanner } from "../components/CadApproximationBanner";
import { KilnDrawing2D } from "../components/KilnDrawing2D";
import { KilnFormEditor } from "../components/KilnFormEditor";
import { KilnViewer3D } from "../components/KilnViewer3D";
import { LibraryDrawer } from "../components/LibraryDrawer";
import { ErrorAlert, where } from "../components/Problems";
import { QuickEditBar } from "../components/QuickEditBar";
import { V2BomView } from "../components/V2BomView";
import { V2ChecksView } from "../components/V2ChecksView";
import { V2FiringChart } from "../components/V2FiringChart";
import { V2HardwareView } from "../components/V2HardwareView";
import { V2ReportView } from "../components/V2ReportView";
import { V2ScheduleView } from "../components/V2ScheduleView";
import { YamlEditor } from "../components/YamlEditor";
import { buildSharePath, parseShareFromSearch } from "../share";
import { coneLabel, formatValue, leftOpenText, useUnits } from "../units";
import { appendSnippet, setDesignName } from "../yamlQuickEdit";

type DesignOutputTab = "analysis" | "bom" | "checks" | "hardware" | "schedule";
type EditorMode = "yaml" | "form";
type GeometryViewMode = "cad-3d" | "cad-sheet" | "2d" | "3d";

function slugFor(name: string, fallback: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return slug || fallback;
}

function LiveCheckBanner({
  checking,
  result,
  error,
}: {
  checking: boolean;
  result: V2CheckResponse | null;
  error: unknown;
}) {
  if (checking) {
    return (
      <div className="live-check-banner muted" aria-live="polite">
        Checking design…
      </div>
    );
  }
  if (error) {
    if (error instanceof ApiError && error.problems.length > 0) {
      return (
        <div className="live-check-banner error" aria-live="polite">
          <ul className="problems">
            {error.problems.map((p, i) => (
              <li key={i}>
                {p.loc.length > 0 && <code>{where(p.loc)}</code>} {p.msg}
              </li>
            ))}
          </ul>
        </div>
      );
    }
    return (
      <div className="live-check-banner error" aria-live="polite">
        {error instanceof Error ? error.message : String(error)}
      </div>
    );
  }
  if (!result) return null;
  return (
    <div className="live-check-banner" aria-live="polite">
      <strong>Valid design</strong> · {result.chambers.length}{" "}
      {result.chambers.length === 1 ? "chamber" : "chambers"} · {result.roofs.length}{" "}
      {result.roofs.length === 1 ? "roof" : "roofs"} · {result.fuels.length}{" "}
      {result.fuels.length === 1 ? "fuel" : "fuels"}
      {result.target_cone ? ` · ${coneLabel(result.target_cone)}` : ""} ·{" "}
      {leftOpenText(result.missing.length)}
    </div>
  );
}

function V2FiringSection({ buildKey }: { buildKey: string }) {
  const sim = useSimulation(buildKey);
  const startSim = useStartSimulation();
  const s = sim.data;
  const firing = useV2Firing(buildKey, s?.status === "done");

  if (sim.isPending) return <p className="muted">Checking simulation…</p>;
  if (sim.isError) return <p className="error">{sim.error.message}</p>;

  if (!s || s.status === "failed") {
    return (
      <section className="v2-firing-panel">
        <h3>Transient firing</h3>
        <p className="guide-note">
          A simulated firing needs the firing time and the kiln&apos;s power: an electric kiln&apos;s
          element power, or the rating of a fuel kiln&apos;s burners. Give them on the Visual Form
          (Firing time, Element power, Burner rating), save, and then simulate.
        </p>
        {s?.error && <p className="error">The simulation failed: {s.error}</p>}
        <button
          type="button"
          disabled={startSim.isPending}
          onClick={() => startSim.mutate(buildKey)}
        >
          {s ? "Simulate again" : "Simulate firing"}
        </button>
      </section>
    );
  }

  if (s.status !== "done") {
    return (
      <p className="muted" aria-live="polite">
        {s.status === "queued"
          ? "Simulation waiting for worker…"
          : "Simulating the firing…"}
      </p>
    );
  }

  if (firing.result.isPending || firing.series.isPending) {
    return <p className="muted">Loading firing series…</p>;
  }
  if (firing.result.isError) return <p className="error">{firing.result.error.message}</p>;
  if (firing.series.isError) return <p className="error">{firing.series.error.message}</p>;

  return <V2FiringChart summary={firing.result.data} points={firing.series.data} />;
}

function V2DesignView({ design }: { design: Design }) {
  const { units } = useUnits();
  const save = useSaveVersion(design.id);
  const startBuild = useStartBuild();
  const createDesign = useCreateDesign();
  const deleteDesign = useDeleteDesign();
  const library = useLibrary();
  const navigate = useNavigate();
  const location = useLocation();

  const initialSnapshot = parseShareFromSearch(location.searchStr || window.location.search);
  const [source, setSource] = useState(initialSnapshot?.source ?? design.latest.source);
  const [cadSource, setCadSource] = useState(source);
  const [editorMode, setEditorMode] = useState<EditorMode>("yaml");
  const [viewDim, setViewDim] = useState<GeometryViewMode>("cad-3d");
  const [hasEdited, setHasEdited] = useState(
    Boolean(initialSnapshot && initialSnapshot.source !== design.latest.source),
  );
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const [shareNotice, setShareNotice] = useState<{ status: string; url?: string } | null>(null);
  const [rightTab, setRightTab] = useState<DesignOutputTab>("analysis");
  const [resolveOpen, setResolveOpen] = useState(false);
  const [showCourses, setShowCourses] = useState(false);
  const [ambientTempF, setAmbientTempF] = useState(40);
  const [voltageV, setVoltageV] = useState(240);
  const [phases, setPhases] = useState<1 | 3>(1);
  const [moisturePct, setMoisturePct] = useState(3);
  const [handoverTempC, setHandoverTempC] = useState(900);

  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<V2CheckResponse | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);

  const buildKey = design.latest.build_key;
  const build = useBuild(buildKey);
  const v2Report = useV2BuildReport(build.data);
  const cadActive = viewDim === "cad-3d" || viewDim === "cad-sheet";
  const resolvedCad = useV2ResolvedCad(cadSource, cadActive, 4.0);
  const geometry = useV2Geometry(source, !cadActive, true);
  const bom = useV2Bom(source, rightTab === "bom", resolveOpen);
  const bricks = useV2Bricks(source, rightTab === "bom" && showCourses, resolveOpen);
  const checks = useV2Checks(source, rightTab === "checks", resolveOpen);
  const engineering = useV2Engineering(source, {
    enabled: rightTab === "checks",
    resolve: resolveOpen,
    moisturePct,
    handoverTempC,
  });
  const hardware = useV2Hardware(source, {
    enabled: rightTab === "hardware",
    resolve: resolveOpen,
    ambientTempF,
    voltageV,
    phases,
  });
  const changed = source !== design.latest.source;
  const slug = slugFor(design.name, design.id);

  const handleSourceChange = (next: string) => {
    setHasEdited(true);
    setSource(next);
  };

  useEffect(() => {
    if (source === cadSource) return;
    const timer = window.setTimeout(() => setCadSource(source), 500);
    return () => window.clearTimeout(timer);
  }, [source, cadSource]);

  useEffect(() => {
    if (!hasEdited || !source.trim()) {
      setChecking(false);
      setCheckResult(null);
      setCheckError(null);
      return;
    }
    let cancelled = false;
    setChecking(true);
    const timer = window.setTimeout(() => {
      void checkV2Design({ source })
        .then((res) => {
          if (cancelled) return;
          setCheckResult(res);
          setCheckError(null);
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          setCheckResult(null);
          setCheckError(err);
        })
        .finally(() => {
          if (!cancelled) setChecking(false);
        });
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [hasEdited, source]);

  const restore = async (number: number) => {
    if (!number) return;
    setActionError(null);
    const { data, error, response } = await api.GET("/api/designs/{design_id}/versions/{number}", {
      params: { path: { design_id: design.id, number } },
    });
    if (data) {
      handleSourceChange(data.source);
    } else if (!response.ok) {
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      setActionError(new Error(typeof detail === "string" ? detail : response.statusText));
    }
  };

  const duplicate = () => {
    setActionError(null);
    save.reset();
    deleteDesign.reset();
    const copySource = setDesignName(source, `${design.name} (copy)`);
    createDesign.mutate(
      { source: copySource },
      {
        onSuccess: (created) => {
          startBuild.mutate(created.latest.build_key);
          void navigate({ to: "/designs/$designId", params: { designId: created.id } });
        },
      },
    );
  };

  const copyShareLink = async () => {
    setActionError(null);
    try {
      const sharePath = buildSharePath(design.id, { name: design.name, source, units });
      const url = `${window.location.origin}${sharePath}`;
      if (navigator.clipboard?.writeText) {
        try {
          await navigator.clipboard.writeText(url);
          setShareNotice({ status: "Share link copied to clipboard.", url });
          return;
        } catch {
          // Fall back to visible link notice when clipboard access is blocked
        }
      }
      setShareNotice({ status: "Share link ready (copy manually):", url });
    } catch (err) {
      setActionError(err);
    }
  };

  return (
    <main className="page design">
      <header className="page-header">
        <h1>{design.name}</h1>
        <button
          type="button"
          className="secondary"
          onClick={() => downloadTextFile(`${slug}.yaml`, source, "text/yaml")}
        >
          Download YAML
        </button>
        <button
          type="button"
          className="secondary"
          disabled={!v2Report.data}
          onClick={() =>
            v2Report.data &&
            downloadTextFile(
              `${slug}-v2-report.json`,
              JSON.stringify(v2Report.data, null, 2),
              "application/json",
            )
          }
        >
          Download report JSON
        </button>
        <button
          type="button"
          className="secondary"
          disabled={createDesign.isPending}
          onClick={duplicate}
        >
          {createDesign.isPending ? "Duplicating…" : "Duplicate"}
        </button>
        <button type="button" className="secondary" onClick={() => void copyShareLink()}>
          Copy share link
        </button>
        <Link to="/compare" search={{ left: design.id }} className="button secondary">
          Compare
        </Link>
        {confirmDelete ? (
          <>
            <button
              type="button"
              className="danger"
              disabled={deleteDesign.isPending}
              onClick={() =>
                deleteDesign.mutate(design.id, {
                  onSuccess: () => void navigate({ to: "/designs" }),
                })
              }
            >
              {deleteDesign.isPending ? "Deleting…" : "Confirm delete"}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={deleteDesign.isPending}
              onClick={() => setConfirmDelete(false)}
            >
              Cancel
            </button>
          </>
        ) : (
          <button
            type="button"
            className="secondary danger"
            onClick={() => {
              setActionError(null);
              deleteDesign.reset();
              setConfirmDelete(true);
            }}
          >
            Delete
          </button>
        )}
      </header>

      <div className="split">
        <section>
          <div className="toolbar">
            <span className="muted">
              Version {design.latest.number}
              {changed && " · unsaved changes"}
            </span>
            <div className="tabs compact" role="tablist" aria-label="Editor mode">
              <button
                type="button"
                role="tab"
                aria-selected={editorMode === "yaml"}
                className={`tab${editorMode === "yaml" ? " active" : ""}`}
                onClick={() => setEditorMode("yaml")}
              >
                YAML
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={editorMode === "form"}
                className={`tab${editorMode === "form" ? " active" : ""}`}
                onClick={() => setEditorMode("form")}
              >
                Visual Form
              </button>
            </div>
            <select
              aria-label="Load an earlier version into the editor"
              value=""
              onChange={(e) => void restore(Number(e.target.value))}
            >
              <option value="">History…</option>
              {[...design.versions].reverse().map((v) => (
                <option key={v.number} value={v.number}>
                  Version {v.number}, {new Date(v.created_at).toLocaleString()}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="secondary"
              aria-expanded={libraryOpen}
              onClick={() => setLibraryOpen((v) => !v)}
            >
              {libraryOpen ? "Hide library" : "Library"}
            </button>
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => {
                setActionError(null);
                createDesign.reset();
                deleteDesign.reset();
                save.mutate(
                  { source },
                  { onSuccess: (saved) => startBuild.mutate(saved.latest.build_key) },
                );
              }}
            >
              {save.isPending ? "Saving…" : "Save"}
            </button>
          </div>
          <ErrorAlert
            error={save.error ?? deleteDesign.error ?? createDesign.error ?? actionError}
          />
          {shareNotice && (
            <p className="muted share-notice" role="status">
              {shareNotice.status}{" "}
              {shareNotice.url && <code>{shareNotice.url}</code>}
            </p>
          )}
          <QuickEditBar source={source} onChange={handleSourceChange} cones={library.data?.cones} />
          <LiveCheckBanner checking={checking} result={checkResult} error={checkError} />
          {editorMode === "form" ? (
            <KilnFormEditor source={source} onApplyYaml={handleSourceChange} />
          ) : (
            <YamlEditor value={source} onChange={handleSourceChange} />
          )}
          {libraryOpen &&
            (library.isPending ? (
              <p className="muted">Loading library…</p>
            ) : library.isError ? (
              <p className="error">{library.error.message}</p>
            ) : (
              <LibraryDrawer
                library={library.data}
                onInsert={(snippet) => handleSourceChange(appendSnippet(source, snippet))}
                onClose={() => setLibraryOpen(false)}
              />
            ))}
        </section>

        <section className="result-pane">
          <section className="geometry-panel">
            <div className="geometry-header">
              <h2>
                {viewDim === "cad-3d"
                  ? "Brick-by-Brick CAD (3D)"
                  : viewDim === "cad-sheet"
                    ? "Engineering Blueprint Sheet"
                    : viewDim === "2d"
                      ? "2D Plan & Cross-Section"
                      : "3D Schematic Model"}
              </h2>
              <div className="tabs compact" role="group" aria-label="Geometry view">
                <button
                  type="button"
                  aria-pressed={viewDim === "cad-3d"}
                  className={`tab${viewDim === "cad-3d" ? " active" : ""}`}
                  onClick={() => setViewDim("cad-3d")}
                >
                  Brick CAD 3D
                </button>
                <button
                  type="button"
                  aria-pressed={viewDim === "cad-sheet"}
                  className={`tab${viewDim === "cad-sheet" ? " active" : ""}`}
                  onClick={() => setViewDim("cad-sheet")}
                >
                  Blueprint Sheet
                </button>
                <button
                  type="button"
                  aria-pressed={viewDim === "2d"}
                  className={`tab${viewDim === "2d" ? " active" : ""}`}
                  onClick={() => setViewDim("2d")}
                >
                  Schematic 2D
                </button>
                <button
                  type="button"
                  aria-pressed={viewDim === "3d"}
                  className={`tab${viewDim === "3d" ? " active" : ""}`}
                  onClick={() => setViewDim("3d")}
                >
                  Schematic 3D
                </button>
              </div>
            </div>
            {cadActive ? (
              <>
                {resolvedCad.isLoading && <p className="muted">Building brick-by-brick CAD…</p>}
                {resolvedCad.isError && (
                  <div className="cad-summary-bar">
                    <span className="muted">
                      Brick-by-brick CAD unavailable: {resolvedCad.error.message}
                    </span>
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => setViewDim("2d")}
                    >
                      Switch to Schematic 2D
                    </button>
                  </div>
                )}
                {resolvedCad.data && (
                  <>
                    <CadApproximationBanner notes={resolvedCad.data.snapping_notes} />
                    {viewDim === "cad-3d" ? (
                      <KilnViewer3D resolvedMesh={resolvedCad.data.mesh} />
                    ) : (
                      <img
                        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(resolvedCad.data.sheet_svg)}`}
                        alt={`Engineering blueprint sheet for ${design.name}`}
                        style={{ width: "100%", height: "auto", background: "#fff", borderRadius: "6px" }}
                      />
                    )}
                    <div className="cad-summary-bar">
                      <div className="cad-summary-meta">
                        <span className="pill">{resolvedCad.data.kind}</span>
                        <span>
                          {resolvedCad.data.bom.totals.masonry_parts} masonry ·{" "}
                          {resolvedCad.data.bom.totals.steel_parts} steel ·{" "}
                          {resolvedCad.data.bom.totals.plumbing_parts} plumbing
                        </span>
                        {resolvedCad.data.bom.totals.estimated_mass_kg !== null &&
                          resolvedCad.data.bom.totals.estimated_mass_kg !== undefined && (
                            <span className="muted">
                              ~{formatValue(resolvedCad.data.bom.totals.estimated_mass_kg, "kg", units)}
                            </span>
                          )}
                      </div>
                      <div className="cad-summary-actions">
                        <button
                          type="button"
                          className="secondary"
                          onClick={() =>
                            downloadTextFile(
                              `${slug}-schema3.yaml`,
                              resolvedCad.data.yaml_text,
                              "text/yaml",
                            )
                          }
                        >
                          Download schema: 3 YAML
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          onClick={() =>
                            downloadTextFile(
                              `${slug}-blueprint.svg`,
                              resolvedCad.data.sheet_svg,
                              "image/svg+xml",
                            )
                          }
                        >
                          Download Blueprint SVG
                        </button>
                      </div>
                    </div>
                    {resolvedCad.data.snapping_notes.length > 0 && (
                      <details className="working" style={{ marginTop: "0.5rem" }}>
                        <summary>
                          Brick-snapping &amp; CAD bridge notes (
                          {resolvedCad.data.snapping_notes.length})
                        </summary>
                        <ul>
                          {resolvedCad.data.snapping_notes.map((note, idx) => (
                            <li key={`${note.parameter}-${idx}`}>
                              <code>{note.parameter}</code> = {String(note.value ?? "")} —{" "}
                              {note.reason}
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </>
                )}
              </>
            ) : (
              <>
                {geometry.isLoading && <p className="muted">Updating 2D drawing…</p>}
                {geometry.isError && (
                  <p className="muted">2D drawing unavailable: {geometry.error.message}</p>
                )}
                {geometry.data &&
                  (viewDim === "2d" ? (
                    <KilnDrawing2D preview={geometry.data} />
                  ) : (
                    <KilnViewer3D preview={geometry.data} />
                  ))}
              </>
            )}
          </section>

          <div className="toolbar compact">
            <label className="inline-checkbox">
              <input
                type="checkbox"
                checked={resolveOpen}
                onChange={(e) => setResolveOpen(e.target.checked)}
              />{" "}
              Resolve open values
            </label>
            {resolveOpen && <span className="pill">Resolved defaults active</span>}
          </div>
          <div className="tabs" role="tablist" aria-label="Design outputs">
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "analysis"}
              className={`tab${rightTab === "analysis" ? " active" : ""}`}
              onClick={() => setRightTab("analysis")}
            >
              Analysis &amp; Firing
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "bom"}
              className={`tab${rightTab === "bom" ? " active" : ""}`}
              onClick={() => setRightTab("bom")}
            >
              BOM &amp; Build Plan
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "checks"}
              className={`tab${rightTab === "checks" ? " active" : ""}`}
              onClick={() => setRightTab("checks")}
            >
              Engineering Checks
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "hardware"}
              className={`tab${rightTab === "hardware" ? " active" : ""}`}
              onClick={() => setRightTab("hardware")}
            >
              Hardware &amp; Supply
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "schedule"}
              className={`tab${rightTab === "schedule" ? " active" : ""}`}
              onClick={() => setRightTab("schedule")}
            >
              Schedule &amp; Furniture
            </button>
          </div>

          {rightTab === "analysis" && (
            <>
              {build.isPending && <p className="muted">Checking the build…</p>}
              {build.isError && <p className="error">{build.error.message}</p>}
              {!build.isPending &&
                !build.isError &&
                (build.data === null || build.data.status === "failed") && (
                  <div className="build-start">
                    {build.data?.error && <p className="error">The build failed: {build.data.error}</p>}
                    <button
                      type="button"
                      disabled={startBuild.isPending}
                      onClick={() => startBuild.mutate(buildKey)}
                    >
                      {build.data ? "Build again" : "Build"}
                    </button>
                  </div>
                )}
              {build.data && build.data.status !== "done" && build.data.status !== "failed" && (
                <p className="muted" aria-live="polite">
                  {build.data.status === "queued"
                    ? "Waiting for the worker…"
                    : "Analyzing…"}
                </p>
              )}
              {build.data?.status === "done" && (
                <>
                  {hasV2Report(build.data) ? (
                    v2Report.isPending ? (
                      <p className="muted">Loading the report…</p>
                    ) : v2Report.isError ? (
                      <p className="error">{v2Report.error.message}</p>
                    ) : (
                      <V2ReportView report={v2Report.data} />
                    )
                  ) : (
                    <p className="muted">This build has no report.</p>
                  )}
                  <V2FiringSection buildKey={buildKey} />
                </>
              )}
            </>
          )}

          {rightTab === "bom" &&
            (!source.trim() ? (
              <p className="muted">Enter design YAML to compute Bill of Materials.</p>
            ) : bom.isPending ? (
              <p className="muted">Computing Bill of Materials…</p>
            ) : bom.isError ? (
              <ErrorAlert error={bom.error} />
            ) : (
              <V2BomView
                bom={bom.data}
                source={source}
                slug={slug}
                bricks={bricks.data}
                bricksLoading={bricks.isPending}
                bricksError={bricks.error}
                showCourses={showCourses}
                onToggleCourses={() => setShowCourses((v) => !v)}
                resolve={resolveOpen}
              />
            ))}

          {rightTab === "checks" &&
            (!source.trim() ? (
              <p className="muted">Enter design YAML to run engineering checks.</p>
            ) : checks.isPending ? (
              <p className="muted">Running engineering checks…</p>
            ) : checks.isError ? (
              <ErrorAlert error={checks.error} />
            ) : (
              <V2ChecksView
                findings={checks.data.findings}
                sheets={checks.data.sheets}
                engineering={engineering.data}
                engineeringLoading={engineering.isPending}
                engineeringError={engineering.error}
                moisturePct={moisturePct}
                onMoisturePctChange={setMoisturePct}
                handoverTempC={handoverTempC}
                onHandoverTempCChange={setHandoverTempC}
              />
            ))}

          {rightTab === "hardware" && (
            <V2HardwareView
              hardware={source.trim() ? hardware.data : null}
              isLoading={source.trim().length > 0 && hardware.isPending}
              error={source.trim() ? hardware.error : null}
              emptyMessage="Enter design YAML to size hardware and utility supply."
              ambientTempF={ambientTempF}
              onAmbientTempFChange={setAmbientTempF}
              voltageV={voltageV}
              onVoltageVChange={setVoltageV}
              phases={phases}
              onPhasesChange={setPhases}
            />
          )}

          {rightTab === "schedule" && <V2ScheduleView source={source} />}
        </section>
      </div>
    </main>
  );
}

export function DesignPage() {
  const { designId } = useParams({ from: "/designs/$designId" });
  const design = useDesign(designId);

  if (design.isPending) return <main className="page muted">Loading…</main>;
  if (design.isError) return <main className="page error">{design.error.message}</main>;
  const d = design.data;
  return <V2DesignView key={`${d.id}-${d.latest.number}`} design={d} />;
}
