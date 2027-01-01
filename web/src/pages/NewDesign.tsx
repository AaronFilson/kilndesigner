import type { V2CatalogEntry, V2CheckResponse } from "@kilndesigner/api-client";
import { useLocation, useNavigate } from "@tanstack/react-router";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  checkV2Design,
  downloadTextFile,
  fetchV2CatalogItem,
  useAuthSession,
  useCreateDesign,
  useLibrary,
  useStartBuild,
  useV2Catalog,
  useV2Geometry,
  useV2ResolvedCad,
} from "../api";
import { CadApproximationBanner } from "../components/CadApproximationBanner";
import { KilnDrawing2D } from "../components/KilnDrawing2D";
import { KilnFormEditor } from "../components/KilnFormEditor";
import { KilnSynthesizer, type SynthesizerSeed } from "../components/KilnSynthesizer";
import { KilnViewer3D } from "../components/KilnViewer3D";
import { KilnWizard } from "../components/KilnWizard";
import { LibraryDrawer } from "../components/LibraryDrawer";
import { ErrorAlert, where } from "../components/Problems";
import { QuickEditBar } from "../components/QuickEditBar";
import { YamlEditor } from "../components/YamlEditor";
import { buildSharePath, parseShareFromSearch } from "../share";
import { coneLabel, leftOpenText, useUnits } from "../units";
import { appendSnippet } from "../yamlQuickEdit";

type CategoryTab = "template" | "reference" | "user" | "all" | "scratch" | "spec";
type EditorMode = "yaml" | "form";
type PreviewMode = "2d" | "cad-3d" | "cad-sheet";

const SYNTH_SEED_STORAGE_KEY = "kilndesigner.synthSeed";
export const NEW_DESIGN_DRAFT_KEY = "kilndesigner.newDesignDraft.v1";
export const PENDING_FORK_KEY = "kilndesigner.pendingFork.v1";
const PENDING_FORK_TTL_MS = 30 * 60 * 1000;

function readStoredDraft(): string | null {
  try {
    const raw = sessionStorage.getItem(NEW_DESIGN_DRAFT_KEY);
    return raw && raw.trim().length > 0 ? raw : null;
  } catch {
    return null;
  }
}

function saveStoredDraft(value: string | null): void {
  try {
    if (value && value.trim().length > 0) {
      sessionStorage.setItem(NEW_DESIGN_DRAFT_KEY, value);
    } else {
      sessionStorage.removeItem(NEW_DESIGN_DRAFT_KEY);
    }
  } catch {
    // Ignore storage failures
  }
}

export function savePendingFork(source: string): void {
  try {
    if (source.trim().length > 0) {
      localStorage.setItem(PENDING_FORK_KEY, JSON.stringify({ source, savedAt: Date.now() }));
    }
  } catch {
    // Ignore storage failures
  }
}

export function clearPendingFork(): void {
  try {
    localStorage.removeItem(PENDING_FORK_KEY);
  } catch {
    // Ignore storage failures
  }
}

export function consumePendingFork(now: number = Date.now()): string | null {
  try {
    const raw = localStorage.getItem(PENDING_FORK_KEY);
    if (!raw) return null;
    localStorage.removeItem(PENDING_FORK_KEY);
    const parsed = JSON.parse(raw) as { source?: unknown; savedAt?: unknown };
    if (
      typeof parsed.source === "string" &&
      parsed.source.trim().length > 0 &&
      typeof parsed.savedAt === "number" &&
      now - parsed.savedAt >= 0 &&
      now - parsed.savedAt <= PENDING_FORK_TTL_MS
    ) {
      return parsed.source;
    }
    return null;
  } catch {
    return null;
  }
}

function readInitialSynthSeed(): SynthesizerSeed | null {
  try {
    const raw = sessionStorage.getItem(SYNTH_SEED_STORAGE_KEY);
    if (!raw) return null;
    sessionStorage.removeItem(SYNTH_SEED_STORAGE_KEY);
    return JSON.parse(raw) as SynthesizerSeed;
  } catch {
    return null;
  }
}

// The builder comes first and is where a visitor lands: it gives the fullest result, and a
// transcribed kiln can leave hundreds of values open.
const CATEGORIES: [CategoryTab, string][] = [
  ["scratch", "Build from scratch"],
  ["spec", "Design from Spec"],
  ["template", "Templates"],
  ["user", "User examples"],
  ["reference", "Reference kilns"],
  ["all", "All"],
];

