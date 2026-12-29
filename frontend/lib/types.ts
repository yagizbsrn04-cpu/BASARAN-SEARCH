export type Segment = { text: string; match: boolean };
export type Bucket = { value: string; count: number };

export type Result = {
  title: Segment[];
  snippet: Segment[];
  url: string;
  host: string;
  language: string | null;
  published_at: string | null;
  country: string | null;
};

export type SearchResponse = {
  query: string | null;
  page: number;
  pages: number;
  total: number;
  total_is_exact: boolean;
  took_ms: number;
  results: Result[];
  hosts: Bucket[];
  languages: Bucket[];
  countries: Bucket[];
  sports: Bucket[];
  correction: string | null;
};

export type FoundImage = {
  url: string;
  title: string;
  page_url: string;
  host: string;
  width: number | null;
  height: number | null;
  credit: string | null;
};

export type ImageResponse = { images: FoundImage[]; more: boolean };

export type Overview = { documents: number; hosts: Bucket[] };

export type Price = {
  symbol: string;
  kind: "currency" | "metal" | "crypto";
  source: "market" | "official";
  at: string;
  buying: number;
  selling: number;
  change_percent: number | null;
};

export type Point = { at: string; selling: number };
