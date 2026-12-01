// A potter's way through the app, in a real browser: open a schema-2 design file or template,
// save it, watch Engine v2 build it, inspect the report, edit versions, and keep appearance choices.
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

test("a schema-2 design opened from a file is saved, built on the worker and shown", async ({
  page,
  cleanup,
}) => {
  const name = `Olsen fast-fire wood kiln E2E ${Date.now()}`;
  await page.goto("/");
  await page.getByRole("link", { name: "New design" }).click();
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

  await page.getByRole("link", { name: "Kilndesigner" }).click();
  await expect(page.getByRole("link", { name })).toBeVisible();
});

test("a design started from a design2 template card, edited in YAML, saved and built", async ({
  page,
  cleanup,
}) => {
  await page.goto("/designs/new");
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

test("the app keeps the chosen theme and accent colour across reloads", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Theme").selectOption("dark");
  await page.getByLabel("Accent colour").selectOption("cobalt");
  const root = page.locator("html");
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect(root).toHaveAttribute("data-accent", "cobalt");

  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect(root).toHaveAttribute("data-accent", "cobalt");
  await expect(page.getByLabel("Theme")).toHaveValue("dark");
  await expect(page.getByLabel("Accent colour")).toHaveValue("cobalt");
});
