#!/usr/bin/env bash
# Control panel for this server: status, start, restart, stop, rebuild, deploy from git, logs, page checks,
# the Android APK. Pure bash + docker compose (no whiptail/dialog needed), works over ssh.
#
#   tools/manage.sh                    the menu
#   tools/manage.sh status             services and page checks, once
#   tools/manage.sh check              page checks only
#   tools/manage.sh up      [svc…]     start (all default services when none given)
#   tools/manage.sh restart  svc…      restart (code is mounted: enough after editing reader/, tube/, media/, music/; music-out for music/out*)
#   tools/manage.sh stop     svc…
#   tools/manage.sh rebuild  svc…      build the image again and recreate the container (after a Dockerfile change)
#   tools/manage.sh deploy             git pull and apply what changed (shows the plan, asks first; -y: don't ask)
#   tools/manage.sh plan               what deploy would do, as plain lines (for ./manage, the server panel)
#   tools/manage.sh logs     svc [n]   the last n lines (default 80)
#   tools/manage.sh apk                fetch the newest Android APK built by GitHub Actions
#   tools/manage.sh desktop            fetch the newest desktop app built by GitHub Actions
#   tools/manage.sh test [args…]       run the Python tests (tests/) in a throwaway container (tools/test.sh)
#   tools/manage.sh auth [status|add|set|del|on|off]   login form for the https host name(s): users, passwords (hidden), enable/disable
#   tools/manage.sh https [status]     https: token, certificate, DNS name, renewal (README: "HTTPS (optional)")
#   tools/manage.sh https token        save the Cloudflare API token (read from stdin / asked) into certs/cloudflare.ini
#   tools/manage.sh https issue NAME [IP]   DNS record NAME → this server (made in Cloudflare if missing), certificate
#   tools/manage.sh https renew        renew the certificate now if it is due, reload nginx
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT=$PWD
DC="docker compose"
YES=0

# ---------------------------------------------------------------- look
if [ -t 1 ]; then
  B=$'\e[1m'; D=$'\e[2m'; R=$'\e[31m'; G=$'\e[32m'; Y=$'\e[33m'; C=$'\e[36m'; M=$'\e[35m'; N=$'\e[0m'
else
  B=; D=; R=; G=; Y=; C=; M=; N=
fi
W=78                                   # inner width of the boxes

rep() { local s=; for ((i = 0; i < $2; i++)); do s+=$1; done; printf '%s' "$s"; }
vlen() { local s; s=$(printf '%s' "$1" | sed $'s/\e\\[[0-9;]*m//g'); printf '%s' "${#s}"; }
top() { local t=" $1 "; printf '%s╭─%s%s%s╮%s\n' "$C" "$B$t$N$C" "$(rep ─ $((W - ${#t} - 1)))" "" "$N"; }
mid() { printf '%s├%s┤%s\n' "$C" "$(rep ─ "$W")" "$N"; }
bot() { printf '%s╰%s╯%s\n' "$C" "$(rep ─ "$W")" "$N"; }
row() { local l; l=$(vlen "$1"); printf '%s│%s %s%*s%s│%s\n' "$C" "$N" "$1" $((W - l - 1)) '' "$C" "$N"; }
say() { printf '%s\n' "$*"; }
ok() { say "${G}✔${N} $*"; }
warn() { say "${Y}▲${N} $*"; }
err() { say "${R}✖${N} $*"; }
ask() { [ "$YES" = 1 ] && return 0; local a; read -r -p "$* [y/N] " a; [[ $a == [yYдД]* ]]; }
pause() { [ -t 0 ] && read -r -s -n1 -p "${D}  press any key…${N}" && echo; }

# ---------------------------------------------------------------- services
DEFAULT=$($DC config --services 2>/dev/null | sort)
ALL=$( { printf '%s\n' "$DEFAULT"; $DC --profile '*' config --services 2>/dev/null | sort | grep -vxF "$DEFAULT"; } )   # optional ones last
state() { $DC --profile '*' ps -a --format '{{.Service}}|{{.State}}|{{.Status}}' 2>/dev/null; }
is_running() { state | grep -q "^$1|running|"; }

