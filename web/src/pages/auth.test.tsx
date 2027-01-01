// Auth pages, public landing page, and staging banner through the real router with fetch stubbed.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const server = vi.hoisted(() => {
  class PageRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(typeof input === "string" ? new URL(input, location.href) : input, init);
    }
  }
  const routes = new Map<string, (request: Request) => Response | Promise<Response>>();
  const sent: Record<string, unknown> = {};
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new PageRequest(input, init);
    const route = `${request.method} ${new URL(request.url).pathname}`;
    if (request.method === "POST") {
      const text = await request.clone().text();
      if (text) sent[route] = JSON.parse(text);
    }
    const answer = routes.get(route);
    return answer ? answer(request) : new Response(null, { status: 404, statusText: "Not Found" });
  });
  vi.stubGlobal("Request", PageRequest);
  vi.stubGlobal("fetch", fetch);
  return { routes, sent };
});

window.scrollTo = () => {};

const json = (data: unknown, status = 200, statusText = "OK") =>
  new Response(JSON.stringify(data), {
    status,
    statusText,
    headers: { "Content-Type": "application/json" },
  });

afterEach(() => {
  cleanup();
  localStorage.clear();
  server.routes.clear();
  for (const key of Object.keys(server.sent)) delete server.sent[key];
  vi.restoreAllMocks();
});

async function app(path: string) {
  vi.resetModules();
  const { router } = await import("../router");
  router.update({ ...router.options, history: createMemoryHistory({ initialEntries: [path] }) });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  await screen.findByRole("main");
}

