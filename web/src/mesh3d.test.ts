import { describe, expect, it } from "vitest";

import type { V2GeometryPreview, V2ResolvedMeshResponse } from "./geometryTypes";
import {
  buildKilnMesh,
  buildResolvedCadMesh,
  clipFacesAtPlane,
  isPreviewDoorOrPlug,
  isResolvedDoorOrPlugPart,
  isResolvedPlumbingPart,
  isResolvedRoofPart,
  isResolvedSteelPart,
  orbitCameraMatrix,
  projectMeshToSvgFaces,
} from "./mesh3d";

function rectVaultPreview(): V2GeometryPreview {
  return {
    id: "rect-vault",
    name: "Rectangular Vault Kiln",
    units: "m",
    plan_bounds: { min_x: -0.2, max_x: 1.8, min_y: -0.6, max_y: 0.6 },
    section_bounds: { min_x: -0.2, max_x: 1.8, min_z: -0.1, max_z: 2.0 },
    chambers: [
      {
        name: "chamber-1",
        plan: "rectangle",
        x_min: 0,
        x_max: 1.0,
        y_min: -0.35,
        y_max: 0.35,
        z_floor: 0,
        z_top: 0.8,
        width_m: 0.7,
        length_m: 1.0,
        diameter_m: null,
        sides: null,
        polygon: [],
        wall_layers: [
          { material: "IFB K26", role: "hot-face", thickness_m: 0.114 },
          { material: "Ceramic wool blanket", role: "backup", thickness_m: 0.05 },
          { material: "Steel shell", role: "shell", thickness_m: 0.006 },
        ],
      },
    ],
    roofs: [
      {
        name: "main-vault",
        form: "vault",
        profile: "catenary",
        over: ["chamber-1"],
        span_m: 1.0,
        rise_m: 0.35,
        z_springing: 0.8,
        z_crown: 1.15,
        thickness_m: 0.114,
        intrados: [
          [0, 0.8],
          [0.25, 1.03],
          [0.5, 1.15],
          [0.75, 1.03],
          [1.0, 0.8],
        ],
        extrados: [
          [-0.08, 0.86],
          [0.5, 1.264],
          [1.08, 0.86],
        ],
        layers: [{ material: "Hard firebrick", role: "arch", thickness_m: 0.114 }],
      },
    ],
    fireboxes: [
      {
        name: "fb-left",
        role: "hob",
        x_min: -0.3,
        x_max: 0,
        y_min: -0.2,
        y_max: 0.2,
        z_floor: 0,
        z_top: 0.45,
      },
    ],
    bag_walls: [
      {
        name: "bag-1",
        x_min: 0.05,
        x_max: 0.16,
        y_min: -0.32,
        y_max: 0.32,
        z_foot: 0,
        z_top: 0.55,
        thickness_m: 0.11,
      },
    ],
    chimneys: [
      {
        name: "stack-round",
        shape: "round",
        x_centre: 1.3,
        y_centre: 0,
        width_m: null,
        depth_m: null,
        diameter_m: 0.3,
        z_foot: 0,
        z_top: 2.0,
        height_m: 2.0,
      },
      {
        name: "stack-rect",
        shape: "rectangle",
        x_centre: 1.6,
        y_centre: 0.25,
        width_m: 0.28,
        depth_m: 0.24,
        diameter_m: null,
        z_foot: null,
        z_top: null,
        height_m: null,
      },
    ],
    dimensions: [],
    missing: [],
  };
}

