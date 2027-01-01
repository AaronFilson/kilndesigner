// Zero-dependency YAML quick-edit helpers that preserve comments and surrounding structure.

export interface QuickFields {
  name: string;
  cone: string;
  fuel: string;
}

function splitLines(source: string): { lines: string[]; eol: string; trailingNewline: boolean } {
  const eol = source.includes("\r\n") ? "\r\n" : "\n";
  const trailingNewline = source.endsWith("\n");
  const raw = source.split(/\r?\n/);
  if (trailingNewline) raw.pop();
  return { lines: raw, eol, trailingNewline };
}

function joinLines(lines: string[], eol: string, trailingNewline: boolean): string {
  const text = lines.join(eol);
  return trailingNewline || text.length > 0 ? `${text}${eol}` : text;
}

function unquoteScalar(raw: string): string {
  const trimmed = raw.trim();
  const singleMatch = trimmed.match(/^'((?:[^']|'')*)'(?:\s+#.*)?$/);
  if (singleMatch?.[1] !== undefined) {
    return singleMatch[1].replace(/''/g, "'");
  }
  const doubleMatch = trimmed.match(/^"((?:\\.|[^"])*)"(?:\s+#.*)?$/);
  if (doubleMatch?.[1] !== undefined) {
    return doubleMatch[1].replace(/\\"/g, '"').replace(/\\\\/g, "\\");
  }
  const commentIdx = trimmed.search(/\s+#/);
  return (commentIdx >= 0 ? trimmed.slice(0, commentIdx) : trimmed).trim();
}

function extractInlineOrScalar(rawValue: string): string {
  const trimmed = rawValue.trim();
  if (!trimmed) return "";
  if (trimmed.startsWith("{")) {
    const valMatch = trimmed.match(/\bvalue:\s*('(?:[^']|'')*'|"(?:\\.|[^"])*"|[^,}\n]+)/);
    return valMatch?.[1] ? unquoteScalar(valMatch[1]) : "";
  }
  if (trimmed.startsWith("[")) {
    const endIdx = trimmed.lastIndexOf("]");
    const inner = endIdx > 0 ? trimmed.slice(1, endIdx) : trimmed.slice(1);
    const first = inner.split(",")[0] ?? "";
    return unquoteScalar(first);
  }
  return unquoteScalar(trimmed);
}

function formatYamlScalar(value: string): string {
  if (
    value === "" ||
    /[:#{}[\],&*!|>'"%@`]|^\s|\s$/.test(value) ||
    /^(true|false|null|yes|no|on|off|~|-?\d+(\.\d+)?)$/i.test(value)
  ) {
    return `'${value.replace(/'/g, "''")}'`;
  }
  return value;
}

function normalizeCone(raw: string): string {
  return raw.replace(/^cone\s+/i, "").trim();
}

function findTopLevelSection(lines: string[], key: string): { start: number; end: number } | null {
  const headerRe = new RegExp(`^${key}:\\s*(?:#.*)?$`);
  const start = lines.findIndex((line) => headerRe.test(line));
  if (start < 0) return null;
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i++) {
    const line = lines[i] ?? "";
    if (line.trim() === "" || /^\s*#/.test(line)) continue;
    if (!/^\s/.test(line)) {
      end = i;
      break;
    }
  }
  return { start, end };
}

/** Read top-level name, firing target cone, and primary fuel/elements label from design2 YAML. */
export function readQuickFields(source: string): QuickFields {
  const { lines } = splitLines(source);
  let name = "";
  let cone = "";
  let fuel = "";

  for (const line of lines) {
    const m = line.match(/^name:[ \t]*(.*)$/);
    if (m) {
      name = extractInlineOrScalar(m[1] ?? "");
      break;
    }
  }

  const firing = findTopLevelSection(lines, "firing");
  if (firing) {
    for (let i = firing.start + 1; i < firing.end; i++) {
      const line = lines[i] ?? "";
      if (/^\s*#/.test(line)) continue;
      const targetMatch = line.match(/^\s+target:[ \t]*(.+)$/);
      if (targetMatch?.[1] && !targetMatch[1].trim().startsWith("#")) {
        cone = normalizeCone(extractInlineOrScalar(targetMatch[1]));
        if (cone) break;
      }
      const coneMatch = line.match(/^\s+cone:[ \t]*(.+)$/);
      if (coneMatch?.[1] && !coneMatch[1].trim().startsWith("#")) {
        cone = normalizeCone(extractInlineOrScalar(coneMatch[1]));
        if (cone) break;
      }
      const inlineConeMatch = line.match(
        /\{[^}]*\bcone:\s*('(?:[^']|'')*'|"(?:\\.|[^"])*"|[^,}\s]+)/,
      );
      if (inlineConeMatch?.[1]) {
        cone = normalizeCone(unquoteScalar(inlineConeMatch[1]));
        if (cone) break;
      }
    }
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? "";
    if (/^\s*#/.test(line)) continue;
    const fuelMatch = line.match(/^\s*fuel:[ \t]*(.+)$/);
    if (fuelMatch?.[1] && !fuelMatch[1].trim().startsWith("#")) {
      const rawFuel = fuelMatch[1].trim();
      if (rawFuel.startsWith("{")) {
        const innerFuel = rawFuel.match(
          /\bfuel:\s*('(?:[^']|'')*'|"(?:\\.|[^"])*"|[^,}\s]+)/,
        );
        if (innerFuel?.[1]) {
          fuel = unquoteScalar(innerFuel[1]);
          break;
        }
      }
      const candidate = extractInlineOrScalar(rawFuel);
      if (candidate) {
        fuel = candidate;
        break;
      }
    }
    const fuelsMatch = line.match(/^\s*fuels:[ \t]*(.*)$/);
    if (fuelsMatch) {
      const inline = extractInlineOrScalar(fuelsMatch[1] ?? "");
      if (inline) {
        fuel = inline;
        break;
      }
      for (let j = i + 1; j < lines.length; j++) {
        const nextLine = lines[j] ?? "";
        const item = nextLine.match(/^\s+-\s+(.+)$/);
        if (item?.[1]) {
          fuel = extractInlineOrScalar(item[1]);
          break;
        }
        if (nextLine.trim() && !/^\s*#/.test(nextLine)) break;
      }
      if (fuel) break;
    }
  }

  if (!fuel && lines.some((line) => /^\s+kind:\s*elements\b/.test(line))) {
    fuel = "electric";
  } else if (!fuel && lines.some((line) => /^\s+kind:\s*oil-drip\b/.test(line))) {
    fuel = "oil";
  }

  return { name, cone, fuel };
}

/** Update or insert the top-level `name:` field while preserving comments and formatting. */
export function setDesignName(source: string, name: string): string {
  const { lines, eol, trailingNewline } = splitLines(source);
  const formatted = `name: ${formatYamlScalar(name)}`;
  const idx = lines.findIndex((line) => /^name:[ \t]*/.test(line));
  if (idx >= 0) {
    lines[idx] = formatted;
    return joinLines(lines, eol, trailingNewline);
  }
  const schemaIdx = lines.findIndex((line) => /^schema:[ \t]*/.test(line));
  if (schemaIdx >= 0) {
    lines.splice(schemaIdx + 1, 0, formatted);
    return joinLines(lines, eol, trailingNewline);
  }
  let insertAt = 0;
  while (insertAt < lines.length) {
    const line = lines[insertAt] ?? "";
    if (line.trim() !== "" && !/^\s*#/.test(line)) break;
    insertAt++;
  }
  lines.splice(insertAt, 0, formatted);
  return joinLines(lines, eol, trailingNewline);
}

/** Update or insert the firing target cone in `firing:` while preserving comments and structure. */
export function setTargetCone(source: string, cone: string): string {
  const { lines, eol, trailingNewline } = splitLines(source);
  const clean = normalizeCone(cone);
  const targetVal = clean ? `cone ${clean}` : "''";
  const firing = findTopLevelSection(lines, "firing");

  if (firing) {
    for (let i = firing.start + 1; i < firing.end; i++) {
      const line = lines[i] ?? "";
      const targetMatch = line.match(/^(\s+)target:[ \t]*(.*)$/);
      if (targetMatch?.[1] && !(targetMatch[2] ?? "").trim().startsWith("#")) {
        lines[i] = `${targetMatch[1]}target: ${targetVal}`;
        return joinLines(lines, eol, trailingNewline);
      }
      const coneMatch = line.match(/^(\s+)cone:[ \t]*(.*)$/);
      if (coneMatch?.[1]) {
        const rest = (coneMatch[2] ?? "").trim();
        if (rest.startsWith("{") && /\bvalue:/.test(rest)) {
          lines[i] = line.replace(
            /(\bvalue:\s*)('(?:[^']|'')*'|"(?:\\.|[^"])*"|[^,}\n]+)/,
            `$1${formatYamlScalar(clean)}`,
          );
        } else {
          lines[i] = `${coneMatch[1]}cone: ${formatYamlScalar(clean)}`;
        }
        return joinLines(lines, eol, trailingNewline);
      }
      if (/\{[^}]*\bcone:\s*/.test(line)) {
        lines[i] = line.replace(
          /(\bcone:\s*)('(?:[^']|'')*'|"(?:\\.|[^"])*"|[^,}\s]+)/,
          `$1${formatYamlScalar(clean)}`,
        );
        return joinLines(lines, eol, trailingNewline);
      }
    }
    lines.splice(firing.start + 1, 0, `  target: ${targetVal}`);
    return joinLines(lines, eol, trailingNewline);
  }

  const next = [...lines];
  const last = next[next.length - 1];
  if (last !== undefined && last.trim() !== "") {
    next.push("");
  }
  next.push("firing:", `  target: ${targetVal}`);
  return joinLines(next, eol, true);
}

/** Append a YAML snippet cleanly to the end of `source`. */
export function appendSnippet(source: string, snippet: string): string {
  const cleanSnippet = snippet.replace(/\r?\n$/, "");
  if (!cleanSnippet.trim()) return source;
  const eol = source.includes("\r\n") ? "\r\n" : "\n";
  const trimmedEnd = source.replace(/[\r\n]+$/, "");
  if (!trimmedEnd) return `${cleanSnippet}${eol}`;
  return `${trimmedEnd}${eol}${cleanSnippet}${eol}`;
}

const LENGTH_KEYS = new Set([
  "width",
  "length",
  "depth",
  "height",
  "diameter",
  "rise",
  "span",
  "sill",
  "thickness",
  "cover_thickness",
  "z_floor",
  "z_top",
  "z_crown",
  "z_from",
  "z_to",
]);

const THICKNESS_KEYS = new Set(["thickness", "cover_thickness"]);

const UNIT_TO_METERS: Record<string, number> = {
  m: 1,
  cm: 0.01,
  mm: 0.001,
  in: 0.0254,
  inch: 0.0254,
  inches: 0.0254,
  ft: 0.3048,
  foot: 0.3048,
  feet: 0.3048,
};

function formatConvertedLength(meters: number, unit: "m" | "in" | "ft"): string {
  if (unit === "in") {
    return `${Number((meters / 0.0254).toFixed(2))} in`;
  }
  if (unit === "ft") {
    return `${Number((meters / 0.3048).toFixed(3))} ft`;
  }
  return `${Number(meters.toFixed(4))} m`;
}

function replaceQuantityUnit(raw: string, outUnit: "m" | "in" | "ft"): string {
  return raw.replace(
    /\b(-?\d+(?:\.\d+)?)\s*(mm|cm|m|inches|inch|in|feet|foot|ft)\b/gi,
    (full, numStr: string, unitStr: string) => {
      const factor = UNIT_TO_METERS[unitStr.toLowerCase()];
      const val = Number(numStr);
      if (factor === undefined || !Number.isFinite(val)) return full;
      return formatConvertedLength(val * factor, outUnit);
    },
  );
}

/**
 * Convert length quantities on known geometry dimension keys in design2 YAML to `targetUnit`,
 * preserving comments, indentation, and line endings. Keeps wall/roof thickness keys in inches
 * when `targetUnit === "ft"`.
 */
export function convertYamlLengths(source: string, targetUnit: "m" | "in" | "ft"): string {
  const { lines, eol, trailingNewline } = splitLines(source);
  const keyList = [...LENGTH_KEYS].join("|");
  const entryRe = new RegExp(`\\b(${keyList})(:[ \\t]*)([^#\\n]*)`, "g");

  const next = lines.map((line) => {
    if (/^\s*#/.test(line)) return line;
    const commentIdx = line.search(/\s+#/);
    const code = commentIdx >= 0 ? line.slice(0, commentIdx) : line;
    const comment = commentIdx >= 0 ? line.slice(commentIdx) : "";
    const updated = code.replace(entryRe, (full, key: string, sep: string, rest: string) => {
      const outUnit: "m" | "in" | "ft" =
        targetUnit === "ft" && THICKNESS_KEYS.has(key) ? "in" : targetUnit;
      const trimmed = rest.trim();
      if (!trimmed) return full;
      if (trimmed.startsWith("{")) {
        const valUpdated = rest.replace(
          /(\bvalue:\s*)([^,}\n]+)/,
          (_m, prefix: string, expr: string) => `${prefix}${replaceQuantityUnit(expr, outUnit)}`,
        );
        return `${key}${sep}${valUpdated}`;
      }
      return `${key}${sep}${replaceQuantityUnit(rest, outUnit)}`;
    });
    return `${updated}${comment}`;
  });
  return joinLines(next, eol, trailingNewline);
}
