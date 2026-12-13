// Architectural 2D SVG blueprint (plan and cross-section) for Engine v2 geometry previews.
import { useState } from "react";

import type {
  DimensionCallout2D,
  GeometryBounds2D,
  PlanChamber2D,
  SectionBounds2D,
  SectionRoof2D,
  V2GeometryPreview,
} from "../geometryTypes";
import { formatLengthM, type UnitSystem, useUnits } from "../units";

type ViewMode = "both" | "plan" | "section" | "front";

const FALLBACK_COLOURS = ["#d99b66", "#c27d5a", "#a9b7c6", "#c9ba9b", "#8ea68e", "#b895a6"] as const;

function materialColour(name: string, index: number): string {
  const lower = name.toLowerCase();
  if (/ifb|k23|k26|jm26|insul/.test(lower)) return "#e8c594";
  if (/fire|hard|dense|hd|brick/.test(lower)) return "#c46d45";
  if (/wool|blanket|fib/.test(lower)) return "#d8dee9";
  if (/cast|concrete|mortar/.test(lower)) return "#b8b2a6";
  if (/steel|shell|iron/.test(lower)) return "#6d7a88";
  return FALLBACK_COLOURS[index % FALLBACK_COLOURS.length] ?? "#d99b66";
}

function collectMaterials(preview: V2GeometryPreview): Map<string, string> {
  const map = new Map<string, string>();
  const add = (material: string) => {
    if (!map.has(material)) {
      map.set(material, materialColour(material, map.size));
    }
  };
  for (const c of preview.chambers) {
    for (const layer of c.wall_layers) add(layer.material);
  }
  for (const r of preview.roofs) {
    for (const layer of r.layers) add(layer.material);
  }
  return map;
}

function toPairs(pts: number[][]): [number, number][] {
  return pts.map((p) => [p[0] ?? 0, p[1] ?? 0]);
}

function expandPolygon(polygon: [number, number][], offset: number): [number, number][] {
  if (polygon.length < 3 || offset <= 0) return polygon;
  const pts =
    polygon.length >= 2 &&
    Math.hypot(polygon[0]![0] - polygon[polygon.length - 1]![0], polygon[0]![1] - polygon[polygon.length - 1]![1]) < 1e-9
      ? polygon.slice(0, -1)
      : polygon;
  if (pts.length < 3) return polygon;
  const n = pts.length;
  let area2 = 0;
  for (let i = 0; i < n; i += 1) {
    const [x0, y0] = pts[i]!;
    const [x1, y1] = pts[(i + 1) % n]!;
    area2 += x0 * y1 - x1 * y0;
  }
  const sign = area2 >= 0 ? 1 : -1;
  const normals: [number, number][] = [];
  for (let i = 0; i < n; i += 1) {
    const [x0, y0] = pts[i]!;
    const [x1, y1] = pts[(i + 1) % n]!;
    const dx = x1 - x0;
    const dy = y1 - y0;
    const len = Math.hypot(dx, dy);
    normals.push(len > 1e-9 ? [(sign * dy) / len, (-sign * dx) / len] : [0, 0]);
  }
  return pts.map(([px, py], i) => {
    const nPrev = normals[(i - 1 + n) % n]!;
    const nCurr = normals[i]!;
    const bx = nPrev[0] + nCurr[0];
    const by = nPrev[1] + nCurr[1];
    const blen = Math.hypot(bx, by);
    if (blen < 1e-6) return [px + nCurr[0] * offset, py + nCurr[1] * offset];
    const ux = bx / blen;
    const uy = by / blen;
    const denom = Math.max(ux * nCurr[0] + uy * nCurr[1], 0.45);
    const miter = Math.min(offset / denom, 2.2 * offset);
    return [px + ux * miter, py + uy * miter];
  });
}

function pointsAttr(pts: [number, number][], px: (x: number) => number, py: (y: number) => number): string {
  return pts.map(([x, y]) => `${px(x).toFixed(1)},${py(y).toFixed(1)}`).join(" ");
}

