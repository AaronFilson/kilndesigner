// The pages, through the app's own router at a URL, with the API stubbed at fetch.
import type { Build, Design, Library } from "@kilndesigner/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { EditorView } from "@uiw/react-codemirror";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { V2CatalogEntry, V2Report, V2ResolvedCadResponse } from "../api";

// openapi-fetch takes fetch and Request as the client is made, when api.ts is imported, so they
// are stubbed first. The app asks for /api/... relative to the page: a browser resolves that, and
// Node's Request doesn't, so this one does it the browser's way.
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

// The router scrolls to the top on each navigation; jsdom has nothing to scroll and says so
window.scrollTo = () => {};

// CodeMirror runs in jsdom, but measures text with these, which jsdom hasn't got (it lays nothing out)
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

/** The app at ``path``, as main.tsx starts it, with a router and a cache of its own. */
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
  await screen.findByRole("main"); // the router shows the page once it has matched the URL
}

const when = (day: number) => `2026-10-0${day}T12:00:00Z`;
const shownAt = (day: number) => new Date(when(day)).toLocaleString();

function designAt(number: number, name = "Test kiln"): Design {
  return {
    id: "d1",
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
      source: `schema: 2\nname: ${name}\nmode: user\n`,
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

/** The API for design d1 at version 2, built, with a v2 report and no simulation yet. */
function designD1() {
  server.routes.set("GET /api/designs/d1", () => json(designAt(2)));
  server.routes.set("GET /api/builds/b2", () => json(build("b2", { files: ["v2-report.json"] })));
  server.routes.set("GET /api/builds/b2/v2-report", () => json(v2Report));
  server.routes.set("GET /api/simulations/b2", () => new Response(null, { status: 404 }));
}

function yaml(): EditorView {
  const view = EditorView.findFromDOM(document.querySelector<HTMLElement>(".cm-editor")!);
  if (!view) throw new Error("no YAML editor");
  return view;
}

describe("the top bar", () => {
  it("is on every page, with unified navigation links, home link, and appearance menu", async () => {
    server.routes.set("GET /api/v2/templates", () => json([]));
    server.routes.set("GET /api/designs", () => json([]));
    await app("/designs/new");
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Designs" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "New design" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Reference & Library" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Compare" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Appearance" })).toBeTruthy();
    expect(screen.getByLabelText("Units")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Kilndesigner" }));
    expect(
      await screen.findByRole("heading", { name: /Design brick and fiber kilns/i, level: 1 }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Designs" }));
    expect(await screen.findByRole("heading", { name: "Designs" })).toBeTruthy();
  });

  it("stays above a page that failed, which says what happened and leads back", async () => {
    // React and the router both report the error they caught
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.spyOn(console, "warn").mockImplementation(() => {});
    server.routes.set("GET /api/designs/broken", () => json({ id: "broken", name: "Broken" }));
    server.routes.set("GET /api/designs", () => json([]));
    await app("/designs/broken");
    expect(await screen.findByRole("heading", { name: "This page could not be shown" })).toBeTruthy();
    expect(screen.getByText(/Cannot read properties of undefined/).className).toBe("error");
    expect(screen.getByRole("link", { name: "Kilndesigner" })).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Back to the designs" }));
    expect(await screen.findByText(/^No designs yet\./)).toBeTruthy();
  });
});

describe("DesignList", () => {
  it("lists each design with when it was changed, linking to it", async () => {
    designD1();
    server.routes.set("GET /api/designs", () =>
      json([
        { id: "d1", name: "Test kiln", created_at: when(1), updated_at: when(2) },
        { id: "d2", name: "Car kiln", created_at: when(1), updated_at: when(3) },
      ]),
    );
    await app("/designs");
    expect(screen.getByText("Loading…")).toBeTruthy();
    const list = await screen.findByRole("list");
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(
      items.map((li) => [
        li.querySelector("a")?.textContent,
        li.querySelector("time")?.textContent,
      ]),
    ).toEqual([
      ["Test kiln", shownAt(2)],
      ["Car kiln", shownAt(3)],
    ]);
    expect(list.querySelector("time")?.getAttribute("datetime")).toBe(when(2));
    expect(screen.getByRole("link", { name: "Car kiln" }).getAttribute("href")).toBe("/designs/d2");
    fireEvent.click(screen.getByRole("link", { name: "Test kiln" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
  });

  it("says when there are no designs yet, and starts a new one", async () => {
    server.routes.set("GET /api/designs", () => json([]));
    server.routes.set("GET /api/v2/templates", () => json([]));
    await app("/designs");
    expect(await screen.findByText(/^No designs yet\./)).toBeTruthy();
    fireEvent.click(within(screen.getByRole("main")).getByRole("link", { name: "New design" }));
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();
  });

  it("says why the designs couldn't be listed", async () => {
    server.routes.set("GET /api/designs", () => json({ detail: "The database is down" }, 503));
    await app("/designs");
    expect(await screen.findByText("The database is down")).toBeTruthy();
  });
});

describe("DesignPage", () => {
  it("shows the design's latest YAML in the editor, its history, and its Engine v2 report", async () => {
    designD1();
    await app("/designs/d1");
    expect(screen.getByText("Loading…")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
    expect(yaml().state.doc.toString()).toBe("schema: 2\nname: Test kiln\nmode: user\n");
    expect(screen.getByText("Version 2")).toBeTruthy();
    const history = screen.getByLabelText("Load an earlier version into the editor") as HTMLSelectElement;
    expect([...history.options].map((o) => o.textContent)).toEqual([
      "History…",
      `Version 2, ${shownAt(2)}`,
      `Version 1, ${shownAt(1)}`,
    ]);
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 3 })).toBeTruthy();
  });

  it("says why a design can't be shown", async () => {
    server.routes.set("GET /api/designs/gone", () => json({ detail: "No design gone" }, 404));
    await app("/designs/gone");
    expect(await screen.findByText("No design gone")).toBeTruthy();
  });

  it("saves a new version and builds it", async () => {
    designD1();
    server.routes.set("POST /api/designs/d1/versions", () => json(designAt(3, "Renamed"), 201));
    server.routes.set("POST /api/builds/b3", () => json(build("b3", { status: "queued" }), 202));
    server.routes.set("GET /api/builds/b3", () => json(build("b3", { status: "queued" })));
    await app("/designs/d1");
    await screen.findByRole("heading", { name: "Test kiln", level: 1 });
    const view = yaml();
    const edited = "schema: 2\nname: Renamed\nmode: user\n";
    act(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: edited } }));
    expect(screen.getByText("Version 2 · unsaved changes")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Version 3")).toBeTruthy();
    expect(await screen.findByText("Waiting for the worker…")).toBeTruthy();
    expect(server.sent["POST /api/designs/d1/versions"]).toEqual({ source: edited });
    expect(server.log).toContain("POST /api/builds/b3");
    expect(screen.getByRole("heading", { name: "Renamed", level: 1 })).toBeTruthy();
  });

  it("shows why a version was refused", async () => {
    designD1();
    const problems = [{ loc: ["parts", "chamber"], msg: "Too narrow" }];
    server.routes.set("POST /api/designs/d1/versions", () => json({ detail: problems }, 422));
    await app("/designs/d1");
    await screen.findByRole("heading", { name: "Test kiln", level: 1 });
    const view = yaml();
    act(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: "schema: 2\n" } }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toBe("parts.chamber Too narrow");
    expect(screen.getByText("Version 2 · unsaved changes")).toBeTruthy();
  });

  it("loads an earlier version into the editor and ignores the placeholder option", async () => {
    designD1();
    const old = designAt(1, "First try").latest;
    server.routes.set("GET /api/designs/d1/versions/1", () => json(old));
    await app("/designs/d1");
    await screen.findByRole("heading", { name: "Test kiln", level: 1 });
    const history = screen.getByLabelText("Load an earlier version into the editor") as HTMLSelectElement;
    fireEvent.change(history, { target: { value: "" } });
    expect(server.log).not.toContain("GET /api/designs/d1/versions/0");
    fireEvent.change(history, { target: { value: "1" } });
    await waitFor(() => expect(yaml().state.doc.toString()).toContain("name: First try"));
    expect(screen.getByText("Version 2 · unsaved changes")).toBeTruthy();
    expect(history.value).toBe("");
  });
});

