# Tube — how it works

**English** · [Українська](tube.uk.md)

Tube is the YouTube client of this project. It is built for very old browsers (iOS 8 Safari on an
iPad mini 1) and also works in any modern browser. It is available at `http://<server>:8080/tube/`.

This document covers the design: where the data comes from, how a video gets from YouTube to an
old iPad, what is stored and where, and how to troubleshoot. For installation and the configuration
summary see the [README](../README.md).

## Screenshots

<table>
<tr>
<td width="50%"><img src="screenshots/tube-watch.png" alt="Watch page"><br><sub>Watch page: player, actions, the author's playlist with the position, related videos</sub></td>
<td width="50%"><img src="screenshots/tube-search.png" alt="Search"><br><sub>Search with type and sort filters</sub></td>
</tr>
<tr>
<td><img src="screenshots/tube-home.png" alt="Home"><br><sub>Home (iPad portrait, Ukrainian): continue watching, subscribed channels, new videos</sub></td>
<td><img src="screenshots/tube-channel.png" alt="Channel"><br><sub>Channel page with tabs</sub></td>
</tr>
<tr>
<td><img src="screenshots/tube-subs.png" alt="Subscriptions"><br><sub>Subscriptions: channel row and the feed of new videos</sub></td>
<td><img src="screenshots/tube-library.png" alt="Library"><br><sub>Library: history with progress, watch later, liked</sub></td>
</tr>
<tr>
<td><img src="screenshots/tube-who.png" alt="Profiles"><br><sub>Local profiles: "Who is watching?"</sub></td>
<td><img src="screenshots/tube-phone-watch.png" width="60%" alt="Phone"><br><sub>Phone: a video saved on the server</sub></td>
</tr>
</table>

The screenshots come from a demo profile subscribed to Blender, NASA and ESA (the Blender open movies are CC BY).

## Contents

