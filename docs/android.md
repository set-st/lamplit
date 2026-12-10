*English | [Українська](android.uk.md)*

# Lamplit for Android TV / Google TV and phones

`android/` is Lamplit for Android, a small app that opens the sections of your server ([Movies](movies.md),
[Music](music.md), Books, [Tube](tube.md)) in full-screen WebView tabs. On a TV it is driven by the remote; on a phone
it is the usual touch interface. Everything you see is the same web interface the browsers get, so the app does not
need updating when the services change.

Earlier versions were called "Movies" and opened the Movies page. The package (`io.github.setst.movies`) and the
signing key are the same, so Lamplit installs over it as an update and keeps its address. The launcher shows a lamp
icon (an adaptive icon on Android 8+: the lamp over a dark background, cut to the launcher's own shape) and the TV
launcher a Lamplit banner.

## Install

1. The server's start page (`http://<server>:8080/`, "Android and Android TV" → "Download the APK"), Movies →
   Settings → "App for Android and Android TV" → "Download the APK", or open `http://<server>:8080/apps/android/lamplit.apk`
   on the device (`http://<server>:8080/movies/app.apk` is the same file, for older versions of the app). On Google TV
   use the Downloader app (or any file manager) and allow it to install apps.
2. On the first start enter the address of the server (its root, the start page), for example
   `http://192.168.1.10:8080/`.

Later the address is changed on the app's own **Settings** screen: the gear of the bottom bar, the Menu key of the
remote, the page's Settings ("Server address in the app", shown only inside the app), the "Cannot open" screen, or
Back on the first page ("Leave the app?" → "Settings"; a TV remote may have no Menu key).

The Settings screen (native, Material 3) has: **Server** (the address, checked before saving), **Tabs at the bottom**
(Movies, Music, Books, Tube on or off, captions under the buttons), **Screen** ("Keep the screen on" while the app is open, on by default) and **App**
(the installed version, the version the server offers, and "Update to …" / "Install again").

Saving checks the address: the server's `/api/ping` must answer `{"app":"lamplit",…}` (a server set up before the
start page is recognised by its Movies, `movies/api/ping`). A section's address (`…/movies/`, `…/books/` etc.) is cut
to the server, and `https://` on a plain-http server becomes `http://`; anything else is explained ("not a Lamplit
server", no answer, an https error) and a second press ("Save anyway") keeps it. An address kept by an older version (the
Movies page, `…/movies/`) becomes the server's root by itself. A page that cannot open
shows the "Cannot open" screen instead of staying black: no answer, an https/certificate error, an HTTP error, or
nothing loaded in 30 seconds.

The APK is signed with one key (`android-signing/`, not in git, and the repository secrets), so a newer version
installs over the old one and keeps the address.

**Updating from inside the app.** In the app the same Settings button reads "Update the app" (or "Install again"
when the installed version is the one on the server; both versions are shown). It downloads the APK by itself, so
no browser or Downloader is needed, and Android shows its usual "Update this app?" dialog. The first time Android
asks to allow installing apps from Lamplit. Versions installed
before 1.0.3 lack this and download the APK the old way; install 1.0.3 once by hand. The version and the file come
from the server's `/api/ping` (`"android": {"ver", "file"}`, the APK is `/apps/android/lamplit.apk`; written by
`tools/fetch-android-apk.sh` and `tools/apps-index.py`); on an older server without it, from `movies/api/ping`
(`"apk"`) and `movies/app.apk`.

From 1.0.11 an update is installed only from the app's own Settings screen ("App" → "Update to …"), and only the APK
of the configured server: the pages can no longer start an install (the Settings page's button opens that screen,
an `.apk` download link too), and remote debugging of the pages is off in release builds.

