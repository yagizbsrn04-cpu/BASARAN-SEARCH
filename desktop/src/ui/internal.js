const { call, on } = window.browser;
const main = document.querySelector("main");

/** Texts from sites, such as titles, only ever become text nodes. */
function make(tag, className, content) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (typeof content === "string") element.textContent = content;
  else if (content) element.append(...content);
  return element;
}

function button(className, name, action) {
  const element = make("button", className, name);
  element.addEventListener("click", action);
  return element;
}

const views = {
  history({ text, history, locale }) {
    const day = new Intl.DateTimeFormat(locale, { dateStyle: "full" });
    const time = new Intl.DateTimeFormat(locale, { timeStyle: "short" });
    const head = make("div", "head", [make("h1", "", text.history)]);
    if (!history.length) return [head, make("p", "", text.noHistory)];
    head.append(button("plain", text.clearHistory, () => call("clear-history")));
    const parts = [head];
    let current = "";
    for (const { url, title, at } of history) {
      const name = day.format(at);
      if (name !== current) parts.push(make("h2", "", name), make("ul"));
      current = name;
      const link = button("link", title, () => call("internal-open", url));
      link.append(make("small", "", new URL(url).host));
      parts.at(-1).append(make("li", "", [make("time", "", time.format(at)), link]));
    }
    return parts;
  },
  downloads({ text, downloads }) {
    const head = make("h1", "", text.downloads);
    if (!downloads.length) return [head, make("p", "", text.noDownloads)];
    const rows = downloads.map(({ id, name, state, status }) => {
      const row = make("li", "", [make("span", "link", name), make("span", "status", status)]);
      if (state === "completed") {
        row.append(
          button("plain", text.openFile, () => call("open-download", { id })),
          button("plain", text.showFolder, () => call("open-download", { id, folder: true })),
        );
      }
      return row;
    });
    return [head, make("h2"), make("ul", "", rows)];
  },
  private: ({ text }) => [make("h1", "", text.privateTab), make("p", "", text.privateInfo)],
  error: ({ text, url, detail }) => [
    make("h1", "", text.errorTitle),
    make("p", "", detail),
    button("main", text.retry, () => call("internal-open", url)),
  ],
  offline({ text, detail }) {
    const status = make("p");
    status.setAttribute("role", "status");
    const start = button("main", text.start, async () => {
      start.disabled = true;
      status.textContent = text.starting;
      const error = await call("start-engine");
      start.disabled = false;
      if (error) status.textContent = `${text.startFailed} ${error}`;
    });
    return [make("h1", "", text.offlineTitle), make("p", "", detail), start, status];
  },
};

function draw(data) {
  main.replaceChildren(...views[data.name](data));
}

on("data", draw);
draw(await call("internal-data"));
