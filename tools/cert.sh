#!/bin/sh
# https for the server with a Let's Encrypt certificate, checked through Cloudflare DNS (the server needs no
# opening to the internet). The easy way: ./manage → h (or tools/manage.sh https …), which also writes the token
# and creates the DNS record. By hand, once:
#   1. certs/cloudflare.ini:  dns_cloudflare_api_token = <a Cloudflare token with Zone → DNS → Edit>   (chmod 600)
#   2. a DNS record NAME → the server's LAN address (A, not proxied)
#   3. tools/cert.sh NAME          (e.g. tools/cert.sh media.example.com)
# Step by step, with the pitfalls: README.md, section "HTTPS (optional)".
# It gets the certificate, writes certs/tls/https.conf for nginx, adds the "https" profile to .env (so the certbot
# service starts with docker compose and renews the certificate) and reloads nginx; nginx reloads itself every 12 hours.
#
#   tools/cert.sh --prepare        only put certs/ in order (folders left by docker as root, a cloudflare.ini folder)
set -e
cd "$(dirname "$0")/.."

# Docker creates missing bind-mount sources as root-owned folders: certs/tls and certs/letsencrypt when proxy starts
# before this script, certs/cloudflare.ini when certbot starts before the file exists. Fixed through docker itself
# (no sudo needed): the folder removed, certs/ and certs/tls given back to the user.
prepare() {
  mkdir -p certs 2>/dev/null || true
  if [ -d certs/cloudflare.ini ] || [ ! -w certs ] || { [ -d certs/tls ] && [ ! -w certs/tls ]; }; then
    echo "putting certs/ in order (left by docker as root)…"
    docker run --rm --entrypoint sh -v "$PWD/certs:/c" certbot/dns-cloudflare -c \
      "rmdir /c/cloudflare.ini 2>/dev/null; mkdir -p /c/tls /c/letsencrypt; chown $(id -u):$(id -g) /c /c/tls"
  fi
  mkdir -p certs/letsencrypt certs/tls
}

# COMPOSE_PROFILES in .env gets "https", so "docker compose up" starts the certbot service from now on
add_profile() {
  [ -f .env ] || touch .env
  if grep -q '^COMPOSE_PROFILES=' .env; then
    cur=$(sed -n 's/^COMPOSE_PROFILES=//p' .env | tail -1 | tr -d '"'"'"' ')
    case ",$cur," in
      *,https,*) ;;
      *) sed -i "s/^COMPOSE_PROFILES=.*/COMPOSE_PROFILES=${cur:+$cur,}https/" .env ;;
    esac
  else
    printf '\n# optional services that start with "docker compose up" (https: the certbot renewal, added by tools/cert.sh)\nCOMPOSE_PROFILES=https\n' >> .env
  fi
}

if [ "$1" = --prepare ]; then prepare; exit 0; fi
NAME="$1"
[ -n "$NAME" ] || { echo "usage: $0 host.name   (or: $0 --prepare)"; exit 1; }
prepare
if [ ! -s certs/cloudflare.ini ]; then
  echo "certs/cloudflare.ini is missing or empty. Easiest: ./manage → h → t, or tools/manage.sh https token."
  echo "By hand, with a Cloudflare API token (Zone → DNS → Edit):"
  echo "  echo 'dns_cloudflare_api_token = <token>' > certs/cloudflare.ini && chmod 600 certs/cloudflare.ini"
  exit 1
fi
docker run --rm -v "$PWD/certs/letsencrypt:/etc/letsencrypt" -v "$PWD/certs/cloudflare.ini:/cloudflare.ini:ro" \
  certbot/dns-cloudflare certonly --non-interactive --agree-tos --register-unsafely-without-email --keep-until-expiring \
  --dns-cloudflare --dns-cloudflare-credentials /cloudflare.ini --dns-cloudflare-propagation-seconds 30 -d "$NAME"
cat > certs/tls/https.conf <<CONF
listen 8443 ssl;
http2 on;
ssl_certificate /etc/letsencrypt/live/$NAME/fullchain.pem;
ssl_certificate_key /etc/letsencrypt/live/$NAME/privkey.pem;
ssl_protocols TLSv1.2 TLSv1.3;
ssl_session_cache shared:tls:5m;
CONF
add_profile
docker compose up -d proxy
# recreated so that it mounts the current certs/cloudflare.ini
docker compose --profile https up -d --force-recreate certbot
docker compose exec -T proxy nginx -s reload
echo "https://$NAME/ is ready"
