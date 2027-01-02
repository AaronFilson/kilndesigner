import { describe, expect, it } from "vitest";

import type { V2ResolvedMeshResponse } from "./api";
import {
  buildResolvedCadMesh,
  clipFacesAtPlane,
  isResolvedDoorOrPlugPart,
  isResolvedPlumbingPart,
  isResolvedRoofPart,
  isResolvedSteelPart,
  orbitCameraMatrix,
  projectMeshToSvgFaces,
} from "./mesh3d";

const makeBox = (x0: number, x1: number, y0: number, y1: number, z0: number, z1: number) => ({
  positions: [
    x0, y0, z0, x1, y0, z0, x1, y1, z0, x0, y1, z0,
    x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1,
  ],
  indices: [
    0, 2, 1, 0, 3, 2,
    4, 5, 6, 4, 6, 7,
    0, 1, 5, 0, 5, 4,
    1, 2, 6, 1, 6, 5,
    2, 3, 7, 2, 7, 6,
    3, 0, 4, 3, 4, 7,
  ],
});

function sampleCadModel(): V2ResolvedMeshResponse {
  return {
    id: "climbing-demo",
    name: "Climbing & Hinged Demo",
    units: "m",
    part_count: 13,
    bounds: { min: [-0.6, -0.2, 0], max: [0.6, 2.4, 1.4] },
    articulations: [
      { mode: "hinge", target: "door", name_prefix: "hinged door", pivot: [-0.55, -0.05, 0], axis: [0, 0, 1], angle_deg: -90 },
      { mode: "translate", target: "door", kind: "door", name_prefix: "car door", offset: [0, -0.75, 0] },
    ],
    parts: [
      { name: "left wall", kind: "wall", material: "ifb-k23", ...makeBox(-0.6, -0.4, 0, 2.2, 0, 0.9) },
      { name: "right skewback", kind: "skewback", material: "ifb-k23", ...makeBox(0.4, 0.6, 0, 2.2, 0.8, 0.95) },
      { name: "chamber arch", kind: "arch", material: "firebrick", ...makeBox(-0.5, 0.5, 0, 2.2, 0.95, 1.2) },
      { name: "vault overcoat", kind: "overcoat", material: "clay", ...makeBox(-0.55, 0.55, 0, 2.2, 1.2, 1.35) },
      { name: "side overcoat", kind: "overcoat", material: "clay", ...makeBox(-0.6, -0.5, 0, 2.2, 0, 0.85) },
      { name: "crown damper", kind: "damper", material: "brick", ...makeBox(-0.15, 0.15, 1.0, 1.2, 1.25, 1.32) },
      { name: "lid brace", kind: "steel", material: "steel", ...makeBox(-0.55, 0.55, 0, 0.1, 1.25, 1.3) },
      { name: "hinged door", kind: "door", material: "ifb-k23", ...makeBox(-0.5, 0.5, -0.1, 0.0, 0, 0.8) },
      { name: "door frame", kind: "steel", material: "steel", ...makeBox(-0.52, 0.52, -0.12, -0.1, 0, 0.82) },
      { name: "car door", kind: "door", material: "brick", ...makeBox(-0.3, 0.3, 0.1, 0.2, 0, 0.6) },
      { name: "side plug", kind: "plug", material: "brick", ...makeBox(0.4, 0.58, 0.9, 1.0, 0.4, 0.5) },
      { name: "back plug", kind: "plug", material: "brick", ...makeBox(-0.1, 0.1, 2.2, 2.38, 0.4, 0.5) },
      { name: "top crown plug", kind: "plug", material: "brick", ...makeBox(-0.05, 0.05, 1.0, 1.1, 1.3, 1.39) },
    ],
  };
}

