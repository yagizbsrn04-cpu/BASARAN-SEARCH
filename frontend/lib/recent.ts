/** Recent searches. They stay in this browser and are never sent anywhere. */
const KEY = "recent-searches";
const LIMIT = 6;
const NONE: string[] = [];

const listeners = new Set<() => void>();
let cached: { raw: string | null; list: string[] } = { raw: null, list: NONE };

function read(): string[] {
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(KEY);
  } catch {
    return NONE; // storage is blocked
  }
  // The same array for the same content, as useSyncExternalStore requires.
  if (raw !== cached.raw) cached = { raw, list: parse(raw) };
  return cached.list;
}

export function parse(raw: string | null): string[] {
  try {
    const value: unknown = JSON.parse(raw ?? "[]");
    if (!Array.isArray(value)) return NONE;
    return value.filter((item): item is string => typeof item === "string").slice(0, LIMIT);
  } catch {
    return NONE;
  }
}

export function added(list: string[], query: string): string[] {
  const same = (item: string) => item.toLowerCase() === query.toLowerCase();
  return [query, ...list.filter((item) => !same(item))].slice(0, LIMIT);
}

function write(list: string[]) {
  try {
    if (list.length) localStorage.setItem(KEY, JSON.stringify(list));
    else localStorage.removeItem(KEY);
  } catch {
    return;
  }
  listeners.forEach((listener) => listener());
}

export const recent = {
  read,
  readOnServer: () => NONE,
  add: (query: string) => write(added(read(), query)),
  clear: () => write([]),
  subscribe(listener: () => void) {
    listeners.add(listener);
    window.addEventListener("storage", listener); // changes in other tabs
    return () => {
      listeners.delete(listener);
      window.removeEventListener("storage", listener);
    };
  },
};
