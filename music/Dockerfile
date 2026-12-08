FROM python:3.12-slim
# ffmpeg: covers resized, FLAC / ALAC / WMA… turned into mp3 for browsers that cannot play them
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tini && rm -rf /var/lib/apt/lists/*
# Jinja2: the page templates; mutagen: tags and embedded covers of the audio files
RUN pip install --no-cache-dir jinja2==3.1.6 mutagen==1.47.0
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["tini", "--", "sh", "/app/start.sh"]
