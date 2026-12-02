import { afterEach, describe, expect, it, vi } from "vitest";

import {
  buildPricedBomCsv,
  defaultUnitPrice,
  estimateBomCosts,
  loadSavedPrices,
  PRICE_STORAGE_KEY,
  priceKeyForItem,
  savePrices,
  type V2BomItem,
} from "./pricing";

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("priceKeyForItem", () => {
  it("prefers non-empty trimmed material_id", () => {
    expect(
      priceKeyForItem({ material_id: "  ifb-k23  ", category: "Masonry", name: "K-23 Brick" }),
    ).toBe("ifb-k23");
  });

  it("falls back to normalized category:name when material_id is absent or blank", () => {
    expect(
      priceKeyForItem({ material_id: null, category: "Steel Frame", name: '2" Angle Iron' }),
    ).toBe("steel-frame:2-angle-iron");
    expect(
      priceKeyForItem({ material_id: "   ", category: "Burners", name: "Venturi Burner (1-in)" }),
    ).toBe("burners:venturi-burner-1-in");
    expect(priceKeyForItem({ category: "---", name: "!!!" })).toBe("item:unnamed");
  });
});

describe("defaultUnitPrice", () => {
  it("returns conservative USD defaults across kiln materials and hardware categories", () => {
    expect(
      defaultUnitPrice({ material_id: "ifb-jm23", category: "masonry", name: "JM 23 Softbrick", unit: "bricks" }),
    ).toBe(5.5);
    expect(
      defaultUnitPrice({ category: "masonry", name: "K23 Softbrick", unit: "crate" }),
    ).toBe(5.5);
    expect(
      defaultUnitPrice({ material_id: "building-brick-common", category: "masonry", name: "Red brick", unit: "brick" }),
    ).toBe(1.25);
    expect(
      defaultUnitPrice({ material_id: "hard-firebrick-kx99", category: "masonry", name: "KX-99 Firebrick", unit: "m³" }),
    ).toBe(2400);
    expect(
      defaultUnitPrice({ material_id: "kaowool-blanket-8pcf", category: "insulation", name: "Ceramic Fiber Blanket", unit: "rolls" }),
    ).toBe(115);
    expect(
      defaultUnitPrice({ material_id: "calcium-silicate-promasil-1100", category: "insulation", name: "Ceramic Fiber Board", unit: "sheets" }),
    ).toBe(45);
    expect(
      defaultUnitPrice({ category: "insulation", name: "Backup Board", unit: "boards" }),
    ).toBe(45);
    expect(
      defaultUnitPrice({ category: "mortar", name: "High-temp refractory mortar", unit: "kg" }),
    ).toBe(2.5);
    expect(
      defaultUnitPrice({ material_id: "kast-o-lite-26-li-plus", category: "castable", name: "Insulating Castable", unit: "bags" }),
    ).toBe(65);
    expect(
      defaultUnitPrice({ category: "steel", name: "C-Channel Upright", unit: "m" }),
    ).toBe(24);
    expect(
      defaultUnitPrice({ category: "steel", name: "Steel Banding Strap", unit: "ft" }),
    ).toBe(2.75);
    expect(
      defaultUnitPrice({ category: "hardware", name: "Tie-Rod & Spring Assembly", unit: "pcs" }),
    ).toBe(22);
    expect(
      defaultUnitPrice({ material_id: "kanthal-a1", category: "electric", name: "Kanthal A-1 Element Coil", unit: "each" }),
    ).toBe(48);
    expect(
      defaultUnitPrice({ category: "controls", name: "PID Ramp/Hold Controller", unit: "ea" }),
    ).toBe(165);
    expect(
      defaultUnitPrice({ category: "controls", name: "Type-K Thermocouple", unit: "ea" }),
    ).toBe(48);
    expect(
      defaultUnitPrice({ category: "controls", name: "SSR Relay", unit: "ea" }),
    ).toBe(35);
    expect(
      defaultUnitPrice({ category: "combustion", name: "Venturi Gas Burner", unit: "ea" }),
    ).toBe(145);
    expect(
      defaultUnitPrice({ category: "combustion", name: "Combustion Blower", unit: "ea" }),
    ).toBe(185);
    expect(
      defaultUnitPrice({ category: "combustion", name: "Gas Pressure Regulator", unit: "ea" }),
    ).toBe(65);
    expect(
      defaultUnitPrice({ category: "combustion", name: "Manual Shutoff Valve", unit: "ea" }),
    ).toBe(45);
  });

  it("handles general unit fallbacks and unknown units safely", () => {
    expect(defaultUnitPrice({ category: "misc", name: "Custom item", unit: "m²" })).toBe(85);
    expect(defaultUnitPrice({ category: "misc", name: "Custom item", unit: "kg" })).toBe(3);
    expect(defaultUnitPrice({ category: "misc", name: "Custom item", unit: "widget" })).toBe(25);
  });
});

