import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { fetchV2Template, useCreateDesign, useStartBuild, useV2Templates } from "../api";
import { ErrorAlert } from "../components/Problems";
import { YamlEditor } from "../components/YamlEditor";

/** Start from a design2 template, or from a YAML design file. */
export function NewDesign() {
  const templates = useV2Templates();
  const create = useCreateDesign();
  const build = useStartBuild();
  const navigate = useNavigate();

  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const [loadingTemplate, setLoadingTemplate] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);

  const open = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    const text = await file.text();
    setLoadError(null);
    create.reset();
    setSelectedKey(null);
    setSource(text);
  };

  const selectTemplate = async (templateId: string) => {
    setLoadingTemplate(templateId);
    setLoadError(null);
    create.reset();
    try {
      const detail = await fetchV2Template(templateId);
      setSelectedKey(templateId);
      setSource(detail.source);
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoadingTemplate(null);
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
        <legend>Start from a template</legend>
        {templates.isPending && <p className="muted">Loading…</p>}
        {templates.isError && <p className="error">{templates.error.message}</p>}
        <div className="cards">
          {templates.data?.map((t) => (
            <button
              key={t.id}
              type="button"
              className={selectedKey === t.id ? "card active" : "card"}
              aria-pressed={selectedKey === t.id}
              disabled={loadingTemplate !== null}
              onClick={() => void selectTemplate(t.id)}
            >
              <strong>{t.name}</strong>
              <span>{loadingTemplate === t.id ? "Loading…" : t.id}</span>
            </button>
          ))}
        </div>
      </fieldset>
      <ErrorAlert error={loadError ?? create.error} />
      {source !== null && (
        <section>
          <div className="toolbar">
            <span className="muted">Design YAML (schema: 2)</span>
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
          <YamlEditor value={source} onChange={setSource} />
        </section>
      )}
    </main>
  );
}
