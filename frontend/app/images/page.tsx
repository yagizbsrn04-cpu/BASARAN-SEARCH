import type { Metadata } from "next";
import Link from "next/link";
import { ImageGrid } from "@/components/image-grid";
import { Message } from "@/components/message";
import { Unavailable } from "@/components/retry";
import { SiteHeader } from "@/components/site-header";
import { images } from "@/lib/api";
import { getPreferences } from "@/lib/preferences";
import { parseFilters, searchHref } from "@/lib/query";

type Props = PageProps<"/images">;

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const [{ t }, { q }] = await Promise.all([getPreferences(), searchParams.then(parse)]);
  return { title: `${q ? `${q} – ` : ""}${t.images} – BAŞARAN SEARCH`, robots: { index: false } };
}

const parse = (raw: Awaited<Props["searchParams"]>) => parseFilters(raw, "images");

export default async function ImagesPage({ searchParams }: Props) {
  const [filters, { locale, t }] = await Promise.all([searchParams.then(parse), getPreferences()]);
  const { q, page } = filters;
  const answer = q ? await images(q, page, locale) : null;
  const step = "inline-block rounded-full px-5 py-2.5 font-bold";
  return (
    <div className="mx-auto max-w-[112rem] px-5 pb-16 sm:px-8">
      <SiteHeader locale={locale} t={t} vertical="images" q={q} />
      <main id="results" className="mt-6">
        {!answer ? (
          <Message title={t.imagesStart} text={t.imagesStartHelp} />
        ) : !answer.data ? (
          <Unavailable failure={answer.failure} href={searchHref(filters, { page })} t={t} />
        ) : answer.data.images.length === 0 ? (
          <Message title={t.noImages(q)} text={t.noImagesHelp} />
        ) : (
          <>
            <h1 className="sr-only">{t.imagesFor(q)}</h1>
            <ImageGrid key={`${q} ${page}`} images={answer.data.images} locale={locale} />
            <nav aria-label={t.pagination} className="mt-10 flex justify-center gap-3">
              {page > 1 && (
                <Link
                  rel="prev"
                  href={searchHref(filters, { page: page - 1 })}
                  className={`${step} text-ink hover:bg-glass`}
                >
                  {t.previous}
                </Link>
              )}
              {answer.data.more && (
                <Link
                  rel="next"
                  href={searchHref(filters, { page: page + 1 })}
                  className={`${step} bg-ink text-on-ink`}
                >
                  {t.moreImages}
                </Link>
              )}
            </nav>
            <p className="mx-auto mt-8 max-w-prose text-center text-sm text-faded">{t.imagesNote}</p>
          </>
        )}
      </main>
    </div>
  );
}
