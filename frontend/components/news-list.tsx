import Link from "next/link";
import { news } from "@/lib/api";
import type { Dictionary, Locale } from "@/lib/i18n";
import { searchHref, TOPICS, toParams, type Filters } from "@/lib/query";
import { FilterBar } from "./filter-bar";
import { Message } from "./message";
import { Pagination } from "./pagination";
import { ResultItem } from "./result-item";
import { Unavailable } from "./retry";

type Props = { filters: Filters; locale: Locale; t: Dictionary };

/** Articles of one section, newest first, or a search among them. */
export async function NewsList({ filters, locale, t }: Props) {
  const params = toParams(filters);
  params.delete("topic");
  if (filters.vertical !== "news") params.set("section", filters.topic ?? filters.vertical);
  const { data, failure } = await news(params);
  if (!data) {
    return (
      <Unavailable failure={failure} href={searchHref(filters, { page: filters.page })} t={t} />
    );
  }
  const filtered =
    filters.q || filters.host || filters.language || filters.period || filters.country ||
    filters.sport || filters.transfer || filters.topic; // prettier-ignore
  const now = new Date();

  return (
    <>
      {filters.vertical === "sport" && (
        <SportChoice filters={filters} sports={data.sports.map(({ value }) => value)} t={t} />
      )}
      {filters.vertical === "markets" && <TopicChoice filters={filters} t={t} />}
      <FilterBar filters={filters} data={data} locale={locale} />
      {data.results.length > 0 ? (
        <>
          <ol className="mt-8 space-y-9">
            {data.results.map((result) => (
              <ResultItem key={result.url} result={result} locale={locale} now={now} />
            ))}
          </ol>
          <Pagination filters={filters} pages={data.pages} t={t} />
        </>
      ) : filtered ? (
        <Message title={filters.q ? t.noResults(filters.q) : t.newsEmpty} text={t.noResultsFilters}>
          <Link
            href={searchHref({ ...filters, ...NO_FILTERS })}
            className="inline-block rounded-full bg-ink px-5 py-2.5 font-bold text-on-ink"
          >
            {t.clearFilters}
          </Link>
        </Message>
      ) : (
        <Message title={t.newsEmpty} text={t.newsEmptyHelp} />
      )}
    </>
  );
}

const NO_FILTERS = {
  q: "", host: null, language: null, period: null, country: null, sport: null, transfer: false,
  topic: null,
}; // prettier-ignore

function SportChoice(props: { filters: Filters; sports: string[]; t: Dictionary }) {
  const { filters, sports, t } = props;
  const listed = filters.sport && !sports.includes(filters.sport) ? [filters.sport, ...sports] : sports;
  return (
    <ul className="mb-4 flex flex-wrap gap-2" aria-label={t.sport}>
      <Choice
        label={t.allSports}
        chosen={!filters.sport}
        href={searchHref(filters, { sport: null })}
      />
      <Choice
        label={t.transfers}
        chosen={filters.transfer}
        href={searchHref(filters, { transfer: !filters.transfer })}
      />
      {listed.map((sport) => (
        <Choice
          key={sport}
          label={t.sports[sport] ?? sport}
          chosen={filters.sport === sport}
          href={searchHref(filters, { sport })}
        />
      ))}
    </ul>
  );
}

function TopicChoice({ filters, t }: { filters: Filters; t: Dictionary }) {
  return (
    <ul className="mb-4 flex flex-wrap gap-2" aria-label={t.markets}>
      <Choice
        label={t.allTopics}
        chosen={!filters.topic}
        href={searchHref(filters, { topic: null })}
      />
      {TOPICS.map((topic) => (
        <Choice
          key={topic}
          label={t.topics[topic]}
          chosen={filters.topic === topic}
          href={searchHref(filters, { topic })}
        />
      ))}
    </ul>
  );
}

function Choice({ label, chosen, href }: { label: string; chosen: boolean; href: string }) {
  return (
    <li>
      <Link
        href={href}
        scroll={false}
        aria-current={chosen ? "true" : undefined}
        className={`block rounded-full border px-4 py-1.5 ${
          chosen ? "border-ink bg-tint font-semibold text-ink" : "border-rule hover:bg-glass"
        }`}
      >
        {label}
      </Link>
    </li>
  );
}
