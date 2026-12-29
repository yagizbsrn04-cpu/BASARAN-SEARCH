import {
  app, BaseWindow, clipboard, dialog, ipcMain, Menu, nativeTheme, session, shell, WebContentsView,
} from "electron";
import { existsSync } from "node:fs";
import { basename, join, parse } from "node:path";
import { displayUrl, isWebUrl, resolveInput, searchUrl } from "./address.js";
import { isUp, startEngine } from "./engine.js";
import { Store } from "./store.js";
import { plain, strings } from "./strings.js";

const HOME = process.env.BASARAN_HOME ?? "http://localhost:3000/";
const DIR = import.meta.dirname;
const UI = join(DIR, "ui");
const TITLE_HEIGHT = 42;
const TOOLBAR_HEIGHT = 48;
const BOOKMARKS_HEIGHT = 36;
const FIND_HEIGHT = 44;
const PRIVATE = "private"; // without "persist:", this session lives in memory only

if (process.env.BASARAN_DATA) app.setPath("userData", process.env.BASARAN_DATA);
if (!app.requestSingleInstanceLock()) app.quit();
// Sites judge browsers by this text. Without our names they treat us as the Chromium that we are.
app.userAgentFallback = app.userAgentFallback
  .replace(/ Electron\/\S+/, "")
  .replace(new RegExp(` ${app.getName().replaceAll(" ", "")}/\\S+`, "i"), "")
  .replace(/ basaran-?search\/\S+/i, "");

let window, chrome, store, t;
let tabs = [];
let active = null;
let closed = [];
let nextId = 1;
let finding = false;
let fullscreenPage = false;
const downloads = [];

app.whenReady().then(() => {
  t = strings(app.getLocale());
  store = new Store(join(app.getPath("userData"), "browser.json"));
  setUpSession(session.defaultSession);
  setUpSession(session.fromPartition(PRIVATE));
  Menu.setApplicationMenu(buildShortcuts());
  createWindow();
});
app.on("second-instance", () => {
  if (window.isMinimized()) window.restore();
  window.focus();
});
app.on("window-all-closed", () => app.quit());
app.on("before-quit", () => store?.flush());

function createWindow() {
  const bounds = store.data.bounds ?? { width: 1280, height: 860 };
  window = new BaseWindow({
    ...bounds,
    minWidth: 520,
    minHeight: 400,
    title: "BAŞARAN SEARCH",
    icon: join(DIR, "../assets/icon.png"),
    backgroundColor: background(),
    titleBarStyle: "hidden",
    ...(process.platform === "darwin" ? {} : { titleBarOverlay: overlay() }),
  });
  chrome = new WebContentsView({ webPreferences: secure({ preload: join(UI, "preload.cjs") }) });
  window.contentView.addChildView(chrome);
  lockDown(chrome.webContents);
  chrome.webContents.loadFile(join(UI, "chrome.html"));
  chrome.webContents.once("did-finish-load", () => openTab({}));
  window.on("resize", layout);
  window.on("close", () => {
    if (!window.isMaximized() && !window.isFullScreen()) store.setBounds(window.getBounds());
    for (const tab of tabs) tab.view.webContents.close();
    tabs = [];
  });
  nativeTheme.on("updated", () => {
    window.setBackgroundColor(background());
    if (process.platform !== "darwin") window.setTitleBarOverlay(overlay());
  });
}

const background = () => (nativeTheme.shouldUseDarkColors ? "#1a1d23" : "#ffffff");
const overlay = () => ({
  color: nativeTheme.shouldUseDarkColors ? "#12141a" : "#e4e7ee",
  symbolColor: nativeTheme.shouldUseDarkColors ? "#e7eaf0" : "#1c1f26",
  height: TITLE_HEIGHT - 1,
});
const secure = (more = {}) => ({
  sandbox: true, contextIsolation: true, nodeIntegration: false, spellcheck: false, ...more,
});

/** Our own pages never navigate and never open anything. */
function lockDown(contents) {
  contents.on("will-navigate", (event) => event.preventDefault());
  contents.setWindowOpenHandler(() => ({ action: "deny" }));
}

// ---- Tabs ----

