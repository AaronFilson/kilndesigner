// Zero-dependency 3D mesh generator and WebGL/SVG camera projection toolkit
// consuming V2GeometryPreview in SI meters (x along draft, y across, z up).

import type {
  BagWall2D,
  Chimney2D,
  Firebox2D,
  Flue2D,
  Opening2D,
  PlanChamber2D,
  SectionRoof2D,
  Setting2D,
  Substructure2D,
  V2GeometryPreview,
  V2ResolvedMeshResponse,
  Wall2D,
} from "./geometryTypes";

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
  /** Separate concentric wall layers outward and lift roofs/chimneys for inspection. */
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

function signedArea2D(poly: readonly Vec2[]): number {
  let sum = 0;
  for (let i = 0; i < poly.length; i += 1) {
    const a = poly[i]!;
    const b = poly[(i + 1) % poly.length]!;
    sum += a[0] * b[1] - b[0] * a[1];
  }
  return 0.5 * sum;
}

function ensureCCW(poly: readonly Vec2[]): Vec2[] {
  const copy = [...poly];
  if (copy.length >= 3 && signedArea2D(copy) < 0) {
    copy.reverse();
  }
  return copy;
}

function offsetPolygonOutward(ccwPoly: readonly Vec2[], offset: number): Vec2[] {
  if (offset === 0 || ccwPoly.length < 3) return [...ccwPoly];
  const n = ccwPoly.length;
  const edgeNormals: Vec2[] = [];
  for (let i = 0; i < n; i += 1) {
    const p0 = ccwPoly[i]!;
    const p1 = ccwPoly[(i + 1) % n]!;
    const dx = p1[0] - p0[0];
    const dy = p1[1] - p0[1];
    const len = Math.hypot(dx, dy);
    edgeNormals.push(len > 1e-12 ? [dy / len, -dx / len] : [0, 0]);
  }
  const out: Vec2[] = [];
  for (let i = 0; i < n; i += 1) {
    const p = ccwPoly[i]!;
    const nPrev = edgeNormals[(i - 1 + n) % n]!;
    const nCurr = edgeNormals[i]!;
    const bx = nPrev[0] + nCurr[0];
    const by = nPrev[1] + nCurr[1];
    const blen = Math.hypot(bx, by);
    if (blen < 1e-9) {
      out.push([p[0] + nCurr[0] * offset, p[1] + nCurr[1] * offset]);
      continue;
    }
    const ux = bx / blen;
    const uy = by / blen;
    const denom = Math.max(ux * nCurr[0] + uy * nCurr[1], 0.5);
    const miter = offset / denom;
    out.push([p[0] + ux * miter, p[1] + uy * miter]);
  }
  return out;
}

function pointInTriangle2D(p: Vec2, a: Vec2, b: Vec2, c: Vec2): boolean {
  const cross = (u: Vec2, v: Vec2, w: Vec2) =>
    (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0]);
  const c1 = cross(a, b, p);
  const c2 = cross(b, c, p);
  const c3 = cross(c, a, p);
  return c1 > 1e-11 && c2 > 1e-11 && c3 > 1e-11;
}

