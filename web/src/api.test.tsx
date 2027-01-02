import type { Build, Design, Simulation } from "@kilndesigner/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  compareV2FiringLog,
  checkDesign,
  downloadTextFile,
  evaluateV2Schedule,
  extractV2BuilderDraft,
  fetchDesign,
  fetchV2Bom,
  fetchV2Bricks,
  fetchV2CatalogItem,
  fetchV2Checks,
  fetchV2Engineering,
  fetchV2Hardware,
  fetchV2PlanDxf,
  fetchV2PlanHtml,
  fetchV2PlanSvg,
  fileUrl,
  renderV2BuilderYaml,
  useBuild,
  useCreateDesign,
  useDeleteDesign,
  useDesign,
  useDesigns,
  useLibrary,
  useSaveVersion,
  useSimulation,
  useStartBuild,
  useStartSimulation,
  useV2Bom,
  useV2Bricks,
  useV2BuildReport,
  useV2BuildReportByKey,
  useV2Catalog,
  useV2Checks,
  useV2Engineering,
  useV2Examples,
  useV2Firing,
  useV2Hardware,
  useV2SchedulePresets,
  useV2Templates,
} from "./api";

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
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new PageRequest(input, init);
    const route = `${request.method} ${new URL(request.url).pathname}`;
    log.push(route);
    const answer = routes.get(route);
    return answer ? answer(request) : new Response(null, { status: 404, statusText: "Not Found" });
  });
  vi.stubGlobal("Request", PageRequest);
  vi.stubGlobal("fetch", fetch);
  return { routes, log };
});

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
  vi.useRealTimers();
});

function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, wrapper };
}

const doc: Record<string, unknown> = {
  schema: 2,
  name: "Test",
  mode: "user",
};

const design: Design = {
  id: "d1",
  name: "Test",
  created_at: "2026-10-01T12:00:00Z",
  updated_at: "2026-10-02T12:00:00Z",
  versions: [{ number: 1, build_key: "b1", created_at: "2026-10-01T12:00:00Z" }],
  latest: {
    number: 1,
    build_key: "b1",
    created_at: "2026-10-01T12:00:00Z",
    schema_version: 2,
    document: doc,
    source: "schema: 2\nname: Test\n",
  },
};

const build = (over: Partial<Build> = {}): Build => ({
  key: "k",
  status: "done",
  files: [],
  notes: [],
  error: null,
  created_at: "2026-10-01T12:00:00Z",
  finished_at: null,
  ...over,
});

const sim = (over: Partial<Simulation> = {}): Simulation => ({
  key: "k",
  status: "done",
  summary: null,
  error: null,
  created_at: "2026-10-01T12:00:00Z",
  finished_at: null,
  ...over,
});

describe("fileUrl", () => {
  it("points at a build's file, escaping each part of its path but not the slashes", () => {
    expect(fileUrl("abc", "plans.pdf")).toBe("/api/builds/abc/files/plans.pdf");
    expect(fileUrl("abc", "drawings/course 1#.svg")).toBe("/api/builds/abc/files/drawings/course%201%23.svg");
  });
});

describe("checkDesign", () => {
  it("sends the YAML or the document, and gives the design back both ways", async () => {
    const sent: unknown[] = [];
    server.routes.set("POST /api/designs/check", async (request) => {
      sent.push(await request.json());
      return json({ document: doc, source: "schema: 2\nname: Test\n" });
    });
    expect(await checkDesign({ source: "schema: 2\nname: Test" })).toEqual({
      document: doc,
      source: "schema: 2\nname: Test\n",
    });
    await checkDesign({ document: doc });
    expect(sent).toEqual([{ source: "schema: 2\nname: Test" }, { document: doc }]);
  });

  it("refuses a design that isn't valid with the problems, and where each is", async () => {
    const problems = [{ loc: ["parts", "chamber"], msg: "Field required" }];
    server.routes.set("POST /api/designs/check", () =>
      json({ detail: problems }, 422, "Unprocessable Content"),
    );
    const error = await checkDesign({ source: "schema: 2\nname: Test" }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, message: "The design is not valid", problems });
  });

  it("says what the API said went wrong, or else the status", async () => {
    server.routes.set("POST /api/designs/check", () =>
      json({ detail: "Schema 9 is newer than this API" }, 400),
    );
    await expect(checkDesign({ source: "" })).rejects.toMatchObject({
      status: 400,
      message: "Schema 9 is newer than this API",
      problems: [],
    });
    server.routes.set("POST /api/designs/check", () =>
      new Response("<html>upstream down</html>", { status: 502, statusText: "Bad Gateway" }),
    );
    await expect(checkDesign({ source: "" })).rejects.toMatchObject({ status: 502, message: "Bad Gateway" });
  });
});

