import { useEffect } from "react";
import {
  createRootRoute,
  createRoute,
  createRouter,
  type ErrorComponentProps,
  Link,
  Outlet,
  redirect,
  useRouterState,
} from "@tanstack/react-router";

import { useAuthSession, useSignOut } from "./api";
import { AppearanceMenu } from "./components/AppearanceMenu";
import { AuthPage } from "./pages/AuthPage";
import { ComparePage } from "./pages/ComparePage";
import { DesignList } from "./pages/DesignList";
import { DesignPage } from "./pages/DesignPage";
import { LandingPage } from "./pages/LandingPage";
import { NewDesign } from "./pages/NewDesign";
import { ReferenceBrowser } from "./pages/ReferenceBrowser";
import { ShareDesignPage, ShareSnapshotPage } from "./pages/SharePage";
import { UnitsProvider } from "./units";

function routeTitle(pathname: string): string {
  if (pathname === "/") return "Kilndesigner — design a kiln, see the working";
  if (pathname === "/designs/new") return "New design · Kilndesigner";
  if (pathname === "/designs") return "Designs · Kilndesigner";
  if (pathname.startsWith("/designs/")) return "Design · Kilndesigner";
  if (pathname === "/reference") return "Reference & Library · Kilndesigner";
  if (pathname === "/compare") return "Compare · Kilndesigner";
  if (pathname.startsWith("/share")) return "Shared design · Kilndesigner";
  if (pathname === "/signin") return "Sign in · Kilndesigner";
  if (pathname === "/signup") return "Create account · Kilndesigner";
  if (pathname === "/account") return "Account · Kilndesigner";
  return "Kilndesigner";
}

function RootShell() {
  const session = useAuthSession();
  const signOut = useSignOut();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const siteLabel = session.data?.site_label ?? null;
  const isStaging = siteLabel?.toLowerCase() === "staging";
  const user = session.data?.user ?? null;

  useEffect(() => {
    document.title = routeTitle(pathname);
  }, [pathname]);

  useEffect(() => {
    if (!isStaging) return;
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
    return () => {
      meta.remove();
    };
  }, [isStaging]);

  return (
    <UnitsProvider>
      {isStaging && (
        <div className="staging-banner" role="status">
          <strong>Staging environment</strong> — preview changes ahead of production (data may be
          reset).
        </div>
      )}
      <nav className="topbar">
        <Link to="/" className="brand">
          Kilndesigner
        </Link>
        <Link to="/designs" className="nav-link">
          Designs
        </Link>
        <Link to="/designs/new" className="nav-link">
          New design
        </Link>
        <Link to="/reference" className="nav-link">
          Reference &amp; Library
        </Link>
        <Link to="/compare" className="nav-link">
          Compare
        </Link>
        <AppearanceMenu />
        <div className="topbar-auth">
          {user ? (
            <>
              <Link to="/account" className="nav-link topbar-user" title={user.email}>
                {user.display_name}
              </Link>
              <button
                type="button"
                className="secondary"
                disabled={signOut.isPending}
                onClick={() => signOut.mutate()}
              >
                {signOut.isPending ? "Signing out…" : "Sign out"}
              </button>
            </>
          ) : (
            <>
              <Link to="/signin" className="nav-link">
                Sign in
              </Link>
              <Link to="/signup" className="button">
                Sign up
              </Link>
            </>
          )}
        </div>
      </nav>
      <Outlet />
      <footer className="site-footer">
        <p>
          Kilndesigner outputs are engineering estimates, not stamped drawings or code
          certifications. Before building or firing, verify electrical (NEC), fuel/gas (NFPA 54 /
          58 / 86), ventilation, clearances, local permits, and silica / ceramic-fiber PPE with
          qualified professionals.
        </p>
      </footer>
    </UnitsProvider>
  );
}

const root = createRootRoute({
  component: RootShell,
});

const authSearch = (search: Record<string, unknown>): { redirect?: string } => ({
  redirect: typeof search.redirect === "string" && search.redirect.length > 0 ? search.redirect : undefined,
});

const compareSearch = (
  search: Record<string, unknown>,
): { mode?: "saved" | "catalog"; left?: string; right?: string } => ({
  mode: search.mode === "catalog" ? "catalog" : search.mode === "saved" ? "saved" : undefined,
  left: typeof search.left === "string" && search.left.length > 0 ? search.left : undefined,
  right: typeof search.right === "string" && search.right.length > 0 ? search.right : undefined,
});

const shareSearch = (search: Record<string, unknown>): { s?: string; snapshot?: string } => ({
  s: typeof search.s === "string" && search.s.length > 0 ? search.s : undefined,
  snapshot:
    typeof search.snapshot === "string" && search.snapshot.length > 0 ? search.snapshot : undefined,
});

const routeTree = root.addChildren([
  createRoute({ getParentRoute: () => root, path: "/", component: LandingPage }),
  createRoute({ getParentRoute: () => root, path: "/designs", component: DesignList }),
  createRoute({
    getParentRoute: () => root,
    path: "/signin",
    validateSearch: authSearch,
    component: () => <AuthPage mode="signin" />,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/signup",
    validateSearch: authSearch,
    component: () => <AuthPage mode="signup" />,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/account",
    component: () => <AuthPage mode="account" />,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/designs/new",
    validateSearch: shareSearch,
    component: NewDesign,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/designs/$designId",
    validateSearch: shareSearch,
    component: DesignPage,
  }),
  createRoute({ getParentRoute: () => root, path: "/reference", component: ReferenceBrowser }),
  createRoute({
    getParentRoute: () => root,
    path: "/compare",
    validateSearch: compareSearch,
    component: ComparePage,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/share",
    validateSearch: shareSearch,
    component: ShareSnapshotPage,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/share/$designId",
    validateSearch: shareSearch,
    component: ShareDesignPage,
  }),
  createRoute({
    getParentRoute: () => root,
    path: "/v2",
    beforeLoad: () => {
      throw redirect({ to: "/reference" });
    },
  }),
]);

/** A page that failed: what happened, and a way back, under the top bar. */
function PageError({ error }: ErrorComponentProps) {
  return (
    <main className="page">
      <h1>This page could not be shown</h1>
      <p className="error">{error instanceof Error ? error.message : String(error)}</p>
      <p>
        <Link to="/designs">Back to the designs</Link>
      </p>
    </main>
  );
}

/** An address with no page behind it: say so, and offer the places a visitor most likely wants. */
function PageNotFound() {
  return (
    <main className="page">
      <h1>There is no page at this address</h1>
      <p>The link may be mistyped, or the page may have moved.</p>
      <p>
        <Link to="/">Home</Link> · <Link to="/designs/new">Start a design</Link> ·{" "}
        <Link to="/reference">Reference kilns</Link>
      </p>
    </main>
  );
}

export const router = createRouter({
  routeTree,
  defaultErrorComponent: PageError,
  defaultNotFoundComponent: PageNotFound,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