function triangulateCCW(poly: readonly Vec2[]): [number, number, number][] {
  const n = poly.length;
  if (n < 3) return [];
  if (n === 3) return [[0, 1, 2]];

  const indices = poly.map((_, idx) => idx);
  const tris: [number, number, number][] = [];
  let guard = n * n;

  while (indices.length > 3 && guard > 0) {
    guard -= 1;
    let clipped = false;
    const m = indices.length;
    for (let i = 0; i < m; i += 1) {
      const iPrev = indices[(i - 1 + m) % m]!;
      const iCurr = indices[i]!;
      const iNext = indices[(i + 1) % m]!;
      const a = poly[iPrev]!;
      const b = poly[iCurr]!;
      const c = poly[iNext]!;
      const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (cross <= 1e-12) continue;

      let containsOther = false;
      for (let j = 0; j < m; j += 1) {
        const idx = indices[j]!;
        if (idx === iPrev || idx === iCurr || idx === iNext) continue;
        if (pointInTriangle2D(poly[idx]!, a, b, c)) {
          containsOther = true;
          break;
        }
      }
      if (!containsOther) {
        tris.push([iPrev, iCurr, iNext]);
        indices.splice(i, 1);
        clipped = true;
        break;
      }
    }
    if (!clipped) break;
  }

  for (let i = 1; i + 1 < indices.length; i += 1) {
    tris.push([indices[0]!, indices[i]!, indices[i + 1]!]);
  }
  return tris;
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

  addQuad(
    a: Vec3,
    b: Vec3,
    c: Vec3,
    d: Vec3,
    color: string,
    part: string,
    layer: string,
  ): void {
    this.addTri(a, b, c, color, part, layer);
    this.addTri(a, c, d, color, part, layer);
  }

  addBox(
    x0: number,
    x1: number,
    y0: number,
    y1: number,
    z0: number,
    z1: number,
    color: string,
    part: string,
    layer: string,
  ): void {
    if (x1 <= x0 || y1 <= y0 || z1 <= z0) return;
    const p000: Vec3 = [x0, y0, z0];
    const p100: Vec3 = [x1, y0, z0];
    const p110: Vec3 = [x1, y1, z0];
    const p010: Vec3 = [x0, y1, z0];
    const p001: Vec3 = [x0, y0, z1];
    const p101: Vec3 = [x1, y0, z1];
    const p111: Vec3 = [x1, y1, z1];
    const p011: Vec3 = [x0, y1, z1];

    // Bottom (-z) & Top (+z)
    this.addQuad(p000, p010, p110, p100, color, part, layer);
    this.addQuad(p001, p101, p111, p011, color, part, layer);
    // Front (-y) & Back (+y)
    this.addQuad(p000, p100, p101, p001, color, part, layer);
    this.addQuad(p110, p010, p011, p111, color, part, layer);
    // Left (-x) & Right (+x)
    this.addQuad(p010, p000, p001, p011, color, part, layer);
    this.addQuad(p100, p110, p111, p101, color, part, layer);
  }

  addPrism(
    ccwPoly: readonly Vec2[],
    z0: number,
    z1: number,
    color: string,
    part: string,
    layer: string,
  ): void {
    if (ccwPoly.length < 3 || z1 <= z0) return;
    const tris = triangulateCCW(ccwPoly);
    for (const [i0, i1, i2] of tris) {
      const p0 = ccwPoly[i0]!;
      const p1 = ccwPoly[i1]!;
      const p2 = ccwPoly[i2]!;
      this.addTri(
        [p0[0], p0[1], z1],
        [p1[0], p1[1], z1],
        [p2[0], p2[1], z1],
        color,
        part,
        layer,
      );
      this.addTri(
        [p0[0], p0[1], z0],
        [p2[0], p2[1], z0],
        [p1[0], p1[1], z0],
        color,
        part,
        layer,
      );
    }
    const n = ccwPoly.length;
    for (let i = 0; i < n; i += 1) {
      const a = ccwPoly[i]!;
      const b = ccwPoly[(i + 1) % n]!;
      this.addQuad(
        [a[0], a[1], z0],
        [b[0], b[1], z0],
        [b[0], b[1], z1],
        [a[0], a[1], z1],
        color,
        part,
        layer,
      );
    }
  }

  addRingPrism(
    innerCCW: readonly Vec2[],
    outerCCW: readonly Vec2[],
    z0: number,
    z1: number,
    color: string,
    part: string,
    layer: string,
  ): void {
    this.addFrustumPrism(innerCCW, outerCCW, z0, innerCCW, outerCCW, z1, color, part, layer);
  }

  addFrustumPrism(
    innerBottomCCW: readonly Vec2[],
    outerBottomCCW: readonly Vec2[],
    z0: number,
    innerTopCCW: readonly Vec2[],
    outerTopCCW: readonly Vec2[],
    z1: number,
    color: string,
    part: string,
    layer: string,
  ): void {
    const n = innerBottomCCW.length;
    if (
      n < 3 ||
      outerBottomCCW.length !== n ||
      innerTopCCW.length !== n ||
      outerTopCCW.length !== n ||
      z1 <= z0
    ) {
      return;
    }
    for (let i = 0; i < n; i += 1) {
      const j = (i + 1) % n;
      const inB0 = innerBottomCCW[i]!;
      const inB1 = innerBottomCCW[j]!;
      const outB0 = outerBottomCCW[i]!;
      const outB1 = outerBottomCCW[j]!;
      const inT0 = innerTopCCW[i]!;
      const inT1 = innerTopCCW[j]!;
      const outT0 = outerTopCCW[i]!;
      const outT1 = outerTopCCW[j]!;

      // Outer wall (outward normal)
      this.addQuad(
        [outB0[0], outB0[1], z0],
        [outB1[0], outB1[1], z0],
        [outT1[0], outT1[1], z1],
        [outT0[0], outT0[1], z1],
        color,
        part,
        layer,
      );
      // Inner wall (inward normal)
      this.addQuad(
        [inB1[0], inB1[1], z0],
        [inB0[0], inB0[1], z0],
        [inT0[0], inT0[1], z1],
        [inT1[0], inT1[1], z1],
        color,
        part,
        layer,
      );
      // Top rim (+z)
      this.addQuad(
        [outT0[0], outT0[1], z1],
        [outT1[0], outT1[1], z1],
        [inT1[0], inT1[1], z1],
        [inT0[0], inT0[1], z1],
        color,
        part,
        layer,
      );
      // Bottom rim (-z)
      this.addQuad(
        [inB0[0], inB0[1], z0],
        [inB1[0], inB1[1], z0],
        [outB1[0], outB1[1], z0],
        [outB0[0], outB0[1], z0],
        color,
        part,
        layer,
      );
    }
  }
}

function cleanPolygon(raw: number[][], ch: PlanChamber2D): Vec2[] {
  if (raw.length >= 3) {
    const pts: Vec2[] = raw.map((p) => [p[0] ?? 0, p[1] ?? 0]);
    const first = pts[0]!;
    const last = pts[pts.length - 1]!;
    if (pts.length > 3 && Math.hypot(first[0] - last[0], first[1] - last[1]) < 1e-7) {
      pts.pop();
    }
    return ensureCCW(pts);
  }
  return ensureCCW([
    [ch.x_min, ch.y_min],
    [ch.x_max, ch.y_min],
    [ch.x_max, ch.y_max],
    [ch.x_min, ch.y_max],
  ]);
}

