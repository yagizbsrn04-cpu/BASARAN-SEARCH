import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const box = (page: Page) => page.getByRole("combobox", { name: "Search the index" });
const titles = (page: Page) => page.getByRole("main").getByRole("heading", { level: 2 });

test.beforeEach(({ page }) => {
  // Script errors and blocked resources fail the test.
  page.on("pageerror", (error) => {
    throw error;
  });
  page.on("console", (message) => {
    if (message.type() === "error") throw new Error(message.text());
  });
});

test("search from the home page and open a result", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("161 pages from 8 sites")).toBeVisible();
  await box(page).fill("read csv file");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/search?q=read+csv+file");
  await expect(page).toHaveTitle("read csv file – BAŞARAN SEARCH");
  await expect(titles(page).first()).toHaveText("csv: CSV parsing and writing");
  const link = page.getByRole("link", { name: /CSV parsing and writing/ });
  await expect(link).toHaveAttribute("href", "https://modules.python.example/csv");
  await expect(page.locator("mark").first()).toBeVisible();
});

test("suggestions work with the keyboard", async ({ page }) => {
  await page.goto("/");
  await box(page).pressSequentially("comma");
  const options = page.getByRole("option");
  await expect(options.first()).toBeVisible();
  const suggestion = (await options.first().textContent()) ?? "";
  await page.keyboard.press("ArrowDown");
  await expect(options.first()).toHaveAttribute("aria-selected", "true");
  await expect(box(page)).toHaveValue(suggestion);
  await page.keyboard.press("ArrowUp");
  await expect(box(page)).toHaveValue("comma");
  await page.keyboard.press("Escape");
  await expect(options.first()).toBeHidden();
});

test("filters, pages and order live in the address", async ({ page }) => {
  await page.goto("/search?q=python");
  await page.getByRole("link", { name: "Next" }).click();
  await expect(page).toHaveURL(/page=2/);
  await expect(page.locator('span[aria-current="page"]')).toHaveText("2");
  await page.getByLabel("Site", { exact: true }).selectOption("packages.python.example");
  await expect(page).toHaveURL("/search?q=python&host=packages.python.example");
  await expect(page.getByText("packages.python.example ›").first()).toBeVisible();
  await expect(page.getByText("modules.python.example ›")).toHaveCount(0);
  await page.goBack();
  await expect(page).toHaveURL(/page=2/);
});

test("offers a correction", async ({ page }) => {
  await page.goto("/search?q=pyhton");
  await page.getByRole("link", { name: "python", exact: true }).click();
  await expect(page).toHaveURL("/search?q=python");
  await expect(box(page)).toHaveValue("python");
});

test("explains an empty result", async ({ page }) => {
  await page.goto("/search?q=zzzzqqqq");
  await expect(page.getByRole("heading", { name: "No page matches “zzzzqqqq”" })).toBeVisible();
  await expect(page.getByText("gunluk.example", { exact: true })).toBeVisible();
});

test("hostile text stays text", async ({ page }) => {
  const attack = '"><img src=x onerror=alert(1)>';
  await page.goto(`/search?q=${encodeURIComponent(attack)}`);
  await expect(box(page)).toHaveValue(attack);
  await expect(page.locator("img")).toHaveCount(0);
});

test("remembers recent searches, theme and language", async ({ page }) => {
  await page.goto("/");
  await box(page).fill("json");
  await page.keyboard.press("Enter");
  await expect(titles(page).first()).toBeVisible();
  await page.goto("/");
  await box(page).click();
  await expect(page.getByRole("option", { name: "json" })).toBeVisible();
  await page.getByRole("button", { name: "Clear recent searches" }).click();
  await expect(page.getByRole("option")).toHaveCount(0);

  await page.getByRole("button", { name: "Dark theme" }).click();
  await page.getByRole("button", { name: "Türkçe" }).click();
  await expect(page.getByRole("button", { name: "Ara", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("lang", "tr");
});

test("finds Turkish word forms", async ({ page }) => {
  await page.goto("/search?q=kitaplar");
  await expect(titles(page)).toHaveText(["Kış için kitap önerileri"]);
});

test("works without scripts", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL, locale: "en-US" });
  const page = await context.newPage();
  await page.goto("/");
  await box(page).fill("json");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(titles(page).first()).toContainText("json");
  await context.close();
});

test("a wrong address gets a helpful page", async ({ request }) => {
  const response = await request.get("/nothing-here");
  expect(response.status()).toBe(404);
  expect(await response.text()).toContain("There is no page at this address");
});

