import { afterEach, describe, expect, it, vi } from "vitest";

import {
  MAX_SHARE_BYTES,
  buildSharePath,
  decodeShareSnapshot,
  encodeShareSnapshot,
  parseShareFromSearch,
} from "./share";

function encodeRawBytesBase64Url(bytes: Uint8Array): string {
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("share snapshot codec", () => {
  it("round-trips UTF-8 YAML snapshots with and without units", () => {
    const yaml = [
      "schema: 2",
      "name: Olsen Wood Kiln — ΔT 1300 °C",
      "notes: 'π/4·d² ≤ σ_allow 🔥'",
      "parts:",
      "  chamber: {width: 0.9 m, length: 1.2 m}",
    ].join("\n");

    const tokenNoUnits = encodeShareSnapshot({ name: "Olsen Wood Kiln", source: yaml });
    expect(tokenNoUnits).toMatch(/^[A-Za-z0-9_-]+$/);
    expect(decodeShareSnapshot(tokenNoUnits)).toEqual({
      v: 1,
      name: "Olsen Wood Kiln",
      source: yaml,
    });

    const tokenWithUnits = encodeShareSnapshot({
      name: "Imperial Test",
      source: yaml,
      units: "imperial",
    });
    expect(decodeShareSnapshot(tokenWithUnits)).toEqual({
      v: 1,
      name: "Imperial Test",
      source: yaml,
      units: "imperial",
    });
  });

  it("handles multi-chunk payloads safely and rejects oversized snapshots", () => {
    // > 32 KiB chunk size, < 64 KiB limit
    const largeYaml = `schema: 2\nnotes: "${"é".repeat(18_000)}"\n`;
    const token = encodeShareSnapshot({ name: "Large UTF-8", source: largeYaml, units: "metric" });
    const decoded = decodeShareSnapshot(token);
    expect(decoded?.source).toBe(largeYaml);
    expect(decoded?.units).toBe("metric");

    const oversized = "x".repeat(MAX_SHARE_BYTES + 1);
    expect(() => encodeShareSnapshot({ name: "Too Big", source: oversized })).toThrow(RangeError);
  });

  it("returns null for corrupt, malformed, non-UTF-8, or invalid-schema tokens", () => {
    expect(decodeShareSnapshot("")).toBeNull();
    expect(decodeShareSnapshot("a")).toBeNull(); // length % 4 === 1
    expect(decodeShareSnapshot("abc$def")).toBeNull(); // invalid char
    expect(decodeShareSnapshot("A".repeat(100_000))).toBeNull(); // oversized token

    // Invalid UTF-8 byte sequence
    const badUtf8 = encodeRawBytesBase64Url(new Uint8Array([0xff, 0xfe, 0xfd]));
    expect(decodeShareSnapshot(badUtf8)).toBeNull();

    // Valid UTF-8 but invalid JSON
    const badJson = encodeRawBytesBase64Url(new TextEncoder().encode("{not-json"));
    expect(decodeShareSnapshot(badJson)).toBeNull();

    // JSON primitives / arrays
    expect(
      decodeShareSnapshot(encodeRawBytesBase64Url(new TextEncoder().encode("null"))),
    ).toBeNull();
    expect(
      decodeShareSnapshot(encodeRawBytesBase64Url(new TextEncoder().encode("[1,2]"))),
    ).toBeNull();

    // Wrong version / missing fields / invalid units
    expect(
      decodeShareSnapshot(
        encodeRawBytesBase64Url(
          new TextEncoder().encode(JSON.stringify({ v: 2, name: "a", source: "b" })),
        ),
      ),
    ).toBeNull();
    expect(
      decodeShareSnapshot(
        encodeRawBytesBase64Url(
          new TextEncoder().encode(JSON.stringify({ v: 1, name: 123, source: "b" })),
        ),
      ),
    ).toBeNull();
    expect(
      decodeShareSnapshot(
        encodeRawBytesBase64Url(
          new TextEncoder().encode(
            JSON.stringify({ v: 1, name: "a", source: "b", units: "furlongs" }),
          ),
        ),
      ),
    ).toBeNull();

    // Decoded byte length slightly exceeding MAX_SHARE_BYTES while token length <= MAX_TOKEN_CHARS
    const justOverLimit = encodeRawBytesBase64Url(new Uint8Array(MAX_SHARE_BYTES + 1).fill(0x20));
    expect(decodeShareSnapshot(justOverLimit)).toBeNull();

    // Unexpected atob failure
    vi.spyOn(globalThis, "atob").mockImplementation(() => {
      throw new Error("atob failed");
    });
    expect(decodeShareSnapshot("abcd")).toBeNull();
  });

  it("builds share paths and parses snapshot tokens from URL search strings", () => {
    const payload = { name: "Demo Kiln", source: "schema: 2\nname: Demo\n", units: "metric" as const };
    const savedPath = buildSharePath("design 42", payload);
    expect(savedPath.startsWith("/designs/design%2042?snapshot=")).toBe(true);
    const query = savedPath.split("?")[1]!;
    expect(parseShareFromSearch(`?${query}`)).toEqual({ v: 1, ...payload });
    expect(parseShareFromSearch(query)).toEqual({ v: 1, ...payload });

    const newPath = buildSharePath(null, payload);
    expect(newPath.startsWith("/designs/new?snapshot=")).toBe(true);
    expect(buildSharePath("   ", payload).startsWith("/designs/new?snapshot=")).toBe(true);

    const largePayload = { name: "Big Kiln", source: "x".repeat(MAX_SHARE_BYTES + 1) };
    expect(buildSharePath("design 42", largePayload)).toBe("/share/design%2042");
    expect(() => buildSharePath(null, largePayload)).toThrow(RangeError);
    expect(() => buildSharePath("   ", largePayload)).toThrow(RangeError);

    expect(parseShareFromSearch("")).toBeNull();
    expect(parseShareFromSearch("?snapshot=bad$token")).toBeNull();
  });
});
