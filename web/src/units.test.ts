import { createElement } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  coneLabel,
  convertMetricValue,
  energyFromJ,
  formatBand,
  formatLengthM,
  formatNumber,
  formatValue,
  leftOpenText,
  loadUnits,
  saveUnits,
  tempFromK,
  tempUnit,
  UnitsProvider,
  useUnits,
} from "./units";
import { appendSnippet, readQuickFields, setDesignName, setTargetCone } from "./yamlQuickEdit";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("units preference and context", () => {
  it("loads, saves, and handles invalid or blocked localStorage gracefully", () => {
    expect(loadUnits()).toBe("metric");
    saveUnits("imperial");
    expect(loadUnits()).toBe("imperial");
    localStorage.setItem("kilndesigner.units", "furlongs");
    expect(loadUnits()).toBe("metric");

    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    expect(loadUnits()).toBe("metric");

    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("quota", "QuotaExceededError");
    });
    expect(() => saveUnits("imperial")).not.toThrow();
  });

  it("provides unit context and falls back safely without a provider", () => {
    function Probe() {
      const { units, setUnits } = useUnits();
      return createElement(
        "button",
        { type: "button", onClick: () => setUnits(units === "metric" ? "imperial" : "metric") },
        units,
      );
    }

    render(createElement(Probe));
    const standalone = screen.getByRole("button");
    expect(standalone.textContent).toBe("metric");
    fireEvent.click(standalone);
    expect(standalone.textContent).toBe("metric");
    cleanup();

    render(createElement(UnitsProvider, null, createElement(Probe)));
    const provided = screen.getByRole("button");
    expect(provided.textContent).toBe("metric");
    act(() => {
      fireEvent.click(provided);
    });
    expect(provided.textContent).toBe("imperial");
    expect(localStorage.getItem("kilndesigner.units")).toBe("imperial");
  });
});

