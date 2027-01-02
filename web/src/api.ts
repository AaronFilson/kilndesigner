// The API, as TanStack Query hooks over the generated client.
import {
  createClient,
  type Build,
  type Design,
  type Problem,
  type Schemas,
  type Simulation,
  type V2ArchBrickSchedule,
  type V2BomResponse,
  type V2BrickScheduleResponse,
  type V2BuilderDraft,
  type V2BuilderRenderResponse,
  type V2BuilderWallLayer,
  type V2CatalogDetail,
  type V2CatalogEntry,
  type V2CheckFinding,
  type V2CheckResponse,
  type V2CheckSheet,
  type V2ChecksResponse,
  type V2CourseLayout,
  type V2DesignRationaleItem,
  type V2DoorHeaderAnalysis,
  type V2DoorHeaderItem,
  type V2ElectricSizing,
  type V2EngineeringResponse,
  type V2ExampleDetail,
  type V2ExampleSummary,
  type V2FiringPoint,
  type V2FiringSchedule,
  type V2FiringSummary,
  type V2FoundationAnalysis,
  type V2FurnitureLayout,
  type V2GasSupplySizing,
  type V2GeometryPreview,
  type V2HardwareResponse,
  type V2HybridFiringAnalysis,
  type V2MortarEstimate,
  type V2ReferenceFact,
  type V2ReferenceFactsResponse,
  type V2ReferencePrecedent,
  type V2ResolvedBomResponse,
  type V2ResolvedCadRequest,
  type V2ResolvedCadResponse,
  type V2ResolvedDetailResponse,
  type V2ResolvedMeshResponse,
  type V2ResolvedPartMesh,
  type V2ResolvedSummary,
  type V2RingBrickSchedule,
  type V2SchedulePreset,
  type V2ScheduleResponse,
  type V2ScheduleSegment,
  type V2SteelBandSizing,
  type V2SteelSizing,
  type V2SynthesizeRequest,
  type V2SynthesizeResolvedResponse,
  type V2SynthesizeResponse,
} from "@kilndesigner/api-client";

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

/**
 * Whether the API refused because nobody is signed in (its "sign in required", routes.py
 * `_require_actor`). A wrong password is a 401 too, with its own message, and is not this.
 */
export function needsSignIn(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401 && error.message === "sign in required";
}

/**
 * Whether a failed read is worth asking again. An answer the API gave on purpose (not signed in,
 * no such design, not a valid design) will be the same next time, and repeating it only keeps the
 * visitor at "Loading…"; a dropped connection or a server error gets two more tries.
 */
export function retryRead(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 2;
}

/** A file a build wrote, by its path in the build: `plans.pdf`, `drawings/view-1.svg`. */
export const fileUrl = (key: string, name: string) =>
  `/api/builds/${key}/files/${name.split("/").map(encodeURIComponent).join("/")}`;

/** A design to save or check: the YAML or the parsed document. */
export type DesignInput = { source: string } | { document: Record<string, unknown> };

function body(input: DesignInput) {
  return "source" in input ? { source: input.source } : { document: input.document };
}