function buildChamber(
  builder: MeshBuilder,
  chamber: PlanChamber2D,
  explodeLayers: boolean,
  materialIndex: Map<string, number>,
): void {
  const innerPoly = cleanPolygon(chamber.polygon, chamber);
  const zFloor = chamber.z_floor;
  const zTop = chamber.z_top ?? zFloor + 0.6;
  const zWallTop = chamber.spandrel_top_z ?? zTop;
  const floorThickness = chamber.floor_thickness_m ?? 0.08;

  const layers =
    chamber.wall_layers.length > 0
      ? chamber.wall_layers
      : [{ material: "Brick", role: null, thickness_m: 0.114 }];

  const totalWall = layers.reduce((s, l) => s + l.thickness_m, 0);
  const wf = chamber.wall_front_m ?? totalWall;
  const wb = chamber.wall_back_m ?? totalWall;
  const wl = chamber.wall_left_m ?? totalWall;
  const wr = chamber.wall_right_m ?? totalWall;
  const isRectPlan =
    chamber.plan !== "circle" && chamber.plan !== "polygon" && chamber.plan !== "outline";
  const hasPerFace =
    Math.abs(wf - wb) > 1e-4 || Math.abs(wl - wr) > 1e-4 || Math.abs(wf - wl) > 1e-4;

  if (isRectPlan) {
    builder.addBox(
      chamber.x_min - wf,
      chamber.x_max + wb,
      chamber.y_min - wr,
      chamber.y_max + wl,
      zFloor - floorThickness,
      zFloor,
      "#9e9589",
      chamber.name,
      "floor",
    );
  } else {
    const outerFloorPoly = offsetPolygonOutward(innerPoly, totalWall);
    builder.addPrism(
      outerFloorPoly,
      zFloor - floorThickness,
      zFloor,
      "#9e9589",
      chamber.name,
      "floor",
    );
  }

  if (isRectPlan && hasPerFace) {
    const firstMat = layers[0]!.material;
    if (!materialIndex.has(firstMat)) {
      materialIndex.set(firstMat, materialIndex.size);
    }
    const color = materialHex(firstMat, materialIndex.get(firstMat)!);
    const layerName = `wall:${firstMat}`;
    if (wf > 0) {
      builder.addBox(
        chamber.x_min - wf,
        chamber.x_min,
        chamber.y_min - wr,
        chamber.y_max + wl,
        zFloor,
        zWallTop,
        color,
        chamber.name,
        layerName,
      );
    }
    if (wb > 0) {
      builder.addBox(
        chamber.x_max,
        chamber.x_max + wb,
        chamber.y_min - wr,
        chamber.y_max + wl,
        zFloor,
        zWallTop,
        color,
        chamber.name,
        layerName,
      );
    }
    if (wl > 0) {
      builder.addBox(
        chamber.x_min,
        chamber.x_max,
        chamber.y_max,
        chamber.y_max + wl,
        zFloor,
        zTop,
        color,
        chamber.name,
        layerName,
      );
    }
    if (wr > 0) {
      builder.addBox(
        chamber.x_min,
        chamber.x_max,
        chamber.y_min - wr,
        chamber.y_min,
        zFloor,
        zTop,
        color,
        chamber.name,
        layerName,
      );
    }
    return;
  }

  let innerOffset = 0;
  layers.forEach((layer, idx) => {
    if (!materialIndex.has(layer.material)) {
      materialIndex.set(layer.material, materialIndex.size);
    }
    const color = materialHex(layer.material, materialIndex.get(layer.material)!);
    const gap = explodeLayers ? idx * 0.03 : 0;
    const ringIn = offsetPolygonOutward(innerPoly, innerOffset + gap);
    const ringOut = offsetPolygonOutward(innerPoly, innerOffset + layer.thickness_m + gap);
    builder.addRingPrism(
      ringIn,
      ringOut,
      zFloor,
      zTop,
      color,
      chamber.name,
      `wall:${layer.material}`,
    );
    innerOffset += layer.thickness_m;
  });
}

function buildWall(
  builder: MeshBuilder,
  wall: Wall2D,
  materialIndex: Map<string, number>,
): void {
  const mat = wall.layers?.[0]?.material ?? "Brick";
  if (!materialIndex.has(mat)) {
    materialIndex.set(mat, materialIndex.size);
  }
  const color = materialHex(mat, materialIndex.get(mat)!);
  builder.addBox(
    wall.x_min,
    wall.x_max,
    wall.y_min,
    wall.y_max,
    wall.z_foot,
    wall.z_top,
    color,
    wall.name,
    `wall:${mat}`,
  );
}

function buildSubstructure(builder: MeshBuilder, sub: Substructure2D): void {
  const polyXz = sub.polygon_xz ?? [];
  if (sub.kind === "hillside" && polyXz.length >= 3) {
    const pts: Vec2[] = polyXz.map((p) => [p[0] ?? 0, p[1] ?? 0]);
    const color = "#8d7b68";
    const y0 = sub.y_min;
    const y1 = sub.y_max;
    for (let i = 0; i + 1 < pts.length; i += 1) {
      const p0 = pts[i]!;
      const p1 = pts[i + 1]!;
      builder.addQuad(
        [p0[0], y0, p0[1]],
        [p1[0], y0, p1[1]],
        [p1[0], y1, p1[1]],
        [p0[0], y1, p0[1]],
        color,
        sub.name,
        "earth",
      );
    }
    return;
  }
  const color =
    sub.kind === "car-frame" || sub.kind === "rail"
      ? "#4b5563"
      : sub.kind === "car-deck"
        ? "#d8c7a8"
        : sub.kind === "floor"
          ? "#9e9589"
          : "#78716c";
  builder.addBox(
    sub.x_min,
    sub.x_max,
    sub.y_min,
    sub.y_max,
    sub.z_min,
    sub.z_max,
    color,
    sub.name,
    `sub:${sub.kind}`,
  );
}

function resampleCurve(pts: readonly Vec2[], targetLen: number): Vec2[] {
  if (pts.length === targetLen) return [...pts];
  const out: Vec2[] = [];
  const maxIdx = pts.length - 1;
  for (let i = 0; i < targetLen; i += 1) {
    const t = targetLen === 1 ? 0 : (i / (targetLen - 1)) * maxIdx;
    const lo = Math.floor(t);
    const hi = Math.min(lo + 1, maxIdx);
    const frac = t - lo;
    const a = pts[lo]!;
    const b = pts[hi]!;
    out.push([a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac]);
  }
  return out;
}

