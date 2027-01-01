// Zero-dependency interactive 3D kiln viewer (native WebGL with automatic SVG 3D fallback).
import { useEffect, useMemo, useRef, useState, type PointerEvent, type WheelEvent } from "react";

import type { V2GeometryPreview, V2ResolvedMeshResponse } from "../geometryTypes";
import {
  buildKilnMesh,
  buildResolvedCadMesh,
  isPreviewDoorOrPlug,
  isResolvedDoorOrPlugPart,
  isResolvedPlumbingPart,
  isResolvedRoofPart,
  isResolvedSteelPart,
  orbitCameraMatrix,
  projectMeshToSvgFaces,
  type KilnMesh3D,
  type SectionCutMode,
} from "../mesh3d";

const EMPTY_MESH: KilnMesh3D = {
  positions: new Float32Array(0),
  normals: new Float32Array(0),
  colors: new Float32Array(0),
  triangleCount: 0,
  faces: [],
  bounds: { min: [0, 0, 0], max: [0, 0, 0], center: [0, 0, 0], radius: 0 },
  cameraBounds: { min: [0, 0, 0], max: [0, 0, 0], center: [0, 0, 0], radius: 0 },
};

const VIEW_WIDTH = 640;
const VIEW_HEIGHT = 400;
const DEFAULT_PREVIEW_AZIMUTH = -135;
const DEFAULT_CAD_AZIMUTH = -130;
const DEFAULT_ELEVATION = 25;
const DEFAULT_ZOOM = 1;
const LIGHT_DIRECTION = new Float32Array([0.45, 0.35, 0.82]);

const VERTEX_SHADER_SRC = `
attribute vec3 aPosition;
attribute vec3 aNormal;
attribute vec3 aColor;
uniform mat4 uViewProjection;
varying vec3 vNormal;
varying vec3 vColor;
void main() {
  gl_Position = uViewProjection * vec4(aPosition, 1.0);
  vNormal = aNormal;
  vColor = aColor;
}
`;

const FRAGMENT_SHADER_SRC = `
precision mediump float;
uniform vec3 uLightDir;
varying vec3 vNormal;
varying vec3 vColor;
void main() {
  vec3 n = normalize(vNormal);
  vec3 base = vColor;
  if (!gl_FrontFacing) {
    n = -n;
    base = mix(base, vec3(0.42, 0.24, 0.16), 0.35);
  }
  float diff = max(dot(n, normalize(uLightDir)), 0.0);
  vec3 lit = base * (0.48 + 0.52 * diff);
  gl_FragColor = vec4(lit, 1.0);
}
`;

function compileShader(
  gl: WebGLRenderingContext,
  type: number,
  source: string,
): WebGLShader | null {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader?.(shader);
    return null;
  }
  return shader;
}

function buildWireframeBuffers(mesh: KilnMesh3D): {
  positions: Float32Array;
  normals: Float32Array;
  colors: Float32Array;
  vertexCount: number;
} {
  const triCount = mesh.triangleCount;
  const positions = new Float32Array(triCount * 18);
  const normals = new Float32Array(triCount * 18);
  const colors = new Float32Array(triCount * 18);
  const edgeOrder = [0, 1, 1, 2, 2, 0];

  for (let t = 0; t < triCount; t += 1) {
    const srcBase = t * 9;
    const dstBase = t * 18;
    for (let e = 0; e < 6; e += 1) {
      const vIdx = edgeOrder[e]!;
      const s = srcBase + vIdx * 3;
      const d = dstBase + e * 3;
      positions[d] = mesh.positions[s]!;
      positions[d + 1] = mesh.positions[s + 1]!;
      positions[d + 2] = mesh.positions[s + 2]!;
      normals[d] = mesh.normals[s]!;
      normals[d + 1] = mesh.normals[s + 1]!;
      normals[d + 2] = mesh.normals[s + 2]!;
      colors[d] = mesh.colors[s]!;
      colors[d + 1] = mesh.colors[s + 1]!;
      colors[d + 2] = mesh.colors[s + 2]!;
    }
  }
  return { positions, normals, colors, vertexCount: triCount * 6 };
}

interface CachedGlEntry {
  gl: WebGLRenderingContext;
  program: WebGLProgram;
  vert: WebGLShader;
  frag: WebGLShader;
  posBuf: WebGLBuffer | null;
  normBuf: WebGLBuffer | null;
  colBuf: WebGLBuffer | null;
  posLoc: number;
  normLoc: number;
  colLoc: number;
  vpLoc: WebGLUniformLocation | null;
  lightLoc: WebGLUniformLocation | null;
  meshRef: KilnMesh3D | null;
  wireframe: boolean;
  vertexCount: number;
}