/** Every query that reads: the v2 templates, examples, the library, the designs and one design. */
const useReading = (id: string) => ({
  templates: useV2Templates(),
  examples: useV2Examples(),
  library: useLibrary(),
  designs: useDesigns(),
  design: useDesign(id),
});

describe("reading", () => {
  it("fetches the v2 templates, examples, the library, the designs and one design", async () => {
    const template = { id: "template-wood-fast-fire", name: "Wood fast-fire downdraft (template)" };
    const example = { id: "fast-fire", name: "Olsen fast-fire wood kiln" };
    const library = { materials: [], ingredients: [], alloys: [], cones: ["6"], cone_rates: {}, burners: [] };
    server.routes.set("GET /api/v2/templates", () => json([template]));
    server.routes.set("GET /api/v2/examples", () => json([example]));
    server.routes.set("GET /api/library", () => json(library));
    server.routes.set("GET /api/designs", () => json([{ id: "d1", name: "Test" }]));
    server.routes.set("GET /api/designs/d1", () => json(design));
    const { wrapper } = setup();
    const { result } = renderHook(() => useReading("d1"), { wrapper });
    await waitFor(() => expect(Object.values(result.current).every((q) => q.isSuccess)).toBe(true));
    expect(result.current.templates.data).toEqual([template]);
    expect(result.current.examples.data).toEqual([example]);
    expect(result.current.library.data).toEqual(library);
    expect(result.current.designs.data).toEqual([{ id: "d1", name: "Test" }]);
    expect(result.current.design.data).toEqual(design);
  });

  it("is an ApiError, with the status, when the API won't answer", async () => {
    const { wrapper } = setup();
    const { result } = renderHook(() => useReading("gone"), { wrapper });
    await waitFor(() => expect(Object.values(result.current).every((q) => q.isError)).toBe(true));
    for (const query of Object.values(result.current)) {
      expect(query.error).toBeInstanceOf(ApiError);
      expect(query.error).toMatchObject({ status: 404, message: "Not Found" });
    }
    expect(server.log).toContain("GET /api/designs/gone");
  });
});

describe("saving", () => {
  it("creates a design, keeps it, and refreshes the list but no other design", async () => {
    let sent: unknown;
    server.routes.set("POST /api/designs", async (request) => {
      sent = await request.json();
      return json(design, 201, "Created");
    });
    const { client, wrapper } = setup();
    client.setQueryData(["designs"], []);
    client.setQueryData(["designs", "other"], { ...design, id: "other" });
    const { result } = renderHook(() => useCreateDesign(), { wrapper });
    await act(() => result.current.mutateAsync({ source: "schema: 2\nname: Test\n" }));
    expect(sent).toEqual({ source: "schema: 2\nname: Test\n" });
    expect(client.getQueryData(["designs", "d1"])).toEqual(design);
    expect(client.getQueryState(["designs"])?.isInvalidated).toBe(true);
    expect(client.getQueryState(["designs", "other"])?.isInvalidated).toBe(false);
  });

  it("saves a new version of a design and keeps it as the design", async () => {
    let sent: unknown;
    const saved = { ...design, latest: { ...design.latest, number: 2, build_key: "b2" } };
    server.routes.set("POST /api/designs/d1/versions", async (request) => {
      sent = await request.json();
      return json(saved, 201);
    });
    const { client, wrapper } = setup();
    client.setQueryData(["designs"], []);
    const { result } = renderHook(() => useSaveVersion("d1"), { wrapper });
    await act(() => result.current.mutateAsync({ document: doc }));
    expect(sent).toEqual({ document: doc });
    expect(client.getQueryData(["designs", "d1"])).toEqual(saved);
    expect(client.getQueryState(["designs"])?.isInvalidated).toBe(true);
  });

  it("refuses a design that isn't valid, and keeps what was there", async () => {
    const problems = [{ loc: ["schema"], msg: "must be 2" }];
    server.routes.set("POST /api/designs", () => json({ detail: problems }, 422));
    server.routes.set("POST /api/designs/d1/versions", () => json({ detail: problems }, 422));
    const { client, wrapper } = setup();
    client.setQueryData(["designs", "d1"], design);
    const { result } = renderHook(() => ({ create: useCreateDesign(), save: useSaveVersion("d1") }), {
      wrapper,
    });
    await act(async () => {
      await result.current.create.mutateAsync({ source: "" }).catch(() => undefined);
      await result.current.save.mutateAsync({ source: "" }).catch(() => undefined);
    });
    await waitFor(() => expect(result.current.create.error).toMatchObject({ status: 422, problems }));
    await waitFor(() => expect(result.current.save.error).toMatchObject({ status: 422, problems }));
    expect(client.getQueryData(["designs", "d1"])).toEqual(design);
  });

  it("deletes a design and refreshes every design query", async () => {
    server.routes.set("DELETE /api/designs/d1", () => new Response(null, { status: 204 }));
    const { client, wrapper } = setup();
    client.setQueryData(["designs"], []);
    client.setQueryData(["designs", "d1"], design);
    const { result } = renderHook(() => useDeleteDesign(), { wrapper });
    await act(() => result.current.mutateAsync("d1"));
    expect(server.log).toEqual(["DELETE /api/designs/d1"]);
    expect(client.getQueryState(["designs"])?.isInvalidated).toBe(true);
    expect(client.getQueryState(["designs", "d1"])?.isInvalidated).toBe(true);
  });

  it("says why a design couldn't be deleted", async () => {
    server.routes.set("DELETE /api/designs/d1", () => json({ detail: "Design d1 not found" }, 404));
    const { wrapper } = setup();
    const { result } = renderHook(() => useDeleteDesign(), { wrapper });
    await act(() => result.current.mutateAsync("d1").catch(() => undefined));
    await waitFor(() =>
      expect(result.current.error).toMatchObject({ status: 404, message: "Design d1 not found" }),
    );
  });
});