function openTab({ url = HOME, isPrivate = false, internal = null, data = null, background: behind = false }) {
  const view = new WebContentsView({
    webPreferences: internal
      ? secure({ preload: join(UI, "preload.cjs") })
      : secure(isPrivate ? { partition: PRIVATE } : {}),
  });
  const tab = {
    id: nextId++, view, isPrivate, internal, data, url: internal ? "" : url, title: t.newTab,
    icon: null, loading: false, wanted: url,
  };
  const position = active && behind ? tabs.indexOf(active) + 1 : tabs.length;
  tabs.splice(position, 0, tab);
  if (internal) {
    tab.title = { history: t.history, downloads: t.downloads, private: t.privateTab }[internal] ?? t.newTab;
    lockDown(view.webContents);
    view.webContents.loadFile(join(UI, "internal.html"), { hash: internal });
  } else {
    wire(tab);
    load(tab, url);
  }
  view.webContents.on("before-input-event", (event, input) => {
    if (input.type === "keyDown" && input.key === "Escape" && finding) closeFind();
  });
  if (behind) sendState();
  else select(tab);
  return tab;
}

function load(tab, url) {
  tab.wanted = url;
  // Failures arrive as did-fail-load as well, where they are handled.
  tab.view.webContents.loadURL(url).catch(() => {});
}

function wire(tab) {
  const contents = tab.view.webContents;
  const update = () => {
    if (contents.isDestroyed()) return;
    tab.url = contents.getURL() || tab.wanted;
    tab.loading = contents.isLoading();
    sendState();
  };
  contents.on("did-start-loading", update);
  contents.on("did-stop-loading", update);
  contents.on("did-navigate", (_event, url) => {
    // The event for the icon does not come again while the site stays the same.
    const origin = isWebUrl(url) ? new URL(url).origin : null;
    if (origin !== tab.origin) tab.icon = null;
    tab.origin = origin;
    update();
    record(tab, url);
  });
  contents.on("did-navigate-in-page", (_event, url, isMainFrame) => {
    update();
    if (isMainFrame) record(tab, url);
  });
  contents.on("page-title-updated", (_event, title) => {
    tab.title = title;
    if (!tab.isPrivate && isWebUrl(tab.url) && store.data.history[0]?.url === tab.url) {
      store.visit({ url: tab.url, title });
    }
    sendState();
  });
  contents.on("page-favicon-updated", (_event, icons) => {
    // Fetched by the tab's own session, so that a private tab leaves no trace in the other one.
    fetchIcon(contents.session, icons.find((icon) => /^https?:/.test(icon))).then((icon) => {
      tab.icon = icon;
      sendState();
    });
  });
  contents.on("did-fail-load", (_event, code, _text, url, isMainFrame) => {
    if (!isMainFrame || code === -3) return; // -3: stopped by the user or by another load
    showFailure(tab, url, code);
  });
  contents.on("render-process-gone", (_event, details) => {
    if (details.reason !== "clean-exit") showFailure(tab, tab.url, 0);
  });
  contents.on("will-navigate", (event) => guard(event));
  contents.on("will-redirect", (event) => guard(event));
  contents.setWindowOpenHandler(({ url, disposition }) => {
    if (isWebUrl(url)) {
      openTab({ url, isPrivate: tab.isPrivate, background: disposition === "background-tab" });
    } else openOutside(url);
    return { action: "deny" };
  });
  contents.on("context-menu", (_event, info) => contextMenu(tab, info));
  contents.on("enter-html-full-screen", () => setPageFullscreen(true));
  contents.on("leave-html-full-screen", () => setPageFullscreen(false));
  contents.on("found-in-page", (_event, result) =>
    chrome.webContents.send("found", { current: result.activeMatchOrdinal, total: result.matches }),
  );
}

function guard(event) {
  if (isWebUrl(event.url) || event.url.startsWith("blob:")) return;
  event.preventDefault();
  openOutside(event.url);
}

function openOutside(url) {
  if (/^(mailto|tel):/i.test(url)) shell.openExternal(url);
}