const GL_CACHE = new WeakMap<HTMLCanvasElement, CachedGlEntry>();

function disposeWebGLCache(canvas: HTMLCanvasElement): void {
  const entry = GL_CACHE.get(canvas);
  if (!entry) return;
  GL_CACHE.delete(canvas);
  const { gl } = entry;
  if (entry.posBuf) gl.deleteBuffer?.(entry.posBuf);
  if (entry.normBuf) gl.deleteBuffer?.(entry.normBuf);
  if (entry.colBuf) gl.deleteBuffer?.(entry.colBuf);
  gl.deleteProgram?.(entry.program);
  gl.deleteShader?.(entry.vert);
  gl.deleteShader?.(entry.frag);
}

function getOrCreateGlEntry(canvas: HTMLCanvasElement): CachedGlEntry | null {
  const existing = GL_CACHE.get(canvas);
  if (existing) return existing;

  let gl: WebGLRenderingContext | null = null;
  try {
    gl = (canvas.getContext("webgl2") ?? canvas.getContext("webgl")) as WebGLRenderingContext | null;
  } catch {
    gl = null;
  }
  if (!gl) return null;

  const vert = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER_SRC);
  const frag = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER_SRC);
  if (!vert || !frag) {
    if (vert) gl.deleteShader?.(vert);
    if (frag) gl.deleteShader?.(frag);
    return null;
  }

  const program = gl.createProgram();
  if (!program) {
    gl.deleteShader?.(vert);
    gl.deleteShader?.(frag);
    return null;
  }
  gl.attachShader(program, vert);
  gl.attachShader(program, frag);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram?.(program);
    gl.deleteShader?.(vert);
    gl.deleteShader?.(frag);
    return null;
  }

  const entry: CachedGlEntry = {
    gl,
    program,
    vert,
    frag,
    posBuf: gl.createBuffer(),
    normBuf: gl.createBuffer(),
    colBuf: gl.createBuffer(),
    posLoc: gl.getAttribLocation(program, "aPosition"),
    normLoc: gl.getAttribLocation(program, "aNormal"),
    colLoc: gl.getAttribLocation(program, "aColor"),
    vpLoc: gl.getUniformLocation(program, "uViewProjection"),
    lightLoc: gl.getUniformLocation(program, "uLightDir"),
    meshRef: null,
    wireframe: false,
    vertexCount: 0,
  };
  GL_CACHE.set(canvas, entry);
  return entry;
}

function drawWebGLMesh(
  canvas: HTMLCanvasElement,
  mesh: KilnMesh3D,
  azimuthDeg: number,
  elevationDeg: number,
  zoom: number,
  wireframe: boolean,
): boolean {
  const entry = getOrCreateGlEntry(canvas);
  if (!entry) return false;
  const { gl, program } = entry;

  gl.useProgram(program);

  if (entry.meshRef !== mesh || entry.wireframe !== wireframe) {
    const data = wireframe
      ? buildWireframeBuffers(mesh)
      : {
          positions: mesh.positions,
          normals: mesh.normals,
          colors: mesh.colors,
          vertexCount: mesh.triangleCount * 3,
        };
    const upload = (buffer: WebGLBuffer | null, bufData: Float32Array) => {
      if (!buffer) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, bufData, gl.STATIC_DRAW);
    };
    upload(entry.posBuf, data.positions);
    upload(entry.normBuf, data.normals);
    upload(entry.colBuf, data.colors);
    entry.meshRef = mesh;
    entry.wireframe = wireframe;
    entry.vertexCount = data.vertexCount;
  }

  const bindAttr = (loc: number, buffer: WebGLBuffer | null) => {
    if (loc < 0 || !buffer) return;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
  };
  bindAttr(entry.posLoc, entry.posBuf);
  bindAttr(entry.normLoc, entry.normBuf);
  bindAttr(entry.colLoc, entry.colBuf);

  const frameBounds = mesh.cameraBounds ?? mesh.bounds;
  const distance = Math.max(frameBounds.radius * 2.6, 1.2) / Math.max(zoom, 0.1);
  const camera = orbitCameraMatrix({
    target: frameBounds.center,
    azimuthDeg,
    elevationDeg,
    distance,
    aspect: VIEW_WIDTH / VIEW_HEIGHT,
  });

  if (entry.vpLoc) gl.uniformMatrix4fv(entry.vpLoc, false, camera.viewProjection);
  if (entry.lightLoc) gl.uniform3fv(entry.lightLoc, LIGHT_DIRECTION);

  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.enable(gl.DEPTH_TEST);
  gl.clearColor(0.96, 0.95, 0.92, 1.0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  if (entry.vertexCount > 0) {
    gl.drawArrays(wireframe ? gl.LINES : gl.TRIANGLES, 0, entry.vertexCount);
  }
  return true;
}

