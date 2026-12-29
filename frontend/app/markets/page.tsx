import type { Metadata } from "next";
import { Markets } from "@/components/markets";
import { NewsList } from "@/components/news-list";
import { SiteHeader } from "@/components/site-header";
import { parseRange } from "@/lib/markets";
import { getPreferences } from "@/lib/preferences";
import { parseFilters } from "@/lib/query";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getPreferences();
  return { title: `${t.markets} – BAŞARAN SEARCH` };
}

export default async function MarketsPage({ searchParams }: PageProps<"/markets">) {
  const [raw, { locale, t }] = await Promise.all([searchParams, getPreferences()]);
  const filters = parseFilters(raw, "markets");
  // While someone searches or turns pages, the articles are what they want to see.
  const browsing = !filters.q && !filters.topic && filters.page === 1;
  return (
    <div className="mx-auto max-w-[84rem] px-5 pb-16 sm:px-8">
      <SiteHeader locale={locale} t={t} vertical="markets" q={filters.q} />
      <main id="results" className="mt-8 lg:ml-[13.5rem]">
        {browsing && (
          <Markets
            section="markets"
            symbol={typeof raw.symbol === "string" ? raw.symbol : "BTC"}
            range={parseRange(raw.range)}
            locale={locale}
            t={t}
          />
        )}
        <section className={`max-w-[42rem] ${browsing ? "mt-14" : ""}`}>
          {browsing ? (
            <h2 className="mb-4 text-2xl font-bold tracking-tight">{t.marketNews}</h2>
          ) : (
            <h1 className="sr-only">{t.marketNews}</h1>
          )}
          <NewsList filters={filters} locale={locale} t={t} />
        </section>
      </main>
    </div>
  );
}
