FROM python:3.12-slim
# ffmpeg; VA-API drivers for Intel graphics (i965: Haswell..Coffee Lake, iHD: Broadwell and newer)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tini \
        i965-va-driver intel-media-va-driver vainfo \
    && rm -rf /var/lib/apt/lists/*
# GuessIt: title / year / season / episode from file names, for the TMDB search; Jinja2: the page templates
RUN pip install --no-cache-dir guessit==4.5.5 jinja2==3.1.6
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["tini", "--", "sh", "/app/start.sh"]