status_box() {
  local st svc s info dot opt
  st=$(state)
  top "Services · $(hostname) · $(git rev-parse --abbrev-ref HEAD 2>/dev/null)@$(git rev-parse --short HEAD 2>/dev/null)"
  for svc in $ALL; do
    s=$(grep "^$svc|" <<<"$st" | head -1)
    opt=; grep -qx "$svc" <<<"$DEFAULT" || opt=" ${D}(optional)${N}"
    if [ -z "$s" ]; then dot="${D}○${N}"; info="${D}not created${N}"
    else
      case $(cut -d'|' -f2 <<<"$s") in
        running) dot="${G}●${N}" ;;
        restarting) dot="${Y}◐${N}" ;;
        *) dot="${R}●${N}" ;;
      esac
      info=$(cut -d'|' -f3 <<<"$s")
    fi
    row "$(printf '%s %-15s %s' "$dot" "$svc" "$info")$opt"
  done
  mid
  checks_rows
  bot
}

# what the services answer through nginx (port 8080) and the VNC port
CHECKS=("Library|http://127.0.0.1:8080/books/" "Start page|http://127.0.0.1:8080/" "Movies|http://127.0.0.1:8080/movies/api/ping"
        "Tube|http://127.0.0.1:8080/tube/" "Music|http://127.0.0.1:8080/music/api/ping"
        "Music devices|http://127.0.0.1:8080/music/api/out/devices" "Links|http://127.0.0.1:8080/links/health")
