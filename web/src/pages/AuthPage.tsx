import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";
import {
  useAuthSession,
  useChangePassword,
  useDeleteAccount,
  useSignIn,
  useSignOut,
  useSignUp,
} from "../api";
import { ErrorAlert } from "../components/Problems";

function safeRedirect(raw: unknown): "/designs" | string {
  if (typeof raw === "string" && raw.startsWith("/") && !raw.startsWith("//")) {
    return raw;
  }
  return "/designs";
}

function AccountManagement() {
  const navigate = useNavigate();
  const changePassword = useChangePassword();
  const deleteAccount = useDeleteAccount();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<Error | null>(null);

  const [deletePassword, setDeletePassword] = useState("");
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);

  const onChangePassword = (event: FormEvent) => {
    event.preventDefault();
    setPasswordNotice(null);
    setPasswordError(null);
    if (newPassword !== confirmNewPassword) {
      setPasswordError(new Error("New passwords do not match."));
      return;
    }
    changePassword.mutate(
      { current_password: currentPassword, new_password: newPassword },
      {
        onSuccess: () => {
          setCurrentPassword("");
          setNewPassword("");
          setConfirmNewPassword("");
          setPasswordNotice("Password updated. Other active sessions were signed out.");
        },
      },
    );
  };

  const onDeleteAccount = (event: FormEvent) => {
    event.preventDefault();
    deleteAccount.mutate(
      { password: deletePassword },
      {
        onSuccess: () => {
          setDeletePassword("");
          void navigate({ to: "/" });
        },
      },
    );
  };

  return (
    <div className="account-manage">
      <section className="account-section">
        <h2>Change password</h2>
        <ErrorAlert error={passwordError ?? changePassword.error} />
        {passwordNotice && (
          <p className="pill" role="status">
            {passwordNotice}
          </p>
        )}
        <form className="auth-form" onSubmit={onChangePassword}>
          <label className="auth-field">
            <span>Current password</span>
            <input
              type="password"
              required
              maxLength={256}
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              autoComplete="current-password"
            />
          </label>
          <label className="auth-field">
            <span>New password</span>
            <input
              type="password"
              required
              minLength={8}
              maxLength={256}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
            />
          </label>
          <label className="auth-field">
            <span>Confirm new password</span>
            <input
              type="password"
              required
              minLength={8}
              maxLength={256}
              value={confirmNewPassword}
              onChange={(e) => setConfirmNewPassword(e.target.value)}
              autoComplete="new-password"
            />
          </label>
          <button type="submit" className="secondary" disabled={changePassword.isPending}>
            {changePassword.isPending ? "Updating…" : "Update password"}
          </button>
        </form>
      </section>

      <section className="account-section account-danger">
        <h2>Delete account</h2>
        <p className="muted">
          Permanently deletes your account, active sessions, and all saved designs and versions.
          This cannot be undone.
        </p>
        {!showDeleteConfirm ? (
          <button
            type="button"
            className="secondary danger"
            onClick={() => setShowDeleteConfirm(true)}
          >
            Delete account…
          </button>
        ) : (
          <form className="auth-form" onSubmit={onDeleteAccount}>
            <ErrorAlert error={deleteAccount.error} />
            <label className="auth-field">
              <span>Confirm your password</span>
              <input
                type="password"
                required
                maxLength={256}
                value={deletePassword}
                onChange={(e) => setDeletePassword(e.target.value)}
                autoComplete="current-password"
              />
            </label>
            <div className="auth-signed-actions">
              <button type="submit" className="danger" disabled={deleteAccount.isPending}>
                {deleteAccount.isPending ? "Deleting…" : "Permanently delete account"}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setShowDeleteConfirm(false);
                  setDeletePassword("");
                  deleteAccount.reset();
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}

/** Account sign-in, registration, and account management view backed by HttpOnly cookie sessions. */
export function AuthPage({ mode }: { mode: "signin" | "signup" | "account" }) {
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
  const isAccount = mode === "account";
  const pending = isSignUp ? signUp.isPending : signIn.isPending;
  const activeError = localError ?? (isSignUp ? signUp.error : signIn.error);
  const currentUser = session.data?.user ?? null;
  const target = safeRedirect(search?.redirect);

  if (isAccount) {
    if (session.isLoading) {
      return (
        <main className="page auth-page">
          <div className="auth-card">
            <h1>Account</h1>
            <p className="muted">Loading…</p>
          </div>
        </main>
      );
    }
    if (!currentUser) {
      return (
        <main className="page auth-page">
          <div className="auth-card">
            <h1>Account</h1>
            <div className="auth-callout">
              <strong>Sign in required</strong>
              <p>Sign in to manage your password or delete your account.</p>
              <div className="auth-callout-actions">
                <Link to="/signin" search={{ redirect: "/account" }} className="button">
                  Sign in
                </Link>
              </div>
            </div>
          </div>
        </main>
      );
    }
    return (
      <main className="page auth-page">
        <div className="auth-card">
          <h1>Account</h1>
          <div className="auth-signed-in">
            <p className="muted">
              Signed in as <strong>{currentUser.display_name}</strong> ({currentUser.email}).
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
            <AccountManagement />
          </div>
        </div>
      </main>
    );
  }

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
            <AccountManagement />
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
                  maxLength={320}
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
            {isSignUp && (
              <p className="muted auth-privacy">
                Privacy &amp; cookies: we store only your email, a scrypt-hashed password, and
                your saved kiln designs. Sessions use one essential <code>HttpOnly</code> cookie;
                there are no advertising or third-party tracking cookies.
              </p>
            )}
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
