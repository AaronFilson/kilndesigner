// The API, as TanStack Query hooks over the generated client.
import {
  createClient,
  type Build,
  type Problem,
  type Schemas,
  type Simulation,
  type SwitchOverChart,
} from "@kilndesigner/api-client";

import type { KilnDocument, Layout } from "./design";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export const api = createClient();

/** A request the API refused. `problems` says where and why, when the design was not valid. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly problems: Problem[] = [],
  ) {
    super(message);
  }
}

function fail(response: Response, error: unknown): never {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (Array.isArray(detail)) {
    throw new ApiError(response.status, "The design is not valid", detail as Problem[]);
  }
  throw new ApiError(response.status, typeof detail === "string" ? detail : response.statusText);
}

/** A file a build wrote, by its path in the build: `plans.pdf`, `drawings/view-1.svg`. */
export const fileUrl = (key: string, name: string) =>
  `/api/builds/${key}/files/${name.split("/").map(encodeURIComponent).join("/")}`;

/** A design to save or check: the YAML (the file, or the YAML tab) or the document (the form). */
export type DesignInput = { source: string } | { document: KilnDocument };

function body(input: DesignInput) {
  return "source" in input
    ? { source: input.source }
    : { document: input.document as unknown as Record<string, unknown> };
}

/** Check a design without saving it; the result is the design both ways. */
export async function checkDesign(input: DesignInput) {
  const { data, error, response } = await api.POST("/api/designs/check", { body: body(input) });
  return data ? { ...data, document: data.document as unknown as KilnDocument } : fail(response, error);
}

export function useTemplates() {
  return useQuery({
    queryKey: ["templates"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/templates");
      return data ?? fail(response, error);
    },
  });
}

export function useLibrary() {
  return useQuery({
    queryKey: ["library"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/library");
      return data ?? fail(response, error);
    },
  });
}

export function useDesigns() {
  return useQuery({
    queryKey: ["designs"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/designs");
      return data ?? fail(response, error);
    },
  });
}

export function useDesign(id: string) {
  return useQuery({
    queryKey: ["designs", id],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/designs/{design_id}", {
        params: { path: { design_id: id } },
      });
      return data ?? fail(response, error);
    },
  });
}

export function useCreateDesign() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (input: DesignInput) => {
      const { data, error, response } = await api.POST("/api/designs", { body: body(input) });
      return data ?? fail(response, error);
    },
    onSuccess: (design) => {
      client.setQueryData(["designs", design.id], design);
      void client.invalidateQueries({ queryKey: ["designs"], exact: true });
    },
  });
}

export function useSaveVersion(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (input: DesignInput) => {
      const { data, error, response } = await api.POST("/api/designs/{design_id}/versions", {
        params: { path: { design_id: id } },
        body: body(input),
      });
      return data ?? fail(response, error);
    },
    onSuccess: (design) => {
      client.setQueryData(["designs", id], design);
      void client.invalidateQueries({ queryKey: ["designs"], exact: true });
    },
  });
}

export function useDeleteDesign() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const { error, response } = await api.DELETE("/api/designs/{design_id}", {
        params: { path: { design_id: id } },
      });
      if (!response.ok) fail(response, error);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["designs"] }),
  });
}

const finished = (build: Build | null | undefined) =>
  build != null && (build.status === "done" || build.status === "failed");

/** A build, polled while it runs. `null` means it has not been started. */
export function useBuild(key: string, enabled = true) {
  return useQuery({
    queryKey: ["builds", key],
    enabled,
    queryFn: async (): Promise<Build | null> => {
      const { data, error, response } = await api.GET("/api/builds/{key}", {
        params: { path: { key } },
      });
      if (response.status === 404) return null;
      return data ?? fail(response, error);
    },
    refetchInterval: (query) =>
      query.state.data === null || finished(query.state.data) ? false : 1000,
  });
}

export function useStartBuild() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/builds/{key}", {
        params: { path: { key } },
      });
      return data ?? fail(response, error);
    },
    onSuccess: (build) => client.setQueryData(["builds", build.key], build),
  });
}

