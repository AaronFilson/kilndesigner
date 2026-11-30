import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import {
  ApiError,
  checkV2Design,
  fetchV2Example,
  fetchV2Template,
  useCreateDesign,
  useStartBuild,
  useV2Design,
  useV2Examples,
  useV2Templates,
  type V2CheckResponse,
  type V2ExampleSummary,
} from "../api";
import { Problems } from "../components/Problems";
import { V2ReportView } from "../components/V2ReportView";
import { YamlEditor } from "../components/YamlEditor";

const STARTER_YAML = "schema: 2\nmode: user\n";

function ErrorDisplay({ error }: { error: unknown }) {
  if (!error) return null;
  if (error instanceof ApiError && error.problems.length > 0) {
    return <Problems problems={error.problems} />;
  }
  return (
    <p className="error" role="alert">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}

function PresetList({
  className,
  title,
  emptyText,
  items,
  isPending,
  isError,
  error,
  loadingKey,
  itemPrefix,
  busy,
  onSelect,
}: {
  className: string;
  title: string;
  emptyText: string;
  items: V2ExampleSummary[] | undefined;
  isPending: boolean;
  isError: boolean;
  error: Error | null;
  loadingKey: string | null;
  itemPrefix: string;
  busy: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <section className={className}>
      <h2>{title}</h2>
      {isPending && <p className="muted">Loading…</p>}
      {isError && error && <p className="error">{error.message}</p>}
      {items?.length === 0 && <p className="muted">{emptyText}</p>}
      {items && items.length > 0 && (
        <ul className="design-list">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className="link"
                disabled={busy}
                onClick={() => onSelect(item.id)}
              >
                {item.name}
              </button>
              <span>
                {loadingKey === `${itemPrefix}:${item.id}` && (
                  <span className="muted">Loading… </span>
                )}
                <code>{item.id}</code>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Explore ADR 0018 (design2) YAML designs with Engine v2 in no-flags mode. */
export function V2Explorer() {
  const templates = useV2Templates();
  const examples = useV2Examples();
  const design = useV2Design();
  const create = useCreateDesign();
  const build = useStartBuild();
  const navigate = useNavigate();

  const [source, setSource] = useState(STARTER_YAML);
  const [runFiring, setRunFiring] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<V2CheckResponse | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);
  const [loadingKey, setLoadingKey] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);

  const busy = checking || design.isPending || create.isPending || loadingKey !== null;
  const activeError = checkError ?? design.error ?? create.error ?? loadError;

  const onCheck = async () => {
    setChecking(true);
    setCheckError(null);
    setLoadError(null);
    create.reset();
    design.reset();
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
    setCheckError(null);
    setLoadError(null);
    create.reset();
    design.mutate(runFiring ? { source, run_firing: true } : { source });
  };

  const onSaveDesign = () => {
    setCheckError(null);
    setLoadError(null);
    create.mutate(
      { source },
      {
        onSuccess: (saved) => {
          build.mutate(saved.latest.build_key);
          void navigate({ to: "/designs/$designId", params: { designId: saved.id } });
        },
      },
    );
  };

  const onLoadPreset = async (id: string, kind: "template" | "example") => {
    setLoadingKey(`${kind}:${id}`);
    setLoadError(null);
    setCheckError(null);
    setCheckResult(null);
    create.reset();
    design.reset();
    try {
      const detail =
        kind === "template" ? await fetchV2Template(id) : await fetchV2Example(id);
      setSource(detail.source);
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoadingKey(null);
    }
  };

  return (
    <main className="page">
      <header className="page-header">
        <h1>Engine v2</h1>
        <span className="muted">ADR 0018 (schema: 2) · no-flags analysis</span>
      </header>

      <div className="split">
        <section>
          <div className="toolbar">
            <strong>Design YAML (schema: 2)</strong>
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
              {design.isPending ? "Analyzing…" : "Analyze with Engine v2"}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={onSaveDesign}>
              {create.isPending ? "Saving…" : "Save as design"}
            </button>
          </div>
          <ErrorDisplay error={activeError} />
          <YamlEditor value={source} onChange={setSource} />

          <PresetList
            className="v2-templates"
            title="Templates"
            emptyText="No design2 templates available."
            items={templates.data}
            isPending={templates.isPending}
            isError={templates.isError}
            error={templates.error}
            loadingKey={loadingKey}
            itemPrefix="template"
            busy={busy}
            onSelect={(id) => void onLoadPreset(id, "template")}
          />

          <PresetList
            className="v2-examples"
            title="Reference kilns"
            emptyText="No reference kilns available."
            items={examples.data}
            isPending={examples.isPending}
            isError={examples.isError}
            error={examples.error}
            loadingKey={loadingKey}
            itemPrefix="example"
            busy={busy}
            onSelect={(id) => void onLoadPreset(id, "example")}
          />
        </section>

        <section>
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

          {design.data && <V2ReportView report={design.data} />}

          {!checkResult && !design.data && (
            <p className="muted">
              Paste or edit ADR 0018 YAML (<code>schema: 2</code>), then run Check or Analyze with
              Engine v2.
            </p>
          )}
        </section>
      </div>
    </main>
  );
}
