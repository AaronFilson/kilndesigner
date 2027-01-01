// Structural steel restraint, electric NEC supply, and gas/propane supply hardware view.
import { useId } from "react";

import type {
  V2ElectricSizing,
  V2GasSupplySizing,
  V2HardwareResponse,
  V2SteelSizing,
} from "../api";
import { formatLengthM, formatNumber, formatValue, type UnitSystem, useUnits } from "../units";
import { ErrorAlert } from "./Problems";

export interface V2HardwareViewProps {
  hardware?: V2HardwareResponse | null;
  isLoading?: boolean;
  error?: unknown;
  emptyMessage?: string;
  ambientTempF?: number;
  onAmbientTempFChange?: (value: number) => void;
  voltageV?: number;
  onVoltageVChange?: (value: number) => void;
  phases?: 1 | 3;
  onPhasesChange?: (value: 1 | 3) => void;
}

function NotesList({ notes }: { notes: readonly string[] }) {
  if (notes.length === 0) return null;
  return (
    <ul className="working">
      {notes.map((note, idx) => (
        <li key={idx}>{note}</li>
      ))}
    </ul>
  );
}

function SteelSection({ steel, units }: { steel: V2SteelSizing; units: UnitSystem }) {
  return (
    <section className="castable-card">
      <h4>Structural Steel Restraint</h4>
      <dl className="rows">
        <div>
          <dt>Restraint kind</dt>
          <dd>{steel.restraint_kind}</dd>
        </div>
        <div>
          <dt>Arch thrust</dt>
          <dd>{formatValue(steel.thrust_n_per_m, "N/m", units)}</dd>
        </div>
        <div>
          <dt>Allowable stress</dt>
          <dd>{formatValue(steel.allowable_stress_mpa, "MPa", units)}</dd>
        </div>
        {steel.bands ? (
          <>
            <div>
              <dt>Circular bands</dt>
              <dd>
                {steel.bands.count} × {steel.bands.section}
              </dd>
            </div>
            <div>
              <dt>Band dimensions</dt>
              <dd>
                {formatValue(steel.bands.width_mm, "mm", units)} ×{" "}
                {formatValue(steel.bands.thickness_mm, "mm", units)}
              </dd>
            </div>
            <div>
              <dt>Band hoop tension</dt>
              <dd>{formatValue(steel.bands.tension_n, "N", units)}</dd>
            </div>
          </>
        ) : (
          <>
            <div>
              <dt>Buckstay section</dt>
              <dd>{steel.buckstay_section ?? "—"}</dd>
            </div>
            <div>
              <dt>Buckstay count</dt>
              <dd>{steel.buckstay_count}</dd>
            </div>
            <div>
              <dt>Buckstay spacing</dt>
              <dd>
                {steel.buckstay_spacing_m != null
                  ? formatLengthM(steel.buckstay_spacing_m, units)
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Tie-rod size</dt>
              <dd>
                {steel.tie_rod_nominal ??
                  (steel.tie_rod_diameter_mm != null
                    ? formatValue(steel.tie_rod_diameter_mm, "mm", units)
                    : "—")}
              </dd>
            </div>
            <div>
              <dt>Tie-rod count</dt>
              <dd>{steel.tie_rod_count}</dd>
            </div>
            <div>
              <dt>Tie-rod tension</dt>
              <dd>{formatValue(steel.tie_rod_tension_n, "N", units)}</dd>
            </div>
          </>
        )}
      </dl>
      <NotesList notes={steel.notes} />
    </section>
  );
}

function ElectricSection({ electric, units }: { electric: V2ElectricSizing; units: UnitSystem }) {
  return (
    <section className="castable-card">
      <h4>Electric Elements &amp; NEC Supply</h4>
      <dl className="rows">
        <div>
          <dt>Power</dt>
          <dd>{formatNumber(electric.power_w)} W</dd>
        </div>
        <div>
          <dt>Supply</dt>
          <dd>
            {formatNumber(electric.voltage_v)} V · {electric.phases}-phase
          </dd>
        </div>
        <div>
          <dt>Alloy</dt>
          <dd>{electric.alloy_id}</dd>
        </div>
        <div>
          <dt>Element wire</dt>
          <dd>
            {electric.awg} AWG ({formatNumber(electric.wire_diameter_mm)} mm)
          </dd>
        </div>
        <div>
          <dt>Surface load</dt>
          <dd>{formatNumber(electric.surface_load_w_cm2)} W/cm²</dd>
        </div>
        <div>
          <dt>Element count</dt>
          <dd>{electric.element_count}</dd>
        </div>
        <div>
          <dt>Element cold resistance</dt>
          <dd>{formatNumber(electric.element_resistance_ohm)} Ω</dd>
        </div>
        <div>
          <dt>Wire length per element</dt>
          <dd>{formatLengthM(electric.wire_length_m, units)}</dd>
        </div>
        <div>
          <dt>Line current</dt>
          <dd>{formatNumber(electric.line_current_a)} A</dd>
        </div>
        <div>
          <dt>Required ampacity (125%)</dt>
          <dd>{formatNumber(electric.required_ampacity_a)} A</dd>
        </div>
        <div>
          <dt>Breaker rating</dt>
          <dd>{electric.breaker_amps} A</dd>
        </div>
        <div>
          <dt>Supply conductor</dt>
          <dd>{electric.supply_awg}</dd>
        </div>
      </dl>
      <NotesList notes={electric.notes} />
    </section>
  );
}

function formatManifoldPressure(gas: V2GasSupplySizing): string {
  const parts: string[] = [];
  if (gas.manifold_pressure_psi != null) {
    parts.push(`${formatNumber(gas.manifold_pressure_psi)} psi`);
  }
  if (gas.manifold_pressure_in_wc != null) {
    parts.push(`${formatNumber(gas.manifold_pressure_in_wc)} in WC`);
  }
  return parts.length > 0 ? parts.join(" / ") : "—";
}

function GasSection({ gas }: { gas: V2GasSupplySizing }) {
  return (
    <section className="castable-card">
      <h4>Gas Burners &amp; Propane Supply</h4>
      <dl className="rows">
        <div>
          <dt>Fuel</dt>
          <dd>{gas.fuel_kind}</dd>
        </div>
        <div>
          <dt>Burners</dt>
          <dd>
            {gas.burner_count} ×{" "}
            {gas.burner_model ? `${gas.burner_model} (${gas.burner_type})` : gas.burner_type}
          </dd>
        </div>
        <div>
          <dt>Burner input each</dt>
          <dd>{formatNumber(gas.rated_btu_hr_each)} BTU/hr</dd>
        </div>
        <div>
          <dt>Total burner input</dt>
          <dd>{formatNumber(gas.total_btu_hr)} BTU/hr</dd>
        </div>
        <div>
          <dt>Manifold pressure</dt>
          <dd>{formatManifoldPressure(gas)}</dd>
        </div>
        <div>
          <dt>Ambient assumption</dt>
          <dd>{formatNumber(gas.ambient_temp_f)} °F</dd>
        </div>
        <div>
          <dt>100 lb cylinders</dt>
          <dd>
            {gas.cylinders_100lb != null
              ? `${gas.cylinders_100lb}${
                  gas.cylinder_capacity_btu_hr != null
                    ? ` (${formatNumber(gas.cylinder_capacity_btu_hr)} BTU/hr)`
                    : ""
                }`
              : "—"}
          </dd>
        </div>
        <div>
          <dt>ASME tank (1/3-full)</dt>
          <dd>
            {gas.recommended_tank_gallons != null
              ? `${gas.recommended_tank_gallons} gal${
                  gas.tank_capacity_btu_hr != null
                    ? ` (${formatNumber(gas.tank_capacity_btu_hr)} BTU/hr)`
                    : ""
                }`
              : "—"}
          </dd>
        </div>
      </dl>
      <NotesList notes={gas.notes} />
    </section>
  );
}

/** Render structural steel, electrical NEC, and gas/propane hardware sizing for a schema-2 kiln. */
export function V2HardwareView({
  hardware,
  isLoading = false,
  error = null,
  emptyMessage = "No hardware sizing available.",
  ambientTempF = 40,
  onAmbientTempFChange,
  voltageV = 240,
  onVoltageVChange,
  phases = 1,
  onPhasesChange,
}: V2HardwareViewProps) {
  const id = useId();
  const { units } = useUnits();
  const showAssumptions = Boolean(onAmbientTempFChange || onVoltageVChange || onPhasesChange);

  return (
    <div className="hardware-panel">
      {showAssumptions && (
        <div className="builder-grid" role="group" aria-label="Supply assumptions">
          {onAmbientTempFChange && (
            <label className="field" htmlFor={`${id}-ambient-f`}>
              <span>Ambient temp (°F)</span>
              <input
                id={`${id}-ambient-f`}
                type="number"
                step="5"
                value={ambientTempF}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  if (Number.isFinite(val)) onAmbientTempFChange(val);
                }}
              />
            </label>
          )}
          {onVoltageVChange && (
            <label className="field" htmlFor={`${id}-voltage-v`}>
              <span>Supply voltage (V)</span>
              <input
                id={`${id}-voltage-v`}
                type="number"
                min="100"
                step="1"
                value={voltageV}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  if (Number.isFinite(val) && val > 0) onVoltageVChange(val);
                }}
              />
            </label>
          )}
          {onPhasesChange && (
            <label className="field" htmlFor={`${id}-phases`}>
              <span>Phases</span>
              <select
                id={`${id}-phases`}
                value={phases}
                onChange={(e) => onPhasesChange(Number(e.target.value) === 3 ? 3 : 1)}
              >
                <option value={1}>1-phase</option>
                <option value={3}>3-phase</option>
              </select>
            </label>
          )}
        </div>
      )}

      {isLoading ? (
        <p className="muted">Sizing hardware &amp; supply…</p>
      ) : error ? (
        <ErrorAlert error={error} />
      ) : !hardware ? (
        <p className="muted">{emptyMessage}</p>
      ) : (
        <>
          <div>
            <h3>{hardware.name} — Hardware &amp; Supply</h3>
            <p className="muted">Firing kind: {hardware.firing_kind}</p>
          </div>

          {!hardware.steel && !hardware.electric && !hardware.gas ? (
            <p className="muted">
              No structural steel, electric supply, or gas supply hardware required.
            </p>
          ) : (
            <div className="hardware-grid">
              {hardware.steel && <SteelSection steel={hardware.steel} units={units} />}
              {hardware.electric && <ElectricSection electric={hardware.electric} units={units} />}
              {hardware.gas && <GasSection gas={hardware.gas} />}
            </div>
          )}

          <NotesList notes={hardware.notes} />
          <aside className="safety-notice" role="note" aria-label="Electrical and gas safety notice">
            <strong>Code &amp; life-safety notice:</strong> Hardware sizing values are estimates
            only. Have a licensed electrician verify breakers, conductors, grounding, GFCI/disconnects,
            and NEC compliance, and have a qualified gas fitter verify fuel piping, shutoffs,
            regulator sizing, and NFPA 54 / 58 / 86 venting and clearances before installation.
          </aside>
        </>
      )}
    </div>
  );
}
