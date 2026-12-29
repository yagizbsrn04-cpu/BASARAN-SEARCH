export const PERIODS = ["day", "week", "month", "year"] as const;
export const MAX_QUERY = 200;
const MAX_PAGE = 100;

export const VERTICALS = ["all", "images", "news", "sport", "finance", "markets"] as const;
export type Vertical = (typeof VERTICALS)[number];
export const PATHS: Record<Vertical, string> = {
  all: "/search",
  images: "/images",
  news: "/news",
  sport: "/sport",
  finance: "/finance",
  markets: "/markets",
};

export const TOPICS = ["stocks", "crypto"] as const;
export type Topic = (typeof TOPICS)[number];

export type Filters = {
  vertical: Vertical;
  q: string;
  page: number;
  host: string | null;
  language: string | null;
  period: string | null;
  sort: string | null;
  country: string | null;
  sport: string | null;
  transfer: boolean;
  topic: Topic | null;
};

type Raw = Record<string, string | string[] | undefined>;

/** Read the address of a result page. Values that make no sense are dropped, not reported. */
export function parseFilters(raw: Raw, vertical: Vertical = "all"): Filters {
  const one = (name: string) => {
    const value = raw[name];
    return ((Array.isArray(value) ? value[0] : value) ?? "").trim();
  };
  const page = Number(one("page"));
  const period = one("period");
  return {
    vertical,
    q: one("q").slice(0, MAX_QUERY),
    page: Number.isInteger(page) && page >= 1 && page <= MAX_PAGE ? page : 1,
    host: one("host").slice(0, 253) || null,
    language: /^[a-z]{2,3}$/.test(one("language")) ? one("language") : null,
    period: PERIODS.some((known) => known === period) ? period : null,
    sort: one("sort") === "newest" ? "newest" : null,
    country: vertical !== "all" && vertical !== "images" && /^[a-z]{2}$/.test(one("country")) ? one("country") : null,
    sport: vertical === "sport" && /^[a-z-]{2,20}$/.test(one("sport")) ? one("sport") : null,
    transfer: vertical === "sport" && one("transfer") === "true",
    topic: (vertical === "markets" && TOPICS.find((topic) => topic === one("topic"))) || null,
  };
}

export function toParams(filters: Filters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  for (const name of ["host", "language", "period", "sort", "country", "sport", "topic"] as const) {
    const value = filters[name];
    if (value) params.set(name, value);
  }
  if (filters.transfer) params.set("transfer", "true");
  if (filters.page > 1) params.set("page", String(filters.page));
  return params;
}

/** The address of a result page. A changed filter leads back to the first page. */
export function searchHref(filters: Filters, changes: Partial<Filters> = {}): string {
  const next = { ...filters, page: 1, ...changes };
  const params = toParams(next).toString();
  return params ? `${PATHS[next.vertical]}?${params}` : PATHS[next.vertical];
}

/** The same search in another section. Filters stay behind, because each section has its own. */
export function sectionHref(vertical: Vertical, q: string): string {
  if (vertical === "all" && !q) return "/";
  return searchHref({ ...parseFilters({}, vertical), q });
}

/** Page numbers around the current one. */
export function pageWindow(page: number, pages: number, size = 5): number[] {
  const first = Math.max(1, Math.min(page - Math.floor(size / 2), pages - size + 1));
  return Array.from({ length: Math.min(size, pages) }, (_, index) => first + index);
}

/** Only web addresses may become links, whatever the index contains. */
export function safeUrl(url: string): string | null {
  try {
    const { protocol } = new URL(url);
    return protocol === "https:" || protocol === "http:" ? url : null;
  } catch {
    return null;
  }
}

/** "docs.python.org › 3 › tutorial", readable also for escaped addresses. */
export function breadcrumb(url: string): string {
  const { host, pathname } = new URL(url);
  const parts = pathname.split("/").filter(Boolean);
  const readable = parts.map((part) => {
    try {
      return decodeURIComponent(part);
    } catch {
      return part;
    }
  });
  return [host, ...readable].join(" › ");
}
