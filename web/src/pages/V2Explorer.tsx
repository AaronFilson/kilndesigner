import { useState } from "react";

import {
  ApiError,
  checkV2Design,
  useV2Design,
  useV2Examples,
  type V2CheckResponse,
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

/** Explore ADR 0018 (design2) YAML designs with Engine v2 in no-flags mode. */
export function V2Explorer() {
  const examples = useV2Examples();
  const design = useV2Design();
  const [source, setSource] = useState(STARTER_YAML);
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<V2CheckResponse | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);

  const busy = checking || design.isPending;
  const activeError = checkError ?? design.error;

  const onCheck = async () => {
    setChecking(true);
    setCheckError(null);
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
    design.mutate({ source });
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
            <button type="button" className="secondary" disabled={busy} onClick={() => void onCheck()}>
              {checking ? "Checking…" : "Check"}
            </button>
            <button type="button" disabled={busy} onClick={onAnalyze}>
              {design.isPending ? "Analyzing…" : "Analyze with Engine v2"}
            </button>
          </div>
          <ErrorDisplay error={activeError} />
          <YamlEditor value={source} onChange={setSource} />

          <section className="v2-examples">
            <h2>Reference kilns</h2>
            {examples.isPending && <p className="muted">Loading…</p>}
            {examples.isError && <p className="error">{examples.error.message}</p>}
            {examples.data?.length === 0 && (
              <p className="muted">No reference kilns available.</p>
            )}
            {examples.data && examples.data.length > 0 && (
              <ul className="design-list">
                {examples.data.map((ex) => (
                  <li key={ex.id}>
                    <span>{ex.name}</span>
                    <code>{ex.id}</code>
                  </li>
                ))}
              </ul>
            )}
          </section>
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
