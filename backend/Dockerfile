FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/pyproject.toml .
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
RUN pip install --no-cache-dir .
COPY assets /srv/assets
ENV MUSIC_CATALOG=/srv/assets/music/catalog.json
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
