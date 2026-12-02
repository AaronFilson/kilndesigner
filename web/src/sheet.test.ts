import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import {
  ARITY,
  CONSTANTS,
  ExpressionError,
  compareOp,
  evaluate,
  evaluateCheckSheet,
  evaluateExpression,
  names,
  number,
  parse,
  solveCheck,
  toDisplayValue,
  toSiValue,
  type SheetData,
} from "./sheet";

interface ExpressionsCorpus {
  expressions: Array<{ expr: string; env?: Record<string, number>; value: number | string }>;
  errors: Array<{ expr: string; env?: Record<string, number> }>;
  numbers: Array<{ x: number | string; text: string }>;
  checks: Array<
    SheetData & {
      status: "pass" | "warning" | "error";
      solve: string | null;
      requirements: Array<{
        left: string;
        op: "<=" | "<" | ">=" | ">";
        right: string;
        level: "warning" | "error";
        holds: boolean;
        margin: string;
      }>;
    }
  >;
}

const CORPUS_PATH = resolve(__dirname, "../../core/tests/expressions.json");
const corpus = JSON.parse(readFileSync(CORPUS_PATH, "utf-8")) as ExpressionsCorpus;

function toFloat(v: number | string): number {
  if (v === "NaN") return Number.NaN;
  if (v === "Infinity") return Number.POSITIVE_INFINITY;
  if (v === "-Infinity") return Number.NEGATIVE_INFINITY;
  return Number(v);
}

describe("sheet formula evaluator against core/tests/expressions.json", () => {
  it("evaluates every shared expression case identically", () => {
    expect(corpus.expressions.length).toBeGreaterThan(20);
    for (const c of corpus.expressions) {
      const got = evaluateExpression(c.expr, c.env ?? {});
      const want = toFloat(c.value);
      if (Number.isNaN(want)) {
        expect(Number.isNaN(got), c.expr).toBe(true);
      } else if (!Number.isFinite(want)) {
        expect(got, c.expr).toBe(want);
      } else {
        expect(got, c.expr).toBeCloseTo(want, 12);
      }
    }
  });

  it("rejects every shared error expression with ExpressionError", () => {
    expect(corpus.errors.length).toBeGreaterThan(5);
    for (const c of corpus.errors) {
      expect(() => evaluateExpression(c.expr, c.env ?? {}), c.expr).toThrow(ExpressionError);
    }
  });

  it("formats every shared number case identically", () => {
    expect(corpus.numbers.length).toBeGreaterThan(10);
    for (const c of corpus.numbers) {
      expect(number(toFloat(c.x)), String(c.x)).toBe(c.text);
    }
  });

  it("evaluates every shared golden check sheet identically", () => {
    expect(corpus.checks.length).toBeGreaterThan(5);
    for (const chk of corpus.checks) {
      const res = evaluateCheckSheet(chk);
      expect(res.status, chk.id).toBe(chk.status);
      expect(res.solve, chk.id).toBe(chk.solve);
      expect(res.requirements.length, chk.id).toBe(chk.requirements.length);
      chk.requirements.forEach((wantReq, idx) => {
        const gotReq = res.requirements[idx]!;
        expect(gotReq.holds, `${chk.id}[${idx}]`).toBe(wantReq.holds);
        expect(gotReq.margin, `${chk.id}[${idx}]`).toBe(wantReq.margin);
      });
    }
  });
});

