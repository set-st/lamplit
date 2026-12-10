*English | [Українська](movies.uk.md)*

# Movies: a local video library for any browser

`media/` is a small service that shows the movies and TV shows from your disks as folders with preview frames and
plays them in any browser, from iOS 8 Safari on an old iPad to current desktop browsers. It needs nothing from the
internet: what you see is your folder tree, with readable names and a frame picked from the middle of each video.
Descriptions (title, year, genres, cast) can be added per video, typed in or looked up on TMDB on request.

Address: `http://<server>:8080/movies/`.

## Screenshots

<table>
<tr>
<td width="50%"><img src="screenshots/movies-home.jpg" alt="Start page: the catalogue"><br><sub>Start page: continue watching and the catalogue with filters (winter look of the search field)</sub></td>
<td width="50%"><img src="screenshots/movies-watch.jpg" alt="Watch page"><br><sub>Watch page: quality, audio and subtitles, external players, the description with cast and their roles</sub></td>
</tr>
<tr>
<td><img src="screenshots/movies-episode.jpg" alt="An episode"><br><sub>An episode: its title and summary translated, the original title in brackets; series and season apart in the path</sub></td>
<td><img src="screenshots/movies-folders.jpg" alt="Folders"><br><sub>Files (iPad landscape): folders named by the series they hold, the folder's own name below</sub></td>
</tr>
<tr>
<td><img src="screenshots/movies-colls.jpg" alt="Collections"><br><sub>Collections: franchises and themes, the posters of their movies fanned out</sub></td>
<td><img src="screenshots/movies-coll.jpg" alt="A collection"><br><sub>A franchise: its parts in the order of their years</sub></td>
</tr>
<tr>
<td><img src="screenshots/movies-people.jpg" alt="People"><br><sub>People: everyone from the descriptions, with photos and search</sub></td>
<td><img src="screenshots/movies-person.jpg" alt="A person"><br><sub>A person (iPad landscape): photo, dates, translated biography, their movies</sub></td>
</tr>
<tr>
<td><img src="screenshots/movies-series.jpg" alt="A series"><br><sub>A series whose seasons lie in separate folders</sub></td>
<td><img src="screenshots/movies-tv.jpg" alt="TV mode"><br><sub>TV mode (the Android TV app): a remote moves the focus frame</sub></td>
</tr>
<tr>
<td colspan="2"><img src="screenshots/movies-phone-home.jpg" width="32%" alt="Phone: start page"> <img src="screenshots/movies-phone-watch.jpg" width="32%" alt="Phone: watch page"> <img src="screenshots/movies-phone-person.jpg" width="32%" alt="Phone: a person"><br><sub>Phone: start page, watch page, a person</sub></td>
</tr>
<tr>
<td colspan="2"><img src="screenshots/movies-themes.jpg" alt="Seasonal looks of the search field"><br><sub>The search field through the year: New Year, winter, Valentine's Day, spring, Easter, summer, Ukrainian holidays, autumn, Halloween, a profile's birthday</sub></td>
</tr>
</table>

The screenshots show the author's own library; posters, photos and descriptions come from [TMDB](https://www.themoviedb.org/).

## Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Scanning the library](#scanning-the-library)
- [Preview frames](#preview-frames)
- [Names without metadata](#names-without-metadata)
- [Descriptions (TMDB or by hand)](#descriptions-tmdb-or-by-hand)
- [Movies in several files or versions](#movies-in-several-files-or-versions)
- [People](#people)
- [Without a description](#without-a-description)
- [Collections](#collections)
- [Playback: original or transcoded](#playback-original-or-transcoded)
- [External players](#external-players)
- [Subtitles and audio tracks](#subtitles-and-audio-tracks)
- [Seasonal look](#seasonal-look)
- [Profiles and positions](#profiles-and-positions)
- [Background work and the slow network share](#background-work-and-the-slow-network-share)
- [Routes](#routes)
- [Configuration](#configuration)
- [Data](#data)
- [Android app](#android-app)
- [Technologies](#technologies)
- [Limitations](#limitations)

## What it does

- Folder view of one or more library roots with 2×2 collages of the contents; videos as cards with the preview
  frame, duration, resolution, episode code (S05E01), progress bar and a "watched" check mark.
- Start page: the catalogue, with continue watching (and a holiday shelf in its days) above it, whatever the filters. "Files" (`files`):
  root folders, what is being transcoded, recently added files. Search by any part of the path.
- Watch page: the player, quality (original or 1080p/720p/480p/360p, never above the source), audio track,
  subtitles, previous/next file in the folder, autoplay of the next one, mark as watched/unwatched, file details.
- "Open in a player": the original file in VLC, MX Player, mpv, IINA, Infuse etc. Also a plain link and a download.
- Descriptions: title, year, genres, overview, cast and directors, typed in or filled from TMDB; pages of a person
  and a genre with their videos.
- Profiles without passwords ("Who is watching?"), each with its own positions and watched marks.
- A header indicator with a panel of background work (scanning, analysis, preview frames, transcodes).

## Architecture

```
browser ──▶ nginx :8080 /movies/ ──▶ media :8096 (Python stdlib, ThreadingHTTPServer)
                                        ├─ lib.py        scanner, ffprobe analysis, preview frames, SQLite
                                        ├─ play.py       HLS transcoding on demand, subtitles
                                        ├─ meta.py, colls.py, people.py, episodes.py, seasons.py
                                        │                descriptions, collections, people, episode texts, looks
                                        ├─ app.py        HTTP: routes, POST handling, files, HLS
                                        ├─ ui.py, texts.py, pages/*.py   what each page shows (data)
                                        └─ templates/ (Jinja2), static/ (app.css, app.js, player.js)
/media (host) ─▶ /host (read-only: the sources are read)   ./media-data ▶ /data
./media ▶ /app (ro)   ./shared ▶ /shared (ro: styles and templates shared with Music and Tube)
./tube/vendor ▶ /vendor (ro: hls.js)   ./apps-data ▶ /apps (ro: the Android APK)
/etc/localtime (ro: local time zone, seasonal looks change at local midnight)
/dev/dri/renderD128 (Intel graphics, VA-API)
```

The image is `python:3.12-slim` with ffmpeg and the Intel VA-API drivers (`i965` for Haswell…Coffee Lake,
`iHD` for newer). The app runs as uid 1000 with the group of the render device. The code is mounted read-only from
`./media`, so changes need only `docker compose restart media`. hls.js is shared with Tube (`tube/vendor/`).

Pages: a function in `pages/<area>.py` computes the values, a Jinja2 template in `templates/<area>/` draws them
(autoescaped; shared macros — cards, grids, tabs — in `templates/parts/`; every page extends `templates/base.html`;
texts come from `texts.py` through `t('key')`). Styles and scripts are files in `static/`, served under a
content-hash URL and cached for a year; pages and JSON are gzipped. The conventions are noted at the top of `web.py`.

## Scanning the library

`lib.scan()` runs at start and every `MEDIA_RESCAN_HOURS` (6 by default); Settings has a "Rescan" button.

1. **Walk.** `os.scandir` over each configured source (folders under `/host`; an unavailable or empty one is skipped and keeps its files), skipping hidden folders, NAS system folders (`@eaDir`, `#recycle`,
   `$RECYCLE.BIN`…) and the "Do not scan" list (seeded from `MEDIA_EXCLUDE`). Video files are recognised by extension (mkv, mp4, avi, mov, wmv, ts, m2ts,
   webm, mpg, vob, flv…), files under 1 MB are ignored. ~2000 files on a network share take a few seconds.
2. **Diff.** New files are added, missing ones removed (with their previews), changed ones (size or mtime) are
   analysed again. A file's id is the first 12 hex digits of SHA-1 of its relative path, so ids and positions
   survive rescans.
3. **Folders.** The `dirs` table holds every folder with its recursive video count, newest file and the 4 files for
   the collage (the first files of different subfolders, so a show's collage shows several seasons).
4. **Analysis.** 3 workers run `ffprobe` on each new file: duration, size, display aspect ratio, video codec, profile,
   pixel format, frame rate, audio and subtitle tracks with languages and titles. An AVI on the share takes ~2.5 s
   (ffprobe reads its index at the end), an MKV ~0.4 s.

A file opened before the analysis reached it is analysed on the spot.

A file the share fails to read (a timeout, an I/O error) is not marked broken at once: it is tried again after 15 minutes, then after a doubling pause, and given up after 5 failures (previews work the same way).

## Preview frames

For every video `lib.make_thumb()` looks at up to 9 frames between 30 % and 70 % of the duration, starting from the
middle and going outwards. One ffmpeg call per frame writes a 480-px JPEG and a 96×54 grayscale copy for scoring.
For each grayscale frame:

- letterbox bars are ignored: rows at the top and bottom that are black across the whole width, the same number on
  both sides (so a dark edge of the picture is not taken for a bar);
- **mean brightness** must be 50–185 (of 255): no fades, night scenes, credits or white flashes;
- **contrast** (standard deviation) at least 22: no flat frames;
- **sharpness** (mean difference between neighbouring pixels) raises the score, so motion blur loses.

Score = contrast + 2.5 × sharpness − 0.7 × |brightness − 112|; frames that pass the limits always win over the
ones that do not. The search stops early once a clearly good frame is found (after at least 3). If the chosen frame
has letterbox bars, they are cropped off. Two workers make previews; files of the folder being viewed go first, then
the collage files of its subfolders, then the rest, newest first. Pages show a placeholder and swap in the frame
when it is ready (`api/thumbs`). Previews are stored in `media-data/thumbs/` (~30 KB each).

## Names without metadata

- File title: extension removed, dots and underscores become spaces (when the name has no spaces), release tags
  cut off from the first one on (1080p, BluRay, WEB-DL, x264, HEVC, LostFilm…), an episode code is always kept:
  `StarGate.SG-1.S05E01.HEVC.mkv` → "StarGate SG-1 S05E01".
- Folder title: the same, plus leading `[site]` tags removed:
  `[TorrentCouch.com].The.IT.Crowd.S01…Complete.WEB-DL` → "The IT Crowd S01 S02 S03 S04 S05 Complete".
- Episode badge: `S05E01`, `s02e12`, `1x05`.
- Sorting is natural (2 before 10). The full path is shown on the watch page.

## Descriptions (TMDB or by hand)

Every video can get a description kept in the local database (`media.db`, tables `meta`, `people`, `credits`):
title, original title, year, genres, overview, directors (creators for series) and cast with roles; for an episode
also the series title, season, episode and episode title. Nothing is fetched by itself: the library works without it,
and TMDB is asked only when you press a button.

- **Watch page → "Edit description"** opens a form. The search box is filled from the file name by
  [GuessIt](https://github.com/guessit-io/guessit) (title, year, movie or episode, season and episode; our own
  `S01E02`/`1x02` reading wins for the episode code). "Search TMDB" lists movies and series (the guessed kind first,
  with the year first, then without it) with small posters; picking one fills the form (in the interface language;
  an overview missing in that language is taken in English). Everything can be changed or typed in by hand before
  saving; cast is one per line, `Name — role`.
- **Series:** with "Apply to the other episodes of this series in the folder" (on by default for the first save), the
  series part (title, year, genres, overview, creators, cast) is copied to every episode in the series folder (the
  parent of `Season NN` folders, else the file's folder); season and episode come from each file name, episode titles
  from TMDB (one request per season; a title TMDB has only as a placeholder like "Серія 21" is taken in English).
  212 StarGate SG-1 episodes took 16 s.
- **Shown:** the title on cards and pages (`S05E01 · Enemies (2)` for episodes); on the watch page year, original
  title, genres, a TMDB link, overview, directors and cast with roles. Genres and people are links: a person page and
  a genre page list their videos, a series once (its folder; when its seasons lie in separate folders among other things, a page of those folders, `series?k=…`) however many episodes. Genres have their tab in the catalogue; search also looks in titles, genres and names, and shows matching people first.
- **Catalogue** (the start page; header → "Catalogue"; also `catalog`): every described movie, and every described series once (a card
  for its folder with the number of episodes). Filters: text (title, original title, year, genre, any person), movies
  or series, genre, decade or year, watched or not (a series counts as watched when all its episodes are); sorting by
  title, year (both ways) or recently added; 48 at a time with "More". Tabs: **People** (everyone with the number of
  videos, search, actors or directors, by count or name), **Genres**, **Years** (by decade). A person page and a genre
  page are the catalogue with that filter fixed, so the other filters and sorting work there too. Years, genres and
  people on the watch page link here.
- **Library changes.** A file that was moved or renamed (same size and the same name or modification time, one
  candidate only) keeps its row: the analysis, the preview, the description and every profile's position follow it.
  New episodes that appear next to described episodes of a series (the same folder or a sibling `Season NN`) get the
  series description with their own season/episode, and the episode title from TMDB in the language the series was
  filled in. Descriptions of removed files stay in the database, so a file that comes back (a share that was down, an
  exclusion undone) has its description again; they are not shown while the file is gone.
- **People** are matched by TMDB id, else by name, so the same actor in different videos is one person.
- The key is set in Settings (or `TMDB_API_KEY`); a v3 "API Key" goes as `api_key`, a v4 "Read Access Token" as a
  Bearer header. It is checked on saving. Posters in the search results are loaded by the browser from
  `image.tmdb.org`.
- **Poster and backdrop.** Picking a TMDB result also takes its poster and backdrop; on saving, the server downloads
  them once (`w342` poster, `w1280` backdrop, ~100–400 KB) to `media-data/art/poster|backdrop/`, so pages never load
  images from the internet. Episodes of a series share the same files. The watch page shows the description over the
  dimmed backdrop with the poster on the left; the edit form shows both with a "Remove" button. On cards the poster of a movie (and of a
  series, on its catalogue card) covers the left part of the preview frame, with a soft shadow on its right edge
  (`box-shadow`, which every supported browser down to iOS 8 Safari draws); episode cards keep just their frames. A folder
  card shows the posters inside it (newest first, each once; per profile in
  Settings: how many, 0–15, 4 by default, the spread in degrees between the outer cards, 21 by default, and the order: newest first or random (any of
  the folder's posters, shuffled on every page load); the more
  posters, the tighter they lie). With more than 6 posters there is no fan and no frames behind: the posters go in a
  straight row across the whole card, each overlapping the next, the newest on the left and on top: one lies over the left part of the collage like
  on a movie card, several are fanned out over it like slightly turned playing cards (`transform: rotate`).
- **Leftovers of removed files** (Settings → "Leftovers of removed files"): descriptions and every profile's
  positions of files that are no longer in the library, their transcode segments and subtitles, and posters/backdrops
  no description uses. Files of an unavailable source are not counted (the scan keeps them in the library). Each
  scan notes since when a leftover exists and removes the ones older than `MEDIA_TAIL_DAYS` (30) days, unless a
  source was unavailable during that scan; the button removes them all at once.
- Descriptions belong to the file id (its path); rescans and the full rebuild keep them.

## Movies in several files or versions

A movie split into files (`Segun (1980) CD1…CD8`, `part 1`, `disc 2`, `часть 3`) is one entry of the catalogue:

- files of **one folder with the same description** (the same TMDB id, or the same title and year) make one entry,
  keyed by its first part (natural order of the names); its card says how many parts there are, the watch page has
  the part in its title (`· 3/8`) and a row of part buttons; "Next" and autoplay go through the folder anyway;
- the description form of such a file has "Apply to all parts of the movie in the folder": files of the folder named
  the same but for the part number (`CD`, `disc`, `disk`, `dvd`, `part`, `pt`, `часть`, `частина`, `ч` with a number)
  get the same description at once.

"Previous"/"Next" and autoplay: a movie in several files goes through its parts and stops after the last one; an episode
goes through its series in season/episode order, across season folders (S01 → S02); anything else through its folder.

**Versions.** Other copies of a described movie (a 1080p and a 720p file, `Plex Versions/Optimized for TV`, in any
folders) are the same entry too: files described alike that are not parts of one another. The card shows the best one
(height, then size) and says how many versions there are, with a copies badge (⧉ N) on the frame, also in folders; the watch page has a "Version" list (resolution, codec,
size, folder) that opens the chosen copy from the same moment (`watch/<id>?t=<seconds>`). A version can itself be in
parts. Collections keep a movie whichever of its files it was added by.
Under the player, "Files: N" lists every file of the movie (each version and part) with its path, size, length,
resolution and codecs; the one playing is marked, a tap on another opens it.
Copies share one description: it is stored once, with the first file of the best copy, and the other copies point to it
(`meta_link`); editing any copy edits it for all of them, unless the edit makes it another movie (then that copy gets
its own). Positions and technical details stay per file; a preview picked for one copy (the picker or "Preview from this frame") is copied to the other copies (the same part of each). When the main copy loses its description or its file
is gone for good, the description moves to another copy. Parts of one copy keep their own descriptions; in folders and
on the watch page each part's title says which part it is ("Shogun · part 2/8"), the catalogue card shows the movie.

Nothing has to be configured: it works for any such set; describing the parts differently splits them again.

## Titles in the interface language

A description keeps its title in the language it was taken in. When that is another language than the interface's,
or TMDB had no translation then (the title is the original one, like "Blackadder"), the title shown everywhere
(cards, sorting, search, pages) is looked up once per language and kept (`titles.py`, table `title_tr`): TMDB's
title in this language; when TMDB has none, its Russian title translated into Ukrainian by machine (and the other way
round), so "Blackadder" reads "Чорна гадюка". A movie whose original language is the interface's keeps its title. The
lookup runs in the background when a page is opened; the titles show from the next page.

Folders are named the same way when everything in them is described and is one movie or one series: the card,
the page title and the breadcrumbs show its title ("Чорна гадюка", the folder's own name "Black Adder" goes to the
caption); a season's folder inside a series' folder reads "Season 6", a folder with one season of a series whose
other seasons lie elsewhere reads "Gravity Falls · Season 1" (in the breadcrumbs two steps: the series, leading to
its page, and the season). Other folders keep their names.

## Episode titles and summaries

A series' episodes show their own title and summary in the interface language: the watch page of an episode has the
episode's title (a translated one with the English original in brackets) and summary, the series description folds under "About the series"; folder pages and titles use the
translated episode titles too. TMDB gives them per season (`episodes.py`): what it has only in English (a placeholder
title like "Episode 21", an empty summary) is translated once — DeepL with a hint what the texts are, Google if
that fails — one request per season, and kept (`ep_text`); a failed translation is tried again after 6 hours. The
watch page fetches its season when it is opened (the first time takes a couple of seconds), a folder page fetches
the seasons of its episodes in the background. "Correct the episode translation" (`ep/<id>/tr`) edits the title and
summary with the English original shown; an empty field returns to the automatic text.

## People

The People tab of the catalogue: everyone in the credits as photo cards (name, how many titles, "director"), 24 at a
time with "Show more", a search field for a name on top, a role filter and sorting (by count or by name). A person's
page: the photo, roles, dates and place of birth, the biography (in the interface language, else in English; a long
one is cut with "more"), the TMDB link, and their titles in the library (newest first, the catalogue's filters), each captioned with what the person is in it
(the character, "director", "creator" of a series). Character names are shown in the interface language: the names
on a page that have no translation yet are translated at once in one request (DeepL with its key, as separate texts
with a hint that they are character names; else Google, one per line) and kept in `media.db` (`role_tr`), so each
name is translated once per language. The cast on a watch page is translated the same way.
"Correct the translation" on a person's page (`person/<id>/tr`) edits their character names (a name's translation is
shared by everyone it appears with; empty shows the original) and the biography's translation (empty forgets it).

Photos and biographies come from TMDB (`person/<id>`) for people with a TMDB id, kept in `media.db` (`person_info`,
by TMDB person, so re-saving a description keeps them) and the photos in `media-data/art/profile/`. Opening the
People tab fetches everyone still missing in the background, four requests at a time, the most frequent people
first (the tab shows the progress); opening a person's page fetches that person right away. Nothing is fetched
without a TMDB key.

A biography TMDB has only in another language gets a "Translate" button (`person/<id>?tr=1`): the server sends it
to Google Translate's free endpoint (the Chrome dictionary one, `translate_a/single?client=gtx` as a fallback; no key,
nothing but the biography's text; with a DeepL API key in Settings, DeepL first and Google only when it fails), keeps the result in `media.db` (`person_tr`) and from then on shows it, marked
"machine translation" with the original a tap away. Nothing is translated without the button.

## Without a description

Settings → "Without a description": the folders to look in (any library folders, each with its subfolders; nothing is
looked at until one is chosen) and the list of what is not described in them, each line with a "Describe" button
(the edit form; saving returns to the list). To keep the list short:

- episodes (`SxxEyy`, `S.01.E.01`, or three and more numbered files in a folder: `001. Пылесос`) make one line per
  series folder (the parent of `Season N`), with how many of its episodes are undescribed: describe one and tick
  "Apply to the series";
- files of one folder that all start alike (`Segun (1980) CD2…CD8`) make one line ("Parts");
- a subfolder of five and more files where nothing is described makes one line ("Folder");
- the rest, one line per file. At most 300 lines.

The folders are kept in `config.json` (`nometa_dirs`).

## Collections

Hand-made groups of catalogue entries, a tab of the catalogue (`colls`):

- **Franchise** ("Harry Potter", "Star Wars"): its parts in the order of their years. **Theme** ("New Year movies"): by title.
- A member is a catalogue entry: a movie, or a whole series at once (its key, so new episodes are in it too). A moved
  movie file stays in its collections.
- **Gone entries:** a member whose files left the library (deleted, renamed beyond recognition) is not dropped: the
  collection page lists it in red under "Not in the library" (its title and poster while its description is still kept,
  see leftovers; else its bare key) with a "Remove" button, and its card on the Collections tab shows "missing: N". A
  movie still counts as present while another copy of it (the same TMDB id, or title and year) is in the library; when
  the file comes back the entry returns to the collection.
- **Creating:** on the Collections tab (name and kind), or on a watch page: "Add to collection" → an existing one, or the
  name of a new one.
- **Editing** (`coll/<id>?e=1`): rename, change the kind, delete (the videos stay), remove entries, add entries found by
  title, year, genre or person, or by a TMDB keyword (`kq=`: the entries tagged with it, one by one or "Add all"; the
  keywords come from "Find franchises and themes").
- **From TMDB** (with a TMDB key): "The whole franchise from TMDB" on a movie's page takes the TMDB collection the movie
  belongs to, creates it here (or uses the one made from it before) and adds every part that is in the library;
  "Find the parts on TMDB" in a franchise's editor looks up the TMDB collection by its name. Parts that are not
  described with their TMDB id are not found; they can be added by hand.
- The watch page and the series page list the collections an entry is in.
- **Finding franchises** (a page of its own: Collections → "Find franchises and themes on TMDB…", `colls/find`; with a TMDB key): "Find franchises" asks TMDB, in the
  background, which collection each described movie with a TMDB id belongs to (once per movie, kept in `media.db`;
  "Check all movies again" asks anew). The TMDB collections with two and more library movies that are not a collection
  here yet, and collections made from TMDB that miss some of their library movies, are listed with their posters:
  "Create" / "Add", "Dismiss" (not shown again until "Bring back dismissed"), "Accept all". Nothing is created without
  a press. The same requests also fetch each described movie's and series' TMDB keywords.
- **Themes from TMDB keywords**: keywords (in English) shared by three and more library entries are suggested as
  themes, the most common first, without TMDB's mood tags ("hilarious", "excited"…) and similar noise; each with its
  posters, a name field (rename "Christmas" to "Новорічні" before creating), "Create" / "Add" (a theme made from that
  keyword misses some entries), "Dismiss". A search field finds any keyword of the library by part of its name
  (`colls/find?kq=christmas`), however few entries it has.
- **Importing a TMDB list**: the address of a themoviedb.org list (`…/list/12345`) or its number makes a theme of the
  list's movies and series that are in the library (matched by TMDB id); public lists only.

## Playback: original or transcoded

The quality menu has **Original** and the transcode sizes 1080p, 720p, 480p, 360p that are not above the source
height (a 640×352 AVI gets its own 352p). The default (Settings, per device) is **Auto**: the original when the
browser says it can play it, else the largest size that fits the screen (≥1000 px → 1080p, ≥700 → 720p, else 480p).

**Can the browser play the original?** The server builds a MIME type with codecs from the analysis, e.g.
`video/mp4; codecs="avc1.640028,mp4a.40.2"` or `video/x-matroska; codecs="hvc1.2.4.L123.B0,mp4a.40.2"`, and the
page asks `video.canPlayType()`. AVI, WMV, MPEG-2 and the like are never offered as playable. If the original fails
anyway, the player switches to transcoding at the same position by itself.

**Original** is the file itself (`/movies/f/<id>/<name>`) with HTTP Range, so seeking works.

**Transcoding** (`play.py`) produces HLS:

- The playlist is built at once from the duration: equal 6-second segments, VOD, so the player knows the full length
  and can seek anywhere immediately.
- ffmpeg encodes from the requested segment: input seek to `k × 6 s`, key frames forced exactly every 6 s,
  `-output_ts_offset` so timestamps are absolute, and the HLS muxer numbering from `k`. Every run (from the start or
  from a seek point) therefore cuts the same segments with the same timestamps (checked: within one frame).
- A request for a segment the running encoder will not reach soon (more than 4 ahead, or behind its start) restarts
  it there. A far seek in a 1080p HEVC 10-bit episode returns the segment in ~4 s.
- The encoder is paused (SIGSTOP) when it is more than 3 minutes ahead of the viewer and continues when the viewer
  comes within 2.5 minutes. It is stopped after 3 minutes without requests (2 minutes once the end is done); the activity panel shows when.
- Video: H.264 High, level 4.1, bitrate 5 / 2.8 / 1.4 / 0.8 Mbit/s for 1080p / 720p / 480p / 360p, scaled by the
  display aspect ratio. Encoded on the Intel GPU (VA-API `h264_vaapi`) when it works, else `libx264 veryfast`.
  H.264, MPEG-2 and VC-1 (8-bit) are decoded on the GPU too (`-hwaccel vaapi`, frames stay in video memory), so the
  CPU only demuxes: 1080p H.264 → 720p runs at ~3.4× real time under load instead of ~1.9×. If the GPU cannot decode
  a file, the encoder is restarted with CPU decoding. HEVC is decoded on the CPU (Haswell has no HEVC decoder):
  HEVC 10-bit 1080p → 720p runs at about 3× real time on the i5-4590T.
- Audio: the selected track, AAC stereo 160 kbit/s, 48 kHz (5.1 and AC3/DTS are downmixed).
- At most `MEDIA_MAX_TRANSCODES` (2) encoders run at once, counting every viewer's; a new one stops the least
  recently used.
- The NAS gives only ~7–11 MB/s and an encoder reads at ~3× the video bitrate, so a viewer waiting for a segment
  (start, seek) gets the disk first: other encoders with at least 4 segments (24 s) of buffer are paused while they
  wait. A start with another encoder running went from 6–8 s to ~2.5–3.5 s.
  Switching quality or audio track stops the previous encoder of that video in the same player tab.
- **Several viewers of one video.** Every player tab has its own session id in the HLS path
  (`hls/<id>/<q>/a<track>/<session>/…`) and its own job; the segment folder is shared. Viewers at different places get
  their own encoders and do not move each other's. A viewer who needs a segment that another viewer's encoder is about
  to make waits for it instead of starting a second encoder (watching together costs one encoder). An encoder that runs
  into segments that already exist jumps over them, or stops if the rest is there or someone else is making it.
  While playing from cached segments, encoding starts 5 segments before they run out.
- Cards of videos being transcoded show a small teal badge in the corner, and "Files" lists them under the
  folders ("Being transcoded now", with a link to each file's folder). Both follow the activity indicator, which asks the
  server every 4 s while something runs and every 8 s otherwise (at once when the tab becomes visible or playback starts).
- Segments are kept in `media-data/cache/<id>-<quality>-a<track>/`, so rewatching is free. The cache is pruned hourly:
  folders not used for `MEDIA_CACHE_DAYS` (14), then the oldest above `MEDIA_CACHE_GB` (20).

The player: iOS gets the playlist natively (`preload="none"`, `play()` inside the tap); desktop Safari and Chrome
play HLS natively; Firefox and others get hls.js with long timeouts (a segment may wait for the encoder). Nothing that
starts transcoding happens before Play, so browsing the library costs no encoder: hls.js loads only the playlist
(`autoStartLoad: false`, `startLoad(position)` on Play), native HLS on iOS gets `preload="none"`; desktop Chrome and Safari, which play HLS
themselves and fetch the first segments despite `preload="none"`, get the playlist address only on Play (a round
button over the frame, or their own control); the original file only
`preload="metadata"` on desktops. The resume point is shown as a label over the player ("▶ Resume from 25:00",
also a Play button) until playback starts. The position is saved every 10 s, on pause and on
leaving the page, only if it moved in this tab (a tab left open elsewhere does not overwrite a newer position when
it is closed); ≥93 % watched or the end marks the video as watched. Autoplay opens the next file of the folder.

## External players

The watch page has "Open in a player", "VLC", "Link" and "Download". All of them use the original file URL
(`/movies/f/<id>/<name>`, Range supported).

| Device | "Open in a player" |
|---|---|
| Android | `intent://…#Intent;scheme=http;type=video/*` — Android offers every installed video player (the Lamplit app always asks, even if a default player was chosen) |
| iPhone / iPad | `vlc-x-callback://x-callback-url/stream?url=…` — VLC for iOS |
| Computer | downloads `<title>.m3u` with the link; the system opens it in the default player (VLC, mpv, IINA, PotPlayer…) |

"VLC" is the `vlc://` link (iOS: the x-callback one); on computers it works where VLC registered that scheme. On Android
it is the same intent addressed to VLC (`package=org.videolan.vlc`; Play Store if VLC is missing).

On Android both pass the resume position (`i.position` for MX Player and others, `l.position` for VLC, milliseconds).
Opening an external player pauses the built-in one and stops its transcoding at once (`POST /movies/api/stop`), so
the NAS bandwidth goes to the external player; Play in the built-in player starts it again.
"Link" shows the URL to copy into any player.

"In a player (compatible)" gives the external player one MPEG-TS stream of the whole film (opened at the current position)
(`/movies/cmp/<id>/a<track>/<title>.ts`) instead of the original file: for players that cannot play the
original, such as MX Player or the Samsung player with Dolby AC3/E-AC3 sound. H.264 video is copied unchanged (full
quality, hardly any CPU), other video is encoded to H.264 on the GPU (up to 1080p); the sound becomes stereo AAC.
The stream claims an estimated size and supports Range: a byte offset is turned into a time (offset / size x
duration) and ffmpeg starts there, with timestamps starting exactly at that time, so players can seek (a seek takes
a few seconds). The output is kept in a 24 MB window, so a player reading on or probing nearby does not restart
ffmpeg; a stream nobody reads for 30 s is stopped. Android: an intent with this address; iOS: VLC; computers: an `.m3u`.

On Android "Open in a player" itself switches to this stream when the chosen audio track is Dolby or DTS (AC3,
E-AC3, DTS, TrueHD): MX Player and the Samsung player cannot play that sound and keep reloading the original.
"VLC" always gets the original.

## Subtitles and audio tracks

- **External** `.srt`, `.vtt`, `.ass`, `.ssa` next to the video whose names start with the video's name
  (`Movie.srt`, `Movie.en.srt`, `Movie.forced.rus.srt`). SRT is converted to WebVTT in Python; the text encoding is
  guessed (UTF-8, then Windows-1251 for old Russian/Ukrainian files).
- **Embedded text tracks** (SubRip, ASS, mov_text, WebVTT) are extracted with ffmpeg. This reads the whole file, so
  the first time can take a while on the share; the result is cached in `media-data/subs/`.
- Image subtitles (PGS, VobSub) are not offered.
- Subtitles are added as `<track>` elements, so they work in both modes.
- **Audio tracks** are listed with language, title, codec and channels when a file has more than one. Choosing a
  track uses transcoding (browsers cannot switch tracks of the original file).

## Seasonal look

The search field changes with the date (by the server's clock; the container uses the host's time zone,
`/etc/localtime`): a holiday in its days, otherwise the season (`media/seasons.py`). Pictures are small SVG tiles
in the CSS, nothing is loaded.

| Look | When |
|---|---|
| New Year and Christmas: a garland with running lights, falling snow | Dec 20 – Jan 8 |
| Valentine's Day: rising hearts | Feb 10–14 |
| Women's Day: tulips and mimosa | Mar 5–8 |
| April Fools' Day: confetti, the field tilted, "Search" written backwards | Apr 1 |
| Easter: painted eggs | 6 days before to 1 day after Easter, Western and Orthodox (both computed every year) |
| Halloween: bats and pumpkins | Oct 24–31 |
| Ukrainian state holidays: blue and yellow, wheat | Jun 28, Aug 23–24, Oct 1 |
| A profile's birthday: balloons, a party hat on the avatar | the date set in "Manage profiles" |
| Winter, spring, summer, autumn: snow, blossoms, waves and glints, leaves | otherwise |

- The birthday of the current profile comes first, then holidays, then the season.
- Some holidays change the hint in the empty field ("What shall we watch over the holidays?"); late in the evening
  (22:00–4:00 by the device's clock) the usual hint becomes "Something before sleep?".
- Pictures move slowly and stop while the field has the focus. Old iPads (iOS 10 and older)
  get still pictures (only the garland blinks), so does a device asking for reduced motion.
- On New Year, Halloween and Valentine's Day the start page shows a shelf ("For the holidays", "Scary for Halloween",
  "Something romantic"): a collection named for the holiday first, then entries with its TMDB keywords (from "Find
  franchises and themes"), then its genre (horror, romance).
- Settings → "Search field look": by season and holidays (default), plain, or one look fixed (also a way to preview).

## Profiles and positions

`media-data/profiles.json` lists the profiles (name, colour); `media-data/users/<id>.json` holds each profile's
positions: `{file id: {p: seconds, d: duration, t: time, w: 1 if watched}}`. Writes are atomic and deferred
(every 30 s and on exit). The first visit creates a profile "Viewer" in the browser's language. The profile is
selected per device (cookie `mu`); positions belong to the profile, not the device, so two devices playing the same
video in one profile at once overwrite each other's position (the last save wins); settings (language, default quality, autoplay, search field look) are a cookie `ms` per device. A profile may have a birthday (day and month, in `profiles.json`). Each profile also has its own settings in Settings, kept
with its positions: the posters on folder cards and how many tiles a list shows before "Show more" (catalogue, genres,
filmographies, people, recent files, theme search; empty: 48 / 24 / 20). In current browsers and the Android app the
next tiles come by themselves a screen before the end of the list (IntersectionObserver); old iPads (iOS 10 and older)
keep the button. "Back" to a list returns to the same place with the same tiles: the history entry keeps the scroll
position (`history.replaceState`) and the session keeps the tiles loaded so far (`sessionStorage`); a new visit by a
link starts at the top. This works on iOS 8 too.

## Background work and the slow network share

The shares here deliver about 6 MB/s. To keep playback smooth, every video request (a segment or the original
file, refreshed while streaming) pauses the analysis and preview workers for 30 s. The header indicator spins while
anything runs in the background; its panel shows scanning, analysis and preview progress and every transcode with
its position and whether it is paused.

The first full pass over ~2000 files takes a few hours (analysis ~30 min, previews longer); everything is usable
right away, folders get their previews as you open them.

## Routes

All under `/movies/`.

**Pages:** `/` · `d/<folder path>` · `watch/<id>[?play=1]` · `search?q=` · `new?o=` (more recent files) · `settings` · `settings/browse?m=src|cache&p=` · `who[?m=1]` · `edit/<id>` ·
`files` (source folders, transcodes, newest files) · `series?k=` (a series whose seasons lie in separate folders) ·
`ep/<id>/tr` (correct an episode's title and summary) · `person/<id>/tr` (correct a person's roles and biography) ·
`person/<id>` · `genre/<name>` · `catalog?q=&k=&g=&y=&w=&s=&p=&o=` · `people?q=&r=&s=` · `genres` · `years` · `colls` · `colls/find[?kq=&kall=1]` · `coll/<id>[?e=1&q=&kq=]`

**Media:** `f/<id>/<name>[?dl=1]` (original, Range) · `hls/<id>/<quality>/a<track>/[<session>/]index.m3u8`, `…/sNNNNN.ts`
(the optional session is the player tab: one encoder per tab) · `cmp/<id>/a<track>/<title>.ts` (one continuous remuxed
stream for "In a player (compatible)") · `m3u/<id>.m3u[?c=<track>]` · `sub/<id>/<key>.vtt` · `th/<id>.jpg` ·
`thc/<id>/<gen>-<k>.jpg` (frames of the preview picker) · `art/poster|backdrop|profile/<name>.jpg` ·
`static/<name>` (styles and scripts, hashed URL) · `hls.min.js` · `icon.png`, `favicon.png` · `app.apk` (the Android app)

**API:** GET `api/activity` (count and panel HTML), `api/thumbs?ids=` (ready previews), `api/use?u=` (switch profile),
`api/suggest?q=` (search suggestions while typing), `api/cands?id=` (state of the preview picker), `api/trs` (the
transcodes block of the Files page), `api/ping` (`{app, apk}`: older Android app builds check the address and see the
offered APK version), `api/tmdb_search?q=&y=&k=movie|tv`, `api/tmdb_get?k=&id=&s=&e=`;
POST `api/pos`, `api/watched`, `api/stop` (`id`, `s`: stop the encoders of a player tab), `api/set` (`q`, `ap` from
the player), `api/settings` (`lg`, `q`, `th`), `api/page_n` (tiles before "Show more", this profile), `api/prefs`
(`fan_n`, `fan_deg`, `fan_ord`: posters on folder cards, this profile), `api/rescan`, `api/rebuild`, `api/clearcache`, `api/profile`,
`api/src_add`, `api/src_del`, `api/exclude`, `api/cache_set`, `api/cache_limits`, `api/rethumb` (`id`, optional `t`),
`api/meta_save`, `api/meta_del`, `api/nometa` (`a=add|del`, `path`), `api/coll` (`a=new|add|rm|upd|del|tmdb|scan|sg_ok|sg_no|sg_all|sg_back|kw_ok|kw_no|kw_back|kw_add|list`, `t`, `again`, `ref`, `c`, `k`, `name`, `kind`, `tm=1`, `back`), `api/tmdb_key`, `api/deepl_key`, `api/person_tr`, `api/ep_tr` (an episode's title and summary),
`api/cands` (`id`, `more=1`: grab frames for the picker), `api/pick` (`id`, `gen`, `k`: make a picked frame the preview),
`api/tails_clean` (remove the leftovers of removed files now)

## Configuration

**In Settings** (stored in `media-data/config.json` unless noted otherwise, applied at once):

| Setting | |
|---|---|
| Source folders | added with a folder picker inside the host folder (`MEDIA_HOST_DIR`, `/media` by default, seen as `/host`); each gets a name, which is the top-level folder in the library and the first part of every path (so it cannot be renamed later: ids and positions depend on it). Removing a source removes its files from the library, nothing is deleted on the disk. A source that is unavailable or empty (an unmounted share) keeps its files and previews until it is back |
| Do not scan | one per line: a path starting with the source name (`tower_video/appdata`) or a bare folder name skipped everywhere |
| Cache folder | picked inside `/data` (the default, `media-data/`); must be writable by the service (uid 1000), a read-only folder is refused. `/host` is read-only, so the cache is not kept there. Switching stops encoders and deletes the old segments. Only folders named like `<id>-<quality>-a<track>` are ever deleted there |
| Cache limits | size (GB) and days to keep |
| TMDB API key | only for the "Search TMDB" button of the description form; checked on saving. Without it the `TMDB_API_KEY` environment variable (set in `.env`) is used |
| DeepL API key | optional, for "Translate" of biographies; checked on saving (shows the used quota). Without it, or when the quota is spent, Google is used |
| Leftovers of removed files | descriptions, positions, transcoded segments and subtitles of files no longer in the library; removed by themselves after a scan when older than `MEDIA_TAIL_DAYS`, or at once with a button |
| Pages (per profile) | how many tiles before "Show more" (6–200; empty: the defaults) |
| Posters on folder cards (per profile) | how many (0–15), fan spread in degrees (0–60), which ones: newest or random |
| Language, default quality, search field look | per device, saved with "Save" |
| App for Android and Android TV | shown when an APK is present: download link (`app.apk`), version and size |
| Rescan | new/changed/deleted files; also clears the transcoding and subtitle caches |
| Full rebuild | additionally forgets the analysis and all previews (a few hours to redo) |

API keys are not shown again: Settings shows `••••` and the last 4 characters of a saved key. An empty field keeps the key, the Delete button removes it.

Language, default quality, autoplay and the search field look are kept per device in the `ms` cookie, e.g.
`ms=lg-uk.q-auto.ap-1.th-auto` (`lg` uk/en/ru, `q` auto/orig/1080/720/480/360, `ap` 0/1, `th` auto/off/a seasonal
look). Settings saves language, quality and look (`api/settings`); the player saves quality and autoplay as they change
(`api/set`).

**Per video** (watch page): "Choose preview…" opens a window with 6 frames spread over 5–95 % of the video (three
grabbers at once; frames appear as they are ready, the current preview is outlined); a tap makes that frame the preview,
"Other frames" grabs a shifted set. "Preview from this frame" takes exactly the frame on screen (pause on it first).
Letterbox bars are cropped in both cases.

**`.env`** (see `.env.example`):

| Variable | Default | |
|---|---|---|
| `MEDIA_HOST_DIR` | `/media` | host folder mounted read-only at `/host`; sources are chosen inside it (the cache folder is in `media-data/` by default) |
| `MEDIA_SOURCES` | — | first start only: `name=/host/path,…` |
| `MEDIA_EXCLUDE` | — | first start only: paths to skip |
| `MEDIA_CACHE_GB`, `MEDIA_CACHE_DAYS` | `20`, `14` | first start only: cache limits |
| `MEDIA_MAX_TRANSCODES` | `2` | encoders running at once |
| `MEDIA_TAIL_DAYS` | `30` | leftovers of removed files older than this are removed after a scan |
| `MEDIA_RESCAN_HOURS` | `6` | rescan interval |
| `MEDIA_HWACCEL` | `auto` | `off` forces CPU encoding |
| `TMDB_API_KEY` | — | used when no TMDB key is saved in Settings; set it in `.env` (`docker-compose.yml` passes it on); a key saved in Settings wins |

Read by the app but normally left as they are (set in the container): `MEDIA_THUMB_WORKERS` (`2`, preview grabbers),
`MEDIA_PROBE_WORKERS` (`3`, ffprobe analysis), `MEDIA_VAAPI` (`/dev/dri/renderD128`), `MEDIA_DATA` (`/data`),
`MEDIA_HOST` (`/host`), `HLSJS` (`/vendor/hls.min.js`), `SHARED` (`/shared`), `PORT` (`8096`).

The host folder is mounted read-only with `rslave`, so network shares mounted under it later appear too. The service only reads
sources; it writes only to the cache folder, which must be writable (by default `media-data/cache/`). Shares mounted for root only (`uid=0`, mode 0755) are not writable by the
service; to put the cache on such a share, mount it with `uid=1000`. A local disk is still better: on a share, writing
and reading segments competes with reading the movie itself.

Without Intel graphics remove the `devices:` lines of the `media` service; it then encodes on the CPU.

## Data

`media-data/`: `config.json` (sources, exclusions, cache folder and limits), `media.db` (SQLite: files, folders, descriptions and collections),
`thumbs/` (`thumbs/_c/<id>/` frames of the preview picker), `art/` (TMDB posters and backdrops), `cache/` (HLS segments), `subs/`, `profiles.json`, `users/`. Worth a backup: `config.json`, `profiles.json`,
`users/`, `media.db` (descriptions); everything else is rebuilt. `app/movies-app.apk` and `app/movies-app.version`
are the APK offered when `apps-data/android/lamplit.apk` (`/apps/android/lamplit.apk`) is absent.

## Android app

`android/` holds Lamplit, a small app for Android TV / Google TV and phones ([details](android.md)). It opens this
service's page (its first tab) in a full-screen WebView, so every feature here is there too and the app needs no update when the service
changes. On a TV the page switches to TV mode: bigger controls, a focus frame moved by the remote, Back and Menu keys,
playback in the built-in player or a chosen external one (with the resume position). The app checks the server
address before saving it and shows a "Cannot open" screen instead of a black one. GitHub Actions builds a signed APK
on every change; `tools/fetch-android-apk.sh` puts it on the server (`apps-data/android/lamplit.apk`), Settings offers it
for download, and the app updates itself from there. Below it, "All apps" leads to the server's start page (`/start/`)
with every app of the server, the desktop app for Linux, Windows and macOS too. A bar at the bottom also opens the
server's Music, Books and Tube in their own tabs (those running on the server; each can be turned off).

## Technologies

| Part | What |
|---|---|
| Server | Python 3.12, standard library only for the web part (`http.server.ThreadingHTTPServer`, threads, `urllib`), no framework |
| Pages | Jinja2 3.1 templates with autoescape (`media/templates/`), texts in Ukrainian, English and Russian (`texts.py`) |
| Data | SQLite in WAL mode (`media.db`): files, folders, descriptions, people, collections, translations; JSON files for profiles and positions |
| Video | FFmpeg and ffprobe: analysis, preview frames, HLS transcoding on demand (MPEG-TS segments), Intel VA-API hardware encoding (`i965` / `iHD` drivers), software x264 otherwise |
| Browser side | plain ES5 JavaScript and CSS with `-webkit-` prefixes, so iOS 8 Safari works; [hls.js](https://github.com/video-dev/hls.js) where the browser has no native HLS; styles and scripts cached by content hash, pages gzipped |
| Descriptions | [TMDB API](https://developer.themoviedb.org/) (on request; posters, backdrops and photos kept locally); [GuessIt](https://github.com/guessit-io/guessit) for titles, years and episodes from file names |
| Translations | [DeepL API](https://www.deepl.com/pro-api) Free (biographies, character names, episode texts, titles), Google Translate's free endpoints when there is no key or the limit is used up |
| Packaging | Docker (`python:3.12-slim` + ffmpeg + VA-API drivers, `tini`), nginx in front (`/movies/`, https with Let's Encrypt through Cloudflare DNS) |
| Android | Kotlin, Android WebView, minSdk 21 / targetSdk 35, Gradle 8.10, built and signed on GitHub Actions |

## Limitations

- Descriptions are added per video (or per series folder) on request; there is no automatic matching of the whole
  library.
- External subtitle files are found by the scan (listing a big folder on the NAS takes seconds), so a new `.srt`
  shows up after the next scan.
- Image subtitles (PGS/VobSub) are not shown; embedded text subtitles take a while the first time.
- Transcoding is limited by the CPU's decoding: two 1080p HEVC streams at once are about the maximum here.
- Damaged AVI files without an index may seek slowly or not at all in transcoding mode.
- No passwords: for the home network only.
