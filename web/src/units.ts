// Unit preference (Metric / Imperial) persisted in localStorage, plus SI conversion helpers.
import { createContext, createElement, type ReactNode, useContext, useState } from "react";

import type { V2Band } from "./api";

export type UnitSystem = "metric" | "imperial";
export type LengthUnit = "m" | "in" | "ft";

export const UNIT_SYSTEMS: [UnitSystem, string][] = [
  ["metric", "Metric (SI)"],
  ["imperial", "Imperial (US)"],
];

const KEY = "kilndesigner.units";
const LENGTH_UNIT_KEY = "kilndesigner.lengthUnit";
const DEFAULT_UNITS: UnitSystem = "metric";
const DEFAULT_LENGTH_UNIT: LengthUnit = "m";

const isUnitSystem = (v: unknown): v is UnitSystem => v === "metric" || v === "imperial";
const isLengthUnit = (v: unknown): v is LengthUnit => v === "m" || v === "in" || v === "ft";

/** Read the stored unit system from localStorage, falling back to metric on error. */
export function loadUnits(): UnitSystem {
  try {
    const saved = localStorage.getItem(KEY);
    return isUnitSystem(saved) ? saved : DEFAULT_UNITS;
  } catch {
    return DEFAULT_UNITS;
  }
}

/** Persist the chosen unit system in localStorage, ignoring storage quota/access errors. */
export function saveUnits(system: UnitSystem): void {
  try {
    localStorage.setItem(KEY, system);
  } catch {
    // Storage is blocked (e.g. private browsing): the choice lasts for this session.
  }
}

/** Read the stored designer length unit (`m` | `in` | `ft`) from localStorage. */
export function loadLengthUnit(fallbackSystem?: UnitSystem): LengthUnit {
  try {
    const saved = localStorage.getItem(LENGTH_UNIT_KEY);
    if (isLengthUnit(saved)) {
      if (fallbackSystem === "imperial" && saved === "m") return "in";
      if (fallbackSystem === "metric" && saved !== "m") return "m";
      return saved;
    }
  } catch {
    // Storage blocked: fall back to system default.
  }
  return fallbackSystem === "imperial" ? "in" : DEFAULT_LENGTH_UNIT;
}

/** Persist the chosen designer length unit in localStorage. */
export function saveLengthUnit(unit: LengthUnit): void {
  try {
    localStorage.setItem(LENGTH_UNIT_KEY, unit);
  } catch {
    // Storage blocked: lasts for this session.
  }
}

interface UnitsContextValue {
  units: UnitSystem;
  setUnits: (system: UnitSystem) => void;
  lengthUnit: LengthUnit;
  setLengthUnit: (unit: LengthUnit) => void;
  hasProvider?: boolean;
}

const UnitsContext = createContext<UnitsContextValue>({
  units: DEFAULT_UNITS,
  setUnits: () => {},
  lengthUnit: DEFAULT_LENGTH_UNIT,
  setLengthUnit: () => {},
  hasProvider: false,
});

/** Provide the user's preferred unit system (persisted in localStorage) to descendants. */
export function UnitsProvider({ children }: { children: ReactNode }) {
  const [units, setUnitsState] = useState<UnitSystem>(loadUnits);
  const [lengthUnit, setLengthUnitState] = useState<LengthUnit>(() => loadLengthUnit(loadUnits()));

  const setUnits = (next: UnitSystem) => {
    setUnitsState(next);
    saveUnits(next);
    if (next === "metric") {
      setLengthUnitState("m");
      saveLengthUnit("m");
    } else if (lengthUnit === "m") {
      let savedImperial: LengthUnit = "in";
      try {
        const stored = localStorage.getItem(LENGTH_UNIT_KEY);
        if (stored === "ft" || stored === "in") savedImperial = stored;
      } catch {
        // ignore storage errors
      }
      setLengthUnitState(savedImperial);
      saveLengthUnit(savedImperial);
    }
  };

  const setLengthUnit = (next: LengthUnit) => {
    setLengthUnitState(next);
    saveLengthUnit(next);
    const nextSystem: UnitSystem = next === "m" ? "metric" : "imperial";
    setUnitsState(nextSystem);
    saveUnits(nextSystem);
  };

  return createElement(
    UnitsContext.Provider,
    { value: { units, setUnits, lengthUnit, setLengthUnit, hasProvider: true } },
    children,
  );
}

