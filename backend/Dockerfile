FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/pyproject.toml .
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
RUN pip install --no-cache-dir .
# Free offline Piper voices (Hindi + English). Override with --build-arg PIPER_VOICES="" to skip.
ARG PIPER_VOICES="hi/hi_IN/pratham/medium/hi_IN-pratham-medium en/en_US/lessac/medium/en_US-lessac-medium"
RUN mkdir -p /models/piper && for v in $PIPER_VOICES; do for ext in onnx onnx.json; do \
      python -c "import sys,urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" \
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/$v.$ext" "/models/piper/$(basename $v).$ext" \
      || echo "Piper voice $v not downloaded"; done; done
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
