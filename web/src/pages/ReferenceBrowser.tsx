import { useNavigate } from "@tanstack/react-router";
import { useMemo, useState } from "react";

import {
  checkV2Design,
  fetchV2CatalogItem,
  resolvedSheetSvgUrl,
  useCreateDesign,
  useLibrary,
  useStartBuild,
  useV2Bom,
  useV2Bricks,
  useV2Catalog,
  useV2Checks,
  useV2Design,
  useV2Engineering,
  useV2Geometry,
  useV2Hardware,
  useV2ReferenceFacts,
  useV2ResolvedDetail,
  useV2ResolvedMesh,
  useV2ResolvedModels,
  type V2CatalogEntry,
  type V2CheckResponse,
} from "../api";
import { KilnDrawing2D } from "../components/KilnDrawing2D";
import { KilnViewer3D } from "../components/KilnViewer3D";
import { LibraryDrawer } from "../components/LibraryDrawer";
import { ErrorAlert } from "../components/Problems";
import { V2BomView } from "../components/V2BomView";
import { V2ChecksView } from "../components/V2ChecksView";
import { V2HardwareView } from "../components/V2HardwareView";
import { V2ReportView } from "../components/V2ReportView";
import { V2ScheduleView } from "../components/V2ScheduleView";
import { YamlEditor } from "../components/YamlEditor";
import { buildSharePath } from "../share";
import { formatValue, useUnits } from "../units";
import { clearPendingFork, NEW_DESIGN_DRAFT_KEY, savePendingFork } from "./NewDesign";

type ReferenceTab = "catalog" | "library" | "cad";
type OutputTab = "analysis" | "bom" | "checks" | "hardware" | "schedule";
type CategoryFilter = "" | V2CatalogEntry["category"];
type GeometryViewMode = "2d" | "3d" | "cad-3d" | "cad-sheet";

const STARTER_YAML = "schema: 2\nmode: user\n";
const SYNTH_SEED_STORAGE_KEY = "kilndesigner.synthSeed";

const CATEGORY_LABELS: Record<V2CatalogEntry["category"], string> = {
  reference: "Reference kilns",
  template: "Templates",
  user: "User examples",
};

function uniqueSorted(values: Iterable<string>): string[] {
  return [...new Set(values)].sort((a, b) => a.localeCompare(b));
}

function matchesCatalog(
  item: V2CatalogEntry,
  query: string,
  category: CategoryFilter,
  fuel: string,
  roof: string,
): boolean {
  if (category && item.category !== category) return false;
  if (fuel && !item.fuels.includes(fuel)) return false;
  if (roof && !item.roof_forms.includes(roof)) return false;
  if (!query) return true;
  const q = query.toLowerCase();
  return (
    item.id.toLowerCase().includes(q) ||
    item.name.toLowerCase().includes(q) ||
    item.category.toLowerCase().includes(q) ||
    (item.target_cone?.toLowerCase().includes(q) ?? false) ||
    item.fuels.some((f) => f.toLowerCase().includes(q)) ||
    item.roof_forms.some((r) => r.toLowerCase().includes(q))
  );
}

function LibraryPanel() {
  const lib = useLibrary();
  if (lib.isPending) return <p className="muted">Loading…</p>;
  if (lib.isError) return <p className="error">{lib.error.message}</p>;
  return <LibraryDrawer library={lib.data} />;
}

