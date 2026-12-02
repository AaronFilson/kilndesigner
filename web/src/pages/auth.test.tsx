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
});
