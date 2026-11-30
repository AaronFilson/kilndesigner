import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { EditorView } from "@uiw/react-codemirror";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { V2Report } from "../api";
import type { KilnDocument, Layout } from "../design";
import { V2ReportView } from "./V2ReportView";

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
    if (request.method === "POST") sent[route] = await request.clone().json();
    const answer = routes.get(route);
    return answer ? answer(request) : new Response(null, { status: 404, statusText: "Not Found" });
  });
  vi.stubGlobal("Request", PageRequest);
  vi.stubGlobal("fetch", fetch);
  return { routes, log, sent };
});

vi.mock("./KilnViewer", () => ({
  KilnViewer: (_props: { layout?: Layout; draft?: KilnDocument | null }) => <div>Stub viewer</div>,
}));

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
    expect(rowValue("Volume")).toBe("0.5663 m**3");
    expect(rowValue("Rated fuel flow")).toBe("5.000e-4 kg/s");
    expect(rowValue("Target temperature")).toBe("1573.15 K");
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
    expect(screen.getByText("None.")).toBeTruthy();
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
});

describe("V2Explorer and navigation", () => {
  it("navigates to /v2 from the top bar and lists reference kilns", async () => {
    server.routes.set("GET /api/designs", () => json([]));
    server.routes.set("GET /api/v2/examples", () =>
      json([
        { id: "fast-fire", name: "Olsen fast-fire wood kiln" },
        { id: "olsen-kit-24", name: "Olsen 24 kit" },
      ]),
    );
    await app("/");
    fireEvent.click(screen.getByRole("link", { name: "Engine v2" }));
    expect(await screen.findByRole("heading", { name: "Engine v2" })).toBeTruthy();
    expect(await screen.findByText("Olsen fast-fire wood kiln")).toBeTruthy();
    expect(screen.getByText("fast-fire")).toBeTruthy();
    expect(screen.getByText("Olsen 24 kit")).toBeTruthy();
  });

  it("shows empty and error states for reference kilns", async () => {
    server.routes.set("GET /api/v2/examples", () => json([]));
    await app("/v2");
    expect(await screen.findByText("No reference kilns available.")).toBeTruthy();

    server.routes.set("GET /api/v2/examples", () => json({ detail: "Examples unavailable" }, 503));
    await app("/v2");
    expect(await screen.findByText("Examples unavailable")).toBeTruthy();
  });

  it("checks design2 YAML and displays summary and 422 Problems", async () => {
    server.routes.set("GET /api/v2/examples", () => json([]));
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        chambers: ["chamber"],
        roofs: ["arch"],
        fuels: ["wood"],
        missing: [{ path: "heat.draft.flue_height", reason: "not given" }],
      }),
    );

    await app("/v2");
    const view = yamlEditor();
    const yamlText = "schema: 2\nname: Fast fire\nmode: user\n";
    act(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: yamlText } }));

    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("heading", { name: "Check summary" })).toBeTruthy();
    expect(server.sent["POST /api/v2/check"]).toEqual({ source: yamlText });
    expect(rowValue("ID")).toBe("fast-fire");
    expect(rowValue("Chambers")).toBe("chamber");
    expect(rowValue("Roofs")).toBe("arch");
    expect(rowValue("Fuels")).toBe("wood");
    expect(screen.getByText(/not given/)).toBeTruthy();

    // Check with empty lists and no missing fields
    server.routes.set("POST /api/v2/check", () =>
      json({ id: "minimal", name: "Minimal", chambers: [], roofs: [], fuels: [], missing: [] }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(rowValue("ID")).toBe("minimal"));
    expect(rowValue("Chambers")).toBe("None");
    expect(rowValue("Roofs")).toBe("None");
    expect(rowValue("Fuels")).toBe("None");
    expect(screen.getByText("None.")).toBeTruthy();

    // 422 validation error renders Problems
    server.routes.set("POST /api/v2/check", () =>
      json({ detail: [{ loc: ["parts", "chamber"], msg: "Field required" }] }, 422),
    );
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect((await screen.findByRole("alert")).textContent).toBe("parts.chamber Field required");
    expect(screen.queryByRole("heading", { name: "Check summary" })).toBeNull();

    // Non-422 server error
    server.routes.set("POST /api/v2/check", () => json({ detail: "Check crashed" }, 500));
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Check crashed");

    // Non-Error rejection
    server.routes.set("POST /api/v2/check", () => Promise.reject("Network down"));
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Network down");
  });

  it("analyzes design2 YAML with Engine v2 and renders V2ReportView or errors", async () => {
    server.routes.set("GET /api/v2/examples", () => json([]));
    server.routes.set("POST /api/v2/design", () => json(fullReport));

    await app("/v2");
    const view = yamlEditor();
    const yamlText = "schema: 2\nname: Olsen fast-fire wood kiln\nmode: reference\n";
    act(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: yamlText } }));

    fireEvent.click(screen.getByRole("button", { name: "Analyze with Engine v2" }));
    expect(await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln" })).toBeTruthy();
    expect(server.sent["POST /api/v2/design"]).toEqual({ source: yamlText });
    expect(rowValue("Cold state")).toBe("stands");
    expect(rowValue("Volume")).toBe("0.5663 m**3");

    // 422 error on Analyze
    server.routes.set("POST /api/v2/design", () =>
      json({ detail: [{ loc: ["schema"], msg: "must be 2" }] }, 422),
    );
    fireEvent.click(screen.getByRole("button", { name: "Analyze with Engine v2" }));
    expect((await screen.findByRole("alert")).textContent).toBe("schema must be 2");
  });

  it("loads a reference kiln into the editor, clears stale results, and handles load errors", async () => {
    const fastYaml = "schema: 2\nname: Olsen fast-fire wood kiln\nmode: reference\n";
    let resolveExample!: (res: Response) => void;
    server.routes.set("GET /api/v2/examples", () =>
      json([
        { id: "fast-fire", name: "Olsen fast-fire wood kiln" },
        { id: "broken-kiln", name: "Broken kiln" },
      ]),
    );
    server.routes.set(
      "GET /api/v2/examples/fast-fire",
      () =>
        new Promise<Response>((resolve) => {
          resolveExample = resolve;
        }),
    );
    server.routes.set("GET /api/v2/examples/broken-kiln", () =>
      json({ detail: "no such reference kiln" }, 404),
    );
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "starter",
        name: "Starter",
        chambers: [],
        roofs: [],
        fuels: [],
        missing: [],
      }),
    );
    server.routes.set("POST /api/v2/design", () => json(fullReport));

    await app("/v2");
    await screen.findByRole("button", { name: "Olsen fast-fire wood kiln" });

    // Produce stale check + report results before clicking an example
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("heading", { name: "Check summary" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Analyze with Engine v2" }));
    expect(await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln" })).toBeTruthy();

    // Click reference kiln: clears stale check/report, shows Loading… while pending
    const fastBtn = screen.getByRole("button", { name: "Olsen fast-fire wood kiln" });
    fireEvent.click(fastBtn);
    expect(await screen.findByText("Loading…")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Check summary" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Olsen fast-fire wood kiln" })).toBeNull();
    expect((fastBtn as HTMLButtonElement).disabled).toBe(true);

    await act(async () => {
      resolveExample(
        json({ id: "fast-fire", name: "Olsen fast-fire wood kiln", source: fastYaml }),
      );
    });
    await waitFor(() => expect(yamlEditor().state.doc.toString()).toBe(fastYaml));
    expect(screen.queryByText("Loading…")).toBeNull();

    // Error when loading another reference kiln
    fireEvent.click(screen.getByRole("button", { name: "Broken kiln" }));
    expect((await screen.findByRole("alert")).textContent).toBe("no such reference kiln");
  });
});

describe("api.ts v2 helpers", () => {
  it("calls fetchV2Example, checkV2Design, and useV2Design with payloads and surfaces ApiError", async () => {
    vi.resetModules();
    const { ApiError, checkV2Design, fetchV2Example, useV2Design } = await import("../api");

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
