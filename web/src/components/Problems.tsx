import type { Problem } from "@kilndesigner/api-client";

import { ApiError, needsSignIn } from "../api";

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

/**
 * What to do when the API wants an account. The links open in a new tab: the visitor is usually
 * in the middle of a design that is not saved yet, and leaving the page would lose it.
 */
export function SignInNeeded() {
  return (
    <div className="auth-callout" role="alert">
      <p>
        This needs an account. Sign in or create one in a new tab, then come back here and try
        again: what you have on this page stays as it is.
      </p>
      <div className="auth-callout-actions">
        <a href="/signin" target="_blank" rel="noopener" className="button">
          Sign in
        </a>
        <a href="/signup" target="_blank" rel="noopener" className="button secondary">
          Create account
        </a>
      </div>
    </div>
  );
}

/** Displays validation problems from an ApiError, or a plain alert message for other errors. */
export function ErrorAlert({ error }: { error: unknown }) {
  if (!error) return null;
  if (needsSignIn(error)) {
    return <SignInNeeded />;
  }
  if (error instanceof ApiError && error.problems.length > 0) {
    return <Problems problems={error.problems} />;
  }
  return (
    <p className="error" role="alert">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}
