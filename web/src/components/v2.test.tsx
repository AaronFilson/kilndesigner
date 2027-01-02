import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { EditorView } from "@uiw/react-codemirror";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  Library,
  V2BomResponse,
  V2BrickScheduleResponse,
  V2BuilderDraft,
  V2CheckFinding,
  V2CheckSheet,
  V2EngineeringResponse,
  V2HardwareResponse,
  V2SchedulePreset,
  V2ScheduleResponse,
} from "@kilndesigner/api-client";
import type { V2Report } from "../api";
import type { V2GeometryPreview, V2ResolvedMeshResponse } from "../geometryTypes";
import { UnitsProvider } from "../units";
import { AppearanceMenu } from "./AppearanceMenu";
import { KilnCoursesView } from "./KilnCoursesView";
import { KilnDrawing2D } from "./KilnDrawing2D";
import { KilnFormEditor } from "./KilnFormEditor";
import { KilnViewer3D } from "./KilnViewer3D";
import { KilnWizard } from "./KilnWizard";
import { LibraryDrawer } from "./LibraryDrawer";
import { extent, LineChart, linePath, ticks } from "./LineChart";
import { ErrorAlert, Problems, where } from "./Problems";
import { QuickEditBar } from "./QuickEditBar";
import { V2BomView } from "./V2BomView";
import { V2ChecksView } from "./V2ChecksView";
import { V2FiringChart } from "./V2FiringChart";
import { V2HardwareView } from "./V2HardwareView";
import { V2ReportView } from "./V2ReportView";
import { V2ScheduleView } from "./V2ScheduleView";
import { V2SheetChecksView } from "./V2SheetChecksView";

const server = vi.hoisted(() => {
  class PageRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(typeof input === "string" ? new URL(input, location.href) : input, init);
    }
  }
  const routes = new Map<string, (request: Request) => Response | Promise<Response>>();
  const log: string[] = [];
  const sent: Record<string, unknown> = {};
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new PageRequest(input, init);
    const route = `${request.method} ${new URL(request.url).pathname}`;
    log.push(route);
    if (request.method === "POST") {
      const text = await request.clone().text();
      if (text) sent[route] = JSON.parse(text);
    }
    const answer = routes.get(route);
    return answer ? answer(request) : new Response(null, { status: 404, statusText: "Not Found" });
  });
  vi.stubGlobal("Request", PageRequest);
  vi.stubGlobal("fetch", fetch);
  return { routes, log, sent };
});

window.scrollTo = () => {};

const noRect = { x: 0, y: 0, width: 0, height: 0, top: 0, right: 0, bottom: 0, left: 0, toJSON: () => ({}) };
Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
Range.prototype.getBoundingClientRect = () => noRect as DOMRect;

const json = (data: unknown, status = 200, statusText = "OK") =>
  new Response(JSON.stringify(data), {
    status,
    statusText,
    headers: { "Content-Type": "application/json" },
  });

afterEach(() => {
  cleanup();
  localStorage.clear();
  server.routes.clear();
  server.log.length = 0;
  for (const key of Object.keys(server.sent)) delete server.sent[key];
  vi.restoreAllMocks();
});

async function app(path: string) {
  vi.resetModules();
  const { router } = await import("../router");
  router.update({ ...router.options, history: createMemoryHistory({ initialEntries: [path] }) });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  await screen.findByRole("main");
}

function yamlEditor(): EditorView {
  const view = EditorView.findFromDOM(document.querySelector<HTMLElement>(".cm-editor")!);
  if (!view) throw new Error("no YAML editor");
  return view;
}

const rowValue = (label: string, scope: HTMLElement = document.body) =>
  [...scope.querySelectorAll("dt")].find((dt) => dt.textContent === label)?.nextElementSibling?.textContent;

const fullReport: V2Report = {
  id: "fast-fire",
  name: "Olsen fast-fire wood kiln",
  mode: "reference",
  statics: {
    kind: "arch",
    stands: { cold: true, hot: false },
    all_stand: false,
    numbers: { thrust_cold: 1245.56789 },
    bands: { wall_stress: { lo: 10, hi: 20, nominal: 15 } },
    units: { thrust_cold: "N/m", wall_stress: "Pa" },
    missing: [{ path: "statics.mortar", reason: "not specified" }],
    steps: [
      {
        name: "Arch thrust (cold)",
        value: "1245.6 N/m",
        formula: "H = w L^2 / (8 f)",
        inputs: { L: "0.9 m", f: "0.25 m" },
        reference: "Olsen p. 42",
        note: "catenary profile",
      },
    ],
  },
  heat: {
    kind: "wood",
    completed: null,
    message: "partial (5 SI metrics, 1 missing)",
    numbers: {
      volume: 0.56633,
      rated_fuel_flow: 0.0005,
      target_temperature: 1573.15,
      draft_elements: 4,
      infinite_check: Number.POSITIVE_INFINITY,
    },
    bands: {
      setting_mass: { lo: 40.2, hi: 80.4, nominal: 60.3 },
      lo_only: { lo: 5, hi: null, nominal: null },
      hi_only: { lo: null, hi: 12, nominal: null },
      nominal_only: { lo: null, hi: null, nominal: 8 },
      empty_band: { lo: null, hi: null, nominal: null },
    },
    units: {
      volume: "m**3",
      rated_fuel_flow: "kg/s",
      target_temperature: "K",
      draft_elements: "1",
      setting_mass: "kg",
      lo_only: "kg",
      hi_only: "kg",
      nominal_only: "kg",
      empty_band: "kg",
    },
    missing: [{ path: "heat.draft.flue_height", reason: "missing from KilnSpec" }],
    steps: [
      { name: "Heat fuel", value: "wood", reference: "Olsen p. 11" },
      { name: "Heat cavity", value: "chamber, 0.566 m^3" },
    ],
  },
  missing: [
    { path: "statics.mortar", reason: "not specified" },
    { path: "roof.crown", reason: "book gives no rise" },
  ],
  units: { length: "m", temperature: "K" },
  steps: [
    { name: "Arch thrust (cold)", value: "1245.6 N/m" },
    { name: "Heat fuel", value: "wood" },
  ],
};