describe("buildResolvedCadMesh", () => {
  it("handles empty parts, degenerate triangles, out-of-range indices, and cutaway slicing", () => {
    const empty: V2ResolvedMeshResponse = {
      id: "empty",
      name: "Empty",
      units: "m",
      part_count: 0,
      bounds: { min: [0, 0, 0], max: [0, 0, 0] },
      parts: [],
    };
    const emptyMesh = buildResolvedCadMesh(empty);
    expect(emptyMesh.triangleCount).toBe(0);
    expect(emptyMesh.bounds.radius).toBe(0);
    expect(projectMeshToSvgFaces(emptyMesh)).toEqual([]);

    const mixed: V2ResolvedMeshResponse = {
      id: "mixed",
      name: "Mixed",
      units: "m",
      part_count: 2,
      bounds: { min: [0, 0, 0], max: [1, 1, 1] },
      parts: [
        {
          name: "degenerate-and-bad-index",
          kind: "custom",
          material: null,
          positions: [0, 0, 0, 0, 0, 0, 0, 0, 0],
          indices: [0, 1, 2, 0, 1, 99],
        },
        {
          name: "wool-blanket",
          kind: "insulation",
          material: "ceramic-wool",
          ...makeBox(0, 1, 0, 1, 0, 1),
        },
        {
          name: "castable-floor",
          kind: "floor",
          material: "castable",
          ...makeBox(0, 1, 0, 1, -0.1, 0),
        },
        {
          name: "fallback-mat",
          kind: "other",
          material: "mystery",
          ...makeBox(0.2, 0.4, 0.2, 0.4, 0, 0.2),
        },
        {
          name: "shelf-1",
          kind: "shelf",
          material: "sic",
          ...makeBox(0.1, 0.9, 0.1, 0.9, 0.3, 0.33),
        },
        {
          name: "hillside-1",
          kind: "hillside",
          material: "earth",
          ...makeBox(-0.2, 0, 0, 1, 0, 0.5),
        },
        {
          name: "grate-1",
          kind: "grate",
          material: "iron",
          ...makeBox(0.1, 0.3, 0.1, 0.3, 0.1, 0.12),
        },
        {
          name: "pier-1",
          kind: "pier",
          material: "brick",
          ...makeBox(0.1, 0.2, 0.1, 0.2, 0, 0.1),
        },
        {
          name: "ifb-wall",
          kind: "wall",
          material: "ifb-k23",
          ...makeBox(0, 0.1, 0, 0.5, 0, 0.5),
        },
        {
          name: "hard-wall",
          kind: "wall",
          material: "hard-brick",
          ...makeBox(0.5, 0.6, 0, 0.5, 0, 0.5),
        },
      ],
    };

    const full = buildResolvedCadMesh(mixed);
    const cut = buildResolvedCadMesh(mixed, { cutawayFraction: 0.45 });
    const exploded = buildResolvedCadMesh(sampleCadModel(), { explodeLayers: true });
    expect(full.triangleCount).toBeGreaterThan(0);
    expect(cut.bounds.max[2]).toBeLessThanOrEqual(full.bounds.max[2] * 0.5 + 0.01);
    const baseArchMaxZ = Math.max(
      ...buildResolvedCadMesh(sampleCadModel()).faces
        .filter((f) => f.part === "chamber arch")
        .flatMap((f) => f.vertices.map((v) => v[2])),
    );
    const explodedArchMaxZ = Math.max(
      ...exploded.faces
        .filter((f) => f.part === "chamber arch")
        .flatMap((f) => f.vertices.map((v) => v[2])),
    );
    expect(explodedArchMaxZ).toBeGreaterThan(baseArchMaxZ);
  });

  it("supports Take roof off, Open doors & plugs, Cut in half, and steady cameraBounds", () => {
    const cadModel = sampleCadModel();

    expect(isResolvedRoofPart({ name: "chamber arch", kind: "arch" })).toBe(true);
    expect(isResolvedRoofPart({ name: "right skewback", kind: "skewback" })).toBe(false);
    expect(isResolvedRoofPart({ name: "side overcoat", kind: "overcoat" })).toBe(false);
    expect(isResolvedRoofPart({ name: "vault overcoat", kind: "overcoat" })).toBe(true);
    expect(isResolvedRoofPart({ name: "crown damper", kind: "damper" })).toBe(true);
    expect(isResolvedRoofPart({ name: "lid brace", kind: "steel" })).toBe(true);
    expect(isResolvedDoorOrPlugPart({ name: "door frame", kind: "steel" })).toBe(true);
    expect(isResolvedDoorOrPlugPart({ name: "left wall", kind: "wall" })).toBe(false);

    const cadNoRoof = buildResolvedCadMesh(cadModel, { hideRoof: true });
    expect(cadNoRoof.faces.some((f) => f.part === "chamber arch")).toBe(false);
    expect(cadNoRoof.faces.some((f) => f.part === "vault overcoat")).toBe(false);
    expect(cadNoRoof.faces.some((f) => f.part === "crown damper")).toBe(false);
    expect(cadNoRoof.faces.some((f) => f.part === "lid brace")).toBe(false);
    expect(cadNoRoof.faces.some((f) => f.part === "right skewback")).toBe(true);
    expect(cadNoRoof.faces.some((f) => f.part === "side overcoat")).toBe(true);

    const cadClosed = buildResolvedCadMesh(cadModel);
    const cadOpened = buildResolvedCadMesh(cadModel, { openDoorsAndPlugs: true });
    const avg = (faces: typeof cadOpened.faces, p: string, ax: 0 | 1 | 2) => {
      const f = faces.filter((it) => it.part === p);
      return f.reduce((s, it) => s + it.centroid[ax], 0) / f.length;
    };
    expect(avg(cadOpened.faces, "hinged door", 1)).toBeLessThan(-0.3);
    expect(avg(cadOpened.faces, "car door", 1)).toBeCloseTo(avg(cadClosed.faces, "car door", 1) - 0.75, 4);
    expect(avg(cadOpened.faces, "door frame", 1)).toBeLessThan(-0.4);
    expect(avg(cadOpened.faces, "side plug", 0)).toBeGreaterThan(avg(cadClosed.faces, "side plug", 0) + 0.15);
    expect(avg(cadOpened.faces, "back plug", 1)).toBeGreaterThan(avg(cadClosed.faces, "back plug", 1) + 0.15);
    expect(avg(cadOpened.faces, "top crown plug", 2)).toBeGreaterThan(avg(cadClosed.faces, "top crown plug", 2) + 0.1);

    // Y-long CAD model: lengthwise cuts X, crosswise cuts Y
    const cadLenCut = buildResolvedCadMesh(cadModel, { sectionCut: "lengthwise" });
    const cadLenFlip = buildResolvedCadMesh(cadModel, { sectionCut: "lengthwise", sectionFlip: true });
    const cadCrossCut = buildResolvedCadMesh(cadModel, { sectionCut: "crosswise" });
    expect(cadLenCut.bounds.max[0]).toBeLessThanOrEqual(0.05);
    expect(cadLenFlip.bounds.min[0]).toBeGreaterThanOrEqual(-0.05);
    expect(cadCrossCut.bounds.max[1]).toBeLessThanOrEqual(1.15);
    expect(cadLenCut.cameraBounds).toEqual(cadClosed.cameraBounds);

    // X-long CAD model flips axes cleanly
    const xLong: V2ResolvedMeshResponse = {
      id: "x-long",
      name: "X-long",
      units: "m",
      part_count: 1,
      bounds: { min: [-1.2, -0.5, 0], max: [1.2, 0.5, 1.0] },
      parts: [
        { name: "wall", kind: "wall", material: "ifb-k23", ...makeBox(-1.2, 1.2, -0.5, 0.5, 0, 1.0) },
      ],
    };
    const xLenCut = buildResolvedCadMesh(xLong, { sectionCut: "lengthwise" });
    const xCrossCut = buildResolvedCadMesh(xLong, { sectionCut: "crosswise" });
    expect(xLenCut.bounds.max[1]).toBeLessThanOrEqual(0.05);
    expect(xCrossCut.bounds.max[0]).toBeLessThanOrEqual(0.05);

    // clipFacesAtPlane edge cases (zero-denominator boundary and 1/2-vertex splits)
    const clippedBelow = clipFacesAtPlane(cadClosed.faces.slice(0, 6), 0, cadClosed.faces[0]!.vertices[0][0], "below");
    expect(clippedBelow.length).toBeGreaterThan(0);
    const clippedMid = clipFacesAtPlane(cadClosed.faces, 2, 0.45, "below");
    expect(clippedMid.length).toBeGreaterThan(0);
    const clippedAbove = clipFacesAtPlane(cadClosed.faces, 2, 0.45, "above");
    expect(clippedAbove.length).toBeGreaterThan(0);
  });

  it("distinguishes tatami-fireclay-brick from standard firebrick and hides chamber overcoats cleanly", () => {
    const tatamiCad: V2ResolvedMeshResponse = {
      id: "tatami-cad",
      name: "Tatami CAD",
      units: "m",
      part_count: 4,
      bounds: { min: [-0.6, 0, 0], max: [0.6, 2.0, 1.4] },
      parts: [
        { name: "firebox wall", kind: "firebox", material: "firebrick-high-duty-jet-dp", ...makeBox(-0.5, 0.5, 0, 0.5, 0, 0.6) },
        { name: "firebox arch v1", kind: "firebox", material: "tatami-fireclay-brick", ...makeBox(-0.5, 0.5, 0, 0.5, 0.6, 0.9) },
        { name: "chamber-1 arch v1", kind: "arch", material: "tatami-fireclay-brick", ...makeBox(-0.5, 0.5, 0.5, 1.5, 0.8, 1.0) },
        { name: "ch1 vault overcoat 1", kind: "overcoat", material: "clay-straw-earth-overcoat", ...makeBox(-0.55, 0.55, 0.5, 1.5, 1.0, 1.15) },
      ],
    };

    const full = buildResolvedCadMesh(tatamiCad);
    const colorOf = (partName: string) => full.faces.find((f) => f.part === partName)?.color;
    expect(colorOf("firebox arch v1")).not.toBe(colorOf("firebox wall"));
    expect(colorOf("chamber-1 arch v1")).not.toBe(colorOf("firebox wall"));

    const noOv = buildResolvedCadMesh(tatamiCad, { hideOvercoat: true });
    expect(noOv.faces.some((f) => f.part === "ch1 vault overcoat 1")).toBe(false);
    expect(noOv.faces.some((f) => f.part === "chamber-1 arch v1")).toBe(true);

    const noRoof = buildResolvedCadMesh(tatamiCad, { hideRoof: true });
    expect(noRoof.faces.some((f) => f.part === "ch1 vault overcoat 1")).toBe(false);
    expect(noRoof.faces.some((f) => f.part === "chamber-1 arch v1")).toBe(false);
  });

  it("toggles resolved steelwork and plumbing layers and assigns distinct part colors", () => {
    const tri = (x0: number, y0: number, z0: number, x1: number, y1: number, z1: number) => ({
      positions: [x0, y0, z0, x1, y0, z0, x0, y1, z1],
      indices: [0, 1, 2],
    });
    const cad: V2ResolvedMeshResponse = {
      id: "layers-cad",
      name: "Layers CAD",
      units: "m",
      part_count: 6,
      bounds: { min: [-1, -1, 0], max: [1, 1, 1.5] },
      parts: [
        { name: "left wall", kind: "wall", material: "ifb-k23", ...tri(-0.8, 0, 0, -0.6, 1, 1) },
        { name: "car rail", kind: "rail", material: "a36-steel", ...tri(-0.5, -0.2, 0, -0.4, 1.2, 0.1) },
        { name: "door gasket", kind: "gasket", material: "ceramic-fiber", ...tri(-0.3, 0, 0.1, 0.3, 0.05, 0.8) },
        { name: "gas manifold", kind: "plumbing", material: "sch40-black-iron", ...tri(-0.6, -0.3, 0.2, 0.6, -0.2, 0.25) },
        { name: "dayton blower", kind: "blower", material: "cast-aluminum", ...tri(0.6, -0.35, 0.15, 0.8, -0.15, 0.35) },
        { name: "venturi 1", kind: "burner", material: "cast-iron", ...tri(-0.1, -0.25, 0.2, 0.1, 0, 0.25) },
      ],
    };
    expect(isResolvedSteelPart({ kind: "rail" })).toBe(true);
    expect(isResolvedSteelPart({ kind: "gasket" })).toBe(true);
    expect(isResolvedSteelPart({ kind: "wall" })).toBe(false);
    expect(isResolvedPlumbingPart({ kind: "plumbing" })).toBe(true);
    expect(isResolvedPlumbingPart({ kind: "blower" })).toBe(true);
    expect(isResolvedPlumbingPart({ kind: "steel" })).toBe(false);

    const allOn = buildResolvedCadMesh(cad);
    const colorOf = (part: string) => allOn.faces.find((f) => f.part === part)?.color;
    expect(colorOf("car rail")).toBe("#5a6878");
    expect(colorOf("door gasket")).toBe("#dcd6cc");
    expect(colorOf("gas manifold")).toBe("#3f4c59");
    expect(colorOf("dayton blower")).toBe("#3b6ea5");
    expect(colorOf("venturi 1")).toBe("#3f4c59");

    const noSteel = buildResolvedCadMesh(cad, { hideSteel: true });
    expect(noSteel.faces.some((f) => f.part === "car rail" || f.part === "door gasket")).toBe(false);
    expect(noSteel.faces.some((f) => f.part === "gas manifold")).toBe(true);

    const noPlumbing = buildResolvedCadMesh(cad, { hidePlumbing: true });
    expect(
      noPlumbing.faces.some(
        (f) => f.part === "gas manifold" || f.part === "dayton blower" || f.part === "venturi 1",
      ),
    ).toBe(false);
    expect(noPlumbing.faces.some((f) => f.part === "left wall")).toBe(true);
  });
});

