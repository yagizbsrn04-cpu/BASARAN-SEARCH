import Link from "next/link";
import type { dictionaries } from "@/lib/i18n";
import { pageWindow, searchHref, type Filters } from "@/lib/query";

type Props = { filters: Filters; pages: number; t: (typeof dictionaries)["en"] };

export function Pagination({ filters, pages, t }: Props) {
  if (pages <= 1) return null;
  const { page } = filters;
  const step = "rounded-full px-4 py-2 font-semibold text-ink hover:bg-glass";
  return (
    <nav aria-label={t.pagination} className="mt-14 flex flex-wrap items-center gap-1">
      {page > 1 && (
        <Link rel="prev" href={searchHref(filters, { page: page - 1 })} className={step}>
          {t.previous}
        </Link>
      )}
      {pageWindow(page, pages).map((number) =>
        number === page ? (
          <span
            key={number}
            aria-current="page"
            className="grid size-11 place-items-center rounded-full bg-ink font-bold text-on-ink"
          >
            {number}
          </span>
        ) : (
          <Link
            key={number}
            href={searchHref(filters, { page: number })}
            aria-label={t.page(number)}
            className="grid size-11 place-items-center rounded-full hover:bg-glass"
          >
            {number}
          </Link>
        ),
      )}
      {page < pages && (
        <Link rel="next" href={searchHref(filters, { page: page + 1 })} className={step}>
          {t.next}
        </Link>
      )}
    </nav>
  );
}