/** Read the active unit system, defaulting safely to metric when outside UnitsProvider. */
export function useUnits(): UnitsContextValue {
  return useContext(UnitsContext);
}

/** Designer hook supporting inline `in` | `ft` | `m` switching even outside `UnitsProvider`. */
export function useDesignerUnits(): UnitsContextValue {
  const ctx = useContext(UnitsContext);
  const [localLengthUnit, setLocalLengthUnit] = useState<LengthUnit>(DEFAULT_LENGTH_UNIT);
  if (ctx.hasProvider) return ctx;
  const localUnits: UnitSystem = localLengthUnit === "m" ? "metric" : "imperial";
  return {
    units: localUnits,
    setUnits: (system: UnitSystem) => {
      setLocalLengthUnit(system === "imperial" ? "in" : "m");
    },
    lengthUnit: localLengthUnit,
    setLengthUnit: setLocalLengthUnit,
    hasProvider: false,
  };
}

/** Convert Kelvin to °C (metric) or °F (imperial). */
export function tempFromK(kelvin: number, system: UnitSystem): number {
  const celsius = kelvin - 273.15;
  return system === "imperial" ? (celsius * 9) / 5 + 32 : celsius;
}

/** Temperature display symbol for the chosen unit system. */
export function tempUnit(system: UnitSystem): "°C" | "°F" {
  return system === "imperial" ? "°F" : "°C";
}

/** A cone as it is said: "cone 10", whether the design wrote "10" or "cone 10". */
export function coneLabel(cone: string): string {
  return /^cone\b/i.test(cone.trim()) ? cone.trim() : `cone ${cone.trim()}`;
}

/** How many of a design's values are still open, as the check line says it. */
export function leftOpenText(count: number): string {
  if (count === 0) return "nothing left open";
  return `${count} ${count === 1 ? "value" : "values"} left open`;
}

const JOULES_PER_KWH = 3_600_000;
const JOULES_PER_KBTU = 1_055_055.85262;
const M_TO_IN = 1 / 0.0254;
const M_TO_FT = 1 / 0.3048;
const MM_TO_IN = 1 / 25.4;
const M2_TO_FT2 = 1 / (0.3048 * 0.3048);
const M2_TO_IN2 = 1 / (0.0254 * 0.0254);
const M3_TO_FT3 = 1 / (0.3048 * 0.3048 * 0.3048);
const LITERS_PER_FT3 = 28.316846592;
const KWH_TO_KBTU = JOULES_PER_KWH / JOULES_PER_KBTU;
const W_TO_BTU_HR = 3.412141633;
const PA_PER_IN_WC = 249.0889;
const N_TO_LBF = 0.2248089431;
const NM_TO_LBF_FT = 0.7375621493;
const KPA_TO_PSF = 20.885434233;
const MPA_TO_KSI = 0.1450377377;
const N_PER_M_TO_LBF_PER_FT = N_TO_LBF / 3.280839895;
const PA_TO_PSI = 0.0001450377377;
const KG_TO_LB = 2.20462262185;
const KG_M3_TO_LB_FT3 = KG_TO_LB / M3_TO_FT3;

/** Convert metres to display length unit (`m` | `in` | `ft`). */
export function mToLength(meters: number, unit: LengthUnit): number {
  if (unit === "in") return meters * M_TO_IN;
  if (unit === "ft") return meters * M_TO_FT;
  return meters;
}

/** Convert display length unit (`m` | `in` | `ft`) back to metres. */
export function lengthToM(value: number, unit: LengthUnit): number {
  if (unit === "in") return value * 0.0254;
  if (unit === "ft") return value * 0.3048;
  return value;
}

/** Convert square metres to display area unit (`m²` | `in²` | `ft²`). */
export function m2ToArea(m2: number, unit: LengthUnit): number {
  if (unit === "in") return m2 * M2_TO_IN2;
  if (unit === "ft") return m2 * M2_TO_FT2;
  return m2;
}

/** Convert display area unit back to square metres. */
export function areaToM2(value: number, unit: LengthUnit): number {
  if (unit === "in") return value / M2_TO_IN2;
  if (unit === "ft") return value / M2_TO_FT2;
  return value;
}