function record(tab, url) {
  if (!tab.isPrivate && isWebUrl(url)) store.visit({ url, title: tab.view.webContents.getTitle() });
}

async function fetchIcon(from, url) {
  if (!url) return null;
  try {
    const response = await from.fetch(url, { signal: AbortSignal.timeout(5_000) });
    const type = response.headers.get("content-type") ?? "";
    const body = Buffer.from(await response.arrayBuffer());
    if (!response.ok || !type.startsWith("image/") || body.length > 200_000) return null;
    return `data:${type.split(";")[0]};base64,${body.toString("base64")}`;
  } catch {
    return null;
  }
}

/** Replace the tab by a page of ours that explains the problem and can try again. */
async function showFailure(tab, url, code) {
  if (!tabs.includes(tab)) return;
  const isHome = isWebUrl(url) && new URL(url).origin === new URL(HOME).origin;
  const offline = isHome && !(await isUp(HOME));
  if (!tabs.includes(tab)) return;
  const host = isWebUrl(url) ? new URL(url).host : url;
  replaceTab(tab, {
    internal: offline ? "offline" : "error",
    data: {
      url,
      detail: offline ? t.offlineText : code <= -200 && code > -300 ? t.certificateText(host) : t.errorText(host),
    },
  });
}

function replaceTab(tab, options) {
  const index = tabs.indexOf(tab);
  if (index < 0) return;
  const wasActive = tab === active;
  const fresh = openTab({ ...options, isPrivate: tab.isPrivate, background: true });
  tabs.splice(tabs.indexOf(fresh), 1);
  tabs.splice(index, 1, fresh);
  if (wasActive) select(fresh);
  destroy(tab);
  sendState();
}

function select(tab) {
  if (finding) closeFind();
  if (active && active !== tab) window.contentView.removeChildView(active.view);
  active = tab;
  window.contentView.addChildView(tab.view);
  layout();
  sendState();
  tab.view.webContents.focus(); // on the home page, the search box in the middle takes the keys
}

function closeTab(tab = active) {
  const index = tabs.indexOf(tab);
  if (index < 0) return;
  tabs.splice(index, 1);
  if (!tab.isPrivate && isWebUrl(tab.url)) closed = [tab.url, ...closed].slice(0, 20);
  if (tab === active) {
    window.contentView.removeChildView(tab.view);
    active = null;
    const next = tabs[Math.min(index, tabs.length - 1)];
    if (next) select(next);
  }
  destroy(tab);
  if (tabs.length === 0) window.close();
  else sendState();
}

function destroy(tab) {
  tab.view.webContents.close();
  if (tab.isPrivate && !tabs.some((other) => other.isPrivate)) forgetPrivate();
}

function forgetPrivate() {
  const secret = session.fromPartition(PRIVATE);
  return Promise.all([secret.clearStorageData(), secret.clearCache(), secret.clearAuthCache()]);
}

function openInternal(name) {
  const existing = tabs.find((tab) => tab.internal === name);
  if (existing) select(existing);
  else openTab({ internal: name });
}

function go(tab, url) {
  if (tab.internal) replaceTab(tab, { url });
  else load(tab, url);
}

// ---- Layout and state ----

function layout() {
  if (!window || window.isDestroyed()) return;
  const { width, height } = window.getContentBounds();
  const top = fullscreenPage
    ? 0
    : TITLE_HEIGHT + TOOLBAR_HEIGHT + (store.data.bookmarks.length ? BOOKMARKS_HEIGHT : 0) +
      (finding ? FIND_HEIGHT : 0);
  chrome.setBounds({ x: 0, y: 0, width, height: top });
  active?.view.setBounds({ x: 0, y: top, width, height: Math.max(0, height - top) });
}

function setPageFullscreen(on) {
  fullscreenPage = on;
  layout();
}

