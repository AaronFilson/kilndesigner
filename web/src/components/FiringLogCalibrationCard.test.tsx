import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { UnitsProvider } from "../units";
import {
  FiringLogCalibrationCard,
  type FiringLogComparisonData,
} from "./FiringLogCalibrationCard";

const SAMPLE_RESULT: FiringLogComparisonData = {
  format_name: "bartlett_genesis_csv",
  point_count: 12,
  duration_hours: 3.5,
  rmse_k: 25.0,
  rmse_f: 45.0,
  max_abs_error_k: 42.0,
  measured_peak_c: 1280.0,
  predicted_peak_c: 1300.0,
  ramp_rate_mae_c_hr: 18.5,
  calibrated: true,
  conductivity_scale: 1.182,
  loss_scale: 0.945,
  calibrated_rmse_k: 6.2,
  calibrated_rmse_f: 11.2,
  warnings: ["Deduplicated 1 duplicate timestamp(s)"],
  trace: [
    { time_hr: 0.0, measured_c: 25.0, predicted_c: 25.0, calibrated_c: 25.0 },
    { time_hr: 1.5, measured_c: 620.0, predicted_c: 660.0, calibrated_c: 626.0 },
    { time_hr: 3.5, measured_c: 1280.0, predicted_c: 1300.0, calibrated_c: 1284.0 },
  ],
};

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("FiringLogCalibrationCard", () => {
  it("renders initial calibrated result in metric units with inline SVG overlay", () => {
    render(
      <UnitsProvider>
        <FiringLogCalibrationCard source="schema: 2" initialResult={SAMPLE_RESULT} />
      </UnitsProvider>,
    );

    expect(screen.getByText("bartlett_genesis_csv")).toBeTruthy();
    expect(screen.getByText("12 pts / 3.50 hr")).toBeTruthy();
    expect(screen.getByText("45.0 °F / 25.0 °C")).toBeTruthy();
    expect(screen.getByText("11.2 °F / 6.2 °C")).toBeTruthy();
    expect(screen.getByText("+20.0 °C")).toBeTruthy();
    expect(screen.getByText("18.5 °C/hr")).toBeTruthy();
    expect(screen.getByText("1.182")).toBeTruthy();
    expect(screen.getByText("0.945")).toBeTruthy();
    expect(screen.getByText("Deduplicated 1 duplicate timestamp(s)")).toBeTruthy();

    const chart = screen.getByRole("img", { name: "Firing log overlay chart (°C)" });
    expect(chart.querySelectorAll("path").length).toBe(3);
  });

  it("respects imperial units from UnitsProvider and hides calibrated curve when uncalibrated", () => {
    localStorage.setItem("kilndesigner.units", "imperial");
    const uncal: FiringLogComparisonData = {
      ...SAMPLE_RESULT,
      calibrated: false,
      warnings: [],
    };
    render(
      <UnitsProvider>
        <FiringLogCalibrationCard source="schema: 2" initialResult={uncal} />
      </UnitsProvider>,
    );

    expect(screen.getByText("+36.0 °F")).toBeTruthy();
    expect(screen.getByText("33.3 °F/hr")).toBeTruthy();
    expect(screen.queryByText("Calibrated RMSE")).toBeNull();
    const chart = screen.getByRole("img", { name: "Firing log overlay chart (°F)" });
    expect(chart.querySelectorAll("path").length).toBe(2);
  });

  it("handles file upload, format selection, calibration toggle, and onCompare submission", async () => {
    const onCompare = vi.fn(async () => SAMPLE_RESULT);
    render(
      <UnitsProvider>
        <FiringLogCalibrationCard source="name: test" onCompare={onCompare} />
      </UnitsProvider>,
    );

    fireEvent.change(screen.getByLabelText("Firing log format"), {
      target: { value: "kiln_controller_json" },
    });
    fireEvent.click(screen.getByLabelText("Calibrate wall parameters"));

    const fileInput = screen.getByLabelText("Upload firing log file");
    const file = new File(['{"log":[]}'], "firing.json", { type: "application/json" });
    Object.defineProperty(file, "text", {
      value: vi.fn(async () => '{"log":[{"time":0,"temp":20}]}'),
    });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByText("Loaded file: firing.json")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Compare firing log" }));

    await waitFor(() => {
      expect(onCompare).toHaveBeenCalledWith({
        source: "name: test",
        logText: '{"log":[{"time":0,"temp":20}]}',
        formatHint: "kiln_controller_json",
        calibrate: false,
      });
    });
    expect(screen.getByText("bartlett_genesis_csv")).toBeTruthy();
  });

  it("shows validation and service errors cleanly", async () => {
    const { rerender } = render(
      <UnitsProvider>
        <FiringLogCalibrationCard source="s" />
      </UnitsProvider>,
    );

    // Empty input
    fireEvent.click(screen.getByRole("button", { name: "Compare firing log" }));
    expect(
      screen.getByRole("alert").textContent,
    ).toContain("Upload a firing log file or paste log contents first.");

    // Missing onCompare handler
    fireEvent.change(screen.getByLabelText("Firing log text"), {
      target: { value: "time,temp\n0,20\n10,30\n20,40" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Compare firing log" }));
    expect(
      screen.getByRole("alert").textContent,
    ).toContain("Firing-log comparison service is not configured.");

    // Failing onCompare call
    const failingCompare = vi.fn(async () => {
      throw new Error("Bad CSV header");
    });
    rerender(
      <UnitsProvider>
        <FiringLogCalibrationCard source="s" onCompare={failingCompare} />
      </UnitsProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Compare firing log" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Bad CSV header");
    });

    // File read failure
    const badFile = new File(["x"], "bad.csv", { type: "text/csv" });
    Object.defineProperty(badFile, "text", {
      value: vi.fn(async () => {
        throw new Error("Read failed");
      }),
    });
    fireEvent.change(screen.getByLabelText("Upload firing log file"), {
      target: { files: [badFile] },
    });
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Read failed");
    });

    // Empty file selection is ignored gracefully
    fireEvent.change(screen.getByLabelText("Upload firing log file"), {
      target: { files: [] },
    });
  });

  it("renders cleanly when trace is empty", () => {
    render(
      <UnitsProvider>
        <FiringLogCalibrationCard
          source="s"
          initialResult={{ ...SAMPLE_RESULT, trace: [], predicted_peak_c: 1270.0 }}
        />
      </UnitsProvider>,
    );

    expect(screen.getByText("-10.0 °C")).toBeTruthy();
    expect(screen.queryByRole("img")).toBeNull();
  });
});