describe("V2ReportView", () => {
  it("renders standing states, SI numbers, bands, missing fields, and provenance in no-flags mode", () => {
    const { container } = render(<V2ReportView report={fullReport} />);

    // No-flags mode: no red/yellow warning or error badges
    expect(container.querySelector(".error")).toBeNull();
    expect(container.querySelector(".warning")).toBeNull();
    expect(container.querySelector(".problems")).toBeNull();
    expect(container.querySelector(".level")).toBeNull();

    expect(screen.getByRole("heading", { name: "Olsen fast-fire wood kiln" })).toBeTruthy();
    expect(rowValue("ID")).toBe("fast-fire");
    expect(rowValue("Mode")).toBe("reference");

    expect(rowValue("Cold state")).toBe("stands");
    expect(rowValue("Hot state")).toBe("does not stand");
    expect(rowValue("All states")).toBe("does not stand");
    expect(rowValue("Thrust cold")).toBe("1245.5679 N/m");
    expect(rowValue("Wall stress")).toBe("10–20 Pa (nominal 15 Pa)");

    expect(rowValue("Status")).toBe("partial / unmodelled");
    expect(rowValue("Volume")).toBe("0.5663 m³");
    expect(rowValue("Rated fuel flow")).toBe("5.000e-4 kg/s");
    expect(rowValue("Target temperature")).toBe("1300 °C");
    expect(rowValue("Draft elements")).toBe("4");
    expect(rowValue("Infinite check")).toBe("Infinity");
    expect(rowValue("Setting mass")).toBe("40.2–80.4 kg (nominal 60.3 kg)");
    expect(rowValue("Lo only")).toBe(">= 5 kg");
    expect(rowValue("Hi only")).toBe("<= 12 kg");
    expect(rowValue("Nominal only")).toBe("nominal 8 kg");
    expect(rowValue("Empty band")).toBe("not modelled");

    // Deduplicated missing list: 3 unique items (statics.mortar appears once)
    const missingList = container.querySelector(".v2-missing")!;
    expect(within(missingList as HTMLElement).getAllByRole("listitem")).toHaveLength(3);
    expect(missingList.textContent).toContain("statics.mortar");
    expect(missingList.textContent).toContain("heat.draft.flue_height");
    expect(missingList.textContent).toContain("roof.crown");
    // Said plainly: how many are open and what to do, and the engine's own name for a design
    // is not shown to a potter
    expect(screen.getByText(/3 values are left open in this design/)).toBeTruthy();
    expect(missingList.textContent).toContain("heat.draft.flue_height — not given in the design");
    expect(missingList.textContent).not.toContain("KilnSpec");
    expect(container.querySelector(".v2-missing-details")).toBeNull();

    // Collapsible provenance steps
    const staticsSummary = screen.getByText("Statics provenance (1 step)");
    const detailsEl = staticsSummary.closest("details")!;
    expect(detailsEl.open).toBe(false);
    fireEvent.click(staticsSummary);
    expect(detailsEl.textContent).toContain("H = w L^2 / (8 f)");
    expect(detailsEl.textContent).toContain("L: 0.9 m, f: 0.25 m");
    expect(detailsEl.textContent).toContain("Olsen p. 42");
    expect(detailsEl.textContent).toContain("catenary profile");

    expect(screen.getByText("Heat provenance (2 steps)")).toBeTruthy();
    expect(screen.getByText("All steps (2 steps)")).toBeTruthy();
  });

  it("handles unmodelled statics/heat, completed states, and empty missing/steps", () => {
    const minimal: V2Report = {
      id: "empty-kiln",
      name: "Empty kiln",
      mode: "user",
      statics: null,
      heat: null,
      missing: [],
      units: {},
      steps: [],
    };
    const { rerender } = render(<V2ReportView report={minimal} />);
    expect(screen.getAllByText("Not modelled.")).toHaveLength(2);
    expect(screen.getByText(/^None: the design gives everything/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Provenance" })).toBeNull();

    rerender(
      <V2ReportView
        report={{
          ...minimal,
          statics: {
            kind: "case",
            stands: { cold: null, hot: null },
            all_stand: null,
            numbers: {},
            bands: {},
            units: {},
            missing: [],
            steps: [],
          },
          heat: {
            kind: "electric",
            completed: true,
            message: "",
            numbers: { power: 5000 },
            bands: {},
            units: { power: "W" },
            missing: [],
            steps: [],
          },
        }}
      />,
    );
    expect(rowValue("Cold state")).toBe("not modelled");
    expect(rowValue("All states")).toBe("not modelled");
    expect(rowValue("Status")).toBe("complete");

    rerender(
      <V2ReportView
        report={{
          ...minimal,
          heat: {
            kind: "gas",
            completed: false,
            message: "stopped",
            numbers: {},
            bands: { load: { lo: 1, hi: 2, nominal: 1.5 } },
            units: {},
            missing: [],
            steps: [],
          },
        }}
      />,
    );
    expect(rowValue("Status")).toBe("incomplete");
    expect(rowValue("Summary")).toBe("stopped");
    expect(rowValue("Load")).toBe("1–2 (nominal 1.5)");
  });

  it("says one open value in the singular, and folds a long list after the first six", () => {
    const base: V2Report = {
      id: "open-kiln",
      name: "Open kiln",
      mode: "reference",
      statics: null,
      heat: null,
      // A wall and its first layer carry one reason between them: it is listed once
      missing: [
        { path: "chamber.walls.back", reason: "chamber.walls.back.layers[0].thickness is not given" },
        {
          path: "chamber.walls.back.layers[0].thickness",
          reason: "chamber.walls.back.layers[0].thickness is not given",
        },
      ],
      units: {},
      steps: [],
    };
    const { container, rerender } = render(<V2ReportView report={base} />);
    expect(screen.getByText(/^One value is left open in this design/)).toBeTruthy();
    // A reason that starts with the value's own path is not given the path a second time
    expect(container.querySelectorAll(".v2-missing li")).toHaveLength(1);
    const only = container.querySelector(".v2-missing li")!;
    expect(only.textContent).toBe("chamber.walls.back.layers[0].thickness is not given");
    expect(only.querySelector("code")).toBeNull();

    const many = Array.from({ length: 9 }, (_, i) => ({
      path: `wall.layers[${i}].thickness`,
      reason: "the book gives no thickness",
    }));
    rerender(<V2ReportView report={{ ...base, missing: many }} />);
    expect(screen.getByText(/^9 values are left open in this design/)).toBeTruthy();
    const lists = container.querySelectorAll(".v2-missing");
    expect(lists).toHaveLength(2);
    expect(lists[0]!.querySelectorAll("li")).toHaveLength(6);
    const folded = container.querySelector<HTMLDetailsElement>(".v2-missing-details")!;
    expect(folded.open).toBe(false);
    expect(folded.querySelector("summary")!.textContent).toBe("Show the other 3");
    expect(folded.querySelectorAll("li")).toHaveLength(3);
    expect(folded.textContent).toContain("wall.layers[8].thickness — the book gives no thickness");
  });
});

describe("Unified navigation and /v2 redirect", () => {
  it("navigates to /reference from the top bar and redirects legacy /v2 to /reference", async () => {
    server.routes.set("GET /api/designs", () => json([]));
    server.routes.set("GET /api/v2/catalog", () =>
      json([
        {
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
          category: "reference",
          fuels: ["wood"],
          roof_forms: ["arch"],
          chamber_count: 1,
          target_cone: "10",
        },
        {
          id: "template-electric-front-loader",
          name: "Electric front-loader (template)",
          category: "template",
          fuels: ["electric"],
          roof_forms: ["flat"],
          chamber_count: 1,
          target_cone: "6",
        },
      ]),
    );
    await app("/");
    const topbar = within(document.querySelector(".topbar")!);
    expect(topbar.getByRole("link", { name: "New design" }).getAttribute("href")).toBe("/designs/new");
    expect(topbar.getByRole("link", { name: "Reference & Library" }).getAttribute("href")).toBe("/reference");
    expect(topbar.getByRole("link", { name: "Compare" }).getAttribute("href")).toBe("/compare");

    fireEvent.click(topbar.getByRole("link", { name: "Reference & Library" }));
    expect(await screen.findByRole("heading", { name: "Reference & Library" })).toBeTruthy();
    expect(await screen.findByText("Olsen fast-fire wood kiln")).toBeTruthy();
    expect(screen.getByText("Electric front-loader (template)")).toBeTruthy();

    cleanup();
    await app("/v2");
    expect(await screen.findByRole("heading", { name: "Reference & Library" })).toBeTruthy();
    expect(await screen.findByText("Olsen fast-fire wood kiln")).toBeTruthy();
  });
});

describe("Schema-2 DesignPage and V2FiringChart", () => {
  const v2Summary = {
    completed: true,
    message: "held 120s",
    duration_s: 3600,
    peak_gas_k: 1473.15,
    peak_setting_k: 1373.15,
    energy_j: { "fuel heat": 7_200_000 },
    events: {},
    gas_names: ["chamber"],
    step_count: 2,
  };
  const v2Points = [
    { time_s: 0, t_gas_k: 300, t_setting_k: 300, fuel_rate_kg_s: 0.002, air_share: 0.4, lam: 1.2 },
    { time_s: 3600, t_gas_k: 1473.15, t_setting_k: 1373.15, fuel_rate_kg_s: 0.002, air_share: 0.6, lam: 1.1 },
  ];

  const makeDesign = (ver = 2) => ({
    id: "des-2",
    name: "Saved Schema 2 Kiln",
    created_at: "2026-11-30T00:00:00Z",
    updated_at: "2026-11-30T00:00:00Z",
    versions: [
      { number: 1, build_key: "bk1", created_at: "2026-11-29T00:00:00Z" },
      { number: ver, build_key: `bk${ver}`, created_at: "2026-11-30T00:00:00Z" },
    ],
    latest: {
      number: ver,
      schema_version: 2,
      build_key: `bk${ver}`,
      created_at: "2026-11-30T00:00:00Z",
      document: { schema: 2, name: "Saved Schema 2 Kiln" },
      source: `schema: 2\nname: Saved Schema 2 Kiln\n# v${ver}\n`,
    },
  });

  it("renders V2ReportView, V2FiringChart, version history restore, and save flow", async () => {
    const d = makeDesign(2);
    server.routes.set("GET /api/designs/des-2", () => json(d));
    server.routes.set("GET /api/builds/bk2", () =>
      json({
        key: "bk2",
        status: "done",
        files: ["v2-report.json"],
        notes: [],
        error: null,
        created_at: "2026-11-30T00:00:00Z",
        finished_at: "2026-11-30T00:00:01Z",
      }),
    );
    server.routes.set("GET /api/builds/bk2/v2-report", () => json(fullReport));
    server.routes.set("GET /api/simulations/bk2", () =>
      json({
        key: "bk2",
        status: "done",
        summary: { engine: "v2", completed: true },
        error: null,
        created_at: "2026-11-30T00:00:00Z",
        finished_at: "2026-11-30T00:00:02Z",
      }),
    );
    server.routes.set("GET /api/simulations/bk2/v2/result", () => json(v2Summary));
    server.routes.set("GET /api/simulations/bk2/v2/series", () => json(v2Points));
    server.routes.set("GET /api/designs/des-2/versions/1", () =>
      json({
        number: 1,
        schema_version: 2,
        build_key: "bk1",
        created_at: "2026-11-29T00:00:00Z",
        document: { schema: 2 },
        source: "schema: 2\nname: Saved Schema 2 Kiln\n# v1\n",
      }),
    );

    await app("/designs/des-2");
    expect(await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Simulated firing" })).toBeTruthy();
    expect(rowValue("Status", document.querySelector<HTMLElement>(".v2-firing-report")!)).toBe("complete");
    expect(rowValue("Duration")).toContain("1 h 00 min");
    expect(rowValue("Peak gas")).toContain("1200 °C");
    expect(rowValue("Energy (fuel heat)")).toBe("2.00 kWh");
    expect(screen.getByRole("img", { name: "Temperatures" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Air and combustion ratio" })).toBeTruthy();

    // Restore v1 from history
    const select = screen.getByLabelText("Load an earlier version into the editor");
    fireEvent.change(select, { target: { value: "1" } });
    await waitFor(() => expect(yamlEditor().state.doc.toString()).toContain("# v1"));
    expect(screen.getByText(/unsaved changes/)).toBeTruthy();

    // Save v3 triggers saveVersion + startBuild
    const d3 = makeDesign(3);
    server.routes.set("POST /api/designs/des-2/versions", () => json(d3));
    server.routes.set("POST /api/builds/bk3", () =>
      json({ key: "bk3", status: "queued", files: [], notes: [], error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("GET /api/builds/bk3", () =>
      json({ key: "bk3", status: "queued", files: [], notes: [], error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(server.log).toContain("POST /api/builds/bk3"));
    expect(await screen.findByText("Waiting for the worker…")).toBeTruthy();
  });

  it("handles build start, failed, missing, and 422 save error states on DesignPage schema 2", async () => {
    const d = makeDesign(2);
    server.routes.set("GET /api/designs/des-2", () => json(d));
    server.routes.set("GET /api/builds/bk2", () =>
      json({ key: "bk2", status: "failed", files: [], notes: [], error: "Bad geometry", created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("POST /api/builds/bk2", () =>
      json({ key: "bk2", status: "running", files: [], notes: [], error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("POST /api/designs/des-2/versions", () =>
      json({ detail: [{ loc: ["source"], msg: "invalid YAML" }] }, 422),
    );

    await app("/designs/des-2");
    expect(await screen.findByText(/The build failed: Bad geometry/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Build again" }));
    expect(await screen.findByText("Analyzing…")).toBeTruthy();

    // Save 422 error renders Problems
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toBe("source invalid YAML");

    // Unbuilt state
    cleanup();
    server.routes.set("GET /api/builds/bk2", () => new Response(null, { status: 404 }));
    await app("/designs/des-2");
    expect(await screen.findByRole("button", { name: "Build" })).toBeTruthy();

    // Report fetch error + unstarted simulation
    cleanup();
    server.routes.set("GET /api/builds/bk2", () =>
      json({ key: "bk2", status: "done", files: ["v2-report.json"], notes: [], error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("GET /api/builds/bk2/v2-report", () => json({ detail: "missing report" }, 500));
    server.routes.set("GET /api/simulations/bk2", () => new Response(null, { status: 404 }));
    await app("/designs/des-2");
    expect(await screen.findByText("missing report")).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Simulate firing" })).toBeTruthy();
  });

  it("handles simulation start, failed, queued, and result/series error states on DesignPage schema 2", async () => {
    const d = makeDesign(2);
    server.routes.set("GET /api/designs/des-2", () => json(d));
    server.routes.set("GET /api/builds/bk2", () =>
      json({ key: "bk2", status: "done", files: [], notes: [], error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("GET /api/simulations/bk2", () =>
      json({ key: "bk2", status: "failed", summary: null, error: "Unmodelled firing", created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("POST /api/simulations/bk2", () =>
      json({ key: "bk2", status: "running", summary: null, error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    await app("/designs/des-2");
    expect(await screen.findByText("This build has no report.")).toBeTruthy();
    expect(await screen.findByText(/The simulation failed: Unmodelled firing/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Simulate again" }));
    expect(await screen.findByText("Simulating the firing…")).toBeTruthy();

    // Simulation result/series errors and queued state
    cleanup();
    server.routes.set("GET /api/builds/bk2/v2-report", () => json(fullReport));
    server.routes.set("GET /api/simulations/bk2", () =>
      json({ key: "bk2", status: "queued", summary: null, error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    await app("/designs/des-2");
    expect(await screen.findByText("Simulation waiting for worker…")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/simulations/bk2", () => json({ detail: "sim err" }, 500));
    await app("/designs/des-2");
    expect(await screen.findByText("sim err")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/simulations/bk2", () =>
      json({ key: "bk2", status: "done", summary: null, error: null, created_at: "2026-11-30T00:00:00Z", finished_at: null }),
    );
    server.routes.set("GET /api/simulations/bk2/v2/result", () => json({ detail: "result err" }, 500));
    server.routes.set("GET /api/simulations/bk2/v2/series", () => json([]));
    await app("/designs/des-2");
    expect(await screen.findByText("result err")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/simulations/bk2/v2/result", () => json(v2Summary));
    server.routes.set("GET /api/simulations/bk2/v2/series", () => json({ detail: "series err" }, 500));
    await app("/designs/des-2");
    expect(await screen.findByText("series err")).toBeTruthy();
  });

  it("renders V2FiringChart cleanly with empty series and missing lam", async () => {
    const { V2FiringChart } = await import("./V2FiringChart");
    render(
      <V2FiringChart
        summary={{
          completed: false,
          message: "",
          duration_s: 600,
          peak_gas_k: 400,
          peak_setting_k: 380,
          energy_j: {},
          events: {},
          gas_names: [],
          step_count: 1,
        }}
        points={[{ time_s: 0, t_gas_k: 300, t_setting_k: 300, fuel_rate_kg_s: 0, air_share: Number.NaN, lam: null }]}
      />,
    );
    expect(rowValue("Status")).toBe("incomplete");
    expect(screen.getByRole("img", { name: "Temperatures" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: "Air and combustion ratio" })).toBeNull();
  });
});

describe("api.ts v2 helpers", () => {
  it("calls v2 template, example, check, design, build report, and firing helpers and surfaces ApiError", async () => {
    vi.resetModules();
    const {
      ApiError,
      checkV2Design,
      fetchV2Example,
      fetchV2Template,
      hasV2Report,
      useV2Design,
    } = await import("../api");

    expect(hasV2Report(null)).toBe(false);
    expect(
      hasV2Report({
        key: "k",
        status: "done",
        files: ["v2-report.json"],
        notes: [],
        error: null,
        created_at: "",
        finished_at: null,
      }),
    ).toBe(true);

    server.routes.set("GET /api/v2/templates/template-electric-front-loader", () =>
      json({ id: "template-electric-front-loader", name: "Electric", source: "schema: 2\n" }),
    );
    expect(await fetchV2Template("template-electric-front-loader")).toEqual({
      id: "template-electric-front-loader",
      name: "Electric",
      source: "schema: 2\n",
    });

    server.routes.set("GET /api/v2/templates/missing", () =>
      json({ detail: "no such template" }, 404),
    );
    await expect(fetchV2Template("missing")).rejects.toBeInstanceOf(ApiError);

    server.routes.set("GET /api/v2/examples/fast-fire", () =>
      json({ id: "fast-fire", name: "Olsen fast-fire wood kiln", source: "schema: 2\n" }),
    );
    const detail = await fetchV2Example("fast-fire");
    expect(detail).toEqual({
      id: "fast-fire",
      name: "Olsen fast-fire wood kiln",
      source: "schema: 2\n",
    });

    server.routes.set("GET /api/v2/examples/missing", () =>
      json({ detail: "no such reference kiln" }, 404),
    );
    await expect(fetchV2Example("missing")).rejects.toBeInstanceOf(ApiError);

    server.routes.set("POST /api/v2/check", () =>
      json({ id: "doc-kiln", name: "Doc kiln", chambers: ["c1"], roofs: [], fuels: [], missing: [] }),
    );
    const checked = await checkV2Design({ document: { schema: 2, name: "Doc kiln" } });
    expect(checked.id).toBe("doc-kiln");
    expect(server.sent["POST /api/v2/check"]).toEqual({ document: { schema: 2, name: "Doc kiln" } });

    server.routes.set("POST /api/v2/check", () =>
      json({ detail: [{ loc: ["name"], msg: "missing" }] }, 422),
    );
    await expect(checkV2Design({ source: "schema: 2\n" })).rejects.toBeInstanceOf(ApiError);

    server.routes.set("POST /api/v2/design", () => json({ detail: "Solver error" }, 500));
    const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
    let trigger: ((input: { document: Record<string, unknown> }) => Promise<V2Report>) | undefined;
    function Harness() {
      const m = useV2Design();
      trigger = m.mutateAsync;
      return <div>{m.error ? m.error.message : "idle"}</div>;
    }
    render(
      <QueryClientProvider client={client}>
        <Harness />
      </QueryClientProvider>,
    );
    await expect(trigger!({ document: { schema: 2 } })).rejects.toThrow("Solver error");
  });
});

describe("Problems, ErrorAlert, AppearanceMenu, and LineChart", () => {
  afterEach(() => {
    localStorage.clear();
    delete document.documentElement.dataset.theme;
    delete document.documentElement.dataset.accent;
  });

  it("formats problem locations and renders Problems and ErrorAlert", () => {
    expect(where(["lining", "walls", 0, "thickness"])).toBe("lining.walls[0].thickness");
    expect(where([])).toBe("");

    const { container, rerender } = render(<Problems problems={[]} />);
    expect(container.innerHTML).toBe("");

    rerender(<Problems problems={[{ loc: ["chamber", "width"], msg: "Field required" }]} />);
    expect(screen.getByRole("alert").textContent).toContain("chamber.width Field required");

    rerender(<ErrorAlert error={null} />);
    expect(container.innerHTML).toBe("");
    rerender(<ErrorAlert error={new Error("Boom")} />);
    expect(screen.getByRole("alert").textContent).toBe("Boom");
    rerender(<ErrorAlert error="plain string" />);
    expect(screen.getByRole("alert").textContent).toBe("plain string");
  });

  it("persists and applies AppearanceMenu choices and offers all options", () => {
    localStorage.setItem("kilndesigner.appearance", JSON.stringify({ theme: "dark", accent: "celadon" }));
    render(<AppearanceMenu />);
    const theme = screen.getByLabelText("Theme") as HTMLSelectElement;
    const accent = screen.getByLabelText("Accent colour") as HTMLSelectElement;
    expect([theme.value, accent.value]).toEqual(["dark", "celadon"]);
    fireEvent.change(theme, { target: { value: "light" } });
    expect(document.documentElement.dataset).toMatchObject({ theme: "light", accent: "celadon" });
    fireEvent.change(accent, { target: { value: "cobalt" } });
    expect(document.documentElement.dataset.accent).toBe("cobalt");
    expect(JSON.parse(localStorage.getItem("kilndesigner.appearance") ?? "")).toEqual({
      theme: "light",
      accent: "cobalt",
    });

    const options = (label: string) =>
      [...(screen.getByLabelText(label) as HTMLSelectElement).options].map((o) => o.textContent);
    expect(options("Theme")).toEqual(["As the system", "Light", "Dark"]);
    expect(options("Accent colour")).toEqual([
      "Terracotta",
      "Shino",
      "Celadon",
      "Cobalt",
      "Tenmoku",
      "Copper red",
    ]);
  });

  it("computes LineChart ticks, extents, SVG paths, and renders an optional marker", () => {
    expect(ticks(0, 1300)).toEqual([0, 500, 1000]);
    expect(ticks(0, 10)).toEqual([0, 2, 4, 6, 8, 10]);
    expect(ticks(0.5, 0.9, 4)).toEqual([0.5, 0.6, 0.7, 0.8, 0.9]);
    expect(ticks(3, 3)).toEqual([3]);

    const s = [{ label: "a", colour: "#b44323", points: [[1, 5], [3, 9]] as [number, number][] }];
    expect(extent(s, 1)).toEqual([0, 9]);
    expect(extent(s, 0, false)).toEqual([1, 3]);
    expect(extent([], 1)).toEqual([0, 1]);
    expect(extent([{ label: "f", colour: "#000", points: [[0, -2]] }], 1)).toEqual([-2, -1]);
    expect(linePath([[0, 0], [10, 5]], [0, 10], [0, 5], 100, 50)).toBe("M0.0,50.0L100.0,0.0");

    render(<LineChart title="Curve" xLabel="Time" yLabel="°C" series={s} marker={2} />);
    expect(screen.getByTestId("marker")).toBeTruthy();
  });

  it("formats rounding up to the next whole hour in V2FiringChart", async () => {
    const { V2FiringChart } = await import("./V2FiringChart");
    render(
      <V2FiringChart
        summary={{
          completed: true,
          message: "done",
          duration_s: 7199.64,
          peak_gas_k: 400,
          peak_setting_k: 380,
          energy_j: {},
          events: {},
          gas_names: [],
          step_count: 1,
        }}
        points={[]}
      />,
    );
    expect(rowValue("Duration")).toContain("2 h 00 min");
  });

  it("switches units in AppearanceMenu, converts V2ReportView/V2FiringChart, filters steps, and compares firings", async () => {
    localStorage.setItem("kilndesigner.units", "imperial");
    render(
      <UnitsProvider>
        <AppearanceMenu />
        <V2ReportView
          report={{
            ...fullReport,
            heat: {
              ...fullReport.heat!,
              numbers: {
                ware_energy: 3_600_000,
                wall_loss_energy: 7_200_000,
                target_temperature: 1573.15,
              },
              units: {
                ware_energy: "J",
                wall_loss_energy: "J",
                target_temperature: "K",
              },
            },
          }}
        />
      </UnitsProvider>,
    );

    const unitsSelect = screen.getByLabelText("Units") as HTMLSelectElement;
    expect(unitsSelect.value).toBe("imperial");
    expect(rowValue("Target temperature")).toBe("2372 °F");
    expect(screen.getByRole("heading", { name: "Energy breakdown" })).toBeTruthy();
    expect(document.querySelector(".energy-breakdown")?.textContent).toContain("Wall loss energy");

    // Filter provenance steps
    const staticsSummary = screen.getByText("Statics provenance (1 step)");
    const staticsDetails = staticsSummary.closest("details")!;
    fireEvent.click(staticsSummary);
    const staticsFilter = within(staticsDetails).getByLabelText("Filter Statics provenance");
    fireEvent.change(staticsFilter, { target: { value: "catenary" } });
    expect(within(staticsDetails).getByText("Arch thrust (cold)")).toBeTruthy();
    fireEvent.change(staticsFilter, { target: { value: "0.9 m" } });
    expect(within(staticsDetails).getByText("Arch thrust (cold)")).toBeTruthy();
    fireEvent.change(staticsFilter, { target: { value: "no-such-step" } });
    expect(within(staticsDetails).getByText("No matching steps.")).toBeTruthy();

    const heatSummary = screen.getByText("Heat provenance (2 steps)");
    const heatDetails = heatSummary.closest("details")!;
    fireEvent.click(heatSummary);
    fireEvent.change(within(heatDetails).getByLabelText("Filter Heat provenance"), {
      target: { value: "no-such-step" },
    });
    expect(within(heatDetails).getByText("No matching steps.")).toBeTruthy();

    fireEvent.change(unitsSelect, { target: { value: "metric" } });
    expect(localStorage.getItem("kilndesigner.units")).toBe("metric");
    expect(rowValue("Target temperature")).toBe("1300 °C");
    cleanup();

    localStorage.setItem("kilndesigner.units", "imperial");
    render(
      <UnitsProvider>
        <V2FiringChart
          summary={{
            completed: true,
            message: "done",
            duration_s: 3600,
            peak_gas_k: 1473.15,
            peak_setting_k: 1373.15,
            energy_j: { ware: 3_600_000, walls: 7_200_000 },
            events: {},
            gas_names: ["chamber"],
            step_count: 10,
          }}
          points={[
            { time_s: 0, t_gas_k: 300, t_setting_k: 300, fuel_rate_kg_s: 0.001, air_share: 0.5, lam: 1.2 },
            { time_s: 3600, t_gas_k: 1473.15, t_setting_k: 1373.15, fuel_rate_kg_s: 0.002, air_share: 0.7, lam: 1.1 },
          ]}
          compare={{
            label: "Baseline",
            summary: {
              completed: true,
              message: "base",
              duration_s: 3000,
              peak_gas_k: 1423.15,
              peak_setting_k: 1323.15,
              energy_j: { ware: 3_600_000 },
              events: {},
              gas_names: ["chamber"],
              step_count: 8,
            },
            points: [
              { time_s: 0, t_gas_k: 300, t_setting_k: 300, fuel_rate_kg_s: 0.001, air_share: 0.4, lam: 1.3 },
              { time_s: 3000, t_gas_k: 1423.15, t_setting_k: 1323.15, fuel_rate_kg_s: 0.002, air_share: 0.6, lam: 1.2 },
            ],
          }}
        />
      </UnitsProvider>,
    );

    expect(rowValue("Peak gas")).toContain("°F");
    expect(rowValue("Energy (ware)")).toContain("kBTU");
    expect(rowValue("Comparison (Baseline)")).toContain("Δ duration +10 min");
    expect(document.querySelector(".energy-bars")).toBeTruthy();
  });

  it("renders KilnDrawing2D plan, cross-section, view switcher, legend, dimensions, and empty fallback", () => {
    const emptyPreview: V2GeometryPreview = {
      id: "empty",
      name: "Empty",
      units: "m",
      plan_bounds: null,
      section_bounds: null,
      chambers: [],
      roofs: [],
      fireboxes: [],
      bag_walls: [],
      chimneys: [],
      dimensions: [],
      missing: [],
    };
    const { rerender } = render(<KilnDrawing2D preview={emptyPreview} />);
    expect(screen.getByText(/No 2D chamber or roof geometry/)).toBeTruthy();

    const fullPreview: V2GeometryPreview = {
      id: "fast-fire",
      name: "Olsen fast-fire",
      units: "m",
      plan_bounds: null,
      section_bounds: null,
      chambers: [
        {
          name: "chamber",
          plan: "rectangle",
          x_min: 0,
          x_max: 0.91,
          y_min: -0.45,
          y_max: 0.45,
          z_floor: 0,
          z_top: 0.8,
          width_m: 0.9,
          length_m: 0.91,
          diameter_m: null,
          sides: null,
          polygon: [
            [0, -0.45],
            [0.91, -0.45],
            [0.91, 0.45],
            [0, 0.45],
          ],
          wall_layers: [
            { material: "ifb-k23", role: "hot-face", thickness_m: 0.114 },
            { material: "kaowool-blanket", role: "insulation", thickness_m: 0.025 },
            { material: "silicon-carbide", role: "backup", thickness_m: 0.01 },
          ],
        },
        {
          name: "rear",
          plan: "box",
          x_min: 0.91,
          x_max: 1.2,
          y_min: -0.2,
          y_max: 0.2,
          z_floor: 0,
          z_top: null,
          width_m: 0.4,
          length_m: 0.29,
          diameter_m: null,
          sides: null,
          polygon: [],
          wall_layers: [{ material: "firebrick-hd", role: "hot-face", thickness_m: 0.114 }],
        },
      ],
      roofs: [
        {
          name: "arch",
          form: "arch",
          profile: "catenary",
          over: ["chamber"],
          span_m: 0.9,
          rise_m: 0.2,
          z_springing: 0.8,
          z_crown: 1.0,
          thickness_m: 0.114,
          intrados: [
            [0, 0.8],
            [0.455, 1.0],
            [0.91, 0.8],
          ],
          extrados: [
            [-0.05, 0.914],
            [0.455, 1.114],
            [0.96, 0.914],
          ],
          layers: [{ material: "castable-50", role: "hot-face", thickness_m: 0.114 }],
        },
        {
          name: "rear-cap",
          form: "flat",
          profile: null,
          over: ["rear"],
          span_m: null,
          rise_m: null,
          z_springing: null,
          z_crown: null,
          thickness_m: 0.1,
          intrados: [],
          extrados: [],
          spans: "across",
          transverse_intrados: [
            [-0.45, 0.8],
            [0.0, 1.0],
            [0.45, 0.8],
          ],
          transverse_extrados: [
            [-0.45, 0.914],
            [0.0, 1.114],
            [0.45, 0.914],
          ],
          layers: [{ material: "steel-shell", role: "shell", thickness_m: 0.005 }],
        },
      ],
      fireboxes: [
        { name: "fb-left", role: "stoking", x_min: 0.1, x_max: 0.5, y_min: -0.6, y_max: -0.45, z_floor: -0.3, z_top: 0 },
      ],
      bag_walls: [
        { name: "bw-left", x_min: 0.1, x_max: 0.2, y_min: -0.4, y_max: 0.4, z_foot: 0, z_top: 0.45, thickness_m: 0.1 },
      ],
      chimneys: [
        { name: "stack-sq", shape: "square", x_centre: 1.4, y_centre: 0, width_m: 0.23, depth_m: 0.23, diameter_m: null, z_foot: 0, z_top: 2.5, height_m: 2.5, top_width_m: 0.16, top_depth_m: 0.16 },
        { name: "stack-round", shape: "round", x_centre: 1.6, y_centre: 0.3, width_m: null, depth_m: null, diameter_m: 0.2, z_foot: 0, z_top: 2.0, height_m: 2.0 },
      ],
      openings: [
        { name: "door", kind: "door", on_part: "chamber", face: "front", x_centre: 0.0, y_centre: 0.0, z_foot: 0.0, z_top: 0.5, width_m: 0.4, height_m: 0.5, diameter_m: null, wall_thickness_m: 0.15 },
      ],
      flues: [
        { name: "exit-flue", form: "tunnel", x_min: 0.91, x_max: 1.3, y_min: -0.1, y_max: 0.1, z_floor: 0.0, z_top: 0.2, width_m: 0.2, height_m: 0.2 },
      ],
      dimensions: [
        { label: "Chamber length", value_m: 0.91, view: "plan" },
        { label: "Crown height", value_m: 1.0, view: "section" },
      ],
      missing: [],
    };

    localStorage.setItem("kilndesigner.units", "imperial");
    rerender(
      <UnitsProvider>
        <KilnDrawing2D preview={fullPreview} compact />
      </UnitsProvider>,
    );

    expect(screen.getByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Cross-section view (x-z)" })).toBeTruthy();
    expect(screen.getByText("35.8 in")).toBeTruthy();
    expect(screen.getByText("3.3 ft")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Material legend" }).textContent).toContain("ifb-k23");

    fireEvent.click(screen.getByRole("button", { name: "Plan (top)" }));
    expect(screen.getByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: "Cross-section view (x-z)" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Cross-section" }));
    expect(screen.queryByRole("img", { name: "Plan view (x-y)" })).toBeNull();
    expect(screen.getByRole("img", { name: "Cross-section view (x-z)" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Front (y-z)" }));
    expect(screen.getByRole("img", { name: "Front cross-section view (y-z)" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "3-View Sheet" }));
    expect(screen.getByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Cross-section view (x-z)" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Front cross-section view (y-z)" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Both" }));
    expect(screen.getByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();
    expect(document.querySelectorAll(".drawing-2d svg")).toHaveLength(2);

    // Rich architectural layers: asymmetric walls, standalone walls, hillside + car substructures,
    // polygonal hollow firebox with arch & grate, capped multi-flue chimney, in_section=false
    // opening, chosen witness dimensions, and provenance note.
    const archPreview: V2GeometryPreview = {
      id: "arch-2d",
      name: "Architectural Climbing Kiln",
      units: "m",
      chambers: [
        {
          name: "c1",
          plan: "rectangle",
          x_min: 0.5,
          x_max: 1.5,
          y_min: -0.5,
          y_max: 0.5,
          z_floor: 0.2,
          z_top: 1.0,
          width_m: 1.0,
          length_m: 1.0,
          diameter_m: null,
          sides: null,
          polygon: [
            [0.5, -0.5],
            [1.5, -0.5],
            [1.5, 0.5],
            [0.5, 0.5],
          ],
          wall_layers: [{ material: "firebrick", role: "hot_face", thickness_m: 0.114 }],
          wall_front_m: 0.228,
          wall_back_m: 0.0,
          wall_left_m: 0.228,
          wall_right_m: 0.228,
          spandrel_top_z: 1.2,
        },
      ],
      walls: [
        {
          name: "w-back",
          x_min: 1.5,
          x_max: 1.73,
          y_min: -0.73,
          y_max: 0.73,
          z_foot: 0.2,
          z_top: 1.25,
          runs: "across",
          between: ["c1", "outside"],
          layers: [{ material: "ifb-k23", role: "wall", thickness_m: 0.23 }],
          chosen: true,
        },
      ],
      substructures: [
        {
          name: "hillside",
          kind: "hillside",
          x_min: -0.5,
          x_max: 2.5,
          y_min: -0.8,
          y_max: 0.8,
          z_min: -0.3,
          z_max: 0.3,
          polygon_xz: [
            [-0.5, 0.0],
            [1.5, 0.2],
            [2.5, 0.3],
            [2.5, -0.3],
            [-0.5, -0.3],
          ],
          material: "earth",
        },
        {
          name: "car-deck",
          kind: "car-deck",
          x_min: 0.4,
          x_max: 1.6,
          y_min: -0.6,
          y_max: 0.6,
          z_min: 0.05,
          z_max: 0.2,
          material: "ifb",
        },
        {
          name: "car-frame",
          kind: "car-frame",
          x_min: 0.4,
          x_max: 1.6,
          y_min: -0.6,
          y_max: 0.6,
          z_min: -0.1,
          z_max: 0.05,
          material: "steel",
        },
      ],
      ground_profile: [
        [-0.5, 0.0],
        [1.5, 0.2],
        [2.5, 0.3],
      ],
      roofs: [],
      fireboxes: [
        {
          name: "fb-semi",
          role: "main",
          x_min: -0.3,
          x_max: 0.4,
          y_min: -0.4,
          y_max: 0.4,
          z_floor: 0.0,
          z_top: 0.65,
          lies: "outside",
          wall_thickness_m: 0.15,
          wall_z_top: 0.5,
          grate_z: 0.2,
          polygon: [
            [0.4, -0.4],
            [-0.1, -0.4],
            [-0.3, 0.0],
            [-0.1, 0.4],
            [0.4, 0.4],
          ],
          roof_intrados: [
            [-0.3, 0.45],
            [0.05, 0.65],
            [0.4, 0.45],
          ],
          roof_extrados: [
            [-0.3, 0.6],
            [0.05, 0.8],
            [0.4, 0.6],
          ],
        },
      ],
      bag_walls: [],
      chimneys: [
        {
          name: "ch-wide",
          shape: "rectangle",
          x_centre: 2.0,
          y_centre: 0.0,
          width_m: 1.0,
          depth_m: 0.25,
          diameter_m: null,
          z_foot: 0.2,
          z_top: 2.2,
          height_m: 2.0,
          wall_thickness_m: 0.12,
          flue_count: 3,
          has_cap: true,
        },
      ],
      openings: [
        {
          name: "side-port",
          kind: "stoke-hole",
          on_part: "c1",
          face: "left",
          x_centre: 1.0,
          y_centre: 0.5,
          z_foot: 0.3,
          z_top: 0.5,
          width_m: 0.15,
          height_m: 0.2,
          diameter_m: null,
          wall_thickness_m: 0.228,
          in_section: false,
        },
      ],
      settings: [
        {
          chamber: "c1",
          x_min: 0.6,
          x_max: 1.4,
          y_min: -0.4,
          y_max: 0.4,
          z_foot: 0.26,
          z_top: 0.9,
          shelf_layers: 3,
        },
      ],
      dimensions: [
        { label: "c1 length", value_m: 1.0, view: "plan", x0: 0.5, x1: 1.5, y0: -0.8, y1: -0.8, axis: "h", chosen: true },
        { label: "c1 width", value_m: 1.0, view: "plan", x0: 0.1, x1: 0.1, y0: -0.5, y1: 0.5, axis: "v", chosen: false },
        { label: "c1 height", value_m: 0.8, view: "section", x0: 0.1, x1: 0.1, y0: 0.2, y1: 1.0, axis: "v", chosen: true },
      ],
      missing: [],
      chosen_summary: ["walls.w-back: standard 9 in partition wall"],
    };
    rerender(
      <UnitsProvider>
        <KilnDrawing2D preview={archPreview} />
      </UnitsProvider>,
    );
    expect(screen.getByText(/1 unprinted dimension/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "3-View Sheet" }));
    expect(document.querySelectorAll(".drawing-2d svg")).toHaveLength(3);
  });

  it("renders LibraryDrawer tabs, filtering, insert callbacks, and QuickEditBar", () => {
    const library: Library = {
      materials: [
        { id: "ifb-k23", name: "K23 IFB", kind: "insulating-brick", max_service: "1260 °C", density: "480 kg/m³" },
        { id: "kaowool", name: "Ceramic fiber", kind: "blanket", max_service: null, density: "128 kg/m³" },
      ],
      ingredients: [{ id: "alumina", name: "Alumina", role: "aggregate", needs_density: true }],
      alloys: [{ id: "kanthal-a1", name: "Kanthal A-1" }],
      burners: [{ id: "venturi-34", name: "Venturi 3/4" }],
      cones: ["06", "10"],
      cone_rates: { "10": [1285, 1305] },
    };
    const inserted: string[] = [];
    const closed = vi.fn();

    render(
      <LibraryDrawer
        library={library}
        onInsert={(s) => inserted.push(s)}
        onClose={closed}
      />,
    );

    expect(screen.getByText("K23 IFB")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Insert ID" })[0]!);
    expect(inserted[0]).toContain("ifb-k23");

    fireEvent.click(screen.getByRole("tab", { name: "Ingredients" }));
    expect(screen.getByText("Alumina")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Insert ID" }));
    expect(inserted[1]).toContain("alumina");

    fireEvent.click(screen.getByRole("tab", { name: "Alloys" }));
    fireEvent.click(screen.getByRole("button", { name: "Insert ID" }));
    expect(inserted[2]).toContain("kanthal-a1");

    fireEvent.click(screen.getByRole("tab", { name: "Burners" }));
    fireEvent.click(screen.getByRole("button", { name: "Insert ID" }));
    expect(inserted[3]).toContain("venturi-34");

    fireEvent.click(screen.getByRole("tab", { name: "Cones" }));
    expect(screen.getByText("1285 / 1305")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Insert ID" })[1]!);
    expect(inserted[4]).toContain("cone 10");

    const filterInput = screen.getByLabelText("Filter library");
    fireEvent.change(filterInput, { target: { value: "zzzz" } });
    expect(screen.getByText("No matching cones.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Materials" }));
    expect(screen.getByText("No matching materials.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Ingredients" }));
    expect(screen.getByText("No matching ingredients.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Alloys" }));
    expect(screen.getByText("No matching alloys.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Burners" }));
    expect(screen.getByText("No matching burners.")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(closed).toHaveBeenCalledTimes(1);
    cleanup();

    // QuickEditBar test
    let currentYaml = "schema: 2\nname: My kiln\nfiring:\n  target: cone 9\n";
    const onToggle = vi.fn();
    const { rerender } = render(
      <QuickEditBar
        source={currentYaml}
        onChange={(next) => {
          currentYaml = next;
        }}
        onToggleLibrary={onToggle}
        libraryOpen={false}
      />,
    );

    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("My kiln");
    expect((screen.getByLabelText("Cone") as HTMLSelectElement).value).toBe("9");
    expect(screen.getByLabelText("Primary fuel").textContent).toBe("Fuel: unassigned");

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Studio box" } });
    expect(currentYaml).toContain("name: Studio box");
    fireEvent.change(screen.getByLabelText("Cone"), { target: { value: "10" } });
    expect(currentYaml).toContain("target: cone 10");
    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(onToggle).toHaveBeenCalledTimes(1);

    rerender(
      <QuickEditBar
        source={"schema: 2\nname: Wood kiln\nfuel: wood\n"}
        onChange={() => {}}
        onToggleLibrary={onToggle}
        libraryOpen
      />,
    );
    expect(screen.getByLabelText("Primary fuel").textContent).toBe("Fuel: wood");
    expect(screen.getByRole("button", { name: "Hide library" }).getAttribute("aria-expanded")).toBe("true");

    // Flow-style YAML emitted by Visual Form / Guided Wizard
    let flowYaml =
      "schema: 2\nname: Flow Wood\nfuel: {kind: fuel, fuel: wood, burns_in: [chamber]}\nfiring:\n  targets:\n    top: {zone: chamber, cone: '10'}\n";
    rerender(
      <QuickEditBar
        source={flowYaml}
        onChange={(next) => {
          flowYaml = next;
        }}
      />,
    );
    expect((screen.getByLabelText("Cone") as HTMLSelectElement).value).toBe("10");
    expect(screen.getByLabelText("Primary fuel").textContent).toBe("Fuel: wood");
    fireEvent.change(screen.getByLabelText("Cone"), { target: { value: "6" } });
    expect(flowYaml).toContain("top: {zone: chamber, cone: '6'}");
    expect(flowYaml).not.toContain("target:");

    // Oil-drip detection
    rerender(
      <QuickEditBar
        source={"schema: 2\nname: Oil Kiln\nparts:\n  drip:\n    kind: oil-drip\n"}
        onChange={() => {}}
      />,
    );
    expect(screen.getByLabelText("Primary fuel").textContent).toBe("Fuel: oil");
  });
});

describe("V2ChecksView", () => {
  it("renders empty state and mixed findings without .error/.warning/.problems/.level/alert nodes", () => {
    const { container, rerender } = render(<V2ChecksView findings={[]} />);
    expect(screen.getByText("No issues flagged.")).toBeTruthy();
    expect(container.querySelector(".finding-list")).toBeNull();

    const findings: V2CheckFinding[] = [
      {
        code: "STAT-001",
        severity: "error",
        category: "statics",
        title: "Arch thrust exceeds wall capacity",
        detail: "Horizontal thrust at springing exceeds unbraced friction.",
        metric: "1.45 > 1.0",
        reference: "Olsen p. 42",
      },
      {
        code: "THERM-002",
        severity: "warning",
        category: "thermal",
        title: "Hot-face near service limit",
        detail: "Crown temperature is within 40 K of rated limit.",
        metric: null,
        reference: null,
      },
      {
        code: "COMP-003",
        severity: "info",
        category: "completeness",
        title: "Mortar allowance assumed",
        detail: "Standard 2 mm mortar joint assumed.",
      },
    ];

    rerender(<V2ChecksView findings={findings} />);
    expect(screen.getByText("1 error · 1 warning · 1 info")).toBeTruthy();
    expect(container.querySelector(".finding-error")?.textContent).toContain("STAT-001");
    expect(container.querySelector(".finding-warning")?.textContent).toContain("THERM-002");
    expect(container.querySelector(".finding-info")?.textContent).toContain("COMP-003");
    expect(screen.getByText("1.45 > 1.0")).toBeTruthy();
    expect(screen.getByText("Olsen p. 42")).toBeTruthy();

    // Plural counts
    rerender(
      <V2ChecksView
        findings={[
          ...findings,
          { ...findings[0]!, code: "STAT-002" },
          { ...findings[1]!, code: "THERM-003" },
        ]}
      />,
    );
    expect(screen.getByText("2 errors · 2 warnings · 1 info")).toBeTruthy();

    // Compatibility with e2e/v2.spec.ts selectors
    expect(container.querySelector(".error")).toBeNull();
    expect(container.querySelector(".warning")).toBeNull();
    expect(container.querySelector(".problems")).toBeNull();
    expect(container.querySelector(".level")).toBeNull();
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });
});

describe("V2BomView", () => {
  const sampleBom: V2BomResponse = {
    id: "fast-fire",
    name: "Olsen fast-fire, wood kiln",
    items: [
      {
        part: "chamber.wall",
        role: "hot-face",
        material: "ifb-k23",
        material_kind: "insulating-brick",
        area_m2: 4.5,
        thickness_m: 0.114,
        volume_m3: 0.513,
        net_bricks: 240,
        bricks_with_waste: 264,
        courses: 12,
        fibre_rolls: null,
        mass_kg: 246.24,
      },
      {
        part: "chamber.backup",
        role: "insulation",
        material: "kaowool-blanket",
        material_kind: "blanket",
        area_m2: 4.8,
        thickness_m: 0.025,
        volume_m3: 0.12,
        net_bricks: 0,
        bricks_with_waste: 0,
        courses: 2,
        fibre_rolls: 1.5,
        mass_kg: null,
      },
      {
        part: "flue.liner",
        role: null,
        material: "castable-50",
        material_kind: null,
        area_m2: 1.0,
        thickness_m: 0.05,
        volume_m3: 0.05,
        net_bricks: 0,
        bricks_with_waste: 0,
        courses: null,
        fibre_rolls: null,
        mass_kg: 110,
      },
    ],
    totals_by_material: [
      {
        material: "ifb-k23",
        material_name: "K23 IFB",
        material_kind: "insulating-brick",
        area_m2: 4.5,
        volume_m3: 0.513,
        net_bricks: 240,
        bricks_with_waste: 264,
        mass_kg: 246.24,
      },
      {
        material: "kaowool-blanket",
        material_name: "kaowool-blanket",
        material_kind: null,
        area_m2: 4.8,
        volume_m3: 0.12,
        net_bricks: 0,
        bricks_with_waste: 0,
        mass_kg: null,
      },
    ],
    castables: [
      {
        part: "roof.arch",
        material: "castable-50",
        mix_name: "Dense 50% Alumina",
        volume_m3: 0.25,
        dry_mass_kg: 550,
        bags_25kg: 22,
        water_liters_lo: 50,
        water_liters_hi: 60,
        ingredients: ["grog", "calcium aluminate cement"],
      },
      {
        part: "floor.slab",
        material: "castable-floor",
        mix_name: null,
        volume_m3: 0.1,
        dry_mass_kg: 200,
        bags_25kg: 8,
        water_liters_lo: 20,
        water_liters_hi: 25,
        ingredients: [],
      },
    ],
    total_bricks: 240,
    total_bricks_with_waste: 264,
    total_mass_kg: 356.24,
    total_volume_m3: 0.683,
    steps: [],
    missing: [{ path: "chimney.cap", reason: "not specified" }],
  };

  it("renders BOM tables, castable cards, missing items, metric/imperial units, downloads, and print", async () => {
    localStorage.setItem("kilndesigner.units", "metric");
    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:bom");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});

    const { rerender } = render(
      <UnitsProvider>
        <V2BomView bom={sampleBom} source={"schema: 2\n"} slug="fast-fire" />
      </UnitsProvider>,
    );

    expect(rowValue("Net bricks")).toBe("240");
    expect(rowValue("Bricks (+10% waste)")).toBe("264");
    expect(rowValue("Total mass")).toBe("356.24 kg");
    expect(rowValue("Total volume")).toBe("0.683 m³");
    expect(screen.getByText("K23 IFB (ifb-k23)")).toBeTruthy();
    expect(screen.getByText("Dense 50% Alumina — roof.arch")).toBeTruthy();
    expect(screen.getByText("castable-floor — floor.slab")).toBeTruthy();
    expect(rowValue("Water range")).toBe("50–60 L");
    expect(screen.getByText(/grog, calcium aluminate cement/)).toBeTruthy();
    expect(screen.getByText("12 courses")).toBeTruthy();
    expect(screen.getByText("2 courses · 1.5 rolls")).toBeTruthy();
    expect(screen.getByText("chimney.cap")).toBeTruthy();

    // CSV & Priced CSV downloads
    fireEvent.click(screen.getByRole("button", { name: "Download BOM CSV" }));
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:bom");

    fireEvent.click(screen.getByRole("button", { name: "Download Priced CSV" }));
    expect(createUrl).toHaveBeenCalledTimes(2);

    // Editable USD pricing, persistence in localStorage, and Reset Prices
    const costInput = screen.getByLabelText("Unit price (USD) for chamber.wall (ifb-k23)") as HTMLInputElement;
    expect(costInput.className).toBe("cost-input");
    fireEvent.change(costInput, { target: { value: "10" } });
    expect(document.querySelector(".cost-total")?.textContent).toContain("$");
    expect(JSON.parse(localStorage.getItem("kilndesigner.prices") ?? "{}")["ifb-k23"]).toBe(10);

    // Invalid negative input ignored, blank clears override, Reset Prices clears all
    fireEvent.change(costInput, { target: { value: "-5" } });
    expect(JSON.parse(localStorage.getItem("kilndesigner.prices") ?? "{}")["ifb-k23"]).toBe(10);
    fireEvent.change(costInput, { target: { value: "" } });
    expect(JSON.parse(localStorage.getItem("kilndesigner.prices") ?? "{}")["ifb-k23"]).toBeUndefined();

    fireEvent.change(costInput, { target: { value: "8.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Reset Prices" }));
    expect(JSON.parse(localStorage.getItem("kilndesigner.prices") ?? "{}")).toEqual({});

    // SVG, DXF & HTML plan downloads
    server.routes.set("POST /api/v2/plan/svg", () => new Response("<svg />", { status: 200 }));
    server.routes.set("POST /api/v2/plan/dxf", () => new Response("  0\nSECTION\n", { status: 200 }));
    server.routes.set("POST /api/v2/plan/html", () => new Response("<html></html>", { status: 200 }));
    fireEvent.click(screen.getByRole("button", { name: "Download SVG Blueprint" }));
    await waitFor(() => expect(createUrl).toHaveBeenCalledTimes(3));
    expect(server.sent["POST /api/v2/plan/svg"]).toEqual({ source: "schema: 2\n", units: "metric" });
    fireEvent.click(screen.getByRole("button", { name: "Download DXF Blueprint" }));
    await waitFor(() => expect(createUrl).toHaveBeenCalledTimes(4));
    expect(server.sent["POST /api/v2/plan/dxf"]).toEqual({ source: "schema: 2\n", units: "metric" });
    fireEvent.click(screen.getByRole("button", { name: "Download Build Plan (HTML)" }));
    await waitFor(() => expect(createUrl).toHaveBeenCalledTimes(5));
    expect(server.sent["POST /api/v2/plan/html"]).toEqual({ source: "schema: 2\n", units: "metric" });

    // Error banners on failed SVG/DXF/HTML downloads
    server.routes.set("POST /api/v2/plan/svg", () => json({ detail: "SVG failed" }, 500));
    fireEvent.click(screen.getByRole("button", { name: "Download SVG Blueprint" }));
    expect((await screen.findByRole("alert")).textContent).toBe("SVG failed");

    server.routes.set("POST /api/v2/plan/dxf", () => json({ detail: "DXF failed" }, 500));
    fireEvent.click(screen.getByRole("button", { name: "Download DXF Blueprint" }));
    expect((await screen.findByRole("alert")).textContent).toBe("DXF failed");

    server.routes.set("POST /api/v2/plan/html", () => Promise.reject("HTML offline"));
    fireEvent.click(screen.getByRole("button", { name: "Download Build Plan (HTML)" }));
    expect((await screen.findByRole("alert")).textContent).toBe("HTML offline");

    // Print
    fireEvent.click(screen.getByRole("button", { name: "Print" }));
    expect(printSpy).toHaveBeenCalledTimes(1);

    // Imperial units (including water gallons and imperial DXF)
    cleanup();
    localStorage.setItem("kilndesigner.units", "imperial");
    server.routes.set("POST /api/v2/plan/dxf", () => new Response("  0\nSECTION\n", { status: 200 }));
    render(
      <UnitsProvider>
        <V2BomView bom={sampleBom} source={"schema: 2\n"} />
      </UnitsProvider>,
    );
    expect(rowValue("Total mass")).toContain("lb");
    expect(rowValue("Total volume")).toContain("ft³");
    expect(rowValue("Water range")).toContain("gal");
    fireEvent.click(screen.getByRole("button", { name: "Download DXF Blueprint" }));
    await waitFor(() =>
      expect(server.sent["POST /api/v2/plan/dxf"]).toEqual({
        source: "schema: 2\n",
        units: "imperial",
      }),
    );

    // Empty tables/castables/missing fallback
    cleanup();
    render(
      <UnitsProvider>
        <V2BomView
          bom={{
            id: "",
            name: "Empty",
            items: [],
            totals_by_material: [],
            castables: [],
            total_bricks: 0,
            total_bricks_with_waste: 0,
            total_mass_kg: 0,
            total_volume_m3: 0,
            steps: [],
            missing: [],
          }}
          source="schema: 2\n"
        />
      </UnitsProvider>,
    );
    expect(screen.getByText("No material totals.")).toBeTruthy();
    expect(screen.getByText("No part breakdown items.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Reset Prices" })).toBeNull();
    expect(document.querySelector(".cost-total")).toBeNull();
    expect(screen.queryByText("Castable Batch Sheet")).toBeNull();
    expect(screen.queryByText("Missing / Unquantified")).toBeNull();
    void rerender;
  });

  it("renders exact_cad_bom overlay tables and exports CAD rows in CSV", () => {
    const bomWithCad: V2BomResponse = {
      ...sampleBom,
      exact_cad_bom: {
        model_id: "kahler-salt",
        kind: "box-gas",
        part_count: 420,
        total_volume_m3: 0.91,
        masonry: {
          whole_bricks: 310,
          cut_bricks: 48,
          special_bricks: 32,
          castable_parts: 2,
          gaskets: 1,
          total_masonry_parts: 392,
          counts_by_kind: { brick: 310 },
        },
        steel_cut_list: [
          { role: "buckstay", section: "C4×5.4", count: 4, length_m: 1.8, mass_kg: 58.0 },
        ],
        door_hardware: [
          { label: "hinge", quantity: 3, unit: "ea", note: "9 in heavy-duty pin-and-barrel" },
        ],
        plumbing_train: [
          { label: "manifold", quantity: 1, unit: "ea", spec: "1 in Sch 40 black iron" },
        ],
        delta: {
          analytical_bricks: 380,
          cad_brick_parts: 390,
          brick_ratio: 1.03,
          analytical_volume_m3: 0.88,
          cad_volume_m3: 0.91,
          volume_ratio: 1.03,
        },
      },
    };
    const origClick = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = vi.fn();
    try {
      render(
        <UnitsProvider>
          <V2BomView bom={bomWithCad} source={"schema: 2\n"} slug="kahler" />
        </UnitsProvider>,
      );
      expect(screen.getByText(/Exact CAD Breakdown \(kahler-salt\)/)).toBeTruthy();
      expect(screen.getByText("Steel Cut List")).toBeTruthy();
      expect(screen.getByText("C4×5.4")).toBeTruthy();
      expect(screen.getByText("Door Hardware")).toBeTruthy();
      expect(screen.getByText("Burner Plumbing Train")).toBeTruthy();
      expect(screen.getByText("1 in Sch 40 black iron")).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "Download BOM CSV" }));
    } finally {
      HTMLAnchorElement.prototype.click = origClick;
    }
  });
});

describe("KilnFormEditor", () => {
  const sampleDraft: V2BuilderDraft = {
    id: "studio-arch",
    name: "Studio Sprung Arch",
    preset: "sprung_arch",
    shape: "rectangle",
    mode: "user",
    units: "metric",
    notes: "Initial notes",
    follows: null,
    length_m: 0.9,
    width_m: 0.7,
    diameter_m: null,
    sides: null,
    height_m: 0.9,
    roof_form: "vault",
    roof_profile: "circular-segment",
    roof_spans: "across",
    arch_rise_m: 0.14,
    crown_height_m: null,
    is_car_kiln: false,
    wall_layers: [{ material: "ifb-k23", thickness_m: 0.114, role: "face", library: "ifb-k23", mix: null }],
    crown_layers: [],
    floor_layers: [],
    heating_kind: "gas",
    fuel_kind: "propane",
    burner_type: "venturi",
    burner_model: "venturi-34",
    burner_count: 2,
    burner_rating_w: 30000,
    burner_pressure_pa: 68947,
    element_alloy: null,
    element_power_w: null,
    element_voltage_v: null,
    element_current_a: null,
    element_breaker_a: null,
    element_count: null,
    element_faces: [],
    chimney_height_m: 3.0,
    chimney_width_m: 0.23,
    chimney_depth_m: 0.23,
    chimney_diameter_m: null,
    chimney_shape: "rectangle",
    flue_width_m: 0.2,
    flue_height_m: 0.2,
    flue_area_m2: 0.04,
    draft_kind: "down",
    target_cone: "10",
    target_temp_c: 1300,
    target_rate_c_per_hr: 60,
    firing_time_hr: 8,
    atmosphere: "reduction",
    restraint_by: "steel-frame",
    shell_finish: "painted",
    ambient_temp_c: 20,
    elevation_m: 150,
  };

  it("extracts draft, edits all sections including layers/shapes/heating, handles errors, and applies rendered YAML", async () => {
    const onApply = vi.fn();
    server.routes.set("POST /api/v2/builder/extract", () => json({ detail: "Invalid YAML" }, 422));

    render(<KilnFormEditor source="bad: [" onApplyYaml={onApply} />);
    expect(screen.getByText("Loading visual form from YAML…")).toBeTruthy();
    expect((await screen.findByRole("alert")).textContent).toBe("Invalid YAML");

    server.routes.set("POST /api/v2/builder/extract", () => json(sampleDraft));
    fireEvent.click(screen.getByRole("button", { name: "Retry extract" }));
    const nameInput = (await screen.findByLabelText("Kiln name")) as HTMLInputElement;
    expect(nameInput.value).toBe("Studio Sprung Arch");

    // Edit identity & dimensions (switch to polygon -> diameter & sides, then back or keep)
    fireEvent.change(nameInput, { target: { value: "Edited Kiln" } });
    fireEvent.change(screen.getByLabelText("Kiln ID"), { target: { value: "edited-kiln" } });
    fireEvent.change(screen.getByLabelText("Preset"), { target: { value: "car_kiln" } });
    fireEvent.change(screen.getByLabelText("Mode"), { target: { value: "reference" } });
    fireEvent.change(screen.getByLabelText("YAML output units"), { target: { value: "us" } });
    fireEvent.change(screen.getByLabelText("Follows"), { target: { value: "fast-fire" } });
    fireEvent.change(screen.getByLabelText("Notes"), { target: { value: "Updated notes" } });

    fireEvent.change(screen.getByLabelText("Interior length (m)"), { target: { value: "1.1" } });
    fireEvent.change(screen.getByLabelText("Interior width (m)"), { target: { value: "0.8" } });
    fireEvent.change(screen.getByLabelText("Wall / springing height (m)"), { target: { value: "1.0" } });
    fireEvent.change(screen.getByLabelText("Roof form"), { target: { value: "dome" } });
    fireEvent.change(screen.getByLabelText("Roof form"), { target: { value: "vault" } });
    fireEvent.change(screen.getByLabelText("Roof profile"), { target: { value: "catenary" } });
    fireEvent.change(screen.getByLabelText("Roof spans"), { target: { value: "along" } });
    fireEvent.change(screen.getByLabelText("Arch / dome rise (m)"), { target: { value: "0.2" } });
    fireEvent.change(screen.getByLabelText("Crown height (m)"), { target: { value: "1.2" } });
    fireEvent.click(screen.getByLabelText("Car / shuttle kiln"));

    // Door, Bag Wall & Firebox controls (visible for non-round shapes, firebox visible for wood/solid/oil)
    expect(screen.getByText("Door, Bag Wall & Firebox")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Door width (m)"), { target: { value: "0.55" } });
    fireEvent.change(screen.getByLabelText("Door height (m)"), { target: { value: "0.8" } });
    fireEvent.change(screen.getByLabelText("Bag wall height (m)"), { target: { value: "0.4" } });
    fireEvent.change(screen.getByLabelText("Bag wall thickness (m)"), { target: { value: "0.114" } });
    fireEvent.change(screen.getByLabelText("Heating kind"), { target: { value: "wood" } });
    fireEvent.change(screen.getByLabelText("Firebox width (m)"), { target: { value: "0.45" } });
    fireEvent.change(screen.getByLabelText("Firebox length (m)"), { target: { value: "0.6" } });
    fireEvent.change(screen.getByLabelText("Heating kind"), { target: { value: "gas" } });

    fireEvent.change(screen.getByLabelText("Chamber shape"), { target: { value: "polygon" } });
    expect(screen.queryByText("Door, Bag Wall & Firebox")).toBeNull();
    fireEvent.change(screen.getByLabelText("Diameter (m)"), { target: { value: "1.0" } });
    fireEvent.change(screen.getByLabelText("Polygon sides"), { target: { value: "12" } });

    // Lining layers: add, edit, remove
    fireEvent.click(screen.getByRole("button", { name: "Add wall layer" }));
    fireEvent.click(screen.getByRole("button", { name: "Add crown layer" }));
    fireEvent.click(screen.getByRole("button", { name: "Add floor layer" }));
    const materialInputs = screen.getAllByLabelText("Material") as HTMLInputElement[];
    fireEvent.change(materialInputs[0]!, { target: { value: "ifb-k26" } });
    const thickInputs = screen.getAllByLabelText("Thickness (m)") as HTMLInputElement[];
    fireEvent.change(thickInputs[0]!, { target: { value: "0.15" } });
    const roleSelects = screen.getAllByLabelText("Role") as HTMLSelectElement[];
    fireEvent.change(roleSelects[0]!, { target: { value: "ring" } });
    fireEvent.click(screen.getByRole("button", { name: "Remove wall layer 2" }));

    // Heating: edit gas fields, then switch to hybrid to also exercise electric element fields
    fireEvent.change(screen.getByLabelText("Fuel"), { target: { value: "natural-gas" } });
    fireEvent.change(screen.getByLabelText("Burner type"), { target: { value: "power" } });
    fireEvent.change(screen.getByLabelText("Burner model"), { target: { value: "PB-2" } });
    fireEvent.change(screen.getByLabelText("Burner count"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Burner rating (W)"), { target: { value: "35000" } });
    fireEvent.change(screen.getByLabelText("Manifold pressure (Pa)"), { target: { value: "1723" } });

    fireEvent.change(screen.getByLabelText("Heating kind"), { target: { value: "hybrid" } });
    fireEvent.change(screen.getByLabelText("Element alloy"), { target: { value: "kanthal-a1" } });
    fireEvent.change(screen.getByLabelText("Element power (W)"), { target: { value: "6000" } });
    fireEvent.change(screen.getByLabelText("Supply voltage (V)"), { target: { value: "240" } });
    fireEvent.change(screen.getByLabelText("Supply current (A)"), { target: { value: "25" } });
    fireEvent.change(screen.getByLabelText("Breaker rating (A)"), { target: { value: "35" } });
    fireEvent.change(screen.getByLabelText("Element count"), { target: { value: "4" } });
    const facesGroup = screen.getByRole("group", { name: "Element wall faces" });
    fireEvent.click(within(facesGroup).getByLabelText("left"));
    fireEvent.click(within(facesGroup).getByLabelText("right"));
    fireEvent.click(within(facesGroup).getByLabelText("left")); // uncheck toggle branch

    // Chimney, flue, draft, target, restraint, site
    fireEvent.change(screen.getByLabelText("Draft"), { target: { value: "cross" } });
    fireEvent.change(screen.getByLabelText("Atmosphere"), { target: { value: "oxidation" } });
    fireEvent.change(screen.getByLabelText("Target cone"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Target temp (°C)"), { target: { value: "1260" } });
    fireEvent.change(screen.getByLabelText("Target rate (°C/hr)"), { target: { value: "75" } });
    fireEvent.change(screen.getByLabelText("Firing time (hr)"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Chimney height (m)"), { target: { value: "3.5" } });
    fireEvent.change(screen.getByLabelText("Chimney width (m)"), { target: { value: "0.25" } });
    fireEvent.change(screen.getByLabelText("Chimney depth (m)"), { target: { value: "0.25" } });
    fireEvent.change(screen.getByLabelText("Chimney shape"), { target: { value: "circle" } });
    fireEvent.change(screen.getByLabelText("Chimney diameter (m)"), { target: { value: "0.3" } });
    fireEvent.change(screen.getByLabelText("Flue width (m)"), { target: { value: "0.22" } });
    fireEvent.change(screen.getByLabelText("Flue height (m)"), { target: { value: "0.22" } });
    fireEvent.change(screen.getByLabelText("Flue area (m²)"), { target: { value: "0.048" } });
    fireEvent.change(screen.getByLabelText("Restraint"), { target: { value: "iron-bands" } });
    fireEvent.change(screen.getByLabelText("Shell finish"), { target: { value: "bare-brick" } });
    fireEvent.change(screen.getByLabelText("Ambient temp (°C)"), { target: { value: "15" } });
    fireEvent.change(screen.getByLabelText("Elevation (m)"), { target: { value: "" } });

    expect(screen.getByText("Unapplied form edits")).toBeTruthy();

    // Render error surfaced, then render succeeds
    server.routes.set("POST /api/v2/builder/render", () => json({ detail: "Render rejected" }, 422));
    fireEvent.click(screen.getByRole("button", { name: "Apply to YAML" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Render rejected");

    server.routes.set("POST /api/v2/builder/render", () =>
      json({ source: "schema: 2\nname: Edited Kiln\n" }),
    );
    fireEvent.submit(document.querySelector(".builder-form")!);
    await waitFor(() => expect(onApply).toHaveBeenCalledWith("schema: 2\nname: Edited Kiln\n"));

    // Reload from YAML clears dirty state
    fireEvent.change(screen.getByLabelText("Kiln name"), { target: { value: "Dirty" } });
    expect(screen.getByText("Unapplied form edits")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reload from YAML" }));
    await waitFor(() =>
      expect((screen.getByLabelText("Kiln name") as HTMLInputElement).value).toBe("Studio Sprung Arch"),
    );
  });
});

describe("KilnWizard", () => {
  it("walks through all 3 steps, selects all 6 presets, edits dimensions/lining/firing, and generates YAML", async () => {
    const onComplete = vi.fn();
    render(<KilnWizard onComplete={onComplete} />);

    // Step 1: all 6 preset cards visible
    expect(document.querySelector(".wizard")).toBeTruthy();
    expect(document.querySelectorAll(".wizard-step")).toHaveLength(3);
    expect(document.querySelector(".wizard-step.active")?.textContent).toContain("Choose Preset & Shape");
    const presetsContainer = document.querySelector(".wizard-presets")!;
    expect(within(presetsContainer as HTMLElement).getAllByRole("button")).toHaveLength(6);

    fireEvent.change(screen.getByLabelText("Design name"), { target: { value: "Studio Wizard Kiln" } });
    fireEvent.change(screen.getByLabelText("Notes"), { target: { value: "Backyard shed" } });

    // Exercise selecting each preset
    for (const label of ["Catenary Arch", "Box Electric", "Round Electric", "Dome", "Car Kiln", "Sprung Arch"]) {
      fireEvent.click(screen.getByRole("button", { name: new RegExp(label) }));
    }
    fireEvent.click(screen.getByRole("button", { name: /Round Electric/ }));

    // Step 2: Dimensions & Lining
    fireEvent.click(screen.getByRole("button", { name: "Next: Dimensions & Lining" }));
    expect(document.querySelector(".wizard-step.active")?.textContent).toContain("Dimensions & Lining");
    fireEvent.change(screen.getByLabelText("Diameter (m)"), { target: { value: "0.75" } });
    fireEvent.click(screen.getByRole("button", { name: "Add wall layer" }));
    fireEvent.click(screen.getByRole("button", { name: "Add crown layer" }));
    fireEvent.click(screen.getByRole("button", { name: "Add floor layer" }));

    // Step 3: Firing & Generate
    fireEvent.click(screen.getByRole("button", { name: "Next: Firing & Generate" }));
    expect(document.querySelector(".wizard-step.active")?.textContent).toContain("Firing & Generate");
    expect(screen.getByText("Studio Wizard Kiln")).toBeTruthy();
    expect(screen.getByText(/round_electric/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Target cone"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Atmosphere"), { target: { value: "oxidation" } });
    fireEvent.change(screen.getByLabelText("Draft"), { target: { value: "none" } });
    fireEvent.change(screen.getByLabelText("Restraint"), { target: { value: "iron-bands" } });

    // Back to Step 2 and forward via step tab
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(document.querySelector(".wizard-step.active")?.textContent).toContain("Dimensions & Lining");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(document.querySelector(".wizard-step.active")?.textContent).toContain("Choose Preset & Shape");
    fireEvent.click(screen.getByRole("tab", { name: /3\. Firing & Generate/ }));

    // Render error, then success
    server.routes.set("POST /api/v2/builder/render", () => json({ detail: "Wizard render failed" }, 400));
    fireEvent.click(screen.getByRole("button", { name: "Generate & Open in Editor" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Wizard render failed");

    server.routes.set("POST /api/v2/builder/render", () =>
      json({ source: "schema: 2\nname: Studio Wizard Kiln\n" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Generate & Open in Editor" }));
    await waitFor(() =>
      expect(onComplete).toHaveBeenCalledWith("schema: 2\nname: Studio Wizard Kiln\n"),
    );
  });
});

describe("V2HardwareView", () => {
  const fullHardware: V2HardwareResponse = {
    id: "hybrid-kiln",
    name: "Hybrid Test Kiln",
    firing_kind: "hybrid",
    steel: {
      restraint_kind: "buckstay_frame",
      thrust_n_per_m: 1500,
      buckstay_section: "C4×5.4",
      buckstay_count: 4,
      buckstay_spacing_m: 0.9,
      tie_rod_diameter_mm: 12.7,
      tie_rod_nominal: "1/2 in UNC",
      tie_rod_tension_n: 1350,
      tie_rod_count: 2,
      bands: null,
      allowable_stress_mpa: 82.7,
      notes: ["Buckstays sized at 12,000 psi."],
    },
    electric: {
      power_w: 9600,
      voltage_v: 240,
      phases: 1,
      alloy_id: "kanthal-a1",
      wire_diameter_mm: 2.05,
      awg: 12,
      surface_load_w_cm2: 2.1,
      element_count: 6,
      element_resistance_ohm: 4.5,
      wire_length_m: 14.2,
      line_current_a: 40,
      required_ampacity_a: 50,
      breaker_amps: 50,
      supply_awg: "6 AWG",
      notes: ["NEC 210.20(A) 125% continuous duty."],
    },
    gas: {
      fuel_kind: "propane",
      burner_model: "venturi-34",
      burner_type: "venturi",
      burner_count: 2,
      rated_btu_hr_each: 50000,
      total_btu_hr: 100000,
      manifold_pressure_psi: 10,
      manifold_pressure_in_wc: 277,
      ambient_temp_f: 40,
      cylinder_capacity_btu_hr: 85000,
      cylinders_100lb: 2,
      recommended_tank_gallons: 250,
      tank_capacity_btu_hr: 210000,
      notes: ["Manifold regulator required."],
    },
    notes: ["Combined hybrid hardware schedule."],
  };

  it("renders loading, error, empty, no-hardware, buckstay, circular band, electric, gas, and assumption controls", () => {
    const { rerender } = render(<V2HardwareView isLoading />);
    expect(screen.getByText("Sizing hardware & supply…")).toBeTruthy();

    rerender(<V2HardwareView error={new Error("Hardware offline")} />);
    expect(screen.getByRole("alert").textContent).toBe("Hardware offline");

    rerender(<V2HardwareView hardware={null} emptyMessage="Nothing to size." />);
    expect(screen.getByText("Nothing to size.")).toBeTruthy();

    rerender(
      <V2HardwareView
        hardware={{
          id: "plain",
          name: "Plain Box",
          firing_kind: "none",
          steel: null,
          electric: null,
          gas: null,
          notes: [],
        }}
      />,
    );
    expect(screen.getByText(/No structural steel, electric supply, or gas supply hardware required/)).toBeTruthy();

    const onAmbient = vi.fn();
    const onVoltage = vi.fn();
    const onPhases = vi.fn();
    rerender(
      <UnitsProvider>
        <V2HardwareView
          hardware={fullHardware}
          ambientTempF={40}
          onAmbientTempFChange={onAmbient}
          voltageV={240}
          onVoltageVChange={onVoltage}
          phases={1}
          onPhasesChange={onPhases}
        />
      </UnitsProvider>,
    );

    expect(document.querySelector(".hardware-panel")).toBeTruthy();
    expect(document.querySelector(".hardware-grid")).toBeTruthy();
    expect(rowValue("Buckstay section")).toBe("C4×5.4");
    expect(rowValue("Tie-rod size")).toBe("1/2 in UNC");
    expect(rowValue("Breaker rating")).toBe("50 A");
    expect(rowValue("Supply conductor")).toBe("6 AWG");
    expect(rowValue("Burners")).toBe("2 × venturi-34 (venturi)");
    expect(rowValue("100 lb cylinders")).toContain("2 (");
    expect(rowValue("ASME tank (1/3-full)")).toContain("250 gal");
    expect(screen.getByText("Combined hybrid hardware schedule.")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Ambient temp (°F)"), { target: { value: "20" } });
    expect(onAmbient).toHaveBeenCalledWith(20);
    fireEvent.change(screen.getByLabelText("Supply voltage (V)"), { target: { value: "208" } });
    expect(onVoltage).toHaveBeenCalledWith(208);
    fireEvent.change(screen.getByLabelText("Phases"), { target: { value: "3" } });
    expect(onPhases).toHaveBeenCalledWith(3);

    // Circular steel bands & null optional gas/steel fields
    rerender(
      <UnitsProvider>
        <V2HardwareView
          hardware={{
            id: "round",
            name: "Round Kiln",
            firing_kind: "gas",
            steel: {
              restraint_kind: "circular_bands",
              thrust_n_per_m: 800,
              buckstay_section: null,
              buckstay_count: 0,
              buckstay_spacing_m: null,
              tie_rod_diameter_mm: null,
              tie_rod_nominal: null,
              tie_rod_tension_n: 0,
              tie_rod_count: 0,
              bands: {
                count: 3,
                width_mm: 50.8,
                thickness_mm: 4.76,
                tension_n: 400,
                section: "3/16×2 in flat bar",
              },
              allowable_stress_mpa: 82.7,
              notes: [],
            },
            electric: null,
            gas: {
              fuel_kind: "natural-gas",
              burner_model: null,
              burner_type: "atmospheric",
              burner_count: 2,
              rated_btu_hr_each: 40000,
              total_btu_hr: 80000,
              manifold_pressure_psi: null,
              manifold_pressure_in_wc: null,
              ambient_temp_f: 60,
              cylinder_capacity_btu_hr: null,
              cylinders_100lb: null,
              recommended_tank_gallons: null,
              tank_capacity_btu_hr: null,
              notes: [],
            },
            notes: [],
          }}
        />
      </UnitsProvider>,
    );
    expect(rowValue("Circular bands")).toBe("3 × 3/16×2 in flat bar");
    expect(rowValue("Manifold pressure")).toBe("—");
    expect(rowValue("100 lb cylinders")).toBe("—");
    expect(rowValue("ASME tank (1/3-full)")).toBe("—");
  });
});

function makeMockWebGLContext(opts: { shaderOk?: boolean; linkOk?: boolean } = {}) {
  const shaderOk = opts.shaderOk ?? true;
  const linkOk = opts.linkOk ?? true;
  return {
    VERTEX_SHADER: 0x8b31,
    FRAGMENT_SHADER: 0x8b30,
    COMPILE_STATUS: 0x8b81,
    LINK_STATUS: 0x8b82,
    ARRAY_BUFFER: 0x8892,
    STATIC_DRAW: 0x88e4,
    FLOAT: 0x1406,
    DEPTH_TEST: 0x0b71,
    COLOR_BUFFER_BIT: 0x4000,
    DEPTH_BUFFER_BIT: 0x0100,
    TRIANGLES: 0x0004,
    LINES: 0x0001,
    createShader: vi.fn(() => ({})),
    shaderSource: vi.fn(),
    compileShader: vi.fn(),
    getShaderParameter: vi.fn(() => shaderOk),
    deleteShader: vi.fn(),
    createProgram: vi.fn(() => ({})),
    attachShader: vi.fn(),
    linkProgram: vi.fn(),
    getProgramParameter: vi.fn(() => linkOk),
    deleteProgram: vi.fn(),
    useProgram: vi.fn(),
    getAttribLocation: vi.fn(() => 0),
    createBuffer: vi.fn(() => ({})),
    bindBuffer: vi.fn(),
    bufferData: vi.fn(),
    enableVertexAttribArray: vi.fn(),
    vertexAttribPointer: vi.fn(),
    deleteBuffer: vi.fn(),
    getUniformLocation: vi.fn(() => ({})),
    uniformMatrix4fv: vi.fn(),
    uniform3fv: vi.fn(),
    viewport: vi.fn(),
    enable: vi.fn(),
    clearColor: vi.fn(),
    clear: vi.fn(),
    drawArrays: vi.fn(),
  } as unknown as WebGLRenderingContext;
}

const samplePreview3D: V2GeometryPreview = {
  id: "kiln-3d",
  name: "Test 3D Kiln",
  units: "m",
  plan_bounds: { min_x: 0, max_x: 1, min_y: -0.5, max_y: 0.5 },
  section_bounds: { min_x: 0, max_x: 1, min_z: 0, max_z: 1.2 },
  chambers: [
    {
      name: "chamber",
      plan: "rectangle",
      x_min: 0,
      x_max: 0.9,
      y_min: -0.45,
      y_max: 0.45,
      z_floor: 0,
      z_top: 0.8,
      width_m: 0.9,
      length_m: 0.9,
      diameter_m: null,
      sides: null,
      polygon: [],
      wall_layers: [{ material: "ifb-k23", role: "hot-face", thickness_m: 0.114 }],
    },
  ],
  roofs: [
    {
      name: "arch",
      form: "vault",
      profile: "circular-segment",
      over: ["chamber"],
      span_m: 0.9,
      rise_m: 0.2,
      z_springing: 0.8,
      z_crown: 1.0,
      thickness_m: 0.114,
      intrados: [
        [0, 0.8],
        [0.45, 1.0],
        [0.9, 0.8],
      ],
      extrados: [
        [0, 0.914],
        [0.45, 1.114],
        [0.9, 0.914],
      ],
      layers: [{ material: "ifb-k23", role: "arch", thickness_m: 0.114 }],
    },
  ],
  fireboxes: [],
  bag_walls: [],
  chimneys: [],
  dimensions: [],
  missing: [],
};

describe("KilnViewer3D", () => {
  it("renders SVG 3D fallback when WebGL is unavailable and supports orbit, zoom, cutaway, wireframe, explode, and reset", () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);

    const { rerender } = render(<KilnViewer3D preview={samplePreview3D} />);
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();
    const viewport = document.querySelector(".viewer-3d-viewport") as HTMLElement;
    expect(viewport.querySelectorAll("svg polygon").length).toBeGreaterThan(10);

    // Drag orbit + wheel + zoom buttons
    fireEvent.pointerDown(viewport, { clientX: 100, clientY: 100, pointerId: 1 });
    fireEvent.pointerMove(viewport, { clientX: 130, clientY: 85, pointerId: 1 });
    fireEvent.pointerUp(viewport, { pointerId: 1 });
    expect(document.querySelector(".viewer-3d-meta")?.textContent).toContain("Azimuth -153°");

    fireEvent.wheel(viewport, { deltaY: -100 });
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));

    // Cutaway slider, wireframe, explode layers, reset
    fireEvent.change(screen.getByLabelText("Cutaway z-fraction"), { target: { value: "0.5" } });
    expect(screen.getByText("50%")).toBeTruthy();

    fireEvent.click(screen.getByLabelText("Wireframe"));
    const firstPoly = viewport.querySelector("svg polygon");
    expect(firstPoly?.getAttribute("fill")).toBe("none");

    fireEvent.click(screen.getByLabelText("Explode layers"));
    fireEvent.click(screen.getByRole("button", { name: "Reset camera" }));
    expect(screen.getByText("100%")).toBeTruthy();
    expect(document.querySelector(".viewer-3d-meta")?.textContent).toContain("Azimuth -135°");

    // Empty geometry fallback
    rerender(
      <KilnViewer3D
        compact
        preview={{
          ...samplePreview3D,
          chambers: [],
          roofs: [],
        }}
      />,
    );
    expect(document.querySelector(".viewer-3d-frame.compact")).toBeTruthy();
    expect(screen.getByText("No 3D chamber or roof geometry available to render.")).toBeTruthy();
  });

  it("renders native WebGL 3D when supported, draws wireframe LINES, toggles to SVG 3D, and falls back on shader/link errors", () => {
    const gl = makeMockWebGLContext();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => gl as never);

    render(<KilnViewer3D preview={samplePreview3D} />);
    expect(screen.getByText("WebGL 3D")).toBeTruthy();
    expect(document.querySelector(".viewer-3d-meta")?.textContent).toContain("Azimuth -135°");
    expect(document.querySelector("canvas")).toBeTruthy();
    expect(gl.drawArrays).toHaveBeenCalledWith(gl.TRIANGLES, 0, expect.any(Number));

    // Toggle wireframe in WebGL mode (LINES)
    fireEvent.click(screen.getByLabelText("Wireframe"));
    expect(gl.drawArrays).toHaveBeenCalledWith(gl.LINES, 0, expect.any(Number));

    // Toggle manually to SVG 3D and back to WebGL 3D
    fireEvent.click(screen.getByRole("button", { name: "Use SVG 3D" }));
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Use WebGL 3D" }));
    expect(screen.getByText("WebGL 3D")).toBeTruthy();

    // Fallback when shader compilation fails
    cleanup();
    const badShaderGl = makeMockWebGLContext({ shaderOk: false });
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => badShaderGl as never,
    );
    render(<KilnViewer3D preview={samplePreview3D} />);
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();

    // Fallback when program linking fails
    cleanup();
    const badLinkGl = makeMockWebGLContext({ linkOk: false });
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => badLinkGl as never,
    );
    render(<KilnViewer3D preview={samplePreview3D} />);
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();

    // Fallback when createProgram returns null or getContext throws
    cleanup();
    const nullProgramGl = makeMockWebGLContext();
    (nullProgramGl.createProgram as ReturnType<typeof vi.fn>).mockReturnValue(null);
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => nullProgramGl as never,
    );
    render(<KilnViewer3D preview={samplePreview3D} />);
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();

    cleanup();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => {
      throw new Error("WebGL blocked");
    });
    render(<KilnViewer3D preview={samplePreview3D} />);
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();
  });

  it("caches WebGL program and buffers across orbit/zoom frames and disposes on unmount", () => {
    const gl = makeMockWebGLContext();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => gl as never);

    const { unmount } = render(<KilnViewer3D preview={samplePreview3D} />);
    expect(gl.compileShader).toHaveBeenCalledTimes(2);
    expect(gl.bufferData).toHaveBeenCalledTimes(3);
    expect(gl.drawArrays).toHaveBeenCalledTimes(1);

    // Zoom changes camera matrix only — no shader recompile or buffer re-upload
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(gl.compileShader).toHaveBeenCalledTimes(2);
    expect(gl.bufferData).toHaveBeenCalledTimes(3);
    expect(gl.drawArrays).toHaveBeenCalledTimes(2);

    unmount();
    expect(gl.deleteProgram).toHaveBeenCalledTimes(1);
    expect(gl.deleteBuffer).toHaveBeenCalledTimes(3);
  });
});

describe("KilnCoursesView and V2BomView masonry courses", () => {
  const sampleBrickSchedule: V2BrickScheduleResponse = {
    id: "arch-kiln",
    name: "Olsen Sprung Arch",
    arches: [
      {
        name: "main-arch",
        profile: "circular-segment",
        span_m: 0.914,
        rise_m: 0.229,
        thickness_m: 0.114,
        inside_radius_m: 0.57,
        central_angle_deg: 106.2,
        skewback_angle_deg: 36.9,
        arch_length_m: 1.05,
        bricks_per_ring: { "#1 Arch": 12, Straight: 4 },
        total_per_ring: 16,
        ring_count: 8,
        total_bricks: 128,
        source_table: "HWI / UR-28",
      },
    ],
    rings: [
      {
        name: "round-wall",
        inside_diameter_m: 0.71,
        thickness_m: 0.114,
        counts_per_course: { "#2 Wedge": 10, Straight: 2 },
        total_per_course: 12,
        courses: 9,
        total_bricks: 108,
        source_table: "HWI Ring Table",
      },
    ],
    courses: [
      {
        part: "chamber.left_wall",
        width_or_circumference_m: 1.14,
        height_m: 0.91,
        brick_length_m: 0.2286,
        course_height_m: 0.0635,
        courses: 14,
        bricks_per_course: 5,
        bond: "running",
        total_bricks: 70,
      },
    ],
    mortar: {
      brick_count: 306,
      mortar_kg_lo: 55,
      mortar_kg_hi: 72,
      bags_25kg_lo: 3,
      bags_25kg_hi: 3,
      reference: "BNZ Insulating Firebrick Mortar Guide",
    },
    notes: ["Dry-fit skewbacks before setting arch centering form."],
  };

  it("renders arch taper table, cylindrical rings, running-bond SVGs, mortar estimate, and empty fallback", () => {
    localStorage.setItem("kilndesigner.units", "metric");
    const { rerender } = render(
      <UnitsProvider>
        <KilnCoursesView schedule={sampleBrickSchedule} />
      </UnitsProvider>,
    );

    expect(screen.getByText("Arch Taper Brick Schedule")).toBeTruthy();
    expect(screen.getByText("HWI / UR-28")).toBeTruthy();
    expect(screen.getByText("36.9°")).toBeTruthy();
    expect(screen.getByText("12 × #1 Arch, 4 × Straight")).toBeTruthy();
    expect(screen.getByText("Cylindrical Ring Brick Schedule")).toBeTruthy();
    expect(screen.getByText("HWI Ring Table")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Running bond course diagram for chamber.left_wall" })).toBeTruthy();
    expect(rowValue("Dry mortar")).toBe("55 kg – 72 kg");
    expect(rowValue("25 kg bags")).toBe("3–3 bags");
    expect(screen.getByText("BNZ Insulating Firebrick Mortar Guide")).toBeTruthy();
    expect(screen.getByText("Dry-fit skewbacks before setting arch centering form.")).toBeTruthy();

    // Empty schedule state
    rerender(
      <UnitsProvider>
        <KilnCoursesView
          schedule={{
            id: "empty",
            name: "Empty",
            arches: [],
            rings: [],
            courses: [],
            mortar: {
              brick_count: 0,
              mortar_kg_lo: 0,
              mortar_kg_hi: 0,
              bags_25kg_lo: 0,
              bags_25kg_hi: 0,
              reference: "",
            },
            notes: [],
          }}
        />
      </UnitsProvider>,
    );
    expect(
      screen.getByText("No vaulted arches, cylindrical rings, or brick wall courses defined."),
    ).toBeTruthy();
  });

  it("toggles Masonry Courses & Arch Taper inside standalone V2BomView and handles errors", async () => {
    server.routes.set("POST /api/v2/bricks", () => json(sampleBrickSchedule));
    render(
      <UnitsProvider>
        <V2BomView
          bom={{
            id: "k1",
            name: "Kiln 1",
            items: [],
            totals_by_material: [],
            castables: [],
            total_bricks: 0,
            total_bricks_with_waste: 0,
            total_mass_kg: 0,
            total_volume_m3: 0,
            steps: [],
            missing: [],
          }}
          source="schema: 2\n"
        />
      </UnitsProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Masonry Courses & Arch Taper" }));
    expect(await screen.findByText("Arch Taper Brick Schedule")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hide Masonry Courses" }));
    expect(screen.queryByText("Arch Taper Brick Schedule")).toBeNull();

    // Error state in standalone query
    server.routes.set("POST /api/v2/bricks", () => json({ detail: "Bricks error" }, 500));
    fireEvent.click(screen.getByRole("button", { name: "Masonry Courses & Arch Taper" }));
    expect(await screen.findByText(/Masonry schedule unavailable: Bricks error/)).toBeTruthy();
  });
});

describe("V2ScheduleView", () => {
  const presets: V2SchedulePreset[] = [
    {
      id: "cone_10_reduction",
      name: "Cone 10 Reduction Glaze",
      segments: [
        {
          label: "Water smoking",
          target_temp_c: 200,
          rate_c_per_hr: 60,
          hold_hr: 0.5,
          segment_type: "ramp",
        },
        {
          label: "Top soak",
          target_temp_c: 1305,
          rate_c_per_hr: 100,
          hold_hr: 0.5,
          segment_type: "ramp",
        },
      ],
    },
    {
      id: "bisque_06",
      name: "Cone 06 Bisque",
      segments: [
        {
          label: "Bisque ramp",
          target_temp_c: 1000,
          rate_c_per_hr: 80,
          hold_hr: 0.25,
          segment_type: "ramp",
        },
      ],
    },
  ];

  const scheduleResponse: V2ScheduleResponse = {
    schedule: {
      name: "Cone 10 Reduction Glaze",
      peak_temp_c: 1305,
      total_duration_hr: 15.2,
      estimated_cone: "Cone 10",
      points: [
        { time_hr: 0, temp_c: 20, segment_index: 0 },
        { time_hr: 3.5, temp_c: 200, segment_index: 0 },
        { time_hr: 15.2, temp_c: 1305, segment_index: 1 },
      ],
      controller_program: "SEG 1: 60 C/HR -> 200 C (HOLD 0.5 HR)\nSEG 2: 100 C/HR -> 1305 C",
      notes: ["Reduce at 1000 °C for 45 minutes."],
    },
    furniture: {
      shelves_per_layer: 2,
      shelf_layers: 3,
      total_shelves: 6,
      post_count: 12,
      shelf_width_m: 0.4,
      shelf_depth_m: 0.35,
      stacking_volume_m3: 0.24,
      furniture_mass_kg: 32,
      ware_mass_kg: 76.8,
      total_thermal_load_kg: 108.8,
      notes: ["Allow 25 mm clearance from hot face."],
    },
  };

  it("loads presets, edits segments, plots curve, summarizes furniture, and copies/downloads controller program", async () => {
    localStorage.setItem("kilndesigner.units", "metric");
    server.routes.set("GET /api/v2/schedules/presets", () => json(presets));
    server.routes.set("POST /api/v2/schedule", () => json(scheduleResponse));

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:sched");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <UnitsProvider>
          <V2ScheduleView source="schema: 2\nname: Demo\n" />
        </UnitsProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Kiln Furniture & Stacking Layout")).toBeTruthy();
    expect(screen.getByText("15.2 hr")).toBeTruthy();
    expect(document.querySelector(".schedule-summary .pill")?.textContent).toBe("Cone 10");
    expect(screen.getByRole("img", { name: /Firing curve/ })).toBeTruthy();
    expect(rowValue("Total shelves")).toBe("6");
    expect(rowValue("Posts required")).toBe("12");
    expect(screen.getByText("Reduce at 1000 °C for 45 minutes.")).toBeTruthy();

    // Edit segments, add & remove segment, switch preset, adjust furniture inputs
    fireEvent.change(screen.getByLabelText("Segment 1 label"), { target: { value: "Preheat" } });
    fireEvent.change(screen.getByLabelText("Segment 1 type"), { target: { value: "hold" } });
    fireEvent.change(screen.getByLabelText("Segment 1 target °C"), { target: { value: "220" } });
    fireEvent.change(screen.getByLabelText("Segment 1 rate °C/hr"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Segment 1 hold hr"), { target: { value: "1.0" } });
    fireEvent.change(screen.getByLabelText("Schedule name"), { target: { value: "My Schedule" } });
    fireEvent.change(screen.getByLabelText("Ambient temperature (°C)"), { target: { value: "25" } });
    fireEvent.change(screen.getByLabelText("Shelf clearance (m)"), { target: { value: "0.25" } });
    fireEvent.change(screen.getByLabelText("Ware density (kg/m³)"), { target: { value: "350" } });

    fireEvent.click(screen.getByRole("button", { name: "Add segment" }));
    expect(screen.getByLabelText("Segment 3 label")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove segment 3" }));
    expect(screen.queryByLabelText("Segment 3 label")).toBeNull();

    fireEvent.change(screen.getByLabelText("Schedule preset"), { target: { value: "bisque_06" } });
    fireEvent.click(screen.getByRole("button", { name: "Re-evaluate" }));

    // Copy & download controller program
    fireEvent.click(screen.getByRole("button", { name: "Copy program" }));
    expect(await screen.findByText("Controller program copied to clipboard.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(scheduleResponse.schedule.controller_program);

    // Clipboard rejection fallback
    writeText.mockRejectedValueOnce(new Error("denied"));
    fireEvent.click(screen.getByRole("button", { name: "Copy program" }));
    expect(
      await screen.findByText("Could not access clipboard — copy from the program preview below."),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Download .txt" }));
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:sched");

    // Error state on evaluate
    server.routes.set("POST /api/v2/schedule", () => json({ detail: "Bad schedule" }, 422));
    fireEvent.click(screen.getByRole("button", { name: "Re-evaluate" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Bad schedule");

    // Toggle Auto-evaluate off, imperial units, and clipboard-unavailable fallback
    cleanup();
    localStorage.setItem("kilndesigner.units", "imperial");
    Object.defineProperty(navigator, "clipboard", {
      value: undefined,
      configurable: true,
    });
    server.routes.set("POST /api/v2/schedule", () => json(scheduleResponse));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <UnitsProvider>
          <V2ScheduleView source="" />
        </UnitsProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("button", { name: "Copy program" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy program" }));
    expect(
      await screen.findByText("Clipboard unavailable — copy from the program preview below."),
    ).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Auto-evaluate"));
    expect((screen.getByLabelText("Auto-evaluate") as HTMLInputElement).checked).toBe(false);
  });
});

describe("V2SheetChecksView", () => {
  const sampleSheet: V2CheckSheet = {
    id: "arch-thrust",
    title: "Arch Horizontal Thrust",
    label: "Wall stability check",
    reference: "Olsen Kiln Book p. 42",
    cells: [
      {
        symbol: "t_w",
        meaning: "Wall thickness",
        value: 0.114,
        text: null,
        unit: "m",
        label: "m",
        scale: 1,
        offset: 0,
        expr: null,
        formula: null,
        source: "kiln.wall",
      },
      {
        symbol: "cap",
        meaning: "Sliding capacity",
        value: null,
        text: null,
        unit: "N/m",
        label: "N/m",
        scale: 1,
        offset: 0,
        expr: "t_w * 20000",
        formula: "t_w × 20,000",
        source: "masonry friction",
      },
      {
        symbol: "H",
        meaning: "Arch thrust",
        value: 1500,
        text: null,
        unit: "N/m",
        label: "N/m",
        scale: 1,
        offset: 0,
        expr: null,
        formula: null,
        source: "catenary statics",
      },
    ],
    requirements: [
      {
        left: "H",
        op: "<=",
        right: "cap",
        level: "error",
        holds: true,
        margin: "H = 1,500 N/m, 65.8 % of cap = 2,280 N/m",
      },
    ],
    rule: null,
    rule_holds: true,
    rule_level: "error",
    lever: { symbol: "t_w", lo: 0.05, hi: 0.4, step: null },
    status: "pass",
    solve: null,
  };

  const sampleEngineering: V2EngineeringResponse = {
    id: "eng-kiln",
    name: "Hybrid Engineering Kiln",
    foundation: {
      id: "eng-kiln",
      name: "Hybrid Engineering Kiln",
      floor_below: "concrete-slab",
      is_concrete_slab: true,
      footprint_m2: 1.8,
      estimated_dead_load_kg: 1450,
      bearing_pressure_kpa: 7.9,
      underside_temp_c: 145,
      concrete_cp_j_kg_k: 950,
      moisture_pct: 3.0,
      air_gap_recommended: true,
      spalling_risk: "caution",
      missing: [],
      notes: ["Provide 25 mm ventilated air gap under concrete slab."],
    },
    door_headers: {
      id: "eng-kiln",
      name: "Hybrid Engineering Kiln",
      doors: [
        {
          name: "main-door",
          host: "chamber",
          face: "front",
          shape: "rect",
          clear_span_m: 0.65,
          bearing_m: 0.1,
          effective_span_m: 0.75,
          wall_thickness_m: 0.23,
          wall_above_m: 0.45,
          arching_applies: true,
          load_model: "arching_triangle",
          total_load_n: 820,
          max_moment_nm: 154,
          required_sx_in3: 0.42,
          recommended_section: "L3x3x1/4",
          notes: [],
        },
      ],
      missing: [],
      notes: ["Verify lintel bearing length >= 100 mm."],
    },
    hybrid: {
      id: "eng-kiln",
      name: "Hybrid Engineering Kiln",
      alloy_id: "kanthal-a1",
      alloy_name: "Kanthal A-1",
      endothermic_limit_c: 1050,
      handover_temp_c: 900,
      electric_kw: 8.5,
      burner_btu_hr: 60000,
      burner_kw: 17.6,
      total_peak_input_kw: 26.1,
      electric_peak_share: 0.326,
      late_available_heat_fraction: 0.48,
      late_burner_delivered_kw: 8.4,
      late_electric_share: 0.503,
      target_temp_c: 1280,
      fuel_kinds: ["propane"],
      missing: [],
      notes: ["Switch to gas burners above 900 °C."],
    },
    check_sheets: [sampleSheet],
  };

  it("evaluates check sheets live with input overrides, reset button, and renders foundation/door/hybrid cards cleanly", () => {
    const onMoisture = vi.fn();
    const onHandover = vi.fn();

    const { container } = render(
      <UnitsProvider>
        <V2ChecksView
          findings={[]}
          sheets={[sampleSheet]}
          engineering={sampleEngineering}
          moisturePct={3}
          onMoisturePctChange={onMoisture}
          handoverTempC={900}
          onHandoverTempCChange={onHandover}
        />
      </UnitsProvider>,
    );

    // No-flags invariant check: zero .error / .warning / .problems / .level / role="alert"
    expect(container.querySelector(".error")).toBeNull();
    expect(container.querySelector(".warning")).toBeNull();
    expect(container.querySelector(".problems")).toBeNull();
    expect(container.querySelector(".level")).toBeNull();
    expect(container.querySelector('[role="alert"]')).toBeNull();

    expect(screen.getByText("Foundation Slab")).toBeTruthy();
    expect(screen.getByText("Spalling risk: Caution")).toBeTruthy();
    expect(screen.getByText("L3x3x1/4")).toBeTruthy();
    expect(screen.getByText(/Hybrid Firing Handover — Kanthal A-1/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Concrete moisture (%)"), { target: { value: "5" } });
    expect(onMoisture).toHaveBeenCalledWith(5);
    fireEvent.change(screen.getByLabelText("Hybrid handover temp (°C)"), {
      target: { value: "950" },
    });
    expect(onHandover).toHaveBeenCalledWith(950);

    // Live check sheet override: reduce t_w from 0.114 m to 0.05 m -> status changes from Pass to Error
    expect(document.querySelector(".sheet-badge-pass")?.textContent).toBe("Pass");
    const input = screen.getByLabelText("Arch Horizontal Thrust t_w") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "0.05" } });
    expect(document.querySelector(".sheet-badge-error")?.textContent).toBe("Error");
    expect(screen.getByText(/Passes when t_w ≥/)).toBeTruthy();

    // Clearing input reverts cell override back to design value
    fireEvent.change(input, { target: { value: "" } });
    expect(document.querySelector(".sheet-badge-pass")?.textContent).toBe("Pass");

    // Re-apply override and use Reset to Design Values button
    fireEvent.change(input, { target: { value: "0.05" } });
    expect(document.querySelector(".sheet-badge-error")?.textContent).toBe("Error");
    fireEvent.click(screen.getByRole("button", { name: "Reset to Design Values" }));
    expect(document.querySelector(".sheet-badge-pass")?.textContent).toBe("Pass");
  });

  it("handles loading, error, empty doors, and malformed sheet expressions gracefully", () => {
    const brokenSheet: V2CheckSheet = {
      ...sampleSheet,
      id: "broken-sheet",
      title: "Broken Formula Sheet",
      cells: [
        {
          symbol: "x",
          meaning: "Broken",
          value: null,
          text: null,
          unit: "",
          label: "",
          scale: 1,
          offset: 0,
          expr: "unknown_func(1)",
          formula: null,
          source: null,
        },
      ],
      requirements: [],
    };
    const { container } = render(
      <UnitsProvider>
        <V2SheetChecksView
          sheets={[brokenSheet]}
          engineeringLoading
          engineeringError={new Error("Eng offline")}
          engineering={{
            ...sampleEngineering,
            door_headers: { ...sampleEngineering.door_headers, doors: [], notes: [] },
            hybrid: null,
            check_sheets: [],
          }}
        />
      </UnitsProvider>,
    );
    expect(screen.getByText("Loading foundation, door header & interactive check sheets…")).toBeTruthy();
    expect(screen.getByText("Extended engineering sheets unavailable: Eng offline")).toBeTruthy();
    expect(screen.getByText("No door openings defined.")).toBeTruthy();
    expect(screen.getByText(/Sheet evaluation unavailable:/)).toBeTruthy();
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });

  it("renders V2ReportView resolved benchmarks, spatial cones, choices, sensitivity, inline firing, and KilnViewer3D resolvedMesh", () => {
    const richReport: V2Report = {
      id: "fast-fire",
      name: "Olsen Fast-Fire Wood Kiln",
      mode: "reference",
      resolved: true,
      statics: {
        kind: "sprung-arch",
        stands: { cold: true, hot: true },
        all_stand: true,
        numbers: { thrust: 1200 },
        bands: {},
        units: { thrust: "N/m" },
        missing: [],
        steps: [],
      },
      heat: {
        kind: "transient",
        completed: true,
        message: "Reached cone 10",
        numbers: { volume: 0.45 },
        bands: {},
        units: { volume: "m**3" },
        missing: [],
        steps: [],
      },
      missing: [],
      units: {},
      steps: [],
      benchmarks: [
        {
          metric: "standing",
          label: "Masonry Equilibrium",
          printed_lo: 1.0,
          printed_hi: 1.0,
          unit: "stand",
          predicted: 1.0,
          status: "match",
          citation: "Olsen p. 139",
        },
        {
          metric: "firing_time",
          label: "Firing Time",
          printed_lo: 3.5,
          printed_hi: 4.0,
          unit: "h",
          predicted: 3.8,
          delta_pct: 1.3,
          status: "match",
          citation: "Olsen p. 139",
        },
        {
          metric: "fuel_input",
          label: "Fuel Input",
          printed_lo: 20.0,
          printed_hi: 25.0,
          unit: "kg",
          predicted: 21.0,
          delta_pct: -2.5,
          status: "within_band",
          citation: "Olsen p. 139",
        },
      ],
      reference_cohort: {
        cohort_label: "Downdraft Fuel Kilns",
        cohort_size: 24,
        envelope_status: "near_envelope",
        summary: "Inside core cohort volume and wall thickness ranges; long chimney.",
        metrics: [
          {
            metric: "chamber_volume_m3",
            label: "Chamber Volume",
            unit: "m³",
            user_value: 0.73,
            cohort_min: 0.2,
            cohort_p10: 0.8,
            cohort_median: 2.5,
            cohort_p90: 70.0,
            cohort_max: 400.0,
            delta_vs_median_pct: -70.8,
            regime: "interpolated",
            guidance: "Within core built range",
            sample_size: 24,
            reference_ids: ["fast-fire"],
          },
          {
            metric: "wall_thickness_m",
            label: "Wall Thickness",
            unit: "m",
            user_value: 0.23,
            cohort_min: 0.11,
            cohort_p10: 0.15,
            cohort_median: 0.23,
            cohort_p90: 0.26,
            cohort_max: 0.34,
            delta_vs_median_pct: -1.0,
            regime: "near_envelope",
            guidance: "Near edge of cohort walls",
            sample_size: 24,
            reference_ids: ["fast-fire"],
          },
          {
            metric: "chimney_height_m",
            label: "Chimney Height",
            unit: "m",
            user_value: 5.2,
            cohort_min: 2.4,
            cohort_p10: 2.8,
            cohort_median: 3.4,
            cohort_p90: 4.2,
            cohort_max: 4.8,
            delta_vs_median_pct: 52.9,
            regime: "extrapolated_high",
            guidance: "Above max reference stack height",
            sample_size: 24,
            reference_ids: ["fast-fire"],
          },
          {
            metric: "aspect_ratio",
            label: "Aspect Ratio",
            unit: "ratio",
            user_value: 1.0,
            cohort_min: 1.0,
            cohort_p10: 1.0,
            cohort_median: 1.0,
            cohort_p90: 1.0,
            cohort_max: 1.0,
            delta_vs_median_pct: null,
            regime: "extrapolated_low",
            guidance: "Flat cohort baseline",
            sample_size: 24,
            reference_ids: ["fast-fire"],
          },
        ],
        neighbors: [
          {
            kiln_id: "fast-fire",
            name: "Olsen Fast-Fire",
            citation: "Olsen Fig 11.4",
            similarity_score: 0.94,
            volume_m3: 0.45,
            target_cone: "10",
            printed_firing_hours: [3.5, 4.0],
            shared_traits: ["downdraft", "sprung arch", "reduction", "brick"],
            fuel_kind: "wood",
            draft_kind: "down",
            roof_form: "vault",
            rated_input_kw: 85,
            power_density_kw_m3: 189,
          },
        ],
      },
      spatial_cones: {
        probes: { front_bottom: 9.8, center: 10.0, back_crown: 9.5 },
        cone_min: 9.5,
        cone_max: 10.0,
        delta_cone: 0.5,
        hot_spot: "center",
        cold_spot: "back_crown",
        draft_regime: "downdraft",
        elements: 36,
        dofs: 145,
        grid_x: [0, 0.5],
        grid_z: [0, 0.5],
        temp_field_k: [[1500, 1520]],
      },
      choices: [
        {
          path: "fuels.wood.heating_value",
          value: 18.8,
          unit: "MJ/kg",
          basis: "Dry seasoned wood HHV",
          source: "Wood handbook",
        },
      ],
      sensitivity: [
        {
          path: "heat_loss_band",
          label: "Wall heat loss",
          low_value: 3.2,
          high_value: 4.1,
          mu_star: 0.9,
          unit: "h",
        },
      ],
      firing_summary: {
        completed: true,
        message: "Reached cone 10",
        duration_s: 13680,
        peak_gas_k: 1580,
        peak_setting_k: 1545,
        energy_j: { fuel_input: 5e8 },
        events: {},
        gas_names: ["chamber"],
        step_count: 100,
      },
      firing_series: [
        { time_s: 0, t_gas_k: 293, t_setting_k: 293, fuel_rate_kg_s: 0.01, air_share: 1.0, lam: 1.2 },
        { time_s: 13680, t_gas_k: 1580, t_setting_k: 1545, fuel_rate_kg_s: 0.015, air_share: 1.0, lam: 1.1 },
      ],
    };

    const { container } = render(
      <UnitsProvider>
        <V2ReportView report={richReport} />
      </UnitsProvider>,
    );
    expect(screen.getByText("Reference Match Scorecard")).toBeTruthy();
    expect(screen.getByText("+1.3%")).toBeTruthy();
    expect(screen.getByText("-2.5%")).toBeTruthy();
    expect(screen.getByText("Reference Cohort Benchmark (Interpolation / Extrapolation)")).toBeTruthy();
    expect(screen.getByText(/24 built kilns/)).toBeTruthy();
    expect(screen.getByText("Nearest Built Reference Precedents")).toBeTruthy();
    expect(screen.getByText("Olsen Fast-Fire")).toBeTruthy();
    expect(container.querySelector(".error")).toBeNull();
    expect(container.querySelector(".warning")).toBeNull();
    expect(container.querySelector(".problems")).toBeNull();
    expect(container.querySelector(".level")).toBeNull();
    expect(screen.getByText("Spatial Cone Uniformity (2.5D Oseen)")).toBeTruthy();
    expect(screen.getByText("Transient Firing Curve")).toBeTruthy();
    expect(screen.getByText("Explicit Resolved Choices")).toBeTruthy();
    expect(screen.getByText("Choice Sensitivity (Morris Screening)")).toBeTruthy();
    expect(container.querySelector('[role="alert"]')).toBeNull();

    // Verify Imperial unit conversion updates Scorecard, Cohort Benchmark, and Neighbor pills
    cleanup();
    localStorage.setItem("kilndesigner.units", "imperial");
    render(
      <UnitsProvider>
        <V2ReportView report={richReport} />
      </UnitsProvider>,
    );
    expect(screen.getByText("15.89 ft³")).toBeTruthy();
    localStorage.clear();

    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const meshResp: V2ResolvedMeshResponse = {
      id: "skutt-km-1227-3",
      name: "Skutt KM-1227-3",
      units: "m",
      part_count: 1,
      bounds: { min: [0, 0, 0], max: [0.5, 0.5, 0.5] },
      parts: [
        {
          name: "brick-1",
          kind: "wall_brick",
          material: "ifb-k23",
          positions: [0, 0, 0, 0.2, 0, 0, 0.2, 0.1, 0],
          indices: [0, 1, 2],
        },
      ],
    };
    const { rerender } = render(<KilnViewer3D resolvedMesh={meshResp} />);
    expect(screen.getByRole("img", { name: "3D kiln view (Skutt KM-1227-3)" })).toBeTruthy();

    // Rich resolved CAD mesh with arch, door, and plug exercises inspection controls
    const inspectMesh: V2ResolvedMeshResponse = {
      id: "inspect-kiln",
      name: "Inspect Kiln",
      units: "m",
      part_count: 4,
      bounds: { min: [-0.5, 0, 0], max: [0.5, 1.2, 1.0] },
      parts: [
        { name: "left wall", kind: "wall", material: "ifb-k23", positions: [-0.5, 0, 0, -0.3, 0, 0, -0.3, 1.0, 0.8], indices: [0, 1, 2] },
        { name: "arch 1", kind: "arch", material: "firebrick", positions: [-0.5, 0, 0.8, 0.5, 0, 0.8, 0, 1.0, 1.0], indices: [0, 1, 2] },
        { name: "front door", kind: "door", material: "ifb-k23", positions: [-0.3, 0, 0, 0.3, 0, 0, 0, 0, 0.7], indices: [0, 1, 2] },
        { name: "spy plug", kind: "plug", material: "ifb-k23", positions: [0.3, 0.5, 0.4, 0.5, 0.5, 0.4, 0.4, 0.6, 0.5], indices: [0, 1, 2] },
      ],
    };
    rerender(<KilnViewer3D resolvedMesh={inspectMesh} />);
    fireEvent.click(screen.getByRole("button", { name: "Open doors & plugs" }));
    expect(screen.getByRole("button", { name: "Close doors & plugs" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Take roof off" }));
    expect(screen.getByRole("button", { name: "Put roof on" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cut lengthwise" }));
    fireEvent.click(screen.getByRole("button", { name: "Flip half" }));
    fireEvent.click(screen.getByRole("button", { name: "Cut crosswise" }));
    fireEvent.click(screen.getByRole("button", { name: "Whole" }));
    fireEvent.click(screen.getByRole("button", { name: "Reset camera" }));
    expect(screen.getByRole("button", { name: "Take roof off" })).toBeTruthy();

    rerender(<KilnViewer3D />);
    expect(screen.getByText("No 3D chamber or roof geometry available to render.")).toBeTruthy();

    // Steelwork & burner plumbing layer toggles default on and reset with Reset camera
    const ironPlumbingMesh: V2ResolvedMeshResponse = {
      id: "iron-plumbing-kiln",
      name: "Iron & Plumbing Kiln",
      units: "m",
      part_count: 5,
      bounds: { min: [-0.6, -0.2, 0], max: [0.6, 1.4, 1.2] },
      parts: [
        { name: "left wall", kind: "wall", material: "ifb-k23", positions: [-0.5, 0, 0, -0.3, 0, 0, -0.3, 1.0, 0.8], indices: [0, 1, 2] },
        { name: "corner post", kind: "steel", material: "a36-steel", positions: [-0.55, 0, 0, -0.5, 0, 0, -0.5, 0.1, 1.0], indices: [0, 1, 2] },
        { name: "door gasket", kind: "gasket", material: "ceramic-fiber", positions: [-0.3, -0.02, 0, 0.3, -0.02, 0, 0, -0.02, 0.7], indices: [0, 1, 2] },
        { name: "gas manifold", kind: "plumbing", material: "sch40-black-iron", positions: [-0.4, -0.15, 0.2, 0.4, -0.15, 0.2, 0, -0.15, 0.25], indices: [0, 1, 2] },
        { name: "dayton blower", kind: "blower", material: "cast-aluminum", positions: [0.4, -0.2, 0.15, 0.6, -0.2, 0.15, 0.5, -0.1, 0.35], indices: [0, 1, 2] },
      ],
    };
    rerender(<KilnViewer3D resolvedMesh={ironPlumbingMesh} />);
    const steelBox = screen.getByLabelText("Show steel") as HTMLInputElement;
    const plumbingBox = screen.getByLabelText("Show plumbing") as HTMLInputElement;
    expect(steelBox.checked).toBe(true);
    expect(plumbingBox.checked).toBe(true);
    fireEvent.click(steelBox);
    fireEvent.click(plumbingBox);
    expect(steelBox.checked).toBe(false);
    expect(plumbingBox.checked).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Reset camera" }));
    expect(steelBox.checked).toBe(true);
    expect(plumbingBox.checked).toBe(true);
  });

  it("synthesizes schema-2 and schema-3 brick-by-brick CAD models in KilnSynthesizer", async () => {
    const { KilnSynthesizer } = await import("./KilnSynthesizer");
    const onComplete = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);

    const resolvedSynthPayload = {
      name: "Studio Brick Kiln",
      kind: "crossdraft",
      yaml_text: "schema: 3\nkind: crossdraft\nname: Studio Brick Kiln\n",
      part_count: 142,
      total_volume_m3: 1.45,
      counts_by_kind: { wall: 96, arch: 46 },
      volumes_by_kind_m3: { wall: 0.95, arch: 0.5 },
      values: [{ path: "chamber.width", value: "27 in", source: "synth-brief" }],
      report: { checks: [] },
      report_markdown: "# Report\nAll checks pass.",
      mesh: {
        id: "synthesized",
        name: "Studio Brick Kiln",
        units: "m",
        part_count: 1,
        bounds: { min: [0, 0, 0], max: [1, 1, 1] },
        parts: [
          {
            name: "wall c1 b1",
            kind: "wall",
            material: "ifb-jm26",
            positions: [0, 0, 0, 0.2, 0, 0, 0.2, 0.1, 0],
            indices: [0, 1, 2],
          },
        ],
      },
      sheet_svg: '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
      precedents: [],
      design_rationale: [
        { parameter: "kernel", value: "crossdraft (schema: 3)", reason: "Matched brief" },
      ],
    };

    server.routes.set("POST /api/v2/synthesize", () =>
      json({
        name: "Synthesized Studio Kiln",
        yaml_text: "schema: 2\nname: Synthesized Studio Kiln\n",
        report: fullReport,
        precedents: [
          {
            kiln_id: "bowen-mountain",
            name: "Bowen Mountain",
            similarity_score: 0.92,
            shared_traits: ["crossdraft"],
            volume_m3: 0.8,
            fuel_kind: "propane",
            draft_kind: "crossdraft",
            citation: "Olsen p.126",
          },
        ],
        design_rationale: [
          { parameter: "chamber", value: "30 in", reason: "55% ware stack" },
        ],
      }),
    );
    server.routes.set("POST /api/v2/synthesize/resolved", () => json(resolvedSynthPayload));

    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:schema3");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <UnitsProvider>
          <KilnSynthesizer onComplete={onComplete} />
        </UnitsProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Synthesize Kiln" }));
    expect(await screen.findByText("Nearest Published Reference Precedents")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Load into editor" }));
    expect(onComplete).toHaveBeenCalledWith(
      "schema: 2\nname: Synthesized Studio Kiln\n",
      "Synthesized Studio Kiln",
    );

    fireEvent.click(screen.getByRole("button", { name: "Build Brick-by-Brick CAD (schema: 3)" }));
    expect(await screen.findByRole("heading", { name: "Brick-by-Brick CAD (schema: 3)" })).toBeTruthy();
    expect(screen.getByText("142 parts")).toBeTruthy();
    expect(screen.getByRole("img", { name: "3D kiln view (Studio Brick Kiln)" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Orthographic sheet for Studio Brick Kiln" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Download schema: 3 YAML" }));
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:schema3");

    // Error state on schema-3 synthesis failure
    server.routes.set("POST /api/v2/synthesize/resolved", () =>
      json({ detail: "CAD synthesis failed" }, 422),
    );
    fireEvent.click(screen.getByRole("button", { name: "Build Brick-by-Brick CAD (schema: 3)" }));
    expect((await screen.findByRole("alert")).textContent).toBe("CAD synthesis failed");
  });

  it("supports inline in/ft/m switching, castable mixes, and dry-out / Priced Qty rendering", async () => {
    localStorage.removeItem("kilndesigner.units");
    localStorage.removeItem("kilndesigner.lengthUnit");

    // 1. KilnWizard inline in / ft / m switching preserves SI values cleanly
    const onWizardComplete = vi.fn();
    render(
      <UnitsProvider>
        <KilnWizard onComplete={onWizardComplete} />
      </UnitsProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Next: Dimensions & Lining" }));
    fireEvent.click(screen.getByRole("button", { name: "in" }));
    expect(screen.getByLabelText("Interior length (in)")).toBeTruthy();
    expect(screen.getAllByLabelText("Thickness (in)").length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("Interior length (in)"), { target: { value: "36" } });
    fireEvent.blur(screen.getByLabelText("Interior length (in)"));
    fireEvent.click(screen.getByRole("button", { name: "ft" }));
    expect((screen.getByLabelText("Interior length (ft)") as HTMLInputElement).value).toBe("3");
    expect(screen.getAllByLabelText("Thickness (in)").length).toBeGreaterThan(0);
    cleanup();

    // 2. KilnFormEditor layer castable mix mode & LibraryDrawer Castable Mixes tab
    const libraryWithMixes: Library = {
      materials: [],
      ingredients: [{ id: "mulcoa-70", name: "Mulcoa 70", role: "aggregate", needs_density: false }],
      alloys: [],
      burners: [],
      cones: [],
      cone_rates: {},
      studio_recipes: [
        {
          id: "diy-foamed-dextrin-hot-face",
          name: "DIY Foamed Hot Face",
          parts: [{ ingredient: "mulcoa-70", mass_kg: 11.79 }],
          water_kg: 5.44,
          foam_pct: 55,
          source: "notes",
        },
      ],
    };
    const inserted: string[] = [];
    render(<LibraryDrawer library={libraryWithMixes} onInsert={(s) => inserted.push(s)} />);
    fireEvent.click(screen.getByRole("tab", { name: "Castable Mixes" }));
    fireEvent.click(screen.getByRole("button", { name: "Insert Mix" }));
    expect(inserted[0]).toContain("mixes:");
    expect(inserted[0]).toContain("diy-foamed-dextrin-hot-face:");
    cleanup();

    // 3. V2BomView dry-out schedule & Priced Qty column
    localStorage.setItem("kilndesigner.units", "imperial");
    render(
      <UnitsProvider>
        <V2BomView
          bom={{
            id: "diy",
            name: "DIY Test",
            items: [
              {
                part: "chamber.wall",
                role: "face",
                material: "ifb-k23",
                material_kind: "insulating_firebrick",
                area_m2: 1.0,
                thickness_m: 0.1143,
                volume_m3: 0.1143,
                net_bricks: 68,
                bricks_with_waste: 75,
                courses: 10,
                fibre_rolls: null,
                mass_kg: 58,
              },
            ],
            totals_by_material: [],
            castables: [
              {
                part: "chamber.wall",
                material: "DIY Hot Face",
                mix_name: "diy-hot-face",
                volume_m3: 0.05,
                dry_mass_kg: 40,
                bags_25kg: 2,
                water_liters_lo: 8,
                water_liters_hi: 8,
                ingredients: ["mulcoa-70"],
                dryout_schedule: {
                  thickness_m: 0.0508,
                  ramp_c_per_hr: 27.78,
                  steam_hold_c: 121.1,
                  steam_hold_hours: 2.0,
                  dehydration_hold_c: 260.0,
                  dehydration_hold_hours: 2.0,
                  high_temp_hold_c: 537.8,
                  high_temp_hold_hours: 2.0,
                  burnout_hold_c: 400.0,
                  burnout_hold_hours: 2.0,
                  total_hours_to_600c: 28.9,
                },
              },
            ],
            total_bricks: 68,
            total_bricks_with_waste: 75,
            total_mass_kg: 58,
            total_volume_m3: 0.1143,
            steps: [],
            missing: [],
          }}
          source="schema: 2\n"
        />
      </UnitsProvider>,
    );
    expect(screen.getByText("Priced Qty")).toBeTruthy();
    expect(screen.getByText("75 brick")).toBeTruthy();
    expect(screen.getByText(/First-fire dry-out \(HWI UR-14\):/)).toBeTruthy();
    expect(screen.getByText(/°F\/hr/)).toBeTruthy();
  });

  it("converts YAML lengths cleanly in QuickEditBar and handles UnitNumberInput focus/blur edge cases", async () => {
    const { convertYamlLengths } = await import("../yamlQuickEdit");
    const { UnitNumberInput } = await import("./UnitNumberInput");

    const metricYaml = [
      "# comment width: 1 m",
      "width: 0.9144 m # interior width",
      "thickness: {value: 0.1143 m}",
      "height: 120 cm",
    ].join("\n");
    const inInches = convertYamlLengths(metricYaml, "in");
    expect(inInches).toContain("# comment width: 1 m");
    expect(inInches).toContain("width: 36 in # interior width");
    expect(inInches).toContain("thickness: {value: 4.5 in}");
    expect(inInches).toContain("height: 47.24 in");

    const inFeet = convertYamlLengths(metricYaml, "ft");
    expect(inFeet).toContain("width: 3 ft");
    expect(inFeet).toContain("thickness: {value: 4.5 in}");

    const backToMeters = convertYamlLengths(inInches, "m");
    expect(backToMeters).toContain("width: 0.9144 m");
    expect(backToMeters).toContain("thickness: {value: 0.1143 m}");

    // QuickEditBar Convert lengths button uses active lengthUnit
    let updated = "schema: 2\nname: Test\nwidth: 0.9144 m\n";
    localStorage.setItem("kilndesigner.units", "imperial");
    localStorage.setItem("kilndesigner.lengthUnit", "in");
    render(
      <UnitsProvider>
        <QuickEditBar source={updated} onChange={(next) => { updated = next; }} />
      </UnitsProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Convert YAML lengths to in" }));
    expect(updated).toContain("width: 36 in");
    cleanup();

    // UnitNumberInput edge cases: empty with allowNull=true vs allowNull=false
    const onNullable = vi.fn();
    const onRequired = vi.fn();
    render(
      <>
        <UnitNumberInput
          ariaLabel="Optional len"
          valueSI={1.0}
          onChangeSI={onNullable}
          toDisplay={(v) => v}
          fromDisplay={(v) => v}
          allowNull
        />
        <UnitNumberInput
          ariaLabel="Required len"
          valueSI={2.0}
          onChangeSI={onRequired}
          toDisplay={(v) => v}
          fromDisplay={(v) => v}
          allowNull={false}
        />
      </>,
    );
    const optInput = screen.getByLabelText("Optional len");
    fireEvent.focus(optInput);
    fireEvent.change(optInput, { target: { value: "" } });
    fireEvent.blur(optInput);
    expect(onNullable).toHaveBeenCalledWith(null);

    const reqInput = screen.getByLabelText("Required len");
    fireEvent.focus(reqInput);
    fireEvent.change(reqInput, { target: { value: "" } });
    fireEvent.blur(reqInput);
    expect(onRequired).not.toHaveBeenCalled();

    fireEvent.focus(reqInput);
    fireEvent.change(reqInput, { target: { value: "3.5" } });
    fireEvent.blur(reqInput);
    expect(onRequired).toHaveBeenLastCalledWith(3.5);
  });
});
