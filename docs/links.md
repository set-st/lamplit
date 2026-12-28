*English | [Українська](links.uk.md)*

# Links

`link-exchange/` is a small service of the server at `http://<server>:8080/links/` for sharing links between devices
on the home network. Every user (a profile without a password, as in the other sections of Lamplit) has their own
collection of links and their own groups inside it. The Chrome and Firefox extensions in `chrome-extension/` and
`firefox-extension/` send the current browser tab in one click into the chosen user's collection and group; every
device sees the same list: the extensions, the web page in any browser (including old iPads) and the Links tab of the
[desktop app](desktop.md). There are no accounts and no internet access needed: everything is stored on the server in
`link-exchange-data/links.json`.

## What it does

- **Users (collections)** — `/links/who` ("Who is this?"): pick a user, add, rename or delete one (the last user cannot
  be deleted; deleting a user removes their links and groups). Each user has a coloured avatar, their own links and
  their own groups; the chosen user is kept in the `lu` cookie of the browser and can be switched with the chips above
  the list (`/links/?u=<id>`). There are no passwords, like everywhere in Lamplit.
- **Groups of links** — every user has their own groups: the group bar on `/links/` shows All, each group with its
  link count, and "No group" when there are ungrouped links. Groups are created, renamed and deleted on their own page
  `/links/groups` (linked from the user bar and the groups bar; deleting a group keeps its links, without a group). A
  new link is added into the chosen group, and each link has a small "Group" select on `/links/` to move it to another
  group.
- **Web page** `/links/`: add a link by hand (address, optional title, group), search links, filter by group, open in a
  new tab, move between groups and delete. Interface languages: Ukrainian, English, Russian (`?l=uk|en|ru`, kept in a
  cookie; otherwise it follows the browser). The page is server-rendered and works without JavaScript, with the shared
  Lamplit header (`shared/`, the avatar opens the profiles page) and the section menu.
- **Chrome / Firefox extensions**: the current tab's address and title are prefilled — choose the collection (user)
  and the group (both can be created right in the popup with `+`) and press "Share current tab". Recent links of that
  user are listed with the domain, group, source device, time and a delete button; the collection and group are
  remembered between openings. The server address and this device's name are saved once in the extension.
- **Any device**: open `/links/` on a phone or tablet without an extension to see the collections, switch users, manage
  groups and links.
- **Extensions page** `/links/extensions`: installation instructions for Chrome and Firefox and download links for
  the extension archives (`/links/extensions/chrome.zip`, `/links/extensions/firefox.xpi`), built on request from the
  mounted `chrome-extension/` and `firefox-extension/` folders; it also shows the server address to enter in the
  extension and explains the phone option below.
- **Phone (Chrome for Android)**: Chrome for Android has no extensions. Instead `/links/` is a web app (PWA: manifest
  `/links/manifest.webmanifest`, service worker `/links/sw.js`) with a Web Share Target `/links/share`: installed
  from the server's https address (the certificate from `tools/cert.sh`), it appears in Android's Share menu and opens
  the page with the shared URL and title already filled in. Over plain `http://` by LAN IP service workers cannot be
  installed — the page still works in the browser. (Kiwi Browser, a Chromium for Android that accepts Chrome
  extensions, can load the same `chrome-extension` zip.)
- **Desktop app**: the "Links" tab when the service runs on the server (it is probed by `/links/favicon.png`).
- **Start page and section menu**: a Links card on `/start/` and an item in the header's grid menu of every section.
- The same URL is stored once per user's collection: sharing it again moves it to the top and updates its title and
  device. Each user keeps the last 500 links. Only `http://` and `https://` links are accepted.

## Extensions

Both extensions are Manifest V3, have no build step and share the same popup (`popup.html`, `popup.css`, `popup.js`)
and icons. They ask only for `storage`, `activeTab` and the optional host permission for the configured server
(`optional_host_permissions: http://*/*, https://*/*`); the permission request appears when you save the server
address. The UI speaks Ukrainian, English and Russian by the browser language. If the https host has the sign-in form
enabled (README: "Login form for the https address"), sign in on that site in the same browser first — the extension
sends the cookie (`credentials: 'include'`) — or use the LAN address, which stays passwordless.

### Chrome (Chromium, Edge)

1. Open `http://<server>:8080/links/extensions` on the server, download the Chrome `.zip` and unpack it into a folder
   on the computer (or use the `chrome-extension/` folder of a repository clone).
2. Open `chrome://extensions`, turn on **Developer mode**, press **Load unpacked** and choose that folder.
3. Click the **Lamplit Links** icon in the toolbar (pin it in the puzzle menu if needed). On the first start enter the
   server address, for example `http://192.168.1.10:8080` (or `http://<server>:8080/links/`; it is cut to the server
   root), press **Save** and allow access to that server. The collection selector appears with the first user ("Me");
   create more users with `+` next to it (or on `/links/who`).
4. Open any page, click the icon: the address and title are prefilled — choose the collection and group and press
   **Share current tab**. The collection/group are remembered; the recent list shows the group of each link. The title
   opens the link in a new tab, `×` deletes it, the gear changes the server or device name. If the current tab is
   already a Lamplit page (for example `/links/`), its server address is filled in for you.

