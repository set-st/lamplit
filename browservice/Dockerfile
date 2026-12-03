# Browservice (https://github.com/ttalvitie/browservice): a server-side Chromium that
# serves pages to old browsers as images. The AppImage is extracted at build time.
FROM debian:bookworm-slim AS fetch
ARG BROWSERVICE_VERSION=v0.9.12.2
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /tmp
RUN curl -fsSL -o bs.AppImage \
      "https://github.com/ttalvitie/browservice/releases/download/${BROWSERVICE_VERSION}/browservice-${BROWSERVICE_VERSION}-x86_64.AppImage" \
 && chmod +x bs.AppImage && ./bs.AppImage --appimage-extract >/dev/null && rm bs.AppImage

FROM debian:bookworm-slim
# Minimal runtime libs CEF/Xvfb may expect from the host
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
      libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 \
      libpango-1.0-0 libcairo2 libasound2 libxshmfence1 fonts-dejavu-core tini \
    && rm -rf /var/lib/apt/lists/*
COPY --from=fetch /tmp/squashfs-root /opt/bsapp
RUN chown root:root /opt/bsapp/opt/browservice/chrome-sandbox \
 && chmod 4755 /opt/bsapp/opt/browservice/chrome-sandbox \
 && useradd -m -u 1000 bs && mkdir -p /data && chown bs:bs /data
USER bs
ENV HOME=/home/bs
# stale profile locks after a container recreate make Chromium refuse to start
ENTRYPOINT ["/usr/bin/tini", "--", "/bin/sh", "-c", "rm -f /data/cef/Singleton* && exec /opt/bsapp/AppRun \"$@\"", "browservice"]
