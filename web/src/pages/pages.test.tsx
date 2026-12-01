// The pages, through the app's own router at a URL, with the API stubbed at fetch.
import type { Build, Design, Schemas } from "@kilndesigner/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { EditorView } from "@uiw/react-codemirror";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { V2Report } from "../api";

type V2ExampleSummary = Schemas["V2ExampleSummary"];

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
  it("is on every page, with the way home and the appearance menu", async () => {
    server.routes.set("GET /api/v2/templates", () => json([]));
    server.routes.set("GET /api/designs", () => json([]));
    await app("/designs/new");
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Appearance" })).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Kilndesigner" }));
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
    expect(await screen.findByText("No designs yet. Start one from a design file (YAML).")).toBeTruthy();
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
    await app("/");
    expect(screen.getByText("Loading…")).toBeTruthy();
    const list = await screen.findByRole("list");
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      `Test kiln${shownAt(2)}`,
      `Car kiln${shownAt(3)}`,
    ]);
    expect(list.querySelector("time")?.getAttribute("datetime")).toBe(when(2));
    expect(screen.getByRole("link", { name: "Car kiln" }).getAttribute("href")).toBe("/designs/d2");
    fireEvent.click(screen.getByRole("link", { name: "Test kiln" }));
    expect(await screen.findByRole("heading", { name: "Test kiln", level: 1 })).toBeTruthy();
  });

  it("says when there are no designs yet, and starts a new one", async () => {
    server.routes.set("GET /api/designs", () => json([]));
    server.routes.set("GET /api/v2/templates", () => json([]));
    await app("/");
    expect(await screen.findByText("No designs yet. Start one from a design file (YAML).")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "New design" }));
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();
  });

  it("says why the designs couldn't be listed", async () => {
    server.routes.set("GET /api/designs", () => json({ detail: "The database is down" }, 503));
    await app("/");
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

const templates: V2ExampleSummary[] = [
  { id: "template-wood-fast-fire", name: "Wood fast-fire downdraft (template)" },
  { id: "template-gas-crossdraft", name: "Gas cross-draft, cone 10 (template)" },
];

const woodTemplateYaml = "schema: 2\nname: Wood fast-fire downdraft (template)\nmode: user\n";

/** The API taking a new design, d1, and starting its build. */
function created() {
  designD1();
  server.routes.set("GET /api/v2/templates", () => json(templates));
  server.routes.set("GET /api/v2/templates/template-wood-fast-fire", () =>
    json({ id: "template-wood-fast-fire", name: "Wood fast-fire downdraft (template)", source: woodTemplateYaml }),
  );
  server.routes.set("POST /api/designs", () => json(designAt(2), 201));
  server.routes.set("POST /api/builds/b2", () => json(build("b2", { status: "queued" }), 202));
  server.routes.set("GET /api/builds/b2", () => json(build("b2", { status: "queued" })));
}

describe("NewDesign", () => {
  it("starts from a design2 template, loads it into the YAML editor, then saves and builds it", async () => {
    created();
    await app("/designs/new");
    expect(screen.getByText("Loading…")).toBeTruthy();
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
    server.routes.set("GET /api/v2/templates", () => json({ detail: "No templates" }, 500));
    await app("/designs/new");
    expect(await screen.findByText("No templates")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/v2/templates", () => json(templates));
    server.routes.set("GET /api/v2/templates/template-gas-crossdraft", () =>
      json({ detail: "Template not found" }, 404),
    );
    await app("/designs/new");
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
    server.routes.set("GET /api/v2/templates", () => json(templates));
    await app("/designs/new");
    await screen.findByRole("button", { name: /Wood fast-fire downdraft/ });
    fireEvent.change(screen.getByLabelText("Open a design file…"), { target: { files: [] } });
    expect(screen.queryByRole("button", { name: "Save and build" })).toBeNull();
  });
});
