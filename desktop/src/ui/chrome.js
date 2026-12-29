const { call, on } = window.browser;
const $ = (id) => document.getElementById(id);
const [address, find, tabList] = [$("address"), $("find"), $("tabs")];
const text = await call("texts");
let state = null;
let dragged = null;

function label(element, name) {
  element.title = name;
  element.setAttribute("aria-label", name);
}
for (const button of document.querySelectorAll("[data-command]")) {
  button.addEventListener("click", () => call("command", button.dataset.command));
  label(button, text[button.dataset.command] ?? "");
}
label($("new-tab"), text.newTab);
label($("menu"), text.menu);
label($("find-next"), text.findNext);
label($("find-close"), text.close);
label($("find-text"), text.find);
label($("private"), text.privateTab);
$("private").textContent = text.privateTab;
address.placeholder = text.address;
address.setAttribute("aria-label", text.address);
$("bookmarks").setAttribute("aria-label", text.bookmarks);

on("state", (next) => {
  const switched = activeId(state) !== activeId(next);
  const changed = switched || state?.url !== next.url;
  if (switched) address.blur();
  state = next;
  document.body.classList.toggle("loading", state.loading);
  if (changed || document.activeElement !== address) address.value = state.url;
  $("private").hidden = !state.isPrivate;
  document.querySelector('[data-command="back"]').disabled = !state.canGoBack;
  document.querySelector('[data-command="forward"]').disabled = !state.canGoForward;
  $("reload").dataset.command = state.loading ? "stop" : "reload";
  label($("reload"), state.loading ? text.stop : text.reload);
  $("star").disabled = !state.canBookmark;
  $("star").classList.toggle("on", state.bookmarked);
  label($("star"), state.bookmarked ? text.unbookmark : text.bookmark);
  $("downloads").classList.toggle("busy", state.downloading);
  find.hidden = !state.finding;
  drawTabs();
  drawBookmarks();
});

const activeId = (from) => from?.tabs.find((tab) => tab.active)?.id;

function drawTabs() {
  const existing = new Map([...tabList.children].map((element) => [Number(element.dataset.id), element]));
  const wanted = state.tabs.map((tab) => {
    const element = existing.get(tab.id) ?? createTab(tab.id);
    element.classList.toggle("private", tab.isPrivate);
    element.setAttribute("aria-selected", String(tab.active));
    element.tabIndex = tab.active ? 0 : -1;
    element.title = tab.title;
    element.querySelector(".title").textContent = tab.title;
    const kind = tab.loading ? "spinner" : tab.icon ? "img" : "blank";
    const mark = element.firstElementChild;
    if (mark.dataset.kind !== kind || (kind === "img" && mark.src !== tab.icon)) {
      const fresh = document.createElement(kind === "img" ? "img" : "span");
      if (kind === "img") Object.assign(fresh, { src: tab.icon, alt: "" });
      else fresh.className = kind;
      fresh.dataset.kind = kind;
      mark.replaceWith(fresh);
    }
    return element;
  });
  // Moving elements that are in place already would interrupt a click.
  if (wanted.length !== tabList.children.length || wanted.some((element, i) => tabList.children[i] !== element)) {
    tabList.replaceChildren(...wanted);
  }
}

function createTab(id) {
  const element = document.createElement("div");
  element.className = "tab";
  element.role = "tab";
  element.dataset.id = id;
  element.draggable = true;
  const mark = document.createElement("span");
  const title = document.createElement("span");
  title.className = "title";
  const close = document.createElement("button");
  close.className = "icon close";
  close.tabIndex = -1;
  close.append($("find-close").firstElementChild.cloneNode(true));
  label(close, text.closeTab);
  element.append(mark, title, close);
  close.addEventListener("click", (event) => {
    event.stopPropagation();
    call("close-tab", id);
  });
  element.addEventListener("mousedown", (event) => {
    if (event.button === 0 && !event.target.closest(".close")) call("select-tab", id);
  });
  element.addEventListener("auxclick", (event) => event.button === 1 && call("close-tab", id));
  element.addEventListener("keydown", (event) => event.key === "Enter" && call("select-tab", id));
  element.addEventListener("dragstart", () => {
    dragged = id;
    element.classList.add("dragging");
  });
  element.addEventListener("dragend", () => {
    dragged = null;
    element.classList.remove("dragging");
  });
  element.addEventListener("dragover", (event) => dragged !== null && event.preventDefault());
  element.addEventListener("drop", (event) => {
    event.preventDefault();
    const { left, width } = element.getBoundingClientRect();
    const after = event.clientX > left + width / 2;
    const ids = state.tabs.map((tab) => tab.id).filter((other) => other !== dragged);
    call("move-tab", { id: dragged, before: after ? (ids[ids.indexOf(id) + 1] ?? null) : id });
  });
  return element;
}

function drawBookmarks() {
  const bar = $("bookmarks");
  bar.hidden = state.bookmarks.length === 0;
  bar.replaceChildren(
    ...state.bookmarks.map(({ url, title }) => {
      const button = document.createElement("button");
      button.textContent = title;
      button.title = `${title}\n${url}`;
      button.addEventListener("click", () => call("open-bookmark", url));
      button.addEventListener("contextmenu", () => call("remove-bookmark", url));
      return button;
    }),
  );
}

$("new-tab").addEventListener("click", () => call("command", "newTab"));
$("menu").addEventListener("click", () => {
  const { right, bottom } = $("menu").getBoundingClientRect();
  call("menu", { x: right - 280, y: bottom });
});
$("address-form").addEventListener("submit", (event) => {
  event.preventDefault();
  call("navigate", address.value);
  address.blur();
});
// Enter submits the form through its first button otherwise, which is another command.
address.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    $("address-form").requestSubmit();
  } else if (event.key === "Escape") {
    address.value = state.url;
    address.select();
  }
});
address.addEventListener("focus", () => setTimeout(() => address.select()));
on("focus-address", () => {
  address.focus();
  address.select();
});

on("focus-find", () => {
  $("find-text").focus();
  $("find-text").select();
});
on("found", ({ current, total }) => {
  $("find-count").textContent = `${current}/${total}`;
});
const search = (again, forward = true) => call("find", { text: $("find-text").value, forward, again });
$("find-text").addEventListener("input", () => {
  $("find-count").textContent = "";
  search(false);
});
$("find-text").addEventListener("keydown", (event) => {
  if (event.key === "Escape") call("close-find");
  if (event.key === "Enter") {
    event.preventDefault();
    search(true, !event.shiftKey);
  }
});
find.addEventListener("submit", (event) => {
  event.preventDefault();
  search(true);
});
$("find-close").addEventListener("click", () => call("close-find"));
