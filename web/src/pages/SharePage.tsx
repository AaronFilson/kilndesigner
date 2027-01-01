// Read-only shared kiln snapshot and design viewer (/share?s=... and /share/$designId).
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";

import {
  api,
  downloadTextFile,
  fetchDesign,
  useCreateDesign,
  useStartBuild,
  useV2Bom,
  useV2Bricks,
  useV2Checks,
  useV2Engineering,
  useV2Geometry,
  useV2Hardware,
  useV2ResolvedCad,
  type V2Report,
} from "../api";
import { CadApproximationBanner } from "../components/CadApproximationBanner";
import { KilnDrawing2D } from "../components/KilnDrawing2D";
import { KilnViewer3D } from "../components/KilnViewer3D";
import { ErrorAlert } from "../components/Problems";
import { V2BomView } from "../components/V2BomView";
import { V2ChecksView } from "../components/V2ChecksView";
import { V2HardwareView } from "../components/V2HardwareView";
import { V2ReportView } from "../components/V2ReportView";
import { decodeShareSnapshot, encodeShareSnapshot, type ShareUnits } from "../share";
import { useUnits } from "../units";
import { clearPendingFork, NEW_DESIGN_DRAFT_KEY, savePendingFork } from "./NewDesign";

type ShareTab = "analysis" | "bom" | "checks" | "hardware";
type GeometryViewMode = "2d" | "3d" | "cad-3d" | "cad-sheet";

