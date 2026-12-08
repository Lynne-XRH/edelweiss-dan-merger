FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EDELWEISS_WORK_DIR=/tmp/edelweiss_dan_sessions \
    EDELWEISS_MAX_UPLOAD_MB=250 \
    EDELWEISS_SESSION_TTL_SEC=7200

# Install native FFmpeg (libmp3lame + libvorbis) for 0ms sample-exact PCM processing
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml LICENSE README.md ./
COPY src ./src

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir . && \
    useradd -m -u 10001 edelweiss && \
    mkdir -p /tmp/edelweiss_dan_sessions && \
    chown -R edelweiss:edelweiss /app /tmp/edelweiss_dan_sessions

USER edelweiss

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8765/api/health || exit 1

CMD ["uvicorn", "edelweiss_dan.web.app:app", "--host", "0.0.0.0", "--port", "8765"]
