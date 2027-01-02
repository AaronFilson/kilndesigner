// Zero-dependency 3D mesh converter and WebGL/SVG camera projection toolkit
// consuming schema: 3 OpenCascade V2ResolvedMeshResponse in SI meters (z up).

import type { V2ResolvedMeshResponse } from "./api";

export type Vec3 = readonly [number, number, number];
export type Vec2 = readonly [number, number];

export type SectionCutMode = "off" | "lengthwise" | "crosswise";

export interface Mesh3DOptions {
  /** Vertical cutaway fraction in [0, 1]; values < 1 clip geometry above zMin + frac * height. */
  cutawayFraction?: number;
  /** Half-section slice plane ("off", "lengthwise" along draft, or "crosswise" across arch). */
  sectionCut?: SectionCutMode;
  /** Reverse which half of the kiln is retained when `sectionCut` is active. */
  sectionFlip?: boolean;
  /** Omit overhead roof/arch/lid/cap layers while keeping walls and skewbacks visible. */
  hideRoof?: boolean;
  /** Pull plugs out of ports and swing/slide/pull doors open for interior inspection. */
  openDoorsAndPlugs?: boolean;
  /** Separate concentric layers and lift roofs/chimneys for inspection. */
  explodeLayers?: boolean;
  /** Omit outer clay/earth overcoat solids so individual laid brick courses remain visible. */
  hideOvercoat?: boolean;
  /** Omit steel frame, tie rods, rails, door hardware, and gaskets so brick courses are clear. */
  hideSteel?: boolean;
  /** Omit burner plumbing, manifolds, blowers, and burners from the resolved CAD scene. */
  hidePlumbing?: boolean;
}

export interface MeshFace3D {
  vertices: readonly [Vec3, Vec3, Vec3];
  normal: Vec3;
  centroid: Vec3;
  color: string;
  rgb: Vec3;
  part: string;
  layer: string;
}

export interface MeshBounds3D {
  min: Vec3;
  max: Vec3;
  center: Vec3;
  radius: number;
}

export interface KilnMesh3D {
  positions: Float32Array;
  normals: Float32Array;
  colors: Float32Array;
  triangleCount: number;
  faces: MeshFace3D[];
  bounds: MeshBounds3D;
  /** Unclipped, closed kiln bounds used to keep camera framing steady during inspection toggles. */
  cameraBounds?: MeshBounds3D;
}

export interface OrbitCameraOptions {
  target?: Vec3;
  azimuthDeg?: number;
  elevationDeg?: number;
  distance?: number;
  aspect?: number;
  fovDeg?: number;
  near?: number;
  far?: number;
}

export interface CameraMatrices {
  view: Float32Array;
  projection: Float32Array;
  viewProjection: Float32Array;
  eye: Vec3;
  forward: Vec3;
  right: Vec3;
  up: Vec3;
}

export interface SvgProjectionOptions extends OrbitCameraOptions {
  width?: number;
  height?: number;
  zoom?: number;
  backfaceCull?: boolean;
  cutawayFraction?: number;
}

export interface SvgProjectedFace {
  points: string;
  screenVertices: readonly [Vec2, Vec2, Vec2];
  depth: number;
  fill: string;
  part: string;
  layer: string;
}

const FALLBACK_COLOURS = [
  "#d99b66",
  "#c27d5a",
  "#a9b7c6",
  "#c9ba9b",
  "#8ea68e",
  "#b895a6",
] as const;

function materialHex(name: string, index: number): string {
  const lower = name.toLowerCase();
  if (/ifb|k23|k26|jm26|insul/.test(lower)) return "#e8c594";
  if (/tatami/.test(lower)) return "#d9c29c";
  if (/fire|hard|dense|hd|brick/.test(lower)) return "#c46d45";
  if (/wool|blanket|fib/.test(lower)) return "#d8dee9";
  if (/cast|concrete|mortar/.test(lower)) return "#b8b2a6";
  if (/steel|shell|iron/.test(lower)) return "#6d7a88";
  return FALLBACK_COLOURS[index % FALLBACK_COLOURS.length]!;
}

