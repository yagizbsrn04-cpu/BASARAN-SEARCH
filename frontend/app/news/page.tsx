import type { Metadata } from "next";
import { NewsList } from "@/components/news-list";
import { SiteHeader } from "@/components/site-header";
import { getPreferences } from "@/lib/preferences";
import { parseFilters } from "@/lib/query";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getPreferences();
  return { title: `${t.news} – BAŞARAN SEARCH` };
}

export default async function NewsPage({ searchParams }: PageProps<"/news">) {
  const [filters, { locale, t }] = await Promise.all([
    searchParams.then((raw) => parseFilters(raw, "news")),
    getPreferences(),
  ]);
  return (
    <div className="mx-auto max-w-[84rem] px-5 pb-16 sm:px-8">
      <SiteHeader locale={locale} t={t} vertical="news" q={filters.q} />
      <main id="results" className="mt-6 max-w-[42rem] lg:ml-[13.5rem]">
        <h1 className="sr-only">{t.news}</h1>
        <NewsList filters={filters} locale={locale} t={t} />
      </main>
    </div>
  );
}
