#!/bin/sh
# https for the server with a Let's Encrypt certificate, checked through Cloudflare DNS (the server needs no
# opening to the internet). Once:
#   1. certs/cloudflare.ini:  dns_cloudflare_api_token = <a Cloudflare token with Zone → DNS → Edit>   (chmod 600)
#   2. a DNS record NAME → the server's LAN address (A, not proxied)
#   3. tools/cert.sh NAME          (e.g. tools/cert.sh media.example.com)
# It gets the certificate, writes certs/tls/https.conf for nginx and reloads it. The certbot service of
# docker-compose renews it, nginx reloads itself every 12 hours.
set -e
cd "$(dirname "$0")/.."
NAME="$1"
[ -n "$NAME" ] || { echo "usage: $0 host.name"; exit 1; }
[ -f certs/cloudflare.ini ] || { echo "certs/cloudflare.ini is missing"; exit 1; }
mkdir -p certs/letsencrypt certs/tls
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
docker compose up -d proxy certbot
docker compose exec proxy nginx -s reload
echo "https://$NAME/ is ready"
