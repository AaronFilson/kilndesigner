// A potter's way through the unified Phase D3 app, in a real browser: open or fork a schema-2
// design, watch Engine v2 build it, inspect 2D drawings & reports, browse /reference, compare
// designs on /compare, delete a design, and keep appearance & unit choices.
import { readFileSync } from "node:fs";

import type { Build } from "@kilndesigner/api-client";
import { type APIRequestContext, test as base, expect, type Page } from "@playwright/test";

const example = readFileSync(
  new URL("../../examples/design2/fast-fire.yaml", import.meta.url),
  "utf-8",
);

/** The example under another name. The name is part of the design, so it gets its own build. */
function design(name: string): string {
  return example.replace(/^name: .*$/m, `name: ${JSON.stringify(name)}`);
}

function file(source: string) {
  return { name: "kiln.yaml", mimeType: "text/yaml", buffer: Buffer.from(source) };
}

function designId(page: Page): string {
  const id = /\/designs\/([0-9a-f-]{36})$/.exec(page.url())?.[1];
  if (!id) throw new Error(`not a design page: ${page.url()}`);
  return id;
}

function rowValue(page: Page, scopeSelector: string, label: string) {
  return page
    .locator(scopeSelector)
    .locator("dt")
    .filter({ hasText: new RegExp(`^${label}$`) })
    .locator("+ dd");
}

const test = base.extend<{
  /** Fails the test on an uncaught error in the page or a server error, unless it is allowed. */
  pageProblems: { allow: (url: RegExp) => void };
  /** Designs the test made, deleted after it. */
  cleanup: (id: string) => void;
}>({
  pageProblems: [
    async ({ page }, use) => {
      const problems: string[] = [];
      const allowed: RegExp[] = [];
      page.on("pageerror", (e) => problems.push(`uncaught: ${e.message}`));
      page.on("response", (r) => {
        if (r.status() >= 500 && !allowed.some((url) => url.test(r.url()))) {
          problems.push(`${r.status()} from ${r.url()}`);
        }
      });
      await use({ allow: (url) => allowed.push(url) });
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
  cleanup: async ({ request }, use) => {
    const ids: string[] = [];
    await use((id) => ids.push(id));
    for (const id of ids) await request.delete(`/api/designs/${id}`);
  },
});

/** Save a design and start its build through the API, for tests about what comes after. */
async function saved(
  request: APIRequestContext,
  cleanup: (id: string) => void,
  source: string,
  { built = false } = {},
) {
  const response = await request.post("/api/designs", { data: { source } });
  expect(response.status()).toBe(201);
  const { id, latest } = (await response.json()) as { id: string; latest: { build_key: string } };
  cleanup(id);
  const build = `/api/builds/${latest.build_key}`;
  await request.post(build);
  if (built) {
    const status = async () => ((await (await request.get(build)).json()) as Build).status;
    await expect.poll(status, { timeout: 180_000 }).toBe("done");
  }
  return id;
}

test("unified navigation bar is present on / with New design, Reference & Library, Compare, and Units", async ({
  page,
}) => {
  await page.goto("/");
  const topbar = page.locator("nav.topbar");
  await expect(topbar.getByRole("link", { name: "Kilndesigner" })).toHaveAttribute("href", "/");
  await expect(topbar.getByRole("link", { name: "New design" })).toHaveAttribute(
    "href",
    "/designs/new",
  );
  await expect(topbar.getByRole("link", { name: "Reference & Library" })).toHaveAttribute(
    "href",
    "/reference",
  );
  await expect(topbar.getByRole("link", { name: "Compare" })).toHaveAttribute("href", "/compare");
  await expect(topbar.getByLabel("Units")).toBeVisible();
});

test("a schema-2 design opened from a file is saved, built on the worker and shown", async ({
  page,
  cleanup,
}) => {
  const name = `Olsen fast-fire wood kiln E2E ${Date.now()}`;
  await page.goto("/");
  await page.locator("nav.topbar").getByRole("link", { name: "New design" }).click();
  await expect(page.getByRole("heading", { name: "New design" })).toBeVisible();

  await page.getByLabel("Open a design file").setInputFiles(file(design(name)));
  await expect(page.locator(".cm-content")).toContainText("schema: 2");
  await page.getByRole("button", { name: "Save and build" }).click();
  await expect(page).toHaveURL(/\/designs\/[0-9a-f-]{36}$/);
  cleanup(designId(page));
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();

  const report = page.locator(".v2-report");
  await expect(report).toBeVisible({ timeout: 180_000 });
  await expect(report.getByRole("heading", { name: /Olsen fast-fire wood kiln/ })).toBeVisible();
  await expect(rowValue(page, ".v2-report", "Cold state")).toHaveText("stands");
  await expect(rowValue(page, ".v2-report", "Hot state")).toHaveText("stands");

  await page.locator("nav.topbar").getByRole("link", { name: "Designs" }).click();
  await expect(page.getByRole("link", { name })).toBeVisible();
});

test("a design started from a design2 template card, edited in YAML, saved and built", async ({
  page,
  cleanup,
}) => {
  await page.goto("/designs/new");
  await page.getByRole("tab", { name: "Templates" }).click();
  const card = page.getByRole("button", { name: /Wood fast-fire downdraft \(template\)/ });
  await expect(card).toBeVisible();
  await card.click();
  await expect(page.locator(".cm-content")).toContainText("schema: 2");

  await page.locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+End");
  await page.keyboard.insertText(`\n# E2E template edit ${Date.now()}\n`);
  await page.getByRole("button", { name: "Save and build" }).click();
  await expect(page).toHaveURL(/\/designs\/[0-9a-f-]{36}$/);
  cleanup(designId(page));
  await expect(
    page.getByRole("heading", { name: "Wood fast-fire downdraft (template)", level: 1 }),
  ).toBeVisible();
});

test("invalid YAML or non-schema-2 YAML is refused on /designs/new", async ({ page }) => {
  await page.goto("/designs/new");
  const open = page.getByLabel("Open a design file");
  const save = page.getByRole("button", { name: "Save and build" });

  await open.setInputFiles(file("name: [unclosed\n"));
  await save.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/designs\/new$/);

  await open.setInputFiles(file("name: Legacy v1 kiln\nchamber:\n  width: 22.5 in\n"));
  await save.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/designs\/new$/);
});

