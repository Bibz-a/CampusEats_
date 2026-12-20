FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_TIMEZONE=Asia/Karachi \
    LOG_DIR=/app/logs \
    PORT=5000

WORKDIR /app

COPY backend/requirements.txt backend/
RUN pip install -r backend/requirements.txt

COPY backend backend
COPY frontend frontend
COPY docker docker
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/logs /app/instance/uploads \
    && chown -R appuser:appuser /app/logs /app/instance \
    && chmod +x docker/entrypoint.sh

# The Python app runs from backend/; pages and static files are read from ../frontend.
WORKDIR /app/backend

USER appuser
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"5000\")}/signin', timeout=4)"

ENTRYPOINT ["/app/docker/entrypoint.sh"]
