*English | [Українська](books.uk.md)*

# Books

`reader/` is a home library and an e-book reader at `http://<server>:8080/books/` (the same pages are at `/read/`), in
the manner of AlReader, for any browser down to iOS 8 Safari, and the Books tab of the [Android app](android.md) and
the [desktop app](desktop.md). EPUB chapters are turned into plain HTML on the server, so a book can be read even
without JavaScript; with it the chapter is laid out in pages for the exact screen.

## What it does

- **Library**: covers (a grid) or a list (grouped by author when sorted by author); sorted by author, title, newest
  (file time) or recently read. The view and the sort are pills and chips at the top; without JavaScript they are
  plain links (`/read/_set?lv=…`, `?ls=…`).
- **Search** by author or title filters the books as you type (case-insensitive, "ё" = "е"); Enter, or a browser
  without JavaScript, asks the server (`/read/search?q=`).
- **Continue reading**: a strip of the 8 books opened last by this profile, with a progress bar on the cover; a tap
  opens the book where it was left. Hidden while searching.
- **A book's page** (`/read/<id>/toc`): cover, author, series and its number, publisher and year, "EPUB · size ·
  N chapters", how much is read; Read / Continue, From the start, Download; the description and subjects; the
  contents (the current chapter marked); the profile's bookmarks and quotes, each with its chapter, % and date, a link
  to its place and Delete.
- **All books in one ZIP**: "Download all books as one archive (ZIP)" in Settings, `http://<server>:8080/books-all.zip`.
  nginx serves the file `export/all-books.zip` that the converter keeps up to date (see below).
- **Profiles**, as in Movies, Music and Tube: "Who is reading?" (the avatar in the header), pick, add, rename, delete
  (not the last one; deleting removes its progress, bookmarks and quotes). The profile is the cookie `bu`; each has its
  own progress, bookmarks and quotes (on the server, shared by all devices) and its own reading settings (per device).
  On the first start, reading saved before profiles existed (one progress and set of marks for everybody) becomes the
  profile "Читач", created by itself.
- **Settings** (`/read/settings`): the interface language, the books folder, the ZIP, profiles. How the text looks is
  set inside a book.
- The header is the same as in Movies, Music and Tube (`shared/`).
- Interface languages: Ukrainian, English, Russian; the first one comes from the browser's language, else Ukrainian.

## Reading

`/read/<id>/` opens the book where the profile left it (or at the start); `/read/<id>/<n>` is chapter `n` (from 0;
`?y=` a place in it as a fraction, `?last=1` its last page). The position is saved when a chapter opens and 0.8 s
after each page turn or scroll.

- **Pages or scroll** (Mode). Pages: the chapter is cut into columns of the screen's size, two side by side on a window
  900 px wide or more (Columns: auto / one / two). Scroll: one long page; a tap anywhere opens the menu.
- **Status line**: the chapter, the clock and the battery at the top; the page in the chapter and the % of the book at
  the bottom, with a thin progress bar. In scroll mode only the clock and the battery, in the top right corner.
- **Turning pages** (pages mode): a tap on the right 30 % of the screen goes forward, on the left 30 % back (or forward
  too: "Tap on the left" → "Forward (one-handed)"), the middle 40 % opens the menu; a horizontal swipe; keys → / PgDn /
  Space forward, ← / PgUp back, Esc closes the menu or a footnote. The last page of a chapter goes on to the next one;
  "End of the book" after the last. Page turn: slide (0.22 s) or instant.
- **Menu** (a tap in the middle): Back to the books, the title, the bookmark of this page; at the bottom the chapter and
  %, a slider over the whole book, ‹ › for the previous and next chapter, Contents, Bookmarks, Appearance and a day /
  night switch.
- **Dimming**: a vertical swipe that starts on the left 10 % of the screen (pages mode) darkens or lightens it in steps
  of 5 %, up to 80 %; also a slider in Appearance.
- **Day and night**: a day theme and a night theme; Now: day, night or by time (night from `nf` to `nto` o'clock,
  checked every 20 s). Seven themes (Day, Paper, Grey, Green, Night, Blue, Black) and Custom (10 background and 10 text
  colours; picking one makes the current theme Custom).
- **Footnotes**: links whose text is a number, `[1]` or `*` and that lead to a note in the book. On tap: a layer at the
  bottom with the note and "Open in the notes"; At the page bottom: under the text of its page, as in a printed book (a
  long note goes on at the bottom of the next page; after the chapter's text the notes left fill whole pages); Link to
  the notes: an ordinary link. Laying out notes at the page bottom is slow on old devices, so only the pages up to the
  shown one are done first, the rest in the background, and the result is kept in the browser's `localStorage` per
  chapter, screen size and text settings (a second visit costs one layout). EPUBs from FB2 whose notes have no anchors
  can be repaired with `tools/fix_epub_notes.py` (see the README).
- **Bookmarks**: the bookmark icon in the menu adds one for the page (its text is the start of the page, up to 200
  characters) or removes the page's bookmarks. **Quotes**: select text (a long press) → "Save quote" (up to 3000
  characters); saved quotes are highlighted in the text. Both are listed on the book's page.
