import { _electron, expect, test } from "@playwright/test";
import { existsSync, mkdtempSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

const HOME = "http://localhost:3000/";
let app, chrome, data, server, site;

/** A small web of our own: cookies, new windows, downloads and full page text. */
test.beforeAll(async () => {
  server = createServer((request, response) => {
    if (request.url === "/file") {
      response.setHeader("Content-Disposition", 'attachment; filename="report.txt"');
      return response.end("content");
    }
    response.setHeader("Content-Type", "text/html; charset=utf-8");
    if (request.url === "/set") response.setHeader("Set-Cookie", "secret=1; Max-Age=9999");
    response.end(`<title>Page ${request.url}</title><p>cookie: ${request.headers.cookie ?? "none"}</p>
      <a href="/popup" target="_blank">popup</a> <a href="/file">file</a> <a href="/next">next</a>
      <a href="file:///etc/passwd">local</a> word word word <img src=x onerror="document.title += '!'">`);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  site = `http://127.0.0.1:${server.address().port}`;
});
test.afterAll(() => server.close());

async function start(home = HOME) {
  app = await _electron.launch({
    args: [".", ...(process.getuid?.() === 0 ? ["--no-sandbox"] : []), "--lang=en-US"],
    env: { ...process.env, BASARAN_HOME: home, BASARAN_DATA: data },
  });
  await expect.poll(() => app.windows().some((page) => page.url().endsWith("chrome.html"))).toBe(true);
  chrome = app.windows().find((page) => page.url().endsWith("chrome.html"));
}
test.beforeEach(async () => {
  data = mkdtempSync(join(tmpdir(), "browser-"));
  await start();
});
test.afterEach(() => app.close());

const tabs = () => chrome.getByRole("tab");
const command = (name) => chrome.evaluate((name) => window.browser.call("command", name), name);
async function open(address) {
  await chrome.locator("#address").fill(address);
  await chrome.locator("#address").press("Enter");
}
async function page(part) {
  await expect.poll(() => app.windows().some((window) => window.url().includes(part))).toBe(true);
  return app.windows().find((window) => window.url().includes(part));
}

test("starts at the search engine and searches from the address bar", async () => {
  await expect(tabs()).toHaveCount(1);
  await expect(tabs()).toContainText("BAŞARAN SEARCH");
  await expect(chrome.locator("#address")).toHaveValue("");
  await open("read csv file");
  const results = await page("/search?q=read+csv+file");
  await expect(results.getByRole("heading", { name: "csv: CSV parsing and writing" })).toBeVisible();
  await expect(chrome.locator("#address")).toHaveValue(`${HOME}search?q=read+csv+file`);
  await chrome.getByRole("button", { name: "Back" }).click();
  await expect(chrome.locator("#address")).toHaveValue("");
});

test("opens, switches, moves and closes tabs", async () => {
  await open(`${site}/one`);
  await expect(tabs()).toContainText(["Page /one"]);
  await chrome.getByRole("button", { name: "New tab", exact: true }).click();
  await expect(tabs()).toHaveCount(2);
  await expect(chrome.locator("#address")).not.toBeFocused();
  await open(`${site}/two`);
  await expect(tabs().nth(1)).toContainText("Page /two");
  await tabs().nth(0).click();
  await expect(chrome.locator("#address")).toHaveValue(`${site}/one`);
  await tabs().nth(0).dragTo(tabs().nth(1), { targetPosition: { x: 150, y: 10 } });
  await expect(tabs()).toContainText(["Page /two", "Page /one"]);
  await tabs().nth(1).getByRole("button", { name: "Close tab" }).click();
  await expect(tabs()).toHaveCount(1);
  await command("reopenTab");
  await expect(tabs()).toContainText(["Page /two", "Page /one"]);
});

test("links to a new window become tabs", async () => {
  await open(`${site}/one`);
  await (await page("/one")).getByText("popup").click();
  await expect(tabs()).toContainText(["Page /one", "Page /popup"]);
});

test("private tabs forget everything and leave no history", async () => {
  await command("newPrivateTab");
  await expect(chrome.locator("#private")).toBeVisible();
  await open(`${site}/set`);
  await open(`${site}/look`);
  await expect((await page("/look")).getByText("cookie: secret=1")).toBeVisible();

  await tabs().nth(0).click();
  await open(`${site}/normal`);
  await expect((await page("/normal")).getByText("cookie: none")).toBeVisible();

  await tabs().nth(1).getByRole("button", { name: "Close tab" }).click();
  await expect(tabs()).toHaveCount(1);
  await command("newPrivateTab");
  await open(`${site}/again`);
  await expect((await page("/again")).getByText("cookie: none")).toBeVisible();

  await command("history");
  const history = await page("internal.html#history");
  await expect(history.getByText("Page /normal")).toBeVisible();
  await expect(history.getByText("Page /look")).toHaveCount(0);
  await app.close();
  const saved = readFileSync(join(data, "browser.json"), "utf8");
  expect(saved).toContain("/normal");
  for (const secret of ["/set", "/look", "/again"]) expect(saved).not.toContain(secret);
  await start();
});

test("bookmarks and history survive a restart", async () => {
  await open(`${site}/kept`);
  await expect(tabs()).toContainText(["Page /kept"]);
  await chrome.getByRole("button", { name: "Bookmark this page" }).click();
  await expect(chrome.locator("#bookmarks button")).toContainText(["Page /kept"]);
  await app.close();
  await start();
  await chrome.locator("#bookmarks button").click();
  await expect(chrome.locator("#address")).toHaveValue(`${site}/kept`);
  await command("history");
  const history = await page("internal.html#history");
  await expect(history.getByText("Page /kept").first()).toBeVisible();
  await history.getByRole("button", { name: "Clear history" }).click();
  await expect(history.getByText("No pages yet.", { exact: false })).toBeVisible();
});

test("downloads a file and never overwrites one", async () => {
  await app.evaluate(({ app: electron }, folder) => electron.setPath("downloads", folder), data);
  await open(`${site}/one`);
  const one = await page("/one");
  await one.getByText("file").first().click();
  const list = await page("internal.html#downloads");
  await expect(list.getByText("Finished")).toHaveCount(1);
  await tabs().nth(0).click();
  await one.getByText("file").first().click();
  await expect(list.getByText("Finished")).toHaveCount(2);
  expect(existsSync(join(data, "report.txt")) && existsSync(join(data, "report (1).txt"))).toBe(true);
});

test("finds text in the page", async () => {
  await open(`${site}/one`);
  await expect(tabs()).toContainText(["Page /one"]);
  await command("find");
  await chrome.locator("#find-text").fill("word");
  await expect(chrome.locator("#find-count")).toHaveText("1/3");
  await chrome.locator("#find-text").press("Enter");
  await expect(chrome.locator("#find-count")).toHaveText("2/3");
  await chrome.locator("#find-text").press("Escape");
  await expect(chrome.locator("#find")).toBeHidden();
});

test("web pages get no access to the browser or to local files", async () => {
  await open(`${site}/one`);
  const one = await page("/one");
  expect(await one.evaluate(() => [typeof window.browser, typeof require, typeof process])).toEqual([
    "undefined", "undefined", "undefined",
  ]);
  await one.getByText("local").click();
  await one.waitForTimeout(500);
  expect(one.url()).toBe(`${site}/one`);
  expect(await one.evaluate(() => navigator.userAgent)).not.toMatch(/electron|basaran/i);
});

test("explains failures and tries again", async () => {
  await open("http://127.0.0.1:1/x");
  const failure = await page("internal.html#error");
  await expect(failure.getByRole("heading")).toHaveText("This page could not be opened");
  await expect(chrome.locator("#address")).toHaveValue("http://127.0.0.1:1/x");
  await open(`${site}/fine`);
  await expect(tabs()).toContainText(["Page /fine"]);
});

test("offers to start the search engine when it is down", async () => {
  await app.close();
  await start("http://localhost:9/");
  const offline = await page("internal.html#offline");
  await expect(offline.getByRole("heading")).toHaveText("The search engine is not running");
  await offline.getByRole("button", { name: "Start the search engine" }).click();
  await expect(offline.getByRole("status")).toContainText("It did not start.");
});
