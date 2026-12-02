// USD unit-price estimation, localStorage persistence, and CSV export for v2 BOM items.
import type { V2BomResponse } from "./api";

export const PRICE_STORAGE_KEY = 'kilndesigner.prices';

export type V2BomItem = V2BomResponse["items"][number];

export interface PricedBomInput {
  material_id?: string | null;
  category: string;
  name: string;
  quantity: number;
  unit: string;
}

export interface PricedBomLine {
  key: string;
  category: string;
  name: string;
  material_id: string | null;
  quantity: number;
  unit: string;
  unitPrice: number;
  lineTotal: number;
  isOverridden: boolean;
}

export interface BomCostEstimate {
  lines: PricedBomLine[];
  totalUsd: number;
  byCategory: Record<string, number>;
}

interface PriceRule {
  keywords: readonly string[];
  byUnit: Record<string, number>;
  fallback: number;
}

const PRICE_RULES: readonly PriceRule[] = [
  {
    keywords: ["insulating_firebrick", "softbrick", "soft brick", "ifb", "jm23", "jm26", "jm28", "jm30", "k23", "k25", "k26"],
    byUnit: { brick: 5.5, ea: 5.5, pc: 5.5, m3: 3000, m2: 180, kg: 4 },
    fallback: 5.5,
  },
  {
    keywords: ["building_brick", "building brick", "red brick", "common clay"],
    byUnit: { brick: 1.25, ea: 1.25, pc: 1.25, m3: 900, m2: 60, kg: 0.65 },
    fallback: 1.25,
  },
  {
    keywords: ["dense_firebrick", "firebrick", "hard brick", "hardbrick", "stone", "brick"],
    byUnit: { brick: 4.5, ea: 4.5, pc: 4.5, m3: 2400, m2: 150, kg: 1.8 },
    fallback: 4.5,
  },
  {
    keywords: ["fibre_board", "fiber_board", "ceramic board", "fiber board", "fibre board", "calcium-silicate", "promasil", "backup_insulation", "board"],
    byUnit: { sheet: 45, board: 45, ea: 45, pc: 45, m2: 75, m3: 1500, kg: 12 },
    fallback: 45,
  },
  {
    keywords: ["fibre_blanket", "fiber_blanket", "kaowool", "cerachem", "ceramic fiber", "ceramic fibre", "blanket", "fibre", "fiber"],
    byUnit: { roll: 115, ea: 115, m2: 26, m3: 1050, kg: 9.5 },
    fallback: 115,
  },
  {
    keywords: ["mortar", "sairset", "air-set"],
    byUnit: { bag: 45, bucket: 45, pail: 45, ea: 45, kg: 2.5, lb: 1.25, m3: 3500 },
    fallback: 45,
  },
  {
    keywords: ["castable", "kast-o-lite", "kaolite", "mizzou", "ciment", "secar", "lumnite", "cement", "clay", "earth"],
    byUnit: { bag: 65, "25kg": 65, ea: 65, kg: 2.6, lb: 1.2, m3: 3200, m2: 220 },
    fallback: 65,
  },
  {
    keywords: ["tie-rod", "tie rod", "threaded rod", "spring"],
    byUnit: { ea: 22, pc: 22, m: 12, ft: 4, kg: 4.5 },
    fallback: 22,
  },
  {
    keywords: ["band", "strap", "strapping"],
    byUnit: { ea: 28, roll: 65, m: 8.5, ft: 2.75, kg: 4 },
    fallback: 28,
  },
  {
    keywords: ["steel", "channel", "angle", "frame", "lintel", "plate", "hinge", "hardware", "fastener", "bolt", "nut", "washer"],
    byUnit: { ea: 42, pc: 42, set: 18, m: 24, ft: 7.5, kg: 3.5 },
    fallback: 32,
  },
  {
    keywords: ["controller", "pid"],
    byUnit: { ea: 165, pc: 165 },
    fallback: 165,
  },
  {
    keywords: ["thermocouple", "type-k", "type-s", "type k", "type s"],
    byUnit: { ea: 48, pc: 48 },
    fallback: 48,
  },
  {
    keywords: ["relay", "ssr", "contactor"],
    byUnit: { ea: 35, pc: 35 },
    fallback: 35,
  },
  {
    keywords: ["element", "kanthal", "nikrothal", "nichrome", "coil", "heating"],
    byUnit: { ea: 48, coil: 48, element: 48, m: 9, ft: 3, kg: 95 },
    fallback: 48,
  },
  {
    keywords: ["blower", "fan"],
    byUnit: { ea: 185, pc: 185 },
    fallback: 185,
  },
  {
    keywords: ["burner", "venturi", "forced-air", "forced air"],
    byUnit: { ea: 145, pc: 145 },
    fallback: 145,
  },
  {
    keywords: ["regulator", "manometer", "gauge"],
    byUnit: { ea: 65, pc: 65 },
    fallback: 65,
  },
  {
    keywords: ["valve", "solenoid", "damper", "hose", "pipe", "piping"],
    byUnit: { ea: 45, pc: 45, m: 14, ft: 4.5 },
    fallback: 45,
  },
];