describe("loadSavedPrices and savePrices", () => {
  it("round-trips sanitized non-negative finite prices via localStorage", () => {
    expect(PRICE_STORAGE_KEY).toBe("kilndesigner.prices");
    expect(loadSavedPrices()).toEqual({});

    savePrices({
      "ifb-k23": 6.25,
      freebie: 0,
      "  ": 12,
      negative: -3,
      nanVal: Number.NaN,
      infVal: Number.POSITIVE_INFINITY,
    });

    expect(loadSavedPrices()).toEqual({
      "ifb-k23": 6.25,
      freebie: 0,
    });
  });

  it("ignores missing storage, corrupt JSON, non-object payloads, and storage exceptions", () => {
    expect(loadSavedPrices(null)).toEqual({});
    expect(() => savePrices({ "ifb-k23": 5 }, null)).not.toThrow();

    localStorage.setItem(PRICE_STORAGE_KEY, "");
    expect(loadSavedPrices()).toEqual({});

    localStorage.setItem(PRICE_STORAGE_KEY, "{not-valid-json");
    expect(loadSavedPrices()).toEqual({});

    localStorage.setItem(PRICE_STORAGE_KEY, "null");
    expect(loadSavedPrices()).toEqual({});

    localStorage.setItem(PRICE_STORAGE_KEY, "[1, 2, 3]");
    expect(loadSavedPrices()).toEqual({});

    localStorage.setItem(
      PRICE_STORAGE_KEY,
      JSON.stringify({ valid: 4.5, badStr: "5", neg: -1, "": 2 }),
    );
    expect(loadSavedPrices()).toEqual({ valid: 4.5 });

    const throwingGet: Pick<Storage, "getItem"> = {
      getItem: () => {
        throw new Error("denied");
      },
    };
    expect(loadSavedPrices(throwingGet)).toEqual({});

    const throwingSet: Pick<Storage, "setItem"> = {
      setItem: () => {
        throw new Error("quota");
      },
    };
    expect(() => savePrices({ valid: 4.5 }, throwingSet)).not.toThrow();

    const originalDescriptor = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      value: undefined,
    });
    expect(loadSavedPrices()).toEqual({});
    expect(() => savePrices({ a: 1 })).not.toThrow();

    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      get() {
        throw new Error("SecurityError");
      },
    });
    try {
      expect(loadSavedPrices()).toEqual({});
      expect(() => savePrices({ a: 1 })).not.toThrow();
    } finally {
      if (originalDescriptor) {
        Object.defineProperty(globalThis, "localStorage", originalDescriptor);
      }
    }
  });
});

