import Link from "next/link";
import type { ReactNode } from "react";
import { Preferences } from "@/components/preferences";
import { SearchBox } from "@/components/search-box";
import { Wordmark } from "@/components/wordmark";
import { overview } from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";
import { getPreferences } from "@/lib/preferences";
import { PATHS, type Vertical } from "@/lib/query";
import type { Overview } from "@/lib/types";

export default async function Home() {
  const [{ locale, t }, { data }] = await Promise.all([getPreferences(), overview()]);
  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr_auto]">
      <header className="flex justify-end px-4 py-3">
        <Preferences locale={locale} />
      </header>
      <main className="mx-auto flex w-full max-w-[38rem] flex-col items-center px-5 pt-[13vh]">
        <h1>
          <Wordmark className="text-[clamp(1.75rem,8.2vw,3.5rem)]" />
        </h1>
        <div className="mt-9 w-full">
          <SearchBox locale={locale} autoFocus />
        </div>
        <nav aria-label={t.sections} className="mt-9 grid grid-cols-5 gap-0 sm:gap-2">
          {SHORTCUTS.map(({ vertical, icon }) => (
            <Link
              key={vertical}
              href={PATHS[vertical]}
              className="flex w-[4.4rem] flex-col items-center gap-2 rounded-xl py-3 text-center text-sm leading-tight hover:bg-glass sm:w-28"
            >
              <span className="grid size-12 place-items-center rounded-full bg-glass text-ink">
                <svg viewBox="0 0 24 24" aria-hidden className="size-6">
                  <g
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    {icon}
                  </g>
                </svg>
              </span>
              {t[vertical]}
            </Link>
          ))}
        </nav>
      </main>
      <footer className="mt-10 bg-glass px-5 py-3.5 text-center text-sm text-faded">
        {footer(data, t, new Intl.NumberFormat(locale))}
      </footer>
    </div>
  );
}

const SHORTCUTS: { vertical: Vertical; icon: ReactNode }[] = [
  {
    vertical: "images",
    icon: (
      <>
        <rect x="3.5" y="5" width="17" height="14" rx="2" />
        <path d="m4 16.5 4.5-4.5 4 4 2.5-2.5 5 4.5" />
        <circle cx="15.5" cy="9.5" r="1" />
      </>
    ),
  },
  {
    vertical: "news",
    icon: <path d="M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7.5 9h6M7.5 12.5h6M7.5 16h4" />,
  },
  {
    vertical: "sport",
    icon: (
      <>
        <circle cx="12" cy="12" r="8.5" />
        <path d="m12 8 3.7 2.7-1.4 4.300H9.700l-1.4-4.300zM12 8V3.600M15.7 10.700l4.3-1M14.3 15l2.5 3.700M9.7 15l-2.5 3.700M8.3 10.700l-4.3-1" />
      </>
    ),
  },
  {
    vertical: "finance",
    icon: (
      <>
        <ellipse cx="12" cy="7" rx="7" ry="3" />
        <path d="M5 7v5c0 1.660 3.130 3 7 3s7-1.340 7-3V7M5 12v5c0 1.660 3.130 3 7 3s7-1.340 7-3v-5" />
      </>
    ),
  },
  { vertical: "markets", icon: <path d="M4 4v16h16M7.5 15l3.5-4 3 2.5L19.5 7M15.5 7h4v4" /> },
];

/** The API lists at most 12 sites. */
function footer(data: Overview | undefined, t: Dictionary, number: Intl.NumberFormat): string {
  if (!data) return t.unavailableHelp;
  if (data.documents === 0) return t.emptyIndex;
  const pages = number.format(data.documents);
  if (data.hosts.length === 1) return t.indexedOne(pages);
  return t.indexed(pages, data.hosts.length >= 12 ? "12+" : String(data.hosts.length));
}