const GENERAL_UNIT_DEFAULTS: Record<string, number> = {
  brick: 4.5,
  roll: 115,
  bag: 65,
  sheet: 45,
  board: 45,
  kg: 3,
  lb: 1.5,
  m3: 1500,
  m2: 85,
  m: 15,
  ft: 5,
};

function roundUsd(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

function normalizeSegment(raw: string, fallback: string): string {
  const cleaned = raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return cleaned || fallback;
}

function normalizeUnit(unit: string): string {
  const u = unit.trim().toLowerCase();
  if (u === "bricks") return "brick";
  if (u === "rolls") return "roll";
  if (u === "bags") return "bag";
  if (u === "sheets") return "sheet";
  if (u === "boards") return "board";
  if (u === "pcs" || u === "each") return "ea";
  if (u === "m³") return "m3";
  if (u === "m²") return "m2";
  return u;
}

function isV2BomItem(item: PricedBomInput | V2BomItem): item is V2BomItem {
  return !("category" in item && "name" in item && "quantity" in item && "unit" in item);
}

function toPricedInput(item: PricedBomInput | V2BomItem): PricedBomInput {
  if (!isV2BomItem(item)) {
    return item;
  }
  const category = item.material_kind?.trim() || item.role?.trim() || "refractory";
  const name = item.part ? `${item.part} (${item.material})` : item.material;
  let quantity = item.area_m2;
  let unit = "m2";
  if (item.bricks_with_waste > 0) {
    quantity = item.bricks_with_waste;
    unit = "brick";
  } else if (item.fibre_rolls != null && item.fibre_rolls > 0) {
    quantity = item.fibre_rolls;
    unit = "roll";
  } else if (item.mass_kg != null && item.mass_kg > 0) {
    quantity = item.mass_kg;
    unit = "kg";
  } else if (item.volume_m3 > 0) {
    quantity = item.volume_m3;
    unit = "m3";
  }
  return {
    material_id: item.material,
    category,
    name,
    quantity,
    unit,
  };
}

function safeDefaultStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    // Accessing localStorage can throw in restricted browser/SSR contexts.
    return null;
  }
}

function sanitizePricesMap(raw: Record<string, unknown>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [key, value] of Object.entries(raw)) {
    const trimmedKey = key.trim();
    if (trimmedKey && typeof value === "number" && Number.isFinite(value) && value >= 0) {
      out[trimmedKey] = value;
    }
  }
  return out;
}

/** Deterministic price lookup key: non-empty `material_id` if present, else normalized `category:name`. */
export function priceKeyForItem(item: {
  material_id?: string | null;
  category: string;
  name: string;
}): string {
  const materialId = item.material_id?.trim();
  if (materialId) {
    return materialId;
  }
  return `${normalizeSegment(item.category, "item")}:${normalizeSegment(item.name, "unnamed")}`;
}

/** Realistic conservative default USD unit price based on material/hardware description and unit. */
export function defaultUnitPrice(item: {
  material_id?: string | null;
  category: string;
  name: string;
  unit: string;
}): number {
  const haystack = `${item.material_id ?? ""} ${item.category} ${item.name}`.toLowerCase();
  const unit = normalizeUnit(item.unit);

  for (const rule of PRICE_RULES) {
    if (rule.keywords.some((kw) => haystack.includes(kw))) {
      return rule.byUnit[unit] ?? rule.fallback;
    }
  }
  return GENERAL_UNIT_DEFAULTS[unit] ?? 25;
}

