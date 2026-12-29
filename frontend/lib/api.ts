import "server-only";
import { headers } from "next/headers";
import type { Range } from "./markets";
import type { ImageResponse, Overview, Point, Price, SearchResponse } from "./types";

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";
const TIMEOUT_MS = 10_000;

export type Failure = "invalid" | "rate-limited" | "unavailable";
export type Answer<T> = { data: T; failure?: undefined } | { data?: undefined; failure: Failure };

/** Ask the search API on behalf of the visitor, whose address it needs for its rate limit. */
async function ask<T>(path: string): Promise<Answer<T>> {
  const forwarded = (await headers()).get("x-forwarded-for");
  try {
    const response = await fetch(`${API_URL}${path}`, {
      cache: "no-store",
      headers: forwarded ? { "X-Forwarded-For": forwarded } : {},
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return { data: (await response.json()) as T };
    if (response.status === 422) return { failure: "invalid" };
    if (response.status === 429) return { failure: "rate-limited" };
    console.error(`search API answered ${response.status}`);
  } catch (error) {
    console.error("search API is unreachable:", error instanceof Error ? error.name : "unknown");
  }
  return { failure: "unavailable" };
}

export const search = (params: URLSearchParams) =>
  ask<SearchResponse>(`/api/v1/search?${params.toString()}`);

export const news = (params: URLSearchParams) =>
  ask<SearchResponse>(`/api/v1/news?${params.toString()}`);

export const images = (q: string, page: number, language: string) =>
  ask<ImageResponse>(
    `/api/v1/images?${new URLSearchParams({ q, page: String(page), language }).toString()}`,
  );

export const prices = () => ask<Price[]>("/api/v1/markets");

export const priceHistory = (symbol: string, range: Range) =>
  ask<Point[]>(`/api/v1/markets/${encodeURIComponent(symbol)}?range=${range}`);

export const overview = () => ask<Overview>("/api/v1/overview");

export const suggest = (q: string) =>
  ask<{ suggestions: string[] }>(`/api/v1/suggest?${new URLSearchParams({ q }).toString()}`);