test("news are listed by time and filtered by country", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "News" }).click();
  await expect(titles(page).first()).toHaveText("Fenerbahçe yeni transferini açıkladı");
  await expect(page.getByText("1 hour ago")).toBeVisible();
  await page.getByLabel("Country").selectOption("jp");
  await expect(page).toHaveURL("/news?country=jp");
  await expect(titles(page)).toHaveText(["New train line opens to passengers"]);
  await box(page).fill("parliament");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/news?q=parliament");
  await expect(titles(page)).toHaveText(["Parliament returns after the winter break"]);
});

test("sport has its branches and transfers", async ({ page }) => {
  await page.goto("/sport");
  await expect(titles(page)).toHaveCount(4);
  await page.getByRole("link", { name: "Swimming" }).click();
  await expect(titles(page)).toHaveText(["Milli yüzücü Avrupa rekoru kırdı"]);
  await page.getByRole("link", { name: "All sports" }).click();
  await expect(page).toHaveURL("/sport");
  await page.getByRole("link", { name: "Transfers" }).click();
  await expect(titles(page)).toHaveText([
    "Fenerbahçe yeni transferini açıkladı",
    "Striker signs for London club until 2030",
  ]);
});

test("finance shows prices, a chart and articles", async ({ page }) => {
  await page.goto("/finance");
  await expect(page.getByRole("heading", { name: "US Dollar" })).toBeVisible();
  await page.getByRole("link", { name: "Gold, 1 gram" }).click();
  await expect(page).toHaveURL(/symbol=GOLD_GRAM/);
  await expect(page.getByRole("heading", { name: "Gold, 1 gram" })).toBeVisible();
  await page.getByRole("link", { name: "1 day" }).click();
  await expect(page).toHaveURL(/range=day/);
  const chart = page.getByRole("img", { name: /Gold, 1 gram/ });
  await chart.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator("figure strong")).toContainText(/^6,\d{3}\.\d{2} TL$/);
  await page.getByText("Show as a table").click();
  await expect(page.locator("figure tbody tr").first()).toBeVisible();
  await expect(page.getByText("Markets close higher before the holidays").first()).toBeVisible();
  await page.goto("/finance?symbol=NOTHING&range=never");
  await expect(page.getByRole("heading", { name: "US Dollar" })).toBeVisible();
});

test("stocks and crypto have their own section", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Stocks and crypto" }).click();
  await expect(page.getByRole("heading", { name: "Bitcoin", exact: true })).toBeVisible();
  await expect(page.getByText("CoinGecko").first()).toBeVisible();
  await page.getByRole("link", { name: "Ethereum" }).click();
  await expect(page).toHaveURL(/markets\?symbol=ETH/);
  await page.getByRole("link", { name: "Crypto", exact: true }).click();
  await expect(titles(page)).toHaveText(["Bitcoin yeni yıla sakin giriyor"]);
  await page.getByRole("link", { name: "Stocks", exact: true }).click();
  await expect(page).toHaveURL("/markets?topic=stocks");
  await expect(titles(page)).toHaveText(["Nasdaq ends the year with a small gain"]);
});

/** The images of the demo pages do not exist, so the tests supply them. */
const serveImages = (page: Page) =>
  page.route("https://images.example/**", (route) =>
    route.request().url().includes("csv")
      ? route.fulfill({ contentType: "text/plain", body: "broken" })
      : route.fulfill({
          contentType: "image/svg+xml",
          body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"><rect width="640" height="400" fill="#7a9"/></svg>',
        }),
  );

test("images open large and lead to their page", async ({ page }) => {
  await serveImages(page);
  await page.goto("/search?q=python");
  await page.getByRole("link", { name: "Images", exact: true }).click();
  await expect(page).toHaveURL("/images?q=python");
  await box(page).fill("module for");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/images?q=module+for");
  const pictures = page.getByRole("main").getByRole("listitem");
  await expect(pictures.first().getByRole("img")).toBeVisible();
  await pictures.first().getByRole("link").click();
  const dialog = page.getByRole("dialog");
  const title = (await dialog.getByRole("heading").textContent()) ?? "";
  await expect(dialog.getByRole("link", { name: "Visit page" })).toHaveAttribute(
    "href",
    /python\.example/,
  );
  await page.keyboard.press("ArrowRight");
  await expect(dialog.getByRole("heading")).not.toHaveText(title);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await page.goto("/images");
  await expect(page.getByRole("heading", { name: "Search for images" })).toBeVisible();
});

const PATHS = ["/", "/images", "/images?q=module", "/search?q=python", "/search?q=zzzzqqqq", "/news", "/sport", "/finance", "/markets"];
for (const path of PATHS) {
  for (const colorScheme of ["light", "dark"] as const) {
    test(`${path} is accessible and fits in ${colorScheme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await serveImages(page);
      await page.goto(path);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(violations.map(({ id, nodes }) => [id, nodes[0]?.html])).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });
  }
}
