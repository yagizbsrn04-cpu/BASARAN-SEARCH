"use client";

import Form from "next/form";
import { useRouter } from "next/navigation";
import {
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { dictionaries, type Locale } from "@/lib/i18n";
import { MAX_QUERY, PATHS, sectionHref, type Vertical } from "@/lib/query";
import { recent } from "@/lib/recent";

const DEBOUNCE_MS = 150;

type Props = { locale: Locale; initial?: string; vertical?: Vertical; autoFocus?: boolean };

/** Suggestions while typing. With an empty box, the recent searches of this browser. */
export function SearchBox({ locale, initial = "", vertical = "all", autoFocus = false }: Props) {
  const t = dictionaries[locale];
  const router = useRouter();
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(initial);
  const [typed, setTyped] = useState(initial);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const suggestions = useSuggestions(open ? typed : "");
  const searches = useSyncExternalStore(recent.subscribe, recent.read, recent.readOnServer);

  const showRecent = !typed.trim();
  const items = showRecent ? searches : suggestions;
  const expanded = open && items.length > 0;

  function go(query: string) {
    const q = query.trim();
    if (!q) return input.current?.focus();
    recent.add(q);
    setOpen(false);
    router.push(sectionHref(vertical, q));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    go(value);
  }

  function move(event: KeyboardEvent) {
    if (event.key === "Escape") return setOpen(false);
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    if (!expanded) return setOpen(true);
    // One extra position stands for the text as it was typed.
    const positions = items.length + 1;
    const step = event.key === "ArrowDown" ? 1 : -1;
    const next = ((active + 1 + step + positions) % positions) - 1;
    setActive(next);
    setValue(items[next] ?? typed);
  }

  return (
    // The list grows out of the box and covers the page instead of pushing it down.
    <div className="relative h-[3.25rem]">
      <div
        // Before blur would close the list.
        onPointerDown={(event) => {
          if (event.target !== input.current) event.preventDefault();
        }}
        className={`absolute inset-x-0 top-0 z-20 overflow-hidden rounded-[1.65rem] border bg-plate focus-within:outline-2 focus-within:outline-ink ${
          expanded
            ? "border-transparent shadow-[0_6px_24px_rgb(0_0_0/0.22)]"
            : "border-rule hover:shadow-[0_2px_10px_rgb(0_0_0/0.14)]"
        }`}
      >
        <Form
          action={PATHS[vertical]}
          role="search"
          onSubmit={submit}
          className="flex h-[3.125rem] items-center"
        >
          <input
            ref={input}
            type="search"
            name="q"
            required
            maxLength={MAX_QUERY}
            autoFocus={autoFocus}
            autoComplete="off"
            enterKeyHint="search"
            role="combobox"
            aria-label={t.searchLabel}
            aria-expanded={expanded}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={expanded && active >= 0 ? `${listId}-${active}` : undefined}
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
              setTyped(event.target.value);
              setActive(-1);
              setOpen(true);
            }}
            onClick={() => setOpen(true)}
            onKeyDown={move}
            onBlur={() => setOpen(false)}
            className="h-full min-w-0 flex-1 bg-transparent pr-2 pl-5 text-[1.05rem] outline-none focus-visible:outline-none"
          />
          {value && (
            <button
              type="button"
              aria-label={t.clear}
              onClick={() => {
                setValue("");
                setTyped("");
                setActive(-1);
                input.current?.focus();
              }}
              className="grid size-10 place-items-center rounded-full text-faded hover:bg-glass"
            >
              <svg viewBox="0 0 16 16" className="size-3.5" aria-hidden>
                <path d="M2 2l12 12M14 2L2 14" stroke="currentColor" strokeWidth="2" />
              </svg>
            </button>
          )}
          <button
            type="submit"
            aria-label={t.search}
            className="mr-1 grid size-11 place-items-center rounded-full text-ink hover:bg-glass"
          >
            <Lens />
          </button>
        </Form>
        <div hidden={!expanded} className="border-t border-rule pt-1.5 pb-3">
          <ul id={listId} role="listbox" aria-label={showRecent ? t.recent : t.suggestions}>
            {items.map((item, index) => (
              <li
                key={item}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={index === active}
                onClick={() => go(item)}
                className="flex cursor-pointer items-center gap-3.5 px-5 py-2 hover:bg-glass aria-selected:bg-glass"
              >
                <span className="shrink-0 text-faded">{showRecent ? <Clock /> : <Lens small />}</span>
                <span className="truncate">{item}</span>
              </li>
            ))}
          </ul>
          {showRecent && searches.length > 0 && (
            <button
              type="button"
              onClick={recent.clear}
              className="mt-1 ml-5 text-sm text-faded underline-offset-4 hover:underline"
            >
              {t.clearRecent}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function Lens({ small = false }: { small?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={small ? "size-4" : "size-5"}>
      <g fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
        <circle cx="10.5" cy="10.5" r="6.5" />
        <path d="m15.5 15.5 5 5" />
      </g>
    </svg>
  );
}

function Clock() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className="size-4">
      <g fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3.5 2" />
      </g>
    </svg>
  );
}

function useSuggestions(typed: string): string[] {
  const [found, setFound] = useState<{ q: string; items: string[] }>({ q: "", items: [] });
  const q = typed.trim();
  useEffect(() => {
    if (q.length < 2) return;
    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const address = `/api/suggest?${new URLSearchParams({ q }).toString()}`;
        const response = await fetch(address, { signal: abort.signal });
        const { suggestions } = (await response.json()) as { suggestions: string[] };
        setFound({ q, items: suggestions });
      } catch {
        // Aborted by the next key, or offline. Searching works without suggestions.
      }
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [q]);
  // While a longer text is loading, the previous list stays instead of flickering.
  return q.length >= 2 && q.startsWith(found.q) ? found.items : [];
}
