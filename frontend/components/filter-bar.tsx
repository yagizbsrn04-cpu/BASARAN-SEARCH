"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";
import { dictionaries, type Locale } from "@/lib/i18n";
import { regionName } from "@/lib/format";
import { PERIODS, searchHref, type Filters } from "@/lib/query";
import type { Bucket, SearchResponse } from "@/lib/types";

type Props = {
  filters: Filters;
  data: Pick<SearchResponse, "hosts" | "languages" | "countries">;
  locale: Locale;
};

export function FilterBar({ filters, data, locale }: Props) {
  const t = dictionaries[locale];
  const router = useRouter();
  const [pending, start] = useTransition();
  const number = new Intl.NumberFormat(locale);
  const names = new Intl.DisplayNames(locale, { type: "language" });
  const regions = new Intl.DisplayNames(locale, { type: "region" });
  const isNews = filters.vertical !== "all";

  const change = (name: "host" | "language" | "period" | "sort" | "country") => (value: string) =>
    start(() => router.push(searchHref(filters, { [name]: value || null })));
  const options = (buckets: Bucket[], chosen: string | null, label = (value: string) => value) => {
    const listed = buckets.map(
      ({ value, count }) => [value, `${label(value)} (${number.format(count)})`] as const,
    );
    const missing = chosen && !buckets.some(({ value }) => value === chosen);
    return missing ? [[chosen, label(chosen)] as const, ...listed] : listed;
  };

  return (
    <div className="flex flex-wrap gap-2" aria-busy={pending}>
      {isNews && (
        <Choice
          label={t.country}
          value={filters.country}
          onChange={change("country")}
          options={[
            ["", t.allCountries],
            ...options(data.countries, filters.country, (code) => regionName(regions, code)),
          ]}
        />
      )}
      <Choice
        label={t.site}
        value={filters.host}
        onChange={change("host")}
        options={[["", t.allSites], ...options(data.hosts, filters.host)]}
      />
      <Choice
        label={t.published}
        value={filters.period}
        onChange={change("period")}
        options={[["", t.anyTime], ...PERIODS.map((period) => [period, t[period]] as const)]}
      />
      <Choice
        label={t.language}
        value={filters.language}
        onChange={change("language")}
        options={[
          ["", t.allLanguages],
          ...options(data.languages, filters.language, (code) => names.of(code) ?? code),
        ]}
      />
      {/* A list without words is always in order of time. */}
      {filters.q && (
        <Choice
          label={t.sort}
          value={filters.sort}
          onChange={change("sort")}
          options={[
            ["", t.relevance],
            ["newest", t.newest],
          ]}
        />
      )}
    </div>
  );
}

function Choice(props: {
  label: string;
  value: string | null;
  options: (readonly [string, string])[];
  onChange: (value: string) => void;
}) {
  return (
    <select
      aria-label={props.label}
      value={props.value ?? ""}
      onChange={(event) => props.onChange(event.target.value)}
      className={`h-10 max-w-44 rounded-full border bg-plate px-3 text-sm ${
        props.value ? "border-ink bg-tint font-semibold text-ink" : "border-rule text-faded hover:bg-glass"
      }`}
    >
      {props.options.map(([value, text]) => (
        <option key={value} value={value}>
          {text}
        </option>
      ))}
    </select>
  );
}
