/** What the user typed into the address bar: an address, or words to search for. */

const HOST = /^(localhost|(\d{1,3}\.){3}\d{1,3}|([\p{L}\p{N}-]+\.)+[\p{L}]{2,})(:\d{1,5})?([/?#].*)?$/u;

export function isWebUrl(url) {
  try {
    return ["http:", "https:"].includes(new URL(url).protocol);
  } catch {
    return false;
  }
}

/** Returns the URL to open, or null for empty input. */
export function resolveInput(input, home) {
  const text = input.trim();
  if (!text) return null;
  if (/^https?:\/\//i.test(text) && isWebUrl(text)) return new URL(text).href;
  if (!/\s/.test(text) && HOST.test(text)) {
    const local = /^(localhost|127\.|192\.168\.|10\.)/i.test(text);
    const url = `${local ? "http" : "https"}://${text}`;
    if (isWebUrl(url)) return new URL(url).href;
  }
  return searchUrl(text, home);
}

export function searchUrl(text, home) {
  return `${new URL("/search", home)}?${new URLSearchParams({ q: text })}`;
}

/** The address as the bar shows it. The home page has an empty bar, ready to type. */
export function displayUrl(url, home) {
  if (!isWebUrl(url)) return "";
  const { origin, pathname, search } = new URL(url);
  if (origin === new URL(home).origin && pathname === "/" && !search) return "";
  return url;
}