1. [Why a server-side client](#why-a-server-side-client)
2. [Architecture](#architecture)
3. [Where the data comes from](#where-the-data-comes-from)
4. [Video playback pipeline](#video-playback-pipeline)
5. [The player in the browser](#the-player-in-the-browser)
6. [Live streams and captions](#live-streams-and-captions)
7. [Downloading and saving videos](#downloading-and-saving-videos)
8. [Download jobs and the cache](#download-jobs-and-the-cache)
9. [User data and settings](#user-data-and-settings)
10. [YouTube account (cookies)](#youtube-account-cookies)
11. [HTTP routes](#http-routes)
12. [Configuration](#configuration)
13. [Backup](#backup)
14. [Maintenance and troubleshooting](#maintenance-and-troubleshooting)
15. [Limitations](#limitations)

## Why a server-side client

The modern YouTube website and apps do not work on iOS 8. VNC or Browservice can show the page, but
they send pictures of the screen: video stutters and there is no sound. Tube splits the work instead:

- **The server** talks to YouTube, renders simple HTML pages and turns each video into a stream
  that the old device can decode itself.
- **The browser** gets plain HTML, a little ES5 JavaScript and a standard HLS video stream
  (H.264 + AAC in MPEG-TS segments). iOS has played HLS natively, with hardware decoding and
  sound, since its first versions.

Nothing is re-encoded. The server only repackages (remuxes) the original YouTube streams, so the CPU
load is negligible.

## Architecture

```
 iPad / phone / PC                      server (Docker)                          Internet
┌───────────────┐   HTTP   ┌──────────────┐  ┌──────────────────────────────┐
│ Safari/Chrome │ ───────▶ │ nginx  proxy │─▶│ tube  (tube/app.py, :8095)   │──▶ www.youtube.com
│  HTML + ES5   │ ◀─────── │   /tube/ …   │  │  pages · API · HLS files     │      InnerTube API, RSS,
│  <video> HLS  │          └──────────────┘  │                              │      suggestions
└───────────────┘                            │  yt.py      YouTube data     │──▶ yt-dlp (+ Deno)
                                             │  stream.py  download jobs    │──▶ *.googlevideo.com
                                             │     ffmpeg (copy) → .ts      │      video/audio bytes
                                             └──────────┬───────────────────┘──▶ i.ytimg.com, yt3.ggpht.com
                                                        │                          thumbnails, avatars
                                                 tube-data/ (volume)
                                          profiles.json · users/ · cookies/ · saved/ · cache/ · img/ · .cache/
```

| File | Role |
|---|---|
| `tube/app.py` | HTTP server (Python stdlib `ThreadingHTTPServer`): routing tables, static files, startup |
| `tube/store.py`, `account.py`, `playlists.py` | User data (profiles, history, lists), the YouTube account and cookies, playlists |
| `tube/pages_*.py`, `api.py`, `media_routes.py` | Page data (home, channels, watch, library), `/api/*` and POST handlers, images/HLS/captions |
| `tube/common.py`, `ui.py`, `texts.py` | Shared helpers, templates and texts |
| `tube/templates/` | Jinja2 templates of the pages: `base.html` (the frame: header, page data, scripts), one folder per area (`home/`, `search/`, `channels/`, `playlist/`, `watch/`, `library/`, `settings/`, `profiles/`), `parts/` (cards, grids, the activity panel). The header and the avatar come from `shared/templates/shared/ui.html`, the same as in Movies and Music |
| `tube/static/` | `app.css` (after the shared `base.css`), `app.js`, and the video page's `player.js`, `inpl.js`, `ytpl.js`; served as `static/<name>?v=<hash>`, gzipped, cached for a year |
| `tube/yt.py` | YouTube data: InnerTube client and response parsers, RSS, search suggestions, yt-dlp stream info, format selection, captions, account requests |
| `tube/stream.py`, `cache.py` | Download jobs: chunked downloads, ffmpeg remux to HLS, keyframe index, segment readiness; cache limits, cleanup and saved copies |
| `tube/start.sh` | Container entry point: updates yt-dlp, then starts the app as uid 1000 |
| `tube/Dockerfile` | `python:3.12-slim` + FFmpeg + Deno (JavaScript runtime that yt-dlp needs for YouTube) + yt-dlp + Jinja2 |

The code directory is mounted read-only into the container (`./tube:/app:ro`), and so is `shared/` (`./shared:/shared:ro`:
`base.css`, `suggest.js`, the shared header template), so after editing code in either of them
`docker compose restart tube` is enough. The image only needs rebuilding when the Dockerfile changes.

## Where the data comes from

| What | Source | Notes |
|---|---|---|
| Search, channels, playlists, video page, related videos, comments | **InnerTube**, the internal JSON API of the YouTube website (`/youtubei/v1/search`, `browse`, `next`, `navigation/resolve_url`), WEB client | One POST request per page, typically 0.3–0.9 s. Responses are cached in memory for 10 minutes |
| Search suggestions | `suggestqueries-clients6.youtube.com` | While typing in the search box |
| New videos of subscribed channels (without an account) | **RSS** `youtube.com/feeds/videos.xml?channel_id=…` | 15 latest videos per channel, fetched in parallel (8 threads), cached for 20 minutes |
| Stream URLs, formats, captions, duration | **yt-dlp** (Python API) with **Deno** | 3–5 s per video, cached for 3 hours (URLs expire after about 6 hours) |
| Thumbnails and avatars | `i.ytimg.com`, `yt3.ggpht.com`, `yt3.googleusercontent.com` through the server (`/tube/vi/…`, `/tube/img?u=…`) | Proxying avoids HTTPS certificate problems on iOS 8 and caches the images on disk |

### Parsing InnerTube responses

YouTube changes its response structure often, so `yt.items()` does not depend on exact paths. It walks
the whole JSON tree and recognises known "renderers" wherever they occur:

| Renderer | Becomes |
|---|---|
| `videoRenderer`, `compactVideoRenderer`, `gridVideoRenderer`, `playlistVideoRenderer`, `playlistPanelVideoRenderer`, `reelItemRenderer` | video |
| `lockupViewModel` (the new format of related videos, channel tabs, playlists) | video or playlist, depending on `contentType` |
| `shortsLockupViewModel` | Short |
| `channelRenderer`, `gridChannelRenderer` | channel |
| `playlistRenderer`, `gridPlaylistRenderer` | playlist |
| `continuationItemRenderer` | token for the next page ("More" button) |

Items keep document order and are de-duplicated. Menus, headers, overlays and similar branches are skipped.
The video page (`yt.video_page`) additionally reads the title, views, date, likes, the channel block, the
description (`attributedDescription` with links: YouTube links become internal, `/redirect?q=` links are
unwrapped, timestamps become seek links), chapters (`macroMarkersListItemRenderer`), the comments token
and the playlist queue. Comments come from `frameworkUpdates → commentEntityPayload`; each thread can
have a replies token.

Without a Google account YouTube returns no personal home feed. Instead the home page is built from:
"continue watching" (local history), new videos from subscriptions (RSS), and recommendations that
interleave related videos of the 6 most recently watched videos, excluding videos already watched.

**"This video is in a playlist."** YouTube reports the playlist of a video only when the address contains `&list=`.
So for a video opened without it, the server first checks the playlists saved by the current profile, then indexes
the author's playlists (up to 100 from the channel's Playlists tab, following its pages, about 100 videos each, loaded
in parallel and kept in memory for 6 hours per channel; the first look at a big channel takes a few seconds) and, if the
video is in one of them, shows a box above the related videos: the playlist name, the position ("2 / 3") and its
videos, with the current one highlighted. If it is in several playlists, the shortest one is shown. Tapping a video
there continues in playlist mode. A "+ Save" button in the box's corner saves the playlist to the profile
(it then shows "Saved"; tapping again removes it). The box is loaded separately (`/tube/api/inpl`), so the page itself is not slowed down.

Subscribed channels are shown as a row of avatars at the top of the home page and the Subscriptions page;
`/tube/channels` lists all of them (with a filter when there are many) and lets you unsubscribe.

## Video playback pipeline

Opening a video page starts a **download job** right away, in the background, for the chosen quality
(`stream.start(video_id, quality)`), so the stream is usually ready by the time play is pressed.

### 1. Stream info and formats

`yt.stream_info()` runs yt-dlp (with Deno for YouTube's JavaScript challenges). `yt.pick_formats()` then picks:

- **video:** H.264 (`avc1`) DASH stream over HTTPS, the highest resolution not above the selected
  quality (360/480/720/1080), preferring ≤30 fps at equal height;
- **audio:** AAC (`mp4a`) DASH stream: the original language track first, then the default one,
  then format 140 (128 kbit/s); "DRC" variants are skipped;
- **fallback:** if there are no separate H.264/AAC streams, a muxed H.264 + AAC file (e.g. format 18, 360p).

Some stream URLs only start working a few seconds after extraction (yt-dlp reports `available_at`;
otherwise the server answers 403). The downloader waits for that moment.

### 2. A full-length playlist before the download

YouTube DASH files begin with a `sidx` box: the index of fragments, each starting with a keyframe.
`stream.keyframe_times()` reads the first 64 KB of the video stream (more if the index is larger),
parses `sidx` and gets the fragment durations. `group()` merges them into segments of about 6 seconds.

From these times the server writes **`index.m3u8` as a complete VOD playlist** (`#EXT-X-PLAYLIST-TYPE:VOD`,
every segment with its duration, `#EXT-X-ENDLIST`) before downloading the video itself. This matters because:

- the player knows the full duration immediately and can seek anywhere;
- Chromium (desktop and Android) does not play a growing "EVENT" playlist at all: it stalls. A complete
  playlist plays at once.

### 3. Chunked download into FIFOs

Two named pipes are created (`v.fifo`, `a.fifo`), and one thread per stream downloads the file in
**4 MB HTTP Range requests** and writes them into its pipe. A single long request is throttled by
YouTube to roughly real-time speed; chunked requests reach about 6 MB/s (a 10-minute 720p video takes
about 25 s, a 4-hour one about 3 minutes). Each chunk is retried up to 4 times (with a pause on 403).

### 4. Remuxing with ffmpeg

```
ffmpeg -i v.fifo -i a.fifo -map 0:v:0 -map 1:a:0 -c copy \
       -f segment -segment_format mpegts -segment_times <t1-0.05,t2-0.05,…> \
       -segment_list list.csv -segment_list_type csv  s%05d.ts
```

- `-c copy`: no re-encoding;
- `-segment_times` are the planned boundaries minus 50 ms, so every cut falls exactly on the keyframe
  that starts the next segment. The resulting files therefore match the playlist one to one; the
  server logs `segment count mismatch` if they ever differ;
- ffmpeg appends each finished segment to `list.csv`. A segment is **ready** when it is listed there.

When ffmpeg finishes successfully, a `done` file marks the directory as a complete cache entry.

If the `sidx` index cannot be read, the server falls back to ffmpeg's HLS muxer with a growing EVENT
playlist (segments are then "ready" once the next one exists).

### 5. Seeking far ahead: a second download

The main download goes from the beginning. When the player asks for a segment more than ~40 s beyond it (a seek
or a chapter link), a **jump download** starts right at that point, in parallel (`stream.Jump`):

- the `sidx` indexes of the video and audio streams give the byte offset of the fragment where that segment starts
  (`dash_index()`); the jump feeds ffmpeg the stream's init header (`ftyp` + `moov`) followed by the bytes from that
  offset, so ffmpeg sees a valid fragmented MP4 whose fragments keep their original timestamps (`tfdt`);
- ffmpeg remuxes it with the same cut list, `-segment_start_number` and `-copyts` (output `-ss` drops the audio that
  starts before the point, `-output_ts_offset` keeps the timestamps absolute), into `<cache dir>/jump/`; the segments
  are numbered and timed like the ones the main download will make later, so the player cannot tell them apart;
- the jump stays at most ~10 minutes (100 segments) ahead of what is being played and pauses otherwise; it stops
  when the main download catches up, and a new far seek replaces it. When the video is complete the `jump/`
  directory is removed.

A seek to two hours into a three-hour video that was opened seconds earlier resumes in about 2 s.

### 6. Serving

- `GET /tube/hls/<id>/<q>/index.m3u8`: starts the job if needed and waits (up to 45 s) until the
  playlist exists, then returns it.
- `GET /tube/hls/<id>/<q>/sNNNNN.ts`: sends the segment from the main download or the jump download, starting
  a jump if it is far ahead; waits up to 100 s (Range requests are supported).
- Finished videos are served straight from the cache directory.

## The player in the browser

The watch page contains a native `<video controls>` element and a small script (`tube/static/player.js`).

| Feature | How |
|---|---|
| Start | **iOS:** the `src` is set right away. Safari waits patiently for the playlist, and on iOS `play()` must run inside the user's tap. **Other browsers** give up on a playlist request after about 3 s, so the page first long-polls `/tube/api/ready` (shows "Preparing video…") and sets `src` only when the server confirms the stream is ready |
| Browsers without HLS | Firefox (and other browsers that cannot play `.m3u8` themselves) get [hls.js](https://github.com/video-dev/hls.js), which feeds the same playlist and segments to the `<video>` element through Media Source Extensions. It is bundled in `tube/vendor/hls.min.js` (Apache-2.0), served gzip-compressed as `/tube/hls.min.js` and loaded only when needed. Its timeouts are raised so a segment the server is still downloading (up to 100 s) is waited for, not failed. iOS, Safari and Chrome keep the native player |
| Resume | The last position comes from the history. Seeking is applied once the stream's seekable range allows it. Desktop browsers get `preload="auto"`, so the position, the duration and the progress bar show before Play; iOS keeps `preload="none"` |
| Saving the position | `POST /tube/api/pos` every 10 s while playing, on pause and when leaving the page |
| Quality | Switching changes the stream URL (`/hls/<id>/<new q>/…`), keeps the position and saves the choice in the settings cookie |
| Speed | `playbackRate`, remembered in the settings |
| Captions | The list of tracks is loaded from `/tube/api/subs`; choosing one adds a `<track>` with `/tube/subs/<id>/<lang>.vtt` |
| Chapters, timestamps | Links with `data-t` seek the player |
| Waiting indicator | When playback stalls (usually a seek into a part not downloaded yet), an overlay appears after 0.7 s and polls `/tube/api/status` every 1.5 s: "The video is still downloading to the server — 14:09 / 2:32:09 · to 1:06:40 (9%)", or just "Loading…". It disappears when playback resumes. A segment request waits up to 100 s on the server |
| Autoplay | On `ended`, the next video (next in the queue, otherwise the first unwatched related video) is fetched with XHR; the info and side columns are swapped into the current page and the **same `<video>` element** gets the new stream. iOS allows `play()` here because that element was already started by a tap. The address is updated with `history.replaceState`. 30 seconds before the end the player asks the server to get the next video ready (`POST api/prep`): it is downloaded only into a free slot (it never stops another download) and is dropped when not played within 2 minutes, so autoplay starts without "Preparing video…" |
| Home screen mode | `apple-mobile-web-app-capable`; a link handler keeps navigation inside the full-screen web app; the header has a back button |

## Live streams and captions

**Live streams** are not downloaded. YouTube offers them as HLS with separate video and audio
playlists. The server builds a small master playlist (`/tube/live/<id>.m3u8`) with an `EXT-X-MEDIA`
audio rendition and proxies both media playlists (`…/v.m3u8`, `…/a.m3u8`), rewriting every segment URL
to `/tube/seg?u=<base64>`. The segment proxy only allows `*.googlevideo.com` and `*.youtube.com` hosts.

**Captions:** manual captions in every language plus automatic captions in the video's original
language. Auto-translated captions are not offered because YouTube answers them with HTTP 429. Automatic
captions roll word by word (inline timestamps, every line repeated); `clean_vtt()` turns them into
simple one-line cues.

## Downloading and saving videos

**Download MP4** (`/tube/dl/<id>/<q>.mp4`): once the video is fully downloaded, its HLS segments are remuxed
(`ffmpeg -c copy -bsf:a aac_adtstoasc -movflags +faststart`) into one MP4 with the index at the front, built once
and kept next to the segments (`video.mp4`). While the video is still downloading, the link shows a "Preparing
the file… N%" page that refreshes every 3 s and keeps the job alive; then the browser receives the file with
`Content-Disposition: attachment` and the video title as the file name. Useful on Android and computers: Safari
on iOS 8 cannot save files and just opens the video.

**Save on the server** (button on the watch page, list in Library): the finished video directory is
**hard-linked** into `tube-data/saved/<id>/` (no extra disk space; if links are impossible it is copied). If the
video is not downloaded yet, it is saved as soon as the download finishes. Saved videos:

- are never touched by the cache cleanup (size and age limits apply to `cache/` only);
- play from `/tube/saved/<id>/index.m3u8`;
- open even when YouTube is unreachable or the video was deleted: the watch page then falls back to the title
  and channel stored in the profile (`offline` key);
- can be downloaded as MP4 as well. Removing one ("×" in Library or the button again) deletes its directory.

The watch page shows "Save on the server", or "✓ Saved on the server" with a separate "Delete from the server" button.
Saved files are shared between profiles: they are deleted only when no profile keeps the video.
Settings show the space used by saved videos next to the cache size.

## Download jobs and the cache

| Rule | Value |
|---|---|
| Parallel downloads | `TUBE_MAX_JOBS`, default 3. Starting a fourth stops the least recently used one (downloads for saving on the server are stopped last) |
| Prepared next video (autoplay) | `api/prep`, 30 s before the end: started only if fewer than `TUBE_MAX_JOBS` downloads are running (it counts toward that limit and never stops another download); stopped and removed if not played within **2 minutes** (`stream.prep`, `Job.watchdog`) |
| Opened but not played | stopped after **2 minutes** without segment requests (opening a 4-hour video page does not download gigabytes) |
| Abandoned while watching | stopped after **10 minutes** without segment requests |
| Saving on the server | never stopped by the watchdog: the download finishes even if nobody watches |
| Unfinished downloads | deleted (also leftovers after a restart or crash) |
| Cache size | `TUBE_CACHE_GB`, default 20 GB; above it the least recently watched videos are deleted |
| Cache age | `TUBE_CACHE_DAYS`, default 30; videos not watched for that long are deleted (`0` turns this off) |
| Cleanup | hourly and after every finished job; manual "Clear" in Settings, or one video at a time in Library → "Cached on the server" (its heading counts them: "23 videos — 8.9 GB") |
| Thumbnails | `tube-data/img/`; above 20,000 files the least recently used are trimmed to 15,000 (hourly) |

A cached video directory `tube-data/cache/<id>-<quality>/` contains `index.m3u8`, `s00000.ts …`, `list.csv`
and `done`; also `video.mp4` once an MP4 download was made, and `jump/` while a jump download runs. Watching a cached video refreshes its "last watched" time.

`meta.json` (title, channel, duration) is written next to the segments so the Library can list cached videos without
asking YouTube; for older entries without it the title is fetched once and stored.

**Background activity indicator.** Every download is a server-side job (its own threads and ffmpeg process) that does not
depend on the browser page. While any job or MP4 remux is running, a spinning clock with a counter appears in the header
between Settings and the profile avatar. Tapping it opens a small panel: per task a thumbnail, the title, what is happening
(download to the cache with quality and downloaded / total time, the jump download's range, "to save on the server",
"being watched" or "in the background", or "making the MP4 for download" with percent) and a progress bar with the jump
download as an orange piece at its place. A download can be stopped with × (`api/stopjob`). The page asks
`api/activity` every 4 s while something runs, every 2 s while the panel is open and every 20 s otherwise (not while the
page is hidden).

**Marks on thumbnails.** Every video card shows small round icons in the top-left corner: a green arrow when the
video is saved on the server, a blue lightning bolt when it is fully in the cache (opens at once); both when both apply.
The server re-reads the cache and `saved/` directories at most every 5 seconds for this.

## User data and settings

### Profiles

Tube supports several **local profiles without passwords** (like "Who is watching?" on a TV). Each profile has
its own subscriptions, history and positions, lists, saved videos and its own YouTube sign-in. The chosen profile
is remembered per device in the cookie `tu` (path `/tube/`). With a single profile nothing is asked; with several,
a device without a chosen profile is sent to `/tube/who` first. The round avatar at the right of the header
switches profiles; "Manage" adds, renames, recolours and deletes them (deleting removes that profile's data,
cookies and the saved videos nobody else keeps).

Data from older single-user versions is migrated automatically into the first profile (`u1`), and an old
`tube-data/cookies.txt` is moved to `tube-data/cookies/u1.txt`.

Each request runs with its profile: `REQ.uid` in `app.py` and `yt.CTX` (profile id and whether its cookies are
confirmed) in `yt.py`. Background work started by a request (`bind()`) carries the same context. Authenticated
InnerTube responses are cached per profile.

### Storage

Personal data is stored on the server, shared by all devices, **one file per profile**: `tube-data/users/<id>.json`
(`{name, color, subs, hist, lists, saved, offline}`), plus `tube-data/profiles.json` with the order of profiles.
A change writes only the file of that profile. Per profile:

| Key | Contents |
|---|---|
| `subs` | local subscriptions: `channel_id → {title, thumb, ts}` |
| `hist` | history: `video_id → {title, ch, cid, dur, pos, len, ts}` (position, length, last opened; at most 3,000 entries) |
| `lists` | `wl` (watch later), `likes`, and own playlists `p<timestamp>` → `{name, items: [videos]}` (in Library under "My playlists" as cards with the first video's picture and the number of videos, like saved playlists) |
| `saved` | saved YouTube playlists |
| `offline` | videos saved on the server: `video_id → {title, ch, cid, q, dur, ts}` |

Writes are atomic (temporary file + rename), so a power cut never leaves a broken file. Subscriptions, lists and
likes are written at once; **playback positions** (sent every 10 s while playing) are kept in memory and written at
most once a minute, and immediately on pause, when leaving the page, at the end of a video and when the service stops.
The older single-file `user.json` is converted automatically on start and kept as `user.json.migrated`. Subscriptions can be imported from Google Takeout
`subscriptions.csv`, OPML or plain channel links/handles (handles are resolved through
`navigation/resolve_url`), and exported as CSV.

**Settings** are per device, in the cookie `ts` (path `/tube/`):

| Key | Meaning | Values |
|---|---|---|
| `lg` | interface language (also the InnerTube `hl`) | `uk`, `en`, `ru`; default: the first of them found in the browser's `Accept-Language`, otherwise `uk` |
| `th` | theme | `dark` (default), `light` |
| `q` | video quality | `360`, `480`, `720` (default), `1080` |
| `ap` | autoplay | `1` (default), `0` |
| `sp` | playback speed | `0.75`, `1` (default), `1.25`, `1.5`, `1.75`, `2` |
| `fs` | Shorts in the subscription feed | `1` (default), `0` |
| `gl` | region for YouTube results | two-letter country code, default `UA` |

## YouTube account (cookies)

Google does not allow third-party programs to sign in with a password, so the optional account mode
uses cookies from a browser session.

1. In a desktop browser, sign in to YouTube and export the cookies, e.g. with the "Get cookies.txt
   LOCALLY" extension.
2. In Tube: Settings → YouTube account, upload the file or paste its text. Netscape `cookies.txt` and
   JSON exports are accepted. Only `youtube.com` / `google.com` cookies are kept, in
   `tube-data/cookies/<profile>.txt` with mode 600 (every profile signs in separately). The same form replaces or deletes them.
3. The server checks the cookies with `account/account_menu`. Only when that succeeds (re-checked every
   10 minutes, or when the file changes) does it send them to YouTube. Broken or expired cookies
   therefore never break playback; Settings then shows "Cookies do not work".

With working cookies, InnerTube requests carry the `Cookie` header and an `Authorization:
SAPISIDHASH …` header (SHA-1 of timestamp, `SAPISID` and origin, the same scheme as the website).
yt-dlp gets a private temporary copy of the file (it writes cookies back on exit, and parallel runs
must not clash) and `mark_watched`, so watched videos appear in the YouTube history.

| With an account | Source |
|---|---|
| Home recommendations | `browse FEwhat_to_watch` |
| Subscription feed / channel list | `FEsubscriptions` / `FEchannels` |
| History, watch later, liked, your playlists | `FEhistory`, `VLWL`, `VLLL`, `FEplaylist_aggregation` |
| Subscribe / unsubscribe | `subscription/subscribe`, `subscription/unsubscribe` |
| Like | `like/like`, `like/removelike` |
| Watch later / add to playlist / new playlist | `browse/edit_playlist`, `playlist/get_add_to_playlist`, `playlist/create` |

Local history, positions and local lists keep working in both modes. Google sometimes restricts accounts
used with such tools, so a separate account is safer.

## HTTP routes

All routes are under `/tube/`.

**Pages:** `/` (home) · `search?q=&type=&sort=` · `watch?v=&list=&t=` · `shorts/<id>` · `channel/<UC…>?tab=videos|shorts|streams|playlists|about` ·
`@handle` · `playlist?list=` · `feed` · `subs` · `channels` · `who[?m=1]` · `api/use?u=` · `library` · `list/<hist|wl|likes|p…>` · `yt/<FEhistory|VLWL|…>` · `settings`

**Fragments** (for "More" buttons, `frag=1`): search, channel and playlist continuations, `related?c=`, `comments?c=[&r=1]`

**Media:** `hls/<id>/<q>/index.m3u8`, `hls/<id>/<q>/sNNNNN.ts` · `live/<id>.m3u8`, `live/<id>/v.m3u8`, `live/<id>/a.m3u8`, `seg?u=` ·
`saved/<id>/index.m3u8`, `saved/<id>/sNNNNN.ts` · `dl/<id>/<q>.mp4` ·
`subs/<id>/<lang>.vtt` · `vi/<id>/mq|hq` · `img?u=` · `chimg/<UC…>` · `icon.png`, `favicon.png` · `export.csv` ·
`static/<name>` (styles and scripts from `tube/static/` and `shared/static/`) · `hls.min.js`

**JSON API (GET):** `api/ready?v=&q=` (wait until playable) · `api/status?v=&q=` (job state, downloaded seconds) · `api/subs?v=` (caption tracks) ·
`api/sugg?q=` (suggestions) · `api/inpl?v=&c=` (author's playlist box) · `api/ytpl?v=` (account playlists for "add to playlist") · `api/activity` (background tasks: count and panel HTML)

**POST:** `api/profile` · `api/pos` · `api/set` · `api/settings` · `api/sub` · `api/list` · `api/newlist` · `api/renlist` · `api/dellist` · `api/savepl` ·
`api/offline` · `api/histrm` · `api/cachedel` · `api/stopjob` · `api/histclear` · `api/clearcache` · `api/prep` (get the next video ready for autoplay) · `import` · `cookies` · `api/cookies_del`

## Configuration

Environment variables (set in `.env`, passed by `docker-compose.yml`):

| Variable | Default | |
|---|---|---|
| `TUBE_CACHE_GB` | `20` | size limit of the video cache |
| `TUBE_CACHE_DAYS` | `30` | delete cached videos not watched for this many days (`0` = only the size limit) |
| `TUBE_AUTOUPDATE` | `1` | update yt-dlp on every container start |
| `TUBE_MAX_JOBS` | `3` | parallel downloads (not in `docker-compose.yml` by default) |
| `TUBE_DATA`, `TUBE_CACHE`, `TUBE_COOKIES_DIR`, `PORT` | `/data`, `/data/cache`, `/data/cookies`, `8095` | paths and port inside the container |
| `SHARED` | `/shared` | the shared directory inside the container (`./shared:/shared:ro`) |

nginx forwards `/tube/` to `tube:8095` with buffering off, a 120 s read timeout (long-polling) and a
20 MB upload limit (import, cookies). The upstream is resolved lazily, so nginx starts even when `tube` is down.

## Backup

Everything personal is in `tube-data/` (not part of the git repository). Worth backing up:

| Path | Contents |
|---|---|
| `tube-data/profiles.json`, `tube-data/users/` | profiles: subscriptions, history and positions, lists, saved playlists |
| `tube-data/cookies/` | YouTube sign-in of each profile (secret: keep the copy private) |
| `tube-data/saved/` | videos saved on the server (can be large) |

`cache/`, `img/` and `.cache/` (yt-dlp's own cache: `start.sh` runs the app with `HOME=/data`) are rebuilt automatically and need no backup. Profile files are written atomically, so copying
them while Tube runs is safe:

```sh
tar czf tube-backup-$(date +%F).tar.gz tube-data/profiles.json tube-data/users tube-data/cookies tube-data/saved
```

To restore, stop the service, put the files back and start it again (`docker compose stop tube` / `start tube`).

## Maintenance and troubleshooting

```sh
docker compose logs --tail=100 tube          # errors, "segment count mismatch", sidx problems
docker compose restart tube                  # restart; also updates yt-dlp (TUBE_AUTOUPDATE=1)
docker compose up -d --build tube            # after changing tube/Dockerfile
curl -s 'http://localhost:8080/tube/api/status?v=<id>&q=720'   # state of a download job
du -sh tube-data/cache tube-data/img         # cache sizes
```

| Symptom | Likely cause / fix |
|---|---|
| Videos stopped playing, `HTTP Error 403` or yt-dlp errors in the log | YouTube changed something: `docker compose restart tube` updates yt-dlp. If that does not help, wait for a yt-dlp release |
| "no H.264 stream for this video" | The video has neither H.264 DASH streams nor a muxed H.264 file (rare, mostly brand-new uploads) |
| Captions in another language are missing | Only original-language automatic captions are offered (auto-translation → HTTP 429) |
| Settings show "Cookies do not work" | Cookies expired or the account was signed out: export and upload them again |
| A video takes long to start | Extraction 3–5 s, plus up to ~6 s of `available_at` wait, plus the first segment |

Testing without the iPad: headless Chromium from the panel image works well, for example
`docker run --rm --network browservice_default --entrypoint chromium ha-vnc-panel:local --headless --no-sandbox --screenshot=/o/x.png --window-size=768,1024 http://proxy:8080/tube/`
(mount a directory to `/o`). Chromium plays HLS natively, so playback can be checked as well.

## Limitations

- Personal recommendations need the account mode; without it the home page is built locally.
- Auto-translated captions are unavailable; live chat, community posts and members-only videos
  are not supported.
- Age-restricted videos need the account mode.
- YouTube changes its internal API often. Parsers are written to tolerate this, but a change can still
  break a page or a feature until the code is adjusted.
- Downloading from YouTube may be against its terms of service. Tube is intended for personal use; downloaded
  videos must not be redistributed unless their licence (e.g. Creative Commons) allows it.