function buildDomeRoof(
  builder: MeshBuilder,
  roof: SectionRoof2D,
  covered: readonly PlanChamber2D[],
  zOffset: number,
  color: string,
): void {
  const ch = covered[0];
  const xMin = ch ? Math.min(...covered.map((c) => c.x_min)) : -(roof.span_m ?? 0.8) / 2;
  const xMax = ch ? Math.max(...covered.map((c) => c.x_max)) : (roof.span_m ?? 0.8) / 2;
  const yMin = ch ? Math.min(...covered.map((c) => c.y_min)) : -0.4;
  const yMax = ch ? Math.max(...covered.map((c) => c.y_max)) : 0.4;
  const cx = 0.5 * (xMin + xMax);
  const cy = 0.5 * (yMin + yMax);
  const rx = Math.max(0.5 * (xMax - xMin), 0.1);
  const ry = Math.max(0.5 * (yMax - yMin), 0.1);

  const zSpring = (roof.z_springing ?? ch?.z_top ?? 0.7) + zOffset;
  const rise = Math.max(roof.rise_m ?? (roof.z_crown != null ? roof.z_crown + zOffset - zSpring : 0.35), 0.05);
  const thick = Math.max(roof.thickness_m, 0.08);
  const wallThick = ch ? ch.wall_layers.reduce((s, l) => s + l.thickness_m, 0) : 0;
  const layer = "roof:dome";

  const rings = 10;
  const slices = ch?.sides && ch.sides >= 3 ? ch.sides : 20;
  const isPolyPlan = ch?.plan === "polygon" && (ch?.sides ?? 0) >= 3;
  const isRectPlan = ch?.plan === "rectangle" || ch?.plan === "square";
  const angleBase = isPolyPlan ? -Math.PI / 2 + Math.PI / slices : 0;

  const ringPoint = (u: number, angle: number, zVal: number, radScale: number): Vec3 => {
    const ca = Math.cos(angle);
    const sa = Math.sin(angle);
    let shapeScale = 1;
    if (isRectPlan) {
      const boxFactor = 1 / Math.max(Math.abs(ca), Math.abs(sa), 1e-6);
      shapeScale = 1 + u * (boxFactor - 1);
    }
    return [
      cx + u * rx * radScale * shapeScale * ca,
      cy + u * ry * radScale * shapeScale * sa,
      zVal,
    ];
  };

  // Parabolic / hemispherical dome profile from crown (u=0) to springing (u=1)
  const intrProfile = (u: number): number => zSpring + rise * (1 - u * u);
  const extrProfile = (u: number): number => zSpring + rise * (1 - u * u) + thick;
  const outerScale = 1 + Math.max(wallThick, thick) / Math.max(Math.min(rx, ry), 0.1);

  for (let r = 0; r < rings; r += 1) {
    const u0 = r / rings;
    const u1 = (r + 1) / rings;
    const zi0 = intrProfile(u0);
    const zi1 = intrProfile(u1);
    const ze0 = extrProfile(u0);
    const ze1 = extrProfile(u1);

    for (let s = 0; s < slices; s += 1) {
      const a0 = angleBase + (2 * Math.PI * s) / slices;
      const a1 = angleBase + (2 * Math.PI * (s + 1)) / slices;

      // Extrados (+outward/up)
      if (r === 0) {
        builder.addTri(
          [cx, cy, ze0],
          ringPoint(u1, a0, ze1, outerScale),
          ringPoint(u1, a1, ze1, outerScale),
          color,
          roof.name,
          layer,
        );
        // Intrados (-inward/down)
        builder.addTri(
          [cx, cy, zi0],
          ringPoint(u1, a1, zi1, 1),
          ringPoint(u1, a0, zi1, 1),
          color,
          roof.name,
          layer,
        );
      } else {
        builder.addQuad(
          ringPoint(u0, a0, ze0, outerScale),
          ringPoint(u1, a0, ze1, outerScale),
          ringPoint(u1, a1, ze1, outerScale),
          ringPoint(u0, a1, ze0, outerScale),
          color,
          roof.name,
          layer,
        );
        builder.addQuad(
          ringPoint(u0, a1, zi0, 1),
          ringPoint(u1, a1, zi1, 1),
          ringPoint(u1, a0, zi1, 1),
          ringPoint(u0, a0, zi0, 1),
          color,
          roof.name,
          layer,
        );
      }

      // Springing rim at u = 1
      if (r === rings - 1) {
        builder.addQuad(
          ringPoint(1, a0, zi1, 1),
          ringPoint(1, a1, zi1, 1),
          ringPoint(1, a1, ze1, outerScale),
          ringPoint(1, a0, ze1, outerScale),
          color,
          roof.name,
          layer,
        );
      }
    }
  }
}