After editing files in `chrome-extension/`, press **Reload** on `chrome://extensions`.

### Firefox

1. Open `http://<server>:8080/links/extensions`, download the Firefox `.xpi` (a plain zip; it can also be loaded
   straight from the clone's `firefox-extension/` folder).
2. Open `about:debugging#/runtime/this-firefox`, press **Load Temporary Add-on…** and choose `manifest.json` from the
   unpacked folder (or the `.xpi` itself).
3. Pin the **Lamplit Links** button, open the popup and set the server address and device name as in Chrome; allow
   access to the server when asked.
4. A temporary add-on lives until Firefox is closed. A regular Firefox release installs only signed add-ons: sign the
   folder through [addons.mozilla.org](https://addons.mozilla.org/developers/) or use Firefox Developer Edition /
   Nightly / ESR with `xpinstall.signatures.required = false` in `about:config` and load a packed copy (for example
   `cd firefox-extension && zip -r ../lamplit-links.xpi .`). Loading it temporarily from `about:debugging` works on any
   Firefox without signing it.

## Server side

- Service: `link-exchange` (`link-exchange/Dockerfile`: `python:3.12-alpine` + Jinja2, the code is mounted read-only at
  `/app`, the shared header at `/shared`, the data at `/data`, and the extension folders at `/extensions/chrome` and
  `/extensions/firefox` read-only for the downloads).
- nginx serves it at `/links/` (port 8080, or https when `tools/cert.sh` has a certificate); the service itself listens
  on the internal port 8098 and is not published on the host.
- Data: `link-exchange-data/links.json` (created by `tools/manage.sh up`/`first_run`; not in git). Version 1 files
  (only `"links"`) are migrated automatically: the default user "Me" is created and the old links go into its
  collection.
- Health: `GET /links/health` or `GET /links/api/health` → `{"status": "ok", "links": N, "users": N, "groups": N}`; the
  container has a healthcheck and `tools/manage.sh status` checks `Links`.
- After changing code in `link-exchange/*.py`, `templates/`, `static/` or `shared/`: `docker compose restart link-exchange`
  (the deploy plan in `tools/manage.sh` does it for you). After changing `link-exchange/Dockerfile`:
  `tools/manage.sh rebuild link-exchange`. After changing `nginx/default.conf`:
  `docker compose up -d --force-recreate proxy`.

## API

The extensions use the JSON API under `/links/api/`. User-scoped calls (`/groups`, `/links`) need the user: the header
`X-Links-User: <id>`, or `?user=<id>` (GET/DELETE), or `user_id` in the JSON body (POST/PUT); without it the answer is
`400 {"error": "user is required…", "code": "no_user"}`. Errors are `{"error": "…", "code": "…"}`; duplicate names and
the last user are `409`, missing objects `404`, validation `400`.

| Method | Path | |
|---|---|---|
| `GET` | `/links/api/users` | All users with `link_count` and `group_count`. |
| `POST` | `/links/api/users` | `{name}` → `201` a new user (default "Me" exists from the start). |
| `PUT` | `/links/api/users/<id>` | `{name}` → rename. |
| `DELETE` | `/links/api/users/<id>` | Deletes the user and their links and groups (the last user: `409 last_user`). |
| `GET` | `/links/api/groups` | The user's groups with their `count`. |
| `POST` | `/links/api/groups` | `{name}` → `201` a new group (names are unique per user, case-insensitive). |
| `PUT` | `/links/api/groups/<id>` | `{name}` → rename the user's group. |
| `DELETE` | `/links/api/groups/<id>` | Deletes the group; its links stay without a group (`group_id: null`). |
| `GET` | `/links/api/links?q=&device=&group=&limit=` | The user's links, newest first. `group=<id>` — one group, `group=none` — ungrouped, omitted — all; `q` searches URL, title, domain, device and group; `device` matches exactly; `limit` is 1–500. |
| `POST` | `/links/api/links` | `{url, title?, device?, group_id?}` → `201` new link, `200` when the URL is already in this user's collection (moved to the top and updated). `group_id` omitted keeps the old group on a repeat; `null`/empty moves it to no group. |
| `PUT` | `/links/api/links/<id>` | `{title?, group_id?}` — edit a title or move the link; only the fields given are changed. |
| `DELETE` | `/links/api/links/<id>` | `200 {"deleted": true}` or `404`. |
| `GET` | `/links/api/health`, `/links/health` | `{"status": "ok", "links": N, "users": N, "groups": N}`. |

A link returned by the API:

```json
{
  "id": 1,
  "user_id": 2,
  "group_id": 3,
  "group_name": "Reading",
  "url": "https://example.com/article",
  "title": "An article",
  "domain": "example.com",
  "source_device": "Chrome · Linux",
  "created_at": "2026-12-28T10:13:03.917Z"
}
```

`url` is required and must be `http://` or `https://` (a bare domain such as `example.com/page` gets `https://`;
other schemes are refused with `400 bad_url`). URL up to 2048 characters, title up to 300, device up to 80, user name
up to 60, group name up to 80; control characters are removed. `device` in the body (or the `X-Device` header) becomes
`source_device`, else empty; the page's own form sends `device = "web"`.

**CORS and nginx.** API responses to `chrome-extension://…` and `moz-extension://…` origins carry
`Access-Control-Allow-Origin` (the origin is reflected), `Access-Control-Allow-Methods: GET, POST, PUT, DELETE, OPTIONS`,
`Access-Control-Allow-Headers: Content-Type, X-Device, X-Links-User` and `Access-Control-Max-Age`; `OPTIONS` is answered
with `204`. nginx still refuses requests that change something from a page of another site (`$lamplit_cross_site`), with
one narrow exception: an extension origin may call `/links/api/` (`$lamplit_links_extension` in `nginx/default.conf`).
Extension origins calling other sections, and normal web pages calling `/links/api/`, get `403`. The service also
refuses non-extension `Origin` headers on its own API writes in case it is reached directly. Requests without an `Origin`
header (curl, the apps) work as before.

## Web page

`/links/` is rendered on the server (Jinja2, the header from `shared/templates/shared/ui.html`, `shared/static/base.css`
and `link-exchange/static/links.css`), `/links/who` manages users. Forms work without JavaScript:

- `POST /links/add` (`url`, `title`, `group_id`, `g`) adds a link to the current user's collection and redirects to
  `/links/?ok=added` (keeping the group view `g`);
- `POST /links/delete` (`id`) and `POST /links/move` (`id`, `group_id`) delete a link or move it to another group;
- `GET /links/groups` manages the current user's groups; `POST /links/groups/add`, `/links/groups/rename`,
  `/links/groups/delete` (`name`, `id`) create, rename and delete them (redirecting back to `/links/groups?ok=…`);
- `GET /links/extensions` — the instructions and downloads; `GET /links/extensions/chrome.zip` and
  `/links/extensions/firefox.xpi` (also `.zip`) — the archives (built from the mounted extension folders; `404` when a
  folder is not mounted);
- `GET /links/manifest.webmanifest`, `/links/sw.js`, `/links/static/pwa.js` — the PWA; `GET /links/share?url=&title=&text=`
  — the Android share target, redirects to `/links/?su=<url>&st=<title>` which prefills the add form;
- `POST /links/who/add`, `/links/who/rename`, `/links/who/delete` (`name`, `id`) manage users; picking a user is
  `GET /links/?u=<id>` (kept in the `lu` cookie);
- `?q=` searches (the shared header's search field submits to `/links/` and keeps the group filter in a hidden `g`);
  `?g=<id>|none` filters by group; `?l=uk|en|ru` switches the language.

Every value is escaped in the templates; a stored URL is only rendered as a link after the `http(s)` validation. The
delete buttons of users and groups ask for confirmation when JavaScript is available.

## Data file

`link-exchange-data/links.json` (version 2):

```json
{
  "version": 2,
  "users": [{"id": 1, "name": "Me", "color": "#1e88e5", "created_at": "2026-12-28T10:28:09.548Z"}],
  "groups": [{"id": 1, "user_id": 1, "name": "Work", "created_at": "2026-12-28T10:30:00.000Z"}],
  "links": [{"id": 1, "user_id": 1, "group_id": 1, "url": "https://example.com", "title": "",
             "domain": "example.com", "source_device": "Firefox", "created_at": "2026-12-28T10:13:03.917Z"}]
}
```

Writes are atomic (a temporary file in the same folder + `os.replace`), under a lock; per-user trimming keeps the last
500 links of each user. If the file is unreadable or corrupt, it is moved aside as `links.json.corrupt-<timestamp>` and
the service starts with a fresh default user instead of overwriting the data silently.

## Files

- `link-exchange/app.py` — HTTP server, routes, JSON API, CORS, cookies, downloads, share target; `store.py` — JSON
  storage (users, groups, links), validation and v1 migration; `extensions.py` — zipping the mounted Chrome/Firefox
  folders and their manifest info; `pages.py`, `texts.py`, `templates/{links,who,groups,extensions}.html`,
  `static/{links.css,pwa.js}`, `manifest.webmanifest`, `sw.js`, `favicon.png`, `icon.png`, `icon-192.png`,
  `icon-512.png` — the pages and the PWA.
- `chrome-extension/`, `firefox-extension/` — `manifest.json`, `popup.html`, `popup.css`, `popup.js`, `icons/`.
- `tests/test_links.py` — the store, migration, users/groups/isolation, API/CORS, all page forms and headers,
  the extensions page and both archive downloads, the PWA manifest, service worker and share target.
- Wiring: `docker-compose.yml`, `nginx/default.conf`, `nginx/home/{index.html,home.js,switch.js,links.png}`,
  `tools/manage.sh`, `desktop/src/{main.js,i18n.js,ui/rail.js,ui/settings.js}`, `shared/` (header/base styles).

## Tests

```sh
tools/test.sh tests/test_links.py -q
```