checks_rows() {
  local c name url code t
  for c in "${CHECKS[@]}"; do
    name=${c%%|*}; url=${c#*|}
    read -r code t < <(curl -s -o /dev/null -m 6 -w '%{http_code} %{time_total}' "$url" 2>/dev/null || echo "000 0")
    t=$(awk -v t="$t" 'BEGIN { printf "%d ms", t * 1000 }')
    if [[ $code =~ ^[23] ]]; then row "$(printf '%s %-15s %s %s' "${G}✔${N}" "$name" "$code" "${D}${t}  $url${N}")"
    else row "$(printf '%s %-15s %s %s' "${R}✖${N}" "$name" "$code" "${D}$url${N}")"; fi
  done
  if timeout 2 bash -c ': </dev/tcp/127.0.0.1/'"${VNC_PORT:-5900}" 2>/dev/null; then
    row "$(printf '%s %-15s %s' "${G}✔${N}" "VNC panel" "${D}port ${VNC_PORT:-5900} open${N}")"
  else
    row "$(printf '%s %-15s %s' "${R}✖${N}" "VNC panel" "${D}port ${VNC_PORT:-5900} closed${N}")"
  fi
  local name days
  name=$(https_name)
  if [ -n "$name" ]; then
    days=$(https_days "$name")
    if [ -z "$days" ]; then row "$(printf '%s %-15s %s' "${R}✖${N}" "HTTPS" "${D}$name: no answer on port $(https_port)${N}")"
    elif [ "$days" -lt 14 ]; then row "$(printf '%s %-15s %s' "${Y}▲${N}" "HTTPS" "$name: ${Y}$days days left${N}")"
    else row "$(printf '%s %-15s %s' "${G}✔${N}" "HTTPS" "${D}$name · $days days left${N}")"; fi
  fi
}

# ---------------------------------------------------------------- https (tools/cert.sh does the certificate itself)
env_get() { local v; v=$(sed -n "s/^$1=//p" .env 2>/dev/null | tail -1 | tr -d '"'"'"); printf '%s' "${v:-$2}"; }
https_port() { env_get HTTPS_PORT 443; }
https_name() { sed -n 's#.*/live/\([^/]*\)/fullchain.pem;#\1#p' certs/tls/https.conf 2>/dev/null | head -1; }
lan_ip() { ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p'; }
# days until the certificate nginx serves for NAME expires (empty: no answer); curl prints "expire date:" with -v
https_days() {
  local d end
  d=$(curl -skv -o /dev/null -m 8 --resolve "$1:$(https_port):127.0.0.1" "https://$1:$(https_port)/" 2>&1 |
      sed -n 's/^\*  *expire date: //p' | head -1)
  [ -n "$d" ] && end=$(date -d "$d" +%s 2>/dev/null) && echo $(( (end - $(date +%s)) / 86400 ))
}
cf_token() { sed -n 's/^[[:space:]]*dns_cloudflare_api_token[[:space:]]*=[[:space:]]*//p' certs/cloudflare.ini 2>/dev/null | tr -d '[:space:]'; }
# the Cloudflare API: cf METHOD PATH [JSON]; the token goes in through stdin, not the command line
cf() {
  curl -s -m 20 -X "$1" -H @- -H 'Content-Type: application/json' ${3:+--data "$3"} \
    "https://api.cloudflare.com/client/v4$2" <<<"Authorization: Bearer $(cf_token)"
}
json_first() { grep -o "\"$1\":\"[^\"]*\"" | head -1 | cut -d'"' -f4; }   # the first "key":"value" of a JSON answer

https_status() {
  local name port tok ip got days
  name=$(https_name); port=$(https_port); ip=$(lan_ip)
  if [ -d certs/cloudflare.ini ]; then warn "token: certs/cloudflare.ini is a folder left by docker (t replaces it)"
  elif [ -z "$(cf_token)" ]; then warn "token: none yet (t: paste a Cloudflare API token, template “Edit zone DNS”)"
  elif cf GET /user/tokens/verify | grep -q '"status":"active"'; then ok "token: saved and active"
  else warn "token: saved, but Cloudflare does not confirm it (expired, wrong, or no internet)"; fi
  if [ -z "$name" ]; then
    say "  certificate: none yet (i: enter a name like media.example.com; this server: ${ip:-?})"
    return 0
  fi
  days=$(https_days "$name")
  if [ -z "$days" ]; then err "certificate: $name, but nothing answers on port $port"
  elif [ "$days" -lt 14 ]; then warn "certificate: $name, $days days left (r: renew)"
  else ok "certificate: $name, $days days left (renewed automatically 30 days before)"; fi
  got=$(getent hosts "$name" | awk '{print $1; exit}')
  if [ -z "$got" ]; then warn "name: $name does not resolve here (router “rebind protection”? see README)"
  elif [ "$got" = "$ip" ]; then ok "name: $name → $got (this server)"
  else warn "name: $name → $got, but this server is ${ip:-?}"; fi
  if is_running certbot; then ok "renewal: the certbot service runs"
  else warn "renewal: the certbot service is not running (COMPOSE_PROFILES=https in .env, then start all)"; fi
  say "  open: https://$name$([ "$port" = 443 ] || echo ":$port")/"
}

https_token() {
  local tok
  if [ -t 0 ]; then read -r -s -p "Cloudflare API token (input hidden): " tok; echo; else read -r tok || true; fi
  tok=$(printf '%s' "$tok" | tr -d '[:space:]')
  [[ $tok =~ ^[A-Za-z0-9_-]{20,}$ ]] || { err "that does not look like a Cloudflare API token"; return 1; }
  tools/cert.sh --prepare || return 1
  ( umask 077; printf 'dns_cloudflare_api_token = %s\n' "$tok" > certs/cloudflare.ini ) || { err "cannot write certs/cloudflare.ini"; return 1; }
  chmod 600 certs/cloudflare.ini
  if cf GET /user/tokens/verify | grep -q '"status":"active"'; then ok "token saved, Cloudflare confirms it is active"
  else warn "token saved, but Cloudflare does not confirm it (check it, or the internet connection)"; fi
}

https_issue() {
  local name=${1:-} ip=${2:-$(lan_ip)} d zone rec cur got
  name=${name,,}
  [[ $name =~ ^([a-z0-9-]+\.)+[a-z]{2,}$ ]] || { err "usage: https issue NAME [IP], e.g. media.example.com"; return 1; }
  [[ $ip =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { err "cannot tell this server's LAN address: give it, https issue $name 192.168.1.10"; return 1; }
  [ -n "$(cf_token)" ] || { err "no Cloudflare token yet: tools/manage.sh https token (in ./manage: h, then t)"; return 1; }
  d=$name
  while [[ $d == *.* ]]; do
    zone=$(cf GET "/zones?name=$d" | json_first id)
    [ -n "$zone" ] && break
    d=${d#*.}
  done
  [ -n "$zone" ] || { err "no Cloudflare zone for $name that the token may edit (is the domain in this Cloudflare account?)"; return 1; }
  rec=$(cf GET "/zones/$zone/dns_records?type=A&name=$name")
  cur=$(json_first content <<<"$rec")
  if [ -z "$cur" ]; then
    if cf POST "/zones/$zone/dns_records" "{\"type\":\"A\",\"name\":\"$name\",\"content\":\"$ip\",\"ttl\":1,\"proxied\":false}" |
       grep -q '"success":true'; then ok "DNS: $name → $ip created in Cloudflare (DNS only)"
    else err "DNS: could not create the record (does the token have Zone → DNS → Edit?)"; return 1; fi
  elif [ "$cur" = "$ip" ]; then ok "DNS: $name → $ip already"
  else warn "DNS: $name points to $cur, not to this server ($ip): left as it is, change it in Cloudflare if needed"; fi
  grep -q '"proxied":true' <<<"$rec" && warn "DNS: the record is proxied (orange cloud): switch it to DNS only, Cloudflare cannot reach a LAN address"
  tools/cert.sh "$name" || return 1
  got=$(getent hosts "$name" | awk '{print $1; exit}')
  if [ "$got" = "$ip" ]; then ok "$name resolves to $ip here"
  else warn "$name does not resolve to $ip here yet (${got:-nothing}): wait a minute, or the router blocks it (“rebind protection”, see README)"; fi
}

https_renew() {
  is_running certbot || $DC --profile https up -d certbot || return 1
  $DC --profile https exec -T certbot certbot renew && $DC exec -T proxy nginx -s reload && ok "done (renews only when 30 days or less are left)"
}

do_https() {
  local sub=${1:-status}; shift || true
  case $sub in
    status) https_status ;;
    token) https_token ;;
    issue) https_issue "$@" ;;
    renew) https_renew ;;
    *) err "https: status | token | issue NAME [IP] | renew"; return 1 ;;
  esac
}

