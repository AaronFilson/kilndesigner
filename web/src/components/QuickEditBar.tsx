// Compact quick-edit bar synced with design2 YAML (name, target cone, fuel pill, library toggle).
import { useId } from "react";

import { readQuickFields, setDesignName, setTargetCone } from "../yamlQuickEdit";

const STANDARD_CONES = ["06", "04", "1", "4", "6", "8", "10", "12"];

/** Quick controls over the active YAML source without losing comments or formatting. */
export function QuickEditBar({
  source,
  onChange,
  cones = STANDARD_CONES,
  onToggleLibrary,
  libraryOpen = false,
}: {
  source: string;
  onChange: (nextSource: string) => void;
  cones?: string[];
  onToggleLibrary?: () => void;
  libraryOpen?: boolean;
}) {
  const id = useId();
  const fields = readQuickFields(source);
  const coneOptions =
    fields.cone && !cones.includes(fields.cone) ? [fields.cone, ...cones] : cones;

  return (
    <div className="quick-edit-bar toolbar" role="group" aria-label="Quick edit">
      <label className="field" htmlFor={`${id}-name`}>
        <span>Name</span>
        <input
          id={`${id}-name`}
          type="text"
          value={fields.name}
          onChange={(e) => onChange(setDesignName(source, e.target.value))}
        />
      </label>

      <label className="field" htmlFor={`${id}-cone`}>
        <span>Cone</span>
        <select
          id={`${id}-cone`}
          value={fields.cone}
          onChange={(e) => onChange(setTargetCone(source, e.target.value))}
        >
          <option value="">—</option>
          {coneOptions.map((c) => (
            <option key={c} value={c}>
              Cone {c}
            </option>
          ))}
        </select>
      </label>

      <span className="pill muted" aria-label="Primary fuel">
        Fuel: {fields.fuel || "unassigned"}
      </span>

      {onToggleLibrary && (
        <button
          type="button"
          className="secondary"
          aria-expanded={libraryOpen}
          onClick={onToggleLibrary}
        >
          {libraryOpen ? "Hide library" : "Library"}
        </button>
      )}
    </div>
  );
}
