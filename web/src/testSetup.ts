import { afterEach } from "vitest";

// jsdom polyfills for CodeMirror 6 DOM measurement APIs.
if (typeof Range !== "undefined") {
  if (!Range.prototype.getClientRects) {
    Range.prototype.getClientRects = function getClientRects() {
      return [] as unknown as DOMRectList;
    };
  }
  if (!Range.prototype.getBoundingClientRect) {
    Range.prototype.getBoundingClientRect = function getBoundingClientRect() {
      return {
        x: 0,
        y: 0,
        width: 0,
        height: 0,
        top: 0,
        right: 0,
        bottom: 0,
        left: 0,
        toJSON() {
          return this;
        },
      } as DOMRect;
    };
  }
}

afterEach(() => {
  try {
    sessionStorage.clear();
  } catch {
    // Ignore storage unavailability
  }
  try {
    localStorage.removeItem("kilndesigner.pendingFork.v1");
  } catch {
    // Ignore storage unavailability
  }
});