function resolvePlanBounds(preview: V2GeometryPreview): GeometryBounds2D {
  if (preview.plan_bounds) return preview.plan_bounds;
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  const include = (x0: number, x1: number, y0: number, y1: number) => {
    minX = Math.min(minX, x0);
    maxX = Math.max(maxX, x1);
    minY = Math.min(minY, y0);
    maxY = Math.max(maxY, y1);
  };
  for (const c of preview.chambers) {
    const wallSum = c.wall_layers.reduce((s, l) => s + l.thickness_m, 0);
    include(c.x_min - wallSum, c.x_max + wallSum, c.y_min - wallSum, c.y_max + wallSum);
  }
  for (const fb of preview.fireboxes) include(fb.x_min, fb.x_max, fb.y_min, fb.y_max);
  for (const bw of preview.bag_walls) include(bw.x_min, bw.x_max, bw.y_min, bw.y_max);
  for (const ch of preview.chimneys) {
    const xc = ch.x_centre ?? 0;
    const yc = ch.y_centre ?? 0;
    const hw = (ch.depth_m ?? ch.diameter_m ?? 0.25) / 2;
    const hd = (ch.width_m ?? ch.diameter_m ?? 0.25) / 2;
    include(xc - hw, xc + hw, yc - hd, yc + hd);
  }
  return { min_x: minX, max_x: maxX, min_y: minY, max_y: maxY };
}

function resolveFrontSectionBounds(preview: V2GeometryPreview): { min_y: number; max_y: number; min_z: number; max_z: number } {
  if (preview.front_section_bounds) return preview.front_section_bounds;
  let minY = Infinity;
  let maxY = -Infinity;
  let minZ = 0;
  let maxZ = -Infinity;
  const include = (y0: number, y1: number, z0: number, z1: number) => {
    minY = Math.min(minY, y0);
    maxY = Math.max(maxY, y1);
    minZ = Math.min(minZ, z0);
    maxZ = Math.max(maxZ, z1);
  };
  for (const c of preview.chambers) {
    const wallSum = c.wall_layers.reduce((s, l) => s + l.thickness_m, 0);
    include(c.y_min - wallSum, c.y_max + wallSum, c.z_floor, c.z_top ?? c.z_floor + 0.6);
  }
  for (const r of preview.roofs) {
    for (const [y, z] of toPairs([...(r.transverse_intrados ?? []), ...(r.transverse_extrados ?? [])])) {
      include(y, y, z, z);
    }
    if (r.z_crown != null) {
      maxZ = Math.max(maxZ, r.z_crown + r.thickness_m);
    }
  }
  for (const fb of preview.fireboxes) {
    include(fb.y_min, fb.y_max, fb.z_floor ?? 0, fb.z_top ?? 0.3);
  }
  for (const ch of preview.chimneys) {
    const yc = ch.y_centre ?? 0;
    const hw = (ch.width_m ?? ch.diameter_m ?? 0.25) / 2;
    include(yc - hw, yc + hw, ch.z_foot ?? 0, ch.z_top ?? ch.height_m ?? 1.5);
  }
  return { min_y: minY, max_y: maxY, min_z: minZ, max_z: Math.max(maxZ, minZ + 0.2) };
}

function resolveSectionBounds(preview: V2GeometryPreview): SectionBounds2D {
  if (preview.section_bounds) return preview.section_bounds;
  let minX = Infinity;
  let maxX = -Infinity;
  let minZ = 0;
  let maxZ = -Infinity;
  const include = (x0: number, x1: number, z0: number, z1: number) => {
    minX = Math.min(minX, x0);
    maxX = Math.max(maxX, x1);
    minZ = Math.min(minZ, z0);
    maxZ = Math.max(maxZ, z1);
  };
  for (const c of preview.chambers) {
    const wallSum = c.wall_layers.reduce((s, l) => s + l.thickness_m, 0);
    include(c.x_min - wallSum, c.x_max + wallSum, c.z_floor, c.z_top ?? c.z_floor + 0.6);
  }
  for (const r of preview.roofs) {
    for (const [x, z] of toPairs([...r.intrados, ...r.extrados])) {
      include(x, x, z, z);
    }
    if (r.z_crown != null) {
      maxZ = Math.max(maxZ, r.z_crown + r.thickness_m);
    }
  }
  for (const fb of preview.fireboxes) {
    include(fb.x_min, fb.x_max, fb.z_floor ?? 0, fb.z_top ?? 0.3);
  }
  for (const bw of preview.bag_walls) include(bw.x_min, bw.x_max, bw.z_foot ?? 0, bw.z_top ?? 0.5);
  for (const ch of preview.chimneys) {
    const xc = ch.x_centre ?? 0;
    const hw = (ch.depth_m ?? ch.diameter_m ?? 0.25) / 2;
    include(xc - hw, xc + hw, ch.z_foot ?? 0, ch.z_top ?? ch.height_m ?? 1.5);
  }
  return { min_x: minX, max_x: maxX, min_z: minZ, max_z: Math.max(maxZ, minZ + 0.2) };
}

