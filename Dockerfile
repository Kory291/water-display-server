FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    WDS_DATABASE_URL="sqlite:////data/water_display.db"

WORKDIR /app

# Nur was zur Installation gebraucht wird - haelt den Build-Cache stabil.
COPY pyproject.toml uv.lock README.md ./
COPY app ./app

RUN pip install --no-cache-dir uv \
    && uv sync --frozen --no-dev \
    && pip uninstall -y uv

RUN useradd --create-home app \
    && mkdir -p /data \
    && chown app:app /data

USER app

VOLUME ["/data"]
EXPOSE 8000

# Kein "uv run" zur Laufzeit: das wuerde als Benutzer app erneut in /opt/venv
# schreiben wollen und mit "permission denied" abbrechen.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/login', timeout=4)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