describe("sheet parser, evaluator, and interactive check overrides", () => {
  it("handles precedence, associativity, constants, arity, and names()", () => {
    expect(ARITY.atan2).toBe(2);
    expect(CONSTANTS.pi).toBeCloseTo(Math.PI, 15);
    expect(CONSTANTS["π"]).toBeCloseTo(Math.PI, 15);

    // Memoized parse returns cached AST
    const ast1 = parse("pi/4*d^2 + sqrt(abs(-x)) - atan2(y, z)");
    const ast2 = parse("pi/4*d^2 + sqrt(abs(-x)) - atan2(y, z)");
    expect(ast1).toBe(ast2);
    expect([...names(ast1)].sort()).toEqual(["d", "x", "y", "z"]);

    // Unary minus vs power precedence
    expect(evaluateExpression("-x^2", { x: 4 })).toBe(-16);
    expect(evaluateExpression("(-x)^2", { x: 4 })).toBe(16);
    expect(evaluateExpression("-2^-2")).toBe(-0.25);

    // Unexpected EOF / extra token / mismatched paren / wrong arg count
    expect(() => parse("")).toThrow(ExpressionError);
    expect(() => parse("1 + (2")).toThrow(ExpressionError);
    expect(() => parse("(1 2)")).toThrow(ExpressionError);
    expect(() => parse("atan2(1, 2, 3)")).toThrow(ExpressionError);
    expect(() => parse("sqrt(1, 2)")).toThrow(ExpressionError);
    expect(() => evaluate(parse("missing_var"), {})).toThrow(ExpressionError);
  });

  it("formats boundary numbers, infinities, negative scientific, and ulp adjustments", () => {
    expect(number(0)).toBe("0");
    expect(number(-0)).toBe("0");
    expect(number(Number.NaN)).toBe("—");
    expect(number(Number.POSITIVE_INFINITY)).toBe("∞");
    expect(number(Number.NEGATIVE_INFINITY)).toBe("−∞");
    expect(number(-9999999)).toBe("−1 × 10⁷");
    expect(number(999.9999999999999)).toBe("1,000");
    expect(number(1e-10)).toBe("1 × 10⁻¹⁰");
    expect(number(0.00099999)).toBe("1 × 10⁻³");
    expect(number(1000)).toBe("1,000");
    // Exercise floor(log10) ulp guard on powers of ten
    expect(number(1e-3)).toBe("0.001");
    expect(number(10 - 1e-15)).toBe("10");
    expect(number(1e-11)).toBe("1 × 10⁻¹¹");
  });

  it("supports interactive cell overrides, warnings, errors, and unit conversions", () => {
    const rodSheet: SheetData = {
      id: "interactive.rod",
      title: "Tie rod stress",
      cells: [
        { symbol: "", meaning: "material", text: "A36 steel" },
        { symbol: "P", meaning: "load", value: 1000, unit: "N", label: "N", scale: 1, offset: 0 },
        { symbol: "d", meaning: "diameter", value: 0.01, unit: "m", label: "mm", scale: 1000, offset: 0 },
        {
          symbol: "A",
          meaning: "area",
          expr: "pi/4*d^2",
          formula: "π/4·d²",
          unit: "m**2",
          label: "mm²",
          scale: 1e6,
          offset: 0,
        },
        { symbol: "σ", meaning: "stress", expr: "P/A", unit: "Pa", label: "MPa", scale: 1e-6, offset: 0 },
        { symbol: "σ_warn", meaning: "warning", value: 15e6, unit: "Pa", label: "MPa", scale: 1e-6, offset: 0 },
        { symbol: "σ_err", meaning: "limit", value: 25e6, unit: "Pa", label: "MPa", scale: 1e-6, offset: 0 },
      ],
      requirements: [
        { left: "σ", op: "<=", right: "σ_warn", level: "warning" },
        { left: "σ", op: "<=", right: "σ_err", level: "error" },
      ],
      lever: { symbol: "d", lo: 0.005, hi: 0.03 },
    };

    const base = evaluateCheckSheet(rodSheet);
    expect(base.status).toBe("pass");
    expect(base.cells[0]?.text).toBe("A36 steel");
    expect(base.cells[0]?.siValue).toBeNull();
    expect(base.cells[2]?.text).toBe("10 mm");

    // Override P to trigger warning but not error
    const warnRes = evaluateCheckSheet(rodSheet, { P: 1500 });
    expect(warnRes.status).toBe("warning");
    expect(warnRes.requirements[0]?.holds).toBe(false);
    expect(warnRes.requirements[1]?.holds).toBe(true);

    // Override P higher to trigger error
    const errRes = evaluateCheckSheet(rodSheet, { P: 2500 });
    expect(errRes.status).toBe("error");
    expect(errRes.requirements[1]?.holds).toBe(false);
    expect(errRes.solve).toContain("Passes when d ≥");

    // Override d via display conversion helpers
    const dCell = rodSheet.cells[2]!;
    const siFromDisplay = toSiValue(dCell, 20);
    expect(siFromDisplay).toBeCloseTo(0.02, 12);
    expect(toDisplayValue(dCell, siFromDisplay)).toBeCloseTo(20, 12);
    const fixedRes = evaluateCheckSheet(rodSheet, { P: 2500, d: siFromDisplay });
    expect(fixedRes.status).toBe("pass");
  });

  it("handles comparisons, step levers, missing cells, and rule checks cleanly", () => {
    expect(compareOp("<", 1, 2)).toBe(true);
    expect(compareOp("<", 2, 2)).toBe(false);
    expect(compareOp(">", 3, 2)).toBe(true);
    expect(compareOp(">", 2, 2)).toBe(false);
    expect(compareOp("<=", 0.1 + 0.2, 0.3)).toBe(true);
    expect(compareOp(">=", 0.3, 0.1 + 0.2)).toBe(true);
    expect(compareOp("<=", Number.POSITIVE_INFINITY, 1)).toBe(false);

    // Negative / zero / non-ratio margin formatting and offset temperatures
    const tempSheet: SheetData = {
      id: "temp.diff",
      title: "Temp check",
      cells: [
        { symbol: "T", meaning: "hot", value: 300, label: "°C", scale: 1, offset: -273.15 },
        { symbol: "T_min", meaning: "min", value: 310, label: "°C", scale: 1, offset: -273.15 },
      ],
      requirements: [{ left: "T", op: ">=", right: "T_min", level: "warning" }],
      lever: { symbol: "T", lo: 273.15, hi: 400 },
    };
    const tempRes = evaluateCheckSheet(tempSheet);
    expect(tempRes.status).toBe("warning");
    expect(tempRes.requirements[0]?.margin).toContain("under");
    expect(tempRes.solve).toBe("Passes when T ≥ 36.85 °C");

    // Non-ratio fallback margin (opposite signs or zero denominator) and no-step pass-down lever
    const signSheet: SheetData = {
      id: "sign.check",
      title: "Sign check",
      cells: [
        { symbol: "a", meaning: "a", value: -5 },
        { symbol: "b", meaning: "b", value: 0 },
      ],
      requirements: [{ left: "a", op: ">", right: "b", level: "error" }],
      lever: { symbol: "a", lo: -10, hi: 10 },
    };
    const signRes = evaluateCheckSheet(signSheet);
    expect(signRes.requirements[0]?.margin).toBe("a = −5 against b = 0");
    expect(signRes.solve).toBe("Passes when a ≥ 0");

    // Step lever rounding down when passing while <=
    const stepDownSheet: SheetData = {
      id: "step.down",
      title: "Max count",
      cells: [
        { symbol: "n", meaning: "count", value: 2 },
        { symbol: "lim", meaning: "limit", value: 4.3 },
      ],
      requirements: [{ left: "n", op: "<=", right: "lim", level: "error" }],
      lever: { symbol: "n", lo: 1, hi: 10, step: 1 },
    };
    expect(solveCheck(stepDownSheet)).toBe("Passes while n ≤ 4");
    expect(solveCheck(stepDownSheet, { n: 2 })).toBe("Passes while n ≤ 4");

    // Error cases for bad requirements or levers
    expect(() =>
      evaluateCheckSheet({
        id: "bad.req1",
        title: "Bad left",
        cells: [{ symbol: "a", meaning: "a", value: 1 }],
        requirements: [{ left: "missing", op: "<=", right: "a", level: "error" }],
      }),
    ).toThrow(ExpressionError);

    expect(() =>
      evaluateCheckSheet({
        id: "bad.req2",
        title: "Bad right",
        cells: [{ symbol: "a", meaning: "a", value: 1 }],
        requirements: [{ left: "a", op: "<=", right: "missing", level: "error" }],
      }),
    ).toThrow(ExpressionError);

    expect(() =>
      solveCheck({
        id: "bad.lever",
        title: "Bad lever",
        cells: [{ symbol: "a", meaning: "a", value: 1 }],
        requirements: [],
        lever: { symbol: "nope", lo: 0, hi: 2 },
      }),
    ).toThrow(ExpressionError);

    // Rule-only check without rule_level specified falls back to error
    const ruleFail = evaluateCheckSheet({
      id: "rule.only",
      title: "Rule only",
      cells: [{ symbol: "x", meaning: "x" }],
      requirements: [],
      rule: "Must hold",
      rule_holds: false,
    });
    expect(ruleFail.status).toBe("error");
    expect(ruleFail.solve).toBeNull();

    // Temperature cell without label & lever starting at one endpoint (end === x0)
    const edgeTemp = evaluateCheckSheet({
      id: "temp.nolabel",
      title: "Offset no label",
      cells: [
        { symbol: "T", meaning: "hot", value: 10, offset: 5 },
        { symbol: "T_lim", meaning: "lim", value: 20, offset: 5 },
      ],
      requirements: [{ left: "T", op: ">=", right: "T_lim", level: "error" }],
      lever: { symbol: "T", lo: 10, hi: 30 },
    });
    expect(edgeTemp.requirements[0]?.margin).toBe("T = 15, 10 under T_lim = 25");
    expect(edgeTemp.solve).toBe("Passes when T ≥ 25");

    // Lever where hi equals x0 (exercises end === x0 on upper bound) and never passes
    const neverPass = evaluateCheckSheet({
      id: "never.pass",
      title: "Never passes",
      cells: [
        { symbol: "x", meaning: "x", value: 5 },
        { symbol: "lim", meaning: "lim", value: 10 },
      ],
      requirements: [{ left: "x", op: ">=", right: "lim", level: "error" }],
      lever: { symbol: "x", lo: 0, hi: 5 },
    });
    expect(neverPass.solve).toBe("Doesn't pass for any x from 0 to 5");

    // Lever with two passing boundaries (exercises nearest-boundary selection)
    const twoBounds = evaluateCheckSheet({
      id: "two.bounds",
      title: "Window",
      cells: [
        { symbol: "x", meaning: "x", value: 6 },
        { symbol: "d", meaning: "dist", expr: "abs(x - 5)" },
        { symbol: "max_d", meaning: "max", value: 2 },
      ],
      requirements: [{ left: "d", op: "<=", right: "max_d", level: "error" }],
      lever: { symbol: "x", lo: 0, hi: 10 },
    });
    expect(twoBounds.solve).toBe("Passes while x ≤ 7");
  });
});