function makeTransform(
  minX: number,
  maxX: number,
  minV: number,
  maxV: number,
  width: number,
  height: number,
  pad: number,
) {
  const safeMinX = Number.isFinite(minX) ? minX : -0.5;
  const safeMaxX = Number.isFinite(maxX) ? maxX : 0.5;
  const safeMinV = Number.isFinite(minV) ? minV : -0.5;
  const safeMaxV = Number.isFinite(maxV) ? maxV : 0.5;
  const spanX = Math.max(safeMaxX - safeMinX, 0.1);
  const spanV = Math.max(safeMaxV - safeMinV, 0.1);
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const scale = Math.min(innerW / spanX, innerH / spanV);
  const offX = pad + (innerW - spanX * scale) / 2;
  const offV = pad + (innerH - spanV * scale) / 2;
  return {
    scale,
    px: (x: number) => offX + (x - safeMinX) * scale,
    pv: (v: number) => offV + (safeMaxV - v) * scale,
  };
}

function renderChamberWallsPlan(
  chamber: PlanChamber2D,
  materials: Map<string, string>,
  px: (x: number) => number,
  py: (y: number) => number,
  scale: number,
) {
  let sum = 0;
  const layersWithOffset = chamber.wall_layers.map((layer) => {
    sum += layer.thickness_m;
    return { layer, offset: sum };
  });
  const polyPairs = toPairs(chamber.polygon);
  return [...layersWithOffset].reverse().map(({ layer, offset }, revIdx) => {
    const idx = layersWithOffset.length - 1 - revIdx;
    const fill = materials.get(layer.material) ?? FALLBACK_COLOURS[0];
    if (polyPairs.length >= 3) {
      const expanded = expandPolygon(polyPairs, offset);
      return (
        <polygon
          key={`${chamber.name}-wall-${idx}`}
          points={pointsAttr(expanded, px, py)}
          fill={fill}
          stroke="#443c35"
          strokeWidth={1}
        >
          <title>{`${layer.material} (${layer.thickness_m} m)`}</title>
        </polygon>
      );
    }
    const x = px(chamber.x_min - offset);
    const y = py(chamber.y_max + offset);
    const w = (chamber.x_max - chamber.x_min + offset * 2) * scale;
    const h = (chamber.y_max - chamber.y_min + offset * 2) * scale;
    return (
      <rect
        key={`${chamber.name}-wall-${idx}`}
        x={x}
        y={y}
        width={Math.max(w, 1)}
        height={Math.max(h, 1)}
        fill={fill}
        stroke="#443c35"
        strokeWidth={1}
      >
        <title>{`${layer.material} (${layer.thickness_m} m)`}</title>
      </rect>
    );
  });
}

