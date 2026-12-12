import type { DesignSummary } from "@kilndesigner/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import {
  ApiError,
  fetchDesign,
  useCreateDesign,
  useDeleteDesign,
  useDesigns,
  useStartBuild,
} from "../api";
import { ErrorAlert } from "../components/Problems";
import { setDesignName } from "../yamlQuickEdit";

export function DesignList() {
  const designs = useDesigns();
  const deleteDesign = useDeleteDesign();
  const createDesign = useCreateDesign();
  const startBuild = useStartBuild();
  const navigate = useNavigate();

  const [query, setQuery] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [duplicatingId, setDuplicatingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);

  const trimmed = query.trim().toLowerCase();
  const allDesigns = designs.data ?? [];
  const filtered = trimmed
    ? allDesigns.filter((d) => d.name.toLowerCase().includes(trimmed))
    : allDesigns;

  const duplicate = async (d: DesignSummary) => {
    setDuplicatingId(d.id);
    setActionError(null);
    deleteDesign.reset();
    createDesign.reset();
    try {
      const full = await fetchDesign(d.id);
      const source = setDesignName(full.latest.source, `${d.name} (copy)`);
      const created = await createDesign.mutateAsync({ source });
      startBuild.mutate(created.latest.build_key);
      void navigate({ to: "/designs/$designId", params: { designId: created.id } });
    } catch (err) {
      setActionError(err);
    } finally {
      setDuplicatingId(null);
    }
  };

  return (
    <main className="page">
      <header className="page-header">
        <h1>Designs</h1>
        <Link to="/designs/new" className="button">
          New design
        </Link>
      </header>
      <div className="toolbar">
        <input
          type="search"
          placeholder="Filter designs…"
          aria-label="Filter designs"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      <ErrorAlert error={actionError ?? deleteDesign.error} />
      {designs.isPending && <p className="muted">Loading…</p>}
      {designs.isError &&
        (designs.error instanceof ApiError && designs.error.status === 401 ? (
          <div className="auth-callout">
            <p>Sign in or create an account to view and manage your saved kiln designs.</p>
            <div className="auth-callout-actions">
              <Link to="/signin" className="button">
                Sign in
              </Link>
              <Link to="/signup" className="button secondary">
                Create account
              </Link>
            </div>
          </div>
        ) : (
          <p className="error">{designs.error.message}</p>
        ))}
      {designs.data?.length === 0 && (
        <p className="muted">
          No designs yet. <Link to="/designs/new">Start one with the builder</Link>, from a
          template, or from a design file of your own.
        </p>
      )}
      {allDesigns.length > 0 && filtered.length === 0 && (
        <p className="muted">No designs match “{query.trim()}”.</p>
      )}
      {filtered.length > 0 && (
        <ul className="design-list">
          {filtered.map((d) => (
            <li key={d.id}>
              <div>
                <Link to="/designs/$designId" params={{ designId: d.id }}>
                  {d.name}
                </Link>{" "}
                <time dateTime={d.updated_at}>{new Date(d.updated_at).toLocaleString()}</time>
              </div>
              <div className="toolbar">
                <button
                  type="button"
                  className="secondary"
                  disabled={duplicatingId !== null}
                  onClick={() => void duplicate(d)}
                >
                  {duplicatingId === d.id ? "Duplicating…" : "Duplicate"}
                </button>
                <Link
                  to="/compare"
                  search={{ left: d.id }}
                  className="button secondary"
                >
                  Compare
                </Link>
                {confirmDeleteId === d.id ? (
                  <>
                    <button
                      type="button"
                      className="danger"
                      disabled={deleteDesign.isPending}
                      onClick={() =>
                        deleteDesign.mutate(d.id, {
                          onSuccess: () => setConfirmDeleteId(null),
                        })
                      }
                    >
                      {deleteDesign.isPending ? "Deleting…" : "Confirm delete"}
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      disabled={deleteDesign.isPending}
                      onClick={() => setConfirmDeleteId(null)}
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
                      setConfirmDeleteId(d.id);
                    }}
                  >
                    Delete
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
