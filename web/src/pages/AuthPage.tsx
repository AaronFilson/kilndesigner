import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";
import { useAuthSession, useSignIn, useSignOut, useSignUp } from "../api";
import { ErrorAlert } from "../components/Problems";

function safeRedirect(raw: unknown): "/designs" | string {
  if (typeof raw === "string" && raw.startsWith("/") && !raw.startsWith("//")) {
    return raw;
  }
  return "/designs";
}

/** Account sign-in and registration view backed by HttpOnly cookie sessions. */
export function AuthPage({ mode }: { mode: "signin" | "signup" }) {
  const navigate = useNavigate();
  const search = useSearch({ strict: false }) as { redirect?: string };
  const session = useAuthSession();
  const signIn = useSignIn();
  const signUp = useSignUp();
  const signOut = useSignOut();

  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [localError, setLocalError] = useState<Error | null>(null);

  const isSignUp = mode === "signup";
  const pending = isSignUp ? signUp.isPending : signIn.isPending;
  const activeError = localError ?? (isSignUp ? signUp.error : signIn.error);
  const currentUser = session.data?.user ?? null;
  const target = safeRedirect(search?.redirect);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setLocalError(null);
    if (isSignUp) {
      if (password !== confirmPassword) {
        setLocalError(new Error("Passwords do not match."));
        return;
      }
      signUp.mutate(
        {
          email: email.trim(),
          password,
          display_name: displayName.trim() || null,
        },
        {
          onSuccess: () => void navigate({ to: target as "/designs" }),
        },
      );
      return;
    }
    signIn.mutate(
      { email: email.trim(), password },
      {
        onSuccess: () => void navigate({ to: target as "/designs" }),
      },
    );
  }

  return (
    <main className="page auth-page">
      <div className="auth-card">
        <h1>{isSignUp ? "Create account" : "Sign in"}</h1>
        {currentUser ? (
          <div className="auth-signed-in">
            <p>
              You are signed in as <strong>{currentUser.display_name}</strong> ({currentUser.email}
              ).
            </p>
            <div className="auth-signed-actions">
              <Link to="/designs" className="button">
                Go to your designs
              </Link>
              <button
                type="button"
                className="secondary"
                disabled={signOut.isPending}
                onClick={() => signOut.mutate()}
              >
                {signOut.isPending ? "Signing out…" : "Sign out"}
              </button>
            </div>
          </div>
        ) : (
          <>
            <p className="muted">
              {isSignUp
                ? "Create a studio account to save kiln designs, versions, builds, and firing simulations."
                : "Sign in to access your saved kiln designs and firing simulations."}
            </p>
            <ErrorAlert error={activeError} />
            <form className="auth-form" onSubmit={onSubmit}>
              {isSignUp && (
                <label className="auth-field">
                  <span>Display name (optional)</span>
                  <input
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Studio potter"
                    autoComplete="name"
                    maxLength={120}
                  />
                </label>
              )}
              <label className="auth-field">
                <span>Email</span>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@studio.org"
                  autoComplete="email"
                />
              </label>
              <label className="auth-field">
                <span>Password</span>
                <input
                  type="password"
                  required
                  minLength={isSignUp ? 8 : 1}
                  maxLength={256}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-describedby={isSignUp ? "signup-password-hint" : undefined}
                  autoComplete={isSignUp ? "new-password" : "current-password"}
                />
              </label>
              {isSignUp && (
                <p id="signup-password-hint" className="muted auth-hint">
                  At least 8 characters.
                </p>
              )}
              {isSignUp && (
                <label className="auth-field">
                  <span>Confirm password</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    maxLength={256}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    autoComplete="new-password"
                  />
                </label>
              )}
              <button type="submit" disabled={pending}>
                {pending
                  ? isSignUp
                    ? "Creating account…"
                    : "Signing in…"
                  : isSignUp
                    ? "Create account"
                    : "Sign in"}
              </button>
            </form>
            <p className="muted auth-switch">
              {isSignUp ? (
                <>
                  Already have an account? <Link to="/signin">Sign in</Link>
                </>
              ) : (
                <>
                  Need an account? <Link to="/signup">Create one</Link>
                </>
              )}
            </p>
          </>
        )}
      </div>
    </main>
  );
}
