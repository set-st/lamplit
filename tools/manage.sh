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
CHECKS=("Library|http://127.0.0.1:8080/books/" "Reader|http://127.0.0.1:8080/" "Movies|http://127.0.0.1:8080/movies/api/ping"
        "Tube|http://127.0.0.1:8080/tube/" "Music|http://127.0.0.1:8080/music/api/ping"
        "Music devices|http://127.0.0.1:8080/music/api/out/devices")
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
  local cert
  cert=$(ls certs/letsencrypt/live/*/cert.pem 2>/dev/null | head -1)
  if [ -n "$cert" ] && [ -r "$cert" ] && command -v openssl >/dev/null; then
    row "$(printf '%s %-15s %s' "${G}✔${N}" "Certificate" "${D}$(basename "$(dirname "$cert")") until $(openssl x509 -enddate -noout -in "$cert" | cut -d= -f2)${N}")"
  fi
}

# ---------------------------------------------------------------- actions
do_up() { if [ $# -eq 0 ]; then $DC up -d; else $DC --profile '*' up -d "$@"; fi; }
do_restart() { [ $# -gt 0 ] || { err "which service?"; return 1; }
  local s; for s in "$@"; do
    if [ "$s" = proxy ]; then $DC up -d --force-recreate proxy    # nginx files are mounted one by one: recreate, don't reload
    else $DC --profile '*' restart "$s"; fi
  done; }
do_stop() { [ $# -gt 0 ] || { err "which service?"; return 1; }; $DC --profile '*' stop "$@"; }
do_rebuild() { [ $# -gt 0 ] || { err "which service?"; return 1; }
  $DC --profile '*' build "$@" && $DC --profile '*' up -d --force-recreate "$@"; }
do_logs() { [ $# -gt 0 ] || { err "which service?"; return 1; }; $DC --profile '*' logs --tail "${2:-80}" "$1"; }
do_apk() { command -v gh >/dev/null || { err "the GitHub CLI (gh) is not installed"; return 1; }; tools/fetch-android-apk.sh; }

# git pull, then what the changed files need: a restart for mounted code, a rebuild for a Dockerfile,
# a recreated proxy for nginx files, "up -d" for docker-compose.yml. Optional services only when they run.
# PLAN_ONLY=1: print the plan for the server panel (./manage) and stop: "C <hash> <subject>" per new commit,
# "P <action> <service>" per step, "S <message>" when there is nothing to do or it cannot go on.
PLAN_ONLY=0
do_deploy() {
  local up base files f svc kind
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
      shared/*) for s in media music tube reader; do plan[$s]=${plan[$s]:-restart}; done ;;
      fb2c/Dockerfile) plan[fb2-converter]=rebuild ;; fb2c/*) plan[fb2-converter]=${plan[fb2-converter]:-restart} ;;
      vnc/*) plan[vnc-panel]=rebuild; is_running vnc-browser && plan[vnc-browser]=rebuild ;;
      browservice/*) is_running browservice && plan[browservice]=rebuild ;;
      nginx/*) plan[proxy]=recreate ;;
      docker-compose.yml) plan[_compose]=up ;;
      android/*) plan[_android]=apk ;;
      tui/*) plan[_tui]=manage ;;
    esac
  done
  if [ "$PLAN_ONLY" = 1 ]; then
    for svc in "${!plan[@]}"; do say "P ${plan[$svc]} $svc"; done
    [ -n "$(git status --porcelain --untracked-files=no)" ] && say "S uncommitted changes in the working tree: git pull may refuse"
    return 0
  fi
  mid
  if [ ${#plan[@]} -eq 0 ]; then row "nothing to restart (docs, tools)"; fi
  for svc in "${!plan[@]}"; do
    kind=${plan[$svc]}
    case $svc in
      _compose) row "${M}up -d${N}      docker-compose.yml changed: recreate what it changes" ;;
      _android) row "${Y}apk${N}        the Android app changed: GitHub Actions builds it, then “Android APK”" ;;
      _tui) row "${Y}manage${N}     the server panel changed: GitHub Actions builds ./manage, it comes with a later pull" ;;
      *) row "$(printf '%s%-10s%s %s' "$M" "$kind" "$N" "$svc")" ;;
    esac
  done
  bot
  [ -n "$(git status --porcelain --untracked-files=no)" ] && warn "uncommitted changes in the working tree: git pull may refuse"
  ask "Pull and apply?" || { say "cancelled"; return 0; }
  git pull --ff-only -q || { err "git pull failed"; return 1; }
  ok "now at $(git rev-parse --short HEAD)"
  [ -n "${plan[_compose]:-}" ] && { $DC up -d && $DC restart proxy || return 1; }   # nginx keeps the old addresses of recreated services
  for svc in "${!plan[@]}"; do
    case ${plan[$svc]} in
      restart) $DC restart "$svc" ;;
      rebuild) do_rebuild "$svc" ;;
      recreate) $DC up -d --force-recreate "$svc" ;;
    esac
  done
  sleep 3
  status_box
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
  -h|--help|help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) err "unknown command: $cmd (see tools/manage.sh help)"; exit 1 ;;
esac