describe("unit conversions and formatting", () => {
  it("converts temperature, energy, and length cleanly", () => {
    expect(tempUnit("metric")).toBe("°C");
    expect(tempUnit("imperial")).toBe("°F");
    expect(tempFromK(273.15, "metric")).toBeCloseTo(0);
    expect(tempFromK(373.15, "imperial")).toBeCloseTo(212);

    expect(energyFromJ(3_600_000, "metric")).toEqual({ value: 1, unit: "kWh" });
    const kbtu = energyFromJ(1_055_055.85262, "imperial");
    expect(kbtu.unit).toBe("kBTU");
    expect(kbtu.value).toBeCloseTo(1, 5);

    expect(formatLengthM(0.91, "metric")).toBe("0.91 m");
    expect(formatLengthM(0.005, "metric")).toBe("5 mm");
    expect(formatLengthM(0, "metric")).toBe("0 m");
    expect(formatLengthM(0.91, "imperial")).toBe("35.8 in");
    expect(formatLengthM(1.9812, "imperial")).toBe("6.5 ft");
    expect(formatLengthM(Number.NaN, "imperial")).toBe("NaN");
  });

  it("formats scalar values and bands in metric and imperial across supported units", () => {
    expect(formatNumber(0.0005)).toBe("5.000e-4");
    expect(formatNumber(12.34567)).toBe("12.3457");
    expect(formatNumber(Number.POSITIVE_INFINITY)).toBe("Infinity");

    // Metric shows the engine's SI as a potter reads it: °C, and m² and m³ written properly
    expect(formatValue(1573.15, "K", "metric")).toBe("1300 °C");
    expect(formatValue(20, "degC", "metric")).toBe("20 °C");
    expect(formatValue(2, "m^2", "metric")).toBe("2 m²");
    expect(formatValue(2, "m**2", "metric")).toBe("2 m²");
    expect(formatValue(2, "m^3", "metric")).toBe("2 m³");
    expect(formatValue(480, "kg/m^3", "metric")).toBe("480 kg/m³");
    expect(formatValue(480, "kg/m**3", "metric")).toBe("480 kg/m³");
    expect(formatValue(3, "N/m", "metric")).toBe("3 N/m");
    expect(formatBand({ lo: 293.15, hi: 1573.15, nominal: null }, "K", "metric")).toBe(
      "20–1300 °C",
    );
    expect(coneLabel("10")).toBe("cone 10");
    expect(coneLabel(" Cone 06 ")).toBe("Cone 06");
    expect(leftOpenText(0)).toBe("nothing left open");
    expect(leftOpenText(1)).toBe("1 value left open");
    expect(leftOpenText(29)).toBe("29 values left open");

    expect(formatValue(1573.15, "K", "imperial")).toBe("2372 °F");
    expect(formatValue(100, "°C", "imperial")).toBe("212 °F");
    expect(formatValue(0, "degC", "imperial")).toBe("32 °F");
    expect(formatValue(0.254, "m", "imperial")).toBe("10 in");
    expect(formatValue(25.4, "mm", "imperial")).toBe("1 in");
    expect(formatValue(1, "m²", "imperial")).toBe("10.7639 ft²");
    expect(formatValue(1, "m^2", "imperial")).toBe("10.7639 ft²");
    expect(formatValue(1, "m**2", "imperial")).toBe("10.7639 ft²");
    expect(formatValue(0.56633, "m**3", "metric")).toBe("0.5663 m³");
    expect(formatValue(1, "m³", "imperial")).toBe("35.3147 ft³");
    expect(formatValue(1, "m^3", "imperial")).toBe("35.3147 ft³");
    expect(formatValue(1_055_055.85262, "J", "imperial")).toBe("1 kBTU");
    expect(formatValue(1, "kWh", "imperial")).toBe("3.4121 kBTU");
    expect(formatValue(1000, "W", "imperial")).toBe("3412.1416 BTU/h");
    expect(formatValue(1, "kW", "imperial")).toBe("3.4121 kBTU/h");
    expect(formatValue(35.3147, "kW/m³", "imperial")).toBe("3.4121 kBTU/(h·ft³)");
    expect(formatValue(35.3147, "kW/m^3", "imperial")).toBe("3.4121 kBTU/(h·ft³)");
    expect(formatValue(35.3147, "kW/m**3", "imperial")).toBe("3.4121 kBTU/(h·ft³)");
    expect(formatValue(20, "kW/m^3", "metric")).toBe("20 kW/m³");
    expect(formatValue(20, "kW/m**3", "metric")).toBe("20 kW/m³");
    expect(convertMetricValue(10, "1", "imperial")).toEqual({ value: 10, unit: "1" });
    expect(formatValue(14.5939, "N/m", "imperial")).toBe("1 lbf/ft");
    expect(formatValue(6894.757, "Pa", "imperial")).toBe("1 psi");
    expect(formatValue(1, "kg", "imperial")).toBe("2.2046 lb");
    expect(formatValue(16.0185, "kg/m³", "imperial")).toBe("1 lb/ft³");
    expect(formatValue(16.0185, "kg/m^3", "imperial")).toBe("1 lb/ft³");
    expect(formatValue(16.0185, "kg/m**3", "imperial")).toBe("1 lb/ft³");
    expect(formatValue(4, "1", "imperial")).toBe("4");
    expect(formatValue(7, "custom", "imperial")).toBe("7 custom");
    expect(formatValue(Number.POSITIVE_INFINITY, "K", "imperial")).toBe("Infinity");

    expect(formatBand({ lo: 40.2, hi: 80.4, nominal: 60.3 }, "kg", "metric")).toBe(
      "40.2–80.4 kg (nominal 60.3 kg)",
    );
    expect(formatBand({ lo: 0, hi: 100, nominal: 50 }, "°C", "imperial")).toBe(
      "32–212 °F (nominal 122 °F)",
    );
    expect(formatBand({ lo: 5, hi: null, nominal: null }, "kg", "metric")).toBe(">= 5 kg");
    expect(formatBand({ lo: null, hi: 12, nominal: null }, "kg", "metric")).toBe("<= 12 kg");
    expect(formatBand({ lo: null, hi: null, nominal: 8 }, undefined, "metric")).toBe("nominal 8");
    expect(formatBand({ lo: null, hi: null, nominal: null }, "kg", "metric")).toBe("not modelled");
  });
});