function ShareViewer({
  title,
  source,
  subtitle,
  unitsHint,
}: {
  title: string;
  source: string;
  subtitle?: string;
  unitsHint?: ShareUnits;
}) {
  const navigate = useNavigate();
  const createDesign = useCreateDesign();
  const startBuild = useStartBuild();
  const { setUnits } = useUnits();

  const [viewDim, setViewDim] = useState<GeometryViewMode>("2d");
  const [tab, setTab] = useState<ShareTab>("analysis");
  const [resolveOpen, setResolveOpen] = useState(false);
  const [showCourses, setShowCourses] = useState(false);
  const [ambientTempF, setAmbientTempF] = useState(40);
  const [voltageV, setVoltageV] = useState(240);
  const [phases, setPhases] = useState<1 | 3>(1);
  const [moisturePct, setMoisturePct] = useState(3);
  const [handoverTempC, setHandoverTempC] = useState(900);

  useEffect(() => {
    if (unitsHint) {
      setUnits(unitsHint);
    }
  }, [unitsHint, setUnits]);

  const editorSnapshotToken = useMemo(() => {
    try {
      return encodeShareSnapshot({
        name: title,
        source,
        ...(unitsHint ? { units: unitsHint } : {}),
      });
    } catch {
      return null;
    }
  }, [title, source, unitsHint]);

  const cadActive = viewDim === "cad-3d" || viewDim === "cad-sheet";
  const resolvedCad = useV2ResolvedCad(source, cadActive, 4.0);
  const geometry = useV2Geometry(source, !cadActive, true);
  const analysis = useQuery({
    queryKey: ["v2", "share-analysis", source, resolveOpen],
    enabled: tab === "analysis" && source.trim().length > 0,
    retry: false,
    queryFn: async ({ signal }): Promise<V2Report> => {
      const { data, error, response } = await api.POST("/api/v2/design", {
        body: { source, resolve: resolveOpen, run_firing: false },
        signal,
      });
      if (!data) {
        const detail = (error as { detail?: unknown } | undefined)?.detail;
        throw new Error(typeof detail === "string" ? detail : response.statusText);
      }
      return data as unknown as V2Report;
    },
  });
  const bom = useV2Bom(source, tab === "bom", resolveOpen);
  const bricks = useV2Bricks(source, tab === "bom" && showCourses, resolveOpen);
  const checks = useV2Checks(source, tab === "checks", resolveOpen);
  const engineering = useV2Engineering(source, {
    enabled: tab === "checks",
    resolve: resolveOpen,
    moisturePct,
    handoverTempC,
  });
  const hardware = useV2Hardware(source, {
    enabled: tab === "hardware",
    resolve: resolveOpen,
    ambientTempF,
    voltageV,
    phases,
  });

  const handleFork = () => {
    try {
      sessionStorage.setItem(NEW_DESIGN_DRAFT_KEY, source);
    } catch {
      // Ignore storage failures
    }
    savePendingFork(source);
    createDesign.reset();
    createDesign.mutate(
      { source },
      {
        onSuccess: (created) => {
          try {
            sessionStorage.removeItem(NEW_DESIGN_DRAFT_KEY);
          } catch {
            // Ignore storage failures
          }
          clearPendingFork();
          startBuild.mutate(created.latest.build_key);
          void navigate({ to: "/designs/$designId", params: { designId: created.id } });
        },
      },
    );
  };

  const handleDownloadYaml = () => {
    const slug =
      title
        .toLowerCase()
        .replace(/[^a-z0-9._-]+/g, "-")
        .replace(/^-+|-+$/g, "") || "shared-kiln";
    downloadTextFile(`${slug}.yaml`, source, "text/yaml;charset=utf-8");
  };

  return (
    <main className="page share-page">
      <div className="share-banner" role="region" aria-label="Share status">
        <div>
          <strong>Shared Read-Only Snapshot</strong>
          {subtitle ? <span className="muted"> · {subtitle}</span> : null}
          {unitsHint ? <span className="muted"> · Snapshot units: {unitsHint}</span> : null}
        </div>
        <div className="share-banner-actions">
          <button type="button" className="secondary" onClick={handleDownloadYaml}>
            Download YAML
          </button>
          {editorSnapshotToken && (
            <Link
              to="/designs/new"
              search={{ snapshot: editorSnapshotToken }}
              className="button secondary"
            >
              Open in Editor
            </Link>
          )}
          <button
            type="button"
            disabled={createDesign.isPending}
            onClick={handleFork}
          >
            {createDesign.isPending ? "Forking…" : "Fork to my designs"}
          </button>
        </div>
      </div>

      <header className="page-header">
        <h1>{title}</h1>
        <label className="inline-checkbox">
          <input
            type="checkbox"
            checked={resolveOpen}
            onChange={(e) => setResolveOpen(e.target.checked)}
          />{" "}
          Resolve open values
        </label>
        {resolveOpen && <span className="pill">Resolved defaults active</span>}
        <Link to="/reference" className="button secondary">
          Browse reference library
        </Link>
      </header>

      <ErrorAlert error={createDesign.error} />

      <section className="geometry-panel">
        <div className="geometry-header">
          <h2>
            {viewDim === "cad-3d"
              ? "Brick-by-Brick CAD (3D)"
              : viewDim === "cad-sheet"
                ? "Engineering Blueprint Sheet"
                : viewDim === "2d"
                  ? "2D Plan & Cross-Section"
                  : "3D Interactive Model"}
          </h2>
          <div className="tabs compact" role="group" aria-label="Geometry view">
            <button
              type="button"
              aria-pressed={viewDim === "2d"}
              className={`tab${viewDim === "2d" ? " active" : ""}`}
              onClick={() => setViewDim("2d")}
            >
              2D
            </button>
            <button
              type="button"
              aria-pressed={viewDim === "3d"}
              className={`tab${viewDim === "3d" ? " active" : ""}`}
              onClick={() => setViewDim("3d")}
            >
              3D
            </button>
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
                  Switch to 2D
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
                    alt={`Engineering blueprint sheet for ${title}`}
                    style={{ width: "100%", height: "auto", background: "#fff", borderRadius: "6px" }}
                  />
                )}
              </>
            )}
          </>
        ) : (
          <>
            {geometry.isLoading && <p className="muted">Updating geometry…</p>}
            {geometry.isError && (
              <p className="muted">Geometry unavailable: {geometry.error.message}</p>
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

      <div className="tabs" role="tablist" aria-label="Shared design outputs">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "analysis"}
          className={`tab${tab === "analysis" ? " active" : ""}`}
          onClick={() => setTab("analysis")}
        >
          Analysis
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "bom"}
          className={`tab${tab === "bom" ? " active" : ""}`}
          onClick={() => setTab("bom")}
        >
          BOM
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "checks"}
          className={`tab${tab === "checks" ? " active" : ""}`}
          onClick={() => setTab("checks")}
        >
          Checks
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "hardware"}
          className={`tab${tab === "hardware" ? " active" : ""}`}
          onClick={() => setTab("hardware")}
        >
          Hardware
        </button>
      </div>

      {tab === "analysis" && (
        <>
          {analysis.isPending && <p className="muted">Running analysis summary…</p>}
          {analysis.isError && <ErrorAlert error={analysis.error} />}
          {analysis.data && <V2ReportView report={analysis.data} />}
        </>
      )}

      {tab === "bom" &&
        (bom.isPending ? (
          <p className="muted">Computing Bill of Materials…</p>
        ) : bom.isError ? (
          <ErrorAlert error={bom.error} />
        ) : (
          <V2BomView
            bom={bom.data}
            source={source}
            slug={bom.data.id}
            bricks={bricks.data}
            bricksLoading={bricks.isPending}
            bricksError={bricks.error}
            showCourses={showCourses}
            onToggleCourses={() => setShowCourses((v) => !v)}
            resolve={resolveOpen}
          />
        ))}

      {tab === "checks" &&
        (checks.isPending ? (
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

      {tab === "hardware" && (
        <V2HardwareView
          hardware={hardware.data}
          isLoading={hardware.isPending}
          error={hardware.error}
          ambientTempF={ambientTempF}
          onAmbientTempFChange={setAmbientTempF}
          voltageV={voltageV}
          onVoltageVChange={setVoltageV}
          phases={phases}
          onPhasesChange={setPhases}
        />
      )}

      <aside className="safety-notice" role="note" aria-label="Safety and code compliance notice">
        <strong>Safety, Codes &amp; Refractory Handling Notice:</strong> These results are
        engineering estimates, not stamped drawings or code certifications. Verify structural
        stability, electrical wiring/NEC, gas piping and NFPA 54 / 58 / 86 venting, combustible
        clearances, and local permits with qualified professionals before building or firing. Use
        wet cutting or exhaust ventilation and NIOSH P100/N95 respirators when working with
        insulating firebrick, castables, or ceramic fiber.
      </aside>
    </main>
  );
}

/** Route component for `/share?s=<encodedSnapshot>`. */
export function ShareSnapshotPage() {
  const search = useSearch({ from: "/share" });
  const token = search.s ?? search.snapshot;

  if (!token) {
    return (
      <main className="page">
        <div className="share-banner">
          <strong>Shared Read-Only Snapshot</strong>
        </div>
        <h1>No shared snapshot provided</h1>
        <p className="muted">
          Add <code>?s=&lt;snapshot&gt;</code> or open a shared design URL.
        </p>
        <p>
          <Link to="/">Back to designs</Link>
        </p>
      </main>
    );
  }

  const decoded = decodeShareSnapshot(token);
  if (!decoded) {
    return (
      <main className="page">
        <div className="share-banner">
          <strong>Shared Read-Only Snapshot</strong>
        </div>
        <h1>Invalid share snapshot</h1>
        <p className="error" role="alert">
          This share link is malformed, corrupted, or exceeds the snapshot limit.
        </p>
        <p>
          <Link to="/">Back to designs</Link>
        </p>
      </main>
    );
  }

  return <ShareViewer title={decoded.name} source={decoded.source} unitsHint={decoded.units} />;
}

/** Route component for `/share/$designId` (with optional `?s=` snapshot override). */
export function ShareDesignPage() {
  const { designId } = useParams({ from: "/share/$designId" });
  const search = useSearch({ from: "/share/$designId" });
  const token = search.s ?? search.snapshot;

  const decoded = token ? decodeShareSnapshot(token) : null;
  const designQuery = useQuery({
    queryKey: ["share", "design", designId],
    enabled: !token,
    retry: false,
    queryFn: () => fetchDesign(designId),
  });

  if (token) {
    if (!decoded) {
      return (
        <main className="page">
          <div className="share-banner">
            <strong>Shared Read-Only Snapshot</strong>
          </div>
          <h1>Invalid share snapshot</h1>
          <p className="error" role="alert">
            This share link is malformed, corrupted, or exceeds the snapshot limit.
          </p>
          <p>
            <Link to="/">Back to designs</Link>
          </p>
        </main>
      );
    }
    return <ShareViewer title={decoded.name} source={decoded.source} unitsHint={decoded.units} />;
  }

  if (designQuery.isPending) {
    return <main className="page muted">Loading shared design…</main>;
  }
  if (designQuery.isError) {
    return (
      <main className="page">
        <div className="share-banner">
          <strong>Shared Read-Only Snapshot</strong>
        </div>
        <p className="error" role="alert">
          {designQuery.error.message}
        </p>
        <p>
          <Link to="/">Back to designs</Link>
        </p>
      </main>
    );
  }

  const d = designQuery.data;
  return (
    <ShareViewer
      title={d.name}
      source={d.latest.source}
      subtitle={`Version ${d.latest.number}`}
    />
  );
}
