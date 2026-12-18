import type { Build, Design, Library, V2CatalogEntry } from "@kilndesigner/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { EditorView } from "@uiw/react-codemirror";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { V2Report, V2ResolvedCadResponse } from "../api";
import type { V2GeometryPreview } from "../geometryTypes";
import { UnitsProvider } from "../units";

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

const noRect = {
  x: 0,
  y: 0,
  width: 0,
  height: 0,
  top: 0,
  right: 0,
  bottom: 0,
  left: 0,
  toJSON: () => ({}),
};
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
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <UnitsProvider>
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </UnitsProvider>,
  );
  await screen.findByRole("main");
}

function yaml(): EditorView {
  const view = EditorView.findFromDOM(document.querySelector<HTMLElement>(".cm-editor")!);
  if (!view) throw new Error("no YAML editor");
  return view;
}

const when = (day: number) => `2026-10-0${day}T12:00:00Z`;

function designAt(number: number, name = "Test kiln", id = "d1"): Design {
  return {
    id,
    name,
    created_at: when(1),
    updated_at: when(number),
    versions: Array.from({ length: number }, (_, i) => ({
      number: i + 1,
      build_key: `b${i + 1}`,
      created_at: when(i + 1),
    })),
    latest: {
      number,
      build_key: `b${number}`,
      created_at: when(number),
      schema_version: 2,
      document: { schema: 2, name, mode: "user" },
      source: `schema: 2\nname: ${name}\nmode: user\nfiring:\n  target: cone 10\n`,
    },
  };
}

const build = (key: string, over: Partial<Build> = {}): Build => ({
  key,
  status: "done",
  files: [],
  notes: [],
  error: null,
  created_at: when(2),
  finished_at: when(2),
  ...over,
});

const v2Report: V2Report = {
  id: "test-kiln",
  name: "Test kiln",
  mode: "user",
  statics: {
    kind: "arch",
    stands: { cold: true, hot: true },
    all_stand: true,
    numbers: {},
    bands: {},
    units: {},
    missing: [],
    steps: [],
  },
  heat: null,
  missing: [],
  units: {},
  steps: [],
};

const sampleGeometry: V2GeometryPreview = {
  id: "test-kiln",
  name: "Test kiln",
  units: "m",
  plan_bounds: null,
  section_bounds: null,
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
  roofs: [],
  fireboxes: [],
  bag_walls: [],
  chimneys: [],
  dimensions: [{ label: "Width", value_m: 0.9, view: "plan" }],
  missing: [],
};

const sampleResolvedCad: V2ResolvedCadResponse = {
  name: "Test kiln",
  kind: "box-gas",
  yaml_text: "schema: 3\nkind: box-gas\nname: Test kiln\n",
  part_count: 2,
  total_volume_m3: 0.25,
  counts_by_kind: { wall: 1, steel: 1 },
  volumes_by_kind_m3: { wall: 0.2, steel: 0.05 },
  mesh: {
    id: "test-kiln",
    name: "Test kiln",
    units: "m",
    part_count: 2,
    bounds: { min: [-0.5, 0, 0], max: [0.5, 1.0, 1.0] },
    parts: [
      {
        name: "left-wall-1",
        kind: "wall",
        material: "ifb-k23",
        positions: [-0.5, 0, 0, -0.3, 0, 0, -0.3, 1.0, 0.8],
        indices: [0, 1, 2],
      },
      {
        name: "buckstay-1",
        kind: "steel",
        material: "a36-steel",
        positions: [-0.6, 0, 0, -0.5, 0, 0, -0.55, 0.1, 1.0],
        indices: [0, 1, 2],
      },
    ],
  },
  sheet_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect width="100" height="50"/></svg>',
  bom: {
    id: "test-kiln",
    name: "Test kiln",
    kind: "box-gas",
    rows: [],
    totals: {
      masonry_parts: 120,
      steel_parts: 12,
      plumbing_parts: 4,
      estimated_mass_kg: 1240,
      part_count: 136,
      total_volume_m3: 0.7,
    },
  },
  report_markdown: "# Test kiln CAD report",
  snapping_notes: [
    {
      parameter: "cad_kernel",
      value: "box-gas",
      reason: "Matched sprung arch downdraft kernel.",
    },
  ],
};

const sampleLibrary: Library = {
  materials: [
    {
      id: "ifb-k23",
      name: "K23 IFB",
      kind: "insulating-brick",
      max_service: "1260 °C",
      density: "480 kg/m³",
    },
  ],
  ingredients: [],
  alloys: [],
  burners: [],
  cones: ["6", "10"],
  cone_rates: { "10": [1285, 1305] },
};

const catalogEntries: V2CatalogEntry[] = [
  {
    id: "template-wood-fast-fire",
    name: "Wood fast-fire downdraft (template)",
    category: "template",
    fuels: ["wood"],
    roof_forms: ["arch"],
    chamber_count: 1,
    target_cone: "cone 10",
  },
  {
    id: "template-electric-box",
    name: "Electric box kiln (template)",
    category: "template",
    fuels: [],
    roof_forms: ["flat"],
    chamber_count: 2,
    target_cone: null,
  },
  {
    id: "fast-fire",
    name: "Olsen fast-fire wood kiln",
    category: "reference",
    fuels: ["wood"],
    roof_forms: ["arch"],
    chamber_count: 1,
    target_cone: "cone 10",
  },
  {
    id: "studio-gas",
    name: "Studio gas sprung arch",
    category: "user",
    fuels: ["gas"],
    roof_forms: ["arch"],
    chamber_count: 1,
    target_cone: "cone 10",
  },
];