test("saving an edit adds a version, and an earlier version can be loaded back", async ({
  page,
  request,
  cleanup,
}) => {
  await page.goto(`/designs/${await saved(request, cleanup, design(`E2E versions ${Date.now()}`))}`);
  const status = page.locator(".toolbar > .muted");
  await expect(status).toHaveText("Version 1");

  await page.locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+End");
  await page.keyboard.insertText("# Edited in the browser\n");
  await expect(status).toHaveText("Version 1 · unsaved changes");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(status).toHaveText("Version 2");

  const history = page.getByLabel("Load an earlier version into the editor");
  await expect(history.locator("option")).toHaveCount(3);
  await history.selectOption("1");
  await expect(status).toHaveText("Version 2 · unsaved changes");
});

test("/v2 redirects to /reference, browses catalog with 2D blueprint SVG, checks, analyzes, explores library, and forks", async ({
  page,
  cleanup,
}) => {
  await page.goto("/v2");
  await expect(page).toHaveURL(/\/reference$/);
  await expect(page.getByRole("heading", { name: "Reference & Library" })).toBeVisible();

  await page.getByLabel("Category").selectOption("reference");
  await page.getByLabel("Search catalog").fill("fast-fire");
  const fastBtn = page.locator(".catalog-list").getByRole("button", {
    name: "Olsen fast-fire wood kiln",
  });
  await expect(fastBtn).toBeVisible();
  await fastBtn.click();

  await expect(page.locator(".cm-content")).toContainText("Olsen fast-fire wood kiln");
  await expect(
    page.getByRole("heading", { name: "Brick CAD 3D (olsen-fast-fire)" }),
  ).toBeVisible();
  await expect(page.locator(".viewer-3d-frame")).toBeVisible();
  await expect(page.getByRole("button", { name: "2D", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "CAD Sheet" }).click();
  await expect(page.getByAltText("Architectural cut sheet for olsen-fast-fire")).toBeVisible();

  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByRole("heading", { name: "Check summary" })).toBeVisible();
  await expect(rowValue(page, ".v2-check-summary", "ID")).toHaveText("fast-fire");

  await page.getByRole("button", { name: "Analyze", exact: true }).click();
  await expect(page.locator(".v2-report")).toBeVisible();
  await expect(rowValue(page, ".v2-report", "Cold state")).toHaveText("stands");

  await page.getByRole("tab", { name: "Materials & Burners Library" }).click();
  await expect(page.locator(".library-drawer")).toBeVisible();
  await page.getByRole("tab", { name: "Kiln Catalog" }).click();

  await page.getByRole("button", { name: "Fork into my designs" }).click();
  await expect(page).toHaveURL(/\/designs\/[0-9a-f-]{36}$/);
  cleanup(designId(page));
});