function sendState() {
  if (!window || window.isDestroyed() || chrome.webContents.isDestroyed()) return;
  const history = active && !active.internal ? active.view.webContents.navigationHistory : null;
  const url = active?.internal === "error" || active?.internal === "offline" ? active.data.url : active?.url;
  chrome.webContents.send("state", {
    tabs: tabs.map((tab) => ({
      id: tab.id, title: tab.title || t.newTab, icon: tab.icon, loading: tab.loading,
      isPrivate: tab.isPrivate, active: tab === active,
    })),
    url: displayUrl(url ?? "", HOME),
    canGoBack: history?.canGoBack() ?? false,
    canGoForward: history?.canGoForward() ?? false,
    loading: active?.loading ?? false,
    isPrivate: active?.isPrivate ?? false,
    canBookmark: isWebUrl(active?.url ?? ""),
    bookmarked: store.isBookmarked(active?.url ?? ""),
    bookmarks: store.data.bookmarks,
    downloading: downloads.some((item) => item.state === "progressing"),
    finding,
  });
}

function refreshInternal(name) {
  for (const tab of tabs) {
    if (tab.internal === name) tab.view.webContents.send("data", internalData(tab));
  }
}

function internalData(tab) {
  return {
    name: tab.internal,
    locale: app.getLocale(),
    text: plain(t),
    ...(tab.internal === "history" ? { history: store.data.history.slice(0, 1_000) } : {}),
    ...(tab.internal === "downloads"
      ? {
          downloads: downloads.map(({ id, name, state, percent }) => ({
            id, name, state,
            status: { progressing: t.downloading(percent), completed: t.done }[state] ?? t.failed,
          })),
        }
      : {}),
    ...(tab.data ?? {}),
  };
}

// ---- Commands ----

const zoom = (step) => {
  const contents = active.view.webContents;
  contents.setZoomLevel(step === 0 ? 0 : Math.max(-4, Math.min(6, contents.getZoomLevel() + step)));
};
const cycle = (step) => select(tabs[(tabs.indexOf(active) + step + tabs.length) % tabs.length]);

const commands = {
  newTab: () => openTab({}),
  newPrivateTab: () => openTab({ isPrivate: true }),
  reopenTab: () => { const url = closed.shift(); if (url) openTab({ url }); },
  closeTab: () => closeTab(),
  back: () => { if (!active.internal) active.view.webContents.navigationHistory.goBack(); },
  forward: () => { if (!active.internal) active.view.webContents.navigationHistory.goForward(); },
  reload: () => (active.data?.url ? go(active, active.data.url) : active.view.webContents.reload()),
  stop: () => active.view.webContents.stop(),
  home: () => go(active, HOME),
  bookmark: () => {
    if (!isWebUrl(active.url)) return;
    store.toggleBookmark({ url: active.url, title: active.title });
    layout();
    sendState();
  },
  history: () => openInternal("history"),
  downloads: () => openInternal("downloads"),
  privateInfo: () => openInternal("private"),
  find: () => {
    if (active.internal) return;
    finding = true;
    layout();
    sendState();
    chrome.webContents.focus();
    chrome.webContents.send("focus-find");
  },
  print: () => active.view.webContents.print(),
  zoomIn: () => zoom(0.5),
  zoomOut: () => zoom(-0.5),
  zoomReset: () => zoom(0),
  fullscreen: () => window.setFullScreen(!window.isFullScreen()),
  nextTab: () => cycle(1),
  previousTab: () => cycle(-1),
  address: () => focusAddress(),
  quit: () => window.close(),
};

function focusAddress() {
  chrome.webContents.focus();
  chrome.webContents.send("focus-address");
}

function closeFind() {
  finding = false;
  active?.view.webContents.stopFindInPage("clearSelection");
  layout();
  sendState();
  active?.view.webContents.focus();
}

const item = (name, accelerator, more = {}) => ({
  label: t[name] ?? name, accelerator, click: () => active && commands[name](), ...more,
});

function menuItems() {
  return [
    item("newTab", "CmdOrCtrl+T"),
    item("newPrivateTab", "CmdOrCtrl+Shift+N"),
    item("reopenTab", "CmdOrCtrl+Shift+T"),
    { type: "separator" },
    item("history", "CmdOrCtrl+H"),
    item("downloads", "CmdOrCtrl+J"),
    { type: "separator" },
    item("find", "CmdOrCtrl+F"),
    item("print", "CmdOrCtrl+P"),
    item("zoomIn", "CmdOrCtrl+Plus"),
    item("zoomOut", "CmdOrCtrl+-"),
    item("zoomReset", "CmdOrCtrl+0"),
    item("fullscreen", "F11"),
    { type: "separator" },
    item("quit", "CmdOrCtrl+Shift+Q"),
  ];
}

