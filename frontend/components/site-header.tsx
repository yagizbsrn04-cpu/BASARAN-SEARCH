import Link from "next/link";
import type { Dictionary, Locale } from "@/lib/i18n";
import { sectionHref, VERTICALS, type Vertical } from "@/lib/query";
import { Preferences } from "./preferences";
import { SearchBox } from "./search-box";
import { Wordmark } from "./wordmark";

type Props = { locale: Locale; t: Dictionary; vertical: Vertical; q: string };

export function SiteHeader({ locale, t, vertical, q }: Props) {
  return (
    <>
      <a href="#results" className="sr-only focus:not-sr-only">
        {t.skip}
      </a>
      <header className="-mx-5 border-b border-rule px-5 pt-5 sm:-mx-8 sm:px-8">
        <div className="grid grid-cols-[1fr_auto] items-center gap-x-8 gap-y-3 lg:grid-cols-[11.5rem_minmax(0,42rem)_1fr]">
          <Link href="/" className="rounded-sm">
            <Wordmark className="text-[1.15rem]" />
          </Link>
          <div className="order-3 col-span-2 lg:order-none lg:col-span-1">
            <SearchBox key={`${vertical} ${q}`} locale={locale} initial={q} vertical={vertical} />
          </div>
          <div className="justify-self-end">
            <Preferences locale={locale} />
          </div>
          <nav
            aria-label={t.sections}
            className="order-4 col-span-2 flex min-w-0 overflow-x-auto lg:col-start-2"
          >
            {VERTICALS.map((item) => (
              <Link
                key={item}
                href={sectionHref(item, q)}
                aria-current={item === vertical ? "page" : undefined}
                className={`border-b-[3px] px-3 py-2.5 text-[0.95rem] whitespace-nowrap ${
                  item === vertical
                    ? "border-ink font-semibold text-ink"
                    : "border-transparent text-faded hover:text-emulsion"
                }`}
              >
                {t[item]}
              </Link>
            ))}
          </nav>
        </div>
      </header>
    </>
  );
}