test("/compare shows side-by-side 2D drawings, metrics table with deltas, and unit conversion", async ({
  page,
  request,
  cleanup,
}) => {
  const leftId = await saved(request, cleanup, design(`Compare Left ${Date.now()}`), {
    built: true,
  });
  const rightId = await saved(request, cleanup, design(`Compare Right ${Date.now()}`), {
    built: true,
  });

  await page.goto(`/compare?left=${leftId}&right=${rightId}`);
  // The page's own heading, not the two designs', which this test names "Compare Left/Right"
  await expect(page.getByRole("heading", { name: "Compare", exact: true })).toBeVisible();
  await expect(page.locator(".drawing-2d svg")).toHaveCount(4);
  const table = page.locator(".compare-table");
  await expect(table).toBeVisible();
  await expect(table).toContainText("Cold state");
  await expect(table).toContainText("Hot state");

  await page.getByLabel("Units").selectOption("imperial");
  await expect(table).toContainText("°F");
});

test("deleting a design requires confirmation and removes it from the list", async ({
  page,
  request,
  cleanup,
}) => {
  const name = `Delete E2E ${Date.now()}`;
  const id = await saved(request, cleanup, design(name));
  await page.goto(`/designs/${id}`);

  const deleteBtn = page.getByRole("button", { name: "Delete" });
  await expect(deleteBtn).toBeVisible();
  await deleteBtn.click();

  const confirmBtn = page.getByRole("button", { name: "Confirm delete" });
  await expect(confirmBtn).toBeVisible();
  await confirmBtn.click();

  await expect(page).toHaveURL(/\/designs$/);
  await expect(page.getByRole("link", { name })).toHaveCount(0);
});

test("the app keeps the chosen theme, accent colour, and units across reloads", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("Theme").selectOption("dark");
  await page.getByLabel("Accent colour").selectOption("cobalt");
  await page.getByLabel("Units").selectOption("imperial");
  const root = page.locator("html");
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect(root).toHaveAttribute("data-accent", "cobalt");

  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect(root).toHaveAttribute("data-accent", "cobalt");
  await expect(page.getByLabel("Theme")).toHaveValue("dark");
  await expect(page.getByLabel("Accent colour")).toHaveValue("cobalt");
  await expect(page.getByLabel("Units")).toHaveValue("imperial");
});

test("a saved design displays BOM & Build Plan, pricing, DXF, Engineering Checks, and Hardware & Supply tabs", async ({
  page,
  request,
  cleanup,
}) => {
  const id = await saved(request, cleanup, design(`BOM & Checks E2E ${Date.now()}`));
  await page.goto(`/designs/${id}`);
  await expect(page.getByRole("heading", { name: /BOM & Checks E2E/, level: 1 })).toBeVisible();

  await page.getByRole("tab", { name: "BOM & Build Plan" }).click();
  const bomPanel = page.locator(".bom-panel");
  await expect(bomPanel).toBeVisible();
  await expect(bomPanel.locator(".bom-table").first()).toBeVisible();
  await expect(rowValue(page, ".bom-panel", "Net bricks")).toHaveText(/^[1-9]\d*$/);
  await expect(bomPanel.locator(".cost-total")).toBeVisible();
  await expect(bomPanel.locator(".cost-input").first()).toBeVisible();
  await expect(bomPanel.getByRole("button", { name: "Download DXF Blueprint" })).toBeVisible();
  await expect(bomPanel.getByRole("button", { name: "Download Priced CSV" })).toBeVisible();

  await page.getByRole("tab", { name: "Engineering Checks" }).click();
  const checksPanel = page.locator(".checks-panel");
  await expect(checksPanel).toBeVisible();
  await expect(checksPanel.getByRole("heading", { name: "Engineering checks" })).toBeVisible();

  await page.getByRole("tab", { name: "Hardware & Supply" }).click();
  const hwPanel = page.locator(".hardware-panel");
  await expect(hwPanel).toBeVisible();
  await expect(hwPanel.getByRole("heading", { name: /Hardware & Supply/ })).toBeVisible();
});