describe("Landing page, staging banner, and auth pages", () => {
  it("renders contextual CTAs on / for auth-required staging and signed-in users", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: "staging" }),
    );
    await app("/");

    expect(
      await screen.findByRole("heading", { name: /Design brick and fiber kilns/i, level: 1 }),
    ).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("Staging environment");
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute("content")).toBe(
      "noindex, nofollow",
    );

    const main = screen.getByRole("main");
    expect(within(main).getByRole("link", { name: "Create account" }).getAttribute("href")).toBe(
      "/signup",
    );
    expect(within(main).getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe(
      "/signin",
    );
    // A visitor can try the builder before making an account, and is told so
    expect(within(main).getByRole("link", { name: "Try the builder" }).getAttribute("href")).toBe(
      "/designs/new",
    );
    expect(main.textContent).toContain("without an account");
    expect(main.textContent).toContain("does not replace a licensed electrician");
    expect(main.textContent).not.toMatch(/Engine v2|schema|YAML/);

    cleanup();
    expect(document.head.querySelector('meta[name="robots"]')).toBeNull();

    server.routes.set("GET /api/auth/session", () =>
      json({
        user: {
          id: "u1",
          email: "potter@studio.org",
          display_name: "Studio Potter",
          created_at: "2026-12-01T12:00:00Z",
        },
        auth_required: true,
        site_label: null,
      }),
    );
    server.routes.set("POST /api/auth/signout", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    await app("/");

    expect(
      await within(screen.getByRole("main")).findByRole("link", { name: "Open your designs" }),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(
      await within(screen.getByRole("main")).findByRole("link", { name: "Create account" }),
    ).toBeTruthy();
  });

  it("renders self-hosted landing CTAs when auth is not required", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: false, site_label: null }),
    );
    await app("/");
    expect(
      await within(screen.getByRole("main")).findByRole("link", { name: "Open designs" }),
    ).toBeTruthy();
  });

  it("validates password confirmation on /signup and navigates to /designs", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    server.routes.set("GET /api/designs", () => json([]));
    server.routes.set("POST /api/auth/signup", async (request) => {
      const body = (await request.json()) as { email: string; display_name?: string | null };
      return json(
        {
          user: {
            id: "u1",
            email: body.email,
            display_name: body.display_name || "maker",
            created_at: "2026-12-01T12:00:00Z",
          },
          auth_required: true,
          site_label: null,
        },
        201,
      );
    });

    await app("/signup");
    fireEvent.change(screen.getByLabelText("Display name (optional)"), {
      target: { value: "Maker" },
    });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "maker@studio.org" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "kiln-password-8" },
    });
    fireEvent.change(screen.getByLabelText("Confirm password"), {
      target: { value: "mismatch-pass" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Passwords do not match.")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Confirm password"), {
      target: { value: "kiln-password-8" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("heading", { name: "Designs", level: 1 })).toBeTruthy();
  });

  it("renders 401 prompt on /designs, handles signin errors, redirects safely, and signs out", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    server.routes.set("GET /api/designs", () => json({ detail: "sign in required" }, 401));
    await app("/designs");
    expect(
      await screen.findByText(/Sign in or create an account to view and manage/i),
    ).toBeTruthy();

    cleanup();
    let attempt = 0;
    server.routes.set("POST /api/auth/signin", () => {
      attempt += 1;
      if (attempt === 1) {
        return json({ detail: "invalid email or password" }, 401);
      }
      return json({
        user: {
          id: "u1",
          email: "maker@studio.org",
          display_name: "Maker",
          created_at: "2026-12-01T12:00:00Z",
        },
        auth_required: true,
        site_label: null,
      });
    });
    server.routes.set("GET /api/designs", () => json([]));
    server.routes.set("GET /api/v2/templates", () => json([]));

    // Unsafe external redirect falls back to /designs.
    await app("/signin?redirect=//evil.example.com");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "maker@studio.org" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("invalid email or password")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "kiln-password-8" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Designs", level: 1 })).toBeTruthy();

    // Safe internal redirect navigates cleanly.
    cleanup();
    await app("/signin?redirect=/designs/new");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "maker@studio.org" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "kiln-password-8" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();

    // Signed-in user visiting /signin gets direct navigation & sign-out controls.
    cleanup();
    server.routes.set("GET /api/auth/session", () =>
      json({
        user: {
          id: "u1",
          email: "maker@studio.org",
          display_name: "Maker",
          created_at: "2026-12-01T12:00:00Z",
        },
        auth_required: true,
        site_label: null,
      }),
    );
    server.routes.set("POST /api/auth/signout", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    await app("/signin");
    expect(await screen.findByRole("link", { name: "Go to your designs" })).toBeTruthy();
    fireEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
  });

  it("tells a signed-out visitor what needs an account on /compare and on saving a new design", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    server.routes.set("GET /api/designs", () => json({ detail: "sign in required" }, 401));
    await app("/compare");
    const callout = (await screen.findByText(/Compare sets two of your saved designs/)).closest(
      ".auth-callout",
    ) as HTMLElement;
    expect(within(callout).getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe(
      "/signin?redirect=%2Fcompare",
    );
    expect(within(callout).getByRole("link", { name: "New design" })).toBeTruthy();
    expect(screen.queryByText("Loading…")).toBeNull();

    // Another refusal on /compare is still shown as it came
    cleanup();
    server.routes.set("GET /api/designs", () => json({ detail: "database asleep" }, 503));
    await app("/compare");
    expect(await screen.findByText("database asleep")).toBeTruthy();

    // /designs/new works without an account up to the save, which says what to do and keeps
    // the page (the links open in a new tab)
    cleanup();
    server.routes.set("POST /api/designs", () => json({ detail: "sign in required" }, 401));
    await app("/designs/new");
    const source = "schema: 2\nname: Tried kiln\nmode: user\n";
    fireEvent.change(screen.getByLabelText("Open a design file…"), {
      target: { files: [new File([source], "kiln.yaml")] },
    });
    expect(await screen.findByText(/Saving needs an account/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save and build" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("This needs an account");
    const signIn = within(alert).getByRole("link", { name: "Sign in" });
    expect(signIn.getAttribute("href")).toBe("/signin");
    expect(signIn.getAttribute("target")).toBe("_blank");
    expect(within(alert).getByRole("link", { name: "Create account" }).getAttribute("href")).toBe(
      "/signup",
    );
    expect(screen.getByRole("heading", { name: "New design" })).toBeTruthy();
  });

  it("shows a page of its own, with ways on, at an address that has none", async () => {
    await app("/no-such-page");
    expect(
      await screen.findByRole("heading", { name: "There is no page at this address", level: 1 }),
    ).toBeTruthy();
    const main = screen.getByRole("main");
    expect(within(main).getByRole("link", { name: "Start a design" }).getAttribute("href")).toBe(
      "/designs/new",
    );
    expect(within(main).getByRole("link", { name: "Home" }).getAttribute("href")).toBe("/");
    // The top bar stays, so the visitor is still in the app
    expect(screen.getByRole("link", { name: "Kilndesigner" })).toBeTruthy();
  });

  it("asks again only for failures that might pass, and knows a missing sign-in from a wrong password", async () => {
    const { ApiError, needsSignIn, retryRead } = await import("../api");
    expect(retryRead(0, new ApiError(401, "sign in required"))).toBe(false);
    expect(retryRead(0, new ApiError(404, "Not Found"))).toBe(false);
    expect(retryRead(0, new ApiError(422, "The design is not valid"))).toBe(false);
    expect(retryRead(0, new ApiError(503, "Service Unavailable"))).toBe(true);
    expect(retryRead(1, new TypeError("Failed to fetch"))).toBe(true);
    expect(retryRead(2, new TypeError("Failed to fetch"))).toBe(false);

    expect(needsSignIn(new ApiError(401, "sign in required"))).toBe(true);
    expect(needsSignIn(new ApiError(401, "invalid email or password"))).toBe(false);
    expect(needsSignIn(new ApiError(403, "sign in required"))).toBe(false);
    expect(needsSignIn(new Error("sign in required"))).toBe(false);
  });

  it("supports signup privacy disclosure, password change, and account deletion", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    await app("/signup");
    expect(await screen.findByText(/Privacy & cookies:/i)).toBeTruthy();
    expect(document.title).toContain("Create account");
    expect(screen.getByRole("contentinfo").textContent).toContain("not stamped drawings");

    cleanup();
    const userPayload = {
      id: "u1",
      email: "maker@studio.org",
      display_name: "Maker",
      created_at: "2026-12-01T12:00:00Z",
    };
    server.routes.set("GET /api/auth/session", () =>
      json({ user: userPayload, auth_required: true, site_label: null }),
    );
    server.routes.set("POST /api/auth/password", () =>
      json({ user: userPayload, auth_required: true, site_label: null }),
    );
    server.routes.set("DELETE /api/auth/account", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );

    await app("/signin");
    expect(await screen.findByRole("heading", { name: "Change password" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Current password"), {
      target: { value: "old-pass-8" },
    });
    fireEvent.change(screen.getByLabelText("New password"), {
      target: { value: "new-pass-8" },
    });
    fireEvent.change(screen.getByLabelText("Confirm new password"), {
      target: { value: "mismatch-8" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));
    expect(await screen.findByText("New passwords do not match.")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Confirm new password"), {
      target: { value: "new-pass-8" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));
    expect(await screen.findByText(/Password updated\./)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Delete account…" }));
    fireEvent.change(screen.getByLabelText("Confirm your password"), {
      target: { value: "new-pass-8" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Permanently delete account" }));
    expect(
      await screen.findByRole("heading", { name: /Design brick and fiber kilns/i, level: 1 }),
    ).toBeTruthy();
  });

  it("persists NewDesign drafts in sessionStorage and offers public catalog compare", async () => {
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    server.routes.set("GET /api/designs", () => json({ detail: "sign in required" }, 401));
    server.routes.set("GET /api/v2/catalog", () =>
      json([
        {
          id: "kiln-a",
          name: "Kiln A",
          category: "reference",
          fuels: ["wood"],
          roof_forms: ["vault"],
          chamber_count: 1,
          target_cone: "10",
        },
        {
          id: "kiln-b",
          name: "Kiln B",
          category: "template",
          fuels: ["electric"],
          roof_forms: ["flat"],
          chamber_count: 1,
          target_cone: "6",
        },
      ]),
    );
    server.routes.set("GET /api/v2/catalog/kiln-a", () =>
      json({
        id: "kiln-a",
        name: "Kiln A",
        category: "reference",
        fuels: ["wood"],
        roof_forms: ["vault"],
        chamber_count: 1,
        target_cone: "10",
        source: "schema: 2\nname: Kiln A\nmode: user\n",
      }),
    );
    server.routes.set("GET /api/v2/catalog/kiln-b", () =>
      json({
        id: "kiln-b",
        name: "Kiln B",
        category: "template",
        fuels: ["electric"],
        roof_forms: ["flat"],
        chamber_count: 1,
        target_cone: "6",
        source: "schema: 2\nname: Kiln B\nmode: user\n",
      }),
    );
    server.routes.set("POST /api/v2/design", () =>
      json({
        id: "k",
        name: "K",
        mode: "user",
        statics: {
          kind: "arch",
          stands: { cold: true },
          all_stand: true,
          numbers: { thrust: 120 },
          units: { thrust: "N/m" },
          bands: {},
          steps: [],
          missing: [],
        },
        heat: null,
        steps: [],
        missing: [],
      }),
    );

    // Public catalog compare mode works without an account and is URL-addressable
    await app("/compare?mode=catalog&left=kiln-b&right=kiln-a");
    expect(await screen.findByLabelText("Left catalog kiln")).toBeTruthy();
    expect(await screen.findByText("Metrics & Statics (resolved defaults)")).toBeTruthy();
    expect(document.title).toContain("Compare");
    expect((screen.getByLabelText("Left catalog kiln") as HTMLSelectElement).value).toBe("kiln-b");
    expect((screen.getByLabelText("Right catalog kiln") as HTMLSelectElement).value).toBe("kiln-a");

    // Draft persists across mount in sessionStorage and zero-account actions render
    cleanup();
    sessionStorage.setItem(
      "kilndesigner.newDesignDraft.v1",
      "schema: 2\nname: Restored Draft\nmode: user\n",
    );
    await app("/designs/new");
    expect(await screen.findByRole("button", { name: "Download YAML" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy share link" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open full analysis" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Clear draft" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy share link" }));
    expect(await screen.findByText(/Share link/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open full analysis" }));
    expect(await screen.findByText("Shared Read-Only Snapshot")).toBeTruthy();
    expect(await screen.findByText(/Safety, Codes & Refractory Handling Notice/i)).toBeTruthy();

    // Clear draft removes editor and clears sessionStorage
    cleanup();
    sessionStorage.setItem(
      "kilndesigner.newDesignDraft.v1",
      "schema: 2\nname: Discard Me\nmode: user\n",
    );
    await app("/designs/new");
    fireEvent.click(await screen.findByRole("button", { name: "Clear draft" }));
    expect(screen.queryByRole("button", { name: "Clear draft" })).toBeNull();
    expect(sessionStorage.getItem("kilndesigner.newDesignDraft.v1")).toBeNull();

    // synthSeed mount does not wipe an existing sessionStorage draft
    cleanup();
    sessionStorage.setItem(
      "kilndesigner.newDesignDraft.v1",
      "schema: 2\nname: Keep Me\nmode: user\n",
    );
    sessionStorage.setItem(
      "kilndesigner.synthSeed",
      JSON.stringify({ name: "Derived", target_cone: "10", fuel_kind: "propane" }),
    );
    await app("/designs/new");
    expect(await screen.findByRole("heading", { name: "New design" })).toBeTruthy();
    expect(sessionStorage.getItem("kilndesigner.newDesignDraft.v1")).toContain("Keep Me");

    // localStorage pending fork hydrates across blank tabs & respects 30-min TTL
    cleanup();
    sessionStorage.clear();
    localStorage.setItem(
      "kilndesigner.pendingFork.v1",
      JSON.stringify({
        source: "schema: 2\nname: Forked Cross Tab\nmode: user\n",
        savedAt: Date.now(),
      }),
    );
    await app("/designs/new");
    expect(await screen.findByRole("button", { name: "Clear draft" })).toBeTruthy();
    expect(localStorage.getItem("kilndesigner.pendingFork.v1")).toBeNull();
    expect(sessionStorage.getItem("kilndesigner.newDesignDraft.v1")).toContain("Forked Cross Tab");

    // Signed-out /account shows sign-in prompt; signed-in topbar links to /account
    cleanup();
    server.routes.set("GET /api/auth/session", () =>
      json({ user: null, auth_required: true, site_label: null }),
    );
    await app("/account");
    expect(await screen.findByRole("heading", { name: "Account", level: 1 })).toBeTruthy();
    expect(screen.getByText("Sign in required")).toBeTruthy();

    cleanup();
    server.routes.set("GET /api/auth/session", () =>
      json({
        user: {
          id: "u1",
          email: "maker@studio.org",
          display_name: "Maker",
          created_at: "2026-12-01T12:00:00Z",
        },
        auth_required: true,
        site_label: null,
      }),
    );
    await app("/");
    const userLink = await screen.findByRole("link", { name: "Maker" });
    expect(userLink.getAttribute("href")).toBe("/account");
    fireEvent.click(userLink);
    expect(await screen.findByRole("heading", { name: "Account", level: 1 })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Change password" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Delete account" })).toBeTruthy();
  });
});