function buildRoof(
  builder: MeshBuilder,
  roof: SectionRoof2D,
  chambers: readonly PlanChamber2D[],
  explodeLayers: boolean,
  materialIndex: Map<string, number>,
): void {
  if (roof.form === "open" && roof.thickness_m <= 0) return;

  const firstMat = roof.layers[0]?.material ?? "Roof brick";
  if (!materialIndex.has(firstMat)) {
    materialIndex.set(firstMat, materialIndex.size);
  }
  const color = materialHex(firstMat, materialIndex.get(firstMat)!);
  const covered = chambers.filter((c) => roof.over.includes(c.name));
  const targetChambers = covered.length > 0 ? covered : chambers.slice(0, 1);
  const zOffset = explodeLayers ? 0.25 : 0;

  if (roof.form === "dome") {
    buildDomeRoof(builder, roof, targetChambers, zOffset, color);
    return;
  }

  const yMin =
    targetChambers.length > 0 ? Math.min(...targetChambers.map((c) => c.y_min)) : -0.35;
  const yMax =
    targetChambers.length > 0 ? Math.max(...targetChambers.map((c) => c.y_max)) : 0.35;
  const layer = `roof:${roof.form ?? "vault"}`;

  // Transverse arch vault (spans across Y, extruded along X)
  const tInRaw = roof.transverse_intrados ?? [];
  const tExRaw = roof.transverse_extrados ?? [];
  if (
    roof.form === "vault" &&
    roof.spans === "across" &&
    tInRaw.length >= 2 &&
    tExRaw.length >= 2
  ) {
    const count = Math.max(tInRaw.length, tExRaw.length);
    const tIn = resampleCurve(
      tInRaw.map((p) => [p[0] ?? 0, (p[1] ?? 0) + zOffset]),
      count,
    );
    const tEx = resampleCurve(
      tExRaw.map((p) => [p[0] ?? 0, (p[1] ?? 0) + zOffset]),
      count,
    );
    const xStart =
      targetChambers.length > 0
        ? Math.min(...targetChambers.map((c) => c.x_min))
        : (roof.intrados[0]?.[0] ?? -0.5);
    const xEnd =
      targetChambers.length > 0
        ? Math.max(...targetChambers.map((c) => c.x_max))
        : (roof.intrados[roof.intrados.length - 1]?.[0] ?? 0.5);
    const zRef0 = roof.intrados[0]?.[1] ?? tIn[Math.floor(count / 2)]![1] - zOffset;
    const zRef1 = roof.intrados[roof.intrados.length - 1]?.[1] ?? zRef0;
    const zClimbAt = (x: number): number => {
      if (Math.abs(xEnd - xStart) < 1e-6) return 0;
      const frac = Math.max(0, Math.min(1, (x - xStart) / (xEnd - xStart)));
      return frac * (zRef1 - zRef0);
    };
    const bays: { x0: number; x1: number; z0: number; z1: number; ch?: PlanChamber2D }[] =
      targetChambers.length > 0
        ? targetChambers.map((ch) => ({
            x0: ch.x_min,
            x1: ch.x_max,
            z0: zClimbAt(ch.x_min),
            z1: zClimbAt(ch.x_max),
            ch,
          }))
        : [{ x0: xStart, x1: xEnd, z0: 0, z1: zRef1 - zRef0 }];

    for (const bay of bays) {
      for (let i = 0; i + 1 < count; i += 1) {
        const i0 = tIn[i]!;
        const i1 = tIn[i + 1]!;
        const e0 = tEx[i]!;
        const e1 = tEx[i + 1]!;
        // Extrados
        builder.addQuad(
          [bay.x0, e0[0], e0[1] + bay.z0],
          [bay.x0, e1[0], e1[1] + bay.z0],
          [bay.x1, e1[0], e1[1] + bay.z1],
          [bay.x1, e0[0], e0[1] + bay.z1],
          color,
          roof.name,
          layer,
        );
        // Intrados
        builder.addQuad(
          [bay.x1, i0[0], i0[1] + bay.z1],
          [bay.x1, i1[0], i1[1] + bay.z1],
          [bay.x0, i1[0], i1[1] + bay.z0],
          [bay.x0, i0[0], i0[1] + bay.z0],
          color,
          roof.name,
          layer,
        );
        // Front arch face (x = bay.x0)
        builder.addQuad(
          [bay.x0, i0[0], i0[1] + bay.z0],
          [bay.x0, i1[0], i1[1] + bay.z0],
          [bay.x0, e1[0], e1[1] + bay.z0],
          [bay.x0, e0[0], e0[1] + bay.z0],
          color,
          roof.name,
          layer,
        );
        // Back arch face (x = bay.x1)
        builder.addQuad(
          [bay.x1, e0[0], e0[1] + bay.z1],
          [bay.x1, e1[0], e1[1] + bay.z1],
          [bay.x1, i1[0], i1[1] + bay.z1],
          [bay.x1, i0[0], i0[1] + bay.z1],
          color,
          roof.name,
          layer,
        );
      }
      // Springing end caps
      const iStart = tIn[0]!;
      const eStart = tEx[0]!;
      builder.addQuad(
        [bay.x0, iStart[0], iStart[1] + bay.z0],
        [bay.x0, eStart[0], eStart[1] + bay.z0],
        [bay.x1, eStart[0], eStart[1] + bay.z1],
        [bay.x1, iStart[0], iStart[1] + bay.z1],
        color,
        roof.name,
        layer,
      );
      const iEnd = tIn[count - 1]!;
      const eEnd = tEx[count - 1]!;
      builder.addQuad(
        [bay.x1, iEnd[0], iEnd[1] + bay.z1],
        [bay.x1, eEnd[0], eEnd[1] + bay.z1],
        [bay.x0, eEnd[0], eEnd[1] + bay.z0],
        [bay.x0, iEnd[0], iEnd[1] + bay.z0],
        color,
        roof.name,
        layer,
      );

      // Spandrel end walls closing gable triangles under transverse arch
      if (bay.ch) {
        const ch = bay.ch;
        const wallT = Math.max(
          ch.wall_layers.reduce((s, l) => s + l.thickness_m, 0),
          0.114,
        );
        const wallMat = ch.wall_layers[0]?.material ?? "Brick";
        const wallColor = materialHex(wallMat, materialIndex.get(wallMat) ?? 0);
        const chTop = (ch.z_top ?? tIn[0]![1]) + zOffset;
        for (const [xa, xb, zc] of [
          [ch.x_min - wallT, ch.x_min, bay.z0],
          [ch.x_max, ch.x_max + wallT, bay.z1],
        ] as const) {
          for (let i = 0; i + 1 < count; i += 1) {
            const p0 = tIn[i]!;
            const p1 = tIn[i + 1]!;
            const za = p0[1] + zc;
            const zb = p1[1] + zc;
            if (za <= chTop + 1e-4 && zb <= chTop + 1e-4) continue;
            const b0 = Math.max(za, chTop);
            const b1 = Math.max(zb, chTop);
            builder.addQuad(
              [xa, p0[0], chTop],
              [xa, p1[0], chTop],
              [xa, p1[0], b1],
              [xa, p0[0], b0],
              wallColor,
              ch.name,
              "wall:spandrel",
            );
            builder.addQuad(
              [xb, p1[0], chTop],
              [xb, p0[0], chTop],
              [xb, p0[0], b0],
              [xb, p1[0], b1],
              wallColor,
              ch.name,
              "wall:spandrel",
            );
          }
        }
      }
    }
    return;
  }

  // Polygonal / circular flat or floor-above lid
  const ch0 = targetChambers[0];
  if (
    (roof.form === "flat" || roof.form === "floor-above") &&
    ch0 &&
    (ch0.plan === "polygon" || ch0.plan === "circle")
  ) {
    const innerPoly = cleanPolygon(ch0.polygon, ch0);
    const totalWall = ch0.wall_layers.reduce((s, l) => s + l.thickness_m, 0);
    const outerPoly = offsetPolygonOutward(innerPoly, totalWall);
    const zBase = (roof.z_springing ?? ch0.z_top ?? 0.7) + zOffset;
    const thick = Math.max(roof.thickness_m, 0.08);
    builder.addPrism(outerPoly, zBase, zBase + thick, color, roof.name, layer);
    return;
  }

  if (roof.intrados.length >= 2 && roof.extrados.length >= 2) {
    const rawIn: Vec2[] = roof.intrados.map((p) => [p[0] ?? 0, (p[1] ?? 0) + zOffset]);
    const rawOut: Vec2[] = roof.extrados.map((p) => [p[0] ?? 0, (p[1] ?? 0) + zOffset]);
    const count = Math.max(rawIn.length, rawOut.length);
    const intr = resampleCurve(rawIn, count);
    const extr = resampleCurve(rawOut, count);

    for (let i = 0; i + 1 < count; i += 1) {
      const i0 = intr[i]!;
      const i1 = intr[i + 1]!;
      const e0 = extr[i]!;
      const e1 = extr[i + 1]!;

      // Extrados (+z outward)
      builder.addQuad(
        [e0[0], yMin, e0[1]],
        [e1[0], yMin, e1[1]],
        [e1[0], yMax, e1[1]],
        [e0[0], yMax, e0[1]],
        color,
        roof.name,
        layer,
      );
      // Intrados (-z inward)
      builder.addQuad(
        [i0[0], yMax, i0[1]],
        [i1[0], yMax, i1[1]],
        [i1[0], yMin, i1[1]],
        [i0[0], yMin, i0[1]],
        color,
        roof.name,
        layer,
      );
      // Front face (y = yMin)
      builder.addQuad(
        [i0[0], yMin, i0[1]],
        [i1[0], yMin, i1[1]],
        [e1[0], yMin, e1[1]],
        [e0[0], yMin, e0[1]],
        color,
        roof.name,
        layer,
      );
      // Back face (y = yMax)
      builder.addQuad(
        [e0[0], yMax, e0[1]],
        [e1[0], yMax, e1[1]],
        [i1[0], yMax, i1[1]],
        [i0[0], yMax, i0[1]],
        color,
        roof.name,
        layer,
      );
    }

    // Springing end caps
    const iStart = intr[0]!;
    const eStart = extr[0]!;
    builder.addQuad(
      [iStart[0], yMax, iStart[1]],
      [iStart[0], yMin, iStart[1]],
      [eStart[0], yMin, eStart[1]],
      [eStart[0], yMax, eStart[1]],
      color,
      roof.name,
      layer,
    );
    const iEnd = intr[count - 1]!;
    const eEnd = extr[count - 1]!;
    builder.addQuad(
      [iEnd[0], yMin, iEnd[1]],
      [iEnd[0], yMax, iEnd[1]],
      [eEnd[0], yMax, eEnd[1]],
      [eEnd[0], yMin, eEnd[1]],
      color,
      roof.name,
      layer,
    );
    return;
  }

  // Fallback box roof when intrados/extrados curves are omitted
  const xMin =
    targetChambers.length > 0
      ? Math.min(...targetChambers.map((c) => c.x_min))
      : -(roof.span_m ?? 0.6) / 2;
  const xMax =
    targetChambers.length > 0
      ? Math.max(...targetChambers.map((c) => c.x_max))
      : (roof.span_m ?? 0.6) / 2;
  const zBase = (roof.z_springing ?? targetChambers[0]?.z_top ?? 0.7) + zOffset;
  const thick = Math.max(roof.thickness_m, 0.08);
  const zTop = Math.max((roof.z_crown ?? zBase) + zOffset + thick, zBase + thick);
  builder.addBox(xMin, xMax, yMin, yMax, zBase, zTop, color, roof.name, layer);
}

