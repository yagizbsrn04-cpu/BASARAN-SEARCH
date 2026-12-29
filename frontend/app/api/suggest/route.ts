import type { NextRequest } from "next/server";
import { suggest } from "@/lib/api";
import { MAX_QUERY } from "@/lib/query";

/** Suggestions are a convenience: any failure becomes an empty list. */
export async function GET(request: NextRequest) {
  const q = (request.nextUrl.searchParams.get("q") ?? "").trim().slice(0, MAX_QUERY);
  const answer = q ? await suggest(q) : null;
  return Response.json(
    { suggestions: answer?.data?.suggestions ?? [] },
    { headers: { "Cache-Control": answer?.data ? "private, max-age=60" : "no-store" } },
  );
}
