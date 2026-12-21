FROM python:3.12-slim-bookworm AS dependencies
WORKDIR /srv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_HTTP_TIMEOUT=150
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    pip install --no-cache-dir uv==0.12.3 && uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim-bookworm
WORKDIR /srv
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STORAGE_ROOT=/data/storage CHROMA_ROOT=/data/chroma MEDIA_ROOT=/opt/media \
    PDF_FONT=/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc HF_HUB_OFFLINE=1
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    apt-get update && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 libgomp1 fonts-wqy-zenhei && \
    rm -rf /var/lib/apt/lists/* && useradd -m -u 10001 app && \
    mkdir -p /data/storage/temporary /data/chroma /opt/media/whisper-tiny && chown -R app:app /data
COPY --from=dependencies /srv/.venv ./.venv
COPY alembic.ini models.example.toml ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
USER app
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
