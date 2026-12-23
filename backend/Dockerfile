FROM python:3.12-slim AS dependencies

ENV VIRTUAL_ENV=/opt/venv
RUN python -m venv "$VIRTUAL_ENV"
ENV PATH="$VIRTUAL_ENV/bin:$PATH" \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY requirements.txt ./requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt

FROM python:3.12-slim AS runtime
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENVIRONMENT=production \
    IMAGE_STORAGE_PATH=/app/backend/static/food-images \
    EMBEDDING_CACHE_PATH=/app/backend/data/huggingface-cache
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 twiggy \
    && useradd --system --uid 10001 --gid twiggy --home-dir /app --shell /usr/sbin/nologin twiggy \
    && mkdir -p /app/backend/static/food-images /app/backend/data/huggingface-cache \
    && chown -R twiggy:twiggy /app/backend
COPY --from=dependencies /opt/venv /opt/venv
COPY --chown=twiggy:twiggy backend/app ./backend/app
COPY --chown=twiggy:twiggy backend/agent ./backend/agent
COPY --chown=twiggy:twiggy backend/alembic ./backend/alembic
COPY --chown=twiggy:twiggy backend/alembic.ini ./backend/alembic.ini
COPY --chown=twiggy:twiggy backend/__init__.py ./backend/__init__.py
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3)"]
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