/** Where a build put each port, and each wall's frame; undefined for a build without one. */
export function useLayout(build: Build | null | undefined) {
  return useQuery({
    queryKey: ["layouts", build?.key],
    enabled: build?.status === "done" && build.files.includes("layout.json"),
    staleTime: Infinity, // a build never changes
    queryFn: async () => {
      const response = await fetch(fileUrl(build?.key ?? "", "layout.json"));
      if (!response.ok) throw new ApiError(response.status, response.statusText);
      return (await response.json()) as Layout;
    },
  });
}

const settled = (sim: Simulation | null | undefined) =>
  sim != null && (sim.status === "done" || sim.status === "failed");

/** A simulated firing of a design version, polled while it runs. `null`: not started. */
export function useSimulation(key: string) {
  return useQuery({
    queryKey: ["simulations", key],
    queryFn: async (): Promise<Simulation | null> => {
      const { data, error, response } = await api.GET("/api/simulations/{key}", {
        params: { path: { key } },
      });
      if (response.status === 404) return null;
      return data ?? fail(response, error);
    },
    refetchInterval: (query) => (query.state.data === null || settled(query.state.data) ? false : 1000),
  });
}

export function useStartSimulation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/simulations/{key}", {
        params: { path: { key } },
      });
      return data ?? fail(response, error);
    },
    onSuccess: (sim) => client.setQueryData(["simulations", sim.key], sim),
  });
}

/** A slow firing over a time the user chooses (`kilndesigner slow`), worked out on request. */
export function useSlowFiring() {
  return useMutation({
    mutationFn: async ({ key, time, soak }: { key: string; time: string; soak: string }) => {
      const { data, error, response } = await api.POST("/api/simulations/{key}/slow", {
        params: { path: { key } },
        body: { time, soak },
      });
      return data ?? fail(response, error);
    },
  });
}

/** A finished firing's results: its summary, its series, the walls' heatmap and, for a hybrid, the
 * switch-over chart (null when the kiln has none). A finished run never changes. */
export function useFiring(key: string) {
  const path = { params: { path: { key } } };
  const result = useQuery({
    queryKey: ["firing", key, "result"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/simulations/{key}/result", path);
      return data ?? fail(response, error);
    },
  });
  const series = useQuery({
    queryKey: ["firing", key, "series"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/simulations/{key}/series", {
        params: { path: { key }, query: { max_points: 400 } },
      });
      return data ?? fail(response, error);
    },
  });
  const heatmap = useQuery({
    queryKey: ["firing", key, "heatmap"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/simulations/{key}/heatmap", {
        params: { path: { key }, query: { max_times: 120 } },
      });
      return data ?? fail(response, error);
    },
  });
  const switchover = useQuery({
    queryKey: ["firing", key, "switchover"],
    staleTime: Infinity,
    queryFn: async (): Promise<SwitchOverChart | null> => {
      const { data, error, response } = await api.GET("/api/simulations/{key}/switchover", path);
      if (response.status === 404) return null;
      return data ?? fail(response, error);
    },
  });
  return { result, series, heatmap, switchover };
}

/** Whether a build has a report to load: one that finished and wrote it. */
export function hasReport(build: Build): boolean {
  return build.status === "done" && build.files.includes("report.json");
}

export function useReport(build: Build) {
  return useQuery({
    queryKey: ["reports", build.key],
    enabled: hasReport(build),
    staleTime: Infinity, // a build never changes
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/builds/{key}/report", {
        params: { path: { key: build.key } },
      });
      return data ?? fail(response, error);
    },
  });
}

export interface V2MissingField {
  path: string;
  reason: string;
}

export interface V2Step {
  name: string;
  value: string;
  formula?: string | null;
  inputs?: Record<string, string>;
  reference?: string | null;
  note?: string | null;
}

export interface V2Band {
  lo: number | null;
  hi: number | null;
  nominal: number | null;
}

export interface V2StaticsReport {
  kind: string;
  stands: Record<string, boolean | null>;
  all_stand: boolean | null;
  numbers: Record<string, number>;
  bands: Record<string, V2Band>;
  units: Record<string, string>;
  missing: V2MissingField[];
  steps: V2Step[];
}

export interface V2HeatReport {
  kind: string;
  completed: boolean | null;
  message: string;
  numbers: Record<string, number>;
  bands: Record<string, V2Band>;
  units: Record<string, string>;
  missing: V2MissingField[];
  steps: V2Step[];
}

