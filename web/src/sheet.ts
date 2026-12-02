// Formula parser, evaluator, number formatter, and check-sheet solver mirroring
// core/src/kilndesigner/sheet.py (ADR 0013). Zero external dependencies.

export type Level = "warning" | "error";
export type Status = "pass" | "warning" | "error";
export type CompareOp = "<=" | "<" | ">=" | ">";

/** Number of arguments each built-in function expects; -2 means two or more. */
export const ARITY: Readonly<Record<string, number>> = {
  sqrt: 1,
  exp: 1,
  ln: 1,
  log10: 1,
  abs: 1,
  sin: 1,
  cos: 1,
  tan: 1,
  asin: 1,
  acos: 1,
  atan: 1,
  atan2: 2,
  min: -2,
  max: -2,
};

/** Built-in mathematical constants available in every sheet formula. */
export const CONSTANTS: Readonly<Record<string, number>> = {
  pi: Math.PI,
  "π": Math.PI,
};

/** Number of grid steps walked from a lever's starting value before bisection. */
export const STEPS = 64;

/** Raised when a formula cannot be parsed, uses an unknown name/function, or has wrong arity. */
export class ExpressionError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ExpressionError";
  }
}

export type SheetNode =
  | { kind: "num"; value: number; text: string }
  | { kind: "name"; id: string }
  | { kind: "neg"; arg: SheetNode }
  | { kind: "bin"; op: "+" | "-" | "*" | "/" | "^"; left: SheetNode; right: SheetNode }
  | { kind: "call"; fn: string; args: readonly SheetNode[] };

export interface SheetCell {
  symbol: string;
  meaning: string;
  value?: number | null;
  text?: string | null;
  unit?: string;
  label?: string;
  scale?: number;
  offset?: number;
  expr?: string | null;
  formula?: string | null;
  source?: string | null;
}

export interface SheetRequirement {
  left: string;
  op: CompareOp;
  right: string;
  level: Level;
  holds?: boolean;
  margin?: string;
}

export interface SheetLever {
  symbol: string;
  lo: number;
  hi: number;
  step?: number | null;
}

export interface SheetData {
  id: string;
  title: string;
  label?: string | null;
  reference?: string | null;
  cells: readonly SheetCell[];
  requirements: readonly SheetRequirement[];
  rule?: string | null;
  rule_holds?: boolean;
  rule_level?: Level;
  lever?: SheetLever | null;
  status?: Status;
  solve?: string | null;
}

export interface CellResult {
  symbol: string;
  meaning: string;
  siValue: number | null;
  displayValue: number | null;
  text: string;
  isFormula: boolean;
  isInput: boolean;
  unit: string;
  label: string;
  expr: string | null;
  formula: string | null;
  source: string | null;
}

export interface RequirementResult {
  left: string;
  op: CompareOp;
  right: string;
  level: Level;
  holds: boolean;
  margin: string;
  text: string;
}

export interface CheckSheetResult {
  id: string;
  title: string;
  status: Status;
  cells: CellResult[];
  requirements: RequirementResult[];
  env: Record<string, number>;
  solve: string | null;
}

type TokenKind = "num" | "name" | "op";
type Token = readonly [TokenKind, string];

