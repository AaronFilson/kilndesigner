// A typed client for the Kilndesigner API. The types come from openapi.json, which the Python
// tests keep in step with the API; regenerate with `npm run generate`.
import createFetchClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type { components, paths };
export type Schemas = components["schemas"];
export type Design = Schemas["Design"];
export type DesignSummary = Schemas["DesignSummary"];
export type Version = Schemas["Version"];
export type Build = Schemas["Build"];
export type Problem = Schemas["Problem"];
export type Library = Schemas["Library"];
export type CheckedDesign = Schemas["CheckedDesign"];
export type Simulation = Schemas["Simulation"];
export type V2FiringSummary = Schemas["V2FiringSummary"];
export type V2FiringPoint = Schemas["V2FiringPoint"];
export type V2CatalogEntry = Schemas["V2CatalogEntry"];
export type V2CatalogDetail = Schemas["V2CatalogDetail"];
export type V2GeometryPreview = Schemas["V2GeometryPreview"];
export type V2CheckResponse = Schemas["V2CheckResponse"];
export type V2ExampleSummary = Schemas["V2ExampleSummary"];
export type V2ExampleDetail = Schemas["V2ExampleDetail"];
export type V2BomResponse = Schemas["V2BomResponse"];
export type V2CheckFinding = Schemas["V2CheckFinding"];
export type V2ChecksResponse = Schemas["V2ChecksResponse"];
export type V2HardwareRequest = Schemas["V2HardwareRequest"];
export type V2HardwareResponse = Schemas["V2HardwareResponse"];
export type V2SteelBandSizing = Schemas["V2SteelBandSizing"];
export type V2SteelSizing = Schemas["V2SteelSizing"];
export type V2ElectricSizing = Schemas["V2ElectricSizing"];
export type V2GasSupplySizing = Schemas["V2GasSupplySizing"];
export type V2DxfRequest = Schemas["V2DxfRequest"];
export type V2BuilderWallLayer = Schemas["V2BuilderWallLayer"];
export type V2BuilderDraft = Schemas["V2BuilderDraft"];
export type V2BuilderRenderResponse = Schemas["V2BuilderRenderResponse"];

export function createClient(baseUrl = "") {
  return createFetchClient<paths>({ baseUrl });
}

export type Client = ReturnType<typeof createClient>;
