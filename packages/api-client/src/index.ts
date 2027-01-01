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
export type V2BuilderMixIngredient = Schemas["V2BuilderMixIngredient"];
export type V2BuilderMix = Schemas["V2BuilderMix"];
export type V2BuilderWallLayer = Schemas["V2BuilderWallLayer"];
export type V2BuilderDraft = Schemas["V2BuilderDraft"];
export type V2BuilderRenderResponse = Schemas["V2BuilderRenderResponse"];
export type V2DryoutSchedule = Schemas["V2DryoutSchedule"];
export type LibraryStudioRecipe = Schemas["LibraryStudioRecipe"];
export type V2CheckSheet = Schemas["Check"];
export type V2ArchBrickSchedule = Schemas["V2ArchBrickSchedule"];
export type V2RingBrickSchedule = Schemas["V2RingBrickSchedule"];
export type V2CourseLayout = Schemas["V2CourseLayout"];
export type V2MortarEstimate = Schemas["V2MortarEstimate"];
export type V2BrickScheduleResponse = Schemas["V2BrickScheduleResponse"];
export type V2ScheduleSegment = Schemas["V2ScheduleSegment"];
export type V2SchedulePreset = Schemas["V2SchedulePreset"];
export type V2SchedulePoint = Schemas["V2SchedulePoint"];
export type V2FiringSchedule = Schemas["V2FiringSchedule"];
export type V2FurnitureLayout = Schemas["V2FurnitureLayout"];
export type V2ScheduleRequest = Schemas["V2ScheduleRequest"];
export type V2ScheduleResponse = Schemas["V2ScheduleResponse"];
export type V2FoundationAnalysis = Schemas["V2FoundationAnalysis"];
export type V2DoorHeaderItem = Schemas["V2DoorHeaderItem"];
export type V2DoorHeaderAnalysis = Schemas["V2DoorHeaderAnalysis"];
export type V2HybridFiringAnalysis = Schemas["V2HybridFiringAnalysis"];
export type V2EngineeringRequest = Schemas["V2EngineeringRequest"];
export type V2EngineeringResponse = Schemas["V2EngineeringResponse"];
export type Opening2D = Schemas["Opening2D"];
export type Flue2D = Schemas["Flue2D"];
export type Setting2D = Schemas["Setting2D"];
export type V2ReferenceFact = Schemas["V2ReferenceFact"];
export type V2ReferenceFactsResponse = Schemas["V2ReferenceFactsResponse"];
export type V2SynthesizeRequest = Schemas["V2SynthesizeRequest"];
export type V2ReferencePrecedent = Schemas["V2ReferencePrecedent"];
export type V2DesignRationaleItem = Schemas["V2DesignRationaleItem"];
export type V2SynthesizeResponse = Schemas["V2SynthesizeResponse"];
export type V2ResolvedSummary = Schemas["V2ResolvedSummary"];
export type V2ResolvedValueEntry = Schemas["V2ResolvedValueEntry"];
export type V2ResolvedDetailResponse = Schemas["V2ResolvedDetailResponse"];
export type V2ResolvedArticulation = Schemas["V2ResolvedArticulation"];
export type V2ResolvedPartMesh = Schemas["V2ResolvedPartMesh"];
export type V2ResolvedBounds3D = Schemas["V2ResolvedBounds3D"];
export type V2ResolvedMeshResponse = Schemas["V2ResolvedMeshResponse"];
export type V2ResolvedBomResponse = Schemas["V2ResolvedBomResponse"];
export type V2ResolvedCadRequest = Schemas["V2ResolvedCadRequest"];
export type V2ResolvedCadResponse = Schemas["V2ResolvedCadResponse"];
export type V2SynthesizeResolvedResponse = Schemas["V2SynthesizeResolvedResponse"];

export function createClient(baseUrl = "") {
  return createFetchClient<paths>({ baseUrl });
}

export type Client = ReturnType<typeof createClient>;