- **Without JavaScript**: a bar at the top with ← Books, Contents, Download, A− / A+ (font size by 2 px) and Night /
  Day (links to `/read/_set` that store the cookie and come back), the chapter as one page and Back / n of N / Next
  links under it.
- **Android app**: the book page (`/read/<id>/<n>`) takes the whole screen (no system bars, no tab bar). The page asks
  the app for the battery (`MediaApp.battery()`, every minute) and for the screen (`MediaApp.screen()`: the camera
  cutout and the corner radii), so the status lines go around the camera and keep clear of the rounded corners, and the
  text starts below the camera. Elsewhere the battery shows where the browser tells it (Chrome); iOS Safari does not.
  The desktop app hides its rail on a book page.
- **iOS home screen**: Safari → Share → "Add to Home Screen" (icon `/read/_icon.png`) opens the library full screen;
  links stay inside it, downloads (`?dl=1`) and the ZIP go out to Safari.

### Reading settings

Set in a book: a tap in the middle → Appearance. They are stored in a cookie per profile on each device; the key names
are those of `SPEC` at the top of `reader/app.py`.

| Setting | Key | Values | Default |
|---|---|---|---|
| Font | `ff` | Georgia, Times, Palatino, Helvetica, Verdana, Courier | Georgia |
| Font size | `fs` | 12–44 px, step 1 | 20 |
| Line spacing | `lh` | 1.0–2.4, step 0.05 | 1.5 |
| Alignment | `al` | justified, left | justified |
| Hyphenation | `hy` | on, off | on |
| First-line indent | `ind` | 0–4 em, step 0.5 | 1.5 |
| Paragraph spacing | `ps` | 0–1.5 em, step 0.1 | 0.2 |
| Left and right margins | `mh` | 0–100 px, step 4 | 20 |
| Top and bottom margins | `mv` | 0–80 px, step 4 | 8 |
| Columns | `co` | auto, one, two | auto |
| Status line | `st` | show, hide | show |
| Page turn | `an` | slide, instant | slide |
| Tap on the left | `tz` | back, forward | back |
| Footnotes | `fn` | on tap, at the page bottom, link | on tap |
| Mode | `md` | pages, scroll | pages |
| Day theme | `dt` | the 7 themes, custom | Paper |
| Night theme | `nt` | the 7 themes, custom | Night |
| Now | `dn` | day, night, by time | day |
| Night by time: from / to | `nf` / `nto` | 0–23 h | 22 / 7 |
| Custom colours | `cbg` / `cfg` | 10 swatches each | `#f7f3ea` / `#1a1a1a` |
| Screen dimming | `dim` | 0–80 %, step 5 | 0 |
| Language | `lg` | uk, en, ru | from the browser |

The same cookie keeps the library's view (`lv`: grid, list) and sort (`ls`: author, title, added, read). Changing the
mode or the language reloads the chapter at the same place.

## Formats

- **EPUB**: read in the reader. From the package the book's page shows the publisher and year, the description, the
  subjects and Calibre's series and series number; the contents come from the NCX (else the EPUB 3 nav). The
  cover is the declared one (`meta name="cover"`, `cover-image`), else the image of the guide's cover page or a file
  named "cover", else a portrait picture from the first three chapters.
- **PDF**: not read in the reader; "Read" opens the file itself in the browser. A PDF badge on the cover; no cover
  picture, no progress.
- **FB2** / **FB2.ZIP**: shown once the converter has made an EPUB of it.

The author is the first folder of the file's path (files at the top have none) and the title is the file name, in the
library and on the book's page alike.

## FB2 converter

