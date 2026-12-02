import type { V2CatalogEntry, V2CheckResponse } from "@kilndesigner/api-client";
import { useNavigate } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";

import {
  ApiError,
  checkV2Design,
  fetchV2CatalogItem,
  useCreateDesign,
  useLibrary,
  useStartBuild,
  useV2Catalog,
  useV2Geometry,
} from "../api";
import { KilnDrawing2D } from "../components/KilnDrawing2D";
import { KilnFormEditor } from "../components/KilnFormEditor";
import { KilnWizard } from "../components/KilnWizard";
import { LibraryDrawer } from "../components/LibraryDrawer";
import { ErrorAlert, where } from "../components/Problems";
import { QuickEditBar } from "../components/QuickEditBar";
import { YamlEditor } from "../components/YamlEditor";
import { appendSnippet } from "../yamlQuickEdit";

type CategoryTab = "template" | "reference" | "user" | "all" | "scratch";
type EditorMode = "yaml" | "form";

const CATEGORIES: [CategoryTab, string][] = [
  ["template", "Templates"],
  ["reference", "Reference kilns"],
  ["user", "User examples"],
  ["all", "All"],
  ["scratch", "Build from scratch"],
];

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
      <strong>Valid schema 2</strong> · {result.chambers.length}{" "}
      {result.chambers.length === 1 ? "chamber" : "chambers"} · {result.roofs.length}{" "}
      {result.roofs.length === 1 ? "roof" : "roofs"} · {result.fuels.length}{" "}
      {result.fuels.length === 1 ? "fuel" : "fuels"}
      {result.target_cone ? ` · ${result.target_cone}` : ""} · {result.missing.length} missing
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

  const [category, setCategory] = useState<CategoryTab>("template");
  const [editorMode, setEditorMode] = useState<EditorMode>("yaml");
  const [query, setQuery] = useState("");
  const [fuelFilter, setFuelFilter] = useState("");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const [loadingItem, setLoadingItem] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [libraryOpen, setLibraryOpen] = useState(false);

  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<V2CheckResponse | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);

  const geom = useV2Geometry(source);

  const fuels = useMemo(() => {
    const set = new Set<string>();
    for (const item of catalog.data ?? []) {
      for (const f of item.fuels) set.add(f);
    }
    return [...set].sort();
  }, [catalog.data]);

  const filteredCatalog = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (catalog.data ?? []).filter((item) => {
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
    setSource(text);
  };

  const selectItem = async (item: V2CatalogEntry) => {
    setLoadingItem(item.id);
    setLoadError(null);
    create.reset();
    try {
      const detail = await fetchV2CatalogItem(item.id);
      setSelectedKey(item.id);
      setSource(detail.source);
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
        <legend>Start from a starter or reference kiln</legend>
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
        {category === "scratch" ? (
          <KilnWizard
            onComplete={(generatedSource) => {
              setLoadError(null);
              create.reset();
              setSelectedKey(null);
              setSource(generatedSource);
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
                    {loadingItem === item.id
                      ? "Loading…"
                      : `${item.category} · ${item.chamber_count} ${
                          item.chamber_count === 1 ? "chamber" : "chambers"
                        }${item.fuels.length > 0 ? ` · ${item.fuels.join(", ")}` : ""}${
                          item.target_cone ? ` · ${item.target_cone}` : ""
                        }`}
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
            <span className="muted">Design YAML (schema: 2)</span>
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
              disabled={create.isPending}
              onClick={() =>
                create.mutate(
                  { source },
                  {
                    onSuccess: (design) => {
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
          <QuickEditBar
            source={source}
            onChange={setSource}
            cones={library.data?.cones}
            onToggleLibrary={() => setLibraryOpen((v) => !v)}
            libraryOpen={libraryOpen}
          />
          <LiveCheckBanner checking={checking} result={checkResult} error={checkError} />
          <div className="split">
            <div>
              {editorMode === "form" ? (
                <KilnFormEditor source={source} onApplyYaml={setSource} />
              ) : (
                <YamlEditor value={source} onChange={setSource} />
              )}
              {libraryOpen &&
                (library.isPending ? (
                  <p className="muted">Loading library…</p>
                ) : library.isError ? (
                  <p className="error">{library.error.message}</p>
                ) : (
                  <LibraryDrawer
                    library={library.data}
                    onInsert={(snippet) => setSource((prev) => appendSnippet(prev ?? "", snippet))}
                    onClose={() => setLibraryOpen(false)}
                  />
                ))}
            </div>
            <section className="result-pane">
              <h2>2D preview</h2>
              {geom.isLoading && <p className="muted">Updating 2D preview…</p>}
              {geom.isError && (
                <p className="muted">2D preview unavailable: {geom.error.message}</p>
              )}
              {geom.data && <KilnDrawing2D preview={geom.data} compact />}
            </section>
          </div>
        </section>
      )}
    </main>
  );
}