function renderRoofSection(
  roof: SectionRoof2D,
  chambers: PlanChamber2D[],
  materials: Map<string, string>,
  px: (x: number) => number,
  pz: (z: number) => number,
  scale: number,
) {
  const firstLayer = roof.layers[0];
  const fill = firstLayer ? (materials.get(firstLayer.material) ?? FALLBACK_COLOURS[0]) : "#c46d45";
  const intrados = toPairs(roof.intrados);
  const extrados = toPairs(roof.extrados);
  if (intrados.length >= 2 && extrados.length >= 2) {
    const d = [
      ...intrados.map(([x, z], i) => `${i === 0 ? "M" : "L"}${px(x).toFixed(1)},${pz(z).toFixed(1)}`),
      ...[...extrados].reverse().map(([x, z]) => `L${px(x).toFixed(1)},${pz(z).toFixed(1)}`),
      "Z",
    ].join(" ");
    return (
      <path key={roof.name} d={d} fill={fill} fillOpacity={0.85} stroke="#3c342d" strokeWidth={1.2}>
        <title>{roof.name}</title>
      </path>
    );
  }
  const targetChamber = chambers.find((c) => roof.over.includes(c.name)) ?? chambers[0];
  const x0 = targetChamber ? targetChamber.x_min : -(roof.span_m ?? 0.6) / 2;
  const x1 = targetChamber ? targetChamber.x_max : (roof.span_m ?? 0.6) / 2;
  const zBase = roof.z_springing ?? targetChamber?.z_top ?? 0.7;
  const zTop = (roof.z_crown ?? zBase) + roof.thickness_m;
  return (
    <rect
      key={roof.name}
      x={px(x0)}
      y={pz(zTop)}
      width={Math.max((x1 - x0) * scale, 2)}
      height={Math.max((zTop - zBase) * scale, 4)}
      fill={fill}
      fillOpacity={0.85}
      stroke="#3c342d"
      strokeWidth={1.2}
    >
      <title>{roof.name}</title>
    </rect>
  );
}

function DimensionList({
  dimensions,
  units,
}: {
  dimensions: DimensionCallout2D[];
  units: UnitSystem;
}) {
  if (dimensions.length === 0) return null;
  return (
    <ul className="drawing-dimensions">
      {dimensions.map((d, i) => (
        <li key={`${d.view}-${d.label}-${i}`}>
          <span>{d.label}</span>: <strong>{formatLengthM(d.value_m, units)}</strong>
        </li>
      ))}
    </ul>
  );
}