describe("buildKilnMesh", () => {
  it("returns an empty mesh with zero bounds for an empty preview", () => {
    const empty: V2GeometryPreview = {
      id: "empty",
      name: "Empty",
      units: "m",
      chambers: [],
      roofs: [],
      fireboxes: [],
      bag_walls: [],
      chimneys: [],
      dimensions: [],
      missing: [],
    };
    const mesh = buildKilnMesh(empty);
    expect(mesh.triangleCount).toBe(0);
    expect(mesh.positions.length).toBe(0);
    expect(mesh.normals.length).toBe(0);
    expect(mesh.colors.length).toBe(0);
    expect(mesh.faces).toEqual([]);
    expect(mesh.bounds).toEqual({
      min: [0, 0, 0],
      max: [0, 0, 0],
      center: [0, 0, 0],
      radius: 0,
    });
    expect(projectMeshToSvgFaces(mesh)).toEqual([]);
  });

  it("meshes rectangular vaulted chambers, fireboxes, bag walls, and chimneys", () => {
    const mesh = buildKilnMesh(rectVaultPreview());
    expect(mesh.triangleCount).toBeGreaterThan(80);
    expect(mesh.positions.length).toBe(mesh.triangleCount * 9);
    expect(mesh.normals.length).toBe(mesh.triangleCount * 9);
    expect(mesh.colors.length).toBe(mesh.triangleCount * 9);
    expect(mesh.bounds.radius).toBeGreaterThan(0.8);
    expect(mesh.bounds.max[2]).toBeCloseTo(2.0, 5);
    expect(mesh.bounds.min[2]).toBeCloseTo(-0.08, 5);

    const layers = new Set(mesh.faces.map((f) => f.layer));
    expect(layers.has("floor")).toBe(true);
    expect(layers.has("wall:IFB K26")).toBe(true);
    expect(layers.has("wall:Ceramic wool blanket")).toBe(true);
    expect(layers.has("wall:Steel shell")).toBe(true);
    expect(layers.has("roof:vault")).toBe(true);
    expect(layers.has("firebox:hob")).toBe(true);
    expect(layers.has("bag_wall")).toBe(true);
    expect(layers.has("chimney")).toBe(true);

    // Every normal is unit length
    for (const face of mesh.faces) {
      const len = Math.hypot(face.normal[0], face.normal[1], face.normal[2]);
      expect(len).toBeCloseTo(1, 5);
    }
  });

  it("meshes circular/polygonal chambers, domes, non-convex outlines, and fallback boxes", () => {
    const polyDomePreview: V2GeometryPreview = {
      id: "poly-dome",
      name: "Hexagonal Dome & L-Chamber",
      units: "m",
      chambers: [
        {
          name: "hex",
          plan: "polygon",
          x_min: -0.5,
          x_max: 0.5,
          y_min: -0.5,
          y_max: 0.5,
          z_floor: 0,
          z_top: 0.9,
          width_m: 1.0,
          length_m: 1.0,
          diameter_m: 1.0,
          sides: 6,
          // Clockwise polygon with duplicate closing vertex
          polygon: [
            [0.5, 0],
            [0.25, -0.433],
            [-0.25, -0.433],
            [-0.5, 0],
            [-0.25, 0.433],
            [0.25, 0.433],
            [0.5, 0],
          ],
          wall_layers: [
            { material: "Castable dense", role: null, thickness_m: 0.1 },
            { material: "Special Mullite", role: null, thickness_m: 0.05 },
          ],
        },
        {
          name: "l-shaped",
          plan: "outline",
          x_min: 1.0,
          x_max: 2.0,
          y_min: -0.4,
          y_max: 0.4,
          z_floor: 0,
          z_top: null,
          width_m: 0.8,
          length_m: 1.0,
          diameter_m: null,
          sides: null,
          // Non-convex L-shaped polygon (exercises ear-clipping reflex vertex)
          polygon: [
            [1.0, -0.4],
            [2.0, -0.4],
            [2.0, 0.0],
            [1.4, 0.0],
            [1.4, 0.4],
            [1.0, 0.4],
          ],
          wall_layers: [],
        },
      ],
      roofs: [
        {
          name: "dome-cap",
          form: "dome",
          profile: "hemispherical",
          over: ["hex"],
          span_m: 1.0,
          rise_m: 0.4,
          z_springing: 0.9,
          z_crown: 1.3,
          thickness_m: 0.12,
          intrados: [],
          extrados: [],
          layers: [],
        },
        {
          name: "flat-fallback",
          form: "flat",
          profile: null,
          over: ["l-shaped"],
          span_m: 1.0,
          rise_m: 0,
          z_springing: null,
          z_crown: null,
          thickness_m: 0.1,
          intrados: [],
          extrados: [],
          layers: [{ material: "Custom Slab", role: null, thickness_m: 0.1 }],
        },
        {
          name: "open-top",
          form: "open",
          profile: null,
          over: ["l-shaped"],
          span_m: 1.0,
          rise_m: 0,
          z_springing: 0.6,
          z_crown: 0.6,
          thickness_m: 0,
          intrados: [],
          extrados: [],
          layers: [],
        },
      ],
      fireboxes: [{ name: "fb-minimal", role: null, x_min: 0.6, x_max: 0.9, y_min: -0.2, y_max: 0.2 }],
      bag_walls: [{ name: "bw-minimal", x_min: 1.1, x_max: 1.2, y_min: -0.2, y_max: 0.2 }],
      chimneys: [],
      dimensions: [],
      missing: [],
    };

    const mesh = buildKilnMesh(polyDomePreview);
    const parts = new Set(mesh.faces.map((f) => f.part));
    expect(parts.has("hex")).toBe(true);
    expect(parts.has("l-shaped")).toBe(true);
    expect(parts.has("dome-cap")).toBe(true);
    expect(parts.has("flat-fallback")).toBe(true);
    expect(parts.has("open-top")).toBe(false);
    expect(parts.has("fb-minimal")).toBe(true);
    expect(parts.has("bw-minimal")).toBe(true);
    expect(mesh.bounds.max[2]).toBeGreaterThan(1.4);

    // Exploded view lifts roofs & chimneys and separates wall layers
    const exploded = buildKilnMesh(polyDomePreview, { explodeLayers: true });
    expect(exploded.bounds.max[2]).toBeGreaterThan(mesh.bounds.max[2] + 0.2);
    expect(exploded.bounds.radius).toBeGreaterThan(mesh.bounds.radius);
  });

  it("clips triangles cleanly along z when cutawayFraction < 1", () => {
    const full = buildKilnMesh(rectVaultPreview());
    const cut = buildKilnMesh(rectVaultPreview(), { cutawayFraction: 0.45 });

    const fullHeight = full.bounds.max[2] - full.bounds.min[2];
    const expectedZCut = full.bounds.min[2] + 0.45 * fullHeight;
    expect(cut.triangleCount).toBeGreaterThan(0);
    expect(cut.bounds.max[2]).toBeLessThanOrEqual(expectedZCut + 1e-6);

    // Exploded rectVault also lifts chimney
    const explodedRect = buildKilnMesh(rectVaultPreview(), { explodeLayers: true });
    expect(explodedRect.bounds.max[2]).toBeCloseTo(2.1, 5);
  });

  it("handles degenerate polygon and fallback roof/chimney defaults safely", () => {
    const minimal: V2GeometryPreview = {
      id: "minimal",
      name: "Minimal",
      units: "m",
      chambers: [],
      roofs: [
        {
          name: "orphan-dome",
          form: "dome",
          profile: null,
          over: [],
          span_m: null,
          rise_m: null,
          z_springing: null,
          z_crown: 1.0,
          thickness_m: 0,
          intrados: [],
          extrados: [],
          layers: [],
        },
        {
          name: "orphan-flat",
          form: null,
          profile: null,
          over: [],
          span_m: null,
          rise_m: null,
          z_springing: null,
          z_crown: null,
          thickness_m: 0.1,
          intrados: [],
          extrados: [],
          layers: [],
        },
      ],
      fireboxes: [],
      bag_walls: [],
      chimneys: [{ name: "orphan-stack" }],
      dimensions: [],
      missing: [],
    };
    const mesh = buildKilnMesh(minimal);
    expect(mesh.triangleCount).toBeGreaterThan(0);

    // Degenerate hairpin & bowtie polygons exercise miter-reversal and fan fallback
    const degenerate: V2GeometryPreview = {
      id: "degen",
      name: "Degenerate",
      units: "m",
      chambers: [
        {
          name: "hairpin",
          plan: "outline",
          x_min: 0,
          x_max: 1,
          y_min: 0,
          y_max: 1,
          z_floor: 0,
          z_top: 0.5,
          polygon: [
            [0, 0],
            [1, 0],
            [0.4, 0],
            [1, 0.5],
            [0, 0.5],
          ],
          wall_layers: [{ material: "Brick", role: null, thickness_m: 0.1 }],
        },
        {
          name: "bowtie",
          plan: "outline",
          x_min: 2,
          x_max: 3,
          y_min: 0,
          y_max: 1,
          z_floor: 0,
          z_top: 0.5,
          polygon: [
            [2, 0],
            [3, 1],
            [3, 0],
            [2, 1],
          ],
          wall_layers: [{ material: "Brick", role: null, thickness_m: 0.1 }],
        },
        {
          name: "collinear",
          plan: "outline",
          x_min: 4,
          x_max: 5,
          y_min: 0,
          y_max: 0,
          z_floor: 0,
          z_top: 0.5,
          polygon: [
            [4, 0],
            [4.3, 0],
            [4.7, 0],
            [5, 0],
          ],
          wall_layers: [{ material: "Brick", role: null, thickness_m: 0.1 }],
        },
      ],
      roofs: [],
      fireboxes: [],
      bag_walls: [],
      chimneys: [],
      dimensions: [],
      missing: [],
    };
    expect(buildKilnMesh(degenerate).triangleCount).toBeGreaterThan(0);
  });
});