# ---------------------------------------------------------------- auth (the single sign-in form for https host names)
# Accounts live in certs/tls/auth-users.json (mounted into the auth service at /tls/auth-users.json, mode 600):
# several logins with PBKDF2-SHA256 hashes, never plaintext; auth/app.py re-reads the file when it changes, so
# add/set/del/on/off apply at once without restarting anything. The old single AUTH_USER / AUTH_PASSWORD_HASH in
# .env is moved into the file on the first auth command (and is still read by the auth service until then).
AUTH_FILE="${AUTH_USERS_FILE:-certs/tls/auth-users.json}"
AUTH_HASH=''
env_del() {  # KEY
  KEY="$1" python3 - <<'PY'
import os, pathlib
p = pathlib.Path('.env')
if p.exists():
    key = os.environ['KEY']
    lines = [l for l in p.read_text().splitlines() if not l.startswith(key + '=')]
    p.write_text('\n'.join(lines) + ('\n' if lines else ''))
PY
}
auth_py() { python3 auth/users.py --file "$AUTH_FILE" "$@"; }
auth_protected() { sed -n 's/^\([^ ]*\) 1;.*/\1/p' certs/tls/https.protect 2>/dev/null | tr '\n' ' '; }

auth_migrate() {
  local legacy_user legacy_hash
  mkdir -p "$(dirname "$AUTH_FILE")" 2>/dev/null || true
  legacy_user=$(env_get AUTH_USER '')
  legacy_hash=$(env_get AUTH_PASSWORD_HASH '')
  [ -n "$legacy_user" ] && [ -n "$legacy_hash" ] || return 0
  [ ! -f "$AUTH_FILE" ] || return 0
  if printf '%s\n' "$legacy_hash" | auth_py set "$legacy_user" --create >/dev/null 2>&1; then
    env_del AUTH_USER
    env_del AUTH_PASSWORD_HASH
    say "old single login '${B}${legacy_user}${N}' moved to ${AUTH_FILE}"
  else
    warn "could not move the old login to ${AUTH_FILE} (it stays in .env and works as before)"
  fi
}