/** Check a design without saving it; the result is the design both ways. */
export async function checkDesign(input: DesignInput) {
  const { data, error, response } = await api.POST("/api/designs/check", { body: body(input) });
  return data ?? fail(response, error);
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

export interface V2ResolvedChoice {
  path: string;
  value: unknown;
  unit?: string | null;
  basis: string;
  source: string;
}

export interface V2PrintedBenchmark {
  metric: string;
  label: string;
  printed_lo: number;
  printed_hi: number;
  unit: string;
  predicted: number | null;
  status: string;
  citation: string;
  note?: string;
  delta_pct?: number | null;
}

export interface V2SpatialCones {
  probes: Record<string, number>;
  cone_min: number;
  cone_max: number;
  delta_cone: number;
  hot_spot: string;
  cold_spot: string;
  draft_regime: string;
  elements: number;
  dofs: number;
  grid_x: number[];
  grid_z: number[];
  temp_field_k: number[][];
}

export interface V2ChoiceSensitivity {
  path: string;
  label: string;
  low_value: number;
  high_value: number;
  mu_star: number;
  unit: string;
}

export interface V2ReferenceNeighbor {
  kiln_id: string;
  name: string;
  citation: string;
  similarity_score: number;
  shared_traits: string[];
  fuel_kind: string;
  draft_kind: string;
  roof_form: string;
  volume_m3: number;
  rated_input_kw: number | null;
  power_density_kw_m3: number | null;
  target_cone: string | null;
  printed_firing_hours: number[] | null;
}

export interface V2CohortMetricComparison {
  metric: string;
  label: string;
  unit: string;
  user_value: number;
  cohort_min: number;
  cohort_p10: number;
  cohort_median: number;
  cohort_p90: number;
  cohort_max: number;
  delta_vs_median_pct: number | null;
  regime: "interpolated" | "near_envelope" | "extrapolated_low" | "extrapolated_high";
  sample_size: number;
  guidance: string;
  reference_ids: string[];
}

export interface V2ReferenceCohortSummary {
  cohort_label: string;
  cohort_size: number;
  envelope_status: "interpolated" | "near_envelope" | "extrapolated";
  neighbors: V2ReferenceNeighbor[];
  metrics: V2CohortMetricComparison[];
  summary: string;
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
  resolved?: boolean;
  choices?: V2ResolvedChoice[];
  benchmarks?: V2PrintedBenchmark[];
  spatial_cones?: V2SpatialCones | null;
  sensitivity?: V2ChoiceSensitivity[];
  reference_cohort?: V2ReferenceCohortSummary | null;
  firing_summary?: V2FiringSummary | null;
  firing_series?: V2FiringPoint[] | null;
}

export type {
  V2ArchBrickSchedule,
  V2BomResponse,
  V2BrickScheduleResponse,
  V2BuilderDraft,
  V2BuilderRenderResponse,
  V2BuilderWallLayer,
  V2CatalogDetail,
  V2CatalogEntry,
  V2CheckFinding,
  V2CheckResponse,
  V2CheckSheet,
  V2ChecksResponse,
  V2CourseLayout,
  V2DesignRationaleItem,
  V2DoorHeaderAnalysis,
  V2DoorHeaderItem,
  V2ElectricSizing,
  V2EngineeringResponse,
  V2ExampleDetail,
  V2ExampleSummary,
  V2FiringPoint,
  V2FiringSchedule,
  V2FiringSummary,
  V2FoundationAnalysis,
  V2FurnitureLayout,
  V2GasSupplySizing,
  V2GeometryPreview,
  V2HardwareResponse,
  V2HybridFiringAnalysis,
  V2MortarEstimate,
  V2ReferenceFact,
  V2ReferenceFactsResponse,
  V2ReferencePrecedent,
  V2ResolvedBomResponse,
  V2ResolvedCadRequest,
  V2ResolvedCadResponse,
  V2ResolvedDetailResponse,
  V2ResolvedMeshResponse,
  V2ResolvedPartMesh,
  V2ResolvedSummary,
  V2RingBrickSchedule,
  V2SchedulePreset,
  V2ScheduleResponse,
  V2ScheduleSegment,
  V2SteelBandSizing,
  V2SteelSizing,
  V2SynthesizeRequest,
  V2SynthesizeResolvedResponse,
  V2SynthesizeResponse,
};
export type V2DesignInput = ({ source: string } | { document: Record<string, unknown> }) & {
  resolve?: boolean;
};
export type V2DesignRequestInput = V2DesignInput & {
  run_firing?: boolean;
  firing_limit_s?: number | null;
};
export type V2HardwareRequestInput = V2DesignInput & {
  ambient_temp_f?: number;
  voltage_v?: number;
  phases?: 1 | 3;
};
export type V2DxfRequestInput = V2DesignInput & {
  units?: "metric" | "imperial";
};
export type V2ScheduleSegmentInput = {
  label: string;
  target_temp_c: number;
  rate_c_per_hr?: number | null;
  duration_hr?: number | null;
  hold_hr?: number;
  segment_type?: "ramp" | "hold" | "cool";
};
export type V2ScheduleRequestInput = {
  preset?: string | null;
  name?: string | null;
  ambient_c?: number;
  segments?: V2ScheduleSegmentInput[] | null;
  source?: string | null;
  document?: Record<string, unknown> | null;
  resolve?: boolean;
  shelf_clearance_m?: number;
  ware_density_kg_m3?: number;
};
export type V2EngineeringRequestInput = V2DesignInput & {
  moisture_pct?: number;
  handover_temp_c?: number;
};

/** Fetch a single saved design by ID (used when duplicating or inspecting versions). */
export async function fetchDesign(id: string): Promise<Design> {
  const { data, error, response } = await api.GET("/api/designs/{design_id}", {
    params: { path: { design_id: id } },
  });
  return data ?? fail(response, error);
}

/** Trigger a client-side file download for YAML or v2 report JSON exports. */
export function downloadTextFile(
  filename: string,
  content: string,
  mimeType = "text/plain;charset=utf-8",
): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/** Unified catalog across all reference kilns, templates, and user examples. */
export function useV2Catalog(enabled = true) {
  return useQuery({
    queryKey: ["v2", "catalog"],
    enabled,
    staleTime: Infinity,
    queryFn: async (): Promise<V2CatalogEntry[]> => {
      const { data, error, response } = await api.GET("/api/v2/catalog");
      return data ?? fail(response, error);
    },
  });
}

/** Fetch one catalog item with its YAML source from ``examples/design2/``. */
export async function fetchV2CatalogItem(itemId: string): Promise<V2CatalogDetail> {
  const { data, error, response } = await api.GET("/api/v2/catalog/{item_id}", {
    params: { path: { item_id: itemId } },
  });
  return data ?? fail(response, error);
}

/** Compute 2D plan and cross-section geometry preview from a schema-2 design. */
export async function fetchV2Geometry(
  input: V2DesignInput,
  signal?: AbortSignal,
): Promise<V2GeometryPreview> {
  const { data, error, response } = await api.POST("/api/v2/geometry", {
    body: input as unknown as Schemas["V2DesignInput"],
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query for 2D plan & section geometry preview from YAML source. */
export function useV2Geometry(
  source: string | null | undefined,
  enabled = true,
  resolve = false,
) {
  const trimmed = source?.trim() ?? "";
  return useQuery({
    queryKey: ["v2", "geometry", source, resolve],
    enabled: enabled && trimmed.length > 0,
    retry: false,
    queryFn: async ({ signal }): Promise<V2GeometryPreview> =>
      fetchV2Geometry(
        resolve ? { source: source ?? "", resolve: true } : { source: source ?? "" },
        signal,
      ),
  });
}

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
  return useV2BuildReportByKey(build?.key, hasV2Report(build));
}

/** Load the saved ``v2-report.json`` directly by build key. */
export function useV2BuildReportByKey(key: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: ["v2", "build-report", key],
    enabled: enabled && Boolean(key),
    staleTime: Infinity,
    queryFn: async (): Promise<V2Report> => {
      const { data, error, response } = await api.GET("/api/builds/{key}/v2-report", {
        params: { path: { key: key ?? "" } },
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
  const { data, error, response } = await api.POST("/api/v2/check", {
    body: input as unknown as Schemas["V2DesignInput"],
  });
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

/** Compute pure-KilnSpec Bill of Materials and castable batch sheet. */
export async function fetchV2Bom(
  input: V2DesignInput & { include_cad?: boolean },
  signal?: AbortSignal,
): Promise<V2BomResponse> {
  const { data, error, response } = await api.POST("/api/v2/bom", {
    body: { ...input, include_cad: input.include_cad ?? false } as unknown as Schemas["V2BomRequest"],
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query for pure-KilnSpec BOM from YAML source. */
export function useV2Bom(
  source: string | null | undefined,
  enabled = true,
  resolve = false,
) {
  const trimmed = source?.trim() ?? "";
  return useQuery({
    queryKey: ["v2", "bom", source, resolve],
    enabled: enabled && trimmed.length > 0,
    retry: false,
    queryFn: async ({ signal }): Promise<V2BomResponse> =>
      fetchV2Bom(
        resolve ? { source: source ?? "", resolve: true } : { source: source ?? "" },
        signal,
      ),
  });
}

/** Compute principled ADR 0017 engineering check findings for a schema-2 design. */
export async function fetchV2Checks(
  input: V2DesignInput,
  signal?: AbortSignal,
): Promise<V2ChecksResponse> {
  const { data, error, response } = await api.POST("/api/v2/checks", {
    body: input as unknown as Schemas["V2DesignInput"],
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query for principled engineering check findings from YAML source. */
export function useV2Checks(
  source: string | null | undefined,
  enabled = true,
  resolve = false,
) {
  const trimmed = source?.trim() ?? "";
  return useQuery({
    queryKey: ["v2", "checks", source, resolve],
    enabled: enabled && trimmed.length > 0,
    retry: false,
    queryFn: async ({ signal }): Promise<V2ChecksResponse> =>
      fetchV2Checks(
        resolve ? { source: source ?? "", resolve: true } : { source: source ?? "" },
        signal,
      ),
  });
}

async function fetchPlanText(
  path: string,
  input: V2DesignInput | V2DxfRequestInput,
): Promise<string> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => undefined);
    fail(response, err);
  }
  return response.text();
}

/** Fetch a standalone dimensioned SVG blueprint sheet for a schema-2 design. */
export async function fetchV2PlanSvg(
  input: V2DesignInput | V2DxfRequestInput,
): Promise<string> {
  return fetchPlanText("/api/v2/plan/svg", input);
}

/** Fetch a standalone printable HTML engineering build packet for a schema-2 design. */
export async function fetchV2PlanHtml(
  input: V2DesignInput | V2DxfRequestInput,
): Promise<string> {
  return fetchPlanText("/api/v2/plan/html", input);
}

/** Fetch an AutoCAD R12 ASCII DXF blueprint (plan + section) for a schema-2 design. */
export async function fetchV2PlanDxf(input: V2DxfRequestInput): Promise<string> {
  return fetchPlanText("/api/v2/plan/dxf", input);
}

/** Compute structural steel, electrical, and gas supply hardware sizing from KilnSpec. */
export async function fetchV2Hardware(
  input: V2HardwareRequestInput,
  signal?: AbortSignal,
): Promise<V2HardwareResponse> {
  const { data, error, response } = await api.POST("/api/v2/hardware", {
    body: input as unknown as Schemas["V2HardwareRequest"],
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query for structural steel, electric, and gas supply sizing from YAML source. */
export function useV2Hardware(
  source: string | null | undefined,
  options?: {
    enabled?: boolean;
    resolve?: boolean;
    ambientTempF?: number;
    voltageV?: number;
    phases?: 1 | 3;
  },
) {
  const trimmed = source?.trim() ?? "";
  const resolve = options?.resolve ?? false;
  const enabled = (options?.enabled ?? true) && trimmed.length > 0;
  const ambientTempF = options?.ambientTempF ?? 40;
  const voltageV = options?.voltageV ?? 240;
  const phases = options?.phases ?? 1;
  return useQuery({
    queryKey: ["v2", "hardware", source, resolve, ambientTempF, voltageV, phases],
    enabled,
    retry: false,
    queryFn: async ({ signal }): Promise<V2HardwareResponse> =>
      fetchV2Hardware(
        {
          source: source ?? "",
          ...(resolve ? { resolve: true } : {}),
          ambient_temp_f: ambientTempF,
          voltage_v: voltageV,
          phases,
        },
        signal,
      ),
  });
}

/** Extract a structured visual builder draft from a schema-2 design. */
export async function extractV2BuilderDraft(input: V2DesignInput): Promise<V2BuilderDraft> {
  const { data, error, response } = await api.POST("/api/v2/builder/extract", {
    body: input as unknown as Schemas["V2DesignInput"],
  });
  return data ?? fail(response, error);
}

/** Render a structured visual builder draft into schema-2 YAML source. */
export async function renderV2BuilderYaml(
  draft: V2BuilderDraft,
): Promise<V2BuilderRenderResponse> {
  const { data, error, response } = await api.POST("/api/v2/builder/render", { body: draft });
  return data ?? fail(response, error);
}

/** Compute arch/ring brick taper schedules, course layouts, and BNZ mortar estimates. */
export async function fetchV2Bricks(
  input: V2DesignInput,
  signal?: AbortSignal,
): Promise<V2BrickScheduleResponse> {
  const { data, error, response } = await api.POST("/api/v2/bricks", {
    body: input as unknown as Schemas["V2DesignInput"],
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query for arch/ring brick schedules and course layouts from YAML source. */
export function useV2Bricks(
  source: string | null | undefined,
  enabled = true,
  resolve = false,
) {
  const trimmed = source?.trim() ?? "";
  return useQuery({
    queryKey: ["v2", "bricks", source, resolve],
    enabled: enabled && trimmed.length > 0,
    retry: false,
    queryFn: async ({ signal }): Promise<V2BrickScheduleResponse> =>
      fetchV2Bricks(
        resolve ? { source: source ?? "", resolve: true } : { source: source ?? "" },
        signal,
      ),
  });
}

/** Standard ceramic firing schedule presets. */
export function useV2SchedulePresets() {
  return useQuery({
    queryKey: ["v2", "schedules", "presets"],
    staleTime: Infinity,
    queryFn: async (): Promise<V2SchedulePreset[]> => {
      const { data, error, response } = await api.GET("/api/v2/schedules/presets");
      return data ?? fail(response, error);
    },
  });
}

/** Evaluate a preset or custom firing schedule and optional KilnSpec furniture layout. */
export async function evaluateV2Schedule(
  input: V2ScheduleRequestInput,
): Promise<V2ScheduleResponse> {
  const { data, error, response } = await api.POST("/api/v2/schedule", {
    body: input as unknown as Schemas["V2ScheduleRequest"],
  });
  return data ?? fail(response, error);
}

/** Compute foundation slab, door header, hybrid firing, and ADR 0013 check sheets. */
export async function fetchV2Engineering(
  input: V2EngineeringRequestInput,
  signal?: AbortSignal,
): Promise<V2EngineeringResponse> {
  const { data, error, response } = await api.POST("/api/v2/engineering", {
    body: input as unknown as Schemas["V2EngineeringRequest"],
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query for foundation, door header, hybrid firing, and evaluable check sheets. */
export function useV2Engineering(
  source: string | null | undefined,
  options?: { enabled?: boolean; resolve?: boolean; moisturePct?: number; handoverTempC?: number },
) {
  const trimmed = source?.trim() ?? "";
  const resolve = options?.resolve ?? false;
  const enabled = (options?.enabled ?? true) && trimmed.length > 0;
  const moisturePct = options?.moisturePct ?? 3.0;
  const handoverTempC = options?.handoverTempC ?? 900.0;
  return useQuery({
    queryKey: ["v2", "engineering", source, resolve, moisturePct, handoverTempC],
    enabled,
    retry: false,
    queryFn: async ({ signal }): Promise<V2EngineeringResponse> =>
      fetchV2Engineering(
        {
          source: source ?? "",
          ...(resolve ? { resolve: true } : {}),
          moisture_pct: moisturePct,
          handover_temp_c: handoverTempC,
        },
        signal,
      ),
  });
}

/** Primary-source citation, printed facts, and linked CAD IDs for a reference kiln. */
export function useV2ReferenceFacts(kilnId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: ["v2", "reference", kilnId],
    enabled: enabled && Boolean(kilnId),
    retry: false,
    staleTime: Infinity,
    queryFn: async (): Promise<V2ReferenceFactsResponse> => {
      const { data, error, response } = await api.GET("/api/v2/reference/{kiln_id}", {
        params: { path: { kiln_id: kilnId ?? "" } },
      });
      return data ?? fail(response, error);
    },
  });
}

/** Synthesize a buildable schema-2 kiln from an engineering brief and reference precedents. */
export function useV2Synthesize() {
  return useMutation({
    mutationFn: async (input: V2SynthesizeRequest): Promise<V2SynthesizeResponse> => {
      const { data, error, response } = await api.POST("/api/v2/synthesize", { body: input });
      return data ?? fail(response, error);
    },
  });
}

/** Synthesize a schema-3 brick-by-brick OpenCascade CAD kiln directly from an engineering brief. */
export function useV2SynthesizeResolved() {
  return useMutation({
    mutationFn: async (
      input: V2SynthesizeRequest,
    ): Promise<V2SynthesizeResolvedResponse> => {
      const { data, error, response } = await api.POST("/api/v2/synthesize/resolved", {
        body: input,
      });
      return data ?? fail(response, error);
    },
  });
}

/** List all schema-3 OpenCascade brick-by-brick CAD models. */
export function useV2ResolvedModels(enabled = true) {
  return useQuery({
    queryKey: ["v2", "resolved"],
    enabled,
    staleTime: Infinity,
    retry: false,
    queryFn: async ({ signal }): Promise<V2ResolvedSummary[]> => {
      const { data, error, response } = await api.GET("/api/v2/resolved", { signal });
      return data ?? fail(response, error);
    },
  });
}

/** Full values ledger, solid part summary, and check report for a schema-3 resolved CAD model. */
export function useV2ResolvedDetail(modelId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: ["v2", "resolved", modelId, "detail"],
    enabled: enabled && Boolean(modelId),
    staleTime: Infinity,
    retry: false,
    queryFn: async ({ signal }): Promise<V2ResolvedDetailResponse> => {
      const { data, error, response } = await api.GET("/api/v2/resolved/{model_id}", {
        params: { path: { model_id: modelId ?? "" } },
        signal,
      });
      return data ?? fail(response, error);
    },
  });
}

/** Tessellated OpenCascade B-rep triangles in SI meters for 3D WebGL/SVG viewing. */
export function useV2ResolvedMesh(
  modelId: string | null | undefined,
  enabled = true,
  toleranceMm = 4.0,
) {
  return useQuery({
    queryKey: ["v2", "resolved", modelId, "mesh", toleranceMm],
    enabled: enabled && Boolean(modelId),
    staleTime: Infinity,
    retry: false,
    queryFn: async ({ signal }): Promise<V2ResolvedMeshResponse> => {
      const { data, error, response } = await api.GET("/api/v2/resolved/{model_id}/mesh", {
        params: { path: { model_id: modelId ?? "" }, query: { tolerance_mm: toleranceMm } },
        signal,
      });
      return data ?? fail(response, error);
    },
  });
}

/** Orthographic architectural drawing SVG URL for a resolved schema-3 CAD model. */
export const resolvedSheetSvgUrl = (modelId: string) =>
  `/api/v2/resolved/${encodeURIComponent(modelId)}/sheet.svg`;

/** Build a brick-by-brick ``schema: 3`` OpenCascade CAD assembly from ``schema: 2`` YAML. */
export async function fetchV2ResolvedCad(
  input: V2DesignInput & { tolerance_mm?: number },
  signal?: AbortSignal,
): Promise<V2ResolvedCadResponse> {
  const { data, error, response } = await api.POST("/api/v2/resolved-cad", {
    body: input as unknown as V2ResolvedCadRequest,
    signal,
  });
  return data ?? fail(response, error);
}

/** Live query translating ``schema: 2`` YAML into brick-by-brick ``schema: 3`` CAD. */
export function useV2ResolvedCad(
  source: string | null | undefined,
  enabled = true,
  toleranceMm = 4.0,
) {
  const trimmed = source?.trim() ?? "";
  return useQuery({
    queryKey: ["v2", "resolved-cad", source, toleranceMm],
    enabled: enabled && trimmed.length > 0,
    staleTime: 60_000,
    retry: false,
    queryFn: async ({ signal }): Promise<V2ResolvedCadResponse> =>
      fetchV2ResolvedCad(
        { source: source ?? "", resolve: true, tolerance_mm: toleranceMm },
        signal,
      ),
  });
}

export type AuthUser = Schemas["UserOut"];
export type AuthSession = Schemas["AuthSessionResponse"];
export type SignUpInput = Schemas["SignUpInput"];
export type SignInInput = Schemas["SignInInput"];
export type ChangePasswordInput = Schemas["ChangePasswordInput"];
export type DeleteAccountInput = Schemas["DeleteAccountInput"];

const DEFAULT_AUTH_SESSION: AuthSession = {
  user: null,
  auth_required: false,
  site_label: null,
};

/** Current account session and instance flags (auth_required, site_label). */
export function useAuthSession() {
  return useQuery({
    queryKey: ["auth", "session"],
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    retry: false,
    queryFn: async (): Promise<AuthSession> => {
      try {
        const { data, response } = await api.GET("/api/auth/session");
        if (!response.ok || !data) return DEFAULT_AUTH_SESSION;
        return data;
      } catch {
        return DEFAULT_AUTH_SESSION;
      }
    },
  });
}

/** Register an account and store the signed-in session in the query cache. */
export function useSignUp() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: SignUpInput): Promise<AuthSession> => {
      const { data, error, response } = await api.POST("/api/auth/signup", { body: input });
      return data ?? fail(response, error);
    },
    onSuccess: (session) => {
      qc.setQueryData(["auth", "session"], session);
      void qc.invalidateQueries({ queryKey: ["designs"] });
    },
  });
}

/** Authenticate with email and password and refresh the active designs query. */
export function useSignIn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: SignInInput): Promise<AuthSession> => {
      const { data, error, response } = await api.POST("/api/auth/signin", { body: input });
      return data ?? fail(response, error);
    },
    onSuccess: (session) => {
      qc.setQueryData(["auth", "session"], session);
      void qc.invalidateQueries({ queryKey: ["designs"] });
    },
  });
}

/** End the active session and clear cached user-owned designs. */
export function useSignOut() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<AuthSession> => {
      const { data, error, response } = await api.POST("/api/auth/signout");
      return data ?? fail(response, error);
    },
    onSuccess: (session) => {
      qc.setQueryData(["auth", "session"], session);
      qc.removeQueries({ queryKey: ["designs"] });
      qc.removeQueries({ queryKey: ["design"] });
    },
  });
}

/** Change the signed-in user's password and refresh session state. */
export function useChangePassword() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: ChangePasswordInput): Promise<AuthSession> => {
      const { data, error, response } = await api.POST("/api/auth/password", { body: input });
      return data ?? fail(response, error);
    },
    onSuccess: (session) => {
      qc.setQueryData(["auth", "session"], session);
    },
  });
}

/** Permanently delete the signed-in user's account and all owned designs. */
export function useDeleteAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: DeleteAccountInput): Promise<AuthSession> => {
      const { data, error, response } = await api.DELETE("/api/auth/account", { body: input });
      return data ?? fail(response, error);
    },
    onSuccess: (session) => {
      qc.setQueryData(["auth", "session"], session);
      qc.removeQueries({ queryKey: ["designs"] });
      qc.removeQueries({ queryKey: ["design"] });
    },
  });
}
