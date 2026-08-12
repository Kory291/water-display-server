FROM python:3.13-slim-bookworm

COPY . .
RUN pip install --no-cache-dir uv \
    && uv sync

ENV WDS_DATABASE_URL="sqlite:////data/water_display.db"

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /data \
    && chown app:app /data

WORKDIR /app

COPY --chown=app:app app ./app

USER app

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["uv", "run", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/sensors', timeout=4)"]

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