function hexToRgb(hex: string): Vec3 {
  const clean = hex.startsWith("#") ? hex.slice(1) : hex;
  const num = Number.parseInt(clean, 16);
  const r = ((num >> 16) & 0xff) / 255;
  const g = ((num >> 8) & 0xff) / 255;
  const b = (num & 0xff) / 255;
  return [r, g, b];
}

function sub3(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function cross3(a: Vec3, b: Vec3): Vec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function dot3(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function normalize3(v: Vec3): Vec3 {
  const len = Math.hypot(v[0], v[1], v[2]);
  if (len <= 1e-12) return [0, 0, 1];
  return [v[0] / len, v[1] / len, v[2] / len];
}

class MeshBuilder {
  readonly faces: MeshFace3D[] = [];

  addTri(
    a: Vec3,
    b: Vec3,
    c: Vec3,
    color: string,
    part: string,
    layer: string,
  ): void {
    const ab = sub3(b, a);
    const ac = sub3(c, a);
    const rawNormal = cross3(ab, ac);
    if (Math.hypot(rawNormal[0], rawNormal[1], rawNormal[2]) <= 1e-12) return;
    const normal = normalize3(rawNormal);
    const centroid: Vec3 = [
      (a[0] + b[0] + c[0]) / 3,
      (a[1] + b[1] + c[1]) / 3,
      (a[2] + b[2] + c[2]) / 3,
    ];
    this.faces.push({
      vertices: [a, b, c],
      normal,
      centroid,
      color,
      rgb: hexToRgb(color),
      part,
      layer,
    });
  }
}

const RESOLVED_ROOF_KINDS = new Set(["arch", "arch-backup", "lid", "cap", "fill"]);
const RESOLVED_OPENING_KINDS = new Set(["door", "plug"]);

/** True when a resolved CAD part closes the top of a chamber/kiln and should hide on Roof off. */
export function isResolvedRoofPart(part: { name: string; kind: string }): boolean {
  const k = part.kind.toLowerCase();
  if (RESOLVED_ROOF_KINDS.has(k)) return true;
  if (k === "overcoat" && /vault|arch|dome|roof|crown|top|kedo/i.test(part.name)) return true;
  if (k === "damper" && /crown|roof|top|lid|rim/i.test(part.name)) return true;
  if ((k === "steel" || k === "band") && /lid|roof|arch|crown/i.test(part.name)) return true;
  return false;
}

/** True when a resolved CAD part belongs to a kiln door or removable spy/stoke plug. */
export function isResolvedDoorOrPlugPart(part: { name: string; kind: string }): boolean {
  const k = part.kind.toLowerCase();
  if (RESOLVED_OPENING_KINDS.has(k)) return true;
  return (k === "steel" || k === "hardware") && /^door\b/i.test(part.name);
}

/** True when a resolved CAD part is structural steelwork, rail, hardware, or door gasket. */
export function isResolvedSteelPart(part: { kind: string }): boolean {
  return /steel|band|angle|iron|frame|hardware|rail|gasket/i.test(part.kind);
}

/** True when a resolved CAD part is burner plumbing, manifold, blower, or burner. */
export function isResolvedPlumbingPart(part: { kind: string }): boolean {
  return /plumbing|blower|burner|manifold/i.test(part.kind);
}

function finalizeBuilder(
  builder: MeshBuilder,
  options: Mesh3DOptions = {},
  envelopeBounds?: MeshBounds3D,
): KilnMesh3D {
  let faces = builder.faces;
  const rawBounds = computeBounds(faces);
  const cameraBounds = faces.length > 0 && envelopeBounds ? envelopeBounds : rawBounds;

  if (faces.length > 0 && options.sectionCut && options.sectionCut !== "off") {
    const dx = cameraBounds.max[0] - cameraBounds.min[0];
    const dy = cameraBounds.max[1] - cameraBounds.min[1];
    const axis: 0 | 1 =
      options.sectionCut === "lengthwise" ? (dx <= dy ? 0 : 1) : dx <= dy ? 1 : 0;
    const mid = (cameraBounds.min[axis] + cameraBounds.max[axis]) / 2;
    faces = clipFacesAtPlane(faces, axis, mid, options.sectionFlip ? "above" : "below");
  }

  if (options.cutawayFraction != null && options.cutawayFraction < 1 && faces.length > 0) {
    const frac = Math.max(0, Math.min(1, options.cutawayFraction));
    const zCut = cameraBounds.min[2] + frac * (cameraBounds.max[2] - cameraBounds.min[2]);
    faces = clipFacesAtPlane(faces, 2, zCut, "below");
  }

  const triangleCount = faces.length;
  const positions = new Float32Array(triangleCount * 9);
  const normals = new Float32Array(triangleCount * 9);
  const colors = new Float32Array(triangleCount * 9);

  faces.forEach((face, idx) => {
    const base = idx * 9;
    for (let k = 0; k < 3; k += 1) {
      const v = face.vertices[k]!;
      const o = base + k * 3;
      positions[o] = v[0];
      positions[o + 1] = v[1];
      positions[o + 2] = v[2];
      normals[o] = face.normal[0];
      normals[o + 1] = face.normal[1];
      normals[o + 2] = face.normal[2];
      colors[o] = face.rgb[0];
      colors[o + 1] = face.rgb[1];
      colors[o + 2] = face.rgb[2];
    }
  });

  return {
    positions,
    normals,
    colors,
    triangleCount,
    faces,
    bounds: computeBounds(faces),
    cameraBounds,
  };
}

function lerp3(a: Vec3, b: Vec3, t: number): Vec3 {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}

/** Clip mesh triangles against an axis-aligned section plane (`0=X`, `1=Y`, `2=Z`). */
export function clipFacesAtPlane(
  faces: readonly MeshFace3D[],
  axis: 0 | 1 | 2,
  coord: number,
  keepSide: "below" | "above" = "below",
): MeshFace3D[] {
  const out: MeshFace3D[] = [];
  const makeFace = (v0: Vec3, v1: Vec3, v2: Vec3, src: MeshFace3D): MeshFace3D => ({
    vertices: [v0, v1, v2],
    normal: src.normal,
    centroid: [(v0[0] + v1[0] + v2[0]) / 3, (v0[1] + v1[1] + v2[1]) / 3, (v0[2] + v1[2] + v2[2]) / 3],
    color: src.color,
    rgb: src.rgb,
    part: src.part,
    layer: src.layer,
  });
  const intersect = (p: Vec3, q: Vec3): Vec3 => {
    const denom = q[axis] - p[axis];
    const t = Math.abs(denom) <= 1e-12 ? 0 : (coord - p[axis]) / denom;
    return lerp3(p, q, t);
  };
  const isIn = (v: Vec3): boolean =>
    keepSide === "below" ? v[axis] - coord <= 1e-9 : coord - v[axis] <= 1e-9;

  for (const face of faces) {
    const [a, b, c] = face.vertices;
    const inA = isIn(a);
    const inB = isIn(b);
    const inC = isIn(c);
    const count = (inA ? 1 : 0) + (inB ? 1 : 0) + (inC ? 1 : 0);

    if (count === 3) {
      out.push(face);
    } else if (count === 1) {
      const [v0, v1, v2] = inA ? [a, b, c] : inB ? [b, c, a] : [c, a, b];
      out.push(makeFace(v0, intersect(v0, v1), intersect(v0, v2), face));
    } else if (count === 2) {
      const [v0, v1, v2] = !inC ? [a, b, c] : !inA ? [b, c, a] : [c, a, b];
      const p0 = intersect(v0, v2);
      const p1 = intersect(v1, v2);
      out.push(makeFace(v0, v1, p1, face));
      out.push(makeFace(v0, p1, p0, face));
    }
  }
  return out;
}

function computeBounds(faces: readonly MeshFace3D[]): MeshBounds3D {
  if (faces.length === 0) {
    return { min: [0, 0, 0], max: [0, 0, 0], center: [0, 0, 0], radius: 0 };
  }
  let minX = Infinity;
  let minY = Infinity;
  let minZ = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  let maxZ = -Infinity;

  for (const f of faces) {
    for (const v of f.vertices) {
      minX = Math.min(minX, v[0]);
      minY = Math.min(minY, v[1]);
      minZ = Math.min(minZ, v[2]);
      maxX = Math.max(maxX, v[0]);
      maxY = Math.max(maxY, v[1]);
      maxZ = Math.max(maxZ, v[2]);
    }
  }
  const center: Vec3 = [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2];
  let radius = 0;
  for (const f of faces) {
    for (const v of f.vertices) {
      radius = Math.max(
        radius,
        Math.hypot(v[0] - center[0], v[1] - center[1], v[2] - center[2]),
      );
    }
  }
  return {
    min: [minX, minY, minZ],
    max: [maxX, maxY, maxZ],
    center,
    radius,
  };
}

function resolvedPartHex(kind: string, material: string | null | undefined, index: number): string {
  const mat = (material ?? "").toLowerCase();
  const k = kind.toLowerCase();
  if (/gasket/.test(k)) return "#dcd6cc";
  if (/blower/.test(k)) return "#3b6ea5";
  if (/plumbing|manifold|burner/.test(k)) return "#3f4c59";
  if (/steel|band|angle|iron|frame|hardware|rail|element/.test(k) || /steel/.test(mat)) {
    return "#5a6878";
  }
  if (/shelf|post|kiln_furniture|furniture/.test(k)) return "#d8c7a8";
  if (/overcoat/.test(k)) return "#b59b7c";
  if (/hillside|bank|fill/.test(k)) return "#8d8273";
  if (/door/.test(k)) return "#e2c992";
  if (/plug|port/.test(k)) return "#8c5a3c";
  if (/grate|cap/.test(k)) return "#7b746b";
  if (/pier/.test(k)) return "#c97a4b";
  if (/tatami/.test(mat)) return "#d9c29c";
  if (/arch|crown|roof|dome/.test(k)) return "#d89560";
  if (/ifb|insul|blanket|fibre/.test(mat) || /insul/.test(k)) return "#e8c594";
  return materialHex(mat || k, index);
}

function varyMasonryHex(hex: string, name: string, kind: string): string {
  if (!/wall|firebox|arch|door|chimney|pier|skewback|bag-wall/i.test(kind)) return hex;
  let hash = 2166136261;
  for (let i = 0; i < name.length; i += 1) {
    hash ^= name.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const factor = 1 + (((hash >>> 0) % 13) - 6) * 0.01;
  const [r, g, b] = hexToRgb(hex);
  const toByte = (v: number) => Math.max(0, Math.min(255, Math.round(v * factor * 255)));
  return `#${[toByte(r), toByte(g), toByte(b)].map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

function transformOpenedVertex(
  v: Vec3,
  hinge: { pivotX: number; pivotY: number; cosA: number; sinA: number } | null,
  shift: Vec3,
): Vec3 {
  if (hinge) {
    const dx = v[0] - hinge.pivotX;
    const dy = v[1] - hinge.pivotY;
    return [
      hinge.pivotX + dx * hinge.cosA - dy * hinge.sinA,
      hinge.pivotY + dx * hinge.sinA + dy * hinge.cosA,
      v[2],
    ];
  }
  return [v[0] + shift[0], v[1] + shift[1], v[2] + shift[2]];
}

function resolvedOpenTransform(
  part: { name: string; kind: string; positions: readonly number[] },
  meshData: V2ResolvedMeshResponse,
  envCenter: Vec3,
  envHalf: Vec3,
  envMaxZ: number,
): { hinge: { pivotX: number; pivotY: number; cosA: number; sinA: number } | null; shift: Vec3 } {
  const art = meshData.articulations?.find((a) => {
    if (a.name_prefix && !part.name.toLowerCase().startsWith(a.name_prefix.toLowerCase())) {
      return false;
    }
    if (a.kind && part.kind.toLowerCase() !== a.kind.toLowerCase()) {
      return false;
    }
    return Boolean(a.name_prefix || a.kind);
  });
  if (art?.mode === "hinge" && art.pivot && art.angle_deg != null) {
    const rad = (art.angle_deg * Math.PI) / 180;
    return {
      hinge: {
        pivotX: art.pivot[0] ?? 0,
        pivotY: art.pivot[1] ?? 0,
        cosA: Math.cos(rad),
        sinA: Math.sin(rad),
      },
      shift: [0, 0, 0],
    };
  }
  if (art?.mode === "translate" && art.offset) {
    return {
      hinge: null,
      shift: [art.offset[0] ?? 0, art.offset[1] ?? 0, art.offset[2] ?? 0],
    };
  }
  if (!isResolvedDoorOrPlugPart(part) || part.positions.length < 3) {
    return { hinge: null, shift: [0, 0, 0] };
  }

  let minX = Infinity;
  let minY = Infinity;
  let minZ = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  let maxZ = -Infinity;
  for (let i = 0; i + 2 < part.positions.length; i += 3) {
    const x = part.positions[i]!;
    const y = part.positions[i + 1]!;
    const z = part.positions[i + 2]!;
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    minZ = Math.min(minZ, z);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
    maxZ = Math.max(maxZ, z);
  }
  const px = (minX + maxX) / 2;
  const py = (minY + maxY) / 2;
  const pz = (minZ + maxZ) / 2;
  const isPlug = part.kind.toLowerCase() === "plug";
  if (isPlug && pz > envMaxZ - 0.14 && /top|crown|roof|lid|chimney/i.test(part.name)) {
    return { hinge: null, shift: [0, 0, Math.max(0.2, (maxZ - minZ) * 1.4)] };
  }
  const nx = (px - envCenter[0]) / Math.max(envHalf[0], 0.1);
  const ny = (py - envCenter[1]) / Math.max(envHalf[1], 0.1);
  if (Math.abs(nx) >= Math.abs(ny)) {
    const dist = isPlug ? Math.max(0.2, (maxX - minX) * 1.4) : 0.55;
    return { hinge: null, shift: [(nx < 0 ? -1 : 1) * dist, 0, 0] };
  }
  const dist = isPlug ? Math.max(0.2, (maxY - minY) * 1.4) : 0.55;
  return { hinge: null, shift: [0, (ny < 0 ? -1 : 1) * dist, 0] };
}

/**
 * Convert an OpenCascade B-rep ``V2ResolvedMeshResponse`` (indexed triangle parts) into
 * flat-shaded ``KilnMesh3D`` buffers suitable for both WebGL and SVG fallback projection.
 */
export function buildResolvedCadMesh(
  meshData: V2ResolvedMeshResponse,
  options: Mesh3DOptions = {},
): KilnMesh3D {
  const builder = new MeshBuilder();
  const explodeShift = options.explodeLayers === true ? 0.015 : 0;
  const hideOvercoat = options.hideOvercoat === true;
  const hideSteel = options.hideSteel === true;
  const hidePlumbing = options.hidePlumbing === true;
  const hideRoof = options.hideRoof === true;
  const openDoorsAndPlugs = options.openDoorsAndPlugs === true;

  const bMin: Vec3 = [
    meshData.bounds.min[0] ?? 0,
    meshData.bounds.min[1] ?? 0,
    meshData.bounds.min[2] ?? 0,
  ];
  const bMax: Vec3 = [
    meshData.bounds.max[0] ?? 0,
    meshData.bounds.max[1] ?? 0,
    meshData.bounds.max[2] ?? 0,
  ];
  const envCenter: Vec3 = [
    (bMin[0] + bMax[0]) / 2,
    (bMin[1] + bMax[1]) / 2,
    (bMin[2] + bMax[2]) / 2,
  ];
  const envHalf: Vec3 = [
    (bMax[0] - bMin[0]) / 2,
    (bMax[1] - bMin[1]) / 2,
    (bMax[2] - bMin[2]) / 2,
  ];
  const envelopeBounds: MeshBounds3D = {
    min: bMin,
    max: bMax,
    center: envCenter,
    radius: Math.hypot(envHalf[0], envHalf[1], envHalf[2]),
  };

  meshData.parts.forEach((part, idx) => {
    if (hideOvercoat && part.kind.toLowerCase() === "overcoat") {
      return;
    }
    if (hideSteel && isResolvedSteelPart(part)) {
      return;
    }
    if (hidePlumbing && isResolvedPlumbingPart(part)) {
      return;
    }
    if (hideRoof && isResolvedRoofPart(part)) {
      return;
    }
    const color = varyMasonryHex(
      resolvedPartHex(part.kind, part.material, idx),
      part.name,
      part.kind,
    );
    const pos = part.positions;
    const indices = part.indices;
    const dz = /roof|arch|crown|chimney/.test(part.kind.toLowerCase()) ? explodeShift * 4 : 0;
    const openXf = openDoorsAndPlugs
      ? resolvedOpenTransform(part, meshData, envCenter, envHalf, bMax[2])
      : null;

    for (let t = 0; t + 2 < indices.length; t += 3) {
      const i0 = indices[t]! * 3;
      const i1 = indices[t + 1]! * 3;
      const i2 = indices[t + 2]! * 3;
      if (
        i0 + 2 >= pos.length ||
        i1 + 2 >= pos.length ||
        i2 + 2 >= pos.length
      ) {
        continue;
      }
      const raw0: Vec3 = [pos[i0]!, pos[i0 + 1]!, pos[i0 + 2]! + dz];
      const raw1: Vec3 = [pos[i1]!, pos[i1 + 1]!, pos[i1 + 2]! + dz];
      const raw2: Vec3 = [pos[i2]!, pos[i2 + 1]!, pos[i2 + 2]! + dz];
      const v0 = openXf ? transformOpenedVertex(raw0, openXf.hinge, openXf.shift) : raw0;
      const v1 = openXf ? transformOpenedVertex(raw1, openXf.hinge, openXf.shift) : raw1;
      const v2 = openXf ? transformOpenedVertex(raw2, openXf.hinge, openXf.shift) : raw2;
      builder.addTri(v0, v1, v2, color, part.name, part.kind);
    }
  });

  return finalizeBuilder(builder, options, envelopeBounds);
}

function multiplyMat4(a: Float32Array, b: Float32Array): Float32Array {
  const out = new Float32Array(16);
  for (let col = 0; col < 4; col += 1) {
    for (let row = 0; row < 4; row += 1) {
      out[col * 4 + row] =
        a[0 * 4 + row]! * b[col * 4 + 0]! +
        a[1 * 4 + row]! * b[col * 4 + 1]! +
        a[2 * 4 + row]! * b[col * 4 + 2]! +
        a[3 * 4 + row]! * b[col * 4 + 3]!;
    }
  }
  return out;
}

/**
 * Compute column-major 4x4 WebGL view, perspective projection, and viewProjection matrices
 * for an orbital camera around `target` in z-up world coordinates.
 */
export function orbitCameraMatrix(options: OrbitCameraOptions = {}): CameraMatrices {
  const target = options.target ?? [0, 0, 0];
  const az = ((options.azimuthDeg ?? 35) * Math.PI) / 180;
  const clampedEl = Math.max(-89.5, Math.min(89.5, options.elevationDeg ?? 25));
  const el = (clampedEl * Math.PI) / 180;
  const dist = Math.max(options.distance ?? 3, 0.05);
  const aspect = Math.max(options.aspect ?? 16 / 10, 0.01);
  const fovRad = ((options.fovDeg ?? 45) * Math.PI) / 180;
  const near = Math.max(options.near ?? 0.05, 1e-4);
  const far = Math.max(options.far ?? 100, near + 1);

  const eye: Vec3 = [
    target[0] + dist * Math.cos(el) * Math.cos(az),
    target[1] + dist * Math.cos(el) * Math.sin(az),
    target[2] + dist * Math.sin(el),
  ];

  const forward = normalize3(sub3(target, eye));
  const right = normalize3(cross3(forward, [0, 0, 1]));
  const up = cross3(right, forward);

  const view = new Float32Array([
    right[0],
    up[0],
    -forward[0],
    0,
    right[1],
    up[1],
    -forward[1],
    0,
    right[2],
    up[2],
    -forward[2],
    0,
    -dot3(right, eye),
    -dot3(up, eye),
    dot3(forward, eye),
    1,
  ]);

  const f = 1 / Math.tan(fovRad / 2);
  const nf = 1 / (near - far);
  const projection = new Float32Array([
    f / aspect,
    0,
    0,
    0,
    0,
    f,
    0,
    0,
    0,
    0,
    (far + near) * nf,
    -1,
    0,
    0,
    2 * far * near * nf,
    0,
  ]);

  return {
    view,
    projection,
    viewProjection: multiplyMat4(projection, view),
    eye,
    forward,
    right,
    up,
  };
}

function projectPoint(vp: Float32Array, p: Vec3, width: number, height: number): [number, number, number] | null {
  const x = p[0];
  const y = p[1];
  const z = p[2];
  const cx = vp[0]! * x + vp[4]! * y + vp[8]! * z + vp[12]!;
  const cy = vp[1]! * x + vp[5]! * y + vp[9]! * z + vp[13]!;
  const cw = vp[3]! * x + vp[7]! * y + vp[11]! * z + vp[15]!;
  if (cw <= 1e-6) return null;
  const ndcX = cx / cw;
  const ndcY = cy / cw;
  return [(ndcX * 0.5 + 0.5) * width, (0.5 - ndcY * 0.5) * height, cw];
}

function shadeRgb(rgb: Vec3, intensity: number): string {
  const r = Math.max(0, Math.min(255, Math.round(rgb[0] * intensity * 255)));
  const g = Math.max(0, Math.min(255, Math.round(rgb[1] * intensity * 255)));
  const b = Math.max(0, Math.min(255, Math.round(rgb[2] * intensity * 255)));
  return `rgb(${r}, ${g}, ${b})`;
}

const LIGHT_DIR = normalize3([0.45, 0.35, 0.82]);

/**
 * Project a 3D kiln mesh onto a 2D SVG viewport using painter's algorithm sorting,
 * providing a crisp zero-dependency fallback whenever WebGL is unavailable.
 */
export function projectMeshToSvgFaces(
  mesh: KilnMesh3D,
  options: SvgProjectionOptions = {},
): SvgProjectedFace[] {
  if (mesh.faces.length === 0) return [];

  const frameBounds = mesh.cameraBounds ?? mesh.bounds;
  let faces: readonly MeshFace3D[] = mesh.faces;
  if (options.cutawayFraction != null && options.cutawayFraction < 1) {
    const frac = Math.max(0, Math.min(1, options.cutawayFraction));
    const zCut = frameBounds.min[2] + frac * (frameBounds.max[2] - frameBounds.min[2]);
    faces = clipFacesAtPlane(faces, 2, zCut, "below");
  }

  const width = options.width ?? 640;
  const height = options.height ?? 400;
  const zoom = Math.max(options.zoom ?? 1, 0.1);
  const autoDistance = Math.max(frameBounds.radius * 2.6, 1.2) / zoom;
  const camera = orbitCameraMatrix({
    target: options.target ?? frameBounds.center,
    azimuthDeg: options.azimuthDeg,
    elevationDeg: options.elevationDeg,
    distance: options.distance != null ? options.distance / zoom : autoDistance,
    aspect: options.aspect ?? width / height,
    fovDeg: options.fovDeg,
    near: options.near,
    far: options.far,
  });

  const cull = options.backfaceCull ?? true;
  const projected: SvgProjectedFace[] = [];

  for (const face of faces) {
    const viewDot = dot3(face.normal, sub3(camera.eye, face.centroid));
    if (cull && viewDot <= 0) {
      continue;
    }
    const p0 = projectPoint(camera.viewProjection, face.vertices[0], width, height);
    const p1 = projectPoint(camera.viewProjection, face.vertices[1], width, height);
    const p2 = projectPoint(camera.viewProjection, face.vertices[2], width, height);
    if (!p0 || !p1 || !p2) continue;

    const depth = (p0[2] + p1[2] + p2[2]) / 3;
    const isBackface = viewDot <= 0;
    const diffuse = Math.max(0, dot3(face.normal, LIGHT_DIR) * (isBackface ? -1 : 1));
    const rgb: Vec3 = isBackface
      ? [
          face.rgb[0] * 0.65 + 0.42 * 0.35,
          face.rgb[1] * 0.65 + 0.24 * 0.35,
          face.rgb[2] * 0.65 + 0.16 * 0.35,
        ]
      : face.rgb;
    const fill = shadeRgb(rgb, 0.55 + 0.45 * diffuse);
    const s0: Vec2 = [p0[0], p0[1]];
    const s1: Vec2 = [p1[0], p1[1]];
    const s2: Vec2 = [p2[0], p2[1]];
    const points = `${s0[0].toFixed(1)},${s0[1].toFixed(1)} ${s1[0].toFixed(1)},${s1[1].toFixed(1)} ${s2[0].toFixed(1)},${s2[1].toFixed(1)}`;
    projected.push({
      points,
      screenVertices: [s0, s1, s2],
      depth,
      fill,
      part: face.part,
      layer: face.layer,
    });
  }

  projected.sort((a, b) => b.depth - a.depth);
  return projected;
}
