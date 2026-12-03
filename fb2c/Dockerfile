# FB2 -> EPUB converter: fb2converter (https://github.com/rupor-github/fb2converter, GPL-3.0)
# is downloaded at build time; watch.sh / build_all.py are mounted from ./fb2c.
FROM python:3.12-alpine
ARG FB2C_VERSION=v1.78.5
RUN wget -q -O /tmp/fb2c.zip \
      "https://github.com/rupor-github/fb2converter/releases/download/${FB2C_VERSION}/fb2c-linux-amd64.zip" \
 && unzip -q /tmp/fb2c.zip fb2c -d /usr/local/bin && chmod +x /usr/local/bin/fb2c && rm /tmp/fb2c.zip
