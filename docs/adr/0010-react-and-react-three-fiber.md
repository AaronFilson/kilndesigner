# 10. The web app is React with React Three Fiber

- **Status:** superseded (by [ADR 0017](0017-engine-v2.md), [ADR 0019](0019-design3-format.md), and [ADR 0020](0020-retire-design2-procedural-models.md))
- **Date:** 2026-10-21

## Context

The web app is mostly a 3D viewer and a form-heavy editor. Angular and React are already shown
in other projects; what's new here is 3D in the browser.

## Decision

- React 19, Vite, TanStack Router and Query, and the OpenAPI-generated client, as in Studio
  Manager.
- React Three Fiber and drei for the viewer: glTF loading, part picking, section planes, exploded
  views by course, and a temperature heatmap as a custom shader driven by simulation results.
- Plans open as PDFs. The editor shows each derived value with a link to its working.

## Consequences

- Effort goes into the 3D work, not into learning another framework.
- The heatmap shader needs a WebGL2 fallback where WebGPU isn't available.

## In an interview

"I kept a framework I know so the new work was the 3D: a React Three Fiber viewer with picking,
section cuts and a shader heatmap of the firing simulation."

## Historical Addendum (2026-12-01)

React 19, Vite, TanStack Router and Query, and the OpenAPI-generated client remain in place, while
React Three Fiber and `@react-three/drei` were superseded during the Engine v2 cutover
([ADR 0017](0017-engine-v2.md)). The viewer now builds on the pure-`KilnSpec` 2D SVG blueprint
(`web/src/components/KilnDrawing2D.tsx`) and a zero-dependency native WebGL / SVG 3D mesh and
orbital projection toolkit (`web/src/mesh3d.ts`), keeping client bundle sizes small with zero
third-party 3D runtime dependencies.