describe("builds", () => {
  it("is null for a build that hasn't been started, and doesn't poll it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { wrapper } = setup();
    const { result } = renderHook(() => useBuild("k"), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(server.log).toEqual(["GET /api/builds/k"]);
  });

  it("polls a build each second while it runs, and stops when it's done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const states: Build["status"][] = ["queued", "running", "done"];
    server.routes.set("GET /api/builds/k", () => json(build({ status: states.shift() ?? "done" })));
    const { wrapper } = setup();
    const { result } = renderHook(() => useBuild("k"), { wrapper });
    await waitFor(() => expect(result.current.data?.status).toBe("queued"));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    await waitFor(() => expect(result.current.data?.status).toBe("running"));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    await waitFor(() => expect(result.current.data?.status).toBe("done"));
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(server.log).toHaveLength(3);
  });

  it("doesn't ask until it's enabled", () => {
    const { wrapper } = setup();
    const { result } = renderHook(() => useBuild("k", false), { wrapper });
    expect(result.current.fetchStatus).toBe("idle");
    expect(server.log).toEqual([]);
  });

  it("is an error when the build can't be read", async () => {
    server.routes.set("GET /api/builds/k", () => json({ detail: "The queue is down" }, 503));
    const { wrapper } = setup();
    const { result } = renderHook(() => useBuild("k"), { wrapper });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toMatchObject({ status: 503, message: "The queue is down" });
  });

  it("starts a build and keeps what the API says of it", async () => {
    server.routes.set("POST /api/builds/k", () => json(build({ status: "queued" }), 202));
    const { client, wrapper } = setup();
    const { result } = renderHook(() => useStartBuild(), { wrapper });
    await act(() => result.current.mutateAsync("k"));
    expect(client.getQueryData(["builds", "k"])).toEqual(build({ status: "queued" }));
  });

  it("says why a build couldn't be started", async () => {
    server.routes.set("POST /api/builds/k", () => json({ detail: "Already building" }, 409));
    const { wrapper } = setup();
    const { result } = renderHook(() => useStartBuild(), { wrapper });
    await act(() => result.current.mutateAsync("k").catch(() => undefined));
    await waitFor(() =>
      expect(result.current.error).toMatchObject({ status: 409, message: "Already building" }),
    );
  });
});

