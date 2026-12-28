*English | [Українська](desktop.uk.md)*

# Lamplit for desktops (Linux, Windows, macOS)

`desktop/` is the desktop app of the server: one window with the server's sections, Movies, Music, Books, Tube and Links, as
the [Android app](android.md) does it on phones and TVs. It is an Electron shell around the same web pages the browsers
get, so it needs no update when a service changes. It is built for Linux, Windows and macOS.

## Install

Open the server's start page (`http://<server>:8080/`) on the computer; the "Linux", "Windows" and "macOS" cards offer
the builds the server has (see [Build](#build) for how they get there; a card without a build says "Not built yet" or
"Coming soon"):

| Build | Install | Updates |
|---|---|---|
| AppImage | any distribution: `chmod +x lamplit-*.AppImage`, then run it | replaces itself from the server |
| Arch, Manjaro (`.pkg.tar.xz`) | `sudo pacman -U lamplit-*.pkg.tar.xz` | the app downloads the new package and shows the command |
| Debian, Ubuntu, Mint (`.deb`) | `sudo apt install ./lamplit_*_amd64.deb` | the same |
| Fedora, openSUSE (`.rpm`) | `sudo dnf install ./lamplit-*.x86_64.rpm` (openSUSE: `sudo zypper install …`) | the same |
| Windows, x64 (`lamplit-<version>-setup.exe`) | run it: it installs for this user (no administrator) and starts the app | the app downloads the new installer and runs it |
| macOS, Intel and Apple silicon (`lamplit-<version>.dmg`) | open it and drag Lamplit into Applications | the app downloads the new disk image and opens it |

The packages put "Lamplit" into the applications menu, the Windows installer into the Start menu and onto the desktop.
The app is not published in the AUR, the Microsoft Store, the App Store or any other repository: the server is where
it comes from.

The Windows and macOS builds are not signed with a certificate, so the systems warn on the first start:

- **Windows**: SmartScreen says "Windows protected your PC": "More info" → "Run anyway".
- **macOS** (signed ad hoc, not notarized): the first start is right-click on Lamplit in Applications → "Open". If
  macOS says the app "is damaged and can't be opened" (the quarantine of a downloaded file), run in Terminal
  `xattr -cr /Applications/Lamplit.app`.

The start page shows the same hints under its buttons.

## The server address

On the first start the Settings screen asks for the address of the server: its root, e.g. `http://192.168.1.10:8080/`
(a section's address such as `…/movies/` is cut to the server). Saving checks it: the server's `/api/ping` must answer
`{"app":"lamplit",…}` (a server set up before the start page is recognised by its Movies, `movies/api/ping`); when
`https://` does not answer, `http://` is tried. Anything else is explained ("does not answer", "not a Lamplit server",
an https error) and a second press, "Save anyway", keeps the address. A changed address starts every tab again.

`LAMPLIT_URL=http://<server>:8080/ lamplit` sets the address when none is kept yet (a first start without the question).

## Tabs

A rail on the left holds a tab per section and, at the bottom, the gear of Settings:

- only the sections that run on the server get a tab: each is tried (its icon, as on the start page) on start and when
  Settings open; each tab can also be turned off in Settings ("Tabs"; at least one stays on);
- each tab keeps its own page while another one is shown; a click on the open tab returns it to its start page;
- a link of the server that belongs to another section (say, from Movies to `/read/…`) opens in that section's tab;
  links to other sites open in the system browser;
- "Captions under the icons" in Settings: a rail with captions (76 px) or icons only (56 px);
- while music plays, the Music tab has a dot; Music keeps playing behind the other tabs;
- the rail hides while a book is read (`/read/<book>/<chapter>`) and during full-screen video, which covers the whole
  screen;
- "Read books in full screen" in Settings (off by default): an open book page takes the whole screen, without the
  window frame and the taskbar. F11, Esc or the "Exit" button at the top leave it (without a keyboard: touch the top
  edge of the screen), and that book then stays in the window; closing the book leaves full screen by itself.

The pages learn that they run in the app from `window.MediaApp` (the same bridge as on Android: Settings, the playing
dot, the version, a laptop's battery for the reader's status line: on Linux read from `/sys/class/power_supply`,
elsewhere the page asks the browser's own battery API) and from the
user agent, which ends in `MediaLibApp/<version> (desktop)`. Two methods exist only on the desktop: `desktop()` (`true`;
Movies settings then download the APK as a file instead of opening the app's Settings) and `exitFullScreen()` (the
"Exit" button shown over a page in full screen). `isTv()` is `false`, `screen()` is `{}` and `keyboard()` does nothing. The section menu of the shared header is hidden inside
the app: the rail does its job.

A page that cannot open (no answer, an https error, an HTTP error, nothing in 30 seconds) shows a "Cannot open" screen
with "Retry" and "Settings" instead of a blank one.

## Keys

| Key | Action |
|---|---|
| F11 | full screen on/off |
| Ctrl+1 … Ctrl+5 | the first, second… shown tab |
| Ctrl+, | Settings |
| Esc | close Settings (once an address is kept); leave full-screen video |
| Alt+← / Alt+→ (or the keyboard's Back / Forward keys) | back / forward in the open tab |
| F5, Ctrl+R | reload the page (after an error: try its address again) |
| Ctrl+= or Ctrl++, Ctrl+-, Ctrl+0 | zoom in, out, back to 100 % |
| Ctrl+Shift+I | developer tools of the page |

On macOS every Ctrl key above works with Cmd as well, and the app has the standard menu bar (Lamplit, Edit, Window),
so Cmd+C / Cmd+V and Cmd+Q work as usual. On Linux and Windows the window has no menu bar.

The page keys work while a page is shown (not over Settings or the "Cannot open" screen). The right-click menu has
"Copy the link" and "Open in the browser" on links, cut / copy / paste / select all in text fields, and Back, Forward,
Reload elsewhere. "Open in a player" in Movies (an `.m3u`) opens straight in the system's video player; other downloads
ask where to save.

## Updates

Settings → "App" shows the installed version and the one the server offers for this kind of install (from
`/api/ping`), with "Update to …" (or "Install again" when they are the same):

- **AppImage**: the new file is downloaded over the running one and the app starts again;
- **packages**: the kind is found from the system (`pacman`, else `dpkg`, else `rpm`); the package is downloaded to the
  Downloads folder and the command that installs it is shown (`sudo pacman -U …`, `sudo apt install …`,
  `sudo dnf install …`) with "Copy" and "Open the folder";
- **Windows**: the new installer is downloaded to the temporary folder and started, and the app quits; the installer
  replaces the app and starts it again;
- **macOS**: the new disk image is downloaded to the Downloads folder and opened; drag Lamplit into Applications,
  replacing the old one, and start it again.

Each download is checked against the size and sha256 that `/api/ping` lists for it before it is used; an older server that lists no sha256 is checked by size only.

## Settings file

`~/.config/Lamplit/config.json` on Linux, `%APPDATA%\Lamplit\config.json` on Windows,
`~/Library/Application Support/Lamplit/config.json` on macOS: the server address (`url`), the tabs turned on (`tabs`),
the last open tab (`last`), captions on the rail (`labels`), "Read books in full screen" (`readFull`) and the window's
size and position (`bounds`) and whether it is maximized (`max`). Deleting it brings back the first-start question.
Only one copy of the app runs; starting it again brings the open window forward. `LAMPLIT_DEBUG=1` prints the path of
the file on start.

## Build

GitHub Actions (`.github/workflows/desktop.yml`) builds the app on every change in `desktop/` (or by hand: Actions →
"Desktop app" → "Run workflow"), version `1.0.<run number>`, in three jobs, each kept as an artifact for 90 days:

| Job | Runner | Artifact | Files |
|---|---|---|---|
| `linux` | `ubuntu-latest` | `desktop-linux` | AppImage, deb, rpm, Arch package |
| `windows` | `windows-latest` | `desktop-windows` | `lamplit-<version>-setup.exe` (NSIS, x64) |
| `macos` | `macos-latest` | `desktop-macos` | `lamplit-<version>.dmg` (universal: Intel and Apple silicon, signed ad hoc) |

On the server `tools/fetch-desktop-app.sh` (needs the GitHub CLI logged in to the repository) downloads all three of
the newest successful build of `main` into `apps-data/desktop/` (only that build stays), writes its version to
`apps-data/desktop/version` and runs `tools/apps-index.py`, which lists the files in `apps-data/apps.json`. nginx
serves them as `/apps/desktop/…` and the list as `/api/ping`: the start page and the app's updates read it.

Locally (Node.js 22, as in the workflow):

```sh
cd desktop
npm ci
npm start                                  # run from the sources
npx electron-builder --linux               # every Linux target, into desktop/dist/
npx electron-builder --linux AppImage      # only one of them
npx electron-builder --win                 # the Windows installer: on Windows (or with wine)
npx electron-builder --mac                 # the macOS disk image: only on macOS
```

The rpm target needs `rpmbuild` (Debian/Ubuntu: the `rpm` package) and the Arch package needs `bsdtar`
(Debian/Ubuntu: `libarchive-tools`; on Arch it comes with `libarchive`). A local build has the version of
`package.json` (`1.0.0`), so the app offers the server's build as an update; the workflow sets
`-c.extraMetadata.version=1.0.<run number>`.

The code: `src/main.js` (the window, tabs, rail, links, keys, address check, updates), `src/i18n.js` (the app's own
words in Ukrainian, English and Russian, by the system's language), `src/ui/` (the rail, Settings and "Cannot open"
screens), `src/page-preload.js` (`window.MediaApp` for the pages), `src/ui-preload.js` (what the app's own screens may
ask), `build/` (the icon). The pages run sandboxed, without Node.js.
