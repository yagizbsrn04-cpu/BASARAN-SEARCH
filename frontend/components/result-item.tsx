import type { Locale } from "@/lib/i18n";
import { regionName, relativeTime } from "@/lib/format";
import { breadcrumb, safeUrl } from "@/lib/query";
import type { Result, Segment } from "@/lib/types";

type Props = { result: Result; locale: Locale; now?: Date };

/** With `now` it is a news item, which shows its age and country. */
export function ResultItem({ result, locale, now }: Props) {
  const url = safeUrl(result.url);
  if (!url) return null;
  const site = result.host.replace(/^www\./, "");
  const date = result.published_at ? new Date(result.published_at) : null;
  return (
    <li lang={result.language ?? undefined}>
      <a href={url} className="group block rounded-sm" rel="noreferrer">
        <span className="flex items-center gap-3">
          {/* No favicons: loading them would tell every listed site about the search. */}
          <span
            aria-hidden
            className="grid size-7 shrink-0 place-items-center rounded-full bg-glass text-sm font-bold text-faded"
          >
            {site.charAt(0).toUpperCase()}
          </span>
          <span className="min-w-0 text-sm leading-snug">
            <span className="block truncate">{site}</span>
            <span className="block truncate text-faded">
              {now
                ? result.country &&
                  regionName(new Intl.DisplayNames(locale, { type: "region" }), result.country)
                : breadcrumb(url)}
            </span>
          </span>
        </span>
        <h2 className="mt-1.5 text-xl leading-snug font-medium text-ink break-words group-hover:underline group-hover:underline-offset-4">
          {result.title.map((segment) => segment.text).join("")}
        </h2>
      </a>
      <p className="mt-1 leading-normal break-words">
        {date && (
          <time dateTime={result.published_at ?? undefined} className="mr-2 text-faded">
            {now
              ? relativeTime(date, now, locale)
              : date.toLocaleDateString(locale, { dateStyle: "medium", timeZone: "UTC" })}
          </time>
        )}
        <Marked segments={result.snippet} />
      </p>
    </li>
  );
}

function Marked({ segments }: { segments: Segment[] }) {
  return segments.map((segment, index) =>
    segment.match ? <mark key={index}>{segment.text}</mark> : segment.text,
  );
}