describe("orbitCameraMatrix and projectMeshToSvgFaces", () => {
  it("builds orthonormal view and valid perspective matrices", () => {
    const cam = orbitCameraMatrix({
      target: [0.5, 0, 0.4],
      azimuthDeg: 45,
      elevationDeg: 30,
      distance: 4,
      aspect: 1.6,
      fovDeg: 45,
    });

    const dot = (a: readonly number[], b: readonly number[]) =>
      a[0]! * b[0]! + a[1]! * b[1]! + a[2]! * b[2]!;
    const len = (a: readonly number[]) => Math.hypot(a[0]!, a[1]!, a[2]!);

    expect(len(cam.forward)).toBeCloseTo(1, 6);
    expect(len(cam.right)).toBeCloseTo(1, 6);
    expect(len(cam.up)).toBeCloseTo(1, 6);
    expect(dot(cam.forward, cam.right)).toBeCloseTo(0, 6);
    expect(dot(cam.forward, cam.up)).toBeCloseTo(0, 6);
    expect(dot(cam.right, cam.up)).toBeCloseTo(0, 6);

    // Target transforms to (0, 0, -distance) in view space and (0, 0) in NDC
    const [tx, ty, tz] = [0.5, 0, 0.4];
    const vx = cam.view[0]! * tx + cam.view[4]! * ty + cam.view[8]! * tz + cam.view[12]!;
    const vy = cam.view[1]! * tx + cam.view[5]! * ty + cam.view[9]! * tz + cam.view[13]!;
    const vz = cam.view[2]! * tx + cam.view[6]! * ty + cam.view[10]! * tz + cam.view[14]!;
    expect(vx).toBeCloseTo(0, 5);
    expect(vy).toBeCloseTo(0, 5);
    expect(vz).toBeCloseTo(-4, 5);

    const cx =
      cam.viewProjection[0]! * tx +
      cam.viewProjection[4]! * ty +
      cam.viewProjection[8]! * tz +
      cam.viewProjection[12]!;
    const cy =
      cam.viewProjection[1]! * tx +
      cam.viewProjection[5]! * ty +
      cam.viewProjection[9]! * tz +
      cam.viewProjection[13]!;
    const cw =
      cam.viewProjection[3]! * tx +
      cam.viewProjection[7]! * ty +
      cam.viewProjection[11]! * tz +
      cam.viewProjection[15]!;
    expect(cx / cw).toBeCloseTo(0, 5);
    expect(cy / cw).toBeCloseTo(0, 5);

    // Clamps extreme elevation without NaN
    const topDown = orbitCameraMatrix({ elevationDeg: 90 });
    expect(Number.isFinite(topDown.view[0]!)).toBe(true);
  });

  it("projects faces sorted back-to-front for SVG and supports zoom, culling, and cutaway", () => {
    const mesh = buildKilnMesh(rectVaultPreview());
    const svgFaces = projectMeshToSvgFaces(mesh, {
      width: 640,
      height: 400,
      azimuthDeg: 35,
      elevationDeg: 25,
      zoom: 1.5,
    });
    expect(svgFaces.length).toBeGreaterThan(20);
    for (let i = 1; i < svgFaces.length; i += 1) {
      expect(svgFaces[i - 1]!.depth).toBeGreaterThanOrEqual(svgFaces[i]!.depth);
    }
    expect(svgFaces[0]!.points.split(" ")).toHaveLength(3);
    expect(svgFaces[0]!.fill).toMatch(/^rgb\(\d+, \d+, \d+\)$/);

    // Disabling backface culling keeps all visible-side and back-side faces
    const unculled = projectMeshToSvgFaces(mesh, {
      backfaceCull: false,
      distance: 0.2, // exercises behind-camera clipping cw <= 1e-6
      cutawayFraction: 0.5,
    });
    expect(unculled.length).toBeGreaterThan(0);
    expect(unculled.length).toBeLessThan(mesh.triangleCount);
  });

  it("renders openings, flues, and settings shelf layers and builds OpenCascade resolved CAD meshes", () => {
    const withFeatures: V2GeometryPreview = {
      ...rectVaultPreview(),
      openings: [
        {
          name: "door-front",
          kind: "door",
          on_part: "chamber-1",
          face: "front",
          x_centre: 0,
          y_centre: 0,
          z_foot: 0,
          z_top: 0.65,
          width_m: 0.45,
          height_m: 0.65,
          diameter_m: null,
        },
        {
          name: "burner-side",
          kind: "burner-port",
          on_part: "chamber-1",
          face: "left",
          x_centre: 0.4,
          y_centre: -0.35,
          z_foot: 0.1,
          z_top: null,
          width_m: null,
          height_m: null,
          diameter_m: 0.12,
        },
        {
          name: "air-unplaced",
          kind: "air-inlet",
          on_part: "chamber-1",
          face: "back",
          x_centre: null,
          y_centre: null,
          z_foot: 0,
          z_top: 0.2,
          width_m: 0.2,
          height_m: 0.2,
          diameter_m: null,
        },
      ],
      flues: [
        {
          name: "floor-flue",
          form: "channel",
          x_min: 0.8,
          x_max: 1.2,
          y_min: -0.1,
          y_max: 0.1,
          z_floor: 0,
          z_top: 0.2,
          width_m: 0.2,
          height_m: 0.2,
        },
        {
          name: "flue-unplaced",
          form: "channel",
          x_min: null,
          x_max: null,
          y_min: null,
          y_max: null,
          z_floor: null,
          z_top: null,
          width_m: null,
          height_m: null,
        },
      ],
      settings: [
        {
          chamber: "chamber-1",
          x_min: 0.15,
          x_max: 0.85,
          y_min: -0.25,
          y_max: 0.25,
          z_foot: 0.08,
          z_top: 0.72,
          shelf_layers: 3,
        },
      ],
    };
    const featMesh = buildKilnMesh(withFeatures);
    expect(featMesh.faces.some((f) => f.layer.startsWith("opening:"))).toBe(true);
    expect(featMesh.faces.some((f) => f.layer === "flue")).toBe(true);
    expect(featMesh.faces.some((f) => f.layer === "setting")).toBe(true);

    const cad: V2ResolvedMeshResponse = {
      id: "skutt-km-1227-3",
      name: "Skutt KM-1227-3",
      units: "m",
      part_count: 5,
      bounds: { min: [0, 0, 0], max: [1, 1, 1] },
      parts: [
        {
          name: "brick-1",
          kind: "wall_brick",
          material: "ifb-k23",
          positions: [0, 0, 0, 0.2, 0, 0, 0.2, 0.1, 0, 0, 0.1, 0.1],
          indices: [0, 1, 2, 0, 2, 3],
        },
        {
          name: "arch-1",
          kind: "arch_brick",
          material: "hard_brick",
          positions: [0, 0, 0.5, 0.2, 0, 0.5, 0.1, 0.2, 0.7],
          indices: [0, 1, 2, 0, 1, 99],
        },
        {
          name: "shelf-1",
          kind: "furniture_shelf",
          material: "cordierite",
          positions: [0.1, 0.1, 0.2, 0.4, 0.1, 0.2, 0.4, 0.4, 0.25],
          indices: [0, 1, 2],
        },
        {
          name: "steel-band",
          kind: "steel_frame",
          material: "steel",
          positions: [0, 0, 0.3, 0.5, 0, 0.3, 0.5, 0.05, 0.35],
          indices: [0, 1, 2],
        },
        {
          name: "shell-1",
          kind: "body",
          material: null,
          positions: [0, 0, 0.4, 0.5, 0, 0.4, 0.5, 0.1, 0.45],
          indices: [0, 1, 2],
        },
      ],
    };
    const cadMesh = buildResolvedCadMesh(cad, { explodeLayers: true, cutawayFraction: 0.9 });
    expect(cadMesh.triangleCount).toBeGreaterThan(0);
    expect(cadMesh.faces.some((f) => f.layer === "arch_brick")).toBe(true);
    expect(cadMesh.faces.some((f) => f.layer === "steel_frame")).toBe(true);

    const withOvercoat = {
      ...cad,
      parts: [
        ...cad.parts,
        {
          name: "brick-a",
          kind: "wall",
          material: "fireclay",
          positions: [0, 0, 0, 0.2, 0, 0, 0.2, 0.1, 0.1],
          indices: [0, 1, 2],
        },
        {
          name: "brick-b",
          kind: "wall",
          material: "fireclay",
          positions: [0.2, 0, 0, 0.4, 0, 0, 0.4, 0.1, 0.1],
          indices: [0, 1, 2],
        },
        {
          name: "vault-overcoat",
          kind: "overcoat",
          material: "clay-straw-earth-overcoat",
          positions: [0, 0, 0.5, 0.5, 0, 0.5, 0.5, 0.1, 0.55],
          indices: [0, 1, 2],
        },
      ],
    };
    const bareBricks = buildResolvedCadMesh(withOvercoat, { hideOvercoat: true });
    expect(bareBricks.faces.some((f) => f.layer === "overcoat")).toBe(false);
    const brickAFace = bareBricks.faces.find((f) => f.part === "brick-a");
    const brickBFace = bareBricks.faces.find((f) => f.part === "brick-b");
    expect(brickAFace?.color).not.toBe(brickBFace?.color);
    const fullWithOvercoat = buildResolvedCadMesh(withOvercoat, { hideOvercoat: false });
    expect(fullWithOvercoat.faces.some((f) => f.layer === "overcoat")).toBe(true);
  });

  it("extrudes transverse vaults with spandrel walls, polygonal flat lids, sail domes, and tapered chimneys", () => {
    const transversePreview: V2GeometryPreview = {
      ...rectVaultPreview(),
      chambers: [
        {
          ...rectVaultPreview().chambers[0]!,
          z_top: 0.8,
        },
        {
          ...rectVaultPreview().chambers[0]!,
          name: "chamber-2",
          x_min: 1.4,
          x_max: 2.4,
          z_floor: 0.2,
          z_top: 1.0,
          polygon: [
            [1.4, -0.45],
            [2.4, -0.45],
            [2.4, 0.45],
            [1.4, 0.45],
          ],
        },
      ],
      roofs: [
        {
          name: "vault-across",
          form: "vault",
          profile: "circular",
          over: ["chamber-1", "chamber-2"],
          span_m: 0.9,
          rise_m: 0.25,
          z_springing: 0.8,
          z_crown: 1.05,
          thickness_m: 0.114,
          spans: "across",
          intrados: [
            [0.0, 1.05],
            [2.4, 1.25],
          ],
          extrados: [
            [0.0, 1.164],
            [2.4, 1.364],
          ],
          transverse_intrados: [
            [-0.45, 0.8],
            [0.0, 1.05],
            [0.45, 0.8],
          ],
          transverse_extrados: [
            [-0.45, 0.914],
            [0.0, 1.164],
            [0.45, 0.914],
          ],
          layers: [{ material: "ifb-k26", role: "arch", thickness_m: 0.114 }],
        },
      ],
      chimneys: [
        {
          name: "bottle-stack",
          shape: "circle",
          x_centre: 2.8,
          y_centre: 0.0,
          width_m: null,
          depth_m: null,
          diameter_m: 0.8,
          z_foot: 0.0,
          z_top: 3.0,
          height_m: 3.0,
          top_diameter_m: 0.4,
          wall_thickness_m: 0.15,
        },
        {
          name: "taper-rect",
          shape: "rectangle",
          x_centre: 2.8,
          y_centre: 0.9,
          width_m: 0.4,
          depth_m: 0.4,
          diameter_m: null,
          z_foot: 0.0,
          z_top: 2.0,
          height_m: 2.0,
          top_width_m: 0.25,
          top_depth_m: 0.25,
          wall_thickness_m: 0.1,
        },
      ],
    };
    const tMesh = buildKilnMesh(transversePreview);
    expect(tMesh.faces.some((f) => f.layer === "wall:spandrel")).toBe(true);
    expect(tMesh.faces.some((f) => f.layer === "chimney")).toBe(true);

    const polyFlatAndSail: V2GeometryPreview = {
      ...rectVaultPreview(),
      chambers: [
        {
          name: "oct",
          plan: "polygon",
          x_min: -0.5,
          x_max: 0.5,
          y_min: -0.5,
          y_max: 0.5,
          z_floor: 0,
          z_top: 0.7,
          width_m: 1.0,
          length_m: 1.0,
          diameter_m: 1.0,
          sides: 8,
          polygon: Array.from({ length: 8 }, (_, k) => {
            const a = -Math.PI / 2 + ((2 * k + 1) * Math.PI) / 8;
            return [0.5 * Math.cos(a), 0.5 * Math.sin(a)];
          }),
          wall_layers: [{ material: "ifb-k23", role: "wall", thickness_m: 0.08 }],
        },
        {
          name: "sq-sail",
          plan: "rectangle",
          x_min: 1.5,
          x_max: 2.5,
          y_min: -0.5,
          y_max: 0.5,
          z_floor: 0,
          z_top: 0.8,
          width_m: 1.0,
          length_m: 1.0,
          diameter_m: null,
          sides: null,
          polygon: [
            [1.5, -0.5],
            [2.5, -0.5],
            [2.5, 0.5],
            [1.5, 0.5],
          ],
          wall_layers: [{ material: "firebrick", role: "wall", thickness_m: 0.114 }],
        },
      ],
      roofs: [
        {
          name: "lid",
          form: "flat",
          profile: null,
          over: ["oct"],
          span_m: 1.0,
          rise_m: 0,
          z_springing: 0.7,
          z_crown: 0.7,
          thickness_m: 0.1,
          intrados: [],
          extrados: [],
          layers: [{ material: "ifb-k23", role: "lid", thickness_m: 0.1 }],
        },
        {
          name: "sail",
          form: "dome",
          profile: null,
          over: ["sq-sail"],
          span_m: 1.0,
          rise_m: 0.3,
          z_springing: 0.8,
          z_crown: 1.1,
          thickness_m: 0.114,
          intrados: [],
          extrados: [],
          layers: [{ material: "firebrick", role: "dome", thickness_m: 0.114 }],
        },
      ],
    };
    const pMesh = buildKilnMesh(polyFlatAndSail);
    expect(pMesh.faces.some((f) => f.layer === "roof:flat")).toBe(true);
    expect(pMesh.faces.some((f) => f.layer === "roof:dome")).toBe(true);
  });

  it("meshes asymmetric per-face chamber walls, standalone walls, substructures, hollow fireboxes, and chimney caps", () => {
    const richPreview: V2GeometryPreview = {
      id: "rich-3d",
      name: "Climbing Kiln 3D",
      units: "m",
      chambers: [
        {
          name: "c1",
          plan: "rectangle",
          x_min: 0.4,
          x_max: 1.4,
          y_min: -0.5,
          y_max: 0.5,
          z_floor: 0.2,
          z_top: 0.9,
          width_m: 1.0,
          length_m: 1.0,
          diameter_m: null,
          sides: null,
          polygon: [
            [0.4, -0.5],
            [1.4, -0.5],
            [1.4, 0.5],
            [0.4, 0.5],
          ],
          wall_layers: [{ material: "firebrick", role: "wall", thickness_m: 0.114 }],
          wall_front_m: 0.228,
          wall_back_m: 0.0,
          wall_left_m: 0.228,
          wall_right_m: 0.228,
          floor_thickness_m: 0.114,
          spandrel_top_z: 1.15,
        },
      ],
      walls: [
        {
          name: "partition",
          x_min: 1.4,
          x_max: 1.63,
          y_min: -0.73,
          y_max: 0.73,
          z_foot: 0.2,
          z_top: 1.2,
          layers: [{ material: "ifb-k23", role: "wall", thickness_m: 0.23 }],
        },
      ],
      substructures: [
        {
          name: "hillside",
          kind: "hillside",
          x_min: -0.4,
          x_max: 2.2,
          y_min: -0.8,
          y_max: 0.8,
          z_min: -0.3,
          z_max: 0.3,
          polygon_xz: [
            [-0.4, 0.0],
            [1.4, 0.2],
            [2.2, 0.3],
            [-0.4, -0.3],
          ],
        },
        {
          name: "car-deck",
          kind: "car-deck",
          x_min: 0.3,
          x_max: 1.5,
          y_min: -0.6,
          y_max: 0.6,
          z_min: 0.05,
          z_max: 0.2,
        },
        {
          name: "car-frame",
          kind: "car-frame",
          x_min: 0.3,
          x_max: 1.5,
          y_min: -0.6,
          y_max: 0.6,
          z_min: -0.1,
          z_max: 0.05,
        },
        {
          name: "pier",
          kind: "pier",
          x_min: 1.6,
          x_max: 1.9,
          y_min: -0.2,
          y_max: 0.2,
          z_min: 0.0,
          z_max: 0.2,
        },
      ],
      roofs: [],
      fireboxes: [
        {
          name: "fb-arch",
          role: "main",
          x_min: -0.3,
          x_max: 0.3,
          y_min: -0.4,
          y_max: 0.4,
          z_floor: 0.0,
          z_top: 0.6,
          lies: "outside",
          wall_thickness_m: 0.15,
          wall_z_top: 0.45,
          grate_z: 0.2,
          polygon: [
            [0.3, -0.4],
            [-0.1, -0.4],
            [-0.3, 0.0],
            [-0.1, 0.4],
            [0.3, 0.4],
          ],
          roof_intrados: [
            [-0.3, 0.45],
            [0.0, 0.6],
            [0.3, 0.45],
          ],
          roof_extrados: [
            [-0.3, 0.6],
            [0.0, 0.75],
            [0.3, 0.6],
          ],
        },
      ],
      bag_walls: [],
      chimneys: [
        {
          name: "stack",
          shape: "rectangle",
          x_centre: 1.9,
          y_centre: 0.0,
          width_m: 0.4,
          depth_m: 0.4,
          diameter_m: null,
          z_foot: 0.2,
          z_top: 2.2,
          height_m: 2.0,
          has_cap: true,
        },
      ],
      dimensions: [],
      missing: [],
    };
    const mesh = buildKilnMesh(richPreview);
    expect(mesh.faces.some((f) => f.layer === "earth")).toBe(true);
    expect(mesh.faces.some((f) => f.layer === "sub:car-deck")).toBe(true);
    expect(mesh.faces.some((f) => f.layer === "sub:car-frame")).toBe(true);
    expect(mesh.faces.some((f) => f.layer === "firebox:main:roof")).toBe(true);
    expect(mesh.faces.some((f) => f.layer === "firebox:main:grate")).toBe(true);
    expect(mesh.faces.some((f) => f.layer === "chimney:cap")).toBe(true);
    expect(mesh.faces.some((f) => f.part === "partition")).toBe(true);
  });

  it("supports Take roof off, Open doors & plugs, Cut in half, and steady cameraBounds across builders", () => {
    const basePreview = rectVaultPreview();
    const fullPreview = buildKilnMesh(basePreview);
    const noRoofPreview = buildKilnMesh(basePreview, { hideRoof: true });
    expect(noRoofPreview.faces.some((f) => f.layer.startsWith("roof:"))).toBe(false);
    expect(noRoofPreview.triangleCount).toBeLessThan(fullPreview.triangleCount);
    expect(noRoofPreview.cameraBounds?.max[2]).toBeGreaterThanOrEqual(
      fullPreview.bounds.max[2] - 0.8,
    );

    const previewWithOpenings: V2GeometryPreview = {
      ...basePreview,
      openings: [
        { name: "door-front", kind: "door", on_part: "chamber-1", face: "front", x_centre: 0, y_centre: 0, z_foot: 0, z_top: 0.6, width_m: 0.4, height_m: 0.6, diameter_m: null },
        { name: "plug-back", kind: "spy-plug", on_part: "chamber-1", face: "back", x_centre: 1.0, y_centre: 0, z_foot: 0.3, z_top: 0.4, width_m: 0.1, height_m: 0.1, diameter_m: null },
        { name: "plug-left", kind: "stoke-plug", on_part: "chamber-1", face: "left", x_centre: 0.5, y_centre: -0.35, z_foot: 0.2, z_top: 0.3, width_m: 0.1, height_m: 0.1, diameter_m: null },
        { name: "plug-right", kind: "plug", on_part: "chamber-1", face: "right", x_centre: 0.5, y_centre: 0.35, z_foot: 0.2, z_top: 0.3, width_m: 0.1, height_m: 0.1, diameter_m: null },
        { name: "plug-top", kind: "damper-plug", on_part: "chamber-1", face: "top", x_centre: 0.5, y_centre: 0, z_foot: 1.0, z_top: 1.1, width_m: 0.1, height_m: 0.1, diameter_m: null },
      ],
    };
    const closedOpenings = buildKilnMesh(previewWithOpenings);
    const openedOpenings = buildKilnMesh(previewWithOpenings, { openDoorsAndPlugs: true });
    expect(isPreviewDoorOrPlug(previewWithOpenings.openings![0]!)).toBe(true);
    const minXClosed = Math.min(...closedOpenings.faces.filter((f) => f.part === "door-front").map((f) => f.centroid[0]));
    const minXOpen = Math.min(...openedOpenings.faces.filter((f) => f.part === "door-front").map((f) => f.centroid[0]));
    expect(minXOpen).toBeCloseTo(minXClosed - 0.35, 4);

    // Lengthwise / crosswise section cuts on X-long schema-2 mesh (plus flip)
    const lengthHalf = buildKilnMesh(basePreview, { sectionCut: "lengthwise" });
    const lengthFlip = buildKilnMesh(basePreview, { sectionCut: "lengthwise", sectionFlip: true });
    const crossHalf = buildKilnMesh(basePreview, { sectionCut: "crosswise" });
    expect(lengthHalf.bounds.max[1]).toBeLessThanOrEqual(fullPreview.cameraBounds!.center[1] + 0.05);
    expect(lengthFlip.bounds.min[1]).toBeGreaterThanOrEqual(fullPreview.cameraBounds!.center[1] - 0.05);
    expect(crossHalf.bounds.max[0]).toBeLessThanOrEqual(fullPreview.cameraBounds!.center[0] + 0.05);
    expect(lengthHalf.cameraBounds).toEqual(fullPreview.cameraBounds);

    // clipFacesAtPlane edge cases (zero-denominator boundary and 1/2-vertex splits)
    const clippedBelow = clipFacesAtPlane(fullPreview.faces.slice(0, 6), 0, fullPreview.faces[0]!.vertices[0][0], "below");
    expect(clippedBelow.length).toBeGreaterThan(0);

    // Resolved CAD mesh: Roof off, Open doors & plugs (hinge, translate, default door/plug), Y-long section cut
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
    const cadModel: V2ResolvedMeshResponse = {
      id: "climbing-demo",
      name: "Climbing & Hinged Demo",
      units: "m",
      part_count: 11,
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
    const cadCrossCut = buildResolvedCadMesh(cadModel, { sectionCut: "crosswise" });
    expect(cadLenCut.bounds.max[0]).toBeLessThanOrEqual(0.05);
    expect(cadCrossCut.bounds.max[1]).toBeLessThanOrEqual(1.15);
    expect(cadLenCut.cameraBounds).toEqual(cadClosed.cameraBounds);
  });

  it("distinguishes tatami-fireclay-brick from standard firebrick and hides chamber overcoats cleanly", () => {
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

    const preview = rectVaultPreview();
    preview.roofs[0]!.layers = [{ material: "tatami-fireclay-brick", role: "hot-face", thickness_m: 0.15 }];
    const tatamiMesh = buildKilnMesh(preview);
    expect(tatamiMesh.faces.some((f) => f.layer === "roof:vault" && f.color === "#d9c29c")).toBe(true);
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