function stubDesignD1() {
  server.routes.set("GET /api/designs/d1", () => json(designAt(2)));
  server.routes.set("GET /api/builds/b2", () => json(build("b2", { files: ["v2-report.json"] })));
  server.routes.set("GET /api/builds/b2/v2-report", () => json(v2Report));
  server.routes.set("GET /api/simulations/b2", () => new Response(null, { status: 404 }));
  server.routes.set("GET /api/library", () => json(sampleLibrary));
  server.routes.set("POST /api/v2/geometry", () => json(sampleGeometry));
  server.routes.set("POST /api/v2/resolved-cad", () => json(sampleResolvedCad));
}

describe("DesignList workbench", () => {
  it("filters designs by search, links to compare, and shows empty/error states", async () => {
    server.routes.set("GET /api/designs", () => json({ detail: "DB offline" }, 503));
    await app("/designs");
    expect(await screen.findByText("DB offline")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/designs", () => json([]));
    await app("/designs");
    expect(await screen.findByText(/^No designs yet\./)).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Start one with the builder" }).getAttribute("href"),
    ).toBe("/designs/new");

    cleanup();
    server.routes.set("GET /api/designs", () =>
      json([
        { id: "d1", name: "Olsen Wood", created_at: when(1), updated_at: when(2) },
        { id: "d2", name: "Gas Crossdraft", created_at: when(1), updated_at: when(3) },
      ]),
    );
    await app("/designs");
    const list = await screen.findByRole("list");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(within(list).getAllByRole("link", { name: "Compare" })[0]!.getAttribute("href")).toBe(
      "/compare?left=d1",
    );

    const search = screen.getByLabelText("Filter designs");
    fireEvent.change(search, { target: { value: "gas" } });
    expect(within(screen.getByRole("list")).getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Gas Crossdraft" })).toBeTruthy();

    fireEvent.change(search, { target: { value: "nonexistent" } });
    expect(screen.getByText(/No designs match “nonexistent”\./)).toBeTruthy();
  });

  it("duplicates a design, handles duplicate error, and confirms/cancels/errors delete", async () => {
    let designs = [
      { id: "d1", name: "Test kiln", created_at: when(1), updated_at: when(2) },
      { id: "d2", name: "Second kiln", created_at: when(1), updated_at: when(3) },
    ];
    server.routes.set("GET /api/designs", () => json(designs));
    server.routes.set("GET /api/designs/d1", () => json(designAt(2)));
    server.routes.set("GET /api/library", () => json(sampleLibrary));
    server.routes.set("POST /api/v2/geometry", () => json(sampleGeometry));

    await app("/designs");
    await screen.findByRole("link", { name: "Test kiln" });

    // Cancel delete confirmation, then confirm delete failure, then confirm delete success
    const firstRow = screen.getByRole("link", { name: "Test kiln" }).closest("li")!;
    fireEvent.click(within(firstRow).getByRole("button", { name: "Delete" }));
    expect(within(firstRow).getByRole("button", { name: "Confirm delete" })).toBeTruthy();
    fireEvent.click(within(firstRow).getByRole("button", { name: "Cancel" }));
    expect(within(firstRow).queryByRole("button", { name: "Confirm delete" })).toBeNull();

    server.routes.set("DELETE /api/designs/d1", () => json({ detail: "Cannot delete" }, 409));
    fireEvent.click(within(firstRow).getByRole("button", { name: "Delete" }));
    fireEvent.click(within(firstRow).getByRole("button", { name: "Confirm delete" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Cannot delete");

    server.routes.set("DELETE /api/designs/d1", () => {
      designs = designs.filter((d) => d.id !== "d1");
      return new Response(null, { status: 204 });
    });
    fireEvent.click(within(firstRow).getByRole("button", { name: "Confirm delete" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: "Test kiln" })).toBeNull());

    // Duplicate failure
    server.routes.set("GET /api/designs/d2", () => json({ detail: "Missing source" }, 404));
    const secondRow = screen.getByRole("link", { name: "Second kiln" }).closest("li")!;
    fireEvent.click(within(secondRow).getByRole("button", { name: "Duplicate" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Missing source");

    // Duplicate success
    const copy = designAt(1, "Second kiln (copy)", "d3");
    server.routes.set("GET /api/designs/d2", () => json(designAt(1, "Second kiln", "d2")));
    server.routes.set("POST /api/designs", () => json(copy, 201));
    server.routes.set("GET /api/designs/d3", () => json(copy));
    server.routes.set("POST /api/builds/b1", () => json(build("b1", { status: "queued" }), 202));
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { status: "queued" })));

    fireEvent.click(within(secondRow).getByRole("button", { name: "Duplicate" }));
    expect(await screen.findByRole("heading", { name: "Second kiln (copy)", level: 1 })).toBeTruthy();
    expect((server.sent["POST /api/designs"] as { source: string }).source).toContain(
      "name: Second kiln (copy)",
    );
    expect(server.log).toContain("POST /api/builds/b1");
  });
});

describe("NewDesign workbench", () => {
  const woodYaml = "schema: 2\nname: Wood fast-fire downdraft (template)\nmode: user\nfiring:\n  target: cone 10\n";

  it("filters catalog by category, query, fuel, loads starter, edits via QuickEditBar & Library, checks live, previews 2D, and saves", async () => {
    stubDesignD1();
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    server.routes.set("GET /api/v2/catalog/template-wood-fast-fire", () =>
      json({ ...catalogEntries[0], source: woodYaml }),
    );
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "wood-fast-fire",
        name: "Wood fast-fire downdraft (template)",
        mode: "user",
        target_cone: "cone 10",
        chambers: ["chamber"],
        roofs: ["arch"],
        fuels: ["wood"],
        missing: [],
      }),
    );
    server.routes.set("POST /api/designs", () => json(designAt(2), 201));
    server.routes.set("POST /api/builds/b2", () => json(build("b2", { status: "queued" }), 202));
    server.routes.set("GET /api/builds/b2", () => json(build("b2", { status: "queued" })));

    await app("/designs/new");

    // The page opens on the builder, with a line saying why; the starters are one tab over
    expect(screen.getByText(/^The quickest way to a full result/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    expect(screen.getByText(/^Starters to change into your own kiln/)).toBeTruthy();
    const woodCard = await screen.findByRole("button", {
      name: /Wood fast-fire downdraft \(template\)/,
    });
    expect(woodCard).toBeTruthy();
    expect(screen.getByRole("button", { name: /Electric box kiln/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Olsen fast-fire wood kiln/ })).toBeNull();

    // Switch tabs: Reference kilns, User examples, All
    fireEvent.click(screen.getByRole("tab", { name: "Reference kilns" }));
    expect(screen.getByRole("button", { name: /Olsen fast-fire wood kiln/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "User examples" }));
    expect(screen.getByRole("button", { name: /Studio gas sprung arch/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "All" }));
    expect(screen.getByRole("button", { name: /Electric box kiln/ })).toBeTruthy();

    // Filter by fuel and search text (including roof form match and empty match)
    fireEvent.change(screen.getByLabelText("Filter by fuel"), { target: { value: "wood" } });
    expect(screen.queryByRole("button", { name: /Studio gas sprung arch/ })).toBeNull();
    fireEvent.change(screen.getByLabelText("Filter catalog"), { target: { value: "arch" } });
    expect(screen.getByRole("button", { name: /Wood fast-fire downdraft/ })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter catalog"), { target: { value: "fast-fire" } });
    expect(screen.getByRole("button", { name: /Olsen fast-fire wood kiln/ })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter catalog"), { target: { value: "zzz" } });
    expect(screen.getByText("No matching starters.")).toBeTruthy();

    // Reset filters and select template
    fireEvent.change(screen.getByLabelText("Filter catalog"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Filter by fuel"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    fireEvent.click(screen.getByRole("button", { name: /Wood fast-fire downdraft/ }));

    await waitFor(() => expect(yaml().state.doc.toString()).toBe(woodYaml));
    expect(await screen.findByText(/Valid design/)).toBeTruthy();
    expect(document.querySelector(".live-check-banner")?.textContent).toContain(
      "1 chamber · 1 roof · 1 fuel · cone 10 · nothing left open",
    );
    expect(await screen.findByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();

    // Preview Brick CAD 3D and Blueprint Sheet on NewDesign
    server.routes.set("POST /api/v2/resolved-cad", () => json(sampleResolvedCad));
    fireEvent.click(screen.getByRole("button", { name: "Brick CAD 3D" }));
    await waitFor(() => expect(document.querySelector(".viewer-3d-frame")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Blueprint Sheet" }));
    expect(await screen.findByAltText("Brick-by-brick blueprint sheet preview")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "2D Preview" }));
    expect(await screen.findByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();

    // QuickEditBar edits & LibraryDrawer insert + close
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "My custom kiln" } });
    expect(yaml().state.doc.toString()).toContain("name: My custom kiln");

    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(await screen.findByRole("complementary", { name: "Reference library" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Insert ID" }));
    expect(yaml().state.doc.toString()).toContain("material: ifb-k23");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("complementary", { name: "Reference library" })).toBeNull();

    // Save and build
    fireEvent.click(screen.getByRole("button", { name: "Save and build" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
    expect(server.log).toContain("POST /api/builds/b2");
  });

  it("handles catalog/library/geometry/check/upload/save error states", async () => {
    server.routes.set("GET /api/v2/catalog", () => json({ detail: "Catalog down" }, 500));
    server.routes.set("GET /api/library", () => json({ detail: "Library down" }, 500));
    await app("/designs/new");
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    expect(await screen.findByText("Catalog down")).toBeTruthy();

    // Upload empty file list (no-op) then upload valid file with 422 live check + geometry error + library error
    fireEvent.change(screen.getByLabelText("Open a design file…"), { target: { files: [] } });
    expect(screen.queryByRole("button", { name: "Save and build" })).toBeNull();

    server.routes.set("POST /api/v2/check", () =>
      json({ detail: [{ loc: ["parts", "chamber"], msg: "Missing chamber" }] }, 422),
    );
    server.routes.set("POST /api/v2/geometry", () => json({ detail: "Bad geometry" }, 422));
    server.routes.set("POST /api/v2/resolved-cad", () => json({ detail: "CAD error" }, 422));
    server.routes.set("POST /api/designs", () =>
      json({ detail: [{ loc: ["schema"], msg: "schema: 2 required" }] }, 422),
    );

    const file = new File(["schema: 2\nname: Broken\n"], "broken.yaml", {
      type: "application/yaml",
    });
    fireEvent.change(screen.getByLabelText("Open a design file…"), { target: { files: [file] } });
    await waitFor(() => expect(yaml().state.doc.toString()).toBe("schema: 2\nname: Broken\n"));

    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toContain("Missing chamber"),
    );
    expect(await screen.findByText(/2D preview unavailable: Bad geometry/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Brick CAD 3D" }));
    expect(await screen.findByText(/Brick-by-brick CAD unavailable: CAD error/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "2D Preview" }));

    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(await screen.findByText("Library down")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save and build" }));
    expect((await screen.findByRole("alert")).textContent).toBe("schema schema: 2 required");

    // Non-422 live check error & plural counts & empty source reset
    server.routes.set("POST /api/v2/check", () => json({ detail: "Check crashed" }, 500));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Edited\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toBe("Check crashed"),
    );

    server.routes.set("POST /api/v2/check", () => Promise.reject("Offline"));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Edited2\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toBe("Offline"),
    );

    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "two",
        name: "Two",
        mode: "user",
        target_cone: null,
        chambers: ["c1", "c2"],
        roofs: ["r1", "r2"],
        fuels: ["wood", "gas"],
        missing: [{ path: "x", reason: "y" }],
      }),
    );
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Plural\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toContain(
        "2 chambers · 2 roofs · 2 fuels · 1 value left open",
      ),
    );

    // Clearing editor clears live check banner
    act(() => yaml().dispatch({ changes: { from: 0, to: yaml().state.doc.length, insert: "  " } }));
    await waitFor(() => expect(document.querySelector(".live-check-banner")).toBeNull());

    // Catalog item fetch failure
    cleanup();
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    server.routes.set("GET /api/v2/catalog/template-wood-fast-fire", () =>
      json({ detail: "Starter not found" }, 404),
    );
    await app("/designs/new");
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    fireEvent.click(await screen.findByRole("button", { name: /Wood fast-fire downdraft/ }));
    expect((await screen.findByRole("alert")).textContent).toBe("Starter not found");
  });

  it("builds from scratch via KilnWizard and toggles between YAML and Visual Form on /designs/new", async () => {
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    server.routes.set("GET /api/library", () => json(sampleLibrary));
    server.routes.set("POST /api/v2/geometry", () => json(sampleGeometry));
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "wizard-kiln",
        name: "Wizard Kiln",
        mode: "user",
        target_cone: "10",
        chambers: ["chamber"],
        roofs: ["roof"],
        fuels: ["propane"],
        missing: [],
      }),
    );
    server.routes.set("POST /api/v2/builder/render", () =>
      json({ source: "schema: 2\nname: Wizard Kiln\nmode: user\n" }),
    );
    server.routes.set("POST /api/v2/builder/extract", () =>
      json({
        id: "wizard-kiln",
        name: "Wizard Kiln",
        preset: "sprung_arch",
        shape: "rectangle",
        mode: "user",
        units: "metric",
        notes: "",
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
        wall_layers: [],
        crown_layers: [],
        floor_layers: [],
        heating_kind: "gas",
        fuel_kind: "propane",
        burner_type: "venturi",
        burner_model: null,
        burner_count: 2,
        burner_rating_w: null,
        burner_pressure_pa: null,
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
        flue_area_m2: null,
        draft_kind: "down",
        target_cone: "10",
        target_temp_c: null,
        target_rate_c_per_hr: 60,
        firing_time_hr: null,
        atmosphere: "reduction",
        restraint_by: "steel-frame",
        shell_finish: null,
        ambient_temp_c: null,
        elevation_m: null,
      }),
    );

    await app("/designs/new");
    // The builder is where a visitor lands, and stays one click away from the other tabs
    const scratchTab = screen.getByRole("tab", { name: "Build from scratch" });
    expect(scratchTab.getAttribute("aria-selected")).toBe("true");
    expect(document.querySelector(".wizard")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    expect(document.querySelector(".wizard")).toBeNull();

    fireEvent.click(scratchTab);
    expect(document.querySelector(".wizard")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Design name"), { target: { value: "Wizard Kiln" } });
    fireEvent.click(screen.getByRole("button", { name: "Next: Dimensions & Lining" }));
    fireEvent.click(screen.getByRole("button", { name: "Next: Firing & Generate" }));
    fireEvent.click(screen.getByRole("button", { name: "Generate & Open in Editor" }));

    await waitFor(() => expect(yaml().state.doc.toString()).toContain("name: Wizard Kiln"));

    // Toggle to Visual Form and back to YAML
    fireEvent.click(screen.getByRole("tab", { name: "Visual Form" }));
    expect(await screen.findByLabelText("Kiln name")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Kiln name"), { target: { value: "Wizard Kiln v2" } });
    server.routes.set("POST /api/v2/builder/render", () =>
      json({ source: "schema: 2\nname: Wizard Kiln v2\nmode: user\n" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Apply to YAML" }));
    await waitFor(() => expect(server.sent["POST /api/v2/builder/render"]).toBeDefined());

    fireEvent.click(screen.getByRole("tab", { name: "YAML" }));
    expect(yaml().state.doc.toString()).toContain("name: Wizard Kiln v2");
  });
});

describe("DesignPage workbench", () => {
  it("downloads YAML & report JSON, shows 2D drawing, edits via QuickEditBar/Library, checks live, restores history, and duplicates/deletes", async () => {
    stubDesignD1();
    server.routes.set("GET /api/designs/d1/versions/1", () =>
      json(designAt(1, "Earlier version").latest),
    );
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "d1",
        name: "Test kiln",
        mode: "user",
        target_cone: "cone 6",
        chambers: ["chamber"],
        roofs: ["arch"],
        fuels: ["wood"],
        missing: [],
      }),
    );

    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:dl");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    await app("/designs/d1");
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
    expect(screen.getByText("Version 2")).toBeTruthy();
    expect(
      within(screen.getByRole("main")).getByRole("link", { name: "Compare" }).getAttribute("href"),
    ).toBe("/compare?left=d1");

    // Live check does NOT run on initial mount before editing
    expect(server.log).not.toContain("POST /api/v2/check");

    // Default Brick CAD 3D, summary bar, Blueprint Sheet, and Schematic 2D
    expect(await screen.findByText("120 masonry · 12 steel · 4 plumbing")).toBeTruthy();
    expect(screen.getByText("~1240 kg")).toBeTruthy();
    expect(screen.getByText("Brick-snapping & CAD bridge notes (1)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Download schema: 3 YAML" }));
    fireEvent.click(screen.getByRole("button", { name: "Download Blueprint SVG" }));
    fireEvent.click(screen.getByRole("button", { name: "Blueprint Sheet" }));
    expect(await screen.findByAltText("Engineering blueprint sheet for Test kiln")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Schematic 2D" }));
    expect(await screen.findByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 3 })).toBeTruthy();

    // Download YAML & report JSON
    fireEvent.click(screen.getByRole("button", { name: "Download YAML" }));
    fireEvent.click(screen.getByRole("button", { name: "Download report JSON" }));
    expect(createUrl).toHaveBeenCalledTimes(4);
    expect(click).toHaveBeenCalledTimes(4);
    expect(revokeUrl).toHaveBeenCalledWith("blob:dl");

    // QuickEditBar edit -> triggers unsaved changes & debounced live check
    fireEvent.change(screen.getByLabelText("Cone"), { target: { value: "6" } });
    expect(screen.getByText("Version 2 · unsaved changes")).toBeTruthy();
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toContain(
        "1 chamber · 1 roof · 1 fuel · cone 6 · nothing left open",
      ),
    );

    // Library drawer toggle, insert, close
    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(await screen.findByRole("complementary", { name: "Reference library" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Insert ID" }));
    expect(yaml().state.doc.toString()).toContain("material: ifb-k23");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("complementary", { name: "Reference library" })).toBeNull();

    // History placeholder ignored + version 1 restore
    const history = screen.getByLabelText("Load an earlier version into the editor");
    fireEvent.change(history, { target: { value: "" } });
    fireEvent.change(history, { target: { value: "1" } });
    await waitFor(() => expect(yaml().state.doc.toString()).toContain("name: Earlier version"));

    // Save v3
    server.routes.set("POST /api/designs/d1/versions", () => json(designAt(3, "Test kiln"), 201));
    server.routes.set("POST /api/builds/b3", () => json(build("b3", { status: "queued" }), 202));
    server.routes.set("GET /api/builds/b3", () => json(build("b3", { status: "queued" })));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Version 3")).toBeTruthy();
    expect(await screen.findByText("Waiting for the worker…")).toBeTruthy();

    // Duplicate from DesignPage
    const copy = designAt(1, "Test kiln (copy)", "d-copy");
    server.routes.set("POST /api/designs", () => json(copy, 201));
    server.routes.set("GET /api/designs/d-copy", () => json(copy));
    server.routes.set("POST /api/builds/b1", () => json(build("b1", { status: "queued" }), 202));
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { status: "queued" })));
    fireEvent.click(screen.getByRole("button", { name: "Duplicate" }));
    expect(await screen.findByRole("heading", { name: "Test kiln (copy)", level: 1 })).toBeTruthy();

    // Delete cancel then confirm -> navigates to /
    server.routes.set("DELETE /api/designs/d-copy", () => new Response(null, { status: 204 }));
    server.routes.set("GET /api/designs", () => json([]));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("button", { name: "Confirm delete" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    expect(await screen.findByRole("heading", { name: "Designs" })).toBeTruthy();
  });

  it("handles design errors, live check errors, restore/library/build/firing edge states", async () => {
    server.routes.set("GET /api/designs/missing", () => json({ detail: "Not found" }, 404));
    await app("/designs/missing");
    expect(await screen.findByText("Not found")).toBeTruthy();

    // Design with symbol-only name to exercise slug fallback, failed build, failed geometry, failed library
    cleanup();
    const symDesign = designAt(2, "!!!", "sym-1");
    server.routes.set("GET /api/designs/sym-1", () => json(symDesign));
    server.routes.set("GET /api/builds/b2", () =>
      json(build("b2", { status: "failed", error: "Build exploded" })),
    );
    server.routes.set("POST /api/builds/b2", () => json(build("b2", { status: "running" })));
    server.routes.set("GET /api/library", () => json({ detail: "Library unreachable" }, 500));
    server.routes.set("POST /api/v2/geometry", () => json({ detail: "Geometry error" }, 422));
    server.routes.set("POST /api/v2/resolved-cad", () => json({ detail: "CAD crashed" }, 500));
    server.routes.set("GET /api/designs/sym-1/versions/1", () =>
      json({ detail: "Version deleted" }, 404),
    );
    server.routes.set("POST /api/v2/check", () =>
      json({ detail: [{ loc: ["firing"], msg: "Invalid cone" }] }, 422),
    );

    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:sym");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    await app("/designs/sym-1");
    expect(await screen.findByRole("heading", { name: "!!!", level: 1 })).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Download report JSON" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Download YAML" }));
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(click).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:sym");

    expect(await screen.findByText(/Brick-by-brick CAD unavailable: CAD crashed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Switch to Schematic 2D" }));
    expect(await screen.findByText(/2D drawing unavailable: Geometry error/)).toBeTruthy();
    expect(await screen.findByText(/The build failed: Build exploded/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Build again" }));
    expect(await screen.findByText("Analyzing…")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(await screen.findByText("Library unreachable")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Load an earlier version into the editor"), {
      target: { value: "1" },
    });
    expect((await screen.findByRole("alert")).textContent).toBe("Version deleted");

    // 422 live check, non-422 live check, non-Error rejection, plural valid, and clear on empty
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nbad: true\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toContain("Invalid cone"),
    );

    server.routes.set("POST /api/v2/check", () => json({ detail: "Server fail" }, 500));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nbad: 2\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toBe("Server fail"),
    );

    server.routes.set("POST /api/v2/check", () => Promise.reject("Network fail"));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nbad: 3\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toBe("Network fail"),
    );

    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "p",
        name: "P",
        mode: "user",
        target_cone: null,
        chambers: ["a", "b"],
        roofs: ["r1", "r2"],
        fuels: ["f1", "f2"],
        missing: [],
      }),
    );
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Plural\n" },
      }),
    );
    await waitFor(() =>
      expect(document.querySelector(".live-check-banner")?.textContent).toContain(
        "2 chambers · 2 roofs · 2 fuels · nothing left open",
      ),
    );

    act(() => yaml().dispatch({ changes: { from: 0, to: yaml().state.doc.length, insert: " " } }));
    await waitFor(() => expect(document.querySelector(".live-check-banner")).toBeNull());

    // Build unbuilt + simulation states
    cleanup();
    server.routes.set("GET /api/designs/d1", () => json(designAt(2)));
    server.routes.set("GET /api/builds/b2", () => new Response(null, { status: 404 }));
    await app("/designs/d1");
    expect(await screen.findByRole("button", { name: "Build" })).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/builds/b2", () => json({ detail: "Build error" }, 500));
    await app("/designs/d1");
    expect(await screen.findByText("Build error")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/builds/b2", () => json(build("b2", { status: "done", files: [] })));
    server.routes.set("GET /api/simulations/b2", () =>
      json({
        key: "b2",
        status: "failed",
        summary: null,
        error: "Sim failed",
        created_at: when(2),
        finished_at: null,
      }),
    );
    server.routes.set("POST /api/simulations/b2", () =>
      json({
        key: "b2",
        status: "running",
        summary: null,
        error: null,
        created_at: when(2),
        finished_at: null,
      }),
    );
    await app("/designs/d1");
    expect(await screen.findByText("This build has no report.")).toBeTruthy();
    expect(await screen.findByText(/The simulation failed: Sim failed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Simulate again" }));
    expect(await screen.findByText("Simulating the firing…")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/builds/b2", () => json(build("b2", { files: ["v2-report.json"] })));
    server.routes.set("GET /api/builds/b2/v2-report", () => json({ detail: "No report" }, 500));
    server.routes.set("GET /api/simulations/b2", () =>
      json({
        key: "b2",
        status: "queued",
        summary: null,
        error: null,
        created_at: when(2),
        finished_at: null,
      }),
    );
    await app("/designs/d1");
    expect(await screen.findByText("No report")).toBeTruthy();
    expect(await screen.findByText("Simulation waiting for worker…")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/builds/b2/v2-report", () => json(v2Report));
    server.routes.set("GET /api/simulations/b2", () => json({ detail: "Sim error" }, 500));
    await app("/designs/d1");
    expect(await screen.findByText("Sim error")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/simulations/b2", () =>
      json({
        key: "b2",
        status: "done",
        summary: null,
        error: null,
        created_at: when(2),
        finished_at: null,
      }),
    );
    server.routes.set("GET /api/simulations/b2/v2/result", () =>
      json({ detail: "Result err" }, 500),
    );
    server.routes.set("GET /api/simulations/b2/v2/series", () => json([]));
    await app("/designs/d1");
    expect(await screen.findByText("Result err")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/simulations/b2/v2/result", () =>
      json({
        completed: true,
        message: "ok",
        duration_s: 3600,
        peak_gas_k: 1473.15,
        peak_setting_k: 1373.15,
        energy_j: {},
        events: {},
        gas_names: ["chamber"],
        step_count: 1,
      }),
    );
    server.routes.set("GET /api/simulations/b2/v2/series", () =>
      json({ detail: "Series err" }, 500),
    );
    await app("/designs/d1");
    expect(await screen.findByText("Series err")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/simulations/b2/v2/series", () =>
      json([
        {
          time_s: 0,
          t_gas_k: 300,
          t_setting_k: 300,
          fuel_rate_kg_s: 0.001,
          air_share: 0.5,
          lam: 1.2,
        },
        {
          time_s: 3600,
          t_gas_k: 1473.15,
          t_setting_k: 1373.15,
          fuel_rate_kg_s: 0.002,
          air_share: 0.6,
          lam: 1.1,
        },
      ]),
    );
    await app("/designs/d1");
    expect(await screen.findByRole("heading", { name: "Simulated firing" })).toBeTruthy();
  }, 15_000);

  it("switches to BOM & Build Plan and Engineering Checks tabs with loading, error, empty, and success states", async () => {
    stubDesignD1();
    let resolveBom!: (res: Response) => void;
    let resolveChecks!: (res: Response) => void;
    server.routes.set(
      "POST /api/v2/bom",
      () =>
        new Promise<Response>((resolve) => {
          resolveBom = resolve;
        }),
    );
    server.routes.set(
      "POST /api/v2/checks",
      () =>
        new Promise<Response>((resolve) => {
          resolveChecks = resolve;
        }),
    );

    await app("/designs/d1");
    await screen.findByRole("heading", { name: "Test kiln", level: 1 });

    // BOM tab: loading -> success
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    expect(screen.getByText("Computing Bill of Materials…")).toBeTruthy();
    await waitFor(() => expect(resolveBom).toBeDefined());
    await act(async () => {
      resolveBom(
        json({
          id: "d1",
          name: "Test kiln",
          items: [
            {
              part: "chamber.wall",
              role: "hot-face",
              material: "ifb-k23",
              material_kind: "insulating-brick",
              area_m2: 2.0,
              thickness_m: 0.114,
              volume_m3: 0.228,
              net_bricks: 120,
              bricks_with_waste: 132,
              courses: 8,
              fibre_rolls: null,
              mass_kg: 109.4,
            },
          ],
          totals_by_material: [
            {
              material: "ifb-k23",
              material_name: "K23 IFB",
              material_kind: "insulating-brick",
              area_m2: 2.0,
              volume_m3: 0.228,
              net_bricks: 120,
              bricks_with_waste: 132,
              mass_kg: 109.4,
            },
          ],
          castables: [],
          total_bricks: 120,
          total_bricks_with_waste: 132,
          total_mass_kg: 109.4,
          total_volume_m3: 0.228,
          steps: [],
          missing: [],
        }),
      );
    });
    expect(await screen.findByRole("heading", { name: "Test kiln — Bill of Materials" })).toBeTruthy();
    expect(document.querySelector(".bom-table")).toBeTruthy();

    // Checks tab: loading -> success
    fireEvent.click(screen.getByRole("tab", { name: "Engineering Checks" }));
    expect(screen.getByText("Running engineering checks…")).toBeTruthy();
    await waitFor(() => expect(resolveChecks).toBeDefined());
    await act(async () => {
      resolveChecks(
        json({
          id: "d1",
          name: "Test kiln",
          findings: [
            {
              code: "MAT-001",
              severity: "info",
              category: "materials",
              title: "IFB rating adequate",
              detail: "Service limit covers cone 10.",
            },
          ],
        }),
      );
    });
    expect(await screen.findByRole("heading", { name: "Engineering checks" })).toBeTruthy();
    expect(screen.getByText("IFB rating adequate")).toBeTruthy();

    // Switch back to Analysis & Firing
    fireEvent.click(screen.getByRole("tab", { name: "Analysis & Firing" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 3 })).toBeTruthy();

    // Error states & empty YAML state
    server.routes.set("POST /api/v2/bom", () => json({ detail: "BOM failed" }, 500));
    server.routes.set("POST /api/v2/checks", () => json({ detail: "Checks failed" }, 500));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Edited\n" },
      }),
    );
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    expect((await screen.findByRole("alert")).textContent).toBe("BOM failed");
    fireEvent.click(screen.getByRole("tab", { name: "Engineering Checks" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Checks failed");

    act(() => yaml().dispatch({ changes: { from: 0, to: yaml().state.doc.length, insert: "  " } }));
    expect(screen.getByText("Enter design YAML to run engineering checks.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    expect(screen.getByText("Enter design YAML to compute Bill of Materials.")).toBeTruthy();
  });

  it("toggles Visual Form editor and displays Hardware & Supply tab with assumptions on DesignPage", async () => {
    stubDesignD1();
    server.routes.set("POST /api/v2/builder/extract", () =>
      json({
        id: "d1",
        name: "Test kiln",
        preset: "sprung_arch",
        shape: "rectangle",
        mode: "user",
        units: "metric",
        notes: "",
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
        wall_layers: [],
        crown_layers: [],
        floor_layers: [],
        heating_kind: "gas",
        fuel_kind: "propane",
        burner_type: "venturi",
        burner_model: null,
        burner_count: 2,
        burner_rating_w: null,
        burner_pressure_pa: null,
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
        flue_area_m2: null,
        draft_kind: "down",
        target_cone: "10",
        target_temp_c: null,
        target_rate_c_per_hr: 60,
        firing_time_hr: null,
        atmosphere: "oxidation",
        restraint_by: "steel-frame",
        shell_finish: null,
        ambient_temp_c: null,
        elevation_m: null,
      }),
    );
    server.routes.set("POST /api/v2/builder/render", () =>
      json({ source: "schema: 2\nname: Visual Updated Kiln\nmode: user\n" }),
    );
    server.routes.set("POST /api/v2/hardware", () =>
      json({
        id: "d1",
        name: "Test kiln",
        firing_kind: "gas",
        steel: {
          restraint_kind: "buckstay_frame",
          thrust_n_per_m: 1200,
          buckstay_section: "C4×5.4",
          buckstay_count: 4,
          buckstay_spacing_m: 0.9,
          tie_rod_diameter_mm: 12.7,
          tie_rod_nominal: "1/2 in UNC",
          tie_rod_tension_n: 1080,
          tie_rod_count: 2,
          bands: null,
          allowable_stress_mpa: 82.7,
          notes: [],
        },
        electric: null,
        gas: null,
        notes: [],
      }),
    );

    await app("/designs/d1");
    await screen.findByRole("heading", { name: "Test kiln", level: 1 });
    expect(document.querySelector(".toolbar > .muted")?.textContent).toBe("Version 2");

    // Switch to Hardware & Supply tab
    fireEvent.click(screen.getByRole("tab", { name: "Hardware & Supply" }));
    expect(await screen.findByRole("heading", { name: "Test kiln — Hardware & Supply" })).toBeTruthy();
    expect(screen.getByText("C4×5.4")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Ambient temp (°F)"), { target: { value: "25" } });
    fireEvent.change(screen.getByLabelText("Supply voltage (V)"), { target: { value: "208" } });
    fireEvent.change(screen.getByLabelText("Phases"), { target: { value: "3" } });
    await waitFor(() =>
      expect(server.sent["POST /api/v2/hardware"]).toMatchObject({
        ambient_temp_f: 25,
        voltage_v: 208,
        phases: 3,
      }),
    );

    // Switch to Visual Form and apply edits
    fireEvent.click(screen.getByRole("tab", { name: "Visual Form" }));
    const kilnNameInput = (await screen.findByLabelText("Kiln name")) as HTMLInputElement;
    fireEvent.change(kilnNameInput, { target: { value: "Visual Updated Kiln" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply to YAML" }));
    await waitFor(() =>
      expect(document.querySelector(".toolbar > .muted")?.textContent).toBe(
        "Version 2 · unsaved changes",
      ),
    );
    fireEvent.click(screen.getByRole("tab", { name: "YAML" }));
    expect(yaml().state.doc.toString()).toContain("Visual Updated Kiln");

    // Empty source hardware fallback & error state
    act(() => yaml().dispatch({ changes: { from: 0, to: yaml().state.doc.length, insert: "  " } }));
    expect(
      screen.getByText("Enter design YAML to size hardware and utility supply."),
    ).toBeTruthy();

    server.routes.set("POST /api/v2/hardware", () => json({ detail: "Hardware error" }, 500));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Bad\n" },
      }),
    );
    expect((await screen.findByRole("alert")).textContent).toBe("Hardware error");
  });

  it("toggles 2D/3D viewer, Schedule & Furniture, Masonry Courses, interactive Check Sheets, and Copy share link on DesignPage", async () => {
    stubDesignD1();
    server.routes.set("POST /api/v2/bom", () =>
      json({
        id: "d1",
        name: "Test kiln",
        items: [],
        totals_by_material: [],
        castables: [],
        total_bricks: 100,
        total_bricks_with_waste: 110,
        total_mass_kg: 120,
        total_volume_m3: 0.25,
        steps: [],
        missing: [],
      }),
    );
    server.routes.set("POST /api/v2/bricks", () =>
      json({
        id: "d1",
        name: "Test kiln",
        arches: [],
        rings: [],
        courses: [
          {
            part: "chamber.wall",
            width_or_circumference_m: 0.9,
            height_m: 0.8,
            brick_length_m: 0.2286,
            course_height_m: 0.0635,
            courses: 12,
            bricks_per_course: 4,
            bond: "running",
            total_bricks: 48,
          },
        ],
        mortar: {
          brick_count: 48,
          mortar_kg_lo: 8,
          mortar_kg_hi: 12,
          bags_25kg_lo: 1,
          bags_25kg_hi: 1,
          reference: "BNZ",
        },
        notes: [],
      }),
    );
    server.routes.set("POST /api/v2/checks", () =>
      json({
        id: "d1",
        name: "Test kiln",
        findings: [],
        sheets: [
          {
            id: "s1",
            title: "Wall Check",
            cells: [
              {
                symbol: "t",
                meaning: "Thickness",
                value: 0.114,
                unit: "m",
                label: "m",
                scale: 1,
                offset: 0,
              },
            ],
            requirements: [],
            rule_holds: true,
            rule_level: "error",
            status: "pass",
          },
        ],
      }),
    );
    server.routes.set("POST /api/v2/engineering", () =>
      json({
        id: "d1",
        name: "Test kiln",
        foundation: {
          id: "d1",
          name: "Test kiln",
          floor_below: "concrete",
          is_concrete_slab: true,
          footprint_m2: 1.0,
          estimated_dead_load_kg: 500,
          bearing_pressure_kpa: 4.9,
          underside_temp_c: 90,
          concrete_cp_j_kg_k: 900,
          moisture_pct: 3,
          air_gap_recommended: false,
          spalling_risk: "none",
          missing: [],
          notes: [],
        },
        door_headers: {
          id: "d1",
          name: "Test kiln",
          doors: [],
          missing: [],
          notes: [],
        },
        hybrid: null,
        check_sheets: [],
      }),
    );
    server.routes.set("GET /api/v2/schedules/presets", () =>
      json([
        {
          id: "bisque",
          name: "Cone 06 Bisque",
          segments: [
            {
              label: "Ramp 1",
              target_temp_c: 1000,
              rate_c_per_hr: 80,
              hold_hr: 0.5,
              segment_type: "ramp",
            },
          ],
        },
      ]),
    );
    server.routes.set("POST /api/v2/schedule", () =>
      json({
        schedule: {
          name: "Cone 06 Bisque",
          peak_temp_c: 1000,
          total_duration_hr: 12.75,
          estimated_cone: "Cone 06",
          points: [
            { time_hr: 0, temp_c: 20, segment_index: 0 },
            { time_hr: 12.75, temp_c: 1000, segment_index: 0 },
          ],
          controller_program: "SEG 1: 80 -> 1000",
          notes: [],
        },
        furniture: null,
      }),
    );

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    await app("/designs/d1");
    await screen.findByRole("heading", { name: "Test kiln", level: 1 });
    expect(document.querySelector(".toolbar > .muted")?.textContent).toBe("Version 2");

    // Brick CAD 3D default -> Blueprint Sheet -> Schematic 2D -> Schematic 3D -> Schematic 2D
    await waitFor(() => expect(document.querySelector(".viewer-3d-frame")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Blueprint Sheet" }));
    expect(await screen.findByAltText("Engineering blueprint sheet for Test kiln")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Schematic 2D" }));
    expect(await screen.findByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Schematic 3D" }));
    expect(document.querySelector(".viewer-3d-frame")).toBeTruthy();
    expect(screen.getByText("SVG 3D Fallback")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Schematic 2D" }));
    expect(screen.getByRole("img", { name: "Plan view (x-y)" })).toBeTruthy();

    // Copy share link (clipboard success + fallback)
    fireEvent.click(screen.getByRole("button", { name: "Copy share link" }));
    expect(await screen.findByText(/Share link copied to clipboard\./)).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining("/designs/d1?snapshot="));

    writeText.mockRejectedValueOnce(new Error("blocked"));
    fireEvent.click(screen.getByRole("button", { name: "Copy share link" }));
    expect(await screen.findByText(/Share link ready \(copy manually\):/)).toBeTruthy();

    // BOM -> Masonry Courses & Arch Taper
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    fireEvent.click(await screen.findByRole("button", { name: "Masonry Courses & Arch Taper" }));
    expect(await screen.findByText("Course-by-Course Running-Bond Layout")).toBeTruthy();

    // Engineering Checks -> interactive sheets + Foundation card
    fireEvent.click(screen.getByRole("tab", { name: "Engineering Checks" }));
    expect(await screen.findByText("Foundation Slab")).toBeTruthy();
    expect(screen.getByText("Interactive Engineering Check Sheets")).toBeTruthy();

    // Schedule & Furniture tab
    fireEvent.click(screen.getByRole("tab", { name: "Schedule & Furniture" }));
    expect(await screen.findByText("Schedule & Furniture Planner")).toBeTruthy();
    expect(await screen.findByText("12.75 hr")).toBeTruthy();
  });
});
