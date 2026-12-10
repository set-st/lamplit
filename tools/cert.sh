#!/bin/sh
# https for the server with a Let's Encrypt certificate, checked through Cloudflare DNS (the server needs no
# opening to the internet). Once:
#   1. certs/cloudflare.ini:  dns_cloudflare_api_token = <a Cloudflare token with Zone → DNS → Edit>   (chmod 600)
#   2. a DNS record NAME → the server's LAN address (A, not proxied)
#   3. tools/cert.sh NAME          (e.g. tools/cert.sh media.example.com)
# Step by step, with the pitfalls: README.md, section "HTTPS (optional)".
# It gets the certificate, writes certs/tls/https.conf for nginx and reloads it. The certbot service of
# docker-compose renews it, nginx reloads itself every 12 hours.
set -e
cd "$(dirname "$0")/.."
NAME="$1"
[ -n "$NAME" ] || { echo "usage: $0 host.name"; exit 1; }
if [ -d certs/cloudflare.ini ]; then
  # docker compose created it as an empty folder (the certbot service mounts this path) before the file existed
  echo "certs/cloudflare.ini is a folder (made by docker compose before the file existed). Remove it and create the file:"
  echo "  sudo rmdir certs/cloudflare.ini"
  echo "  echo 'dns_cloudflare_api_token = <token>' > certs/cloudflare.ini && chmod 600 certs/cloudflare.ini"
  exit 1
fi
if [ ! -s certs/cloudflare.ini ]; then
  echo "certs/cloudflare.ini is missing or empty. Create it with a Cloudflare API token (Zone → DNS → Edit):"
  echo "  echo 'dns_cloudflare_api_token = <token>' > certs/cloudflare.ini && chmod 600 certs/cloudflare.ini"
  exit 1
fi
mkdir -p certs/letsencrypt certs/tls
if [ ! -w certs/tls ]; then
  # docker compose created it as root before the first run of this script
  echo "certs/tls is not writable (created by docker as root). Fix it with:"
  echo "  sudo chown -R \"\$(id -u):\$(id -g)\" certs/tls"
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
docker compose up -d proxy
# recreated so that it mounts the current certs/cloudflare.ini (an earlier start may have mounted a folder in its place)
docker compose up -d --force-recreate certbot
docker compose exec proxy nginx -s reload
echo "https://$NAME/ is ready"
