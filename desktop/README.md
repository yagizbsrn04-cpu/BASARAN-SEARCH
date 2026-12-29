# BAŞARAN SEARCH for Windows

A small desktop browser that starts at the search engine. It has tabs, private tabs, bookmarks,
history, downloads and find in page, in English and Turkish. It is built on Electron.

```sh
npm ci
npm start        # needs the search engine at http://localhost:3000
npm test && npm run lint
npm run e2e      # needs the site filled by backend/demo/seed.py
npm run build    # dist/BasaranSearch-Setup.exe. On Linux this needs Wine.
```

`BASARAN_HOME` opens another address of the search engine.

| Keys | Action |
| --- | --- |
| Ctrl+T, Ctrl+W, Ctrl+Shift+T | New tab, close it, open it again |
| Ctrl+Shift+N | New private tab |
| Ctrl+Tab, Ctrl+1 to Ctrl+9 | Switch tabs |
| Ctrl+L, Ctrl+F, Ctrl+D | Address bar, find, bookmark |
| Ctrl+H, Ctrl+J, F11 | History, downloads, full screen |

## Safety

- Every page runs in the Chromium sandbox without access to Node.js or to the browser's own
  functions. Only the toolbar and the internal pages can send commands, and the sender is checked.
- Pages open `http` and `https` only. `mailto` and `tel` go to the system. Nothing opens local files.
- Camera, microphone, location, notifications and clipboard need your consent, once per start.
- Private tabs share a session in memory. It is erased when the last one closes, and it never reaches
  the history file. The internet provider and the sites still see the visit.

## Limits

- The installer is not signed, so Windows warns before it runs. A certificate costs money each year.
- There are no automatic updates. Security fixes for Chromium arrive only with a new build, so use an
  ordinary browser for banking.
- Protected video, such as Netflix, does not play. There are no extensions, sync or saved passwords.
