# Test image: the Python packages of every service (reader, music, media, tube) plus pytest.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==8.3.4 jinja2==3.1.6 mutagen==1.47.0 guessit==4.5.5 pillow==11.0.0 nh3==0.2.20 yt-dlp
WORKDIR /src