function buildFirebox(builder: MeshBuilder, fb: Firebox2D): void {
  const z0 = fb.z_floor ?? 0;
  const z1 = fb.z_top ?? z0 + 0.3;
  const layer = fb.role ? `firebox:${fb.role}` : "firebox";
  const rawPoly = fb.polygon ?? [];
  const wallT = fb.wall_thickness_m ?? 0;
  if (rawPoly.length >= 3 && wallT > 0 && fb.lies !== "inside") {
    const innerPts = ensureCCW(rawPoly.map((p) => [p[0] ?? 0, p[1] ?? 0] as Vec2));
    const outerPts = offsetPolygonOutward(innerPts, wallT);
    const wallTop = fb.wall_z_top ?? z1;
    builder.addRingPrism(innerPts, outerPts, z0, wallTop, "#b4532a", fb.name, layer);
    builder.addPrism(outerPts, z0 - 0.08, z0, "#9e9589", fb.name, "floor");
    const rIn = fb.roof_intrados ?? [];
    const rEx = fb.roof_extrados ?? [];
    if (rIn.length >= 2 && rEx.length >= 2) {
      const count = Math.max(rIn.length, rEx.length);
      const intr = resampleCurve(
        rIn.map((p) => [p[0] ?? 0, p[1] ?? 0] as Vec2),
        count,
      );
      const extr = resampleCurve(
        rEx.map((p) => [p[0] ?? 0, p[1] ?? 0] as Vec2),
        count,
      );
      for (let i = 0; i + 1 < count; i += 1) {
        const i0 = intr[i]!;
        const i1 = intr[i + 1]!;
        const e0 = extr[i]!;
        const e1 = extr[i + 1]!;
        builder.addQuad(
          [e0[0], fb.y_min, e0[1]],
          [e1[0], fb.y_min, e1[1]],
          [e1[0], fb.y_max, e1[1]],
          [e0[0], fb.y_max, e0[1]],
          "#c46d45",
          fb.name,
          `${layer}:roof`,
        );
        builder.addQuad(
          [i0[0], fb.y_max, i0[1]],
          [i1[0], fb.y_max, i1[1]],
          [i1[0], fb.y_min, i1[1]],
          [i0[0], fb.y_min, i0[1]],
          "#c46d45",
          fb.name,
          `${layer}:roof`,
        );
      }
    }
    if (fb.grate_z != null) {
      builder.addBox(
        fb.x_min,
        fb.x_max,
        fb.y_min,
        fb.y_max,
        fb.grate_z - 0.02,
        fb.grate_z,
        "#374151",
        `${fb.name}-grate`,
        `${layer}:grate`,
      );
    }
    return;
  }
  builder.addBox(fb.x_min, fb.x_max, fb.y_min, fb.y_max, z0, z1, "#d96b27", fb.name, layer);
}

