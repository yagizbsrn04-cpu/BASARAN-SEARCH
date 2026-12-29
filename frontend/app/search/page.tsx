import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { FilterBar } from "@/components/filter-bar";
import { Message } from "@/components/message";
import { Pagination } from "@/components/pagination";
import { ResultItem } from "@/components/result-item";
import { Unavailable } from "@/components/retry";
import { SiteHeader } from "@/components/site-header";
import { overview, search } from "@/lib/api";
import type { Dictionary as Text } from "@/lib/i18n";
import { getPreferences } from "@/lib/preferences";
import { parseFilters, searchHref, toParams, type Filters } from "@/lib/query";
import type { SearchResponse } from "@/lib/types";

type Props = PageProps<"/search">;

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { q } = parseFilters(await searchParams);
  return { title: q ? `${q} – BAŞARAN SEARCH` : "BAŞARAN SEARCH", robots: { index: false } };
}

export default async function SearchPage({ searchParams }: Props) {
  const filters = parseFilters(await searchParams);
  if (!filters.q) redirect("/");
  const [{ locale, t }, { data, failure }] = await Promise.all([
    getPreferences(),
    search(toParams(filters)),
  ]);
  const number = new Intl.NumberFormat(locale);

  return (
    <div className="mx-auto max-w-[84rem] px-5 pb-16 sm:px-8">
      <SiteHeader locale={locale} t={t} vertical="all" q={filters.q} />
      <main id="results" className="mt-6 max-w-[42rem] lg:ml-[13.5rem]">
        {data ? (
          <>
            <FilterBar filters={filters} data={data} locale={locale} />
            <p className="mt-6 text-faded" role="status">
              {countText(data, t, number)}
            </p>
            {data.correction && (
              <p className="mt-3 text-lg">
                {t.didYouMean}{" "}
                <Link
                  href={searchHref(filters, { q: data.correction })}
                  className="font-bold text-ink underline underline-offset-4"
                >
                  {data.correction}
                </Link>
              </p>
            )}
            {data.results.length > 0 ? (
              <>
                <h1 className="sr-only">{t.resultsFor(filters.q)}</h1>
                <ol className="mt-6 space-y-9">
                  {data.results.map((result) => (
                    <ResultItem key={result.url} result={result} locale={locale} />
                  ))}
                </ol>
                <Pagination filters={filters} pages={data.pages} t={t} />
              </>
            ) : (
              <NoResults filters={filters} t={t} />
            )}
          </>
        ) : (
          <Unavailable failure={failure} href={searchHref(filters, { page: filters.page })} t={t} />
        )}
      </main>
    </div>
  );
}

function countText(data: SearchResponse, t: Text, number: Intl.NumberFormat) {
  if (data.total === 0) return null;
  if (data.total === 1) return t.resultsOne;
  const count = number.format(data.total);
  return data.total_is_exact ? t.results(count) : t.resultsMany(count);
}

async function NoResults({ filters, t }: { filters: Filters; t: Text }) {
  const filtered = filters.host || filters.language || filters.period;
  const { data } = await overview();
  return (
    <Message title={t.noResults(filters.q)} text={filtered ? t.noResultsFilters : t.noResultsHelp}>
      {filtered ? (
        <Link
          href={searchHref({ ...filters, host: null, language: null, period: null })}
          className="inline-block rounded-full bg-ink px-5 py-2.5 font-bold text-on-ink"
        >
          {t.clearFilters}
        </Link>
      ) : (
        data &&
        data.hosts.length > 0 && (
          <>
            <h2 className="font-bold">{t.known}</h2>
            <ul className="mt-1 text-faded">
              {data.hosts.map((host) => (
                <li key={host.value}>{host.value}</li>
              ))}
            </ul>
          </>
        )
      )}
    </Message>
  );
}
