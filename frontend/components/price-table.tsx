import Link from "next/link";
import { formatPrice, priceName } from "@/lib/format";
import type { Dictionary, Locale } from "@/lib/i18n";
import type { Range } from "@/lib/markets";
import type { Price } from "@/lib/types";

type Props = {
  title: string;
  prices: Price[];
  path: string;
  chosen: string;
  range: Range;
  locale: Locale;
  t: Dictionary;
};

export function PriceTable({ title, prices, path, chosen, range, locale, t }: Props) {
  const onePrice = prices.every((price) => price.buying === price.selling);
  return (
    <table className="w-full border-collapse">
      <caption className="pb-2 text-left text-xl font-bold">{title}</caption>
      <thead className="text-sm text-faded">
        <tr className="border-b-2 border-rule">
          <th scope="col" className="py-1.5 text-left font-medium">
            <span className="sr-only">{title}</span>
          </th>
          <th
            scope="col"
            className={`hidden py-1.5 text-right font-medium ${onePrice ? "" : "sm:table-cell"}`}
          >
            {t.buying}
          </th>
          <th scope="col" className="py-1.5 text-right font-medium">
            {t.selling}
          </th>
          <th scope="col" className="py-1.5 text-right font-medium">
            {t.change}
          </th>
        </tr>
      </thead>
      <tbody>
        {prices.map((price) => {
          const current = price.symbol === chosen;
          return (
            <tr key={price.symbol} className="border-b border-rule">
              <th scope="row" className="py-2.5 pr-3 text-left font-medium">
                <Link
                  href={`${path}?${new URLSearchParams({ symbol: price.symbol, range }).toString()}`}
                  scroll={false}
                  aria-current={current ? "true" : undefined}
                  className={`text-ink hover:underline ${current ? "font-bold underline underline-offset-4" : ""}`}
                >
                  {priceName(price, locale, t)}
                </Link>
                {price.kind !== "metal" && (
                  <span className="ml-1.5 text-sm text-faded">{price.symbol}</span>
                )}
              </th>
              <td className={`hidden py-2.5 text-right ${onePrice ? "" : "sm:table-cell"}`}>
                {formatPrice(price.buying, price.kind, locale)}
              </td>
              <td className="py-2.5 pl-3 text-right font-semibold">
                {formatPrice(price.selling, price.kind, locale)}
              </td>
              <td className="py-2.5 pl-3 text-right whitespace-nowrap">
                <Change percent={price.change_percent} locale={locale} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Direction is given by the sign and the arrow too, not only by color. */
export function Change({ percent, locale }: { percent: number | null; locale: Locale }) {
  if (percent === null) return <span className="text-faded">–</span>;
  const text = new Intl.NumberFormat(locale, {
    style: "percent",
    minimumFractionDigits: 2,
    signDisplay: "exceptZero",
  }).format(percent / 100);
  if (percent === 0) return <span className="text-faded">{text}</span>;
  return (
    <span className={percent > 0 ? "text-rise" : "text-fall"}>
      <span aria-hidden>{percent > 0 ? "▲" : "▼"}</span> {text}
    </span>
  );
}
