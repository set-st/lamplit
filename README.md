# Lamplit

**English** · [Українська](README.uk.md)

A home media server for your own movies, music, books and videos, and for sharing links between your devices:
**Movies**, **Music**, **Books** (a library and EPUB reader), **Tube** (a YouTube client) and **Links** (a list shared
by the Chrome and Firefox extensions of every device). They work in **any** browser, including very old devices
(tested on an iPad mini 1 with iOS 8.4.1 and Safari 8), and in the Lamplit apps for [Android and Android TV](docs/android.md)
and [Linux, Windows and macOS desktops](docs/desktop.md). Plus a **Home Assistant wall panel** for the same kind of old tablet.

Everything runs with one command via Docker Compose on a home Linux server; its start page shows the sections and
offers the apps for download.

> Lamplit is meant for a private home network only and is not made to be opened to the internet: there are no
> passwords (see [Security](#security)).

> Interface languages: Ukrainian, English and Russian — chosen automatically from the browser language
> and switchable in the library's Settings or in the reader's Appearance settings.

## Features

**Start page** (`/`, `/start/`)
- the root of the server: the wall panel while Browservice runs, otherwise the start page (`nginx/home/`, static files
  served by nginx, so it opens whichever services run);
- the five sections as cards; a section that does not run on the server is greyed out ("not running on the server":
  the page tries to load its icon);
- the apps to download, with versions and sizes: the Android app (the APK, with its address to type on a TV) and the
  desktop app for Linux (AppImage, Arch/Manjaro package, deb, rpm), Windows (an installer) and macOS (a dmg for Intel
  and Apple silicon), with install hints for the unsigned Windows and macOS builds;
- the grid button in the header of every section opens a menu of Movies, Music, Books, Tube and Links (a section that
  does not run is greyed out) with "All sections and apps" → the start page; inside the apps it is hidden (they have
  their own tabs).
- a thin red loading bar along the top edge in every section (as on YouTube, `nginx/home/progress.js`): on every
  action of the user (at once, for at least 0.4 s), while a page or the pictures of its first screen load, until a
  track or video the user started or moved plays, and while a server job the user started runs (library rescans,
  collection searches in Movies, saving a video on the server and MP4 downloads in Tube); background updates on
  timers don't show it.

**Library** (`/books/`) ([how it works](docs/books.md))
- the same header as Movies, Music and Tube (search, Settings, profile); profiles ("Who is reading?") with their own
  progress, bookmarks, quotes and reading settings;
- the books folder is picked in Settings: the built-in `books/` or any folder inside the server folder set by
  `BOOKS_HOST_DIR` (default `/media`, read-only; EPUBs made from its FB2 files are kept in `export/fb2/`);
- cover grid or list view; sort by author, title, recently added, recently read; search;
- a "continue reading" strip with progress bars on the covers;
- book page: cover, description, series, publisher, table of contents, bookmarks and quotes;
- covers are extracted from the EPUB files themselves and downscaled on the server (~25 KB each),
  loaded lazily while scrolling;
- "Read" and "Download" buttons (e.g. to open a file in iBooks); all books as a single ZIP archive.

**Reader** (inspired by AlReader; [how it works](docs/books.md))
- EPUB chapters are parsed on the server and served as plain HTML, so reading works even without JavaScript;
- with JavaScript (ES5 only): paginated mode computed for the actual screen, two-column spread on wide
  screens, page turning by tap / swipe / keyboard, page animation;
- status line (chapter, clock, page, % of the book), menu on a centre tap, slider across the whole book;
- live appearance settings: 6 fonts, font size, line spacing, margins, indents, alignment, hyphenation,
  columns, 7 colour themes + custom colours, separate day and night themes with a schedule,
  screen dimming by swiping along the left edge;
- footnotes: pop-up layer on tap, notes at the bottom of the page (a long note continues on the next page, as in a printed book; when the chapter's text has ended, the notes left fill whole pages), or a plain link to the notes section;
- bookmarks and quotes (text selection), quote highlighting;
- reading position, bookmarks and quotes are stored on the server (per profile) and shared between devices;
- the battery level next to the clock (in the Android app; in Chrome-based browsers too);
- in the Android app a book is read on the whole screen: no system bars and no tab bar;
- can be added to the iOS home screen and used full-screen like an app.

**Converter**: FB2 / FB2.ZIP files dropped into the library are converted to EPUB automatically.

**Tube** (`/tube/`): a YouTube client for the same old browsers ([how it works](docs/tube.md))
- search (videos, channels, playlists, sorting, suggestions; a YouTube link or a bare video ID, channel ID (`UC…`) or playlist ID (`PL…`) opens it directly), channels with tabs, playlists, related videos,
  comments with replies, chapters and clickable timestamps, captions, live streams;
- subscriptions with a feed of new videos, history with "continue watching", watch later, liked, your own
  playlists ("My playlists": cards with the first video's picture and the number of videos), saved YouTube playlists,
  a home page built from subscriptions and videos related to your history — all stored on the server and shared
  between devices; import/export of subscriptions (Google Takeout CSV, OPML, links); the library also lists the videos
  cached on the server ("23 videos — 8.9 GB"), each removable;
- no Google account needed; the server downloads the video with [yt-dlp](https://github.com/yt-dlp/yt-dlp) and remuxes it
  (no re-encoding) into HLS with H.264 + AAC, which iOS 8 plays natively with sound and hardware decoding;
  the full-length playlist is ready within seconds, so seeking works while the rest is still downloading;
- quality 360p–1080p, playback speed, autoplay of the next video (prepared on the server ahead, so it starts at once), works full-screen from the home screen;
- "Download MP4" (for phones and computers) and "Save on the server": saved videos survive the cache cleanup
  and play even after they are deleted from YouTube;
- several local profiles without passwords ("Who is watching?"): each has its own subscriptions, history, lists,
  saved videos and YouTube sign-in;
- optional sign-in to your YouTube account: upload a `cookies.txt` exported from a desktop browser in Settings
  (it can be replaced or deleted there at any time). Then the home page shows YouTube's own recommendations, and
  subscriptions, history, watch later, liked videos, your playlists, subscribe/like/add-to-playlist actions and
  the watch history go through your account. Without cookies, or when they expire, everything works locally as before.

**Movies** (`/movies/`): your own movie and TV folders for the same browsers ([how it works](docs/movies.md))
- the start page is a catalogue of everything described, with filters (text, movies/series, genre, year, watched)
  and sorting, "continue watching" above it; tabs for collections, people, genres and years;
- descriptions per video or series (title, year, genres, overview, cast with roles) typed in or filled from TMDB on
  request (GuessIt reads the file name for the search); a list of what has no description yet;
- a movie in several files (CD1…CD8) or in several copies (1080p and 720p) is one entry with a part list or a copy
  picker; copies share one description and preview;
- collections: franchises and themes by hand, found among your movies through TMDB collections and keywords;
- people: photos, dates, biographies and filmographies from TMDB;
- the interface in Ukrainian, English and Russian; titles, episode titles and summaries, biographies and character
  names in the interface language — from TMDB or translated once (DeepL, Google) and correctable by hand;
- Files: the folders of your disks with 2×2 collages and a preview frame from the middle of each video, folders named
  by the series or movie they hold, natural sorting;
- the original file when the browser can play it, otherwise on-demand HLS transcoding to the video's own size and
  1080p/720p/480p/360p (Intel GPU via VA-API, CPU fallback) with instant seeking; audio track and subtitle choice;
- "Open in a player" (Android chooser, VLC on iOS, an `.m3u` for computers), link and download;
- profiles with positions, "continue watching", watched marks, autoplay of the next part or episode, birthdays;
- a seasonal and holiday look of the search field, holiday shelves on the start page;
- an [Android app](docs/android.md) for Android TV / Google TV (remote control) and phones: a full-screen WebView of
  the same pages, signed and built on GitHub Actions, updating itself from the server; tabs at the bottom open
  Movies, Music, Books and Tube (those running on the server; each can be turned off). Settings offer the APK and, under "All apps", the start page.

**Links** (`/links/`): links shared between your devices, with users, groups and extensions for Chrome and Firefox ([how it works](docs/links.md))
- **users** (profiles without passwords, like the other sections of Lamplit) — each has their own collection of links
  and their own groups; pick, add, rename or delete them on `/links/who` (the last user stays); the chosen user is
  remembered in the browser and switched with the chips above the list;
- **groups of links** per user: All / each group with its count / No group on the page; groups are created, renamed and
  deleted on their own page `/links/groups` (the links of a deleted group stay without a group); a link is added into
  the chosen group or moved to another one with the select next to it;
- the web page on the server: add a link, search, filter by group, open and delete; interface languages Ukrainian,
  English and Russian; it works in any browser, including old iPads, and without JavaScript;
- the **Chrome and Firefox extensions** (`chrome-extension/`, `firefox-extension/`): choose the collection (user) and
  the group (both can be created in the popup with `+`), press "Share current tab" — the page's address and title are
  sent in one click; the recent links of that user are listed with the group, source device and a delete button; the
  server address, device name, collection and group are remembered in the extension;
- every device sees the same collections — the server keeps them in `link-exchange-data/links.json`; a URL shared
  again moves to the top of that user's collection, only `http://` and `https://` links are accepted, each user keeps
  the last 500; the `/links/extensions` page has installation instructions and downloads for both extensions (and the
  phone option: on Chrome for Android the page installs as a PWA with a Share menu target over the https address),
  and the Links tab of the desktop app works too.

**Music** (`/music/`): your music folder in the manner of Google Play Music, played in the browser or on devices in the network: Google Cast, AirPlay, Squeezebox players, Bluetooth speakers ([how it works](docs/music.md))
- home with "Mix for me", recently played and added, your artists; artists, albums, songs, genres, search;
- a player that keeps playing while you browse, with a queue, shuffle, repeat and a now-playing view with synced lyrics;
- tags and pictures from the files; missing covers and artist photos from Deezer, biographies from Wikipedia (via
  MusicBrainz and Wikidata), lyrics from `.lrc` files or LRCLIB — no keys needed;
- FLAC and other formats old browsers cannot play are turned into MP3 once and cached.

**Desktop app** (`desktop/`): Lamplit for Linux, Windows and macOS, the sections of the server in one window ([how it works](docs/desktop.md))
- Electron; a rail of tabs on the left (Movies, Music, Books, Tube, Links), each tab keeps its page; the rail hides while a
  book is read and during full-screen video;
- the first start asks for the server's address (its root, `http://<server>:8080/`) and checks it; only the sections
  that run on the server get a tab, and each can be turned off;
- AppImage (updates itself from the server), Arch/Manjaro package, deb and rpm (the app downloads the new one and shows
  the command that installs it), a Windows installer (per user, no administrator; the app runs the new one, which
  replaces it) and a universal macOS dmg (the app opens the new one to drag into Applications); built by GitHub
  Actions and offered on the start page, not published in the AUR, the stores or other repositories;
- keys: F11 full screen, Ctrl+1…5 tabs, Alt+← / Alt+→ back and forward, Ctrl+R reload, Ctrl+= / Ctrl+- zoom,
  Ctrl+, settings (on macOS Cmd works as Ctrl).

**Home Assistant panel for an old iPad**
- `vnc-panel`: Chromium in kiosk mode on a virtual screen + a VNC server. The iPad connects with any VNC
  client; only changed screen regions are sent, the mouse cursor is hidden;
- `vnc-browser` (optional, off by default): the same, but an ordinary Chromium with tabs and an address bar on
  port 5901 — a modern browser for the internet on the old tablet (separate profile, sessions and logins are kept,
  mouse pointer shown);
- `browservice` (optional, off by default): [Browservice](https://github.com/ttalvitie/browservice) —
  a server-side browser that shows pages to old Safari as images; nginx adds touch control,
  an on-screen keyboard button and automatic reconnection.

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/screenshots/library-grid.png" alt="Library: cover grid, continue reading"><br><sub>Library: cover grid and “continue reading”</sub></td>
<td width="50%"><img src="docs/screenshots/library-list-night-uk.png" alt="Library: list view, night theme, Ukrainian UI"><br><sub>List view, night theme, Ukrainian interface</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/book-page.png" alt="Book page"><br><sub>Book page: cover, actions, table of contents</sub></td>
<td><img src="docs/screenshots/reader-notes-page.png" alt="Footnotes at the bottom of the page"><br><sub>Reader: footnotes at the bottom of the page</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/reader-menu-green.png" alt="Reader menu with a slider across the book"><br><sub>Menu with a slider across the whole book (green theme)</sub></td>
<td><img src="docs/screenshots/reader-popup-night.png" width="49%" alt="Footnote pop-up, phone, night theme"> <img src="docs/screenshots/reader-settings-uk.png" width="49%" alt="Appearance settings, Ukrainian"><br><sub>Phone: footnote on tap (night theme) and appearance settings</sub></td>
</tr>
<tr>
<td colspan="2"><img src="docs/screenshots/reader-landscape-blue.png" alt="Two-column spread in landscape, blue theme"><br><sub>Landscape: two-column spread (blue night theme)</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/tube-watch.png" alt="Tube: watch page"><br><sub>Tube: watch page with the author's playlist</sub></td>
<td><img src="docs/screenshots/tube-home.png" alt="Tube: home"><br><sub>Tube: home page (<a href="docs/tube.md#screenshots">more</a>)</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/movies-home.jpg" alt="Movies: the catalogue"><br><sub>Movies: the catalogue of the local video library</sub></td>
<td><img src="docs/screenshots/movies-watch.jpg" alt="Movies: watch page"><br><sub>Movies: watch page (<a href="docs/movies.md#screenshots">more</a>)</sub></td>
</tr>
</table>

The books in the screenshots are public-domain editions from [Project Gutenberg](https://www.gutenberg.org/).

## Requirements

- Linux x86_64 with Docker and Docker Compose v2;
- for the sections: any device with a browser on the same network (or the Lamplit apps);
- for the panel: a VNC client on the tablet (e.g. VNC Viewer);
- for hardware transcoding in Movies: Intel graphics (`/dev/dri`, VA-API); on a machine without it remove the
  `devices:` lines of the `media` service in `docker-compose.yml` (FFmpeg then encodes on the CPU);
- for Bluetooth speakers in Music (optional): a Bluetooth adapter on the server, used by `music-out`.

## Quick start

```sh
git clone https://github.com/set-st/lamplit.git
cd lamplit
cp .env.example .env          # set HA_URL (only needed for the panel)
mkdir -p books certs/tls certs/letsencrypt   # certs/: only for https, see below
docker compose up -d --build
```

- Start page: `http://<server>:8080/` (also `/start/`)
- Library: `http://<server>:8080/books/`
- YouTube client: `http://<server>:8080/tube/`
- Movies: `http://<server>:8080/movies/`
- Music: `http://<server>:8080/music/`
- Links: `http://<server>:8080/links/` (and the extensions in `chrome-extension/`, `firefox-extension/`; see [docs/links.md](docs/links.md))
- Panel: VNC at `<server>:5900` (no password)
- Web browser: VNC at `<server>:5901` (no password)

Books only, without the panel:

```sh
docker compose up -d --build proxy reader fb2-converter
```

Afterwards `./manage` shows what runs and restarts, rebuilds or deploys updates ([Control panel](#control-panel)).

## HTTPS (optional)

Everything works over plain `http://<server>:8080`, and old devices (an iPad on iOS 8) keep using it. https with a real
certificate is useful for current browsers and phones; Lamplit gets a free Let's Encrypt certificate **without
opening the server to the internet**: the certificate authority checks a DNS record, not the server, and the name points
to the server's address in the home network.

**What you need:** a domain of your own whose DNS is hosted by [Cloudflare](https://www.cloudflare.com/) (the free plan
is enough). With another DNS provider `tools/cert.sh` needs a different certbot DNS plugin (`certbot/dns-…` image and its
options there and in the `certbot` service of `docker-compose.yml`), and the DNS record is made by hand.

**The easy way — the [control panel](#control-panel):** `./manage`, then `h`:
1. **An API token.** In Cloudflare: My Profile → API Tokens → Create Token → template **"Edit zone DNS"** →
   Zone Resources → Include → Specific zone → your domain → Create. In the panel press `t` and paste it (the input is
   hidden); it is saved to `certs/cloudflare.ini` (`chmod 600`) and checked with Cloudflare.
2. **The certificate.** Press `i`, type the name, e.g. `media.example.com`, and confirm. The panel:
   - creates the DNS record `media.example.com → <this server's LAN address>` in Cloudflare, **DNS only** (an existing
     record is left as it is, with a warning when it points elsewhere);
   - gets the certificate through the DNS check (about a minute), writes `certs/tls/https.conf` for nginx and the
     name lists `certs/tls/https.hosts` / `certs/tls/https.protect` (which Host names nginx answers to and which of
     them need https and the sign-in form);
   - adds `COMPOSE_PROFILES=https` to `.env`, so the optional `certbot` service starts with `docker compose up` and
     renews the certificate from now on.
3. Open `https://media.example.com/` (with `:<HTTPS_PORT>` when `HTTPS_PORT` in `.env` is not 443, e.g. because the
   port is taken on the host). The `h` window shows the token, the certificate with its days left, where the name
   resolves and whether renewal runs; the Checks list gets an **HTTPS** line (yellow below 14 days).

The same from the command line (also over ssh, without the panel):

```sh
tools/manage.sh https token            # asks for the token (hidden); or: echo "$TOKEN" | tools/manage.sh https token
tools/manage.sh https issue media.example.com      # DNS record + certificate; a LAN address of your own: … issue NAME 192.168.1.10
tools/manage.sh https                  # status
tools/manage.sh https renew            # renew now if due
```

**By hand**, without the panel: make the DNS record (`A`, **DNS only**) in Cloudflare yourself, then

```sh
echo 'dns_cloudflare_api_token = <token>' > certs/cloudflare.ini && chmod 600 certs/cloudflare.ini
tools/cert.sh media.example.com
```

**Renewal** is automatic: a certificate lives 90 days; the `certbot` service tries `certbot renew` every 12 hours
(renews in the last 30 days) and nginx reloads itself every 12 hours. The account is registered without an email,
so Let's Encrypt sends no expiry warnings; the panel's HTTPS line shows the days left.

**Pitfalls:**
- **The name does not resolve at home.** Some routers and DNS filters (dnsmasq/OpenWrt "rebind protection",
  FRITZ!Box, Pi-hole, AdGuard) refuse public names that point to a private address; the `h` window then says
  "does not resolve here". Add the name (or the domain) to their exceptions, or a local DNS entry
  `media.example.com → 192.168.1.10`. Check with `nslookup media.example.com`.
- **The Cloudflare proxy (orange cloud)** must stay off: Cloudflare cannot reach a LAN address (the panel warns).
- **Folders owned by root.** Docker creates missing mounted folders as root (`certs/tls` when `proxy` starts before
  them). `tools/cert.sh` puts `certs/` in order by itself, through Docker, without sudo; the [quick start](#quick-start)
  creates the folders first anyway.
- `certs/` is not in git (it holds the Cloudflare token, the certificates/keys and the login hashes in `certs/tls/auth-users.json`); copy it when you move the server.

## Login form for the https address (optional)

By default Lamplit has no passwords on the home network. If the server has an https name (`tools/cert.sh`), all
projects opened via that name can be put behind one sign-in form: every request to the https name needs the signed
`lamplit_session` cookie, and without it the login page is shown in place of the requested page (the address in the
browser stays; after signing in the page opens). LAN addresses (the server's IP, `.local`/`.lan` names) stay
passwordless; plain `http://` to the https name redirects to `https://`.

Several logins can use the form; they live in `certs/tls/auth-users.json` (mode 600, not in git, password hashes only):

```sh
tools/manage.sh auth                   # status: users, on/off, protected hosts, service
tools/manage.sh auth add [LOGIN]       # add a user (password asked twice, hidden; or two lines on stdin)
tools/manage.sh auth set [LOGIN]       # set/change a password (adds the login if missing; that user's sessions end)
tools/manage.sh auth del LOGIN         # delete a user (their sessions end at once)
tools/manage.sh auth on                # turn the form on (needs at least one user)
tools/manage.sh auth off               # turn the form off, keeping the accounts
```

The same is in the server panel (`./manage`): key `a` opens the login form window (users, add, change password,
delete, on/off).

- Passwords are stored only as PBKDF2-SHA256 hashes; `tools/manage.sh auth add|set` applies at once without
  restarting anything (the auth service re-reads the file when it changes). The old single `AUTH_USER` /
  `AUTH_PASSWORD_HASH` in `.env` is moved into the accounts file by the first `auth` command (and is still read until
  then); existing cookies stay valid because the hash does not change. Sessions last `AUTH_TTL_HOURS` (default 720 = 30
  days). Each cookie is HttpOnly, Secure and SameSite=None, signed with its login's hash, so changing or deleting one
  user signs out only that user; the link exchange extensions in the same browser profile can use the site login.
  After 10 failed attempts from one address in 5 minutes the form answers 429. Interface: Ukrainian, English, Russian.
- The login form comes from the small `auth/` service (`lamplit-auth`, port 8091, internal); nginx checks it with
  `auth_request` on every request and proxies `/__login` (the form), `/__logout` and the check. Without accounts (or
  with the form off) the service lets everything through, so the gate is off by default. A corrupt accounts file fails
  closed (the host stays behind the form, nobody can sign in until the file is fixed).
- Which names are protected is not hardcoded in the code or nginx: `tools/cert.sh NAME` writes `certs/tls/https.hosts`
  (`NAME 0;` for nginx's Host check) and `certs/tls/https.protect` (`NAME 1;`: this name needs https and the sign-in
  cookie); nginx includes `/etc/nginx/tls/*.protect`, the `auth` service reads `/tls/https.hosts` (mounted from
  `certs/tls/`) and `AUTH_HOSTS` in `.env` may add more names; `tools/manage.sh auth status` shows the name from
  `certs/tls/https.conf` and `https.protect`. On an older installation whose https was set up before this feature,
  run `tools/cert.sh --prepare` (or re-run `tools/cert.sh NAME`) once to create `certs/tls/https.protect`.
- The gate covers every path of the https name (all sections, `/api/ping`, `/apps/`, the link API), except the PWA's
  public files: `/links/manifest.webmanifest`, `/links/sw.js` and the manifest icons `/links/icon-192.png`,
  `/links/icon-512.png` (Chrome fetches the manifest and icons without cookies, so without this the Android PWA
  install says it cannot be installed). The Android app,
  scripts and the extensions can keep using the LAN address (open, no login), or the extensions work with the cookie
  after you sign in on the site in that browser. The PWA at `https://<name>/links/` signs in with the same form; the
  logout link is `/__logout` and also in the start page footer.

## Apps for Android and desktops

The apps are not in any store: GitHub Actions builds them, and the server offers them on its start page. To put the
newest builds there (both scripts need the GitHub CLI, `gh`, logged in to the repository):

```sh
tools/fetch-android-apk.sh     # Android → apps-data/android/lamplit.apk and its version
tools/fetch-desktop-app.sh     # desktop-linux, -windows, -macos → apps-data/desktop/: AppImage, pacman, deb, rpm, exe, dmg
```

Both end with `tools/apps-index.py`, which writes `apps-data/apps.json`: the apps with their versions, files, sizes and sha256 sums. The apps check a download against them before installing it. The scripts take only the newest successful build from `main`. A push build of the Android app fails without its signing secrets; only a manual run may sign with a debug key.
nginx serves the files as `/apps/…` and the list as `/api/ping` (without any app just `{"app":"lamplit"}`); the start
page reads it, and both apps check a server address and look for updates with it. For older versions of the Android
app Movies also serves the APK at `/movies/app.apk` (`apps-data/android/lamplit.apk`). `./manage` → `p` runs the Android script.
Details: [Android app](docs/android.md), [desktop app](docs/desktop.md).

## Adding books

Put files into `books/` as `Author/Title.epub` (`.epub`, `.pdf`, `.fb2`, `.fb2.zip` are supported):

```sh
scp "Book.fb2" user@server:lamplit/books/"Author Name"/
```

- FB2 is converted to EPUB next to the source within ~5 minutes (the file must stay unchanged for 30 seconds); when
  the books folder is a read-only folder of the server (chosen in Settings), the EPUB goes to `export/fb2/` instead;
- the archive of all books, `export/all-books.zip` (downloaded as `/books-all.zip`), is rebuilt automatically when the
  set of books changes;
- new books appear in the library immediately.

## Services

| Service | Port | Purpose |
|---|---|---|
| `proxy` | 8080, 443 | nginx: the start page, library, reader, book files, ZIP, the apps (`/apps/`, `/api/ping`); front end for all services and Browservice; https once `tools/cert.sh` has a certificate |
| `certbot` | — | optional (profile `https`, switched on by `tools/cert.sh`): renews the Let's Encrypt certificate of the https address (DNS check through Cloudflare) |
| `reader` | (8090) | reader and library — `reader/app.py`, Python stdlib + Pillow (covers) + Jinja2; [details](docs/books.md) |
| `fb2-converter` | — | FB2 → EPUB ([fb2converter](https://github.com/rupor-github/fb2converter)), ZIP builder |
| `vnc-panel` | 5900 | Chromium kiosk + TigerVNC for the Home Assistant panel |
| `vnc-browser` | 5901 | optional: ordinary Chromium (tabs, address bar) over VNC, `browser` profile |
| `tube` | (8095) | YouTube client — `tube/`, Python stdlib + Jinja2 + yt-dlp + FFmpeg |
| `media` | (8096) | local movie library — `media/`, Python stdlib + Jinja2 + GuessIt + FFmpeg (VA-API); [details](docs/movies.md) |
| `music` | (8097) | home music library — `music/`, Python stdlib + Jinja2 + Mutagen + FFmpeg; [details](docs/music.md) |
| `music-out` | host network | music on Google Cast, AirPlay, Squeezebox (port 3483) and Bluetooth devices |
| `link-exchange` | (8098) | links shared between devices — `/links/` and the Chrome/Firefox extensions; `link-exchange/`, Python stdlib + Jinja2; [details](docs/links.md) |
| `auth` | (8091) | the sign-in form for the https name(s) — `auth/`, Python stdlib; accounts in `certs/tls/auth-users.json` (`tools/manage.sh auth add|set|del|on|off`, `./manage` → `a`); cookie sessions, off until a user exists |
| `browservice` | (8080) | optional image-based panel for old Safari, `panel` profile |

The `reader`, `tube`, `media`, `music` and `link-exchange` services have a healthcheck (`docker compose ps` shows `healthy` or `unhealthy`).

Data (not part of the repository):

| Directory | Contents |
|---|---|
| `books/` | the books |
| `export/` | `all-books.zip` (the archive of all books, served as `/books-all.zip`), `fb2/` (EPUBs made from the FB2 files of a read-only books folder) |
| `reader-data/` | `profiles.json` (profiles), `config.json` (the books folder chosen in Settings), `progress.json` (reading positions), `marks.json` (bookmarks and quotes), `thumbs/` (cover cache) |
| `vnc-data/` | browser profile of the panel (Home Assistant login) |
| `web-data/` | profile of the VNC web browser (tabs, logins, downloads) |
| `tube-data/` | `profiles.json` + `users/` (profiles: subscriptions, history, lists), `cookies/` (optional YouTube sign-in per profile), `cache/` (videos, size-limited), `saved/` (videos saved on the server), `img/` (thumbnails) |
| `media-data/` | `config.json` (sources, cache folder), `media.db` (files, folders), `thumbs/` (preview frames), `cache/` (transcoded segments), `subs/`, `profiles.json` + `users/` (positions) |
| `music-data/` | `config.json` (library folder), `music.db`, `art/` (covers, photos), `cache/` (MP3 for old browsers), `bluetooth/` (pairings), `outputs.json` (state of the network devices), `out/` (socket of `music-out`) |
| `link-exchange-data/` | `links.json` — users (collections), their groups and links (the last 500 per user) |
| `apps-data/` | the apps the server offers: `android/lamplit.apk` + `version`, `desktop/` (Linux, Windows and macOS builds + `version`), `apps.json` (`/api/ping`) |
| `data/` | browser profile of Browservice |

## Configuration

`.env`:

| Variable | Default | |
|---|---|---|
| `HA_URL` | — | Home Assistant (or any other page) shown on the panel |
| `PANEL_GEOMETRY` | `768x1024` | VNC panel screen: `768x1024` — iPad portrait, `1024x768` — landscape |
| `HTTP_PORT` | `8080` | library port |
| `HTTPS_PORT` | `443` | https port (works once `tools/cert.sh` has a certificate) |
| `VNC_PORT` | `5900` | VNC port |
| `BROWSER_VNC_PORT` | `5901` | VNC port of the web browser |
| `BROWSER_GEOMETRY` | `768x1024` | screen of the web browser |
| `BROWSER_SCALE` | `1.25` | zoom of the browser UI and pages (`1` = 100 %, `1.5` = larger) |
| `BROWSER_URL` | — | start page (empty: restore the previous tabs) |
| `TUBE_CACHE_GB` | `20` | video cache of the YouTube client; the oldest videos are deleted first |
| `TUBE_CACHE_DAYS` | `30` | cached videos not watched for this many days are deleted (`0` — only the size limit) |
| `TUBE_AUTOUPDATE` | `1` | update yt-dlp on every start of the `tube` container |
| `MEDIA_HOST_DIR` | `/media` | host folder (read-only) in which the movie library's sources are chosen (in its Settings); the transcoding cache is kept in `media-data/` by default |
| `MEDIA_SOURCES` | — | first start only: `name=/host/path,…`; more `MEDIA_*` settings in [docs/movies.md](docs/movies.md#configuration) |
| `TMDB_API_KEY` | — | TMDB key of Movies (descriptions, posters); used when no key is saved in Movies' Settings (a saved key wins) |
| `BOOKS_HOST_DIR` | `/media` | host folder (read-only) in which the library's books folder may be chosen (in its Settings) |
| `MUSIC_HOST_DIR` | `/media` | host folder (read-only) in which the music library folder is chosen (in its Settings) |
| `MUSIC_ROOT` | `/host/blackbox_music` | first start only: the music library folder inside the container (`/host/…` = inside `MUSIC_HOST_DIR`); then Settings |
| `MUSIC_RESCAN_HOURS` | `6` | how often the music library is rescanned (hours) |
| `AUTH_USER`, `AUTH_PASSWORD_HASH` | — | old single login of the sign-in form (kept only until the first `auth` command moves it to `certs/tls/auth-users.json`; normally empty) |
| `AUTH_TTL_HOURS` | `720` | how long a sign-in cookie is valid (hours) |

Reader appearance is configured inside the reader and stored in a cookie per profile and device (`rs_<profile>`).
Defaults, fonts and themes are in `reader/prefs.py` (`SPEC`, `FONTS`, `THEMES`).

## An old iPad as a panel and an e-reader

- **Books full-screen:** open `/books/` in Safari → Share → "Add to Home Screen".
- **Panel:** VNC client → `<server>:5900`; in the connection settings set picture quality to the maximum
  (otherwise colours are reduced) and the touch mode to "touch panel". Old iOS clients do not resize the
  remote screen on rotation, so the orientation is fixed by `PANEL_GEOMETRY`.
- **Keep the screen on:** Settings → General → Auto-Lock → Never; brightness to the minimum.
- **Lock the tablet to one app:** Accessibility → Guided Access.
- **YouTube:** open `/tube/` in Safari and add it to the home screen as well. A video starts in about 5–10 seconds
  (the server prepares it); after that seeking is instant. If YouTube changes something and videos stop playing,
  `docker compose restart tube` updates yt-dlp.
- **Web browser over VNC:** `docker compose --profile browser up -d vnc-browser`, then connect to `<server>:5901`.
  Tap a text field, then open the keyboard with the VNC client's keyboard button.
- **Browservice** (a panel right in Safari, without VNC):
  `docker compose --profile panel up -d --build browservice`, then open `http://<server>:8080/`
  and add it to the home screen. While Browservice is off, `/` shows the [start page](#features).

## Control panel

`./manage` in the repository root is a terminal control panel for the server (Rust + [Ratatui](https://ratatui.rs/)).
It is one static binary built by GitHub Actions from `tui/` and committed here, so it comes with `git clone` /
`git pull`; the server needs no Rust. Run it in the project folder or from anywhere (`~/lamplit/manage`),
also over ssh.

```
 ▣ Server panel  server      · main@3c319d6  ✔ restart media (0 s)
╭ Services ──────────────────────────────────╮╭ Output ──────────────────────────────────────────────────────────────────────────╮
│  ●  certbot         Up 6 hours             ││                                                                                  │
│  ●  fb2-converter   Up 5 days              ││$ tools/manage.sh restart media                                                   │
│▶ ●  media           Up 7 seconds           ││ Container media Restarting                                                       │
│  ●  music           Up 3 days              ││ Container media Started                                                          │
│  ●  music-out       Up 3 days              ││── restart media · done ──                                                        │
│  ●  proxy           Up 6 hours             ││                                                                                  │
│  ●  reader          Up 2 days              ││                                                                                  │
│  ●  tube            Up 31 hours            ││                                                                                  │
│  ●  vnc-panel       Up 2 days              ││                                                                                  │
│  ○  browservice     not created ·opt       ││                                                                                  │
│  ○  vnc-browser     not created ·opt       ││                                                                                  │
╰────────────────────────────────────────────╯│                                                                                  │
╭ Checks ────────────────────────────────────╮│                                                                                  │
│ ✔ Library       200 · 9 ms                 ││                                                                                  │
│ ✔ Start page    302 · 1 ms                 ││                                                                                  │
│ ✔ Movies        200 · 1 ms                 ││                                                                                  │
│ ✔ Tube          302 · 1 ms                 ││                                                                                  │
│ ✔ Music         200 · 2 ms                 ││                                                                                  │
│ ✔ Music devices 200 · 4 ms                 ││                                                                                  │
│ ✔ VNC panel     port 5900                  ││                                                                                  │
│ ✔ HTTPS         87 days · media.example.com││                                                                                  │
╰────────────────────────────────────────────╯╰──────────────────────────────────────────────────────────────────────────────────╯
 ↑↓  select   r  restart   u  start   s  stop   b  rebuild   l  logs   d  deploy   A  start all   p  APK   h  https   ?  help   q  quit
```

- **left:** the services (● running, ○ not created, `·opt` for the optional ones) refreshed every 2 s, and what the
  pages answer through nginx (Library, Start page, Movies, Tube, Music, Music devices), the VNC port and, once there is
  a certificate, the days it has left (HTTPS);
- **right:** the output of the last actions, or (`l` / Tab) the logs of the selected service, followed live;
- **keys:** ↑↓ (or `j` / `k`) pick a service, `r` / Enter restart, `u` start, `s` stop, `b` rebuild the image, `A` start all,
  `d` deploy from git, `p` the Android APK, `T` the tests, `h` https ([token and certificate](#https-optional)), PgUp/PgDn scroll, `?` / F1 all keys, `q` quit. Stop, rebuild and deploy ask
  first; deploy shows the new commits and the plan in a window before anything happens.

Every action runs `tools/manage.sh`, the same panel in bash (also with a menu: run it without arguments) and the
command-line twin for scripts and cron:

- **restart** — enough after editing code that is mounted (`reader/`, `tube/`, `media/`, `music/`, `shared/`, `fb2c/`;
  `music-out` for `music/out*`); `proxy` is recreated rather than reloaded, because the nginx files are mounted one by one;
- **rebuild** — `build` + `up -d --force-recreate`, after a Dockerfile change;
- **deploy** — `git fetch`, the new commits and a plan from the changed files: a restart for mounted code (`shared/`
  restarts `media`, `music`, `tube` and `reader`; `music/out_*` and `music/outputs.py` restart `music-out`, `music/lib.py`
  both `music` and `music-out`), a rebuild for a changed Dockerfile (`music/Dockerfile.out` rebuilds `music-out`) or `vnc/`,
  a recreated proxy for `nginx/`, `up -d` for `docker-compose.yml`, a note for `android/` (fetch the APK once it is built), `desktop/` (`tools/manage.sh desktop` once it is built) and `tui/` (the new `./manage` comes with a later pull); optional
  services only when they run. Then `git pull --ff-only` (local commits not on the remote stop it), the plan, the status.

```sh
tools/manage.sh status                 # services and checks, once
tools/manage.sh check                  # page checks only
tools/manage.sh up                     # start all default services (or: up music music-out); on a fresh clone it
                                       # also creates books/, export/, certs/ and .env (from .env.example)
tools/manage.sh restart media tube
tools/manage.sh rebuild media
tools/manage.sh stop vnc-browser
tools/manage.sh deploy -y              # pull and apply without asking (a failed step: exit code 1)
tools/manage.sh plan                   # what deploy would do (plain lines; ./manage shows it)
tools/manage.sh logs media 200
tools/manage.sh apk                    # fetch the newest Android APK (needs gh)
tools/manage.sh desktop                # fetch the newest desktop app (needs gh)
tools/manage.sh test [args]            # the Python tests in a container (tools/test.sh)
tools/manage.sh https                  # https: status | token | issue NAME [IP] | renew (see HTTPS)
tools/manage.sh auth                   # sign-in form for the https name: status | add [LOGIN] | set [LOGIN] | del LOGIN | on | off
```

Changing the panel: edit `tui/src/main.rs` and push; the "Server panel" workflow builds the binary and commits
`./manage` (as github-actions[bot], `[skip ci]`). To build it by hand without installing Rust:
`docker run --rm -v "$PWD/tui":/src -w /src rust:1-alpine cargo build --release` → `tui/target/release/manage`.

## Useful commands

```sh
docker compose ps
docker compose logs -f reader                       # service logs
docker compose restart reader                       # after editing reader/app.py
docker compose up -d --force-recreate proxy         # after editing files in nginx/
rm -rf reader-data/thumbs && docker compose restart reader     # regenerate covers
docker compose stop vnc-panel && rm -rf vnc-data/chromium && docker compose up -d vnc-panel  # reset the panel login
```

The nginx files are bind-mounted one by one: if your editor replaces the file (e.g. `sed -i`),
use `--force-recreate` rather than `nginx -s reload`.

## Tools

- `./manage` — the control panel (Ratatui); `tools/manage.sh` — the same in bash and for the command line (see [Control panel](#control-panel)).
- `tools/fix_epub_notes.py` — repairs EPUBs (usually converted from FB2) whose footnote links lead
  nowhere: the notes are stored as plain text "1. … 2. …" without anchors. Without `--write` it only checks.
  Needs only Python 3 on the server; the original is saved to `backup/`:
  ```sh
  python3 tools/fix_epub_notes.py "books/Author/Book.epub"            # check
  python3 tools/fix_epub_notes.py --write "books/Author/Book.epub"    # fix
  ```
- `tools/fetch-android-apk.sh`, `tools/fetch-desktop-app.sh`, `tools/apps-index.py` — put the newest app builds into
  `apps-data/` and list them for the start page ([Apps](#apps-for-android-and-desktops)).
- `tools/test.sh [pytest args]` — the Python tests in a throwaway container ([Development and tests](#development-and-tests)).
- `tools/manage.sh auth` — the sign-in form for the https name(s): users in `certs/tls/auth-users.json` — `status`, `add [LOGIN]`, `set [LOGIN]`, `del LOGIN`, `on`, `off` ([Login form](#login-form-for-the-https-address-optional)).
- `tools/md2pdf.py` — Markdown → PDF using Chromium from the panel image (nothing to install on the server).
- `tools/cert.sh NAME` — https with a Let's Encrypt certificate through a Cloudflare DNS check, without opening the
  server to the internet; step by step in [HTTPS (optional)](#https-optional).

## Development and tests

`tools/test.sh [pytest arguments]` runs the Python tests in `tests/` in a throwaway Docker container. The image (`tests/Dockerfile`) holds the packages of the Python services (reader, music, media, tube, link-exchange, auth) and pytest. Example: `tools/test.sh tests/test_reader_store.py -q`. `tools/manage.sh test` and the panel's `T` key run the same.

## Technologies

| Layer | Used |
|---|---|
| Services | Python 3.12 on the standard library (`http.server`, threads, `urllib`, `sqlite3`) — no web framework; Jinja2 templates (Movies, Music, Tube, Books), Pillow (book covers), yt-dlp (YouTube), GuessIt (Movies), Mutagen (Music tags), pyatv and pychromecast (Music on AirPlay and Google Cast), BlueZ + bluez-alsa (Bluetooth speakers) |
| Media | FFmpeg / ffprobe: preview frames, HLS transcoding on demand, Intel VA-API hardware encoding; hls.js in browsers without native HLS |
| Storage | SQLite (Movies, Music), JSON files (profiles, positions, reading progress), plain folders for books and videos |
| Browser side | server-rendered HTML, ES5 JavaScript and `-webkit-` CSS that run on iOS 8 Safari (iPad mini 1) as well as current browsers; no build step |
| Old-device helpers | TigerVNC + Chromium kiosk (Home Assistant panel), [Browservice](https://github.com/ttalvitie/browservice) (pages as images), [fb2converter](https://github.com/rupor-github/fb2converter) (FB2 → EPUB) |
| External data | TMDB API (movie descriptions), DeepL API Free / Google Translate (translations), YouTube through yt-dlp |
| Delivery | Docker Compose, nginx 1.27 as the single entry point, Let's Encrypt certificates (certbot with Cloudflare DNS) |
| Server panel | [`./manage`](#control-panel): Rust + [Ratatui](https://ratatui.rs/), one static (musl) binary built by GitHub Actions; `tools/manage.sh` in bash behind it |
| Android | [Lamplit for Android](docs/android.md): Kotlin + WebView for Android TV / Google TV and phones, minSdk 21, built and signed by GitHub Actions |
| Desktop | [Lamplit for Linux, Windows and macOS](docs/desktop.md): Electron + electron-builder (AppImage, deb, rpm, pacman, NSIS, dmg), built by GitHub Actions |

## Security

Lamplit is a project for a private home network; it was never meant to be published on the internet. By default
there is no authentication on the local network: anyone who reaches the server by its IP or `.local` name can use
every section, change settings and profiles, delete data and start downloads. The optional sign-in form
([Login form for the https address](#login-form-for-the-https-address-optional)) protects every project when opened
through the https name (the server's own domain), but it is not a substitute for keeping the server off the internet:
do not forward any of its ports on the router (8080, 443, 5900, 5901, 3483, 6000–6031) and do not put it behind a
public proxy or tunnel; for access from outside use a VPN into the home network (e.g. WireGuard or Tailscale). The
https address made by `tools/cert.sh` stays local as well: its DNS name points to the server's LAN address and the
certificate is issued through a DNS check, so no port is opened to the internet. Anyone on the network who connects to
5901 gets the web browser with all sites you are logged in to.

Web pages of other sites open in your browser get no access either: nginx answers only to the server's own names. A Host name is accepted when it is an IP address, `localhost`, a one-word name, a name ending in `.local`, `.lan`, `.home`, `.home.arpa` or `.internal`, or the https name that `tools/cert.sh` writes to `certs/tls/https.hosts` (add any other name you use there, one `name 0;` per line); any other name gets 403. Requests that change something (POST and the like) from a page of another site (its Origin or Referer) get 403 too; requests without these headers (the apps, curl, players) pass. The only exception is the link exchange's Chrome/Firefox extensions: their origin may change only `/links/api/`; their links are stored on the server without passwords, like everything else in Lamplit.

Book files are untrusted: the reader keeps only an allowlist of HTML tags and attributes (scripts, inline SVG and MathML and unsafe links are removed) and serves other files of a book as downloads unless they are images, fonts or CSS. API keys saved in Movies' Settings are not shown again (only their last 4 characters).

`music-out` runs on the host network (with `NET_ADMIN` and `NET_RAW` for Bluetooth) and listens on TCP and UDP 3483
(Squeezebox) and UDP 6000–6031 (AirPlay timing and resend requests): allow them from the home network only, e.g.
`ufw allow from 192.168.1.0/24 to any port 3483` and `ufw allow from 192.168.1.0/24 to any port 6000:6031 proto udp`.

The YouTube client is for personal use; downloading from YouTube may be against its terms of service, and downloaded
videos must not be redistributed unless their licence allows it.

## Third-party components

Not included in the repository; downloaded when the Docker images are built:

- [Browservice](https://github.com/ttalvitie/browservice) — MIT;
- [fb2converter](https://github.com/rupor-github/fb2converter) — GPL-3.0;
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense; [FFmpeg](https://ffmpeg.org/) — LGPL/GPL; [Deno](https://deno.com/) — MIT; [hls.js](https://github.com/video-dev/hls.js) 1.7.4 — Apache-2.0 (`tube/vendor/`);
- [Ratatui](https://ratatui.rs/) — MIT (the server panel, built into `./manage`);
- [Jinja2](https://jinja.palletsprojects.com/) — BSD-3-Clause (Movies, Music, Tube, Books); [GuessIt](https://github.com/guessit-io/guessit) — LGPL-3.0 (Movies);
- [Mutagen](https://github.com/quodlibet/mutagen) — GPL-2.0-or-later; [pyatv](https://github.com/postlund/pyatv) — MIT;
  [pychromecast](https://github.com/home-assistant-libs/pychromecast) — MIT; [BlueZ](https://www.bluez.org/) — GPL-2.0;
  [bluez-alsa](https://github.com/arkq/bluez-alsa) — MIT (Music and `music-out`, from PyPI and Debian packages);
- Chromium, TigerVNC, nginx, Pillow — from official Debian/Alpine/PyPI images and packages;
- [Electron](https://www.electronjs.org/) — MIT, and [electron-builder](https://www.electron.build/) — MIT (the desktop
  app: downloaded by `npm ci` when it is built, Electron is inside its packages).

Movie descriptions, posters and photos come from [TMDB](https://www.themoviedb.org/); this product uses the TMDB API but is not endorsed or certified by TMDB.