const CATEGORY_NOTES: Record<CategoryTab, string> = {
  scratch:
    "The quickest way to a full result: pick a shape, set the size and the walls, and choose the fuel. Everything can be changed afterwards.",
  spec:
    "State your target ware volume, cone, fuel, and atmosphere to synthesize a standing, firable design backed by the 52 published reference kilns.",
  template:
    "Starters to change into your own kiln. The first six give drawings and a bill of materials as they stand; the others follow published kilns and leave more open, and each report lists what is missing.",
  user: "Worked examples: whole designs with few values left open.",
  reference:
    "Kilns transcribed from published plans and books, to study. Most leave many values open, because their sources do, and each report lists them.",
  all: "Every starter, example and published kiln.",
};

// The templates that draw, count their bricks and price them as they stand (looked at one by
// one on 2026-12-10). They lead the Templates tab; the rest follow in the catalog's order.
const FIRST_STARTERS = [
  "template-catenary-gas",
  "template-dome-castable",
  "template-gas-crossdraft",
  "template-electric-front-loader",
  "template-hybrid-crossdraft",
  "template-wood-fast-fire",
];

function starterRank(item: V2CatalogEntry): number {
  const at = FIRST_STARTERS.indexOf(item.id);
  return at === -1 ? FIRST_STARTERS.length : at;
}