test("build from scratch wizard and Visual Form editor work on /designs/new", async ({
  page,
  cleanup,
}) => {
  const name = `Wizard E2E ${Date.now()}`;
  await page.goto("/designs/new");
  // The page opens on the builder: it is the path that gives the fullest result
  await expect(page.getByRole("tab", { name: "Build from scratch" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.locator(".wizard")).toBeVisible();
  await expect(page.locator(".wizard-presets button")).toHaveCount(6);

  await page.getByLabel("Design name").fill(name);
  await page.getByRole("button", { name: /Next: Dimensions & Lining/ }).click();
  await page.getByRole("button", { name: /Next: Firing & Generate/ }).click();
  await page.getByRole("button", { name: "Generate & Open in Editor" }).click();

  await expect(page.locator(".cm-content")).toContainText("schema: 2");
  await page.getByRole("tab", { name: "Visual Form" }).click();
  await expect(page.locator(".builder-form")).toBeVisible();
  await expect(page.getByLabel("Kiln name")).toHaveValue(name);
  await page.getByRole("tab", { name: "YAML" }).click();

  await page.getByRole("button", { name: "Save and build" }).click();
  await expect(page).toHaveURL(/\/designs\/[0-9a-f-]{36}$/);
  cleanup(designId(page));
});

test("Phase G: 2D/3D viewer, Masonry Courses, Schedule & Furniture, interactive Check Sheets, and read-only /share fork", async ({
  page,
  request,
  cleanup,
}) => {
  const id = await saved(request, cleanup, design(`Phase G E2E ${Date.now()}`));
  await page.goto(`/designs/${id}`);
  await expect(page.getByRole("heading", { name: /Phase G E2E/, level: 1 })).toBeVisible();

  // Brick CAD 3D default -> Blueprint Sheet -> Schematic 2D -> Schematic 3D -> Schematic 2D
  await expect(page.locator(".viewer-3d-frame")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".cad-summary-bar")).toBeVisible();
  await page.getByRole("button", { name: "Blueprint Sheet" }).click();
  await expect(page.getByAltText(/Engineering blueprint sheet for/)).toBeVisible();
  await page.getByRole("button", { name: "Schematic 2D" }).click();
  await expect(page.locator(".drawing-2d svg").first()).toBeVisible();
  await page.getByRole("button", { name: "Schematic 3D" }).click();
  await expect(page.locator(".viewer-3d-frame")).toBeVisible();
  await page.getByRole("button", { name: "Schematic 2D" }).click();
  await expect(page.locator(".drawing-2d svg").first()).toBeVisible();

  // Masonry Courses & Arch Taper inside BOM
  await page.getByRole("tab", { name: "BOM & Build Plan" }).click();
  await page.getByRole("button", { name: "Masonry Courses & Arch Taper" }).click();
  await expect(page.getByText("BNZ Refractory Mortar Estimate")).toBeVisible();

  // Engineering Checks -> Foundation Slab & Interactive Check Sheets
  await page.getByRole("tab", { name: "Engineering Checks" }).click();
  await expect(page.getByText("Foundation Slab")).toBeVisible();

  // Schedule & Furniture tab
  await page.getByRole("tab", { name: "Schedule & Furniture" }).click();
  await expect(page.getByRole("heading", { name: "Schedule & Furniture Planner" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download .txt" })).toBeVisible();

  // Copy share link
  await page.getByRole("button", { name: "Copy share link" }).click();
  await expect(page.locator(".share-notice")).toBeVisible();

  // Read-only /share/$designId view + Fork to my designs
  await page.goto(`/share/${id}`);
  await expect(page.getByText("Shared Read-Only Snapshot")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Delete" })).toHaveCount(0);
  await page.getByRole("button", { name: "Fork to my designs" }).click();
  await expect(page).toHaveURL(/\/designs\/[0-9a-f-]{36}$/);
  cleanup(designId(page));
});

test("landing page introduces Kilndesigner and users can sign up, sign out, and sign back in", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: /Design brick and fiber kilns/i, level: 1 }),
  ).toBeVisible();

  const email = `e2e-${Date.now()}@kilndesigner.test`;
  await page.locator("nav.topbar").getByRole("link", { name: "Sign up" }).click();
  await expect(page).toHaveURL(/\/signup$/);
  await page.getByLabel("Display name (optional)").fill("E2E Potter");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("kiln-pass-e2e");
  await page.getByLabel("Confirm password").fill("kiln-pass-e2e");
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page).toHaveURL(/\/designs$/);
  await expect(page.locator("nav.topbar").getByText("E2E Potter")).toBeVisible();

  await page.locator("nav.topbar").getByRole("button", { name: "Sign out" }).click();
  await expect(page.locator("nav.topbar").getByRole("link", { name: "Sign in" })).toBeVisible();

  await page.locator("nav.topbar").getByRole("link", { name: "Sign in" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("kiln-pass-e2e");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/designs$/);
  await expect(page.locator("nav.topbar").getByText("E2E Potter")).toBeVisible();
});