function buildBagWall(builder: MeshBuilder, bw: BagWall2D): void {
  const z0 = bw.z_foot ?? 0;
  const z1 = bw.z_top ?? z0 + 0.5;
  builder.addBox(bw.x_min, bw.x_max, bw.y_min, bw.y_max, z0, z1, "#8c5a3c", bw.name, "bag_wall");
}

function buildChimney(
  builder: MeshBuilder,
  ch: Chimney2D,
  fallbackX: number,
  explodeLayers: boolean,
): void {
  const xc = ch.x_centre ?? fallbackX;
  const yc = ch.y_centre ?? 0;
  const zShift = explodeLayers ? 0.1 : 0;
  const z0 = (ch.z_foot ?? 0) + zShift;
  const z1 = (ch.z_top ?? z0 + (ch.height_m ?? 1.5)) + zShift;
  const color = "#7b746d";
  const wallT = Math.max(ch.wall_thickness_m ?? 0.1143, 0.04);

  if (ch.shape === "round" || ch.shape === "circle" || ch.diameter_m != null) {
    const rOut0 = Math.max((ch.diameter_m ?? ch.width_m ?? 0.25) / 2, 0.05);
    const rIn0 = Math.max(rOut0 * 0.65, rOut0 - wallT, 0.02);
    const topDia = ch.top_diameter_m ?? ch.top_width_m ?? ch.diameter_m ?? ch.width_m ?? 0.25;
    const rOut1 = Math.max(topDia / 2, 0.04);
    const rIn1 = Math.max(rOut1 * 0.65, rOut1 - wallT * 0.85, 0.015);
    const steps = 16;
    const outerB: Vec2[] = [];
    const innerB: Vec2[] = [];
    const outerT: Vec2[] = [];
    const innerT: Vec2[] = [];
    for (let i = 0; i < steps; i += 1) {
      const a = (2 * Math.PI * i) / steps;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      outerB.push([xc + rOut0 * ca, yc + rOut0 * sa]);
      innerB.push([xc + rIn0 * ca, yc + rIn0 * sa]);
      outerT.push([xc + rOut1 * ca, yc + rOut1 * sa]);
      innerT.push([xc + rIn1 * ca, yc + rIn1 * sa]);
    }
    builder.addFrustumPrism(innerB, outerB, z0, innerT, outerT, z1, color, ch.name, "chimney");
    return;
  }

  const w0 = Math.max(ch.width_m ?? 0.25, 0.08);
  const d0 = Math.max(ch.depth_m ?? w0, 0.08);
  const w1 = Math.max(ch.top_width_m ?? w0, 0.06);
  const d1 = Math.max(ch.top_depth_m ?? d0, 0.06);
  const wallB = Math.min(Math.min(w0, d0) * 0.22, wallT);
  const wallTop = Math.min(Math.min(w1, d1) * 0.22, wallT);
  const rect = (cx: number, cy: number, rx: number, ry: number): Vec2[] => [
    [cx - rx, cy - ry],
    [cx + rx, cy - ry],
    [cx + rx, cy + ry],
    [cx - rx, cy + ry],
  ];
  builder.addFrustumPrism(
    rect(xc, yc, d0 / 2 - wallB, w0 / 2 - wallB),
    rect(xc, yc, d0 / 2, w0 / 2),
    z0,
    rect(xc, yc, d1 / 2 - wallTop, w1 / 2 - wallTop),
    rect(xc, yc, d1 / 2, w1 / 2),
    z1,
    color,
    ch.name,
    "chimney",
  );
  if (ch.has_cap) {
    builder.addBox(
      xc - d1 / 2 - 0.06,
      xc + d1 / 2 + 0.06,
      yc - w1 / 2 - 0.06,
      yc + w1 / 2 + 0.06,
      z1 + 0.06,
      z1 + 0.1,
      "#475569",
      `${ch.name}-cap`,
      "chimney:cap",
    );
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

/** True when a schema-2 Opening2D represents a door, spy plug, or stoke plug. */
export function isPreviewDoorOrPlug(op: Opening2D): boolean {
  return /door|plug|spy|stoke|peep/i.test(op.kind) || /door|plug|spy|stoke|peep/i.test(op.name);
}

/** True when a resolved CAD part is structural steelwork, rail, hardware, or door gasket. */
export function isResolvedSteelPart(part: { kind: string }): boolean {
  return /steel|band|angle|iron|frame|hardware|rail|gasket/i.test(part.kind);
}

/** True when a resolved CAD part is burner plumbing, manifold, blower, or burner. */
export function isResolvedPlumbingPart(part: { kind: string }): boolean {
  return /plumbing|blower|burner|manifold/i.test(part.kind);
}

function buildOpening(builder: MeshBuilder, op: Opening2D, openDoorsAndPlugs = false): void {
  if (op.x_centre == null && op.y_centre == null) return;
  let xc = op.x_centre ?? 0;
  let yc = op.y_centre ?? 0;
  const span = Math.max(op.width_m ?? op.diameter_m ?? 0.2, 0.06);
  const h = Math.max(op.height_m ?? op.diameter_m ?? 0.2, 0.06);
  let z0 = op.z_foot ?? 0;
  let z1 = Math.max(op.z_top ?? z0 + h, z0 + 0.04);
  if (openDoorsAndPlugs && isPreviewDoorOrPlug(op)) {
    const shift = 0.35;
    if (op.face === "back") xc += shift;
    else if (op.face === "left") yc -= shift;
    else if (op.face === "right") yc += shift;
    else if (op.face === "top") {
      z0 += shift;
      z1 += shift;
    } else xc -= shift;
  }
  const thick = Math.max((op.wall_thickness_m ?? 0.2286) + 0.02, 0.08);
  const isFrontBack = op.face === "front" || op.face === "back";
  const hx = isFrontBack ? thick * 0.5 : span * 0.5;
  const hy = isFrontBack ? span * 0.5 : thick * 0.5;
  const lowerKind = op.kind.toLowerCase();
  const color = /door/.test(lowerKind)
    ? "#3c4c5c"
    : /burner|stoke|fire/.test(lowerKind)
      ? "#d97724"
      : "#4d7888";
  builder.addBox(xc - hx, xc + hx, yc - hy, yc + hy, z0, z1, color, op.name, `opening:${op.kind}`);
}

function buildFlue(builder: MeshBuilder, fl: Flue2D): void {
  if (fl.x_min == null || fl.x_max == null || fl.y_min == null || fl.y_max == null) return;
  const z0 = fl.z_floor ?? 0;
  const z1 = Math.max(fl.z_top ?? z0 + (fl.height_m ?? 0.16), z0 + 0.04);
  builder.addBox(fl.x_min, fl.x_max, fl.y_min, fl.y_max, z0, z1, "#6b5a4e", fl.name, "flue");
}

function buildSetting(builder: MeshBuilder, st: Setting2D): void {
  const layers = Math.max(1, Math.min(8, st.shelf_layers));
  const totalH = Math.max(st.z_top - st.z_foot, 0.05);
  const shelfT = Math.min(0.024, totalH / (layers * 3));
  for (let i = 0; i < layers; i += 1) {
    const frac = i / Math.max(layers, 1);
    const z0 = st.z_foot + frac * totalH;
    builder.addBox(
      st.x_min,
      st.x_max,
      st.y_min,
      st.y_max,
      z0,
      z0 + shelfT,
      "#d9c8a9",
      `${st.chamber}-shelf-${i + 1}`,
      "setting",
    );
  }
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

/**
 * Build a triangulated 3D mesh (WebGL Float32Array buffers + per-face metadata) directly
 * from a pure-KilnSpec `V2GeometryPreview`.
 */
export function buildKilnMesh(
  preview: V2GeometryPreview,
  options: Mesh3DOptions = {},
): KilnMesh3D {
  const builder = new MeshBuilder();
  const explodeLayers = options.explodeLayers === true;
  const materialIndex = new Map<string, number>();

  for (const ch of preview.chambers) {
    buildChamber(builder, ch, explodeLayers, materialIndex);
  }
  for (const wall of preview.walls ?? []) {
    buildWall(builder, wall, materialIndex);
  }
  for (const sub of preview.substructures ?? []) {
    buildSubstructure(builder, sub);
  }
  if (options.hideRoof !== true) {
    for (const rf of preview.roofs) {
      buildRoof(builder, rf, preview.chambers, explodeLayers, materialIndex);
    }
  }
  for (const fb of preview.fireboxes) {
    buildFirebox(builder, fb);
  }
  for (const bw of preview.bag_walls) {
    buildBagWall(builder, bw);
  }
  const fallbackX = preview.plan_bounds?.max_x ?? 0.5;
  for (const chm of preview.chimneys) {
    buildChimney(builder, chm, fallbackX, explodeLayers);
  }
  for (const op of preview.openings ?? []) {
    buildOpening(builder, op, options.openDoorsAndPlugs === true);
  }
  for (const fl of preview.flues ?? []) {
    buildFlue(builder, fl);
  }
  for (const st of preview.settings ?? []) {
    buildSetting(builder, st);
  }

  let envelopeBounds: MeshBounds3D | undefined;
  if (options.hideRoof && preview.roofs.length > 0 && builder.faces.length > 0) {
    const cur = computeBounds(builder.faces);
    const roofTop = Math.max(
      cur.max[2],
      ...preview.roofs.map((rf) => (rf.z_crown ?? rf.z_springing ?? cur.max[2]) + (rf.thickness_m ?? 0.1)),
    );
    const maxPt: Vec3 = [cur.max[0], cur.max[1], roofTop];
    const center: Vec3 = [
      (cur.min[0] + maxPt[0]) / 2,
      (cur.min[1] + maxPt[1]) / 2,
      (cur.min[2] + maxPt[2]) / 2,
    ];
    envelopeBounds = {
      min: cur.min,
      max: maxPt,
      center,
      radius: Math.hypot(maxPt[0] - center[0], maxPt[1] - center[1], maxPt[2] - center[2]),
    };
  }

  return finalizeBuilder(builder, options, envelopeBounds);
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