export interface V2Report {
  id: string;
  name: string;
  mode: string;
  statics: V2StaticsReport | null;
  heat: V2HeatReport | null;
  missing: V2MissingField[];
  units: Record<string, string>;
  steps: V2Step[];
}

export type V2ExampleSummary = Schemas["V2ExampleSummary"];
export type V2ExampleDetail = Schemas["V2ExampleDetail"];
export type V2CheckResponse = Schemas["V2CheckResponse"];
export type V2FiringSummary = Schemas["V2FiringSummary"];
export type V2FiringPoint = Schemas["V2FiringPoint"];
export type V2DesignInput = { source: string } | { document: Record<string, unknown> };
export type V2DesignRequestInput = V2DesignInput & {
  run_firing?: boolean;
  firing_limit_s?: number | null;
};

/** User-mode kiln templates in ``examples/design2/`` (template-*.yaml). */
export function useV2Templates() {
  return useQuery({
    queryKey: ["v2", "templates"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v2/templates");
      return data ?? fail(response, error);
    },
  });
}

/** Fetch a design2 template's YAML source from ``examples/design2/``. */
export async function fetchV2Template(templateId: string): Promise<V2ExampleDetail> {
  const { data, error, response } = await api.GET("/api/v2/templates/{template_id}", {
    params: { path: { template_id: templateId } },
  });
  return data ?? fail(response, error);
}

/** Whether a build has a schema-2 V2Report JSON file ready to load. */
export function hasV2Report(build: Build | null | undefined): boolean {
  return build?.status === "done" && build.files.includes("v2-report.json");
}

/** Load the saved ``v2-report.json`` for a completed schema-2 build. */
export function useV2BuildReport(build: Build | null | undefined) {
  return useQuery({
    queryKey: ["v2", "build-report", build?.key],
    enabled: hasV2Report(build),
    staleTime: Infinity,
    queryFn: async (): Promise<V2Report> => {
      const { data, error, response } = await api.GET("/api/builds/{key}/v2-report", {
        params: { path: { key: build?.key ?? "" } },
      });
      return data ? (data as unknown as V2Report) : fail(response, error);
    },
  });
}

/** A finished Engine v2 firing's summary and thinned time-series from Parquet. */
export function useV2Firing(key: string, enabled = true) {
  const result = useQuery({
    queryKey: ["v2", "firing", key, "result"],
    enabled,
    staleTime: Infinity,
    queryFn: async (): Promise<V2FiringSummary> => {
      const { data, error, response } = await api.GET("/api/simulations/{key}/v2/result", {
        params: { path: { key } },
      });
      return data ?? fail(response, error);
    },
  });
  const series = useQuery({
    queryKey: ["v2", "firing", key, "series"],
    enabled,
    staleTime: Infinity,
    queryFn: async (): Promise<V2FiringPoint[]> => {
      const { data, error, response } = await api.GET("/api/simulations/{key}/v2/series", {
        params: { path: { key }, query: { max_points: 400 } },
      });
      return data ?? fail(response, error);
    },
  });
  return { result, series };
}

/** Reference kilns in ``examples/design2/`` (mode: reference). */
export function useV2Examples() {
  return useQuery({
    queryKey: ["v2", "examples"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v2/examples");
      return data ?? fail(response, error);
    },
  });
}

/** Fetch a reference kiln's YAML source from ``examples/design2/``. */
export async function fetchV2Example(exampleId: string): Promise<V2ExampleDetail> {
  const { data, error, response } = await api.GET("/api/v2/examples/{example_id}", {
    params: { path: { example_id: exampleId } },
  });
  return data ?? fail(response, error);
}

/** Validate an ADR 0018 (design2) design and return its resolved summary. */
export async function checkV2Design(input: V2DesignInput): Promise<V2CheckResponse> {
  const { data, error, response } = await api.POST("/api/v2/check", { body: input });
  return data ?? fail(response, error);
}

/** Validate an ADR 0018 (design2) design and run engine v2 statics and heat. */
export function useV2Design() {
  return useMutation({
    mutationFn: async (input: V2DesignRequestInput): Promise<V2Report> => {
      const { data, error, response } = await api.POST("/api/v2/design", {
        body: input as unknown as Schemas["V2DesignRequest"],
      });
      return data ? (data as unknown as V2Report) : fail(response, error);
    },
  });
}