const templates: V2CatalogEntry[] = [
  {
    id: "template-wood-fast-fire",
    name: "Wood fast-fire downdraft (template)",
    category: "template",
    fuels: ["wood"],
    roof_forms: ["arch"],
    chamber_count: 1,
    target_cone: "10",
  },
  {
    id: "template-gas-crossdraft",
    name: "Gas cross-draft, cone 10 (template)",
    category: "template",
    fuels: ["gas"],
    roof_forms: ["arch"],
    chamber_count: 1,
    target_cone: "10",
  },
];

const woodTemplateYaml = "schema: 2\nname: Wood fast-fire downdraft (template)\nmode: user\n";

/** The API taking a new design, d1, and starting its build. */
function created() {
  designD1();
  server.routes.set("GET /api/v2/catalog", () => json(templates));
  server.routes.set("GET /api/v2/catalog/template-wood-fast-fire", () =>
    json({ ...templates[0], source: woodTemplateYaml }),
  );
  server.routes.set("POST /api/designs", () => json(designAt(2), 201));
  server.routes.set("POST /api/builds/b2", () => json(build("b2", { status: "queued" }), 202));
  server.routes.set("GET /api/builds/b2", () => json(build("b2", { status: "queued" })));
}

describe("NewDesign", () => {
  it("starts from a design2 template, loads it into the YAML editor, then saves and builds it", async () => {
    created();
    await app("/designs/new");
    // The page opens on the builder; the starters are one tab over
    expect(screen.getByRole("tab", { name: "Build from scratch" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    const gas = await screen.findByRole("button", { name: /Gas cross-draft/ });
    const wood = screen.getByRole("button", { name: /Wood fast-fire downdraft/ });
    expect(gas.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(wood);
    await waitFor(() => expect(wood.getAttribute("aria-pressed")).toBe("true"));
    expect(gas.getAttribute("aria-pressed")).toBe("false");
    expect(yaml().state.doc.toString()).toBe(woodTemplateYaml);

    fireEvent.click(screen.getByRole("button", { name: "Save and build" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
    expect(await screen.findByText("Waiting for the worker…")).toBeTruthy();
    expect(server.sent["POST /api/designs"]).toEqual({ source: woodTemplateYaml });
    expect(server.log).toContain("POST /api/builds/b2");
  });

  it("says why the templates couldn't be listed or why loading one failed", async () => {
    server.routes.set("GET /api/v2/catalog", () => json({ detail: "No templates" }, 500));
    await app("/designs/new");
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    expect(await screen.findByText("No templates")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/v2/catalog", () => json(templates));
    server.routes.set("GET /api/v2/catalog/template-gas-crossdraft", () =>
      json({ detail: "Template not found" }, 404),
    );
    await app("/designs/new");
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    fireEvent.click(await screen.findByRole("button", { name: /Gas cross-draft/ }));
    expect((await screen.findByRole("alert")).textContent).toBe("Template not found");
  });

  it("opens a YAML design file directly into the editor and saves it", async () => {
    created();
    await app("/designs/new");
    const source = "schema: 2\nname: Test kiln # mine\nmode: user\n";
    const file = new File([source], "kiln.yaml", { type: "application/yaml" });
    fireEvent.change(screen.getByLabelText("Open a design file…"), { target: { files: [file] } });
    await waitFor(() => expect(yaml().state.doc.toString()).toBe(source));
    fireEvent.click(screen.getByRole("button", { name: "Save and build" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
    expect(server.sent["POST /api/designs"]).toEqual({ source });
  });

  it("refuses invalid YAML on save, shows problems, and stays on /designs/new", async () => {
    created();
    const problems = [{ loc: ["schema"], msg: "schema: 2 is required" }];
    server.routes.set("POST /api/designs", () => json({ detail: problems }, 422));
    await app("/designs/new");
    const file = new File(["name: Legacy\n"], "legacy.yml");
    fireEvent.change(screen.getByLabelText("Open a design file…"), { target: { files: [file] } });
    await waitFor(() => expect(yaml().state.doc.toString()).toBe("name: Legacy\n"));
    fireEvent.click(screen.getByRole("button", { name: "Save and build" }));
    expect((await screen.findByRole("alert")).textContent).toBe("schema schema: 2 is required");
    expect(screen.getByRole("heading", { name: "New design" })).toBeTruthy();
  });

  it("opens nothing when no file is chosen", async () => {
    server.routes.set("GET /api/v2/catalog", () => json(templates));
    await app("/designs/new");
    fireEvent.click(screen.getByRole("tab", { name: "Templates" }));
    // The starters that give a full result lead the list, whatever order the catalog has them in
    const cards = await screen.findAllByRole("button", { name: /\(template\)/ });
    expect(cards.map((card) => card.querySelector("strong")!.textContent)).toEqual([
      "Gas cross-draft, cone 10 (template)",
      "Wood fast-fire downdraft (template)",
    ]);
    expect(cards[0]!.querySelector("span")!.textContent).toBe("gas · cone 10 · 1 chamber");
    fireEvent.change(screen.getByLabelText("Open a design file…"), { target: { files: [] } });
    expect(screen.queryByRole("button", { name: "Save and build" })).toBeNull();
  });
});

const catalogEntries: V2CatalogEntry[] = [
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
  {
    id: "my-studio-catenary",
    name: "Studio gas catenary",
    category: "user",
    fuels: ["gas"],
    roof_forms: ["catenary"],
    chamber_count: 1,
    target_cone: null,
  },
];

const resolvedCadA: V2ResolvedCadResponse = {
  name: "Olsen fast-fire wood kiln",
  kind: "box-gas",
  yaml_text: "schema: 3\nkind: box-gas\n",
  part_count: 1,
  total_volume_m3: 0.2,
  counts_by_kind: { wall: 1 },
  volumes_by_kind_m3: { wall: 0.2 },
  mesh: {
    id: "fast-fire",
    name: "Olsen fast-fire wood kiln",
    units: "m",
    part_count: 1,
    bounds: { min: [-0.5, 0, 0], max: [0.5, 1, 1] },
    parts: [
      {
        name: "wall-1",
        kind: "wall",
        material: "ifb-k23",
        positions: [-0.5, 0, 0, 0.5, 0, 0, 0, 0, 1],
        indices: [0, 1, 2],
      },
    ],
  },
  sheet_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"></svg>',
  bom: {
    id: "fast-fire",
    name: "Olsen fast-fire wood kiln",
    kind: "box-gas",
    rows: [],
    totals: {
      masonry_parts: 1,
      steel_parts: 0,
      plumbing_parts: 0,
      estimated_mass_kg: 10,
      part_count: 1,
      total_volume_m3: 0.2,
    },
  },
  report_markdown: "# CAD",
  snapping_notes: [],
};

const sampleLibrary: Library = {
  materials: [
    { id: "ifb-k23", name: "K23 IFB", kind: "insulating-brick", max_service: "1260 °C", density: "480 kg/m³" },
  ],
  ingredients: [{ id: "alumina", name: "Alumina", role: "aggregate", needs_density: false }],
  alloys: [{ id: "kanthal-a1", name: "Kanthal A-1" }],
  burners: [{ id: "venturi-34", name: "Venturi 3/4" }],
  cones: ["10"],
  cone_rates: { "10": [1285, 1305] },
};

describe("ReferenceBrowser", () => {
  it("redirects /v2 to /reference and filters catalog by search, category, fuel, and roof form", async () => {
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    await app("/v2");
    expect(await screen.findByRole("heading", { name: "Reference & Library" })).toBeTruthy();
    expect(await screen.findByText("Olsen fast-fire wood kiln")).toBeTruthy();
    expect(screen.getByText("Electric front-loader (template)")).toBeTruthy();
    expect(screen.getByText("Studio gas catenary")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "template" } });
    expect(screen.queryByText("Olsen fast-fire wood kiln")).toBeNull();
    expect(screen.getByText("Electric front-loader (template)")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Fuel"), { target: { value: "wood" } });
    expect(screen.getByText("Olsen fast-fire wood kiln")).toBeTruthy();
    expect(screen.queryByText("Studio gas catenary")).toBeNull();

    fireEvent.change(screen.getByLabelText("Fuel"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Roof form"), { target: { value: "catenary" } });
    expect(screen.getByText("Studio gas catenary")).toBeTruthy();
    expect(screen.queryByText("Olsen fast-fire wood kiln")).toBeNull();

    fireEvent.change(screen.getByLabelText("Roof form"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Search catalog"), { target: { value: "cone 10" } });
    expect(screen.queryByText("Olsen fast-fire wood kiln")).toBeNull();

    fireEvent.change(screen.getByLabelText("Search catalog"), { target: { value: "fast-fire" } });
    expect(screen.getByText("Olsen fast-fire wood kiln")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Search catalog"), { target: { value: "nonexistent" } });
    expect(screen.getByText("No matching catalog entries.")).toBeTruthy();
  });

  it("loads a catalog item with live 2D geometry, checks, analyzes, and forks into my designs", async () => {
    const fastYaml = "schema: 2\nname: Olsen fast-fire wood kiln\nmode: reference\n";
    let resolveItem!: (res: Response) => void;
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    server.routes.set(
      "GET /api/v2/catalog/fast-fire",
      () =>
        new Promise<Response>((resolve) => {
          resolveItem = resolve;
        }),
    );
    server.routes.set("GET /api/v2/catalog/my-studio-catenary", () =>
      json({ detail: "Catalog item missing" }, 404),
    );
    server.routes.set("POST /api/v2/resolved-cad", () => json(resolvedCadA));
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        mode: "reference",
        target_cone: "10",
        chambers: ["chamber"],
        roofs: ["arch"],
        fuels: ["wood"],
        missing: [{ path: "heat.draft.flue_height", reason: "not specified" }],
      }),
    );
    server.routes.set("POST /api/v2/design", () =>
      json({
        ...v2Report,
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        mode: "reference",
      }),
    );

    const forkedDesign = designAt(1, "Forked fast-fire");
    server.routes.set("POST /api/designs", () => json(forkedDesign, 201));
    server.routes.set("GET /api/designs/d1", () => json(forkedDesign));
    server.routes.set("POST /api/builds/b1", () => json(build("b1", { status: "queued" }), 202));
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { status: "queued" })));

    await app("/reference");
    const fastBtn = await screen.findByRole("button", { name: "Olsen fast-fire wood kiln" });
    fireEvent.click(fastBtn);
    expect(await screen.findByText("Loading…")).toBeTruthy();

    await act(async () => {
      resolveItem(
        json({
          ...catalogEntries[0],
          source: fastYaml,
        }),
      );
    });
    await waitFor(() => expect(yaml().state.doc.toString()).toBe(fastYaml));
    expect(await screen.findByRole("heading", { name: "Brick CAD 3D" })).toBeTruthy();
    expect(server.log.some((entry) => entry.includes("geometry"))).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("heading", { name: "Check summary" })).toBeTruthy();
    expect(screen.getByText(/not specified/)).toBeTruthy();

    // Check error clears summary
    server.routes.set("POST /api/v2/check", () =>
      json({ detail: [{ loc: ["schema"], msg: "invalid" }] }, 422),
    );
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect((await screen.findByRole("alert")).textContent).toBe("schema invalid");

    // Check empty fields
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "min",
        name: "Minimal",
        mode: "user",
        target_cone: null,
        chambers: [],
        roofs: [],
        fuels: [],
        missing: [],
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("heading", { name: "Check summary" })).toBeTruthy();

    // Analyze with run_firing toggled
    fireEvent.click(screen.getByRole("checkbox", { name: /Run transient firing/i }));
    fireEvent.click(screen.getByRole("button", { name: "Analyze" }));
    expect(await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln", level: 3 })).toBeTruthy();
    expect(server.sent["POST /api/v2/design"]).toEqual({ source: fastYaml, run_firing: true });

    // Failed catalog load
    fireEvent.click(screen.getByRole("button", { name: "Studio gas catenary" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Catalog item missing");

    // Fork into my designs
    fireEvent.click(screen.getByRole("button", { name: "Fork into my designs" }));
    expect(await screen.findByRole("heading", { name: "Forked fast-fire", level: 1 })).toBeTruthy();
    expect(server.sent["POST /api/designs"]).toEqual({ source: fastYaml });
    expect(server.log).toContain("POST /api/builds/b1");
  });

  it("shows catalog errors and renders the Materials & Burners Library tab", async () => {
    server.routes.set("GET /api/v2/catalog", () => json({ detail: "Catalog down" }, 500));
    server.routes.set("GET /api/library", () => json({ detail: "Library down" }, 503));

    await app("/reference");
    expect(await screen.findByText("Catalog down")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Materials & Burners Library" }));
    expect(await screen.findByText("Library down")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/v2/catalog", () => json([]));
    server.routes.set("GET /api/library", () => json(sampleLibrary));
    await app("/reference");
    expect(await screen.findByText("No matching catalog entries.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Materials & Burners Library" }));
    expect(await screen.findByText("K23 IFB")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Kiln Catalog" }));
    expect(await screen.findByText("No matching catalog entries.")).toBeTruthy();
  });

  it("switches output tabs between Analysis, BOM & Build Plan, Checks, and Hardware & Supply on /reference", async () => {
    const fastYaml = "schema: 2\nname: Olsen fast-fire wood kiln\nmode: reference\n";
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    server.routes.set("GET /api/v2/catalog/fast-fire", () =>
      json({ ...catalogEntries[0], source: fastYaml }),
    );
    server.routes.set("POST /api/v2/resolved-cad", () => json(resolvedCadA));
    let resolveBom!: (res: Response) => void;
    let resolveChecks!: (res: Response) => void;
    let resolveHardware!: (res: Response) => void;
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
    server.routes.set(
      "POST /api/v2/hardware",
      () =>
        new Promise<Response>((resolve) => {
          resolveHardware = resolve;
        }),
    );
    server.routes.set("POST /api/v2/design", () =>
      json({
        ...v2Report,
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        mode: "reference",
      }),
    );

    await app("/reference");
    fireEvent.click(await screen.findByRole("button", { name: "Olsen fast-fire wood kiln" }));
    await waitFor(() => expect(yaml().state.doc.toString()).toBe(fastYaml));

    // Default Analysis tab has no BOM/checks/hardware requests and no warning/error nodes
    expect(server.log).not.toContain("POST /api/v2/bom");
    expect(server.log).not.toContain("POST /api/v2/checks");
    expect(server.log).not.toContain("POST /api/v2/hardware");

    // Switch to BOM & Build Plan
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    expect(screen.getByText("Computing Bill of Materials…")).toBeTruthy();
    await waitFor(() => expect(resolveBom).toBeDefined());
    await act(async () => {
      resolveBom(
        json({
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
          items: [],
          totals_by_material: [],
          castables: [],
          total_bricks: 312,
          total_bricks_with_waste: 344,
          total_mass_kg: 420,
          total_volume_m3: 0.75,
          steps: [],
          missing: [],
        }),
      );
    });
    expect(await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln — Bill of Materials" })).toBeTruthy();

    // Switch to Checks
    fireEvent.click(screen.getByRole("tab", { name: "Checks" }));
    expect(screen.getByText("Running engineering checks…")).toBeTruthy();
    await waitFor(() => expect(resolveChecks).toBeDefined());
    await act(async () => {
      resolveChecks(
        json({
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
          findings: [
            {
              code: "ARCH-001",
              severity: "warning",
              category: "statics",
              title: "Rise-to-span ratio tight",
              detail: "Check buckstay preload.",
            },
          ],
        }),
      );
    });
    expect(await screen.findByRole("heading", { name: "Engineering checks" })).toBeTruthy();
    expect(screen.getByText("Rise-to-span ratio tight")).toBeTruthy();

    // Switch to Hardware & Supply
    fireEvent.click(screen.getByRole("tab", { name: "Hardware & Supply" }));
    expect(screen.getByText("Sizing hardware & supply…")).toBeTruthy();
    await waitFor(() => expect(resolveHardware).toBeDefined());
    await act(async () => {
      resolveHardware(
        json({
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
          firing_kind: "wood",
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
    });
    expect(
      await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln — Hardware & Supply" }),
    ).toBeTruthy();

    // Clicking Analyze with Engine v2 returns to Analysis tab cleanly
    fireEvent.click(screen.getByRole("button", { name: "Analyze" }));
    expect(await screen.findByRole("heading", { name: "Olsen fast-fire wood kiln", level: 3 })).toBeTruthy();

    // Explicit click on Analysis tab + error & empty YAML states
    fireEvent.click(screen.getByRole("tab", { name: "Analysis" }));
    server.routes.set("POST /api/v2/bom", () => json({ detail: "BOM error" }, 500));
    server.routes.set("POST /api/v2/checks", () => json({ detail: "Checks error" }, 500));
    server.routes.set("POST /api/v2/hardware", () => json({ detail: "Hardware error" }, 500));
    act(() =>
      yaml().dispatch({
        changes: { from: 0, to: yaml().state.doc.length, insert: "schema: 2\nname: Edited\n" },
      }),
    );
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    expect((await screen.findByRole("alert")).textContent).toBe("BOM error");
    fireEvent.click(screen.getByRole("tab", { name: "Checks" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Checks error");
    fireEvent.click(screen.getByRole("tab", { name: "Hardware & Supply" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Hardware error");

    act(() => yaml().dispatch({ changes: { from: 0, to: yaml().state.doc.length, insert: " " } }));
    expect(
      screen.getByText("Enter design YAML to size hardware and utility supply."),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Checks" }));
    expect(screen.getByText("Enter design YAML to run engineering checks.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    expect(screen.getByText("Enter design YAML to compute Bill of Materials.")).toBeTruthy();
  });
});

describe("ComparePage", () => {
  const rowIn = (table: HTMLElement, label: string) =>
    [...table.querySelectorAll("tbody tr")]
      .find((tr) => tr.querySelector("th")?.textContent === label)
      ?.querySelectorAll("td");

  it("handles empty designs list and list error", async () => {
    server.routes.set("GET /api/designs", () => json([]));
    await app("/compare");
    expect(await screen.findByText(/No saved designs yet/)).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/designs", () => json({ detail: "DB unreachable" }, 503));
    await app("/compare");
    expect(await screen.findByText("DB unreachable")).toBeTruthy();
  });

  it("compares two designs pre-selected by query params with Brick-by-Brick CAD, unit-converted deltas, YAML download, and firing overlay", async () => {
    const d1 = designAt(1, "Kiln Alpha");
    const d2: Design = {
      ...designAt(2, "Kiln Beta"),
      id: "d2",
      versions: [
        { number: 1, build_key: "b2_1", created_at: when(1) },
        { number: 2, build_key: "b2_2", created_at: when(2) },
      ],
      latest: {
        number: 2,
        build_key: "b2_2",
        created_at: when(2),
        schema_version: 2,
        document: { schema: 2, name: "Kiln Beta", mode: "user" },
        source: "schema: 2\nname: Kiln Beta\nmode: user\n",
      },
    };

    const reportLeft: V2Report = {
      id: "d1",
      name: "Kiln Alpha",
      mode: "user",
      statics: {
        kind: "arch",
        stands: { cold: true, hot: false },
        all_stand: false,
        numbers: { thrust_cold: 100, equal_metric: 5 },
        bands: { stress: { lo: 10, hi: 20, nominal: 15 } },
        units: { thrust_cold: "N/m", equal_metric: "1", stress: "Pa" },
        missing: [],
        steps: [],
      },
      heat: {
        kind: "wood",
        completed: true,
        message: "ok",
        numbers: { target_temperature: 1500, energy: 3_600_000 },
        bands: { setting_mass: { lo: 40, hi: 60, nominal: 50 } },
        units: { target_temperature: "K", energy: "J", setting_mass: "kg" },
        missing: [],
        steps: [],
      },
      missing: [],
      units: {},
      steps: [],
    };
    const reportRight: V2Report = {
      id: "d2",
      name: "Kiln Beta",
      mode: "user",
      statics: {
        kind: "arch",
        stands: { cold: true, hot: true },
        all_stand: true,
        numbers: { thrust_cold: 140, equal_metric: 5, extra_metric: 9 },
        bands: { stress: { lo: 12, hi: 22, nominal: 17 } },
        units: { thrust_cold: "N/m", equal_metric: "1", extra_metric: "1", stress: "Pa" },
        missing: [],
        steps: [],
      },
      heat: {
        kind: "gas",
        completed: false,
        message: "stopped",
        numbers: { target_temperature: 1600, energy: 1_800_000 },
        bands: {},
        units: { target_temperature: "K", energy: "J" },
        missing: [],
        steps: [],
      },
      missing: [],
      units: {},
      steps: [],
    };

    server.routes.set("GET /api/designs", () =>
      json([
        { id: "d1", name: "Kiln Alpha", created_at: when(1), updated_at: when(1) },
        { id: "d2", name: "Kiln Beta", created_at: when(1), updated_at: when(2) },
      ]),
    );
    server.routes.set("GET /api/designs/d1", () => json(d1));
    server.routes.set("GET /api/designs/d2", () => json(d2));
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { files: ["v2-report.json"] })));
    server.routes.set("GET /api/builds/b2_2", () => json(build("b2_2", { files: ["v2-report.json"] })));
    server.routes.set("GET /api/builds/b1/v2-report", () => json(reportLeft));
    server.routes.set("GET /api/builds/b2_2/v2-report", () => json(reportRight));
    server.routes.set("POST /api/v2/resolved-cad", () => json(resolvedCadA));

    const simDone = (key: string) => ({
      key,
      status: "done",
      summary: {},
      error: null,
      created_at: when(1),
      finished_at: when(1),
    });
    server.routes.set("GET /api/simulations/b1", () => json(simDone("b1")));
    server.routes.set("GET /api/simulations/b2_2", () => json(simDone("b2_2")));
    server.routes.set("GET /api/simulations/b1/v2/result", () =>
      json({
        completed: true,
        message: "ok",
        duration_s: 3600,
        peak_gas_k: 1500,
        peak_setting_k: 1400,
        energy_j: { fuel: 3_600_000 },
        events: {},
        gas_names: ["chamber"],
        step_count: 5,
      }),
    );
    server.routes.set("GET /api/simulations/b2_2/v2/result", () =>
      json({
        completed: true,
        message: "ok",
        duration_s: 4200,
        peak_gas_k: 1600,
        peak_setting_k: 1500,
        energy_j: { fuel: 7_200_000 },
        events: {},
        gas_names: ["chamber"],
        step_count: 6,
      }),
    );
    const pts = (t: number) => [
      { time_s: 0, t_gas_k: 300, t_setting_k: 300, fuel_rate_kg_s: 0.001, air_share: 0.5, lam: 1.2 },
      { time_s: 3600, t_gas_k: t, t_setting_k: t - 100, fuel_rate_kg_s: 0.002, air_share: 0.6, lam: 1.1 },
    ];
    server.routes.set("GET /api/simulations/b1/v2/series", () => json(pts(1500)));
    server.routes.set("GET /api/simulations/b2_2/v2/series", () => json(pts(1600)));

    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:yaml");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    await app("/compare?left=d1&right=d2");
    expect(await screen.findByRole("heading", { name: "Compare" })).toBeTruthy();

    const table = (await screen.findByRole("table")) as HTMLTableElement;
    expect(rowIn(table, "Cold state")?.[0]?.textContent).toBe("stands");
    expect(rowIn(table, "Hot state")?.[0]?.textContent).toBe("does not stand");
    expect(rowIn(table, "Hot state")?.[1]?.textContent).toBe("stands");
    expect(rowIn(table, "Thrust cold")?.[2]?.textContent).toBe("+40 N/m");
    expect(rowIn(table, "Equal metric")?.[2]?.textContent).toBe("0");
    expect(rowIn(table, "Extra metric")?.[0]?.textContent).toBe("—");
    expect(rowIn(table, "Extra metric")?.[2]?.textContent).toBe("—");
    // A temperature difference is degrees apart: +100, not shifted by the scale's zero
    expect(rowIn(table, "Target temperature")?.[0]?.textContent).toBe("1226.85 °C");
    expect(rowIn(table, "Target temperature")?.[2]?.textContent).toBe("+100 °C");
    expect(rowIn(table, "Energy")?.[2]?.textContent).toBe("-1800000 J");

    // Brick-by-Brick CAD and overlaid transient firing chart
    await waitFor(() => expect(document.querySelectorAll(".viewer-3d-frame")).toHaveLength(2));
    expect(server.log.some((entry) => entry.includes("geometry"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "CAD Sheet" }));
    expect(await screen.findByAltText(/CAD sheet for Kiln Alpha/)).toBeTruthy();
    expect(await screen.findByText(/Comparison \(Kiln Beta \(v2\)\)/)).toBeTruthy();

    // Switch to Imperial units: temperature delta is ΔT = +180 °F (not -279.67 °F!)
    fireEvent.change(screen.getByLabelText("Units"), { target: { value: "imperial" } });
    expect(rowIn(table, "Target temperature")?.[2]?.textContent).toBe("+180 °F");

    // Download YAML button
    fireEvent.click(screen.getAllByRole("button", { name: "Download YAML" })[0]!);
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:yaml");
  });

  it("compares two versions of the same design and handles missing/errored artifacts", async () => {
    const d2: Design = {
      ...designAt(2, "Evolving Kiln"),
      id: "d2",
      versions: [
        { number: 1, build_key: "b1", created_at: when(1) },
        { number: 2, build_key: "b2", created_at: when(2) },
      ],
      latest: {
        number: 2,
        build_key: "b2",
        created_at: when(2),
        schema_version: 2,
        document: { schema: 2, name: "Evolving Kiln" },
        source: "schema: 2\nname: Evolving Kiln\n# v2\n",
      },
    };
    server.routes.set("GET /api/designs", () =>
      json([{ id: "d2", name: "Evolving Kiln", created_at: when(1), updated_at: when(2) }]),
    );
    server.routes.set("GET /api/designs/d2", () => json(d2));
    server.routes.set("GET /api/designs/d2/versions/1", () =>
      json({
        number: 1,
        build_key: "b1",
        created_at: when(1),
        schema_version: 2,
        document: { schema: 2, name: "Evolving Kiln" },
        source: "schema: 2\nname: Evolving Kiln\n# v1\n",
      }),
    );
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { status: "failed", error: "v1 failed" })));
    server.routes.set("GET /api/builds/b2", () => new Response(null, { status: 404 }));
    server.routes.set("GET /api/simulations/b1", () =>
      json({ key: "b1", status: "failed", summary: null, error: "no air", created_at: when(1), finished_at: null }),
    );
    server.routes.set("GET /api/simulations/b2", () => new Response(null, { status: 404 }));
    server.routes.set("POST /api/v2/resolved-cad", () => json({ detail: "cannot draw" }, 422));

    await app("/compare");
    const leftVerSelect = (await screen.findByLabelText("Left version")) as HTMLSelectElement;
    await waitFor(() => expect(leftVerSelect.disabled).toBe(false));
    fireEvent.change(leftVerSelect, { target: { value: "1" } });

    expect(await screen.findByText(/Build failed: v1 failed/)).toBeTruthy();
    expect(await screen.findByText("Build has not been started.")).toBeTruthy();
    expect(await screen.findByText(/Failed: no air/)).toBeTruthy();
    expect(await screen.findByText(/Not started/)).toBeTruthy();
    expect(await screen.findAllByText("Brick-by-brick CAD unavailable.")).toHaveLength(2);
    expect(screen.getByText("No reports to compare yet.")).toBeTruthy();
  });

  it("handles design fetch errors and switching designs via dropdowns", async () => {
    const d1 = designAt(1, "Design One");
    server.routes.set("GET /api/designs", () =>
      json([
        { id: "d1", name: "Design One", created_at: when(1), updated_at: when(1) },
        { id: "d2", name: "Design Two", created_at: when(1), updated_at: when(1) },
      ]),
    );
    server.routes.set("GET /api/designs/d1", () => json(d1));
    server.routes.set("GET /api/designs/d2", () => json({ detail: "Design Two missing" }, 404));
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { files: ["v2-report.json"] })));
    server.routes.set("GET /api/builds/b1/v2-report", () => json({ detail: "report missing" }, 500));
    server.routes.set("GET /api/simulations/b1", () => json({ detail: "sim err" }, 500));

    await app("/compare");
    expect(await screen.findByText("Design Two missing")).toBeTruthy();

    // Switch Right design to d1 (same design) and verify it renders
    fireEvent.change(screen.getByLabelText("Right design"), { target: { value: "d1" } });
    expect(await screen.findByText(/Left report: report missing/)).toBeTruthy();
    expect(await screen.findAllByText(/sim err/)).toHaveLength(2);

    // Switch Left design back to d2 triggers left error
    fireEvent.change(screen.getByLabelText("Left design"), { target: { value: "d2" } });
    expect(await screen.findByText("Design Two missing")).toBeTruthy();
  });

  it("handles Right version switch, queued/done simulation mismatch, and firing series errors", async () => {
    const d2: Design = {
      ...designAt(2, "Versioned Kiln"),
      id: "d2",
      versions: [
        { number: 1, build_key: "b1", created_at: when(1) },
        { number: 2, build_key: "b2", created_at: when(2) },
      ],
    };
    server.routes.set("GET /api/designs", () =>
      json([{ id: "d2", name: "Versioned Kiln", created_at: when(1), updated_at: when(2) }]),
    );
    server.routes.set("GET /api/designs/d2", () => json(d2));
    server.routes.set("GET /api/designs/d2/versions/1", () => json({ detail: "v1 missing" }, 404));
    server.routes.set("GET /api/builds/b1", () => json(build("b1", { status: "queued" })));
    server.routes.set("GET /api/builds/b2", () => json(build("b2", { files: ["v2-report.json"] })));
    server.routes.set("GET /api/builds/b2/v2-report", () => json(v2Report));
    server.routes.set("GET /api/simulations/b1", () =>
      json({ key: "b1", status: "queued", summary: null, error: null, created_at: when(1), finished_at: null }),
    );
    server.routes.set("GET /api/simulations/b2", () =>
      json({ key: "b2", status: "done", summary: null, error: null, created_at: when(2), finished_at: when(2) }),
    );
    server.routes.set("GET /api/simulations/b2/v2/result", () => json({ detail: "res err" }, 500));
    server.routes.set("GET /api/simulations/b2/v2/series", () => json([]));

    await app("/compare");
    const rightVerSelect = (await screen.findByLabelText("Right version")) as HTMLSelectElement;
    await waitFor(() => expect(rightVerSelect.disabled).toBe(false));
    fireEvent.change(rightVerSelect, { target: { value: "1" } });
    expect(await screen.findByText(/Queued/)).toBeTruthy();
    expect(await screen.findByText(/Complete/)).toBeTruthy();

    // Both done with firing error surfaced
    cleanup();
    server.routes.set("GET /api/simulations/b1", () =>
      json({ key: "b1", status: "done", summary: null, error: null, created_at: when(1), finished_at: when(1) }),
    );
    server.routes.set("GET /api/simulations/b1/v2/result", () => json({ detail: "left res err" }, 500));
    server.routes.set("GET /api/simulations/b1/v2/series", () => json([]));
    await app("/compare");
    const rightVer2 = (await screen.findByLabelText("Right version")) as HTMLSelectElement;
    await waitFor(() => expect(rightVer2.disabled).toBe(false));
    fireEvent.change(rightVer2, {
      target: { value: "1" },
    });
    expect(await screen.findByText(/res err|left res err/)).toBeTruthy();
  });
});

describe("ReferenceBrowser Phase G & SharePage", () => {
  it("toggles 2D/3D, opens Schedule & Furniture, Masonry Courses, Check Sheets, and Copies share link on /reference without flags on Analysis", async () => {
    const fastYaml = "schema: 2\nname: Olsen fast-fire wood kiln\nmode: reference\n";
    server.routes.set("GET /api/v2/catalog", () => json(catalogEntries));
    server.routes.set("GET /api/v2/catalog/fast-fire", () =>
      json({ ...catalogEntries[0], source: fastYaml }),
    );
    server.routes.set("POST /api/v2/resolved-cad", () => json(resolvedCadA));
    server.routes.set("POST /api/v2/bom", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        items: [],
        totals_by_material: [],
        castables: [],
        total_bricks: 300,
        total_bricks_with_waste: 330,
        total_mass_kg: 400,
        total_volume_m3: 0.7,
        steps: [],
        missing: [],
      }),
    );
    server.routes.set("POST /api/v2/bricks", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        arches: [],
        rings: [],
        courses: [],
        mortar: {
          brick_count: 300,
          mortar_kg_lo: 50,
          mortar_kg_hi: 65,
          bags_25kg_lo: 2,
          bags_25kg_hi: 3,
          reference: "BNZ",
        },
        notes: [],
      }),
    );
    server.routes.set("POST /api/v2/checks", () =>
      json({ id: "fast-fire", name: "Olsen fast-fire wood kiln", findings: [], sheets: [] }),
    );
    server.routes.set("POST /api/v2/engineering", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        foundation: {
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
          floor_below: null,
          is_concrete_slab: false,
          footprint_m2: 1.5,
          estimated_dead_load_kg: 900,
          bearing_pressure_kpa: 5.9,
          underside_temp_c: null,
          concrete_cp_j_kg_k: null,
          moisture_pct: 3,
          air_gap_recommended: false,
          spalling_risk: "not_applicable",
          missing: [],
          notes: [],
        },
        door_headers: {
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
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
          id: "wood_cone_10",
          name: "Wood Cone 10",
          segments: [
            {
              label: "Fire",
              target_temp_c: 1300,
              rate_c_per_hr: 100,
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
          name: "Wood Cone 10",
          peak_temp_c: 1300,
          total_duration_hr: 13.3,
          estimated_cone: "Cone 10",
          points: [
            { time_hr: 0, temp_c: 20, segment_index: 0 },
            { time_hr: 13.3, temp_c: 1300, segment_index: 0 },
          ],
          controller_program: "SEG 1: 100 -> 1300",
          notes: [],
        },
        furniture: null,
      }),
    );

    await app("/reference");
    fireEvent.click(await screen.findByRole("button", { name: "Olsen fast-fire wood kiln" }));
    await waitFor(() => expect(yaml().state.doc.toString()).toBe(fastYaml));

    // Critical /reference invariant: Analysis default, Brick CAD 3D default, zero warning/error/alert nodes
    await waitFor(() => expect(document.querySelector(".viewer-3d-frame")).toBeTruthy());
    expect(document.querySelector(".error")).toBeNull();
    expect(document.querySelector(".warning")).toBeNull();
    expect(document.querySelector(".problems")).toBeNull();
    expect(document.querySelector(".level")).toBeNull();
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(server.log.some((entry) => entry.includes("geometry"))).toBe(false);

    // Switch Brick CAD 3D -> CAD Sheet -> Brick CAD 3D
    fireEvent.click(screen.getByRole("button", { name: "CAD Sheet" }));
    expect(await screen.findByAltText("Architectural cut sheet for Olsen fast-fire wood kiln")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Brick CAD 3D" }));
    expect(document.querySelector(".viewer-3d-frame")).toBeTruthy();

    // Copy share link fallback, then clipboard success
    Object.defineProperty(navigator, "clipboard", {
      value: undefined,
      configurable: true,
    });
    fireEvent.click(screen.getByRole("button", { name: "Copy share link" }));
    expect(await screen.findByText(/Share link ready \(copy manually\):/)).toBeTruthy();

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    fireEvent.click(screen.getByRole("button", { name: "Copy share link" }));
    expect(await screen.findByText(/Share link copied to clipboard\./)).toBeTruthy();

    // BOM -> Masonry Courses
    fireEvent.click(screen.getByRole("tab", { name: "BOM & Build Plan" }));
    fireEvent.click(await screen.findByRole("button", { name: "Masonry Courses & Arch Taper" }));
    expect(await screen.findByText("BNZ Refractory Mortar Estimate")).toBeTruthy();

    // Checks -> Engineering cards
    fireEvent.click(screen.getByRole("tab", { name: "Checks" }));
    expect(await screen.findByText("Foundation Slab")).toBeTruthy();

    // Schedule & Furniture
    fireEvent.click(screen.getByRole("tab", { name: "Schedule & Furniture" }));
    expect(await screen.findByText("13.3 hr")).toBeTruthy();
  });

  it("renders /share?s=..., /share/$designId, invalid/empty share states, and forks to designs", async () => {
    const { encodeShareSnapshot } = await import("../share");
    const token = encodeShareSnapshot({
      name: "Shared Olsen Kiln",
      source: "schema: 2\nname: Shared Olsen Kiln\nmode: user\n",
      units: "imperial",
    });

    server.routes.set("POST /api/v2/resolved-cad", () => json(resolvedCadA));
    server.routes.set("POST /api/v2/design", () => json(v2Report));
    server.routes.set("POST /api/v2/resolved-cad", () =>
      json({
        name: "Shared Olsen Kiln",
        kind: "box-gas",
        yaml_text: "schema: 3\nkind: box-gas\n",
        part_count: 1,
        total_volume_m3: 0.2,
        counts_by_kind: { wall: 1 },
        volumes_by_kind_m3: { wall: 0.2 },
        mesh: {
          id: "shared-olsen",
          name: "Shared Olsen Kiln",
          units: "m",
          part_count: 1,
          bounds: { min: [-0.5, 0, 0], max: [0.5, 1, 1] },
          parts: [
            {
              name: "wall-1",
              kind: "wall",
              material: "ifb-k23",
              positions: [-0.5, 0, 0, 0.5, 0, 0, 0, 0, 1],
              indices: [0, 1, 2],
            },
          ],
        },
        sheet_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"></svg>',
        bom: {
          id: "shared-olsen",
          name: "Shared Olsen Kiln",
          kind: "box-gas",
          rows: [],
          totals: {
            masonry_parts: 1,
            steel_parts: 0,
            plumbing_parts: 0,
            estimated_mass_kg: 10,
            part_count: 1,
            total_volume_m3: 0.2,
          },
        },
        report_markdown: "# Shared",
        snapping_notes: [
          {
            parameter: "multi_chamber_approximation",
            value: "2 chambers -> 1",
            reason: "Only the primary chamber is modelled.",
          },
        ],
      }),
    );
    server.routes.set("POST /api/v2/bom", () =>
      json({
        id: "shared",
        name: "Shared Olsen Kiln",
        items: [],
        totals_by_material: [],
        castables: [],
        total_bricks: 120,
        total_bricks_with_waste: 132,
        total_mass_kg: 180,
        total_volume_m3: 0.4,
        steps: [],
        missing: [],
      }),
    );
    server.routes.set("POST /api/v2/checks", () =>
      json({ id: "shared", name: "Shared Olsen Kiln", findings: [], sheets: [] }),
    );
    server.routes.set("POST /api/v2/engineering", () =>
      json({
        id: "shared",
        name: "Shared Olsen Kiln",
        foundation: {
          id: "shared",
          name: "Shared Olsen Kiln",
          floor_below: null,
          is_concrete_slab: false,
          footprint_m2: null,
          estimated_dead_load_kg: null,
          bearing_pressure_kpa: null,
          underside_temp_c: null,
          concrete_cp_j_kg_k: null,
          moisture_pct: 3,
          air_gap_recommended: false,
          spalling_risk: "not_applicable",
          missing: [],
          notes: [],
        },
        door_headers: { id: "shared", name: "Shared Olsen Kiln", doors: [], missing: [], notes: [] },
        hybrid: null,
        check_sheets: [],
      }),
    );
    server.routes.set("POST /api/v2/hardware", () =>
      json({
        id: "shared",
        name: "Shared Olsen Kiln",
        firing_kind: "none",
        steel: null,
        electric: null,
        gas: null,
        notes: [],
      }),
    );
    server.routes.set("POST /api/designs", () => json(designAt(1, "Shared Olsen Kiln"), 201));
    server.routes.set("POST /api/builds/b1", () => json(build("b1", { status: "queued" }), 202));

    await app(`/share?s=${token}`);
    expect(await screen.findByRole("heading", { name: "Shared Olsen Kiln", level: 1 })).toBeTruthy();
    expect(screen.getByText("Shared Read-Only Snapshot")).toBeTruthy();
    expect(screen.getByText(/Snapshot units: imperial/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();

    // Brick CAD 3D default & Blueprint Sheet toggle + tabs on SharePage
    expect(screen.queryByRole("button", { name: /^2D$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^3D$/ })).toBeNull();
    expect(server.log.some((entry) => entry.includes("geometry"))).toBe(false);

    // Open in Editor link carries stateless snapshot token
    const openEditor = screen.getByRole("link", { name: "Open in Editor" });
    expect(openEditor.getAttribute("href")).toMatch(/^\/designs\/new\?snapshot=/);

    // Resolve open values toggle shows badge
    fireEvent.click(screen.getByLabelText("Resolve open values"));
    expect(screen.getByText("Resolved defaults active")).toBeTruthy();

    // Brick CAD 3D & Blueprint Sheet + CadApproximationBanner + CAD error fallback
    expect(await screen.findByLabelText("CAD bridge approximation notices")).toBeTruthy();
    expect(screen.getByText(/multi_chamber_approximation/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Blueprint Sheet" }));
    expect(await screen.findByAltText("Engineering blueprint sheet for Shared Olsen Kiln")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "BOM" }));
    expect(await screen.findByText("120")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Checks" }));
    expect(await screen.findByText("Foundation Slab")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Hardware" }));
    expect(await screen.findByText(/No structural steel/)).toBeTruthy();

    // NewDesign ?snapshot= hydration seeds source & imperial units
    cleanup();
    server.routes.set("GET /api/v2/catalog", () => json([]));
    await app(`/designs/new?snapshot=${token}`);
    expect(await screen.findByRole("button", { name: "Convert YAML lengths to in" })).toBeTruthy();

    // SharePage CAD error state
    cleanup();
    server.routes.set("POST /api/v2/resolved-cad", () => json({ detail: "CAD unavailable" }, 500));
    await app(`/share?s=${token}`);
    expect(await screen.findByText(/Brick-by-brick CAD unavailable: CAD unavailable/)).toBeTruthy();
    expect(server.log.some((entry) => entry.includes("geometry"))).toBe(false);

    // Fork to my designs
    designD1();
    fireEvent.click(screen.getByRole("button", { name: "Fork to my designs" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();

    // /share/$designId via fetchDesign + 404 error + missing/invalid ?s=
    cleanup();
    server.routes.set("GET /api/designs/d1", () => json(designAt(2, "Saved Shared Kiln")));
    await app("/share/d1");
    expect(await screen.findByRole("heading", { name: "Saved Shared Kiln", level: 1 })).toBeTruthy();
    expect(screen.getByText(/Version 2/)).toBeTruthy();

    cleanup();
    await app(`/share/d1?s=${token}`);
    expect(await screen.findByRole("heading", { name: "Shared Olsen Kiln", level: 1 })).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/designs/missing", () => json({ detail: "Design not found" }, 404));
    await app("/share/missing");
    expect((await screen.findByRole("alert")).textContent).toBe("Design not found");

    cleanup();
    await app("/share");
    expect(await screen.findByText("No shared snapshot provided")).toBeTruthy();

    cleanup();
    await app("/share?s=bad$token");
    expect(await screen.findByText("Invalid share snapshot")).toBeTruthy();

    cleanup();
    await app("/share/d1?s=bad$token");
    expect(await screen.findByText("Invalid share snapshot")).toBeTruthy();

    // Error states inside ShareViewer tabs (analysis, cad, bom, checks)
    cleanup();
    server.routes.set("POST /api/v2/resolved-cad", () => json({ detail: "CAD err" }, 500));
    server.routes.set("POST /api/v2/design", () => json({ detail: "Design err" }, 500));
    server.routes.set("POST /api/v2/bom", () => json({ detail: "BOM err" }, 500));
    server.routes.set("POST /api/v2/checks", () => json({ detail: "Checks err" }, 500));
    await app(`/share?s=${token}`);
    expect(await screen.findByText(/Brick-by-brick CAD unavailable: CAD err/)).toBeTruthy();
    expect(await screen.findByText("Design err")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "BOM" }));
    expect((await screen.findByRole("alert")).textContent).toBe("BOM err");
    fireEvent.click(screen.getByRole("tab", { name: "Checks" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Checks err");
  });

  it("supports ReferenceBrowser resolve toggle, reference facts, CAD schema-3 viewer, Design similar kiln, and NewDesign Design from Spec", async () => {
    const fastYaml = "schema: 2\nname: Olsen fast-fire wood kiln\nmode: reference\n";
    server.routes.set("GET /api/v2/catalog", () =>
      json([
        {
          id: "fast-fire",
          name: "Olsen fast-fire wood kiln",
          category: "reference",
          fuels: ["wood"],
          roof_forms: ["vault"],
          chamber_count: 1,
          target_cone: "10",
        },
      ]),
    );
    server.routes.set("GET /api/v2/catalog/fast-fire", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        category: "reference",
        fuels: ["wood"],
        roof_forms: ["vault"],
        chamber_count: 1,
        target_cone: "10",
        source: fastYaml,
      }),
    );
    server.routes.set("GET /api/v2/reference/fast-fire", () =>
      json({
        id: "fast-fire",
        citation: "Olsen, Kiln Book p. 139",
        facts: {
          "heat.firing_time": {
            value: [3.5, 4.0],
            unit: "h",
            low: 3.5,
            high: 4.0,
            basis: "printed",
            note: "p. 139 | 3.5-4 h",
          },
        },
        resolved_cad_ids: ["olsen-fast-fire", "fast-fire-anderson"],
      }),
    );
    // Linked reference skips POST /api/v2/resolved-cad and legacy procedural geometry endpoint
    server.routes.set("POST /api/v2/design", () =>
      json({
        id: "fast-fire",
        name: "Olsen fast-fire wood kiln",
        mode: "reference",
        resolved: true,
        statics: {
          kind: "sprung-arch",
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
        choices: [],
        benchmarks: [],
        spatial_cones: null,
        sensitivity: [],
      }),
    );
    server.routes.set("GET /api/v2/resolved", () =>
      json([
        {
          id: "olsen-fast-fire",
          name: "Olsen Fast-Fire Wood Kiln",
          kind: "fast_fire",
          design2_id: "fast-fire",
          source_count: 10,
          value_count: 25,
        },
        {
          id: "fast-fire-anderson",
          name: "Anderson Fast-Fire Kiln",
          kind: "fast_fire",
          design2_id: "fast-fire-anderson",
          source_count: 8,
          value_count: 20,
        },
      ]),
    );
    server.routes.set("GET /api/v2/resolved/olsen-fast-fire", () =>
      json({
        id: "olsen-fast-fire",
        name: "Olsen Fast-Fire Wood Kiln",
        kind: "fast_fire",
        design2_id: "fast-fire",
        part_count: 1,
        total_volume_m3: 0.5,
        counts_by_kind: { wall_brick: 1 },
        volumes_by_kind_m3: { wall_brick: 0.5 },
        values: [{ path: "chamber.length", value: "36 in", source: "p139", choice: null }],
        report: {},
        report_markdown: "# Report",
        source: "schema: 3",
      }),
    );
    server.routes.set("GET /api/v2/resolved/olsen-fast-fire/mesh", () =>
      json({
        id: "olsen-fast-fire",
        name: "Olsen Fast-Fire Wood Kiln",
        units: "m",
        part_count: 1,
        bounds: { min: [0, 0, 0], max: [1, 1, 1] },
        parts: [
          {
            name: "brick-1",
            kind: "wall_brick",
            material: "ifb",
            positions: [0, 0, 0, 0.2, 0, 0, 0.2, 0.1, 0],
            indices: [0, 1, 2],
          },
        ],
      }),
    );
    server.routes.set("GET /api/v2/resolved/fast-fire-anderson/mesh", () =>
      json({
        id: "fast-fire-anderson",
        name: "Anderson Fast-Fire Kiln",
        units: "m",
        part_count: 1,
        bounds: { min: [0, 0, 0], max: [1, 1, 1] },
        parts: [
          {
            name: "brick-1",
            kind: "wall_brick",
            material: "ifb",
            positions: [0, 0, 0, 0.2, 0, 0, 0.2, 0.1, 0],
            indices: [0, 1, 2],
          },
        ],
      }),
    );

    await app("/reference");
    fireEvent.click(await screen.findByRole("button", { name: "Olsen fast-fire wood kiln" }));
    expect(await screen.findByText("Published Source & Printed Facts")).toBeTruthy();

    // Resolve & Run button sends resolve: true
    fireEvent.click(screen.getByRole("button", { name: "Resolve & Run" }));
    await waitFor(() =>
      expect(server.sent["POST /api/v2/design"]).toEqual({ source: fastYaml, resolve: true }),
    );

    // Inline Brick CAD 3D is active by default, skips legacy procedural geometry endpoint, and hides 2D/3D buttons
    expect(await screen.findByText(/Brick CAD 3D \(olsen-fast-fire\)/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^2D$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^3D$/ })).toBeNull();
    expect(server.log.some((entry) => entry.includes("geometry"))).toBe(false);
    await waitFor(() =>
      expect(document.querySelector(".viewer-3d-meta")?.textContent).toContain("Azimuth -130°"),
    );

    // Switch CAD model variants inline and toggle CAD Sheet / Brick CAD 3D
    fireEvent.click(screen.getByRole("button", { name: "fast-fire-anderson" }));
    expect(await screen.findByText(/Brick CAD 3D \(fast-fire-anderson\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "CAD Sheet" }));
    expect(await screen.findByAltText("Architectural cut sheet for fast-fire-anderson")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Brick CAD 3D" }));
    fireEvent.click(screen.getByRole("button", { name: "olsen-fast-fire" }));

    // Open linked schema-3 Brick-by-Brick CAD tab and test search + kind filtering
    fireEvent.click(screen.getByRole("button", { name: "Open CAD (olsen-fast-fire)" }));
    expect(await screen.findByText(/OpenCascade Brick-by-Brick Models/)).toBeTruthy();
    expect(await screen.findByText(/Solid Summary/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Kiln kind"), { target: { value: "fast_fire" } });
    fireEvent.change(screen.getByLabelText("Search Brick-by-Brick CAD"), { target: { value: "anderson" } });
    expect(screen.queryByRole("button", { name: "Olsen Fast-Fire Wood Kiln" })).toBeNull();
    expect(screen.getByRole("button", { name: "Anderson Fast-Fire Kiln" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search Brick-by-Brick CAD"), { target: { value: "zzz" } });
    expect(screen.getByText("No matching Brick-by-Brick CAD models.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search Brick-by-Brick CAD"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Kiln kind"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Olsen Fast-Fire Wood Kiln" }));

    // Go back to catalog tab and click "Design similar kiln" -> opens /designs/new on Design from Spec tab
    fireEvent.click(screen.getByRole("tab", { name: "Kiln Catalog" }));
    server.routes.set("POST /api/v2/synthesize", () =>
      json({
        name: "Synthesized Olsen",
        yaml_text: "schema: 2\nname: Synthesized Olsen\nmode: user\n",
        report: {
          id: "synthesized",
          name: "Synthesized Olsen",
          mode: "user",
          statics: null,
          heat: null,
          missing: [],
          units: {},
          steps: [],
        },
        precedents: [
          {
            kiln_id: "fast-fire",
            name: "Olsen Fast-Fire",
            similarity_score: 0.92,
            shared_traits: ["wood", "downdraft"],
            volume_m3: 0.4,
            fuel_kind: "wood",
            draft_kind: "down",
            citation: "Olsen p. 139",
          },
        ],
        design_rationale: [
          { parameter: "chamber_dimensions", value: "0.9 x 0.7 m", reason: "Sized from 350 L brief" },
        ],
        firing_summary: null,
      }),
    );
    server.routes.set("POST /api/v2/check", () =>
      json({
        id: "synthesized",
        name: "Synthesized Olsen",
        mode: "user",
        target_cone: "10",
        chambers: ["chamber"],
        roofs: ["roof"],
        fuels: ["propane"],
        missing: [],
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Design similar kiln" }));
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Design from Spec" }).getAttribute("aria-selected")).toBe("true");

    // Fill optional fields and synthesize
    fireEvent.change(screen.getByLabelText("Design name"), { target: { value: "My Synth Kiln" } });
    fireEvent.change(screen.getByLabelText("Ware stack volume (L)"), { target: { value: "400" } });
    fireEvent.change(screen.getByLabelText("Target cone"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Fuel / heat source"), { target: { value: "propane" } });
    fireEvent.change(screen.getByLabelText("Draft"), { target: { value: "downdraft" } });
    fireEvent.change(screen.getByLabelText("Atmosphere"), { target: { value: "reduction" } });
    fireEvent.change(screen.getByLabelText("Roof form"), { target: { value: "vault" } });
    fireEvent.change(screen.getByLabelText("Max outer width (m, optional)"), { target: { value: "1.2" } });
    fireEvent.change(screen.getByLabelText("Target firing hours (optional)"), { target: { value: "8" } });
    fireEvent.click(screen.getByLabelText(/Validate cold-to-cone firing/));
    fireEvent.click(screen.getByRole("button", { name: "Synthesize Kiln" }));

    expect(await screen.findByText("Nearest Published Reference Precedents")).toBeTruthy();
    expect(screen.getByText("Sizing & Material Rationale")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Load into editor" }));
    await waitFor(() =>
      expect(yaml().state.doc.toString()).toBe("schema: 2\nname: Synthesized Olsen\nmode: user\n"),
    );
  });

  it("shows an error alert in ResolvedCadPanel when CAD detail or mesh fails", async () => {
    server.routes.set("GET /api/v2/catalog", () => json([]));
    server.routes.set("GET /api/v2/resolved", () =>
      json([
        {
          id: "kawaii",
          name: "Kawaii climbing kiln (1984)",
          kind: "climbing",
          design2_id: "kawaii",
          source_count: 10,
          value_count: 90,
        },
      ]),
    );
    server.routes.set("GET /api/v2/resolved/kawaii", () =>
      json({ detail: "Kawaii CAD timed out" }, 504, "Gateway Timeout"),
    );
    server.routes.set("GET /api/v2/resolved/kawaii/mesh", () =>
      json({ detail: "Kawaii mesh failed" }, 500, "Internal Server Error"),
    );

    await app("/reference");
    fireEvent.click(await screen.findByRole("tab", { name: "Brick-by-Brick CAD (schema: 3)" }));
    expect(await screen.findByText("Kawaii CAD timed out")).toBeTruthy();
  });
});
