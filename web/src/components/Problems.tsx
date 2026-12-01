import type { Problem } from "@kilndesigner/api-client";

import { ApiError } from "../api";

/** Where a problem is in the design, as a path: `chamber.width`, `lining.walls[0]`. */
export function where(loc: Problem["loc"]): string {
  return loc.reduce<string>(
    (path, part) =>
      typeof part === "number" ? `${path}[${part}]` : path ? `${path}.${part}` : part,
    "",
  );
}

export function Problems({ problems }: { problems: Problem[] }) {
  if (problems.length === 0) return null;
  return (
    <ul className="problems" role="alert">
      {problems.map((p, i) => (
        <li key={i}>
          {p.loc.length > 0 && <code>{where(p.loc)}</code>} {p.msg}
        </li>
      ))}
    </ul>
  );
}

/** Displays validation problems from an ApiError, or a plain alert message for other errors. */
export function ErrorAlert({ error }: { error: unknown }) {
  if (!error) return null;
  if (error instanceof ApiError && error.problems.length > 0) {
    return <Problems problems={error.problems} />;
  }
  return (
    <p className="error" role="alert">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}