/** The menu bar is hidden. It exists because it makes the shortcuts work in every view. */
function buildShortcuts() {
  const hidden = { visible: false, acceleratorWorksWhenHidden: true };
  return Menu.buildFromTemplate([
    { label: "BAŞARAN SEARCH", submenu: [
      ...menuItems(),
      item("closeTab", "CmdOrCtrl+W"),
      item("closeTab", "CmdOrCtrl+F4", hidden),
      item("reload", "CmdOrCtrl+R"),
      item("reload", "F5", hidden),
      item("address", "CmdOrCtrl+L", hidden),
      item("address", "F6", hidden),
      item("bookmark", "CmdOrCtrl+D"),
      item("back", "Alt+Left", hidden),
      item("forward", "Alt+Right", hidden),
      item("home", "Alt+Home", hidden),
      item("nextTab", "Ctrl+Tab", hidden),
      item("previousTab", "Ctrl+Shift+Tab", hidden),
      item("zoomIn", "CmdOrCtrl+=", hidden),
      ...[1, 2, 3, 4, 5, 6, 7, 8, 9].map((number) => ({
        label: `${number}`, accelerator: `CmdOrCtrl+${number}`, ...hidden,
        click: () => { const tab = number === 9 ? tabs.at(-1) : tabs[number - 1]; if (tab) select(tab); },
      })),
    ] },
    { label: "Edit", submenu: ["undo", "redo", "cut", "copy", "paste", "selectAll"].map((role) => ({ role })) },
  ]);
}

function contextMenu(tab, info) {
  const contents = tab.view.webContents;
  const words = info.selectionText.trim();
  const template = [];
  if (isWebUrl(info.linkURL)) {
    template.push(
      { label: t.openInTab, click: () => openTab({ url: info.linkURL, isPrivate: tab.isPrivate, background: true }) },
      { label: t.openInPrivate, click: () => openTab({ url: info.linkURL, isPrivate: true }) },
      { label: t.copyLink, click: () => clipboard.writeText(info.linkURL) },
      { type: "separator" },
    );
  }
  if (info.mediaType === "image" && isWebUrl(info.srcURL)) {
    template.push({ label: t.saveImage, click: () => contents.downloadURL(info.srcURL) }, { type: "separator" });
  }
  if (info.isEditable) {
    template.push(
      { role: "cut", label: t.cut }, { role: "copy", label: t.copy },
      { role: "paste", label: t.paste }, { role: "selectAll", label: t.selectAll },
    );
  } else if (words) {
    const short = words.length > 30 ? `${words.slice(0, 30)}…` : words;
    template.push(
      { role: "copy", label: t.copy },
      {
        label: t.searchFor(short),
        click: () => openTab({ url: searchUrl(words.slice(0, 200), HOME), isPrivate: tab.isPrivate }),
      },
    );
  } else if (!template.length) {
    template.push(item("back"), item("forward"), item("reload"), item("print"));
  }
  Menu.buildFromTemplate(template).popup({ window });
}

// ---- Permissions and downloads ----

function setUpSession(target) {
  const asked = new Map();
  target.setPermissionCheckHandler((_contents, permission, origin) =>
    permission === "fullscreen" || asked.get(`${permission} ${new URL(origin || "about:blank").origin}`) === true,
  );
  target.setPermissionRequestHandler(async (contents, permission, callback, details) => {
    if (permission === "fullscreen" || permission === "clipboard-sanitized-write") return callback(true);
    const what = t.permissions[permission];
    const tab = tabs.find(({ view }) => view.webContents === contents);
    if (!what || !tab || !isWebUrl(details.requestingUrl)) return callback(false);
    const { origin, host } = new URL(details.requestingUrl);
    const key = `${permission} ${origin}`;
    if (!asked.has(key)) {
      const { response } = await dialog.showMessageBox(window, {
        message: t.permission(host, what), buttons: [t.allow, t.deny], defaultId: 1, cancelId: 1, noLink: true,
      });
      asked.set(key, response === 0); // until the app closes
    }
    callback(asked.get(key));
  });
  target.on("will-download", (_event, download) => {
    const entry = {
      id: nextId++, name: download.getFilename(), path: freePath(download.getFilename()),
      state: "progressing", percent: 0,
    };
    download.setSavePath(entry.path);
    downloads.unshift(entry);
    const update = () => {
      const total = download.getTotalBytes();
      entry.percent = total ? Math.floor((100 * download.getReceivedBytes()) / total) : 0;
      entry.state = download.getState();
      refreshInternal("downloads");
      sendState();
    };
    download.on("updated", update);
    download.once("done", update);
    openInternal("downloads");
  });
}