/** Load saved USD unit-price overrides from localStorage (or custom Storage), ignoring corrupt/unsafe data. */
export function loadSavedPrices(storage?: Pick<Storage, "getItem"> | null): Record<string, number> {
  const target = storage === undefined ? safeDefaultStorage() : storage;
  if (!target) {
    return {};
  }
  try {
    const raw = target.getItem(PRICE_STORAGE_KEY);
    if (!raw) {
      return {};
    }
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      return {};
    }
    return sanitizePricesMap(parsed as Record<string, unknown>);
  } catch {
    return {};
  }
}

/** Persist sanitized non-negative finite USD price overrides to localStorage (or custom Storage). */
export function savePrices(
  prices: Record<string, number>,
  storage?: Pick<Storage, "setItem"> | null,
): void {
  const target = storage === undefined ? safeDefaultStorage() : storage;
  if (!target) {
    return;
  }
  try {
    const sanitized = sanitizePricesMap(prices);
    target.setItem(PRICE_STORAGE_KEY, JSON.stringify(sanitized));
  } catch {
    // Ignore storage quota or security errors.
  }
}

/** Estimate line-item, per-category, and total USD costs for a list of BOM items. */
export function estimateBomCosts(
  items: ReadonlyArray<PricedBomInput | V2BomItem>,
  overrides: Record<string, number> = {},
): BomCostEstimate {
  const lines: PricedBomLine[] = [];
  const byCategory: Record<string, number> = {};
  let totalUsd = 0;

  for (const rawItem of items) {
    const item = toPricedInput(rawItem);
    const key = priceKeyForItem(item);
    const override = Object.prototype.hasOwnProperty.call(overrides, key) ? overrides[key] : undefined;
    const isOverridden = typeof override === "number" && Number.isFinite(override) && override >= 0;
    const unitPrice = isOverridden ? override : defaultUnitPrice(item);
    const quantity = Number.isFinite(item.quantity) && item.quantity > 0 ? item.quantity : 0;
    const lineTotal = roundUsd(quantity * unitPrice);
    const category = item.category.trim() || "Other";

    lines.push({
      key,
      category,
      name: item.name,
      material_id: item.material_id?.trim() || null,
      quantity,
      unit: item.unit,
      unitPrice,
      lineTotal,
      isOverridden,
    });

    byCategory[category] = roundUsd((byCategory[category] ?? 0) + lineTotal);
    totalUsd = roundUsd(totalUsd + lineTotal);
  }

  return {
    lines,
    totalUsd,
    byCategory,
  };
}

function csvCell(value: string | number): string {
  if (typeof value === "number") {
    return String(value);
  }
  let text = value;
  if (/^[=+\-@\t\r]/.test(text)) {
    text = `'${text}`;
  }
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** Build an RFC-4180 and formula-safe CSV export of priced BOM lines and total USD cost. */
export function buildPricedBomCsv(
  items: ReadonlyArray<PricedBomInput | V2BomItem>,
  overrides?: Record<string, number>,
  title?: string,
): string {
  const estimate = estimateBomCosts(items, overrides);
  const rows: (string | number)[][] = [];
  const trimmedTitle = title?.trim();
  if (trimmedTitle) {
    rows.push(["Design", trimmedTitle]);
  }
  rows.push([
    "Category",
    "Item",
    "Material ID",
    "Quantity",
    "Unit",
    "Unit Price (USD)",
    "Line Total (USD)",
  ]);

  for (const line of estimate.lines) {
    rows.push([
      line.category,
      line.name,
      line.material_id ?? "",
      line.quantity,
      line.unit,
      line.unitPrice.toFixed(2),
      line.lineTotal.toFixed(2),
    ]);
  }

  rows.push(["Total", "", "", "", "", "", estimate.totalUsd.toFixed(2)]);
  return rows.map((row) => row.map(csvCell).join(",")).join("\n");
}
