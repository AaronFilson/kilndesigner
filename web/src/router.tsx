import {
  createRootRoute,
  createRoute,
  createRouter,
  type ErrorComponentProps,
  Link,
  Outlet,
  redirect,
} from "@tanstack/react-router";

import { AppearanceMenu } from "./components/AppearanceMenu";
import { ComparePage } from "./pages/ComparePage";
import { DesignList } from "./pages/DesignList";
import { DesignPage } from "./pages/DesignPage";
import { NewDesign } from "./pages/NewDesign";
import { ReferenceBrowser } from "./pages/ReferenceBrowser";
import { ShareDesignPage, ShareSnapshotPage } from "./pages/SharePage";
import { UnitsProvider } from "./units";

const root = createRootRoute({
  component: () => (
    <UnitsProvider>
      <nav className="topbar">
        <Link to="/" className="brand">
          Kilndesigner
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
      </nav>
      <Outlet />
    </UnitsProvider>
  ),
});

const compareSearch = (search: Record<string, unknown>): { left?: string; right?: string } => ({
  left: typeof search.left === "string" && search.left.length > 0 ? search.left : undefined,
  right: typeof search.right === "string" && search.right.length > 0 ? search.right : undefined,
});

const shareSearch = (search: Record<string, unknown>): { s?: string; snapshot?: string } => ({
  s: typeof search.s === "string" && search.s.length > 0 ? search.s : undefined,
  snapshot:
    typeof search.snapshot === "string" && search.snapshot.length > 0 ? search.snapshot : undefined,
});

const routeTree = root.addChildren([
  createRoute({ getParentRoute: () => root, path: "/", component: DesignList }),
  createRoute({ getParentRoute: () => root, path: "/designs/new", component: NewDesign }),
  createRoute({ getParentRoute: () => root, path: "/designs/$designId", component: DesignPage }),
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
        <Link to="/">Back to the designs</Link>
      </p>
    </main>
  );
}

export const router = createRouter({ routeTree, defaultErrorComponent: PageError });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