/** Architectural 2D SVG blueprint (plan and cross-section) for an Engine v2 geometry preview. */
export function KilnDrawing2D({
  preview,
  compact = false,
}: {
  preview: V2GeometryPreview;
  compact?: boolean;
}) {
  const [view, setView] = useState<ViewMode>("both");
  const { units } = useUnits();

  if (preview.chambers.length === 0 && preview.roofs.length === 0) {
    return (
      <div className="drawing-2d empty">
        <p className="muted">No 2D chamber or roof geometry available to draw.</p>
      </div>
    );
  }

  const materials = collectMaterials(preview);
  const w = compact ? 380 : 520;
  const h = compact ? 240 : 320;
  const pad = 28;

  const planB = resolvePlanBounds(preview);
  const plan = makeTransform(planB.min_x, planB.max_x, planB.min_y, planB.max_y, w, h, pad);

  const secB = resolveSectionBounds(preview);
  const sec = makeTransform(secB.min_x, secB.max_x, secB.min_z, secB.max_z, w, h, pad);

  const frontB = resolveFrontSectionBounds(preview);
  const frontTf = makeTransform(frontB.min_y, frontB.max_y, frontB.min_z, frontB.max_z, w, h, pad);

  const planDims = preview.dimensions.filter((d) => d.view === "plan");
  const sectionDims = preview.dimensions.filter((d) => d.view === "section");

  return (
    <div className={`drawing-2d${compact ? " compact" : ""}`}>
      <div className="toolbar" role="group" aria-label="2D drawing view">
        <button
          type="button"
          className={view === "both" ? "active" : "secondary"}
          aria-pressed={view === "both"}
          onClick={() => setView("both")}
        >
          Both
        </button>
        <button
          type="button"
          className={view === "plan" ? "active" : "secondary"}
          aria-pressed={view === "plan"}
          onClick={() => setView("plan")}
        >
          Plan (top)
        </button>
        <button
          type="button"
          className={view === "section" ? "active" : "secondary"}
          aria-pressed={view === "section"}
          onClick={() => setView("section")}
        >
          Cross-section
        </button>
        <button
          type="button"
          className={view === "front" ? "active" : "secondary"}
          aria-pressed={view === "front"}
          onClick={() => setView("front")}
        >
          Front (y-z)
        </button>
      </div>

      <div className="drawing-2d-views">
        {(view === "both" || view === "plan") && (
          <figure className="drawing">
            <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Plan view (x-y)">
              {preview.chambers.map((c) => renderChamberWallsPlan(c, materials, plan.px, plan.pv, plan.scale))}
              {preview.chambers.map((c) => {
                const cx = plan.px((c.x_min + c.x_max) / 2);
                const cy = plan.pv((c.y_min + c.y_max) / 2);
                const polyPairs = toPairs(c.polygon);
                return (
                  <g key={c.name}>
                    {polyPairs.length >= 3 ? (
                      <polygon
                        points={pointsAttr(polyPairs, plan.px, plan.pv)}
                        fill="#faf8f5"
                        stroke="#1f1b16"
                        strokeWidth={1.5}
                      />
                    ) : (
                      <rect
                        x={plan.px(c.x_min)}
                        y={plan.pv(c.y_max)}
                        width={Math.max((c.x_max - c.x_min) * plan.scale, 2)}
                        height={Math.max((c.y_max - c.y_min) * plan.scale, 2)}
                        fill="#faf8f5"
                        stroke="#1f1b16"
                        strokeWidth={1.5}
                      />
                    )}
                    <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle" fontSize={11} fill="#1f1b16">
                      {c.name}
                    </text>
                  </g>
                );
              })}
              {preview.bag_walls.map((bw) => (
                <rect
                  key={bw.name}
                  x={plan.px(bw.x_min)}
                  y={plan.pv(bw.y_max)}
                  width={Math.max((bw.x_max - bw.x_min) * plan.scale, 2)}
                  height={Math.max((bw.y_max - bw.y_min) * plan.scale, 2)}
                  fill="#8c5a3c"
                  fillOpacity={0.7}
                  stroke="#443c35"
                >
                  <title>{bw.name}</title>
                </rect>
              ))}
              {preview.fireboxes.map((fb) => (
                <rect
                  key={fb.name}
                  x={plan.px(fb.x_min)}
                  y={plan.pv(fb.y_max)}
                  width={Math.max((fb.x_max - fb.x_min) * plan.scale, 2)}
                  height={Math.max((fb.y_max - fb.y_min) * plan.scale, 2)}
                  fill="#d96b27"
                  fillOpacity={0.22}
                  stroke="#b44323"
                  strokeDasharray="4 3"
                >
                  <title>{fb.name}</title>
                </rect>
              ))}
              {preview.chimneys.map((ch) => {
                const xc = ch.x_centre ?? planB.max_x;
                const yc = ch.y_centre ?? 0;
                if (ch.diameter_m != null || ch.shape === "round") {
                  const r = ((ch.diameter_m ?? ch.width_m ?? 0.25) / 2) * plan.scale;
                  return (
                    <circle
                      key={ch.name}
                      cx={plan.px(xc)}
                      cy={plan.pv(yc)}
                      r={Math.max(r, 4)}
                      fill="#7b746d"
                      fillOpacity={0.4}
                      stroke="#1f1b16"
                    >
                      <title>{ch.name}</title>
                    </circle>
                  );
                }
                const cw = ch.width_m ?? ch.diameter_m ?? 0.25;
                const cd = ch.depth_m ?? ch.diameter_m ?? cw;
                return (
                  <rect
                    key={ch.name}
                    x={plan.px(xc - cd / 2)}
                    y={plan.pv(yc + cw / 2)}
                    width={Math.max(cd * plan.scale, 4)}
                    height={Math.max(cw * plan.scale, 4)}
                    fill="#7b746d"
                    fillOpacity={0.4}
                    stroke="#1f1b16"
                  >
                    <title>{ch.name}</title>
                  </rect>
                );
              })}
              {(preview.flues ?? []).map((fl) => {
                if (fl.x_min == null || fl.x_max == null || fl.y_min == null || fl.y_max == null) return null;
                return (
                  <rect
                    key={`${fl.name}-plan`}
                    x={plan.px(fl.x_min)}
                    y={plan.pv(fl.y_max)}
                    width={Math.max((fl.x_max - fl.x_min) * plan.scale, 2)}
                    height={Math.max((fl.y_max - fl.y_min) * plan.scale, 2)}
                    fill="#38bdf8"
                    fillOpacity={0.22}
                    stroke="#0284c7"
                    strokeDasharray="3 2"
                  >
                    <title>{fl.name}</title>
                  </rect>
                );
              })}
              {(preview.openings ?? []).map((op) => {
                if (op.x_centre == null || op.y_centre == null) return null;
                const ow = op.width_m ?? op.diameter_m ?? 0.2;
                const wt = Math.max(op.wall_thickness_m ?? 0.22, 0.08);
                const isSide = op.face === "left" || op.face === "right" || op.face === "roof";
                const dx = isSide ? ow : wt;
                const dy = isSide ? wt : ow;
                return (
                  <rect
                    key={`${op.name}-plan`}
                    x={plan.px(op.x_centre - dx / 2)}
                    y={plan.pv(op.y_centre + dy / 2)}
                    width={Math.max(dx * plan.scale, 3)}
                    height={Math.max(dy * plan.scale, 3)}
                    fill="#facc15"
                    fillOpacity={0.75}
                    stroke="#854d0e"
                  >
                    <title>{op.name}</title>
                  </rect>
                );
              })}
            </svg>
            <figcaption>
              Plan (top)
              <DimensionList dimensions={planDims} units={units} />
            </figcaption>
          </figure>
        )}

        {(view === "both" || view === "section") && (
          <figure className="drawing">
            <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Cross-section view (x-z)">
              <line
                x1={pad / 2}
                x2={w - pad / 2}
                y1={sec.pv(0)}
                y2={sec.pv(0)}
                stroke="#6b635a"
                strokeDasharray="6 4"
              />
              <text x={pad / 2} y={sec.pv(0) - 4} fontSize={9} fill="#6b635a">
                z = 0
              </text>
              {preview.chambers.map((c) => {
                const zTop = c.z_top ?? c.z_floor + 0.6;
                const wallSum = c.wall_layers.reduce((s, l) => s + l.thickness_m, 0);
                const firstWall = c.wall_layers[0];
                const wallFill = firstWall
                  ? (materials.get(firstWall.material) ?? FALLBACK_COLOURS[0])
                  : "#e8c594";
                return (
                  <g key={`${c.name}-sec`}>
                    {wallSum > 0 && (
                      <>
                        <rect
                          x={sec.px(c.x_min - wallSum)}
                          y={sec.pv(zTop)}
                          width={Math.max(wallSum * sec.scale, 2)}
                          height={Math.max((zTop - c.z_floor) * sec.scale, 2)}
                          fill={wallFill}
                          stroke="#443c35"
                        />
                        <rect
                          x={sec.px(c.x_max)}
                          y={sec.pv(zTop)}
                          width={Math.max(wallSum * sec.scale, 2)}
                          height={Math.max((zTop - c.z_floor) * sec.scale, 2)}
                          fill={wallFill}
                          stroke="#443c35"
                        />
                      </>
                    )}
                    <rect
                      x={sec.px(c.x_min)}
                      y={sec.pv(zTop)}
                      width={Math.max((c.x_max - c.x_min) * sec.scale, 2)}
                      height={Math.max((zTop - c.z_floor) * sec.scale, 2)}
                      fill="#faf8f5"
                      stroke="#1f1b16"
                      strokeWidth={1.5}
                    />
                    <text
                      x={sec.px((c.x_min + c.x_max) / 2)}
                      y={sec.pv((c.z_floor + zTop) / 2)}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fontSize={11}
                      fill="#1f1b16"
                    >
                      {c.name}
                    </text>
                  </g>
                );
              })}
              {preview.fireboxes.map((fb) => {
                const zFloor = fb.z_floor ?? 0;
                const zTop = fb.z_top ?? 0.3;
                return (
                  <rect
                    key={`${fb.name}-sec`}
                    x={sec.px(fb.x_min)}
                    y={sec.pv(zTop)}
                    width={Math.max((fb.x_max - fb.x_min) * sec.scale, 2)}
                    height={Math.max((zTop - zFloor) * sec.scale, 2)}
                    fill="#d96b27"
                    fillOpacity={0.22}
                    stroke="#b44323"
                    strokeDasharray="4 3"
                  >
                    <title>{fb.name}</title>
                  </rect>
                );
              })}
              {preview.bag_walls.map((bw) => {
                const zFoot = bw.z_foot ?? 0;
                const zTop = bw.z_top ?? 0.5;
                return (
                  <rect
                    key={`${bw.name}-sec`}
                    x={sec.px(bw.x_min)}
                    y={sec.pv(zTop)}
                    width={Math.max((bw.x_max - bw.x_min) * sec.scale, 2)}
                    height={Math.max((zTop - zFoot) * sec.scale, 2)}
                    fill="#8c5a3c"
                    fillOpacity={0.7}
                    stroke="#443c35"
                  >
                    <title>{bw.name}</title>
                  </rect>
                );
              })}
              {preview.chimneys.map((ch) => {
                const xc = ch.x_centre ?? secB.max_x;
                const cdBot = ch.depth_m ?? ch.diameter_m ?? 0.25;
                const cdTop = ch.top_depth_m ?? ch.top_diameter_m ?? cdBot;
                const zFoot = ch.z_foot ?? 0;
                const zTop = ch.z_top ?? ch.height_m ?? 1.5;
                const trapPts: [number, number][] = [
                  [xc - cdBot / 2, zFoot],
                  [xc + cdBot / 2, zFoot],
                  [xc + cdTop / 2, zTop],
                  [xc - cdTop / 2, zTop],
                ];
                return (
                  <polygon
                    key={`${ch.name}-sec`}
                    points={pointsAttr(trapPts, sec.px, sec.pv)}
                    fill="#7b746d"
                    fillOpacity={0.35}
                    stroke="#1f1b16"
                  >
                    <title>{ch.name}</title>
                  </polygon>
                );
              })}
              {(preview.flues ?? []).map((fl) => {
                if (fl.x_min == null || fl.x_max == null || fl.z_floor == null || fl.z_top == null) return null;
                return (
                  <rect
                    key={`${fl.name}-sec`}
                    x={sec.px(fl.x_min)}
                    y={sec.pv(fl.z_top)}
                    width={Math.max((fl.x_max - fl.x_min) * sec.scale, 2)}
                    height={Math.max((fl.z_top - fl.z_floor) * sec.scale, 2)}
                    fill="#38bdf8"
                    fillOpacity={0.22}
                    stroke="#0284c7"
                    strokeDasharray="3 2"
                  >
                    <title>{fl.name}</title>
                  </rect>
                );
              })}
              {(preview.openings ?? []).map((op) => {
                if (op.x_centre == null || op.z_foot == null || op.z_top == null) return null;
                const span =
                  op.face === "left" || op.face === "right" || op.face === "roof"
                    ? (op.width_m ?? op.diameter_m ?? 0.2)
                    : Math.max(op.wall_thickness_m ?? 0.22, 0.08);
                return (
                  <rect
                    key={`${op.name}-sec`}
                    x={sec.px(op.x_centre - span / 2)}
                    y={sec.pv(op.z_top)}
                    width={Math.max(span * sec.scale, 3)}
                    height={Math.max((op.z_top - op.z_foot) * sec.scale, 3)}
                    fill="#facc15"
                    fillOpacity={0.75}
                    stroke="#854d0e"
                  >
                    <title>{op.name}</title>
                  </rect>
                );
              })}
              {preview.roofs.map((r) =>
                renderRoofSection(r, preview.chambers, materials, sec.px, sec.pv, sec.scale),
              )}
            </svg>
            <figcaption>
              Cross-section
              <DimensionList dimensions={sectionDims} units={units} />
            </figcaption>
          </figure>
        )}

        {view === "front" && (
          <figure className="drawing">
            <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Front cross-section view (y-z)">
              <line
                x1={pad / 2}
                x2={w - pad / 2}
                y1={frontTf.pv(0)}
                y2={frontTf.pv(0)}
                stroke="#6b635a"
                strokeDasharray="6 4"
              />
              {preview.chambers.map((c) => {
                const wallT = c.wall_layers.reduce((s, l) => s + l.thickness_m, 0);
                const zTop = c.z_top ?? c.z_floor + 0.6;
                const yInMin = c.y_min;
                const yInMax = c.y_max;
                const yOutMin = yInMin - wallT;
                const yOutMax = yInMax + wallT;
                const fill = materials.get(c.wall_layers[0]?.material ?? "") ?? "#f2ebe0";
                return (
                  <g key={`${c.name}-front`}>
                    {wallT > 0 && (
                      <rect
                        x={frontTf.px(yOutMin)}
                        y={frontTf.pv(zTop)}
                        width={Math.max((yOutMax - yOutMin) * frontTf.scale, 2)}
                        height={Math.max((zTop - c.z_floor) * frontTf.scale, 2)}
                        fill={fill}
                        fillOpacity={0.5}
                        stroke="#443c35"
                      />
                    )}
                    <rect
                      x={frontTf.px(yInMin)}
                      y={frontTf.pv(zTop)}
                      width={Math.max((yInMax - yInMin) * frontTf.scale, 2)}
                      height={Math.max((zTop - c.z_floor) * frontTf.scale, 2)}
                      fill="#fffaf1"
                      stroke="#1f1b16"
                      strokeWidth={1.3}
                    />
                  </g>
                );
              })}
              {preview.roofs.map((r) => {
                const tIn = toPairs(r.transverse_intrados ?? []);
                const tEx = toPairs(r.transverse_extrados ?? []);
                if (tIn.length < 2 || tEx.length < 2) return null;
                const firstLayer = r.layers[0];
                const fill = firstLayer ? (materials.get(firstLayer.material) ?? FALLBACK_COLOURS[0]) : "#c46d45";
                const d = [
                  ...tIn.map(([y, z], i) => `${i === 0 ? "M" : "L"}${frontTf.px(y).toFixed(1)},${frontTf.pv(z).toFixed(1)}`),
                  ...[...tEx].reverse().map(([y, z]) => `L${frontTf.px(y).toFixed(1)},${frontTf.pv(z).toFixed(1)}`),
                  "Z",
                ].join(" ");
                return (
                  <path key={`${r.name}-front`} d={d} fill={fill} fillOpacity={0.85} stroke="#3c342d" strokeWidth={1.2}>
                    <title>{r.name}</title>
                  </path>
                );
              })}
              {preview.chimneys.map((ch) => {
                const yc = ch.y_centre ?? 0;
                const cwBot = ch.width_m ?? ch.diameter_m ?? 0.25;
                const cwTop = ch.top_width_m ?? ch.top_diameter_m ?? cwBot;
                const zFoot = ch.z_foot ?? 0;
                const zTop = ch.z_top ?? ch.height_m ?? 1.5;
                const trapPts: [number, number][] = [
                  [yc - cwBot / 2, zFoot],
                  [yc + cwBot / 2, zFoot],
                  [yc + cwTop / 2, zTop],
                  [yc - cwTop / 2, zTop],
                ];
                return (
                  <polygon
                    key={`${ch.name}-front`}
                    points={pointsAttr(trapPts, frontTf.px, frontTf.pv)}
                    fill="#7b746d"
                    fillOpacity={0.35}
                    stroke="#1f1b16"
                  >
                    <title>{ch.name}</title>
                  </polygon>
                );
              })}
              {(preview.openings ?? []).map((op) => {
                if (op.y_centre == null || op.z_foot == null || op.z_top == null) return null;
                const ow = op.width_m ?? op.diameter_m ?? 0.2;
                return (
                  <rect
                    key={`${op.name}-front`}
                    x={frontTf.px(op.y_centre - ow / 2)}
                    y={frontTf.pv(op.z_top)}
                    width={Math.max(ow * frontTf.scale, 3)}
                    height={Math.max((op.z_top - op.z_foot) * frontTf.scale, 3)}
                    fill="#facc15"
                    fillOpacity={0.75}
                    stroke="#854d0e"
                  >
                    <title>{op.name}</title>
                  </rect>
                );
              })}
            </svg>
            <figcaption>Front cross-section (y-z)</figcaption>
          </figure>
        )}
      </div>

      {materials.size > 0 && (
        <ul className="legend drawing-legend" aria-label="Material legend">
          {[...materials.entries()].map(([name, colour]) => (
            <li key={name}>
              <span className="swatch" style={{ background: colour }} /> {name}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
