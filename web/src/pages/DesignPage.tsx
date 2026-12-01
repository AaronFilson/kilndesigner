import type { Design } from "@kilndesigner/api-client";
import { useParams } from "@tanstack/react-router";
import { useState } from "react";

import {
  api,
  hasV2Report,
  useBuild,
  useDesign,
  useSaveVersion,
  useSimulation,
  useStartBuild,
  useStartSimulation,
  useV2BuildReport,
  useV2Firing,
} from "../api";
import { ErrorAlert } from "../components/Problems";
import { V2FiringChart } from "../components/V2FiringChart";
import { V2ReportView } from "../components/V2ReportView";
import { YamlEditor } from "../components/YamlEditor";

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
        {s?.error && <p className="error">The simulation failed: {s.error}</p>}
        <button
          type="button"
          disabled={startSim.isPending}
          onClick={() => startSim.mutate(buildKey)}
        >
          {s ? "Simulate again" : "Simulate firing (Engine v2)"}
        </button>
      </section>
    );
  }

  if (s.status !== "done") {
    return (
      <p className="muted" aria-live="polite">
        {s.status === "queued"
          ? "Simulation waiting for worker…"
          : "Simulating Engine v2 transient firing…"}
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
  const save = useSaveVersion(design.id);
  const startBuild = useStartBuild();
  const [source, setSource] = useState(design.latest.source);
  const buildKey = design.latest.build_key;
  const build = useBuild(buildKey);
  const v2Report = useV2BuildReport(build.data);
  const changed = source !== design.latest.source;

  const restore = async (number: number) => {
    if (!number) return;
    const { data } = await api.GET("/api/designs/{design_id}/versions/{number}", {
      params: { path: { design_id: design.id, number } },
    });
    if (data) setSource(data.source);
  };

  return (
    <div className="split">
      <section>
        <div className="toolbar">
          <span className="muted">
            Version {design.latest.number}
            {changed && " · unsaved changes"}
          </span>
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
            disabled={save.isPending}
            onClick={() =>
              save.mutate(
                { source },
                { onSuccess: (saved) => startBuild.mutate(saved.latest.build_key) },
              )
            }
          >
            {save.isPending ? "Saving…" : "Save"}
          </button>
        </div>
        <ErrorAlert error={save.error} />
        <YamlEditor value={source} onChange={setSource} />
      </section>

      <section className="result-pane">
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
              : "Analyzing with Engine v2…"}
          </p>
        )}
        {build.data?.status === "done" && (
          <>
            {hasV2Report(build.data) ? (
              v2Report.isPending ? (
                <p className="muted">Loading Engine v2 report…</p>
              ) : v2Report.isError ? (
                <p className="error">{v2Report.error.message}</p>
              ) : (
                <V2ReportView report={v2Report.data} />
              )
            ) : (
              <p className="muted">This build has no Engine v2 report.</p>
            )}
            <V2FiringSection buildKey={buildKey} />
          </>
        )}
      </section>
    </div>
  );
}

export function DesignPage() {
  const { designId } = useParams({ from: "/designs/$designId" });
  const design = useDesign(designId);

  if (design.isPending) return <main className="page muted">Loading…</main>;
  if (design.isError) return <main className="page error">{design.error.message}</main>;
  const d = design.data;
  return (
    <main className="page design">
      <header className="page-header">
        <h1>{d.name}</h1>
      </header>
      <V2DesignView key={`${d.id}-${d.latest.number}`} design={d} />
    </main>
  );
}