describe("yamlQuickEdit", () => {
  it("reads name, target cone, and primary fuel across YAML shapes", () => {
    const src = [
      "# Top comment",
      "schema: 2",
      "name: 'Olsen: wood kiln'",
      "parts:",
      "  burner_fuel:",
      "    kind: fuel",
      "    fuel: {status: user, value: propane}",
      "firing:",
      "  # firing comment",
      '  target: "cone 10"',
    ].join("\n");
    expect(readQuickFields(src)).toEqual({
      name: "Olsen: wood kiln",
      cone: "10",
      fuel: "propane",
    });

    const electric = [
      "schema: 2",
      'name: "Electric \\"test\\"" # inline comment',
      "parts:",
      "  elements:",
      "    kind: elements",
      "firing:",
      "  targets:",
      "    top:",
      "      cone: {status: user, value: '06'}",
    ].join("\n");
    expect(readQuickFields(electric)).toEqual({
      name: 'Electric "test"',
      cone: "06",
      fuel: "electric",
    });

    const listFuels = ["fuels:", "  # comment", "  - wood"].join("\n");
    expect(readQuickFields(listFuels)).toEqual({ name: "", cone: "", fuel: "wood" });
    expect(readQuickFields("fuels: [natural-gas, oil]\n")).toEqual({
      name: "",
      cone: "",
      fuel: "natural-gas",
    });
  });

  it("updates name, target cone, and appends snippets while preserving comments", () => {
    const base = "# keep me\nschema: 2\nname: Old name\nfiring:\n  # keep firing comment\n  target: cone 8\n";
    const renamed = setDesignName(base, "New: Kiln");
    expect(renamed).toContain("# keep me");
    expect(renamed).toContain("name: 'New: Kiln'");
    expect(readQuickFields(renamed).name).toBe("New: Kiln");

    const insertedName = setDesignName("# header\nschema: 2\n", "Inserted");
    expect(insertedName).toBe("# header\nschema: 2\nname: Inserted\n");

    const noSchemaName = setDesignName("# header\nmode: user\n", "TopName");
    expect(noSchemaName).toBe("# header\nname: TopName\nmode: user\n");

    const retargeted = setTargetCone(base, "10");
    expect(retargeted).toContain("# keep firing comment");
    expect(retargeted).toContain("  target: cone 10");

    const inlineCone = "firing:\n  targets:\n    top:\n      cone: {status: user, value: '10'}\n";
    expect(setTargetCone(inlineCone, "6")).toContain("value: '6'");

    const scalarCone = "firing:\n  cone: 10\n";
    expect(setTargetCone(scalarCone, "04")).toContain("  cone: '04'");

    const emptyFiring = "firing:\n  atmosphere: reduction\nother: 1\n";
    expect(setTargetCone(emptyFiring, "12")).toContain("firing:\n  target: cone 12\n");

    const noFiring = "schema: 2\nname: Simple";
    expect(setTargetCone(noFiring, "10")).toBe("schema: 2\nname: Simple\n\nfiring:\n  target: cone 10\n");
    expect(setTargetCone(base, "")).toContain("  target: ''");

    expect(appendSnippet("schema: 2\r\n", "- material: ifb-k23\r\n")).toBe(
      "schema: 2\r\n- material: ifb-k23\r\n",
    );
    expect(appendSnippet("", "alloy: kanthal-a1")).toBe("alloy: kanthal-a1\n");
    expect(appendSnippet("schema: 2\n", "   ")).toBe("schema: 2\n");
  });
});
