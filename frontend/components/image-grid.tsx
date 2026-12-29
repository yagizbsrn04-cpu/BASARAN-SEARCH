"use client";

import { useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { dictionaries, type Locale } from "@/lib/i18n";
import { safeUrl } from "@/lib/query";
import type { FoundImage } from "@/lib/types";

/** Rows of equal height. Without scripts, a picture leads to the page that it comes from. */
export function ImageGrid({ images, locale }: { images: FoundImage[]; locale: Locale }) {
  const t = dictionaries[locale];
  const dialog = useRef<HTMLDialogElement>(null);
  const [broken, setBroken] = useState<ReadonlySet<string>>(new Set());
  const [current, setCurrent] = useState<string | null>(null);

  const shown = images.filter(
    ({ url, page_url }) => safeUrl(url) && safeUrl(page_url) && !broken.has(url),
  );
  const index = shown.findIndex(({ url }) => url === current);
  const open = shown[index];
  const hide = (url: string) => setBroken((known) => new Set(known).add(url));

  function show(event: MouseEvent, url: string) {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return; // a new tab was asked for
    event.preventDefault();
    setCurrent(url);
    dialog.current?.showModal();
  }
  const move = (step: number) =>
    setCurrent(shown[(index + step + shown.length) % shown.length]?.url ?? null);
  function onKey(event: KeyboardEvent) {
    if (event.key === "ArrowRight") move(1);
    if (event.key === "ArrowLeft") move(-1);
  }

  const round = "grid size-11 shrink-0 place-items-center rounded-full bg-glass text-xl hover:bg-tint";
  return (
    <>
      <ul className="flex flex-wrap gap-x-3 gap-y-5 after:grow-[99] after:content-['']">
        {shown.map((image) => (
          <li key={image.url} className="max-w-full min-w-32 grow">
            <a
              href={image.page_url}
              rel="noreferrer"
              onClick={(event) => show(event, image.url)}
              className="group block rounded-lg"
            >
              {/* The size is that of a page elsewhere, so Next.js has nothing to optimize here. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                // An image that failed before React started sends no event any more.
                ref={(node) => {
                  if (node?.complete && node.naturalWidth === 0) hide(image.url);
                }}
                onError={() => hide(image.url)}
                src={image.url}
                alt={image.title}
                width={image.width ?? undefined}
                height={image.height ?? undefined}
                loading="lazy"
                decoding="async"
                referrerPolicy="no-referrer"
                className="h-36 w-auto min-w-full rounded-lg bg-glass object-cover sm:h-48"
              />
              {/* Zero width: a long title must not make its picture wider. */}
              <span className="mt-1.5 block w-0 min-w-full text-sm leading-snug">
                <span aria-hidden className="block truncate group-hover:underline">
                  {image.title}
                </span>
                <span className="block truncate text-faded">{image.host}</span>
              </span>
            </a>
          </li>
        ))}
      </ul>
      <dialog
        ref={dialog}
        aria-label={open?.title}
        onKeyDown={onKey}
        onClose={() => setCurrent(null)}
        onClick={(event) => event.target === dialog.current && dialog.current.close()}
        className="m-auto w-[min(64rem,calc(100vw-1.5rem))] rounded-2xl bg-plate p-0 text-emulsion backdrop:bg-black/70"
      >
        {open && (
          <div className="p-4 sm:p-6">
            <div className="flex items-center justify-end gap-2">
              <button type="button" onClick={() => move(-1)} aria-label={t.previous} className={round}>
                <span aria-hidden>‹</span>
              </button>
              <button type="button" onClick={() => move(1)} aria-label={t.next} className={round}>
                <span aria-hidden>›</span>
              </button>
              <button
                type="button"
                onClick={() => dialog.current?.close()}
                aria-label={t.close}
                className={round}
              >
                <span aria-hidden>×</span>
              </button>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={open.url}
              alt={open.title}
              referrerPolicy="no-referrer"
              className="mx-auto mt-3 h-[58dvh] w-full object-contain"
            />
            <div className="mt-4 flex flex-wrap items-end justify-between gap-4">
              <div className="min-w-0 flex-1 basis-64">
                <h2 className="text-lg leading-snug font-semibold break-words">{open.title}</h2>
                <p className="mt-0.5 text-sm break-words text-faded">
                  {open.credit ? `${open.host}: ${open.credit}` : open.host}
                </p>
              </div>
              <a
                href={open.page_url}
                rel="noreferrer"
                className="rounded-full bg-ink px-5 py-2.5 font-bold text-on-ink"
              >
                {t.visit}
              </a>
            </div>
          </div>
        )}
      </dialog>
    </>
  );
}
