const { contextBridge, ipcRenderer } = require("electron");

const CALLS = [
  "texts", "command", "navigate", "select-tab", "close-tab", "move-tab", "open-bookmark",
  "remove-bookmark", "menu", "find", "close-find", "internal-data", "internal-open",
  "clear-history", "open-download", "start-engine",
];
const EVENTS = ["state", "found", "focus-address", "focus-find", "data"];

contextBridge.exposeInMainWorld("browser", {
  call: (name, argument) =>
    CALLS.includes(name) ? ipcRenderer.invoke(name, argument) : Promise.reject(new Error(name)),
  on: (name, listener) => {
    if (EVENTS.includes(name)) ipcRenderer.on(name, (_event, data) => listener(data));
  },
});