/** Display label for area matching the active length unit. */
export function areaUnitLabel(unit: LengthUnit): "m²" | "in²" | "ft²" {
  if (unit === "in") return "in²";
  if (unit === "ft") return "ft²";
  return "m²";
}

/** Convert litres to cubic feet. */
export function litersToFt3(liters: number): number {
  return liters / LITERS_PER_FT3;
}

/** Convert cubic feet to litres. */
export function ft3ToLiters(ft3: number): number {
  return ft3 * LITERS_PER_FT3;
}

/** Convert °C to °C (metric) or °F (imperial). */
export function cToTemp(celsius: number, system: UnitSystem): number {
  return system === "imperial" ? (celsius * 9) / 5 + 32 : celsius;
}

/** Convert °C/°F back to °C. */
export function tempToC(value: number, system: UnitSystem): number {
  return system === "imperial" ? ((value - 32) * 5) / 9 : value;
}

/** Convert temperature ramp rate (°C/hr) without offset to °F/hr when imperial. */
export function cRateToDisplay(rateCPerHr: number, system: UnitSystem): number {
  return system === "imperial" ? rateCPerHr * 1.8 : rateCPerHr;
}

/** Convert displayed ramp rate back to °C/hr without offset. */
export function displayRateToC(rate: number, system: UnitSystem): number {
  return system === "imperial" ? rate / 1.8 : rate;
}

/** Convert Pa to Pa (metric) or in WC (imperial). */
export function paToDisplayPressure(pa: number, system: UnitSystem): number {
  return system === "imperial" ? pa / PA_PER_IN_WC : pa;
}

/** Convert displayed pressure back to Pa. */
export function displayPressureToPa(value: number, system: UnitSystem): number {
  return system === "imperial" ? value * PA_PER_IN_WC : value;
}

/** Convert burner power W to W (metric) or BTU/hr (imperial). */
export function wToDisplayBurnerPower(watts: number, system: UnitSystem): number {
  return system === "imperial" ? watts * W_TO_BTU_HR : watts;
}

/** Convert displayed burner power back to W. */
export function displayBurnerPowerToW(value: number, system: UnitSystem): number {
  return system === "imperial" ? value / W_TO_BTU_HR : value;
}

/** Format a length in metres using the explicit designer length unit (`m` | `in` | `ft`). */
export function formatLengthInUnit(meters: number, unit: LengthUnit): string {
  if (!Number.isFinite(meters)) return String(meters);
  const val = mToLength(meters, unit);
  const digits = unit === "in" ? 1 : 2;
  return `${Number(val.toFixed(digits))} ${unit}`;
}

/** Convert Joules to kWh (metric) or kBTU (imperial). */
export function energyFromJ(joules: number, system: UnitSystem): { value: number; unit: "kWh" | "kBTU" } {
  return system === "imperial"
    ? { value: joules / JOULES_PER_KBTU, unit: "kBTU" }
    : { value: joules / JOULES_PER_KWH, unit: "kWh" };
}

/** Format a length in metres cleanly for blueprint callouts (m / mm or in / ft). */
export function formatLengthM(meters: number, system: UnitSystem): string {
  if (!Number.isFinite(meters)) return String(meters);
  if (system === "imperial") {
    const inches = meters * M_TO_IN;
    if (Math.abs(inches) >= 36) {
      return `${Number((inches / 12).toFixed(1))} ft`;
    }
    return `${Number(inches.toFixed(1))} in`;
  }
  if (meters !== 0 && Math.abs(meters) < 0.01) {
    return `${Number((meters * 1000).toFixed(1))} mm`;
  }
  return `${Number(meters.toFixed(2))} m`;
}

/** Format a numeric scalar cleanly, using scientific notation for very small non-zero values. */
export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return String(value);
  if (value !== 0 && Math.abs(value) < 0.001) return value.toExponential(3);
  return String(Number(value.toFixed(4)));
}