describe("orbitCameraMatrix and projectMeshToSvgFaces", () => {
  it("computes orthonormal right-handed view basis and valid perspective matrices", () => {
    const cam = orbitCameraMatrix({
      target: [0.5, 0, 0.5],
      azimuthDeg: 40,
      elevationDeg: 95,
      distance: 3,
      aspect: 1.5,
    });
    expect(cam.view).toHaveLength(16);
    expect(cam.projection).toHaveLength(16);
    expect(cam.viewProjection).toHaveLength(16);
    for (const v of cam.viewProjection) {
      expect(Number.isFinite(v)).toBe(true);
    }
    expect(cam.eye[2]).toBeGreaterThan(3.4);

    const defaults = orbitCameraMatrix();
    expect(defaults.eye[2]).toBeGreaterThan(1);
  });

  it("projects faces with backface culling, cutaway, custom distance, and painter depth sorting", () => {
    const mesh = buildResolvedCadMesh(sampleCadModel());
    const svgFaces = projectMeshToSvgFaces(mesh, {
      width: 640,
      height: 400,
      azimuthDeg: 35,
      elevationDeg: 25,
      zoom: 1.2,
    });
    expect(svgFaces.length).toBeGreaterThan(10);
    for (let i = 1; i < svgFaces.length; i += 1) {
      expect(svgFaces[i - 1]!.depth).toBeGreaterThanOrEqual(svgFaces[i]!.depth);
    }

    const unculled = projectMeshToSvgFaces(mesh, { backfaceCull: false, distance: 4, cutawayFraction: 0.5 });
    expect(unculled.length).toBeGreaterThan(0);

    // Camera right inside/behind vertices hits the cw <= 1e-6 guard cleanly
    const clippedBehind = projectMeshToSvgFaces(mesh, {
      target: [0, 0, 0],
      distance: 0.05,
      near: 0.01,
    });
    expect(Array.isArray(clippedBehind)).toBe(true);
  });
});