/** A card's second line: what heats the kiln, how hot it fires, how many chambers. */
function cardDetail(item: V2CatalogEntry, showCategory: boolean): string {
  const parts: string[] = showCategory ? [item.category] : [];
  if (item.fuels.length > 0) parts.push(item.fuels.join(", "));
  if (item.target_cone) parts.push(coneLabel(item.target_cone));
  parts.push(`${item.chamber_count} ${item.chamber_count === 1 ? "chamber" : "chambers"}`);
  return parts.join(" · ");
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

/** Start from the unified v2 catalog (templates, reference kilns, user examples) or a YAML file. */
export function NewDesign() {
  const catalog = useV2Catalog();
  const library = useLibrary();
  const create = useCreateDesign();
  const build = useStartBuild();
  const navigate = useNavigate();
  const location = useLocation();

  const session = useAuthSession();
  const savingNeedsAccount = (session.data?.auth_required ?? false) && !session.data?.user;
  const { units, setUnits } = useUnits();

  const [initialShare] = useState(() =>
    parseShareFromSearch(location.searchStr || window.location.search),
  );
  const [synthSeed] = useState<SynthesizerSeed | null>(() => readInitialSynthSeed());
  const [category, setCategory] = useState<CategoryTab>(() => (synthSeed ? "spec" : "scratch"));
  const [editorMode, setEditorMode] = useState<EditorMode>("yaml");
  const [query, setQuery] = useState("");
  const [fuelFilter, setFuelFilter] = useState("");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [source, setSource] = useState<string | null>(() => {
    if (initialShare?.source) return initialShare.source;
    if (synthSeed) return null;
    const stored = readStoredDraft();
    if (stored) return stored;
    const forked = consumePendingFork();
    if (forked) {
      saveStoredDraft(forked);
      return forked;
    }
    return null;
  });
  const skipEmptySynthMountRef = useRef(Boolean(synthSeed));
  const [cadSource, setCadSource] = useState<string | null>(() => source);
  const [loadingItem, setLoadingItem] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [shareNotice, setShareNotice] = useState<{ status: string; url?: string } | null>(null);

  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<V2CheckResponse | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);
  const [previewMode, setPreviewMode] = useState<PreviewMode>("2d");

  const updateSource = (next: string | null | ((prev: string | null) => string | null)) => {
    setCheckResult(null);
    setCheckError(null);
    setSource(next);
  };

  useEffect(() => {
    if (initialShare?.units) {
      setUnits(initialShare.units);
    }
  }, [initialShare, setUnits]);

  useEffect(() => {
    if (skipEmptySynthMountRef.current && source === null) {
      return;
    }
    skipEmptySynthMountRef.current = false;
    saveStoredDraft(source);
  }, [source]);

  useEffect(() => {
    if (source === cadSource) return;
    if (source === null || cadSource === null) {
      setCadSource(source);
      return;
    }
    const timer = window.setTimeout(() => setCadSource(source), 500);
    return () => window.clearTimeout(timer);
  }, [source, cadSource]);

  const geom = useV2Geometry(source, previewMode === "2d", true);
  const resolvedCad = useV2ResolvedCad(cadSource, previewMode !== "2d", 4.0);

  const fuels = useMemo(() => {
    const set = new Set<string>();
    for (const item of catalog.data ?? []) {
      for (const f of item.fuels) set.add(f);
    }
    return [...set].sort();
  }, [catalog.data]);

  const filteredCatalog = useMemo(() => {
    const q = query.trim().toLowerCase();
    const listed =
      category === "template"
        ? [...(catalog.data ?? [])].sort((a, b) => starterRank(a) - starterRank(b))
        : (catalog.data ?? []);
    return listed.filter((item) => {
      if (category !== "all" && item.category !== category) return false;
      if (fuelFilter && !item.fuels.includes(fuelFilter)) return false;
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        item.id.toLowerCase().includes(q) ||
        item.fuels.some((f) => f.toLowerCase().includes(q)) ||
        item.roof_forms.some((r) => r.toLowerCase().includes(q))
      );
    });
  }, [catalog.data, category, fuelFilter, query]);

  useEffect(() => {
    if (source === null || !source.trim()) {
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
  }, [source]);

  const open = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    const text = await file.text();
    setLoadError(null);
    create.reset();
    setSelectedKey(null);
    updateSource(text);
  };

  const clearDraft = () => {
    setLoadError(null);
    create.reset();
    setSelectedKey(null);
    setShareNotice(null);
    setCadSource(null);
    updateSource(null);
    saveStoredDraft(null);
    clearPendingFork();
  };

  const selectItem = async (item: V2CatalogEntry) => {
    setLoadingItem(item.id);
    setLoadError(null);
    create.reset();
    try {
      const detail = await fetchV2CatalogItem(item.id);
      setSelectedKey(item.id);
      updateSource(detail.source);
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoadingItem(null);
    }
  };

  return (
    <main className="page">
      <header className="page-header">
        <h1>New design</h1>
        <label className="button secondary">
          Open a design file…
          <input type="file" accept=".yaml,.yml" hidden onChange={(e) => void open(e.target.files)} />
        </label>
      </header>
      <fieldset className="kiln-types">
        <legend>Start a design</legend>
        <div className="tabs" role="tablist" aria-label="Catalog categories">
          {CATEGORIES.map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={category === key}
              className={`tab${category === key ? " active" : ""}`}
              onClick={() => setCategory(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="guide-note">{CATEGORY_NOTES[category]}</p>
        {category === "scratch" ? (
          <KilnWizard
            onComplete={(generatedSource) => {
              setLoadError(null);
              create.reset();
              setSelectedKey(null);
              updateSource(generatedSource);
              setEditorMode("yaml");
            }}
          />
        ) : category === "spec" ? (
          <KilnSynthesizer
            seed={synthSeed}
            onComplete={(generatedSource) => {
              setLoadError(null);
              create.reset();
              setSelectedKey(null);
              updateSource(generatedSource);
              setEditorMode("yaml");
            }}
          />
        ) : (
          <>
            <div className="toolbar">
              <input
                type="search"
                aria-label="Filter catalog"
                placeholder="Filter catalog…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <select
                aria-label="Filter by fuel"
                value={fuelFilter}
                onChange={(e) => setFuelFilter(e.target.value)}
              >
                <option value="">All fuels</option>
                {fuels.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </div>
            {catalog.isPending && <p className="muted">Loading…</p>}
            {catalog.isError && <p className="error">{catalog.error.message}</p>}
            {catalog.data && filteredCatalog.length === 0 && (
              <p className="muted">No matching starters.</p>
            )}
            <div className="cards">
              {filteredCatalog.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={selectedKey === item.id ? "card active" : "card"}
                  aria-pressed={selectedKey === item.id}
                  disabled={loadingItem !== null}
                  onClick={() => void selectItem(item)}
                >
                  <strong>{item.name}</strong>
                  <span>
                    {loadingItem === item.id ? "Loading…" : cardDetail(item, category === "all")}
                  </span>
                </button>
              ))}
            </div>
          </>
        )}
      </fieldset>
      <ErrorAlert error={loadError ?? create.error} />
      {source !== null && (
        <section>
          <div className="toolbar">
            <span className="muted">
              {savingNeedsAccount
                ? "Your design. Saving needs an account; the rest of this page works without one."
                : "Your design"}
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
            <button
              type="button"
              className="secondary"
              onClick={() => {
                const name = checkResult?.name || selectedKey || "kiln-design";
                const slug =
                  name
                    .toLowerCase()
                    .replace(/[^a-z0-9._-]+/g, "-")
                    .replace(/^-+|-+$/g, "") || "kiln-design";
                downloadTextFile(`${slug}.yaml`, source, "text/yaml;charset=utf-8");
              }}
            >
              Download YAML
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                void (async () => {
                  setLoadError(null);
                  try {
                    const name = checkResult?.name || selectedKey || "Kiln Design";
                    const sharePath = buildSharePath(null, { name, source, units });
                    const url = `${window.location.origin}${sharePath}`;
                    if (navigator.clipboard?.writeText) {
                      try {
                        await navigator.clipboard.writeText(url);
                        setShareNotice({ status: "Share link copied to clipboard.", url });
                        return;
                      } catch {
                        // Fall through to manual copy notice
                      }
                    }
                    setShareNotice({ status: "Share link ready (copy manually):", url });
                  } catch (err) {
                    setLoadError(err);
                  }
                })();
              }}
            >
              Copy share link
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setLoadError(null);
                try {
                  const name = checkResult?.name || selectedKey || "Kiln Design";
                  const sharePath = buildSharePath(null, { name, source, units });
                  const token = sharePath.split("?s=")[1];
                  void navigate({ to: "/share", search: { s: token } });
                } catch (err) {
                  setLoadError(err);
                }
              }}
            >
              Open full analysis
            </button>
            <button
              type="button"
              className="secondary"
              onClick={clearDraft}
            >
              Clear draft
            </button>
            <button
              type="button"
              disabled={create.isPending}
              onClick={() =>
                create.mutate(
                  { source },
                  {
                    onSuccess: (design) => {
                      saveStoredDraft(null);
                      clearPendingFork();
                      build.mutate(design.latest.build_key);
                      void navigate({ to: "/designs/$designId", params: { designId: design.id } });
                    },
                  },
                )
              }
            >
              {create.isPending ? "Saving…" : "Save and build"}
            </button>
          </div>
          {shareNotice && (
            <div className="share-link-notice" role="status">
              <span>{shareNotice.status}</span>{" "}
              {shareNotice.url && (
                <a href={shareNotice.url} className="share-link-url">
                  {shareNotice.url}
                </a>
              )}
              <button
                type="button"
                className="secondary"
                onClick={() => setShareNotice(null)}
              >
                Dismiss
              </button>
            </div>
          )}
          <QuickEditBar
            source={source}
            onChange={updateSource}
            cones={library.data?.cones}
            onToggleLibrary={() => setLibraryOpen((v) => !v)}
            libraryOpen={libraryOpen}
          />
          <LiveCheckBanner checking={checking} result={checkResult} error={checkError} />
          <div className="split">
            <div>
              {editorMode === "form" ? (
                <KilnFormEditor source={source} onApplyYaml={updateSource} />
              ) : (
                <YamlEditor value={source} onChange={updateSource} />
              )}
              {libraryOpen &&
                (library.isPending ? (
                  <p className="muted">Loading library…</p>
                ) : library.isError ? (
                  <p className="error">{library.error.message}</p>
                ) : (
                  <LibraryDrawer
                    library={library.data}
                    onInsert={(snippet) => updateSource((prev) => appendSnippet(prev ?? "", snippet))}
                    onClose={() => setLibraryOpen(false)}
                  />
                ))}
            </div>
            <section className="result-pane">
              <div className="geometry-header">
                <h2>
                  {previewMode === "2d"
                    ? "2D preview"
                    : previewMode === "cad-3d"
                      ? "Brick CAD 3D"
                      : "Blueprint Sheet"}
                </h2>
                <div className="tabs compact" role="group" aria-label="New design preview mode">
                  <button
                    type="button"
                    aria-pressed={previewMode === "2d"}
                    className={`tab${previewMode === "2d" ? " active" : ""}`}
                    onClick={() => setPreviewMode("2d")}
                  >
                    2D Preview
                  </button>
                  <button
                    type="button"
                    aria-pressed={previewMode === "cad-3d"}
                    className={`tab${previewMode === "cad-3d" ? " active" : ""}`}
                    onClick={() => setPreviewMode("cad-3d")}
                  >
                    Brick CAD 3D
                  </button>
                  <button
                    type="button"
                    aria-pressed={previewMode === "cad-sheet"}
                    className={`tab${previewMode === "cad-sheet" ? " active" : ""}`}
                    onClick={() => setPreviewMode("cad-sheet")}
                  >
                    Blueprint Sheet
                  </button>
                </div>
              </div>
              {previewMode === "2d" ? (
                <>
                  {geom.isLoading && <p className="muted">Updating 2D preview…</p>}
                  {geom.isError && (
                    <p className="muted">2D preview unavailable: {geom.error.message}</p>
                  )}
                  {geom.data && <KilnDrawing2D preview={geom.data} compact />}
                </>
              ) : (
                <>
                  {resolvedCad.isLoading && <p className="muted">Building brick-by-brick CAD…</p>}
                  {resolvedCad.isError && (
                    <p className="muted">
                      Brick-by-brick CAD unavailable: {resolvedCad.error.message}
                    </p>
                  )}
                  {resolvedCad.data && (
                    <>
                      <CadApproximationBanner notes={resolvedCad.data.snapping_notes} />
                      {previewMode === "cad-3d" ? (
                        <KilnViewer3D resolvedMesh={resolvedCad.data.mesh} compact />
                      ) : (
                        <img
                          src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(resolvedCad.data.sheet_svg)}`}
                          alt="Brick-by-brick blueprint sheet preview"
                          style={{
                            width: "100%",
                            height: "auto",
                            background: "#fff",
                            borderRadius: "6px",
                          }}
                        />
                      )}
                    </>
                  )}
                </>
              )}
            </section>
          </div>
        </section>
      )}
    </main>
  );
}
