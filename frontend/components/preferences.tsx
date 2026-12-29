"use client";

import { useRouter } from "next/navigation";
import { dictionaries, type Locale } from "@/lib/i18n";

const YEAR = 365 * 24 * 3600;

function save(name: string, value: string) {
  document.cookie = `${name}=${value}; path=/; max-age=${YEAR}; samesite=lax`;
}

export function Preferences({ locale }: { locale: Locale }) {
  const t = dictionaries[locale];
  const router = useRouter();
  const button = "h-10 rounded-full text-sm text-faded hover:bg-glass hover:text-emulsion";

  function toggleTheme() {
    const root = document.documentElement;
    const dark = getComputedStyle(root).colorScheme === "dark";
    root.dataset.theme = dark ? "light" : "dark";
    save("theme", dark ? "light" : "dark");
  }

  function switchLanguage() {
    save("locale", locale === "tr" ? "en" : "tr");
    router.refresh();
  }

  return (
    <div className="flex items-center">
      <button type="button" onClick={switchLanguage} className={`${button} px-3`}>
        <span lang={locale === "tr" ? "en" : "tr"}>{t.switchLanguage}</span>
      </button>
      {/* Both icons are rendered and CSS shows one, so the server need not know the theme. */}
      <button type="button" onClick={toggleTheme} className={`${button} grid w-10 place-items-center`}>
        <span className="when-light">
          <svg viewBox="0 0 24 24" className="size-5" role="img" aria-label={t.toDark}>
            <path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z" fill="currentColor" />
          </svg>
        </span>
        <span className="when-dark">
          <svg viewBox="0 0 24 24" className="size-5" role="img" aria-label={t.toLight}>
            <circle cx="12" cy="12" r="4.5" fill="currentColor" />
            <path
              d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
        </span>
      </button>
    </div>
  );
}