/** Interactive 3D kiln viewer using native WebGL when available and SVG 3D fallback otherwise. */
export function KilnViewer3D({
  preview,
  resolvedMesh,
  compact = false,
}: {
  preview?: V2GeometryPreview | null;
  resolvedMesh?: V2ResolvedMeshResponse | null;
  compact?: boolean;
}) {
  const isResolvedCad = Boolean(resolvedMesh);
  const defaultAzimuth = isResolvedCad ? DEFAULT_CAD_AZIMUTH : DEFAULT_PREVIEW_AZIMUTH;
  const [azimuthDeg, setAzimuthDeg] = useState(defaultAzimuth);
  const [elevationDeg, setElevationDeg] = useState(DEFAULT_ELEVATION);
  const [zoom, setZoom] = useState(DEFAULT_ZOOM);
  const [cutawayFraction, setCutawayFraction] = useState(1);
  const [sectionCut, setSectionCut] = useState<SectionCutMode>("off");
  const [sectionFlip, setSectionFlip] = useState(false);
  const [hideRoof, setHideRoof] = useState(false);
  const [openDoorsAndPlugs, setOpenDoorsAndPlugs] = useState(false);
  const [wireframe, setWireframe] = useState(false);
  const [explodeLayers, setExplodeLayers] = useState(false);
  const [showOvercoat, setShowOvercoat] = useState(false);
  const [showSteel, setShowSteel] = useState(true);
  const [showPlumbing, setShowPlumbing] = useState(true);
  const [forceSvg, setForceSvg] = useState(false);
  const [webglUnavailable, setWebglUnavailable] = useState(false);

  useEffect(() => {
    setAzimuthDeg(defaultAzimuth);
  }, [defaultAzimuth]);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragRef = useRef<{ active: boolean; x: number; y: number }>({
    active: false,
    x: 0,
    y: 0,
  });

  const modelName = resolvedMesh?.name ?? preview?.name ?? "Kiln";
  const hasOvercoat = useMemo(
    () => Boolean(resolvedMesh?.parts.some((p) => p.kind.toLowerCase() === "overcoat")),
    [resolvedMesh],
  );
  const hasSteel = useMemo(
    () => Boolean(resolvedMesh?.parts.some(isResolvedSteelPart)),
    [resolvedMesh],
  );
  const hasPlumbing = useMemo(
    () => Boolean(resolvedMesh?.parts.some(isResolvedPlumbingPart)),
    [resolvedMesh],
  );
  const hasRoof = useMemo(
    () =>
      Boolean(
        resolvedMesh
          ? resolvedMesh.parts.some(isResolvedRoofPart)
          : preview && preview.roofs.length > 0,
      ),
    [resolvedMesh, preview],
  );
  const hasDoorsOrPlugs = useMemo(
    () =>
      Boolean(
        resolvedMesh
          ? resolvedMesh.parts.some(isResolvedDoorOrPlugPart)
          : preview?.openings?.some(isPreviewDoorOrPlug),
      ),
    [resolvedMesh, preview],
  );
  const mesh = useMemo(() => {
    if (resolvedMesh) {
      return buildResolvedCadMesh(resolvedMesh, {
        cutawayFraction,
        sectionCut,
        sectionFlip,
        hideRoof,
        openDoorsAndPlugs,
        explodeLayers,
        hideOvercoat: hasOvercoat && !showOvercoat,
        hideSteel: hasSteel && !showSteel,
        hidePlumbing: hasPlumbing && !showPlumbing,
      });
    }
    if (preview) {
      return buildKilnMesh(preview, {
        cutawayFraction,
        sectionCut,
        sectionFlip,
        hideRoof,
        openDoorsAndPlugs,
        explodeLayers,
      });
    }
    return EMPTY_MESH;
  }, [
    preview,
    resolvedMesh,
    cutawayFraction,
    sectionCut,
    sectionFlip,
    hideRoof,
    openDoorsAndPlugs,
    explodeLayers,
    hasOvercoat,
    showOvercoat,
    hasSteel,
    showSteel,
    hasPlumbing,
    showPlumbing,
  ]);

  const useWebGL = !forceSvg && !webglUnavailable && mesh.triangleCount > 0;

  useEffect(() => {
    const canvas = canvasRef.current;
    return () => {
      if (canvas) disposeWebGLCache(canvas);
    };
  }, [useWebGL]);

  useEffect(() => {
    if (!useWebGL) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ok = drawWebGLMesh(canvas, mesh, azimuthDeg, elevationDeg, zoom, wireframe);
    if (!ok) {
      setWebglUnavailable(true);
    }
  }, [useWebGL, mesh, azimuthDeg, elevationDeg, zoom, wireframe]);

  const svgFaces = useMemo(() => {
    if (useWebGL || mesh.triangleCount === 0) return [];
    return projectMeshToSvgFaces(mesh, {
      width: VIEW_WIDTH,
      height: VIEW_HEIGHT,
      azimuthDeg,
      elevationDeg,
      zoom,
      backfaceCull: sectionCut === "off" && cutawayFraction >= 1 && !hideRoof,
    });
  }, [useWebGL, mesh, azimuthDeg, elevationDeg, zoom, sectionCut, cutawayFraction, hideRoof]);

  const handlePointerDown = (e: PointerEvent<HTMLElement>) => {
    dragRef.current = { active: true, x: e.clientX, y: e.clientY };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const handlePointerMove = (e: PointerEvent<HTMLElement>) => {
    if (!dragRef.current.active) return;
    const dx = e.clientX - dragRef.current.x;
    const dy = e.clientY - dragRef.current.y;
    dragRef.current = { active: true, x: e.clientX, y: e.clientY };
    setAzimuthDeg((prev) => prev - dx * 0.6);
    setElevationDeg((prev) => Math.max(-89, Math.min(89, prev + dy * 0.6)));
  };

  const handlePointerUp = (e: PointerEvent<HTMLElement>) => {
    dragRef.current.active = false;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
  };

  const handleWheel = (e: WheelEvent<HTMLElement>) => {
    const factor = e.deltaY > 0 ? 0.9 : 1.1;
    setZoom((prev) => Math.max(0.4, Math.min(3.0, Number((prev * factor).toFixed(2)))));
  };

  const resetCamera = () => {
    setAzimuthDeg(defaultAzimuth);
    setElevationDeg(DEFAULT_ELEVATION);
    setZoom(DEFAULT_ZOOM);
    setCutawayFraction(1);
    setSectionCut("off");
    setSectionFlip(false);
    setHideRoof(false);
    setOpenDoorsAndPlugs(false);
    setWireframe(false);
    setExplodeLayers(false);
    setShowOvercoat(false);
    setShowSteel(true);
    setShowPlumbing(true);
  };

  return (
    <div className={`viewer-3d-frame${compact ? " compact" : ""}`}>
      <div className="viewer-3d-controls">
        <span className="pill">{useWebGL ? "WebGL 3D" : "SVG 3D Fallback"}</span>
        {!webglUnavailable && mesh.triangleCount > 0 && (
          <button
            type="button"
            className="secondary"
            onClick={() => setForceSvg((v) => !v)}
          >
            {forceSvg ? "Use WebGL 3D" : "Use SVG 3D"}
          </button>
        )}
        {hasDoorsOrPlugs && (
          <button
            type="button"
            className={openDoorsAndPlugs ? "secondary active" : "secondary"}
            aria-pressed={openDoorsAndPlugs}
            onClick={() => setOpenDoorsAndPlugs((v) => !v)}
          >
            {openDoorsAndPlugs ? "Close doors & plugs" : "Open doors & plugs"}
          </button>
        )}
        {hasRoof && (
          <button
            type="button"
            className={hideRoof ? "secondary active" : "secondary"}
            aria-pressed={hideRoof}
            onClick={() => setHideRoof((v) => !v)}
          >
            {hideRoof ? "Put roof on" : "Take roof off"}
          </button>
        )}
        <div className="viewer-3d-segmented" role="group" aria-label="Cut in half">
          <button
            type="button"
            className={sectionCut === "off" ? "secondary active" : "secondary"}
            aria-pressed={sectionCut === "off"}
            onClick={() => {
              setSectionCut("off");
              setSectionFlip(false);
            }}
          >
            Whole
          </button>
          <button
            type="button"
            className={sectionCut === "lengthwise" ? "secondary active" : "secondary"}
            aria-pressed={sectionCut === "lengthwise"}
            onClick={() => setSectionCut("lengthwise")}
          >
            Cut lengthwise
          </button>
          <button
            type="button"
            className={sectionCut === "crosswise" ? "secondary active" : "secondary"}
            aria-pressed={sectionCut === "crosswise"}
            onClick={() => setSectionCut("crosswise")}
          >
            Cut crosswise
          </button>
          {sectionCut !== "off" && (
            <button
              type="button"
              className={sectionFlip ? "secondary active" : "secondary"}
              aria-pressed={sectionFlip}
              onClick={() => setSectionFlip((v) => !v)}
            >
              Flip half
            </button>
          )}
        </div>
        <label className="v2-toggle">
          Cutaway
          <input
            type="range"
            aria-label="Cutaway z-fraction"
            min="0.15"
            max="1"
            step="0.05"
            value={cutawayFraction}
            onChange={(e) => setCutawayFraction(Number(e.target.value))}
          />
          <span>{Math.round(cutawayFraction * 100)}%</span>
        </label>
        <label className="v2-toggle">
          <input
            type="checkbox"
            checked={wireframe}
            onChange={(e) => setWireframe(e.target.checked)}
          />
          Wireframe
        </label>
        <label className="v2-toggle">
          <input
            type="checkbox"
            checked={explodeLayers}
            onChange={(e) => setExplodeLayers(e.target.checked)}
          />
          Explode layers
        </label>
        {hasOvercoat && (
          <label className="v2-toggle">
            <input
              type="checkbox"
              checked={showOvercoat}
              onChange={(e) => setShowOvercoat(e.target.checked)}
            />
            Mud overcoat
          </label>
        )}
        {hasSteel && (
          <label className="v2-toggle">
            <input
              type="checkbox"
              checked={showSteel}
              onChange={(e) => setShowSteel(e.target.checked)}
            />
            Show steel
          </label>
        )}
        {hasPlumbing && (
          <label className="v2-toggle">
            <input
              type="checkbox"
              checked={showPlumbing}
              onChange={(e) => setShowPlumbing(e.target.checked)}
            />
            Show plumbing
          </label>
        )}
        <button
          type="button"
          className="secondary"
          aria-label="Zoom out"
          onClick={() => setZoom((z) => Math.max(0.4, Number((z - 0.2).toFixed(2))))}
        >
          −
        </button>
        <button
          type="button"
          className="secondary"
          aria-label="Zoom in"
          onClick={() => setZoom((z) => Math.min(3.0, Number((z + 0.2).toFixed(2))))}
        >
          +
        </button>
        <button type="button" className="secondary" onClick={resetCamera}>
          Reset camera
        </button>
      </div>

      {mesh.triangleCount === 0 ? (
        <p className="muted">No 3D chamber or roof geometry available to render.</p>
      ) : (
        <div
          className="viewer-3d-viewport"
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
          onWheel={handleWheel}
        >
          {useWebGL ? (
            <canvas
              ref={canvasRef}
              width={VIEW_WIDTH}
              height={VIEW_HEIGHT}
              role="img"
              aria-label={`3D kiln view (${modelName})`}
            />
          ) : (
            <svg
              viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
              role="img"
              aria-label={`3D kiln view (${modelName})`}
            >
              <rect width={VIEW_WIDTH} height={VIEW_HEIGHT} fill="var(--bg, #f7f4ee)" />
              {svgFaces.map((face, idx) => (
                <polygon
                  key={`${face.part}-${face.layer}-${idx}`}
                  points={face.points}
                  fill={wireframe ? "none" : face.fill}
                  stroke={wireframe ? face.fill : "rgba(0, 0, 0, 0.14)"}
                  strokeWidth={wireframe ? 1 : 0.4}
                />
              ))}
            </svg>
          )}
        </div>
      )}

      <p className="muted viewer-3d-meta">
        Drag to orbit · Azimuth {Math.round(azimuthDeg)}° · Elevation {Math.round(elevationDeg)}° ·
        Zoom {zoom.toFixed(1)}× · {mesh.triangleCount} triangles
      </p>
    </div>
  );
}