**"Harmful app blocked" (Google Play Protect).** Play Protect checks sideloaded apps too, and an unknown app that
downloads and installs APKs by itself looks like a malware dropper to it. "Install anyway" in that dialog installs
it. The changes of 1.0.11 above remove what a page could do; if the warning stays, the classification can be
contested with the [Play Protect appeal form](https://support.google.com/googleplay/android-developer/contact/protectappeals)
(package `io.github.setst.movies`), or the app can be distributed through Google Play (a closed testing track).

## Tabs: Movies, Music, Books, Tube

The app uses Material 3 (a dark theme in the services' blue). A bar at the bottom (Material navigation bar) switches
between the services of the server: Movies, Music, Books (the library and the
reader) and Tube. Each tab keeps its own page while another one is open; a tap on the open tab returns to its start
page, and Back on the first page of a tab goes to the first tab before asking to leave. Music keeps playing behind the other tabs and when the app is in the
background (while it plays, the Music tab has a dot: the Material badge); the media keys of a headset or remote control it from the Books and Tube tabs too. The tabs need no addresses of
their own: from the server's address (`https://host/`) the app opens `https://host/movies/`, `https://host/music/`,
`https://host/books/` and `https://host/tube/`. A link of the server that leads to another service (say, from Movies to `/read/…`) opens in
that service's tab. The app starts on the tab used last (remembered as `last_tab`; Movies the first time).

Only the sections that run on the server get a tab. The app tries each section's icon (as the server's start page
does) on start, after a new address and when it comes back to the screen (at most every 30 s): a section that stopped
loses its tab, one that started gets it; when the server does not answer, the tabs stay as they were. Settings mark
such a section "· not running on the server" (say, "Books · not running on the server").

Each tab can also be turned off in Settings ("Tabs at the bottom"; at least one stays on); the gear at the end of the bar
opens Settings. With a single tab left the bar is hidden and a small round gear button at the bottom left opens
Settings instead. The captions under the bar's buttons can be turned off ("Captions under the buttons"), and two
sliders set the padding above and below the buttons (0–32 dp, 8 by default; the bar itself is compact: Material's
standard 80 dp left much empty space). The bar also hides while the on-screen keyboard is open and during
full-screen video.

A TV gets the same bar. The arrows of the remote stay inside the page (it moves its own focus frame), so the
**Menu** key moves the focus to the bar (to the open tab); left/right pick a tab or the gear, OK opens it, Back
returns to the page, Menu pressed again opens Settings. Without the bar Menu opens Settings directly.

## On a TV

The app adds `MediaLibApp/<version> (tv)` to its user agent; the page then switches to TV mode (`html.tv`):

- **Arrows** move a clearly visible focus to the nearest control in that direction (cards grow and get a white
  frame); inside an open window (preview picker, activity panel) only its controls are reachable. The focus passes
  through text fields without opening the keyboard; OK on a field starts editing (keyboard, blue frame, left/right
  move the cursor), up/down, Back or Enter (which also searches) end it. OK opens, Back goes back.
- **The player** has no browser controls: a round ▶ button over the frame (and "Resume from …"). While playing it
  takes the whole screen; OK pauses/continues, left/right seek 10 s (holding: 30 s, 60 s, 120 s), up/down show the
  bar with the title, time and progress; Back leaves the full screen (the page stays, ▶ continues).
- **Media keys** of the remote: play/pause, fast forward / rewind 30 s, next/previous file.
- Nothing is loaded before Play, so walking through the library does not start transcoding.

TV mode can be tried in any browser with a keyboard: add `?tv=1` to any page (and `?tv=0` to leave it).

## Reading a book

A book's page (`/read/<book>/<chapter>`) in the Books tab takes the whole screen: the status and navigation bars are
hidden (a swipe from an edge shows them for a moment) and so is the tab bar; leaving the book (Back, or "Books" in its
menu) brings them back. The page asks the app for the battery level (`MediaApp.battery()`) and shows it next to the
clock in its status line, and for the camera cutout and the rounded corners of the screen (`MediaApp.screen()`) so
that its status lines go around them.

## The page bridge (`MediaApp`)

The pages see the app as `window.MediaApp` (a WebView JavaScript interface; in a browser it is absent):

| Method | Returns / does | Used by |
|---|---|---|
| `battery()` | JSON `{"l": percent, "c": charging}` (`{}` when unknown) | the reader's status line |
| `screen()` | JSON `{"cut": {l, t, r, b}, "rt", "rb"}`: the cutout at the top and the top and bottom corner radii, in dp (CSS px); missing keys on older Android. The page's `screenChanged()` is called when it changes | the reader |
| `playing(on)` | Music started or stopped: the dot on the Music tab | Music |
| `isTv()` | `true` on a TV | not used now (the pages recognise a TV by the user agent) |
| `openSettings()` | opens the app's Settings screen | Movies settings ("Server address in the app", the update button) |
| `keyboard(show)` | shows or hides the on-screen keyboard (TV mode: a text field starts or ends editing) | TV mode of Movies |
| `version()` | the installed version, e.g. `"1.0.42"` | Movies settings (installed vs. offered version) |

## On a phone

The normal interface; video goes full screen with the player's own button. "Open in a player" hands the file to
VLC, MX Player etc.; links to other sites (TMDB) open in the browser.

## Build

GitHub Actions (`.github/workflows/android.yml`) builds a signed APK on every change in `android/` (or by hand: Actions
→ "Android app" → "Run workflow") and keeps it as the `movies-app` artifact for 90 days. The version is
`1.0.<run number>` of that workflow (the run number is also the `versionCode`). On the server,
`tools/fetch-android-apk.sh` (needs the GitHub CLI) downloads the newest successful build of `main` to `apps-data/android/lamplit.apk` (and its
version to `apps-data/android/version`) and refreshes `apps-data/apps.json`. From there the start page offers it
(`/apps/android/lamplit.apk`) and the Movies service too (`/movies/app.apk`, which the app's updates used before Lamplit and still use when the server's `/api/ping` offers no APK; a server
set up before `apps-data/` keeps the file in `media-data/app/movies-app.apk`, still read when `apps-data/` has none).

Signing uses the repository secrets `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`,
`ANDROID_KEY_PASSWORD`; without them a push build fails, and only a manual run gets a throwaway debug key (an update signed with another key cannot
replace it). Before it installs an update, the app checks the download against the size and sha256 that `/api/ping` lists for the APK (an older server that lists no sha256 is installed unchecked). Keep a backup of `android-signing/`: losing the key means uninstalling the app before the next update.

The app itself: Kotlin, no libraries, Android 5.0+ (`minSdk 21`), `android.software.leanback` and the touch screen
optional, the lamp icon (adaptive on Android 8+, `mipmap-anydpi-v26`) and a 320×180 banner
for the TV launcher, cleartext HTTP allowed for the home network. `MainActivity` (the
WebView, keys, links, full-screen video, the error screen) and `SettingsActivity` (the address, the tabs, the updates). The package keeps the old name, `io.github.setst.movies`.