/** Never overwrite a file: "a.pdf" becomes "a (1).pdf". */
function freePath(filename) {
  const { name, ext } = parse(basename(filename));
  const folder = app.getPath("downloads");
  for (let number = 0; ; number++) {
    const path = join(folder, number ? `${name} (${number})${ext}` : `${name}${ext}`);
    if (!existsSync(path) && !downloads.some((item) => item.path === path)) return path;
  }
}

// ---- Messages from our own pages ----

/** Only the toolbar and internal tabs have the preload script, and we check the sender as well. */
function handle(channel, from, action) {
  ipcMain.handle(channel, (event, argument) => {
    const tab = tabs.find(({ view, internal }) => internal && view.webContents === event.sender);
    if (from === "chrome" && event.sender !== chrome.webContents) return undefined;
    if (from === "internal" && !tab) return undefined;
    return action(argument, tab);
  });
}

handle("texts", "chrome", () => plain(t));
handle("command", "chrome", (name) => {
  if (active && Object.hasOwn(commands, name)) commands[name]();
});
handle("navigate", "chrome", (text) => {
  const url = active && resolveInput(String(text), HOME);
  if (!url) return;
  go(active, url);
  active.view.webContents.focus();
});
handle("select-tab", "chrome", (id) => {
  const tab = tabs.find((other) => other.id === id);
  if (tab) select(tab);
});
handle("close-tab", "chrome", (id) => closeTab(tabs.find((other) => other.id === id)));
handle("move-tab", "chrome", ({ id, before }) => {
  const tab = tabs.find((other) => other.id === id);
  if (!tab || id === before) return;
  tabs.splice(tabs.indexOf(tab), 1);
  const index = tabs.findIndex((other) => other.id === before);
  tabs.splice(index < 0 ? tabs.length : index, 0, tab);
  sendState();
});
handle("open-bookmark", "chrome", (url) => { if (isWebUrl(url)) go(active, url); });
handle("remove-bookmark", "chrome", (url) => {
  Menu.buildFromTemplate([
    { label: t.remove, click: () => { store.removeBookmark(url); layout(); sendState(); } },
  ]).popup({ window });
});
handle("menu", "chrome", ({ x, y }) =>
  Menu.buildFromTemplate(menuItems()).popup({ window, x: Math.round(x), y: Math.round(y) }),
);
handle("find", "chrome", ({ text, forward, again }) => {
  if (!finding || active.internal) return;
  if (text) active.view.webContents.findInPage(text, { forward, findNext: !again });
  else active.view.webContents.stopFindInPage("clearSelection");
});
handle("close-find", "chrome", () => closeFind());

handle("internal-data", "internal", (_nothing, tab) => internalData(tab));
handle("internal-open", "internal", (url, tab) => { if (isWebUrl(url)) go(tab, url); });
handle("clear-history", "internal", () => { store.clearHistory(); refreshInternal("history"); });
handle("open-download", "internal", ({ id, folder }) => {
  const entry = downloads.find((item) => item.id === id);
  if (entry?.state !== "completed") return;
  if (folder) shell.showItemInFolder(entry.path);
  else shell.openPath(entry.path);
});
handle("start-engine", "internal", async (_nothing, tab) => {
  const error = await startEngine(HOME);
  if (error) return error;
  if (tabs.includes(tab)) go(tab, tab.data.url);
  return null;
});