auth_read_password() {
  local p1 p2 hash
  if [ -t 0 ]; then
    read -r -s -p "Password (input hidden): " p1; echo
    read -r -s -p "Repeat password: " p2; echo
  else
    IFS= read -r p1 || true
    IFS= read -r p2 || true
  fi
  [ -n "$p1" ] || { err "password is empty"; return 1; }
  [ "$p1" = "$p2" ] || { err "passwords do not match"; return 1; }
  [ ${#p1} -ge 6 ] || { err "password is too short (at least 6 characters)"; return 1; }
  hash=$(printf '%s\n' "$p1" | python3 auth/passwd.py) || { err "could not hash the password"; return 1; }
  unset p1 p2
  AUTH_HASH=$hash
}

auth_show_hint() {
  local name
  name=$(https_name)
  if [ -n "$name" ]; then say "  login: https://$name/  logout: https://$name/__logout"; fi
}

auth_status() {
  local hosts out en count login created
  auth_migrate
  hosts=$(auth_protected)
  if [ ! -f "$AUTH_FILE" ]; then
    warn "login form: off (no users; add one: tools/manage.sh auth add LOGIN)"
    out="enabled=0 users=0"
  elif out=$(auth_py status 2>/dev/null); then
    en=${out#enabled=}; en=${en%% *}
    count=${out##*users=}
    if [ "$en" = "1" ]; then ok "login form: enabled (${B}${count}${N} user(s))"
    elif [ "${count:-0}" -gt 0 ]; then warn "login form: off (${count} user(s) kept; enable: tools/manage.sh auth on)"
    else warn "login form: off (no users; add one: tools/manage.sh auth add LOGIN)"; fi
    while IFS=$'\t' read -r login created; do
      [ -n "$login" ] || continue
      if [ -n "$created" ]; then say "  - ${B}${login}${N} (since ${created%%T*})"; else say "  - ${B}${login}${N}"; fi
    done < <(auth_py list 2>/dev/null)
  else
    err "accounts file ${AUTH_FILE} is corrupt or unreadable: $(auth_py status 2>&1 | head -1)"
    return 1
  fi
  if [ -n "$hosts" ]; then say "  protected host: ${hosts% } (https; http redirects there)"
  else say "  no https host yet (tools/cert.sh NAME writes certs/tls/https.protect)"; fi
  say "  LAN addresses (IP, .local/.lan) stay passwordless"
  if is_running auth; then ok "  auth service runs"
  else warn "  auth service is not running (docker compose up -d auth)"; fi
  [ "${en:-0}" = "1" ] && auth_show_hint
}

auth_add() {
  local login=${1:-}
  if [ -z "$login" ] && [ -t 0 ]; then read -r -p "Login: " login || true; fi
  [ -n "$login" ] || { err "usage: tools/manage.sh auth add LOGIN"; return 1; }
  auth_migrate
  auth_read_password || return 1
  printf '%s\n' "$AUTH_HASH" | auth_py add "$login" >/dev/null || return 1
  ok "user ${B}${login}${N} added to ${AUTH_FILE}"
  local out en
  out=$(auth_py status 2>/dev/null); en=${out#enabled=}; en=${en%% *}
  if [ "$en" = "0" ]; then warn "login form is off: enable it with tools/manage.sh auth on"; fi
  [ "$en" = "1" ] && auth_show_hint
}

auth_set() {
  local login=${1:-}
  if [ -z "$login" ]; then
    if [ -t 0 ]; then read -r -p "Login [$(id -un)]: " login || true; fi
    [ -n "$login" ] || login=$(id -un)
  fi
  auth_migrate
  auth_read_password || return 1
  printf '%s\n' "$AUTH_HASH" | auth_py set "$login" --create >/dev/null || return 1
  ok "password of ${B}${login}${N} set (other sessions of this user are signed out)"
  local out en
  out=$(auth_py status 2>/dev/null); en=${out#enabled=}; en=${en%% *}
  if [ "$en" = "0" ]; then warn "login form is off: enable it with tools/manage.sh auth on"; fi
  [ "$en" = "1" ] && auth_show_hint
}

auth_del() {
  local login=${1:-}
  if [ -z "$login" ] && [ -t 0 ]; then read -r -p "Login to delete: " login || true; fi
  [ -n "$login" ] || { err "usage: tools/manage.sh auth del LOGIN"; return 1; }
  auth_migrate
  auth_py del "$login" >/dev/null || return 1
  ok "user ${B}${login}${N} deleted"
  local count
  count=$(auth_py count 2>/dev/null || echo 0)
  [ "${count:-0}" = "0" ] && warn "no users left: the login form is off"
  return 0
}

auth_on() {
  local count
  auth_migrate
  count=$(auth_py count 2>/dev/null || echo 0)
  if [ "${count:-0}" = "0" ]; then err "no users yet: add one with tools/manage.sh auth add LOGIN"; return 1; fi
  auth_py enable >/dev/null || return 1
  ok "login form enabled (${B}${count}${N} user(s))"
  auth_show_hint
}

auth_off() {
  auth_migrate
  auth_py disable >/dev/null || return 1
  ok "login form off (accounts kept in ${AUTH_FILE}; enable: tools/manage.sh auth on)"
}

do_auth() {
  local sub=${1:-status}; shift || true
  case $sub in
    status|list) auth_status ;;
    add) auth_add "$@" ;;
    set|passwd) auth_set "$@" ;;
    del|remove|rm) auth_del "$@" ;;
    on|enable) auth_on ;;
    off|disable) auth_off ;;
    *) err "auth: status | add [LOGIN] | set [LOGIN] | del LOGIN | on | off"; return 1 ;;
  esac
}