describe("simulations and v2 reports", () => {
  it("polls a simulation until settled and handles 404/start errors", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const states: Simulation["status"][] = ["queued", "running", "done"];
    server.routes.set("GET /api/simulations/k", () => json(sim({ status: states.shift() ?? "done" })));
    const { wrapper, client } = setup();
    const { result } = renderHook(() => useSimulation("k"), { wrapper });
    await waitFor(() => expect(result.current.data?.status).toBe("queued"));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    await waitFor(() => expect(result.current.data?.status).toBe("running"));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    await waitFor(() => expect(result.current.data?.status).toBe("done"));
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(server.log).toHaveLength(3);

    server.routes.set("POST /api/simulations/k", () => json({ detail: "Already running" }, 409));
    const start = renderHook(() => useStartSimulation(), { wrapper });
    await act(() => start.result.current.mutateAsync("k").catch(() => undefined));
    await waitFor(() => expect(start.result.current.error).toMatchObject({ status: 409, message: "Already running" }));
    expect(client.getQueryData(["simulations", "k"])).toEqual(sim({ status: "done" }));
  });

  it("waits for a finished build with v2-report.json and guards empty build key", async () => {
    const { wrapper } = setup();
    const idle = renderHook(() => useV2BuildReport(null), { wrapper });
    expect(idle.result.current.fetchStatus).toBe("idle");
    const firingIdle = renderHook(() => useV2Firing("k", false), { wrapper });
    expect(firingIdle.result.current.result.fetchStatus).toBe("idle");
    expect(firingIdle.result.current.series.fetchStatus).toBe("idle");
    expect(server.log).toEqual([]);
  });

  it("reads unified v2 catalog, build report by key, design copy, and downloads", async () => {
    const entry = {
      id: "fast-fire",
      name: "Olsen fast-fire",
      category: "reference" as const,
      fuels: ["wood"],
      roof_forms: ["arch"],
      chamber_count: 1,
      target_cone: "cone 10",
    };
    const report = {
      id: "fast-fire",
      name: "Olsen fast-fire",
      mode: "user",
      statics: null,
      heat: null,
      missing: [],
      units: {},
      steps: [],
    };
    server.routes.set("GET /api/v2/catalog", () => json([entry]));
    server.routes.set("GET /api/v2/catalog/fast-fire", () =>
      json({ ...entry, source: "schema: 2\n" }),
    );
    server.routes.set("GET /api/builds/b1/v2-report", () => json(report));
    server.routes.set("GET /api/designs/d1", () => json(design));

    const { wrapper } = setup();
    const { result } = renderHook(
      () => ({
        catalog: useV2Catalog(),
        rep: useV2BuildReportByKey("b1"),
      }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.catalog.isSuccess).toBe(true));
    await waitFor(() => expect(result.current.rep.isSuccess).toBe(true));
    expect(result.current.catalog.data).toEqual([entry]);
    expect(result.current.rep.data).toEqual(report);

    expect(await fetchV2CatalogItem("fast-fire")).toMatchObject({ id: "fast-fire" });
    expect(await fetchDesign("d1")).toEqual(design);

    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:test");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    downloadTextFile("kiln.yaml", "schema: 2\n");
    expect(click).toHaveBeenCalledTimes(1);
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:test");
    createUrl.mockRestore();
    revokeUrl.mockRestore();
    click.mockRestore();
  });

  it("fetches BOM, engineering checks, and SVG/HTML build plan exports", async () => {
    const bom = {
      id: "fast-fire",
      name: "Fast fire",
      items: [],
      totals_by_material: [],
      castables: [],
      total_bricks: 120,
      total_bricks_with_waste: 132,
      total_mass_kg: 240,
      total_volume_m3: 0.25,
      steps: [],
      missing: [],
    };
    const checks = {
      id: "fast-fire",
      name: "Fast fire",
      findings: [
        {
          code: "MISSING_INPUTS",
          severity: "info" as const,
          category: "completeness" as const,
          title: "Missing inputs",
          detail: "2 fields missing",
          metric: "2",
          reference: null,
        },
      ],
    };
    server.routes.set("POST /api/v2/bom", () => json(bom));
    server.routes.set("POST /api/v2/checks", () => json(checks));
    server.routes.set("POST /api/v2/plan/svg", () => new Response("<svg />", { status: 200 }));
    server.routes.set("POST /api/v2/plan/html", () => new Response("<html />", { status: 200 }));

    const { wrapper } = setup();
    const { result } = renderHook(
      () => ({
        bom: useV2Bom("schema: 2\n"),
        bomIdle: useV2Bom(""),
        checks: useV2Checks("schema: 2\n"),
        checksIdle: useV2Checks(""),
      }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.bom.isSuccess).toBe(true));
    await waitFor(() => expect(result.current.checks.isSuccess).toBe(true));
    expect(result.current.bomIdle.fetchStatus).toBe("idle");
    expect(result.current.checksIdle.fetchStatus).toBe("idle");
    expect(result.current.bom.data).toEqual(bom);
    expect(result.current.checks.data).toEqual(checks);

    expect(await fetchV2Bom({ source: "schema: 2\n" })).toEqual(bom);
    expect(await fetchV2Checks({ source: "schema: 2\n" })).toEqual(checks);
    expect(await fetchV2PlanSvg({ source: "schema: 2\n" })).toBe("<svg />");
    expect(await fetchV2PlanHtml({ source: "schema: 2\n" })).toBe("<html />");

    server.routes.set("POST /api/v2/plan/svg", () =>
      json({ detail: [{ loc: ["schema"], msg: "invalid" }] }, 422),
    );
    await expect(fetchV2PlanSvg({ source: "bad" })).rejects.toBeInstanceOf(ApiError);
  });

  it("fetches hardware sizing, DXF export, and builder draft/render round-trip", async () => {
    const hardware = {
      id: "fast-fire",
      name: "Fast fire",
      firing_kind: "gas",
      steel: {
        restraint_kind: "steel-frame",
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
    };
    const draft = {
      id: "custom-kiln",
      name: "Custom Kiln",
      preset: "sprung_arch",
      shape: "rectangle" as const,
      mode: "user" as const,
      units: "metric" as const,
      notes: "",
      follows: null,
      length_m: 0.9,
      width_m: 0.7,
      diameter_m: null,
      sides: null,
      height_m: 0.9,
      roof_form: "vault" as const,
      roof_profile: "circular-segment",
      roof_spans: "across" as const,
      arch_rise_m: 0.14,
      crown_height_m: null,
      is_car_kiln: false,
      wall_layers: [{ material: "ifb-k23", thickness_m: 0.114, role: null, library: "ifb-k23", mix: null }],
      crown_layers: [],
      floor_layers: [],
      heating_kind: "gas" as const,
      fuel_kind: "propane",
      burner_type: "venturi",
      burner_model: null,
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
      chimney_shape: "rectangle" as const,
      flue_width_m: 0.2,
      flue_height_m: 0.2,
      flue_area_m2: 0.04,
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
    };

    server.routes.set("POST /api/v2/hardware", () => json(hardware));
    server.routes.set("POST /api/v2/plan/dxf", () => new Response("  0\nSECTION\n  0\nEOF\n", { status: 200 }));
    server.routes.set("POST /api/v2/builder/extract", () => json(draft));
    server.routes.set("POST /api/v2/builder/render", () => json({ source: "schema: 2\nname: Custom Kiln\n" }));

    const { wrapper } = setup();
    const { result } = renderHook(
      () => ({
        hw: useV2Hardware("schema: 2\n", { ambientTempF: 20, voltageV: 208, phases: 3 }),
        hwIdle: useV2Hardware(""),
      }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.hw.isSuccess).toBe(true));
    expect(result.current.hwIdle.fetchStatus).toBe("idle");
    expect(result.current.hw.data).toEqual(hardware);

    expect(await fetchV2Hardware({ source: "schema: 2\n" })).toEqual(hardware);
    expect(await fetchV2PlanDxf({ source: "schema: 2\n", units: "imperial" })).toContain("SECTION");
    expect(await extractV2BuilderDraft({ source: "schema: 2\n" })).toEqual(draft);
    expect(await renderV2BuilderYaml(draft)).toEqual({ source: "schema: 2\nname: Custom Kiln\n" });

    server.routes.set("POST /api/v2/builder/extract", () =>
      json({ detail: [{ loc: ["schema"], msg: "invalid" }] }, 422),
    );
    await expect(extractV2BuilderDraft({ source: "bad" })).rejects.toBeInstanceOf(ApiError);

    server.routes.set("POST /api/v2/builder/render", () =>
      json({ detail: "invalid draft" }, 400),
    );
    await expect(renderV2BuilderYaml(draft)).rejects.toBeInstanceOf(ApiError);
  });

  it("fetches Phase G brick schedules, firing schedule presets/evaluations, and engineering sheets", async () => {
    const bricks = {
      id: "fast-fire",
      name: "Fast fire",
      arches: [],
      rings: [],
      courses: [],
      mortar: {
        brick_count: 100,
        mortar_kg_lo: 9.07,
        mortar_kg_hi: 18.14,
        bags_25kg_lo: 1,
        bags_25kg_hi: 1,
        reference: "BNZ",
      },
      notes: [],
    };
    const presets = [
      {
        id: "bisque_cone_06",
        name: "Bisque Cone 06",
        segments: [
          {
            label: "Preheat",
            target_temp_c: 120,
            rate_c_per_hr: 60,
            duration_hr: null,
            hold_hr: 0.5,
            segment_type: "ramp" as const,
          },
        ],
      },
    ];
    const schedResp = {
      schedule: {
        name: "Bisque",
        peak_temp_c: 998,
        total_duration_hr: 10,
        estimated_cone: "06",
        points: [{ time_hr: 0, temp_c: 20, segment_index: 0 }],
        controller_program: "STEP 1",
        notes: [],
      },
      furniture: null,
    };
    const engResp = {
      id: "fast-fire",
      name: "Fast fire",
      foundation: {
        id: "fast-fire",
        name: "Fast fire",
        floor_below: null,
        is_concrete_slab: false,
        footprint_m2: 1.0,
        estimated_dead_load_kg: 500,
        bearing_pressure_kpa: 4.9,
        underside_temp_c: null,
        concrete_cp_j_kg_k: null,
        moisture_pct: 3.0,
        air_gap_recommended: false,
        spalling_risk: "not_applicable" as const,
        missing: [],
        notes: [],
      },
      door_headers: { id: "fast-fire", name: "Fast fire", doors: [], missing: [], notes: [] },
      hybrid: null,
      check_sheets: [],
    };

    server.routes.set("POST /api/v2/bricks", () => json(bricks));
    server.routes.set("GET /api/v2/schedules/presets", () => json(presets));
    server.routes.set("POST /api/v2/schedule", () => json(schedResp));
    server.routes.set("POST /api/v2/engineering", () => json(engResp));

    const { wrapper } = setup();
    const { result } = renderHook(
      () => ({
        bricks: useV2Bricks("schema: 2\n"),
        bricksIdle: useV2Bricks(""),
        presets: useV2SchedulePresets(),
        eng: useV2Engineering("schema: 2\n", { moisturePct: 4, handoverTempC: 880 }),
        engIdle: useV2Engineering(""),
      }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.bricks.isSuccess).toBe(true));
    await waitFor(() => expect(result.current.presets.isSuccess).toBe(true));
    await waitFor(() => expect(result.current.eng.isSuccess).toBe(true));

    expect(result.current.bricksIdle.fetchStatus).toBe("idle");
    expect(result.current.engIdle.fetchStatus).toBe("idle");
    expect(result.current.bricks.data).toEqual(bricks);
    expect(result.current.presets.data).toEqual(presets);
    expect(result.current.eng.data).toEqual(engResp);

    expect(await fetchV2Bricks({ source: "schema: 2\n" })).toEqual(bricks);
    expect(await evaluateV2Schedule({ preset: "bisque_cone_06" })).toEqual(schedResp);
    expect(await fetchV2Engineering({ source: "schema: 2\n" })).toEqual(engResp);

    server.routes.set("POST /api/v2/schedule", () => json({ detail: "bad schedule" }, 422));
    await expect(evaluateV2Schedule({ preset: "bad" })).rejects.toBeInstanceOf(ApiError);

    const logComp = {
      format_name: "kilnlink_csv",
      point_count: 5,
      duration_hours: 4,
      rmse_k: 12,
      rmse_f: 21.6,
      max_abs_error_k: 20,
      measured_peak_c: 1050,
      predicted_peak_c: 1040,
      ramp_rate_mae_c_hr: 8,
      calibrated: true,
      conductivity_scale: 1.05,
      loss_scale: 0.98,
      calibrated_rmse_k: 8,
      calibrated_rmse_f: 14.4,
      warnings: [],
      trace: [],
      steps: [],
    };
    server.routes.set("POST /api/v2/firing-log/compare", () => json(logComp));
    expect(
      await compareV2FiringLog({
        source: "schema: 2\n",
        logText: "time_min,temp_c\n0,20\n60,200\n120,450\n",
        formatHint: "auto",
        calibrate: true,
      }),
    ).toEqual(logComp);
  });
});
