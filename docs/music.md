*English | [Українська](music.uk.md)*

# Music

`music/` is a home music library at `http://<server>:8080/music/`, in the manner of Google Play Music, for any
browser down to iOS 8 Safari, and a tab of the [Android app](android.md).

## What it does

- **Home**: "Mix for me" (50 random songs, half of them by the artists this profile plays most), recently played
  albums, recently added, your artists, albums to discover, genres.
- **Artists** (round photos, by name or most played), **Albums** (by artist, name, year, newest), **Songs** (by name,
  artist, newest, most played), **Genres**; search over artists, albums and songs, with a drop-down of suggestions while
  typing (artists, albums, stations, songs; a song picked there plays at once).
- **Album**: cover, artist, year, genre, length, Play / Shuffle, tracks by disc, more of the artist.
- **Artist**: photo, a Wikipedia summary in the interface language, Play all / Shuffle, top songs, albums, albums by
  others the artist appears on.
- **Player**: a bar at the bottom that keeps playing while you move between pages (the pages are swapped in place,
  with the browser history kept), previous / play / next, seeking, shuffle, repeat (all / one), the queue ("Play next",
  "Add to queue" in the "⋮" menu of a song). The queue and the position survive a reload
  (kept in the browser's localStorage per profile, as is the chosen output device).
- **Now playing**: a big cover, the queue, and the lyrics; synced lyrics follow the song line by line.
- Lock screen / notification controls in browsers with the Media Session API; media keys of a remote or headset in
  the Android app (also from the Books and Tube tabs).
- **Profiles**, as in Movies: "Who is listening?" (the avatar in the header), add, rename, delete (the last one stays;
  deleting a profile deletes its plays, favourites, playlists and playlist covers). A song counts as
  played after 30 s or half of it; plays are kept per profile and feed "Recently played", "Your artists",
  "Most played" and the mix; the queue is kept per profile too.
- The header is the same as in Movies and Tube (sizes, icons, the search field, breakpoints).
- Interface languages: Ukrainian, English, Russian (Settings).

## Radio

The Radio tab: the library's stations (shared by the profiles, as the songs) and the catalogue to add them from
(radio-browser.info: open, about 50,000 stations, no key; by name, genre, country, the most voted first). ▶ in the
catalogue listens before adding, + adds, "Add all found" adds the page; a station can also be added by its stream
address. A tap on a station plays it; the queue is all the stations, so Next / Previous switch the station. Stations go
into playlists like songs.
- The stream goes through the server (`/music/radio/<id>/stream`): an https page plays http stations, old Safari gets
  MP3 and AAC as they come, other codecs and HLS come as MP3 made by ffmpeg.
- What plays now (the stream's ICY title) and what the stream is (codec, kbps, kHz, stereo, genre) show in the player,
  asked every 15 s: the song big, the artist under it (a link when the library has the artist, "In the library" when
  it has the song), the station in the info line. A station has no queue or lyrics; its side panel is "Played before",
  the titles heard on it while it played. Some stations send no titles at all (Kiss FM, Radio ROKS, Radio NV).
  A stream that drops is opened again.
- Addresses: a station and its icon must be http(s) addresses; a stream may be on the home network, but never on this machine or at a link-local address; an icon comes only from a public address. Redirects are checked the same way.
- On network devices (Cast, AirPlay, Squeezebox, Bluetooth) stations play as MP3 (`?fmt=mp3`, or `?b=<kbps>`:
  32–320, 192 by default, which also means MP3); no seeking.

Settings → Playback devices sets each device's quality: Google Cast gets the original file or MP3 at 320–96 kbps,
Squeezebox players lossless FLAC or MP3 at 320–96 kbps (also for radio); AirPlay and Bluetooth have their protocol's
own (uncompressed, SBC).

## Favourites, playlists, statistics

Each profile has its own (as its plays):
- **Favourites**: the heart in the player, in the now-playing view, on a song row (on hover; always on liked songs) or
  "Add to favourites" in a song's menu. Playlists → Favourite songs; the automatic playlists "Favourites" (on Home,
  shuffled) and "Favourites mix" (the liked songs and other songs by the same artists). Mixes open as a list first (Play, Shuffle,
  Refresh); a mix stays the same for a day.
- **Playlists**: made on the Playlists tab or with "Add to playlist" (a song's menu, an album page: the whole album).
  "Edit" renames or deletes a playlist, moves songs up and down, removes them, adds songs by a search, sets the
  cover (automatic: the albums' covers; an album's; or a picture of one's own).
- **Statistics**: for a week, a month, a year or all time: plays, hours of music, different songs and artists, a chart
  per day (per month for a year or more) and the top artists, albums, songs and genres. A song counts after 30
  seconds or half of it, in the browser or on a network device.

## Where the metadata comes from

1. **The files**: tags read by [mutagen](https://mutagen.readthedocs.io/) (ID3, MP4, Vorbis comments, APE): title,
   artist, album, album artist, track and disc numbers, year, genre, length; embedded cover pictures. Files without
   tags get artist / album / title from the folder and file names (`Artist/2004 - Album/01 - Title.mp3`).
2. **Albums without a cover, a year or a genre**: **MusicBrainz** release group (search by title and artist; accepted
   only when the title without edition notes and the artist name or one of its aliases match, so "Аркона" is found
   though Deezer knows only "Arkona"): its first release year and its genres fill what the tags lack (the tags win).
3. **Album covers**: the picture inside the files, else a picture in the album folder (`cover`, `folder`, `front`
   first, else the biggest; `CD1`, `Covers`, `Scans` subfolders too), else the **Cover Art Archive** front cover of the
   MusicBrainz release group, else **Deezer** (search by artist and album, accepted only when the artist name matches).
4. **Artist photos**: **Deezer** (by name, exact match); without one the artist shows a cover of their album.
5. **Biographies**: **MusicBrainz** (artist by exact name, then its Wikidata link) → **Wikidata** (the Wikipedia
   article in each language) → the **Wikipedia** summary in the interface language, else English, with a link.
6. **Lyrics**: an `.lrc` (or `.txt`) file next to the track, else **LRCLIB** (by artist, title, album and length,
   then a search by artist and title with the length within 4 s); synced lyrics when it has them.

Not used: acoustic fingerprints (AcoustID / Chromaprint). The library has no untagged files ("Track01.mp3"), and
fingerprinting reads two minutes of audio per file over the slow network share; worth adding only for files whose
tags and names say nothing.

None of them needs a key. A background worker goes through the missing covers, photos and Wikidata links slowly
(MusicBrainz at most one request a second) and retries failures after a week; biographies and lyrics are fetched
when first shown and then kept in the database. Settings shows how far it got and can start it again (MusicBrainz
included). An album or artist page that lacks something has a "Find missing metadata" button: the server looks right
away, whatever the earlier attempts were, and the page shows what was found.

## Playing on devices in the network

The cast button in the player (and in the now-playing view) lists where the music can play: this device, or a device
in the home network. Picking a device moves the playback there (the queue, the song and the position, playing or
paused); picking "This device" brings it back. The device keeps the queue on the server, so it plays on with every
browser closed; any browser or the Android app can take control (a browser that picks a device which already plays
takes over its queue). Plays count for the profile that started the queue.

- **Google Cast** (Chromecast, Android TV / Google TV, Cast speakers and the speaker groups made in Google Home): found
  by themselves. The device fetches the file itself and seeks in it; ALAC, WMA, APE go as MP3. The volume is the
  device's own.
- **AirPlay** (Mac, Apple TV, HomePod, AirPlay speakers, Squeezelite-ESP32 in AirPlay mode): found by themselves; the
  server decodes the song and streams it. A Mac takes it only with System Settings → General → AirDrop & Handoff →
  "Allow AirPlay for": "Anyone on the same network" (the default "Current user" turns us away).
- **Squeezebox players** (Squeezelite, Squeezelite-ESP32, piCorePlayer): the server is a small Logitech Media Server
  of its own (SlimProto, port 3483). A player finds it by a broadcast, or set its server to this server's address (in
  Squeezelite-ESP32: the server setting / `-s <address>`). A player talks to one server at a time: if it is attached
  to Music Assistant or LMS, point it here. Songs go as 16-bit FLAC, the next one is sent ahead (no gaps).
- **Bluetooth** speakers and headphones, through the server's adapter: Settings → Bluetooth speakers → "Find
  speakers" (put the speaker into pairing mode), then "Pair"; "Forget" stops a paired one and removes the
  pairing. BlueZ and bluez-alsa run inside the container, the pairings are kept in `music-data/bluetooth`.

Several at once: + on a row of the device list adds that device (✓ takes it away), "This device" too; they play one
queue with the same buttons, each with its own volume (a slider per device). Each keeps its own delay (0.5–2 s
apart), so this is for different rooms. With this browser in the group it leads: each song change brings the devices
to the same song.

How it is built: a separate service, `music-out` (`outputs.py` with the queue per device and the HTTP API,
`out_cast.py` pychromecast, `out_airplay.py` pyatv, `out_squeeze.py` the SlimProto server, `out_bt.py` BlueZ). It runs
on the host network (mDNS, AirPlay's UDP channels, port 3483, the Bluetooth adapter). nginx talks to it through a unix
socket (`music-data/out/out.sock`, `/music/api/out/`); the devices fetch the audio through nginx as well
(`/music/api/out/s/<track>`). The firewall has to let in, from the home network only: TCP and UDP 3483 (Squeezebox)
and UDP 6000–6031 (AirPlay timing and resend requests), e.g.
`ufw allow from 192.168.1.0/24 to any port 3483` and `ufw allow from 192.168.1.0/24 to any port 6000:6031 proto udp`.

## How it works

- `lib.py`: SQLite (`music-data/music.db`), the scanner, albums and artists, covers. Albums are the tracks of one
  folder (with `CD1`/`CD2` subfolders joined) with the same album tag; the album artist is the album artist tag,
  else the artist of most tracks, else "Various Artists". Unchanged files (same time and size) are not opened again;
  new ones are read 8 at a time (a network share answers each file slowly, but many in parallel). A full rescan runs
  every `MUSIC_RESCAN_HOURS` (6).
- `meta.py`: Deezer, MusicBrainz, Wikidata, Wikipedia, LRCLIB.
- `app.py`: the HTTP server (Python standard library), the pages (Jinja2 templates in `templates/`), audio with
  byte ranges (seeking). MP3 and AAC go as they are; FLAC, Ogg, Opus and WAV go as they are where the browser plays
  them, else (old Safari) as an MP3 made by ffmpeg once and cached (`music-data/cache`, up to 2 GB); ALAC, WMA, APE
  always as MP3.
- `static/app.js` (ES5): the player, the queue, page swapping (`X-Pjax` requests return the page's main part as JSON).
- Covers and photos are kept in `music-data/art` (600 px and 240 px, resized by ffmpeg).

## Setup

`docker-compose.yml` mounts a host folder read-only as `/host` (`MUSIC_HOST_DIR` in `.env`, default `/media`, as in
Movies). The library folder inside it is picked in Settings → Library folder (kept in `music-data/config.json`; the
first start takes `MUSIC_ROOT`, default `/host/blackbox_music`). Song paths are kept relative to that folder, so the
same music in another place keeps its plays, covers and queues.
nginx passes `/music/` to the `music` service. `tools/manage.sh` / `./manage` restart it after a change in `music/`
and rebuild it after a change of `music/Dockerfile`; the same for `music-out` (`music/out*`, `music/Dockerfile.out`).

## Routes

All under `/music/`.

**Pages:** `/` · `albums?s=&o=` · `artists?s=&o=` · `songs?s=&o=` (`frag=1`: the next page only) · `genres` · `genre/<name>` · `album/<id>` · `artist/<id>` ·
`search?q=` · `favorites` · `playlists` · `playlist/<id>[?e=1]` · `mix?k=me|fav[&new=1]` · `stats?p=` · `radio` ·
`radio/catalog?q=&tag=&cc=` · `settings` · `settings/browse?p=` · `who[?m=1]` · `api/use?u=` (switch profile)

**Media:** `art/al|ar|st|pl/<id>[_s].jpg` · `stream/<id>[?mp3=1]` (the file with byte ranges, or the cached MP3) ·
`radio/<id>/stream[?fmt=mp3][&b=<kbps>]` · `static/<name>` · `icon.png`, `favicon.png`

**API:** GET `api/tracks?album=|artist=|genre=|radio=1|pl=|fav=1|mix=me|fav` (tracks to play), `api/playlists`,
`api/lyrics/<id>`, `api/radio/now?id=` (ICY title and stream info), `api/suggest?q=`, `api/scan` (scan progress),
`api/ping`;
POST `api/played`, `api/like`, `api/pl` (`a=new|add|rm|move|cover|ren|del`), `api/plcover?pl=` (the picture itself, at
most 15 MB), `api/radio` (`a=add|addall|del`), `api/meta` (`album` or `artist`: find missing metadata now),
`api/profile` (`a=add|ren|del`), `settings` (`lg`, `rescan`, `root`, `meta`)

**music-out** (`/music/api/out/`, nginx → `music-data/out/out.sock`): GET `devices`, `status?d=`, `queue?d=`,
`s/<id>[?f=flac|mp3|wav&ss=&b=]` (the audio the devices fetch); POST `play` (`d`, `ids`, `pos`, `at`, `rep`, `play`,
`u`), `cmd` (`d`, `c=pause|resume|toggle|next|prev|jump|seek|vol|rep|stop|br`, `v`), `group` (`ids`); Bluetooth: GET
`bt/list`, `bt/scan`, POST `bt/pair`, `bt/forget` (`m`: the address)

## Configuration

Settings (in the page) hold the library folder, the language and the quality of each playback device; the rest is
environment (`.env`, passed by `docker-compose.yml`):

| Variable | Default | |
|---|---|---|
| `MUSIC_HOST_DIR` | `/media` | host folder mounted read-only at `/host` (both services) |
| `MUSIC_ROOT` | `/host/blackbox_music` | first start only: the library folder (then Settings → Library folder) |
| `MUSIC_RESCAN_HOURS` | `6` | full rescan interval |
| `HTTP_PORT` | `8080` | music-out: nginx's port, from which the devices fetch the audio |
| `AIRPLAY_UDP_BASE` | `6000` | music-out: the first of AirPlay's UDP ports (a pair per device; not in `docker-compose.yml`) |
| `SQ_DEBUG` | — | music-out: log SlimProto messages (not in `docker-compose.yml`) |
| `PORT`, `DATA`, `MUSIC_HOST`, `SHARED` | `8097`, `/data`, `/host`, `/shared` | port and paths inside the container |

## Data

`music-data/`: `music.db` (SQLite in WAL mode: `tracks`, `albums`, `artists`, `bios`, `lyrics`, `plays`, `likes`,
`playlists`, `pl_items`, `mixes`, `users` (the profiles), `stations`), `config.json` (the library folder),
`outputs.json` (each device's volume and quality, written by music-out), `art/` (`al` albums, `ar` artists, `st`
stations, `pl` playlists), `cache/` (FLAC and others as MP3 for old browsers; the oldest go beyond 2 GB),
`bluetooth/` (BlueZ pairings), `out/` (music-out's socket). Worth a backup: `music.db` (plays, favourites, playlists,
stations, profiles), `config.json`, `art/pl` (own playlist covers), `bluetooth/`; the rest is rebuilt.

Cookies: `mp` (the profile), `mu` (the interface language). The queue, the chosen device and the volume are in the
browser's localStorage.

## Limitations

- No passwords: for the home network only; music-out's API (playing, Bluetooth pairing) is open the same way.
- music-out runs on the host network with `NET_ADMIN` and `NET_RAW` (for Bluetooth).
- Several devices at once are not kept in sync (each has its own delay): for different rooms, not one.
- Radio cannot be seeked; some stations send no titles.
- The MP3 cache limit (2 GB) is fixed in the code.
- No acoustic fingerprints: files without tags rely on folder and file names.