# ---------------------------------------------------------------- actions
# a fresh clone: the folders the services mount (else docker makes them root-owned) and .env from the example
first_run() {
  mkdir -p books export certs/tls certs/letsencrypt link-exchange-data 2>/dev/null
  [ -f .env ] || { cp .env.example .env && warn "created .env from .env.example: check it (HA_URL, MEDIA_SOURCES, …)"; }
}
do_up() { first_run; if [ $# -eq 0 ]; then $DC up -d; else $DC --profile '*' up -d "$@"; fi; }
do_restart() { [ $# -gt 0 ] || { err "which service?"; return 1; }
  local s rc=0; for s in "$@"; do
    if [ "$s" = proxy ]; then $DC up -d --force-recreate proxy    # nginx files are mounted one by one: recreate, don't reload
    else $DC --profile '*' restart "$s"; fi || { err "restart of $s failed"; rc=1; }
  done; return $rc; }
do_stop() { [ $# -gt 0 ] || { err "which service?"; return 1; }; $DC --profile '*' stop "$@"; }
do_rebuild() { [ $# -gt 0 ] || { err "which service?"; return 1; }
  $DC --profile '*' build "$@" || { err "build of $* failed"; return 1; }
  $DC --profile '*' up -d --force-recreate "$@" || { err "recreating $* failed"; return 1; }; }
do_logs() { [ $# -gt 0 ] || { err "which service?"; return 1; }; $DC --profile '*' logs --tail "${2:-80}" "$1"; }
do_apk() { command -v gh >/dev/null || { err "the GitHub CLI (gh) is not installed"; return 1; }; tools/fetch-android-apk.sh; }
do_desktop() { command -v gh >/dev/null || { err "the GitHub CLI (gh) is not installed"; return 1; }; tools/fetch-desktop-app.sh; }
do_test() { tools/test.sh "$@"; }

# the keys of the deploy plan in a fixed order: sorted, vnc-browser after vnc-panel (it uses vnc-panel's image)
plan_keys() { printf '%s\n' "$@" | sort | awk '$0 == "vnc-browser" { b = 1; next } { print } END { if (b) print "vnc-browser" }'; }

# git pull, then what the changed files need: a restart for mounted code, a rebuild for a Dockerfile,
# a recreated proxy for nginx files, "up -d" for docker-compose.yml. Optional services only when they run.
# PLAN_ONLY=1: print the plan for the server panel (./manage) and stop: "C <hash> <subject>" per new commit,
# "P <action> <service>" per step, "S <message>" when there is nothing to do or it cannot go on.
PLAN_ONLY=0
do_deploy() {
  local up base files f svc kind failed=()
  if [ "$PLAN_ONLY" = 1 ]; then
    git fetch -q || { say "S git fetch failed"; return 1; }
    up=$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null) || { say "S the branch has no upstream"; return 1; }
    [ "$(git rev-parse HEAD)" = "$(git rev-parse "$up")" ] && { say "S already at $up ($(git rev-parse --short HEAD))"; return 0; }
    [ "$(git merge-base HEAD "$up")" != "$(git rev-parse HEAD)" ] && { say "S local commits that are not on $up: resolve by hand"; return 1; }
    git log --format='C %h %s' HEAD.."$up"
  fi
  [ "$PLAN_ONLY" = 1 ] || { git fetch -q || { err "git fetch failed"; return 1; }; }
  up=$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null) || { err "the branch has no upstream"; return 1; }
  base=$(git merge-base HEAD "$up")
  if [ "$(git rev-parse HEAD)" = "$(git rev-parse "$up")" ]; then ok "already at $up ($(git rev-parse --short HEAD))"; return 0; fi
  if [ "$base" != "$(git rev-parse HEAD)" ]; then err "local commits that are not on $up: resolve by hand (git status)"; return 1; fi
  [ "$PLAN_ONLY" = 1 ] || top "Deploy: $(git rev-parse --short HEAD) → $(git rev-parse --short "$up")"
  [ "$PLAN_ONLY" = 1 ] || while read -r f; do row "${D}$f${N}"; done < <(git log --format='%h %s' HEAD.."$up" | cut -c1-$((W - 2)))
  files=$(git diff --name-only HEAD "$up")
  declare -A plan=()
  for f in $files; do
    case $f in
      reader/Dockerfile) plan[reader]=rebuild ;;      reader/*) plan[reader]=${plan[reader]:-restart} ;;
      media/Dockerfile) plan[media]=rebuild ;;        media/*) plan[media]=${plan[media]:-restart} ;;
      tube/Dockerfile) plan[tube]=rebuild ;;          tube/*) plan[tube]=${plan[tube]:-restart} ;;
      music/Dockerfile.out) plan[music-out]=rebuild ;;
      music/out_*|music/outputs.py) plan[music-out]=${plan[music-out]:-restart} ;;
      music/lib.py) plan[music]=${plan[music]:-restart}; plan[music-out]=${plan[music-out]:-restart} ;;
      music/Dockerfile) plan[music]=rebuild ;;        music/*) plan[music]=${plan[music]:-restart} ;;
      link-exchange/Dockerfile) plan[link-exchange]=rebuild ;; link-exchange/*) plan[link-exchange]=${plan[link-exchange]:-restart} ;;
      auth/Dockerfile) plan[auth]=rebuild ;; auth/*) plan[auth]=${plan[auth]:-restart} ;;
      shared/*) for s in media music tube reader link-exchange; do plan[$s]=${plan[$s]:-restart}; done ;;
      fb2c/Dockerfile) plan[fb2-converter]=rebuild ;; fb2c/*) plan[fb2-converter]=${plan[fb2-converter]:-restart} ;;
      vnc/*) plan[vnc-panel]=rebuild; is_running vnc-browser && plan[vnc-browser]=rebuild ;;
      browservice/*) is_running browservice && plan[browservice]=rebuild ;;
      nginx/*) plan[proxy]=recreate ;;
      docker-compose.yml) plan[_compose]=up ;;
      android/*) plan[_android]=apk ;;
      desktop/*) plan[_desktop]=desktop ;;
      tui/*) plan[_tui]=manage ;;
      tests/*|tools/test.sh|.github/*) ;;   # tests and CI: nothing runs from them
    esac
  done
  if [ "$PLAN_ONLY" = 1 ]; then
    for svc in $(plan_keys "${!plan[@]}"); do say "P ${plan[$svc]} $svc"; done
    [ -n "$(git status --porcelain --untracked-files=no)" ] && say "S uncommitted changes in the working tree: git pull may refuse"
    return 0
  fi
  mid
  if [ ${#plan[@]} -eq 0 ]; then row "nothing to restart (docs, tools)"; fi
  for svc in $(plan_keys "${!plan[@]}"); do
    kind=${plan[$svc]}
    case $svc in
      _compose) row "${M}up -d${N}      docker-compose.yml changed: recreate what it changes" ;;
      _android) row "${Y}apk${N}        the Android app changed: GitHub Actions builds it, then “Android APK”" ;;
      _desktop) row "${Y}desktop${N}    the desktop app changed: GitHub Actions builds it, then tools/manage.sh desktop" ;;
      _tui) row "${Y}manage${N}     the server panel changed: GitHub Actions builds ./manage, it comes with a later pull" ;;
      *) row "$(printf '%s%-10s%s %s' "$M" "$kind" "$N" "$svc")" ;;
    esac
  done
  bot
  [ -n "$(git status --porcelain --untracked-files=no)" ] && warn "uncommitted changes in the working tree: git pull may refuse"
  ask "Pull and apply?" || { say "cancelled"; return 0; }
  git pull --ff-only -q || { err "git pull failed"; return 1; }
  ok "now at $(git rev-parse --short HEAD)"
  if [ -n "${plan[_compose]:-}" ]; then   # nginx keeps the old addresses of recreated services: restarted too
    { $DC up -d && $DC restart proxy; } || { err "docker compose up -d failed"; return 1; }
  fi
  for svc in $(plan_keys "${!plan[@]}"); do
    case ${plan[$svc]} in
      restart) $DC restart "$svc" || failed+=("restart $svc") ;;
      rebuild) do_rebuild "$svc" || failed+=("rebuild $svc") ;;
      recreate) $DC up -d --force-recreate "$svc" || failed+=("recreate $svc") ;;
    esac
  done
  sleep 3
  status_box
  if [ ${#failed[@]} -gt 0 ]; then err "failed: ${failed[*]}"; return 1; fi
}

# ---------------------------------------------------------------- the menu
pick() {   # pick services: numbers separated by spaces, "a" for all running, Enter to cancel
  local i=1 svc a list=() out=()
  for svc in $ALL; do list+=("$svc"); printf '  %s%2d%s %s\n' "$B" "$i" "$N" "$svc" >&2; i=$((i + 1)); done
  read -r -p "  services (e.g. 1 3, a = all running): " a
  if [ "$a" = a ]; then state | awk -F'|' '$2 == "running" {print $1}'; return; fi
  for i in $a; do [[ $i =~ ^[0-9]+$ ]] && [ "$i" -ge 1 ] && [ "$i" -le ${#list[@]} ] && out+=("${list[$((i - 1))]}"); done
  printf '%s\n' "${out[@]}"
}

menu() {
  local k s
  while true; do
    clear 2>/dev/null || printf '\e[H\e[2J'
    status_box
    top "Actions"
    row "${B}1${N} refresh            ${B}5${N} rebuild image…        ${B}9${N} Android APK"
    row "${B}2${N} start all          ${B}6${N} deploy from git       ${B}0${N} quit"
    row "${B}3${N} restart…           ${B}7${N} logs…"
    row "${B}4${N} stop…              ${B}8${N} follow logs… ${D}(Ctrl+C back)${N}"
    row "${B}h${N} https: status ${D}(set up: tools/manage.sh https token | issue NAME, or ./manage → h)${N}"
    row "${B}a${N} login form: status ${D}(set: tools/manage.sh auth set | off)${N}"
    bot
    read -r -s -n1 -p "  › " k; echo
    case $k in
      1|'') ;;
      2) do_up; pause ;;
      3) mapfile -t s < <(pick); [ ${#s[@]} -gt 0 ] && do_restart "${s[@]}"; pause ;;
      4) mapfile -t s < <(pick); [ ${#s[@]} -gt 0 ] && ask "stop ${s[*]}?" && do_stop "${s[@]}"; pause ;;
      5) mapfile -t s < <(pick); [ ${#s[@]} -gt 0 ] && ask "rebuild ${s[*]}?" && do_rebuild "${s[@]}"; pause ;;
      6) do_deploy; pause ;;
      7) mapfile -t s < <(pick); [ ${#s[@]} -gt 0 ] && { do_logs "${s[0]}" 120 | less -R +G; } ;;
      8) mapfile -t s < <(pick); [ ${#s[@]} -gt 0 ] && { trap ':' INT; $DC --profile '*' logs -f --tail 40 "${s[0]}"; trap - INT; } ;;
      9) do_apk; pause ;;
      h|H) https_status; pause ;;
      a|A) auth_status; pause ;;
      0|q|Q) clear 2>/dev/null; exit 0 ;;
    esac
  done
}

# ---------------------------------------------------------------- command line
command -v docker >/dev/null || { err "docker is not installed"; exit 1; }
[ "${1:-}" = -y ] && { YES=1; shift; }
cmd=${1:-menu}; shift || true
[ "${1:-}" = -y ] && { YES=1; shift; }
case $cmd in
  menu) [ -t 0 ] || { status_box; exit 0; }; menu ;;
  status) status_box ;;
  check) top "Checks"; checks_rows; bot ;;
  up) do_up "$@" ;;
  restart) do_restart "$@" ;;
  stop) do_stop "$@" ;;
  rebuild) do_rebuild "$@" ;;
  deploy) do_deploy ;;
  plan) PLAN_ONLY=1; do_deploy ;;
  logs) do_logs "$@" ;;
  apk) do_apk ;;
  desktop) do_desktop ;;
  test) do_test "$@" ;;
  https) do_https "$@" ;;
  auth) do_auth "$@" ;;
  -h|--help|help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) err "unknown command: $cmd (see tools/manage.sh help)"; exit 1 ;;
esac
