import Link from "next/link";
import { priceHistory, prices } from "@/lib/api";
import { formatPrice, priceName, relativeTime } from "@/lib/format";
import type { Dictionary, Locale } from "@/lib/i18n";
import { PATHS } from "@/lib/query";
import { RANGES, type Range } from "@/lib/markets";
import { AutoRefresh } from "./auto-refresh";
import { Message } from "./message";
import { PriceChart } from "./price-chart";
import { Change, PriceTable } from "./price-table";

type Props = { section: "finance" | "markets"; symbol: string; range: Range; locale: Locale; t: Dictionary };

/** Prices with a chart: currencies and metals in finance, cryptocurrencies in markets. */
export async function Markets({ section, symbol, range, locale, t }: Props) {
  const answer = await prices();
  const path = PATHS[section];
  const data = answer.data?.filter(({ kind }) => (kind === "crypto") === (section === "markets"));
  const chosen = data?.find((price) => price.symbol === symbol) ?? data?.[0];
  if (!data || !chosen) {
    return <Message title={t.pricesUnavailable} text={t.pricesUnavailableHelp} />;
  }
  const { data: points } = await priceHistory(chosen.symbol, range);
  const name = priceName(chosen, locale, t);
  const table = { path, chosen: chosen.symbol, range, locale, t };

  return (
    <div>
      <AutoRefresh seconds={60} />
      <section aria-labelledby="chosen" className="max-w-[45rem]">
        <h1 id="chosen" className="text-xl font-bold">
          {name}
        </h1>
        <p className="mt-1 flex flex-wrap items-baseline gap-x-4">
          <span className="text-4xl font-bold tracking-tight">
            {formatPrice(chosen.selling, chosen.kind, locale)} TL
          </span>
          <span className="text-lg">
            <Change percent={chosen.change_percent} locale={locale} />
          </span>
        </p>
        <p className="mt-1 text-faded">
          {chosen.kind === "crypto" ? "CoinGecko" : t[chosen.source]}, {relativeTime(new Date(chosen.at), new Date(), locale)}
        </p>
        <nav aria-label={t.range} className="mt-5 mb-2 flex flex-wrap gap-2">
          {RANGES.map((option) => (
            <Link
              key={option}
              href={`${path}?${new URLSearchParams({ symbol: chosen.symbol, range: option }).toString()}`}
              scroll={false}
              aria-current={option === range ? "true" : undefined}
              className={`rounded-full border px-4 py-1.5 ${
                option === range ? "border-ink bg-tint font-semibold text-ink" : "border-rule hover:bg-glass"
              }`}
            >
              {t.ranges[option]}
            </Link>
          ))}
        </nav>
        <PriceChart
          key={`${chosen.symbol} ${range}`}
          points={points ?? []}
          name={name}
          kind={chosen.kind}
          range={range}
          locale={locale}
        />
      </section>
      {section === "markets" ? (
        <div className="mt-10 max-w-[45rem]">
          <PriceTable title={t.coins} prices={data} {...table} />
        </div>
      ) : (
      <div className="mt-10 grid items-start gap-x-14 gap-y-10 lg:grid-cols-2">
        <PriceTable
          title={t.currencies}
          prices={data.filter((price) => price.kind === "currency")}
          {...table}
        />
        <PriceTable
          title={t.metals}
          prices={data.filter((price) => price.kind === "metal")}
          {...table}
        />
      </div>
      )}
      <p className="mt-6 max-w-prose text-sm text-faded">
        {section === "markets" ? t.coinDisclaimer : t.disclaimer}
      </p>
    </div>
  );
}