describe("estimateBomCosts", () => {
  it("computes line totals, overrides, category subtotals, and rounded USD totals", () => {
    const items = [
      { material_id: "ifb-k23", category: "Masonry", name: "K-23 IFB", quantity: 100, unit: "brick" },
      { material_id: "ifb-k26", category: "Masonry", name: "K-26 IFB", quantity: 10, unit: "brick" },
      { category: "Hardware", name: "Channel Steel", quantity: 4, unit: "m" },
      { category: "   ", name: "Invalid Negative Qty", quantity: -5, unit: "ea" },
    ];

    const estimate = estimateBomCosts(items, {
      "ifb-k23": 4.125,
      "ifb-k26": -2, // invalid negative override is ignored
    });

    expect(estimate.lines).toEqual([
      {
        key: "ifb-k23",
        category: "Masonry",
        name: "K-23 IFB",
        material_id: "ifb-k23",
        quantity: 100,
        unit: "brick",
        unitPrice: 4.125,
        lineTotal: 412.5,
        isOverridden: true,
      },
      {
        key: "ifb-k26",
        category: "Masonry",
        name: "K-26 IFB",
        material_id: "ifb-k26",
        quantity: 10,
        unit: "brick",
        unitPrice: 5.5,
        lineTotal: 55,
        isOverridden: false,
      },
      {
        key: "hardware:channel-steel",
        category: "Hardware",
        name: "Channel Steel",
        material_id: null,
        quantity: 4,
        unit: "m",
        unitPrice: 24,
        lineTotal: 96,
        isOverridden: false,
      },
      {
        key: "item:invalid-negative-qty",
        category: "Other",
        name: "Invalid Negative Qty",
        material_id: null,
        quantity: 0,
        unit: "ea",
        unitPrice: 25,
        lineTotal: 0,
        isOverridden: false,
      },
    ]);
    expect(estimate.byCategory).toEqual({
      Masonry: 467.5,
      Hardware: 96,
      Other: 0,
    });
    expect(estimate.totalUsd).toBe(563.5);
  });

  it("adapts raw V2BomItem shapes cleanly", () => {
    const rawItems: V2BomItem[] = [
      {
        part: "walls",
        role: "hot_face",
        material: "ifb-k23",
        material_kind: "insulating_firebrick",
        area_m2: 2,
        thickness_m: 0.114,
        volume_m3: 0.228,
        net_bricks: 100,
        bricks_with_waste: 110,
        courses: 12,
        fibre_rolls: null,
        mass_kg: 120,
      },
      {
        part: "backup",
        role: "insulation",
        material: "kaowool-blanket-8pcf",
        material_kind: "fibre_blanket",
        area_m2: 4,
        thickness_m: 0.05,
        volume_m3: 0.2,
        net_bricks: 0,
        bricks_with_waste: 0,
        courses: null,
        fibre_rolls: 2,
        mass_kg: 25,
      },
      {
        part: "floor",
        role: "slab",
        material: "kast-o-lite-26-li-plus",
        material_kind: "insulating_castable",
        area_m2: 1,
        thickness_m: 0.1,
        volume_m3: 0.1,
        net_bricks: 0,
        bricks_with_waste: 0,
        courses: null,
        fibre_rolls: null,
        mass_kg: 100,
      },
      {
        part: "lintel",
        role: null,
        material: "mizzou-castable-plus",
        material_kind: null,
        area_m2: 0.5,
        thickness_m: 0.1,
        volume_m3: 0.05,
        net_bricks: 0,
        bricks_with_waste: 0,
        courses: null,
        fibre_rolls: null,
        mass_kg: null,
      },
      {
        part: "",
        role: "lining",
        material: "calcium-silicate-promasil-1100",
        material_kind: null,
        area_m2: 3,
        thickness_m: 0.025,
        volume_m3: 0,
        net_bricks: 0,
        bricks_with_waste: 0,
        courses: null,
        fibre_rolls: null,
        mass_kg: null,
      },
    ];

    const estimate = estimateBomCosts(rawItems);
    expect(estimate.lines.map((l) => [l.unit, l.quantity, l.category, l.name])).toEqual([
      ["brick", 110, "insulating_firebrick", "walls (ifb-k23)"],
      ["roll", 2, "fibre_blanket", "backup (kaowool-blanket-8pcf)"],
      ["kg", 100, "insulating_castable", "floor (kast-o-lite-26-li-plus)"],
      ["m3", 0.05, "refractory", "lintel (mizzou-castable-plus)"],
      ["m2", 3, "lining", "calcium-silicate-promasil-1100"],
    ]);
    expect(estimate.totalUsd).toBe(110 * 5.5 + 2 * 115 + 100 * 2.6 + 0.05 * 3200 + 3 * 75);
  });
});

describe("buildPricedBomCsv", () => {
  it("exports header, quoted/escaped cells, formula-safe text, optional title, and Total row", () => {
    const items = [
      {
        material_id: "ifb-k23",
        category: "Masonry",
        name: 'Brick, "Hard"\nLine2',
        quantity: 10,
        unit: "brick",
      },
      {
        category: "Controls",
        name: "=CMD('calc')",
        quantity: 1,
        unit: "ea",
      },
    ];

    const csvNoTitle = buildPricedBomCsv(items, { "ifb-k23": 5 }, "   ");
    const linesNoTitle = csvNoTitle.split("\n");
    expect(linesNoTitle[0]).toBe(
      "Category,Item,Material ID,Quantity,Unit,Unit Price (USD),Line Total (USD)",
    );
    expect(csvNoTitle).toContain('"Brick, ""Hard""\nLine2"');
    expect(csvNoTitle).toContain("'=CMD('calc')");
    expect(linesNoTitle[linesNoTitle.length - 1]).toBe("Total,,,,,,75.00");

    const csvWithTitle = buildPricedBomCsv(items, { "ifb-k23": 5 }, "Olsen, Fast-Fire");
    const linesWithTitle = csvWithTitle.split("\n");
    expect(linesWithTitle[0]).toBe('Design,"Olsen, Fast-Fire"');
    expect(linesWithTitle[1]).toBe(
      "Category,Item,Material ID,Quantity,Unit,Unit Price (USD),Line Total (USD)",
    );
  });
});
