import { describe, expect, it } from "vitest";
import { dictionaries, pickLocale } from "@/lib/i18n";
import { relativeTime } from "@/lib/format";
import { chartScale, nearest, parseRange, ticks } from "@/lib/markets";
import { breadcrumb, pageWindow, parseFilters, safeUrl, searchHref, sectionHref } from "@/lib/query";
import { added, parse } from "@/lib/recent";

describe("result page addresses", () => {
  it("reads valid values and drops the rest", () => {
    expect(parseFilters({ q: " a ", page: "3", period: "week", sort: "newest" })).toEqual({
      q: "a",
      page: 3,
      host: null,
      language: null,
      period: "week",
      sort: "newest",
      vertical: "all",
      country: null,
      sport: null,
      transfer: false,
      topic: null,
    });
    const odd = parseFilters({ q: ["x", "y"], page: "-1", period: "eon", language: "../", sort: "z" });
    expect(odd).toMatchObject({ q: "x", page: 1, language: null, period: null, sort: null });
    expect(parseFilters({ page: "1.5" }).page).toBe(1);
    expect(parseFilters({ page: "101" }).page).toBe(1);
  });

  it("goes back to the first page when a filter changes", () => {
    const filters = parseFilters({ q: "a&b", page: "4", host: "x.test" });
    expect(searchHref(filters, { sort: "newest" })).toBe("/search?q=a%26b&host=x.test&sort=newest");
    expect(searchHref(filters, { page: 5 })).toBe("/search?q=a%26b&host=x.test&page=5");
  });

  it("keeps the filters of each section apart", () => {
    const raw = { country: "tr", sport: "tennis", transfer: "true" };
    expect(searchHref(parseFilters(raw, "sport"))).toBe("/sport?country=tr&sport=tennis&transfer=true");
    expect(searchHref(parseFilters(raw, "news"))).toBe("/news?country=tr");
    expect(searchHref(parseFilters({ topic: "crypto" }, "markets"))).toBe("/markets?topic=crypto");
    expect(searchHref(parseFilters({ topic: "x" }, "markets"))).toBe("/markets");
    expect(sectionHref("finance", "")).toBe("/finance");
    expect(sectionHref("sport", "a b")).toBe("/sport?q=a+b");
    expect(sectionHref("all", "")).toBe("/");
  });

  it("shows pages around the current one", () => {
    expect(pageWindow(1, 3)).toEqual([1, 2, 3]);
    expect(pageWindow(1, 20)).toEqual([1, 2, 3, 4, 5]);
    expect(pageWindow(10, 20)).toEqual([8, 9, 10, 11, 12]);
    expect(pageWindow(20, 20)).toEqual([16, 17, 18, 19, 20]);
  });
});

describe("links to results", () => {
  it("allows web addresses only", () => {
    expect(safeUrl("https://a.test/")).toBe("https://a.test/");
    for (const url of ["javascript:alert(1)", "data:text/html,x", "nonsense"]) {
      expect(safeUrl(url)).toBeNull();
    }
  });

  it("shows readable addresses", () => {
    expect(breadcrumb("https://a.test/%C3%A7ay/%E0%A4%A")).toBe("a.test › çay › %E0%A4%A");
  });
});

describe("languages", () => {
  it("prefers the saved choice, then the browser", () => {
    expect(pickLocale("tr", "en")).toBe("tr");
    expect(pickLocale(undefined, "de-DE,tr;q=0.8,en;q=0.5")).toBe("tr");
    expect(pickLocale("xx", null)).toBe("en");
  });

  it("has every text in every language", () => {
    expect(Object.keys(dictionaries.tr).sort()).toEqual(Object.keys(dictionaries.en).sort());
  });
});

describe("recent searches", () => {
  it("puts the newest first, once, and keeps six", () => {
    expect(added(["b", "A"], "a")).toEqual(["a", "b"]);
    expect(added(["1", "2", "3", "4", "5", "6"], "7")).toHaveLength(6);
  });

  it("survives damaged storage", () => {
    expect(parse("{")).toEqual([]);
    expect(parse('{"a":1}')).toEqual([]);
    expect(parse('["a",1]')).toEqual(["a"]);
  });
});

describe("prices", () => {
  it("puts round values on the axis around all prices", () => {
    expect(ticks(51.2, 52.9)).toEqual([51, 51.5, 52, 52.5, 53]);
    expect(ticks(0.3171, 0.3189).length).toBeLessThanOrEqual(6);
    for (const [low, high] of [[5, 5], [0.0031, 0.0032], [5990, 6020]] as const) {
      const axis = ticks(low, high);
      expect(axis[0]).toBeLessThanOrEqual(low);
      expect(axis.at(-1)).toBeGreaterThanOrEqual(high);
    }
  });

  it("maps time and price into the box", () => {
    const points = [1, 3, 2].map((selling, day) => ({ at: `2026-01-0${day + 1}`, selling }));
    const { x, y, times, yTicks } = chartScale(points, { width: 100, height: 50 });
    expect(times.map(x)).toEqual([0, 50, 100]);
    expect(y(yTicks[0]!)).toBe(50);
    expect(y(yTicks.at(-1)!)).toBe(0);
    expect(nearest(times, times[1]! + 1000)).toBe(1);
  });

  it("knows its time ranges", () => {
    expect([parseRange("day"), parseRange("x"), parseRange(undefined)]).toEqual(["day", "month", "month"]);
  });
});

describe("age of an article", () => {
  const now = new Date("2026-12-29T12:00:00Z");
  const ago = (hours: number) => relativeTime(new Date(+now - hours * 3_600_000), now, "en");
  it("is short and never in the future", () => {
    expect([ago(0.5), ago(3), ago(30), ago(300)]).toEqual([
      "30 minutes ago",
      "3 hours ago",
      "yesterday",
      "Dec 17, 2026",
    ]);
    expect(ago(-5)).toBe("this minute");
  });
});
