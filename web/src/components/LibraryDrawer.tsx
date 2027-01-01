// Tabbed reference drawer for library materials, ingredients, alloys, burners, and cones.
import { useState } from "react";
import type { Library } from "@kilndesigner/api-client";

type LibraryTab = "materials" | "ingredients" | "castables" | "alloys" | "burners" | "cones";

const TABS: [LibraryTab, string][] = [
  ["materials", "Materials"],
  ["ingredients", "Ingredients"],
  ["castables", "Castable Mixes"],
  ["alloys", "Alloys"],
  ["burners", "Burners"],
  ["cones", "Cones"],
];

function matches(query: string, ...fields: (string | null | undefined)[]): boolean {
  if (!query) return true;
  const q = query.toLowerCase();
  return fields.some((f) => f != null && f.toLowerCase().includes(q));
}

/** Browse and search the kiln material/alloy/burner/cone library, with optional YAML snippet insertion. */
export function LibraryDrawer({
  library,
  onInsert,
  onClose,
}: {
  library: Library;
  onInsert?: (snippet: string) => void;
  onClose?: () => void;
}) {
  const [tab, setTab] = useState<LibraryTab>("materials");
  const [query, setQuery] = useState("");

  const materials = library.materials.filter((m) => matches(query, m.id, m.name, m.kind, m.max_service));
  const ingredients = library.ingredients.filter((i) => matches(query, i.id, i.name, i.role));
  const recipes = (library.studio_recipes ?? []).filter((r) =>
    matches(query, r.id, r.name, r.source, ...r.parts.map((p) => p.ingredient)),
  );
  const alloys = library.alloys.filter((a) => matches(query, a.id, a.name));
  const burners = library.burners.filter((b) => matches(query, b.id, b.name));
  const cones = library.cones.filter((c) => matches(query, c));

  return (
    <aside className="library-drawer" aria-label="Reference library">
      <div className="toolbar">
        <h3>Library</h3>
        <input
          type="search"
          aria-label="Filter library"
          placeholder="Filter library…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {onClose && (
          <button type="button" className="secondary" onClick={onClose}>
            Close
          </button>
        )}
      </div>

      <div className="tabs" role="tablist" aria-label="Library categories">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`tab${tab === key ? " active" : ""}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "materials" &&
        (materials.length === 0 ? (
          <p className="muted">No matching materials.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Kind</th>
                <th>Max service</th>
                <th>Density</th>
                {onInsert && <th />}
              </tr>
            </thead>
            <tbody>
              {materials.map((m) => (
                <tr key={m.id}>
                  <td>
                    <code>{m.id}</code>
                  </td>
                  <td>{m.name}</td>
                  <td>{m.kind}</td>
                  <td>{m.max_service ?? "—"}</td>
                  <td>{m.density}</td>
                  {onInsert && (
                    <td>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => onInsert(`- material: ${m.id}\n  thickness: 4.5 in\n`)}
                      >
                        Insert ID
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      {tab === "ingredients" &&
        (ingredients.length === 0 ? (
          <p className="muted">No matching ingredients.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Role</th>
                <th>Needs density</th>
                {onInsert && <th />}
              </tr>
            </thead>
            <tbody>
              {ingredients.map((i) => (
                <tr key={i.id}>
                  <td>
                    <code>{i.id}</code>
                  </td>
                  <td>{i.name}</td>
                  <td>{i.role}</td>
                  <td>{i.needs_density ? "yes" : "no"}</td>
                  {onInsert && (
                    <td>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => onInsert(`- ingredient: ${i.id}\n  mass: 10 lb\n`)}
                      >
                        Insert ID
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      {tab === "castables" &&
        (recipes.length === 0 ? (
          <p className="muted">No matching castable recipes.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Ingredients</th>
                <th>Foam</th>
                {onInsert && <th />}
              </tr>
            </thead>
            <tbody>
              {recipes.map((r) => (
                <tr key={r.id}>
                  <td>
                    <code>{r.id}</code>
                  </td>
                  <td>{r.name}</td>
                  <td>{r.parts.map((p) => p.ingredient).join(", ")}</td>
                  <td>{r.foam_pct > 0 ? `${r.foam_pct}%` : "—"}</td>
                  {onInsert && (
                    <td>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => {
                          const ingYaml = r.parts
                            .map((p) => `    - ingredient: ${p.ingredient}\n      mass: ${p.mass_kg.toFixed(3)} kg`)
                            .join("\n");
                          const foamLine = r.foam_pct > 0 ? `\n    foam: ${r.foam_pct} percent` : "";
                          onInsert(
                            `mixes:\n  ${r.id}:\n    name: "${r.name.replace(/"/g, '\\"')}"\n    ingredients:\n${ingYaml}\n    water: ${r.water_kg.toFixed(3)} kg${foamLine}\n`,
                          );
                        }}
                      >
                        Insert Mix
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      {tab === "alloys" &&
        (alloys.length === 0 ? (
          <p className="muted">No matching alloys.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                {onInsert && <th />}
              </tr>
            </thead>
            <tbody>
              {alloys.map((a) => (
                <tr key={a.id}>
                  <td>
                    <code>{a.id}</code>
                  </td>
                  <td>{a.name}</td>
                  {onInsert && (
                    <td>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => onInsert(`alloy: ${a.id}\n`)}
                      >
                        Insert ID
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      {tab === "burners" &&
        (burners.length === 0 ? (
          <p className="muted">No matching burners.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                {onInsert && <th />}
              </tr>
            </thead>
            <tbody>
              {burners.map((b) => (
                <tr key={b.id}>
                  <td>
                    <code>{b.id}</code>
                  </td>
                  <td>{b.name}</td>
                  {onInsert && (
                    <td>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => onInsert(`burner: ${b.id}\n`)}
                      >
                        Insert ID
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      {tab === "cones" &&
        (cones.length === 0 ? (
          <p className="muted">No matching cones.</p>
        ) : (
          <table className="plain">
            <thead>
              <tr>
                <th>Cone</th>
                <th>Orton endpoints (°C)</th>
                {onInsert && <th />}
              </tr>
            </thead>
            <tbody>
              {cones.map((c) => {
                const rates = library.cone_rates[c];
                return (
                  <tr key={c}>
                    <td>
                      <code>{c}</code>
                    </td>
                    <td>{rates && rates.length > 0 ? rates.join(" / ") : "—"}</td>
                    {onInsert && (
                      <td>
                        <button
                          type="button"
                          className="secondary"
                          onClick={() => onInsert(`target: cone ${c}\n`)}
                        >
                          Insert ID
                        </button>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        ))}
    </aside>
  );
}
