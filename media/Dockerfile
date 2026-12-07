FROM python:3.12-slim
# ffmpeg; VA-API drivers for Intel graphics (i965: Haswell..Coffee Lake, iHD: Broadwell and newer)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tini \
        i965-va-driver intel-media-va-driver vainfo \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["tini", "--", "sh", "/app/start.sh"]
