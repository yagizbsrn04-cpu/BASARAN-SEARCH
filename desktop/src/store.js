import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

const MAX_HISTORY = 5_000;
const EMPTY = { bookmarks: [], history: [], bounds: null };

/** Bookmarks, history and window size in one JSON file. Private tabs never reach this class. */
export class Store {
  #timer = null;

  constructor(file) {
    this.file = file;
    this.data = structuredClone(EMPTY);
    try {
      const saved = JSON.parse(readFileSync(file, "utf8"));
      for (const key of ["bookmarks", "history"]) {
        if (Array.isArray(saved[key])) {
          this.data[key] = saved[key].filter((item) => typeof item?.url === "string");
        }
      }
      if (Number.isFinite(saved.bounds?.width)) this.data.bounds = saved.bounds;
    } catch {
      // The first start, or a damaged file: begin empty.
    }
  }

  isBookmarked(url) {
    return this.data.bookmarks.some((item) => item.url === url);
  }

  toggleBookmark({ url, title }) {
    if (this.isBookmarked(url)) this.removeBookmark(url);
    else this.data.bookmarks.push({ url, title: title || url });
    this.#save();
  }

  removeBookmark(url) {
    this.data.bookmarks = this.data.bookmarks.filter((item) => item.url !== url);
    this.#save();
  }

  visit({ url, title }) {
    const last = this.data.history[0];
    if (last?.url === url) last.title = title || last.title;
    else this.data.history.unshift({ url, title: title || url, at: Date.now() });
    this.data.history.length = Math.min(this.data.history.length, MAX_HISTORY);
    this.#save();
  }

  clearHistory() {
    this.data.history = [];
    this.#save();
  }

  setBounds(bounds) {
    this.data.bounds = bounds;
    this.#save();
  }

  #save() {
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => this.flush(), 300);
  }

  /** Write to a second file first, so that a crash cannot leave half a file. */
  flush() {
    clearTimeout(this.#timer);
    mkdirSync(dirname(this.file), { recursive: true });
    writeFileSync(`${this.file}.new`, JSON.stringify(this.data));
    renameSync(`${this.file}.new`, this.file);
  }
}
