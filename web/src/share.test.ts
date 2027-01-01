import { deflateRawSync, inflateRawSync } from "node:zlib";
import { afterEach, describe, expect, it, vi } from "vitest";

import { deflateRaw, inflateRaw } from "./deflateRaw";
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

describe("deflateRaw RFC 1951 codec", () => {
  it("interoperates with node:zlib across empty, stored, fixed, and dynamic blocks", () => {
    const samples = [
      new Uint8Array(0),
      new TextEncoder().encode("short"),
      new TextEncoder().encode(
        "schema: 2\nname: Kiln\n" +
          "  - material: ifb-k26\n    thickness: 4.5 in\n    role: hotface\n".repeat(40),
      ),
    ];

    for (const sample of samples) {
      const ours = deflateRaw(sample);
      // Node zlib inflates our fixed-Huffman stream cleanly (compare bytes across jsdom/Node realms)
      expect(Array.from(inflateRawSync(ours))).toEqual(Array.from(sample));
      // Our decoder inflates both our stream and Node zlib's dynamic-Huffman stream
      expect(Array.from(inflateRaw(ours, MAX_SHARE_BYTES) ?? [])).toEqual(Array.from(sample));
      const nodeDeflated = new Uint8Array(deflateRawSync(sample));
      expect(Array.from(inflateRaw(nodeDeflated, MAX_SHARE_BYTES) ?? [])).toEqual(
        Array.from(sample),
      );
    }

    // Stored block (BTYPE=00) via node:zlib level 0
    const rawText = new TextEncoder().encode("Stored block payload for RFC 1951 coverage test");
    const stored = new Uint8Array(deflateRawSync(rawText, { level: 0 }));
    expect(Array.from(inflateRaw(stored, MAX_SHARE_BYTES) ?? [])).toEqual(Array.from(rawText));

    // Rejects corrupted streams and zip bombs exceeding maxOutputBytes
    expect(inflateRaw(new Uint8Array([0xff, 0xff]), 100)).toBeNull();
    expect(inflateRaw(new Uint8Array([0b111]), 100)).toBeNull(); // reserved BTYPE=3
    const bomb = deflateRaw(new Uint8Array(512).fill(0x41));
    expect(inflateRaw(bomb, 64)).toBeNull();

    // Dynamic Huffman block whose code-length table violates Kraft's inequality (three 1-bit codes)
    // Header: BFINAL=1, BTYPE=10 (dynamic), HLIT=0 (257), HDIST=0 (1), HCLEN=14 (18 code lengths)
    const kraftBits: number[] = [];
    const pushBits = (val: number, n: number) => {
      for (let i = 0; i < n; i += 1) kraftBits.push((val >>> i) & 1);
    };
    pushBits(1, 1); // BFINAL
    pushBits(2, 2); // BTYPE = dynamic Huffman
    pushBits(0, 5); // HLIT = 257
    pushBits(0, 5); // HDIST = 1
    pushBits(14, 4); // HCLEN = 18 entries
    // First 3 entries in CODE_LENGTH_ORDER (16, 17, 18) each given length 1 -> 3 > 2 (Kraft fails)
    for (let i = 0; i < 3; i += 1) pushBits(1, 3);
    for (let i = 3; i < 18; i += 1) pushBits(0, 3);
    const kraftBytes = new Uint8Array(Math.ceil(kraftBits.length / 8));
    for (let i = 0; i < kraftBits.length; i += 1) {
      if (kraftBits[i]) kraftBytes[i >> 3]! |= 1 << (i & 7);
    }
    expect(inflateRaw(kraftBytes, 100)).toBeNull();
  });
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
    expect(tokenNoUnits).toMatch(/^(z\.)?[A-Za-z0-9_-]+$/);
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

  it("compresses repetitive YAML substantially with z. prefix and decodes legacy v1 tokens", () => {
    const yaml =
      "schema: 2\nname: Repetitive Brick Kiln\nmode: user\n" +
      "parts:\n  chamber:\n    walls:\n" +
      "      - {material: ifb-k26, role: hotface, thickness: 4.5 in}\n".repeat(45);
    const compressed = encodeShareSnapshot({ name: "Repetitive", source: yaml, units: "imperial" });
    const legacy = encodeRawBytesBase64Url(
      new TextEncoder().encode(
        JSON.stringify({ v: 1, name: "Repetitive", source: yaml, units: "imperial" }),
      ),
    );
    expect(compressed.startsWith("z.")).toBe(true);
    expect(compressed.length).toBeLessThan(legacy.length / 3);
    expect(decodeShareSnapshot(compressed)?.source).toBe(yaml);
    expect(decodeShareSnapshot(legacy)?.source).toBe(yaml);
    expect(decodeShareSnapshot("z.bad$token")).toBeNull();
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
    expect(decodeShareSnapshot("A".repeat(MAX_SHARE_BYTES * 2))).toBeNull(); // oversized token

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

  it("builds public share paths and parses ?s= and ?snapshot= tokens from URL search strings", () => {
    const payload = { name: "Demo Kiln", source: "schema: 2\nname: Demo\n", units: "metric" as const };
    const savedPath = buildSharePath("design 42", payload);
    expect(savedPath.startsWith("/share?s=")).toBe(true);
    const query = savedPath.split("?")[1]!;
    expect(parseShareFromSearch(`?${query}`)).toEqual({ v: 1, ...payload });
    expect(parseShareFromSearch(query)).toEqual({ v: 1, ...payload });

    const token = query.slice(2);
    expect(parseShareFromSearch(`?snapshot=${token}`)).toEqual({ v: 1, ...payload });

    const newPath = buildSharePath(null, payload);
    expect(newPath.startsWith("/share?s=")).toBe(true);
    expect(buildSharePath("   ", payload).startsWith("/share?s=")).toBe(true);

    const largePayload = { name: "Big Kiln", source: "x".repeat(MAX_SHARE_BYTES + 1) };
    expect(() => buildSharePath("design 42", largePayload)).toThrow(RangeError);
    expect(() => buildSharePath(null, largePayload)).toThrow(RangeError);
    expect(() => buildSharePath("   ", largePayload)).toThrow(RangeError);

    expect(parseShareFromSearch("")).toBeNull();
    expect(parseShareFromSearch("?s=bad$token")).toBeNull();
    expect(parseShareFromSearch("?snapshot=bad$token")).toBeNull();
  });
});