function convertToImperial(value: number, unit: string): { value: number; unit: string } {
  switch (unit) {
    case "K":
      return { value: tempFromK(value, "imperial"), unit: "°F" };
    case "°C":
    case "degC":
      return { value: (value * 9) / 5 + 32, unit: "°F" };
    case "m":
      return { value: value * M_TO_IN, unit: "in" };
    case "mm":
      return { value: value * MM_TO_IN, unit: "in" };
    case "m²":
    case "m^2":
    case "m**2":
      return { value: value * M2_TO_FT2, unit: "ft²" };
    case "m³":
    case "m^3":
    case "m**3":
      return { value: value * M3_TO_FT3, unit: "ft³" };
    case "J":
      return energyFromJ(value, "imperial");
    case "kWh":
      return { value: value * KWH_TO_KBTU, unit: "kBTU" };
    case "W":
      return { value: value * KWH_TO_KBTU, unit: "BTU/h" };
    case "kW":
      return { value: value * KWH_TO_KBTU, unit: "kBTU/h" };
    case "kW/m³":
    case "kW/m^3":
    case "kW/m**3":
      return { value: value * (KWH_TO_KBTU / M3_TO_FT3), unit: "kBTU/(h·ft³)" };
    case "N/m":
      return { value: value * N_PER_M_TO_LBF_PER_FT, unit: "lbf/ft" };
    case "N":
      return { value: value * N_TO_LBF, unit: "lbf" };
    case "N·m":
      return { value: value * NM_TO_LBF_FT, unit: "lbf·ft" };
    case "Pa":
      return { value: value * PA_TO_PSI, unit: "psi" };
    case "kPa":
      return { value: value * KPA_TO_PSF, unit: "psf" };
    case "MPa":
      return { value: value * MPA_TO_KSI, unit: "ksi" };
    case "kg":
      return { value: value * KG_TO_LB, unit: "lb" };
    case "kg/m³":
    case "kg/m^3":
    case "kg/m**3":
      return { value: value * KG_M3_TO_LB_FT3, unit: "lb/ft³" };
    default:
      return { value, unit };
  }
}

/** The engine's SI units as a potter reads them: °C for a temperature, m² and m³ for `m**2`. */
function tidyMetric(value: number, unit: string): { value: number; unit: string } {
  switch (unit) {
    case "K":
      return { value: tempFromK(value, "metric"), unit: "°C" };
    case "degC":
      return { value, unit: "°C" };
    case "m^2":
    case "m**2":
      return { value, unit: "m²" };
    case "m^3":
    case "m**3":
      return { value, unit: "m³" };
    case "kg/m^3":
    case "kg/m**3":
      return { value, unit: "kg/m³" };
    case "kW/m^3":
    case "kW/m**3":
      return { value, unit: "kW/m³" };
    default:
      return { value, unit };
  }
}

export function convertMetricValue(
  value: number,
  unit: string | undefined,
  system: UnitSystem,
): { value: number; unit?: string } {
  if (!unit || unit === "1") {
    return { value, unit };
  }
  return system === "metric" ? tidyMetric(value, unit) : convertToImperial(value, unit);
}

function withUnit(text: string, unit?: string): string {
  return unit && unit !== "1" ? `${text} ${unit}` : text;
}

/** Format a scalar metric with its unit, converting from SI when Imperial is selected. */
export function formatValue(value: number, unit: string | undefined, system: UnitSystem): string {
  if (!Number.isFinite(value)) return String(value);
  const converted = convertMetricValue(value, unit, system);
  return withUnit(formatNumber(converted.value), converted.unit);
}

/** Format a low/high/nominal band with unit conversion. */
export function formatBand(band: V2Band, unit: string | undefined, system: UnitSystem): string {
  const sample = band.lo ?? band.hi ?? band.nominal;
  const outUnit = sample != null ? convertMetricValue(sample, unit, system).unit : unit;
  const suffix = outUnit && outUnit !== "1" ? ` ${outUnit}` : "";
  const fmt = (n: number) => formatNumber(convertMetricValue(n, unit, system).value);

  let range = "";
  if (band.lo != null && band.hi != null) {
    range = `${fmt(band.lo)}–${fmt(band.hi)}${suffix}`;
  } else if (band.lo != null) {
    range = `>= ${fmt(band.lo)}${suffix}`;
  } else if (band.hi != null) {
    range = `<= ${fmt(band.hi)}${suffix}`;
  }
  const nominal = band.nominal != null ? `nominal ${fmt(band.nominal)}${suffix}` : "";
  if (range && nominal) return `${range} (${nominal})`;
  return range || nominal || "not modelled";
}
