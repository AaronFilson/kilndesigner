// Stateless UTF-8 base64url snapshot codec for sharing kiln YAML designs via URLs.

export type ShareUnits = "metric" | "imperial";

export interface ShareSnapshotInput {
  name: string;
  source: string;
  units?: ShareUnits;
}

export interface ShareSnapshot extends ShareSnapshotInput {
  v: 1;
}

/** Maximum serialized UTF-8 byte length accepted for stateless URL snapshots (64 KiB). */
export const MAX_SHARE_BYTES = 65_536;

const MAX_TOKEN_CHARS = Math.ceil((MAX_SHARE_BYTES * 4) / 3) + 4;
const BASE64URL_RE = /^[A-Za-z0-9_-]+$/;
const CHUNK_SIZE = 0x8000;

function bytesToBase64Url(bytes: Uint8Array): string {
  const chunks: string[] = [];
  for (let i = 0; i < bytes.length; i += CHUNK_SIZE) {
    const slice = bytes.subarray(i, i + CHUNK_SIZE);
    chunks.push(String.fromCharCode(...slice));
  }
  return btoa(chunks.join("")).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlToBytes(token: string): Uint8Array | null {
  if (
    !token ||
    token.length > MAX_TOKEN_CHARS ||
    token.length % 4 === 1 ||
    !BASE64URL_RE.test(token)
  ) {
    return null;
  }
  const padLen = (4 - (token.length % 4)) % 4;
  const b64 = token.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat(padLen);
  let binary: string;
  try {
    binary = atob(b64);
  } catch {
    return null;
  }
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    out[i] = binary.charCodeAt(i);
  }
  return out;
}

function serializeSnapshotBytes(input: ShareSnapshotInput): Uint8Array {
  const payload: ShareSnapshot = {
    v: 1,
    name: input.name,
    source: input.source,
    ...(input.units !== undefined ? { units: input.units } : {}),
  };
  return new TextEncoder().encode(JSON.stringify(payload));
}

/**
 * Encode a kiln design snapshot (`name`, `source`, optional `units`) as a URL-safe
 * base64url UTF-8 token. Throws `RangeError` if the encoded payload exceeds `MAX_SHARE_BYTES`.
 */
export function encodeShareSnapshot(input: ShareSnapshotInput): string {
  const bytes = serializeSnapshotBytes(input);
  if (bytes.length > MAX_SHARE_BYTES) {
    throw new RangeError(
      `Share snapshot (${bytes.length} bytes) exceeds ${MAX_SHARE_BYTES}-byte limit`,
    );
  }
  return bytesToBase64Url(bytes);
}

/**
 * Decode and validate a base64url snapshot token. Returns `null` for any corrupt,
 * oversized, non-UTF-8, or malformed token without throwing.
 */
export function decodeShareSnapshot(token: string): ShareSnapshot | null {
  const bytes = base64UrlToBytes(token);
  if (!bytes || bytes.length > MAX_SHARE_BYTES) return null;

  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return null;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return null;
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return null;
  }
  const obj = parsed as Record<string, unknown>;
  if (obj.v !== 1 || typeof obj.name !== "string" || typeof obj.source !== "string") {
    return null;
  }
  if (obj.units !== undefined && obj.units !== "metric" && obj.units !== "imperial") {
    return null;
  }
  return {
    v: 1,
    name: obj.name,
    source: obj.source,
    ...(obj.units !== undefined ? { units: obj.units } : {}),
  };
}

/**
 * Build a relative application path carrying a stateless snapshot query parameter,
 * targeting `/designs/:id` when saved or `/designs/new` for unsaved drafts.
 * Saved designs exceeding `MAX_SHARE_BYTES` fall back to `/share/:id`.
 */
export function buildSharePath(
  designId: string | null | undefined,
  snapshotPayload: ShareSnapshotInput,
): string {
  const trimmedId = designId?.trim() ?? "";
  const bytes = serializeSnapshotBytes(snapshotPayload);
  if (bytes.length > MAX_SHARE_BYTES) {
    if (trimmedId.length > 0) {
      return `/share/${encodeURIComponent(trimmedId)}`;
    }
    throw new RangeError(
      `Share snapshot (${bytes.length} bytes) exceeds ${MAX_SHARE_BYTES}-byte limit`,
    );
  }
  const token = bytesToBase64Url(bytes);
  const base = trimmedId.length > 0 ? `/designs/${encodeURIComponent(trimmedId)}` : "/designs/new";
  return `${base}?snapshot=${token}`;
}

/** Extract and decode `?snapshot=...` from a URL query string, or return `null`. */
export function parseShareFromSearch(search: string): ShareSnapshot | null {
  const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  const token = params.get("snapshot");
  return token ? decodeShareSnapshot(token) : null;
}