function ResolvedCadPanel({
  selectedModelId,
  onSelectModel,
}: {
  selectedModelId: string | null;
  onSelectModel: (id: string) => void;
}) {
  const list = useV2ResolvedModels(true);
  const { units } = useUnits();
  const [cadQuery, setCadQuery] = useState("");
  const [cadKind, setCadKind] = useState("");

  const items = list.data ?? [];
  const cadKinds = uniqueSorted(items.map((it) => it.kind));
  const trimmedCadQuery = cadQuery.trim().toLowerCase();
  const filteredItems = items.filter((it) => {
    if (cadKind && it.kind !== cadKind) return false;
    if (!trimmedCadQuery) return true;
    return (
      it.id.toLowerCase().includes(trimmedCadQuery) ||
      it.name.toLowerCase().includes(trimmedCadQuery) ||
      it.kind.toLowerCase().includes(trimmedCadQuery) ||
      (it.design2_id?.toLowerCase().includes(trimmedCadQuery) ?? false)
    );
  });

  const activeId = selectedModelId ?? filteredItems[0]?.id ?? items[0]?.id ?? null;
  const detail = useV2ResolvedDetail(activeId, activeId !== null);
  const mesh = useV2ResolvedMesh(activeId, activeId !== null, 4.0);

  if (list.isPending) return <p className="muted">Loading Brick-by-Brick CAD catalog…</p>;
  if (list.isError) return <ErrorAlert error={list.error} />;

  return (
    <div className="split">
      <section>
        <h2>OpenCascade Brick-by-Brick Models (schema: 3)</h2>
        <p className="guide-note">
          Each resolved CAD kiln pairs every brick, arch course, steel frame, and opening dimension
          with its primary printed source or labelled engineering choice.
        </p>
        <div className="catalog-filters">
          <input
            type="search"
            aria-label="Search Brick-by-Brick CAD"
            placeholder="Search Brick-by-Brick CAD…"
            value={cadQuery}
            onChange={(e) => setCadQuery(e.target.value)}
          />
          <select
            aria-label="Kiln kind"
            value={cadKind}
            onChange={(e) => setCadKind(e.target.value)}
          >
            <option value="">All kinds</option>
            {cadKinds.map((kind) => (
              <option key={kind} value={kind}>
                {kind}
              </option>
            ))}
          </select>
        </div>
        {filteredItems.length === 0 ? (
          <p className="muted">No matching Brick-by-Brick CAD models.</p>
        ) : (
          <ul className="design-list catalog-list">
            {filteredItems.map((item) => (
              <li key={item.id}>
                <div>
                  <button
                    type="button"
                    className="link"
                    onClick={() => onSelectModel(item.id)}
                  >
                    {item.name}
                  </button>
                  <div className="catalog-meta">
                    <span className="pill">{item.kind}</span>
                    <span className="pill">{item.value_count} ledger values</span>
                    {item.design2_id && <span className="pill">ref: {item.design2_id}</span>}
                  </div>
                </div>
                <code>{item.id}</code>
              </li>
            ))}
          </ul>
        )}

        {detail.isPending && <p className="muted">Loading solid summary…</p>}
        {detail.data && (
          <div className="report" style={{ marginTop: "1rem" }}>
            <h3>
              {detail.data.name} — Solid Summary ({detail.data.part_count} parts)
            </h3>
            <dl className="rows">
              <div>
                <dt>Total volume</dt>
                <dd>{formatValue(detail.data.total_volume_m3, "m³", units)}</dd>
              </div>
              {Object.entries(detail.data.counts_by_kind).map(([kind, count]) => (
                <div key={kind}>
                  <dt>{kind}</dt>
                  <dd>
                    {count} parts ({formatValue(detail.data.volumes_by_kind_m3[kind] ?? 0, "m³", units)})
                  </dd>
                </div>
              ))}
            </dl>
            <details className="working">
              <summary>Show {detail.data.values.length} sourced/chosen ledger values</summary>
              <table>
                <thead>
                  <tr>
                    <th>Path</th>
                    <th>Value</th>
                    <th>Basis</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.data.values.map((v) => (
                    <tr key={v.path}>
                      <td><code>{v.path}</code></td>
                      <td>{v.value}</td>
                      <td className="muted">
                        {v.source ? `source: ${v.source}` : `choice: ${v.choice ?? ""}`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </div>
        )}
      </section>

      <section>
        <ErrorAlert error={detail.error ?? mesh.error} />
        {mesh.isPending && <p className="muted">Tessellating B-rep bricks…</p>}
        {mesh.data && <KilnViewer3D resolvedMesh={mesh.data} />}
        {activeId && (
          <section className="geometry-panel" style={{ marginTop: "1rem" }}>
            <h3>Orthographic Architectural Sheet (SVG)</h3>
            <img
              src={resolvedSheetSvgUrl(activeId)}
              alt={`Architectural cut sheet for ${activeId}`}
              style={{ width: "100%", height: "auto", background: "#fff", borderRadius: "6px" }}
            />
          </section>
        )}
      </section>
    </div>
  );
}

/** Browse the design2 kiln catalog and materials/burners library, with live 2D preview and Engine v2 workbench. */
export function ReferenceBrowser() {
  const { units } = useUnits();
  const catalog = useV2Catalog();
  const design = useV2Design();
  const create = useCreateDesign();
  const build = useStartBuild();
  const navigate = useNavigate();

  const [activeTab, setActiveTab] = useState<ReferenceTab>("catalog");
  const [outputTab, setOutputTab] = useState<OutputTab>("analysis");
  const [viewDim, setViewDim] = useState<GeometryViewMode | null>(null);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<CategoryFilter>("");
  const [fuel, setFuel] = useState("");
  const [roof, setRoof] = useState("");

  const [source, setSource] = useState(STARTER_YAML);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedCategory, setSelectedCategory] = useState<V2CatalogEntry["category"] | null>(null);
  const [selectedName, setSelectedName] = useState("Reference kiln");
  const [selectedCadId, setSelectedCadId] = useState<string | null>(null);
  const [selectedInlineCadId, setSelectedInlineCadId] = useState<string | null>(null);
  const [resolveGaps, setResolveGaps] = useState(false);
  const [completeDrawing, setCompleteDrawing] = useState(true);
  const effectiveDrawingResolve = resolveGaps || completeDrawing;
  const [runFiring, setRunFiring] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<V2CheckResponse | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [shareNotice, setShareNotice] = useState<{ status: string; url?: string } | null>(null);
  const [showCourses, setShowCourses] = useState(false);
  const [ambientTempF, setAmbientTempF] = useState(40);
  const [voltageV, setVoltageV] = useState(240);
  const [phases, setPhases] = useState<1 | 3>(1);
  const [moisturePct, setMoisturePct] = useState(3);
  const [handoverTempC, setHandoverTempC] = useState(900);

  const referenceFacts = useV2ReferenceFacts(
    selectedId,
    selectedId !== null && (selectedCategory === "reference" || selectedCategory === "user"),
  );
  const linkedCadIds = useMemo(
    () => referenceFacts.data?.resolved_cad_ids ?? [],
    [referenceFacts.data?.resolved_cad_ids],
  );
  const linkedCadId = useMemo(() => {
    if (selectedInlineCadId && linkedCadIds.includes(selectedInlineCadId)) {
      return selectedInlineCadId;
    }
    return linkedCadIds[0] ?? null;
  }, [linkedCadIds, selectedInlineCadId]);
  const checkingReferenceLink =
    selectedId !== null &&
    (selectedCategory === "reference" || selectedCategory === "user") &&
    referenceFacts.isPending;
  // Empty starter has no chamber; skip procedural /api/v2/geometry whenever schema-3 CAD exists
  const geometry = useV2Geometry(
    source,
    source !== STARTER_YAML && linkedCadId === null && !checkingReferenceLink,
    effectiveDrawingResolve,
  );
  const activeViewDim: GeometryViewMode = useMemo(() => {
    if (linkedCadId !== null) {
      return viewDim === "cad-sheet" ? "cad-sheet" : "cad-3d";
    }
    return viewDim === "3d" ? "3d" : "2d";
  }, [viewDim, linkedCadId]);
  const inlineCadMesh = useV2ResolvedMesh(
    linkedCadId,
    linkedCadId !== null && activeViewDim === "cad-3d",
    4.0,
  );
  const bom = useV2Bom(source, outputTab === "bom", resolveGaps);
  const bricks = useV2Bricks(source, outputTab === "bom" && showCourses, resolveGaps);
  const checks = useV2Checks(source, outputTab === "checks", resolveGaps);
  const engineering = useV2Engineering(source, {
    enabled: outputTab === "checks",
    resolve: resolveGaps,
    moisturePct,
    handoverTempC,
  });
  const hardware = useV2Hardware(source, {
    enabled: outputTab === "hardware",
    resolve: resolveGaps,
    ambientTempF,
    voltageV,
    phases,
  });

  const fuels = useMemo(
    () => uniqueSorted((catalog.data ?? []).flatMap((item) => item.fuels)),
    [catalog.data],
  );
  const roofs = useMemo(
    () => uniqueSorted((catalog.data ?? []).flatMap((item) => item.roof_forms)),
    [catalog.data],
  );
  const filtered = useMemo(() => {
    const trimmed = query.trim();
    return (catalog.data ?? []).filter((item) =>
      matchesCatalog(item, trimmed, category, fuel, roof),
    );
  }, [catalog.data, query, category, fuel, roof]);

  const busy = checking || design.isPending || create.isPending || loadingId !== null;
  const activeError = checkError ?? design.error ?? create.error ?? loadError;

  const clearTransientState = () => {
    setCheckError(null);
    setLoadError(null);
    create.reset();
    design.reset();
  };

  const onCheck = async () => {
    setChecking(true);
    clearTransientState();
    try {
      const result = await checkV2Design({ source });
      setCheckResult(result);
    } catch (err) {
      setCheckResult(null);
      setCheckError(err);
    } finally {
      setChecking(false);
    }
  };

  const onAnalyze = () => {
    clearTransientState();
    setOutputTab("analysis");
    design.mutate({
      source,
      ...(runFiring ? { run_firing: true } : {}),
      ...(resolveGaps ? { resolve: true } : {}),
    });
  };

  const onResolveAnalyze = () => {
    clearTransientState();
    setResolveGaps(true);
    setOutputTab("analysis");
    design.mutate({
      source,
      resolve: true,
      ...(runFiring ? { run_firing: true } : {}),
    });
  };

  const onDesignSimilar = () => {
    const entry = catalog.data?.find((c) => c.id === selectedId);
    const fuelRaw = entry?.fuels[0] ?? "propane";
    const mappedFuel =
      fuelRaw === "electric" || fuelRaw === "wood" || fuelRaw === "oil"
        ? fuelRaw
        : fuelRaw === "natural-gas"
          ? "natural_gas"
          : "propane";
    const roofRaw = entry?.roof_forms[0] ?? "";
    const mappedRoof =
      roofRaw === "dome" || roofRaw === "flat" || roofRaw === "vault" ? roofRaw : "auto";
    try {
      sessionStorage.setItem(
        SYNTH_SEED_STORAGE_KEY,
        JSON.stringify({
          name: `${selectedName} Derivative`,
          target_cone: entry?.target_cone ?? "10",
          fuel_kind: mappedFuel,
          roof_preference: mappedRoof,
        }),
      );
    } catch {
      // Ignore storage failures
    }
    void navigate({ to: "/designs/new" });
  };

  const onFork = () => {
    clearTransientState();
    try {
      sessionStorage.setItem(NEW_DESIGN_DRAFT_KEY, source);
    } catch {
      // Ignore storage failures
    }
    savePendingFork(source);
    create.mutate(
      { source },
      {
        onSuccess: (saved) => {
          try {
            sessionStorage.removeItem(NEW_DESIGN_DRAFT_KEY);
          } catch {
            // Ignore storage failures
          }
          clearPendingFork();
          build.mutate(saved.latest.build_key);
          void navigate({ to: "/designs/$designId", params: { designId: saved.id } });
        },
      },
    );
  };

  const onSelectItem = async (itemId: string) => {
    setLoadingId(itemId);
    setCheckResult(null);
    clearTransientState();
    try {
      const detail = await fetchV2CatalogItem(itemId);
      setSelectedId(detail.id);
      setSelectedCategory(detail.category);
      setSelectedName(detail.name);
      setSource(detail.source);
      setSelectedInlineCadId(null);
      setViewDim(null);
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoadingId(null);
    }
  };

  const onCopyShareLink = async () => {
    setLoadError(null);
    try {
      const name = checkResult?.name || design.data?.name || selectedName;
      const sharePath = buildSharePath(null, { name, source, units });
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
      setLoadError(err);
    }
  };

  return (
    <main className="page">
      <header className="page-header">
        <h1>Reference &amp; Library</h1>
        <span className="muted">Published kilns, and the materials, alloys, burners and cones</span>
      </header>
      <p className="guide-note">
        Kilns transcribed from published plans and books, to study or to start your own from.
        Pick one to see its drawing, then press Analyze. Most leave values open, because their
        sources do, and the analysis lists them.
      </p>

      <div className="tabs" role="tablist" aria-label="Reference sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "catalog"}
          className={`tab${activeTab === "catalog" ? " active" : ""}`}
          onClick={() => setActiveTab("catalog")}
        >
          Kiln Catalog
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "library"}
          className={`tab${activeTab === "library" ? " active" : ""}`}
          onClick={() => setActiveTab("library")}
        >
          Materials &amp; Burners Library
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "cad"}
          className={`tab${activeTab === "cad" ? " active" : ""}`}
          onClick={() => setActiveTab("cad")}
        >
          Brick-by-Brick CAD (schema: 3)
        </button>
      </div>

      {activeTab === "library" ? (
        <LibraryPanel />
      ) : activeTab === "cad" ? (
        <ResolvedCadPanel
          selectedModelId={selectedCadId}
          onSelectModel={(id) => setSelectedCadId(id)}
        />
      ) : (
        <div className="split">
          <section>
            <div className="catalog-filters">
              <input
                type="search"
                aria-label="Search catalog"
                placeholder="Search catalog…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <select
                aria-label="Category"
                value={category}
                onChange={(e) => setCategory(e.target.value as CategoryFilter)}
              >
                <option value="">All categories</option>
                <option value="reference">{CATEGORY_LABELS.reference}</option>
                <option value="template">{CATEGORY_LABELS.template}</option>
                <option value="user">{CATEGORY_LABELS.user}</option>
              </select>
              <select aria-label="Fuel" value={fuel} onChange={(e) => setFuel(e.target.value)}>
                <option value="">All fuels</option>
                {fuels.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
              <select aria-label="Roof form" value={roof} onChange={(e) => setRoof(e.target.value)}>
                <option value="">All roof forms</option>
                {roofs.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>

            {catalog.isPending && <p className="muted">Loading…</p>}
            {catalog.isError && <p className="error">{catalog.error.message}</p>}
            {catalog.data && filtered.length === 0 && (
              <p className="muted">No matching catalog entries.</p>
            )}
            {filtered.length > 0 && (
              <ul className="design-list catalog-list">
                {filtered.map((item) => (
                  <li key={item.id}>
                    <div>
                      <button
                        type="button"
                        className="link"
                        disabled={busy}
                        onClick={() => void onSelectItem(item.id)}
                      >
                        {item.name}
                      </button>
                      <div className="catalog-meta">
                        <span className="pill">{item.category}</span>
                        {item.target_cone && <span className="pill">cone {item.target_cone}</span>}
                        {item.fuels.map((f) => (
                          <span key={f} className="pill">
                            {f}
                          </span>
                        ))}
                        {item.roof_forms.map((r) => (
                          <span key={r} className="pill">
                            {r}
                          </span>
                        ))}
                      </div>
                    </div>
                    <span>
                      {loadingId === item.id && <span className="muted">Loading… </span>}
                      <code>{item.id}</code>
                    </span>
                  </li>
                ))}
              </ul>
            )}

            <div className="toolbar" style={{ marginTop: "1rem" }}>
              <strong>Design file (YAML)</strong>
              <label className="v2-toggle">
                <input
                  type="checkbox"
                  checked={resolveGaps}
                  disabled={busy}
                  onChange={(e) => setResolveGaps(e.target.checked)}
                />{" "}
                Resolve open values
              </label>
              <label className="v2-toggle">
                <input
                  type="checkbox"
                  checked={runFiring}
                  disabled={busy}
                  onChange={(e) => setRunFiring(e.target.checked)}
                />{" "}
                Run transient firing
              </label>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => void onCheck()}
              >
                {checking ? "Checking…" : "Check"}
              </button>
              <button type="button" disabled={busy} onClick={onAnalyze}>
                {design.isPending ? "Analyzing…" : "Analyze"}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy || source === STARTER_YAML}
                onClick={onResolveAnalyze}
              >
                Resolve &amp; Run
              </button>
              {selectedId && (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={onDesignSimilar}
                >
                  Design similar kiln
                </button>
              )}
              <button type="button" className="secondary" disabled={busy} onClick={onFork}>
                {create.isPending ? "Forking…" : "Fork into my designs"}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => void onCopyShareLink()}
              >
                Copy share link
              </button>
            </div>
            <ErrorAlert error={activeError} />
            {shareNotice && (
              <p className="muted share-notice" role="status">
                {shareNotice.status}{" "}
                {shareNotice.url && <code>{shareNotice.url}</code>}
              </p>
            )}
            <YamlEditor value={source} onChange={setSource} />
          </section>

          <section>
            {(linkedCadId !== null || geometry.data) && (
              <section className="geometry-panel">
                <div className="geometry-header">
                  <h2>
                    {activeViewDim === "2d"
                      ? "2D Plan & Cross-Section"
                      : activeViewDim === "3d"
                        ? "3D Interactive Model"
                        : activeViewDim === "cad-3d"
                          ? `Brick CAD 3D (${linkedCadId})`
                          : `Orthographic CAD Sheet (${linkedCadId})`}
                  </h2>
                  <div className="tabs compact" role="group" aria-label="Geometry view">
                    {linkedCadId !== null ? (
                      <>
                        {linkedCadIds.length > 1 && (
                          <div className="tabs compact" role="group" aria-label="CAD model variant">
                            {linkedCadIds.map((cadId) => (
                              <button
                                key={cadId}
                                type="button"
                                aria-pressed={linkedCadId === cadId}
                                className={`tab${linkedCadId === cadId ? " active" : ""}`}
                                onClick={() => setSelectedInlineCadId(cadId)}
                              >
                                {cadId}
                              </button>
                            ))}
                          </div>
                        )}
                        <button
                          type="button"
                          aria-pressed={activeViewDim === "cad-3d"}
                          className={`tab${activeViewDim === "cad-3d" ? " active" : ""}`}
                          onClick={() => setViewDim("cad-3d")}
                        >
                          Brick CAD 3D
                        </button>
                        <button
                          type="button"
                          aria-pressed={activeViewDim === "cad-sheet"}
                          className={`tab${activeViewDim === "cad-sheet" ? " active" : ""}`}
                          onClick={() => setViewDim("cad-sheet")}
                        >
                          CAD Sheet
                        </button>
                      </>
                    ) : (
                      <>
                        <label className="v2-toggle" style={{ marginRight: "0.5rem" }}>
                          <input
                            type="checkbox"
                            checked={effectiveDrawingResolve}
                            disabled={resolveGaps}
                            onChange={(e) => setCompleteDrawing(e.target.checked)}
                          />{" "}
                          Complete unprinted parts (*)
                        </label>
                        <button
                          type="button"
                          aria-pressed={activeViewDim === "2d"}
                          className={`tab${activeViewDim === "2d" ? " active" : ""}`}
                          onClick={() => setViewDim("2d")}
                        >
                          2D
                        </button>
                        <button
                          type="button"
                          aria-pressed={activeViewDim === "3d"}
                          className={`tab${activeViewDim === "3d" ? " active" : ""}`}
                          onClick={() => setViewDim("3d")}
                        >
                          3D
                        </button>
                      </>
                    )}
                  </div>
                </div>
                {activeViewDim === "cad-3d" ? (
                  inlineCadMesh.isPending ? (
                    <p className="muted">Tessellating B-rep bricks…</p>
                  ) : inlineCadMesh.isError ? (
                    <ErrorAlert error={inlineCadMesh.error} />
                  ) : inlineCadMesh.data ? (
                    <KilnViewer3D resolvedMesh={inlineCadMesh.data} />
                  ) : null
                ) : activeViewDim === "cad-sheet" && linkedCadId ? (
                  <img
                    src={resolvedSheetSvgUrl(linkedCadId)}
                    alt={`Architectural cut sheet for ${linkedCadId}`}
                    style={{ width: "100%", height: "auto", background: "#fff", borderRadius: "6px" }}
                  />
                ) : geometry.data ? (
                  activeViewDim === "2d" ? (
                    <KilnDrawing2D preview={geometry.data} />
                  ) : (
                    <KilnViewer3D preview={geometry.data} />
                  )
                ) : null}
              </section>
            )}

            {referenceFacts.data && (
              <section className="report" style={{ marginBottom: "1rem" }}>
                <h3>Published Source &amp; Printed Facts</h3>
                <p className="muted">{referenceFacts.data.citation}</p>
                {referenceFacts.data.resolved_cad_ids.length > 0 && (
                  <div className="toolbar" style={{ marginBottom: "0.5rem" }}>
                    <span className="muted">Brick-by-brick CAD:</span>
                    {referenceFacts.data.resolved_cad_ids.map((cadId) => (
                      <button
                        key={cadId}
                        type="button"
                        className="secondary"
                        onClick={() => {
                          setSelectedCadId(cadId);
                          setActiveTab("cad");
                        }}
                      >
                        Open CAD ({cadId})
                      </button>
                    ))}
                  </div>
                )}
                <details className="working">
                  <summary>
                    Show {Object.keys(referenceFacts.data.facts).length} printed reference facts
                  </summary>
                  <dl className="rows">
                    {Object.entries(referenceFacts.data.facts).map(([k, f]) => (
                      <div key={k}>
                        <dt><code>{k}</code></dt>
                        <dd>
                          {f.value !== null && f.value !== undefined ? JSON.stringify(f.value) : ""}
                          {f.unit ? ` ${f.unit}` : ""}
                          {f.note ? ` — ${f.note}` : ""}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </details>
              </section>
            )}

            {checkResult && (
              <div className="report v2-check-summary">
                <section>
                  <h3>Check summary</h3>
                  <dl className="rows">
                    <div>
                      <dt>ID</dt>
                      <dd>{checkResult.id}</dd>
                    </div>
                    <div>
                      <dt>Name</dt>
                      <dd>{checkResult.name}</dd>
                    </div>
                    <div>
                      <dt>Mode</dt>
                      <dd>{checkResult.mode}</dd>
                    </div>
                    <div>
                      <dt>Target cone</dt>
                      <dd>{checkResult.target_cone ?? "None"}</dd>
                    </div>
                    <div>
                      <dt>Chambers</dt>
                      <dd>{checkResult.chambers.join(", ") || "None"}</dd>
                    </div>
                    <div>
                      <dt>Roofs</dt>
                      <dd>{checkResult.roofs.join(", ") || "None"}</dd>
                    </div>
                    <div>
                      <dt>Fuels</dt>
                      <dd>{checkResult.fuels.join(", ") || "None"}</dd>
                    </div>
                  </dl>
                  <h4>Missing</h4>
                  {checkResult.missing.length === 0 ? (
                    <p className="muted">None.</p>
                  ) : (
                    <ul className="v2-missing">
                      {checkResult.missing.map((item, i) => (
                        <li key={`${item.path}-${i}`}>
                          <code>{item.path}</code> — {item.reason}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            )}

            <div className="tabs" role="tablist" aria-label="Reference outputs">
              <button
                type="button"
                role="tab"
                aria-selected={outputTab === "analysis"}
                className={`tab${outputTab === "analysis" ? " active" : ""}`}
                onClick={() => setOutputTab("analysis")}
              >
                Analysis
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={outputTab === "bom"}
                className={`tab${outputTab === "bom" ? " active" : ""}`}
                onClick={() => setOutputTab("bom")}
              >
                BOM &amp; Build Plan
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={outputTab === "checks"}
                className={`tab${outputTab === "checks" ? " active" : ""}`}
                onClick={() => setOutputTab("checks")}
              >
                Checks
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={outputTab === "hardware"}
                className={`tab${outputTab === "hardware" ? " active" : ""}`}
                onClick={() => setOutputTab("hardware")}
              >
                Hardware &amp; Supply
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={outputTab === "schedule"}
                className={`tab${outputTab === "schedule" ? " active" : ""}`}
                onClick={() => setOutputTab("schedule")}
              >
                Schedule &amp; Furniture
              </button>
            </div>

            {outputTab === "analysis" && (
              <>
                {design.data && <V2ReportView report={design.data} />}
                {!geometry.data && !checkResult && !design.data && (
                  <p className="muted">
                    Pick a kiln from the list on the left. Its drawing appears here; Check reads
                    the design, and Analyze works out the roof and the heat.
                  </p>
                )}
              </>
            )}

            {outputTab === "bom" &&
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
                  slug={bom.data.id}
                  bricks={bricks.data}
                  bricksLoading={bricks.isPending}
                  bricksError={bricks.error}
                  showCourses={showCourses}
                  onToggleCourses={() => setShowCourses((v) => !v)}
                  resolve={effectiveDrawingResolve}
                />
              ))}

            {outputTab === "checks" &&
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

            {outputTab === "hardware" && (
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

            {outputTab === "schedule" && <V2ScheduleView source={source} resolve={resolveGaps} />}
          </section>
        </div>
      )}
    </main>
  );
}