The `fb2-converter` service (`fb2c/watch.sh`, [fb2converter](https://github.com/rupor-github/fb2converter) v1.78.5)
goes through the books folder, then waits 5 minutes, and again:

- each `*.fb2` / `*.fb2.zip` becomes `<the same name>.epub` next to it; when that folder cannot be written (a folder of
  the server, mounted read-only) the EPUB goes to `export/fb2/<the same path>.epub`, and the library shows it as if it
  were next to its FB2;
- skipped: files that already have their EPUB, a Calibre book folder (`metadata.opf` and an EPUB in it), files changed
  less than 30 s ago (still being copied), and files that failed before (the list is in `/tmp` of the container, so a
  restart tries them again);
- after each pass `fb2c/build_all.py` rebuilds `export/all-books.zip` if the set of books (names, sizes, times) has
  changed: EPUB and PDF files, stored without compression, with their paths (`Author/Title.epub`), plus `export/fb2`
  when the books folder is not the built-in one.

## The books folder

Settings → Books folder → "Change the folder": the built-in `books/` (the folder in the repository) or a folder of the
server. `docker-compose.yml` mounts `BOOKS_HOST_DIR` (in `.env`, default `/media`) read-only as `/host` in both the
reader and the converter; the picker shows its subfolders (not hidden ones, not Synology's `@eaDir`) and only accepts
folders under `/books` or `/host`. The choice is kept in `reader-data/config.json` (`root`), which the converter reads
too; when the folder disappears, the built-in one is used.

Books are the EPUB and PDF files in the folder and its subfolders (hidden files and folders are skipped). New files
appear at once: the folder is read on every library page.

## How it works

- `app.py`: the HTTP server (Python standard library, port 8090), the pages (Jinja2 templates), EPUB parsing, the
  covers (Pillow). Routes:

| Address | |
|---|---|
| `/books/`, `/read/` | the library; `/read/search?q=` the search without JavaScript |
| `/read/settings`, `/read/settings/browse?p=` | settings, the folder picker |
| `/read/who[?m=1]`, `/read/api/use?u=`, POST `/read/api/profile` | profiles |
| `/read/<id>/` | continue reading (or start) |
| `/read/<id>/<n>` | chapter `n` |
| `/read/<id>/toc` | the book's page |
| `/read/<id>/cover.jpg` | the cover thumbnail |
| `/read/<id>/file/<name>[?dl=1]` | the file itself (EPUB, PDF); `?dl=1` downloads it |
| `/read/<id>/res/<path>` | images and other files inside the EPUB |
| `/read/_set?k=v&r=<url>` | change settings without JavaScript, then go back |
| POST `/read/_pos`, `/read/_mark` | save the position; add or delete a bookmark or quote |

- A book's `<id>` is the first 12 hex digits of the SHA-1 of its path inside the books folder.
- A chapter is the chapter's `<body>` cleaned with an allowlist of tags and attributes: scripts, styles, classes, event handlers, inline SVG and MathML (an SVG cover becomes its image) and unsafe links go; its links lead to other
  chapters (`/read/<id>/<n>`) or to `/read/<id>/res/…`. Files inside a book are served from `/res/…` as they are only for images, fonts and CSS; anything else (XHTML, scripts) only as a download.
- A parsed book (spine, contents, metadata, cover candidates) is kept in memory by file and time (up to 50 books).
- Covers are made once: 300×450 at most, JPEG quality 82 (about 25 KB), in `reader-data/thumbs/<id>-<time>.jpg`
  (`.none` when a book has none); a new version of the file gets a new one. A background thread makes them all at
  start; the library loads them as they come near the screen.
- `templates/`: `base.html` (the library's pages, with the header from `shared/`), `library.html`, `book.html`,
  `settings.html`, `browse.html`, `who.html`, `read.html` (the reading page, its own themes).
- `static/` (ES5): `reader.js` (pages, footnotes, menu, settings, bookmarks, quotes), `lib.js` (cover loading, search
  as you type), `lib.css`, `reader.css`. They are served with a content hash in the address.

## Data and cookies

| Where | What |
|---|---|
| `reader-data/profiles.json` | profiles: id, name, colour |
| `reader-data/progress.json` | per profile, per book path: chapter, place in it, chapters, time |
| `reader-data/marks.json` | per profile, per book path: bookmarks and quotes |
| `reader-data/config.json` | the books folder |
| `reader-data/thumbs/` | cover thumbnails (made again when missing) |
| `export/all-books.zip`, `export/fb2/` | the ZIP; EPUBs made from FB2 of read-only folders |
| cookie `bu` | the profile of this browser (a year) |
| cookie `rs_<profile>` | the reading settings, the library's view and sort, the language (a year); a browser from before profiles still has `rs`, which is read when `rs_<profile>` is missing |

Progress and marks are keyed by the book's path, so a renamed or moved file starts afresh. To back up: `books/` and
`reader-data/` (without `thumbs/`); `export/` is made again by the converter.

## Setup

- `docker-compose.yml`: `reader` (`book-reader`, built from `reader/Dockerfile`: Python, Pillow, Jinja2; user
  1000:1000) mounts `reader/` as `/app`, `books/` read-only, `reader-data/` as `/data`, `shared/`, `export/`
  read-only and `BOOKS_HOST_DIR` as `/host`. `fb2-converter` mounts `books/` (writable), `fb2c/`, `export/`,
  `reader-data/` read-only and the same `/host`.
- nginx: `/books/` and `/read/` go to the reader; `/books-all.zip` is the ZIP; `/favicon.ico` is the reader's. Deeper
  addresses under `/books/` (`/books/<author>/`) are the old listing of the built-in `books/` folder for iBooks: nginx's
  own folder index (`nginx/books.xslt`), a tap on a file opens it (`?dl=1` downloads).
- Environment of the reader (defaults in `app.py`, not set in `docker-compose.yml`): `BOOKS` (`/books`), `HOST_DIR` (`/host`), `CONVERTED`
  (`/export/fb2`), `DATA` (`/data`), `SHARED` (`/shared`).
- The code is mounted, so after a change in `reader/` (or `shared/`) a restart is enough: `tools/manage.sh restart
  reader`, or `tools/manage.sh deploy` / `./manage` (a `git pull` and what it needs), which also rebuild after a change of
  `reader/Dockerfile` and restart or rebuild `fb2-converter` for `fb2c/`.
