import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { displayUrl, isWebUrl, resolveInput } from "../src/address.js";
import { Store } from "../src/store.js";
import { all } from "../src/strings.js";

const HOME = "http://localhost:3000/";

test("addresses are opened and words are searched", () => {
  const cases = {
    "example.com": "https://example.com/",
    "Example.com/a b": "http://localhost:3000/search?q=Example.com%2Fa+b",
    "https://example.com/x?y=1": "https://example.com/x?y=1",
    "localhost:8000/docs": "http://localhost:8000/docs",
    "192.168.1.1": "http://192.168.1.1/",
    "türkiye.com.tr": "https://xn--trkiye-3ya.com.tr/",
    "hava durumu": "http://localhost:3000/search?q=hava+durumu",
    "node.js nedir": "http://localhost:3000/search?q=node.js+nedir",
    istanbul: "http://localhost:3000/search?q=istanbul",
    "3.14": "http://localhost:3000/search?q=3.14",
    "javascript:alert(1)": "http://localhost:3000/search?q=javascript%3Aalert%281%29",
    "file:///etc/passwd": "http://localhost:3000/search?q=file%3A%2F%2F%2Fetc%2Fpasswd",
  };
  for (const [input, url] of Object.entries(cases)) assert.equal(resolveInput(` ${input} `, HOME), url);
  assert.equal(resolveInput("  ", HOME), null);
});

test("only web addresses count as such", () => {
  assert.ok(isWebUrl("https://a.test"));
  for (const url of ["file:///a", "javascript:1", "chrome://gpu", "", "a"]) assert.ok(!isWebUrl(url));
});

test("the home page leaves the bar empty", () => {
  assert.equal(displayUrl(HOME, HOME), "");
  assert.equal(displayUrl(`${HOME}news`, HOME), `${HOME}news`);
});

test("the store keeps bookmarks and history", () => {
  const file = join(mkdtempSync(join(tmpdir(), "store-")), "deep", "browser.json");
  const store = new Store(file);
  store.toggleBookmark({ url: "https://a.test/", title: "A" });
  store.toggleBookmark({ url: "https://b.test/", title: "" });
  store.toggleBookmark({ url: "https://a.test/", title: "A" });
  store.visit({ url: "https://a.test/", title: "" });
  store.visit({ url: "https://a.test/", title: "A" });
  store.visit({ url: "https://b.test/", title: "B" });
  store.flush();
  const { data } = new Store(file);
  assert.deepEqual(data.bookmarks, [{ url: "https://b.test/", title: "https://b.test/" }]);
  assert.deepEqual(data.history.map(({ title }) => title), ["B", "A"]);
});

test("a damaged file does not stop the start", () => {
  const file = join(mkdtempSync(join(tmpdir(), "store-")), "browser.json");
  for (const content of ["{", "null", '{"bookmarks": 1, "history": [1, {"url": 2}]}']) {
    writeFileSync(file, content);
    assert.deepEqual(new Store(file).data.history, []);
  }
  assert.ok(readFileSync(file));
});

test("both languages have the same texts", () => {
  assert.deepEqual(Object.keys(all.tr).sort(), Object.keys(all.en).sort());
  assert.deepEqual(Object.keys(all.tr.permissions), Object.keys(all.en.permissions));
});