const RE_WS = /^\s+/;
const RE_NUM = /^(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/;
const RE_NAME = /^[\p{L}_][\p{L}\p{Nd}_]*/u;
const RE_OP = /^[-+*/^(),]/;

function tokenize(text: string): Token[] {
  const out: Token[] = [];
  const end = text.trimEnd().length;
  let pos = 0;
  while (pos < end) {
    const rest = text.slice(pos);
    const ws = RE_WS.exec(rest);
    if (ws) {
      pos += ws[0].length;
      continue;
    }
    const num = RE_NUM.exec(rest);
    if (num) {
      out.push(["num", num[0]]);
      pos += num[0].length;
      continue;
    }
    const name = RE_NAME.exec(rest);
    if (name) {
      out.push(["name", name[0]]);
      pos += name[0].length;
      continue;
    }
    const op = RE_OP.exec(rest);
    if (op) {
      out.push(["op", op[0]]);
      pos += op[0].length;
      continue;
    }
    throw new ExpressionError(
      `can't read ${JSON.stringify(rest.trim())} in ${JSON.stringify(text)}`,
    );
  }
  return out;
}

class Parser {
  private readonly text: string;
  private readonly toks: readonly Token[];
  private i = 0;

  constructor(text: string) {
    this.text = text;
    this.toks = tokenize(text);
  }

  private peek(): string | null {
    return this.i < this.toks.length ? this.toks[this.i]![1] : null;
  }

  private take(): Token {
    if (this.i >= this.toks.length) {
      throw new ExpressionError(`${JSON.stringify(this.text)} ends too soon`);
    }
    const tok = this.toks[this.i]!;
    this.i += 1;
    return tok;
  }

  private expect(tok: string): void {
    const [kind, got] = this.take();
    if (kind !== "op" || got !== tok) {
      throw new ExpressionError(
        `expected ${JSON.stringify(tok)} but found ${JSON.stringify(got)} in ${JSON.stringify(this.text)}`,
      );
    }
  }

  parse(): SheetNode {
    const node = this.sum();
    if (this.i < this.toks.length) {
      throw new ExpressionError(
        `unexpected ${JSON.stringify(this.toks[this.i]![1])} in ${JSON.stringify(this.text)}`,
      );
    }
    return node;
  }

  private sum(): SheetNode {
    let node = this.term();
    while (true) {
      const op = this.peek();
      if (op !== "+" && op !== "-") break;
      this.take();
      node = { kind: "bin", op, left: node, right: this.term() };
    }
    return node;
  }

  private term(): SheetNode {
    let node = this.unary();
    while (true) {
      const op = this.peek();
      if (op !== "*" && op !== "/") break;
      this.take();
      node = { kind: "bin", op, left: node, right: this.unary() };
    }
    return node;
  }

  private unary(): SheetNode {
    if (this.peek() === "-" && this.toks[this.i]![0] === "op") {
      this.take();
      return { kind: "neg", arg: this.unary() };
    }
    return this.power();
  }

  private power(): SheetNode {
    const base = this.atom();
    if (this.peek() === "^") {
      this.take();
      return { kind: "bin", op: "^", left: base, right: this.unary() };
    }
    return base;
  }

  private atom(): SheetNode {
    const [kind, tok] = this.take();
    if (kind === "num") {
      return { kind: "num", value: Number(tok), text: tok };
    }
    if (kind === "name") {
      if (this.peek() !== "(") {
        if (Object.hasOwn(ARITY, tok)) {
          throw new ExpressionError(`${tok} needs brackets in ${JSON.stringify(this.text)}`);
        }
        return { kind: "name", id: tok };
      }
      if (!Object.hasOwn(ARITY, tok)) {
        throw new ExpressionError(`${JSON.stringify(tok)} is not a function the sheets know`);
      }
      this.take(); // "("
      const args: SheetNode[] = [this.sum()];
      while (this.peek() === ",") {
        this.take();
        args.push(this.sum());
      }
      this.expect(")");
      const n = ARITY[tok]!;
      if ((n > 0 && args.length !== n) || (n < 0 && args.length < -n)) {
        throw new ExpressionError(`${tok} takes ${n > 0 ? n : "two or more"} arguments`);
      }
      return { kind: "call", fn: tok, args };
    }
    if (tok === "(") {
      const node = this.sum();
      this.expect(")");
      return node;
    }
    throw new ExpressionError(
      `unexpected ${JSON.stringify(tok)} in ${JSON.stringify(this.text)}`,
    );
  }
}

const PARSE_CACHE = new Map<string, SheetNode>();

/** Parse a formula expression string into an AST node (memoized). */
export function parse(text: string): SheetNode {
  const cached = PARSE_CACHE.get(text);
  if (cached) return cached;
  const node = new Parser(text).parse();
  PARSE_CACHE.set(text, node);
  return node;
}

/** Collect the non-constant cell symbols referenced by a parsed AST node. */
export function names(node: SheetNode): Set<string> {
  const out = new Set<string>();
  const walk = (n: SheetNode): void => {
    switch (n.kind) {
      case "num":
        break;
      case "name":
        if (!Object.hasOwn(CONSTANTS, n.id)) out.add(n.id);
        break;
      case "neg":
        walk(n.arg);
        break;
      case "bin":
        walk(n.left);
        walk(n.right);
        break;
      case "call":
        for (const arg of n.args) walk(arg);
        break;
    }
  };
  walk(node);
  return out;
}

const FUNCS: Readonly<Record<string, (...xs: number[]) => number>> = {
  sqrt: (x) => Math.sqrt(x!),
  exp: (x) => Math.exp(x!),
  ln: (x) => Math.log(x!),
  log10: (x) => Math.log10(x!),
  abs: (x) => Math.abs(x!),
  sin: (x) => Math.sin(x!),
  cos: (x) => Math.cos(x!),
  tan: (x) => Math.tan(x!),
  asin: (x) => Math.asin(x!),
  acos: (x) => Math.acos(x!),
  atan: (x) => Math.atan(x!),
  atan2: (y, x) => Math.atan2(y!, x!),
  min: (...xs) => Math.min(...xs),
  max: (...xs) => Math.max(...xs),
};

/** Evaluate a parsed AST node in SI using `env`. */
export function evaluate(node: SheetNode, env: Readonly<Record<string, number>> = {}): number {
  switch (node.kind) {
    case "num":
      return node.value;
    case "name": {
      if (Object.hasOwn(CONSTANTS, node.id)) return CONSTANTS[node.id]!;
      if (!Object.hasOwn(env, node.id)) {
        throw new ExpressionError(`${JSON.stringify(node.id)} is not a cell above this one`);
      }
      return env[node.id]!;
    }
    case "neg":
      return -evaluate(node.arg, env);
    case "bin": {
      const x = evaluate(node.left, env);
      const y = evaluate(node.right, env);
      switch (node.op) {
        case "+":
          return x + y;
        case "-":
          return x - y;
        case "*":
          return x * y;
        case "/":
          return x / y;
        case "^":
          return Math.pow(x, y);
      }
    }
    case "call": {
      const fn = FUNCS[node.fn]!;
      return fn(...node.args.map((arg) => evaluate(arg, env)));
    }
  }
}

/** Parse and evaluate a formula expression string in SI using `env`. */
export function evaluateExpression(
  expr: string,
  env: Readonly<Record<string, number>> = {},
): number {
  return evaluate(parse(expr), env);
}

const SUPER_MAP: Readonly<Record<string, string>> = {
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
  "-": "⁻",
};

function toSuperscript(text: string): string {
  let out = "";
  for (const ch of text) {
    out += SUPER_MAP[ch] ?? ch;
  }
  return out;
}

function roundHalfAway(x: number, places: number): number {
  const f = 10 ** places;
  const mag = Math.floor(Math.abs(x) * f + 0.5) / f;
  return x < 0 ? -mag : mag;
}

function scaled(x: number, e: number): number {
  return e >= 0 ? x / 10 ** e : x * 10 ** -e;
}

function stripTrailingZeros(fixed: string): string {
  const dot = fixed.indexOf(".");
  if (dot === -1) return fixed;
  let end = fixed.length;
  while (end > dot + 1 && fixed[end - 1] === "0") end -= 1;
  if (end === dot + 1) end = dot;
  return fixed.slice(0, end);
}

function formatCommas(fixed: string): string {
  const dot = fixed.indexOf(".");
  const intPart = dot === -1 ? fixed : fixed.slice(0, dot);
  const decPart = dot === -1 ? "" : fixed.slice(dot);
  const withCommas = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return stripTrailingZeros(`${withCommas}${decPart}`);
}

/**
 * Format a float to four significant figures with thousands separators, matching
 * `kilndesigner.sheet.number` identically.
 */
export function number(x: number): string {
  if (Number.isNaN(x)) return "—";
  if (!Number.isFinite(x)) return x > 0 ? "∞" : "−∞";
  const a = Math.abs(x);
  if (a === 0) return "0";
  let e = Math.floor(Math.log10(a));
  if (Math.abs(scaled(a, e)) < 1) {
    e -= 1;
  }
  if (a >= 1e6 || a < 1e-3) {
    let m = roundHalfAway(scaled(x, e), 3);
    if (Math.abs(m) >= 10) {
      m /= 10;
      e += 1;
    }
    const sign = m < 0 ? "−" : "";
    const text = stripTrailingZeros(Math.abs(m).toFixed(3));
    return `${sign}${text} × 10${toSuperscript(String(e))}`;
  }
  const places = Math.max(0, 3 - e);
  const rounded = roundHalfAway(x, places);
  const sign = rounded < 0 ? "−" : "";
  const body = formatCommas(Math.abs(rounded).toFixed(places));
  return `${sign}${body}`;
}

function slack(a: number, b: number): number {
  return Number.isFinite(a) && Number.isFinite(b)
    ? 1e-9 * Math.max(Math.abs(a), Math.abs(b))
    : 0;
}

/** Compare two SI quantities with `<=`/`>=` billionth-part float slack matching Python. */
export function compareOp(op: CompareOp, a: number, b: number): boolean {
  switch (op) {
    case "<=":
      return a <= b + slack(a, b);
    case "<":
      return a < b;
    case ">=":
      return a >= b - slack(a, b);
    case ">":
      return a > b;
  }
}

const SHOWN_OP: Readonly<Record<CompareOp, string>> = {
  "<=": "≤",
  "<": "<",
  ">=": "≥",
  ">": ">",
};

const RANK: Readonly<Record<Status, number>> = {
  pass: 0,
  warning: 1,
  error: 2,
};

/** Convert an SI value to the cell's display unit (`si * scale + offset`). */
export function toDisplayValue(cell: Pick<SheetCell, "scale" | "offset">, siValue: number): number {
  return siValue * (cell.scale ?? 1) + (cell.offset ?? 0);
}

/** Convert a display-unit value back to SI (`(display - offset) / scale`). */
export function toSiValue(cell: Pick<SheetCell, "scale" | "offset">, displayValue: number): number {
  return (displayValue - (cell.offset ?? 0)) / (cell.scale ?? 1);
}

function showCellValue(cell: SheetCell, siValue: number): string {
  const text = number(toDisplayValue(cell, siValue));
  const label = cell.label ?? "";
  return label === "$" ? `$${text}` : `${text}${label ? ` ${label}` : ""}`;
}

/** Evaluate every numeric cell's SI value in row order, applying any `given` SI overrides. */
export function values(
  cells: readonly SheetCell[],
  given?: Readonly<Record<string, number>>,
): Record<string, number> {
  const env: Record<string, number> = {};
  for (const cell of cells) {
    if (cell.expr != null) {
      env[cell.symbol] = evaluateExpression(cell.expr, env);
    } else if (cell.value != null) {
      env[cell.symbol] =
        given && Object.hasOwn(given, cell.symbol) ? given[cell.symbol]! : cell.value;
    }
  }
  return env;
}

function formatMargin(left: SheetCell, right: SheetCell, a: number, b: number): string {
  const lt = `${left.symbol} = ${showCellValue(left, a)}`;
  const rt = `${right.symbol} = ${showCellValue(right, b)}`;
  const leftOffset = left.offset ?? 0;
  const rightOffset = right.offset ?? 0;
  if (leftOffset !== 0 || rightOffset !== 0) {
    const d = (a - b) * (left.scale ?? 1);
    const label = left.label ?? "";
    const unitPart = label ? ` ${label}` : "";
    return `${lt}, ${number(Math.abs(d))}${unitPart} ${d > 0 ? "over" : "under"} ${rt}`;
  }
  if (b !== 0 && Number.isFinite(a) && Number.isFinite(b) && a / b > 0) {
    return `${lt}, ${number((100 * a) / b)} % of ${rt}`;
  }
  return `${lt} against ${rt}`;
}

function computeStatus(sheet: SheetData, env: Readonly<Record<string, number>>): Status {
  let worst: Status = sheet.rule_holds === false ? (sheet.rule_level ?? "error") : "pass";
  for (const req of sheet.requirements) {
    if (!Object.hasOwn(env, req.left)) {
      throw new ExpressionError(`${JSON.stringify(req.left)} is not a cell in ${sheet.id}`);
    }
    if (!Object.hasOwn(env, req.right)) {
      throw new ExpressionError(`${JSON.stringify(req.right)} is not a cell in ${sheet.id}`);
    }
    const holds = compareOp(req.op, env[req.left]!, env[req.right]!);
    if (!holds && RANK[req.level] > RANK[worst]) {
      worst = req.level;
    }
  }
  return worst;
}

/**
 * Solve for the nearest boundary of the check's `lever` where passing status changes,
 * matching `kilndesigner.sheet.solve`.
 */
export function solveCheck(
  sheet: SheetData,
  overrides?: Readonly<Record<string, number>>,
): string | null {
  if (!sheet.lever) return null;
  const lv = sheet.lever;
  const cell = sheet.cells.find((c) => c.symbol === lv.symbol);
  if (!cell || cell.value == null) {
    throw new ExpressionError(`lever ${JSON.stringify(lv.symbol)} is not a numeric input cell`);
  }

  const passes = (x: number): boolean =>
    computeStatus(sheet, values(sheet.cells, { ...overrides, [lv.symbol]: x })) === "pass";

  const x0 =
    overrides && Object.hasOwn(overrides, lv.symbol) ? overrides[lv.symbol]! : cell.value;
  const p0 = passes(x0);
  const found: number[] = [];

  for (const end of [lv.lo, lv.hi]) {
    if (end === x0) continue;
    let prev = x0;
    for (let k = 1; k <= STEPS; k += 1) {
      const x = x0 + ((end - x0) * k) / STEPS;
      if (passes(x) !== p0) {
        let a = prev;
        let b = x;
        for (let iter = 0; iter < 60; iter += 1) {
          const m = (a + b) / 2;
          if (passes(m) === p0) {
            a = m;
          } else {
            b = m;
          }
        }
        found.push(p0 ? a : b);
        break;
      }
      prev = x;
    }
  }

  const sym = lv.symbol;
  if (found.length === 0) {
    const span = `${sym} from ${showCellValue(cell, lv.lo)} to ${showCellValue(cell, lv.hi)}`;
    return p0 ? `Passes for any ${span}` : `Doesn't pass for any ${span}`;
  }

  let x = found.reduce((best, cand) =>
    Math.abs(cand - x0) < Math.abs(best - x0) ? cand : best,
  );
  const up = (x > x0) !== p0;
  const scale = cell.scale ?? 1;
  const offset = cell.offset ?? 0;
  if (Math.abs(x * scale + offset) < 1e-6 * Math.abs(lv.hi - lv.lo) * scale) {
    x = -offset / scale;
  }
  if (lv.step) {
    const n = x / lv.step;
    const whole = lv.step * (up ? Math.ceil(n - 1e-9) : Math.floor(n + 1e-9));
    if (!passes(whole)) {
      return `No whole ${sym} passes (it would at ${sym} ${up ? "≥" : "≤"} ${showCellValue(cell, x)})`;
    }
    x = whole;
  }
  return `${p0 ? "Passes while" : "Passes when"} ${sym} ${up ? "≥" : "≤"} ${showCellValue(cell, x)}`;
}

/**
 * Evaluate a check sheet interactively in the browser with optional SI input overrides,
 * recomputing all derived cells, requirement margins, overall status, and lever solve text.
 */
export function evaluateCheckSheet(
  sheet: SheetData,
  overrides?: Readonly<Record<string, number>>,
): CheckSheetResult {
  const env = values(sheet.cells, overrides);
  const bySymbol = new Map<string, SheetCell>();
  for (const cell of sheet.cells) {
    if (cell.symbol) bySymbol.set(cell.symbol, cell);
  }

  const cells: CellResult[] = sheet.cells.map((cell) => {
    const isFormula = cell.expr != null;
    const isInput = !isFormula && cell.value != null;
    if (!isFormula && cell.value == null) {
      return {
        symbol: cell.symbol,
        meaning: cell.meaning,
        siValue: null,
        displayValue: null,
        text: cell.text ?? "",
        isFormula: false,
        isInput: false,
        unit: cell.unit ?? "",
        label: cell.label ?? "",
        expr: null,
        formula: cell.formula ?? null,
        source: cell.source ?? null,
      };
    }
    const siValue = env[cell.symbol]!;
    return {
      symbol: cell.symbol,
      meaning: cell.meaning,
      siValue,
      displayValue: toDisplayValue(cell, siValue),
      text: showCellValue(cell, siValue),
      isFormula,
      isInput,
      unit: cell.unit ?? "",
      label: cell.label ?? "",
      expr: cell.expr ?? null,
      formula: cell.formula ?? null,
      source: cell.source ?? null,
    };
  });

  const status = computeStatus(sheet, env);
  const requirements: RequirementResult[] = sheet.requirements.map((req) => {
    const leftCell = bySymbol.get(req.left)!;
    const rightCell = bySymbol.get(req.right)!;
    const a = env[req.left]!;
    const b = env[req.right]!;
    const holds = compareOp(req.op, a, b);
    return {
      left: req.left,
      op: req.op,
      right: req.right,
      level: req.level,
      holds,
      margin: formatMargin(leftCell, rightCell, a, b),
      text: `${req.left} ${SHOWN_OP[req.op]} ${req.right}`,
    };
  });

  return {
    id: sheet.id,
    title: sheet.title,
    status,
    cells,
    requirements,
    env,
    solve: solveCheck(sheet, overrides),
  };
}
