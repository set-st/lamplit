*English | [Українська](android.uk.md)*

# Movies app for Android TV / Google TV and phones

`android/` is a small app that opens the [Movies](movies.md) page of your server in a full-screen WebView. On a TV it
is driven by the remote; on a phone it is the usual touch interface. Everything you see is the same web interface
the browsers get, so the app does not need updating when the service changes.

## Install

1. The server's start page (`http://<server>:8080/`, "Android and Android TV" → "Download the APK"), Movies →
   Settings → "App for Android and Android TV" → "Download the APK", or open `http://<server>:8080/apps/android/lamplit.apk`
   on the device (`http://<server>:8080/movies/app.apk` is the same file; the app updates itself from it). On Google TV
   use the Downloader app (or any file manager) and allow it to install apps.
2. On the first start enter the address of the Movies page, for example `http://192.168.1.10:8080/movies/`.

Later the address is changed on the app's own **Settings** screen: the gear of the bottom bar, the Menu key of the
remote, the page's Settings ("Server address in the app", shown only inside the app), the "Cannot open" screen, or
Back on the first page ("Leave the app?" → "Settings"; a TV remote may have no Menu key).

The Settings screen (native, Material 3) has: **Server** (the address, checked before saving), **Tabs at the bottom**
(Movies, Books, Tube on or off, captions under the buttons), **Screen** ("Keep the screen on" while the app is open, on by default) and **App**
(the installed version, the version the server offers, and "Update to …" / "Install again").

Saving checks the address (`api/ping` of the service): a missing `movies/` is added, `https://` on a plain-http server
becomes `http://`; anything else is explained and a second press ("Save anyway") keeps it. A page that cannot open
shows the "Cannot open" screen instead of staying black: no answer, an https/certificate error, an HTTP error, or
nothing loaded in 30 seconds.

The APK is signed with one key (`android-signing/`, not in git, and the repository secrets), so a newer version
installs over the old one and keeps the address.

**Updating from inside the app.** In the app the same Settings button reads "Update the app" (or "Install again"
when the installed version is the one on the server; both versions are shown). It downloads the APK by itself, so
no browser or Downloader is needed, and Android shows its usual "Update this app?" dialog. The first time Android
asks to allow installing apps from Movies. Versions installed before 1.0.3 lack this and download the APK the old
way; install 1.0.3 once by hand. The server version comes from `apps-data/android/version`, written by
`tools/fetch-android-apk.sh`.

From 1.0.11 an update is installed only from the app's own Settings screen ("App" → "Update to …"), and only the APK
of the configured server: the pages can no longer start an install (the Settings page's button opens that screen,
an `.apk` download link too), and remote debugging of the pages is off in release builds.

**"Harmful app blocked" (Google Play Protect).** Play Protect checks sideloaded apps too, and an unknown app that
downloads and installs APKs by itself looks like a malware dropper to it. "Install anyway" in that dialog installs
it. The changes of 1.0.11 above remove what a page could do; if the warning stays, the classification can be
contested with the [Play Protect appeal form](https://support.google.com/googleplay/android-developer/contact/protectappeals)
(package `io.github.setst.movies`), or the app can be distributed through Google Play (a closed testing track).

## Tabs: Movies, Books, Tube

The app uses Material 3 (a dark theme in the services' blue). A bar at the bottom (Material navigation bar) switches
between the services of the server: Movies, Music, Books (the library and the
reader) and Tube. Each tab keeps its own page while another one is open; a tap on the open tab returns to its start
page, and Back on the first page of a tab goes to the first tab before asking to leave. Music keeps playing behind the other tabs and when the app is in the
background (while it plays, the Music tab has a dot: the Material badge); the media keys of a headset or remote control it from the Books and Tube tabs too. The tabs need no addresses of
their own: from the Movies address (`https://host/movies/`) the app cuts `movies/` and opens `https://host/music/`, `https://host/books/` and
`https://host/tube/`. A link of the server that leads to another service (say, from Movies to `/read/…`) opens in
that service's tab.

Each tab can be turned off in Settings ("Tabs at the bottom"; at least one stays on); the gear at the end of the bar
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
clock in its status line.

## On a phone

The normal interface; video goes full screen with the player's own button. "Open in a player" hands the file to
VLC, MX Player etc.; links to other sites (TMDB) open in the browser.

## Build

GitHub Actions (`.github/workflows/android.yml`) builds a signed APK on every change in `android/` (or by hand: Actions
→ "Android app" → "Run workflow") and keeps it as the `movies-app` artifact for 90 days. On the server,
`tools/fetch-android-apk.sh` (needs the GitHub CLI) downloads the newest one to `apps-data/android/lamplit.apk` (and its
version to `apps-data/android/version`) and refreshes `apps-data/apps.json`. From there the start page offers it
(`/apps/android/lamplit.apk`) and the Movies service too (`/movies/app.apk`, which the app's own update uses; a server
set up before `apps-data/` keeps the file in `media-data/app/movies-app.apk`, still read when `apps-data/` has none).

Signing uses the repository secrets `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`,
`ANDROID_KEY_PASSWORD`; without them the APK gets a throwaway debug key (an update signed with another key cannot
replace it). Keep a backup of `android-signing/`: losing the key means uninstalling the app before the next update.

The app itself: Kotlin, no libraries, Android 5.0+ (`minSdk 21`), `android.software.leanback` and the touch screen
optional, a 320×180 banner for the TV launcher, cleartext HTTP allowed for the home network. `MainActivity` (the
WebView, keys, links, full-screen video, the error screen) and `SettingsActivity` (the address).
