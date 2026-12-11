// @vitest-environment node
// The builder's presets against the engine's own library: a preset that names a material or an
// alloy the library does not have still draws and prices, and then fails its firing.
// (Node's environment, not a browser's: the test reads the library's files from disk.)
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { createDraftForPreset, KILN_PRESETS } from "./KilnFormEditor";

/** The ids one of the engine's library files defines (`- id: name` at the start of a line). */
function libraryIds(file: string): Set<string> {
  const text = readFileSync(
    new URL(`../../../core/src/kilndesigner/data/${file}`, import.meta.url),
    "utf-8",
  );
  return new Set([...text.matchAll(/^- id: (\S+)/gm)].map((match) => match[1]!));
}

describe("the builder's presets", () => {
  it("name only materials and alloys that are in the library", () => {
    const materials = libraryIds("materials.yaml");
    const alloys = libraryIds("alloys.yaml");
    expect(materials.has("ifb-k23")).toBe(true); // the files were found and read
    expect(alloys.has("kanthal-a1")).toBe(true);

    expect(KILN_PRESETS.length).toBeGreaterThan(0);
    for (const preset of KILN_PRESETS) {
      const draft = createDraftForPreset(preset.id);
      const layers = [
        ...(draft.wall_layers ?? []),
        ...(draft.crown_layers ?? []),
        ...(draft.floor_layers ?? []),
      ];
      expect(layers.length, preset.id).toBeGreaterThan(0);
      for (const layer of layers) {
        expect(materials.has(layer.material), `${preset.id}: ${layer.material}`).toBe(true);
        if (layer.library != null) {
          expect(materials.has(layer.library), `${preset.id}: ${layer.library}`).toBe(true);
        }
      }
      if (draft.element_alloy != null) {
        expect(alloys.has(draft.element_alloy), `${preset.id}: ${draft.element_alloy}`).toBe(true);
      }
    }
  });
});
