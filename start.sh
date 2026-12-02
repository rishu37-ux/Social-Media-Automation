#!/usr/bin/env sh
# Start Social Studio: creates .env with fresh secrets on the first run, then builds and starts everything.
set -e
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is needed: https://docs.docker.com/get-docker/" >&2
  exit 1
fi

if [ ! -f .env ]; then
  cp .env.example .env
  key=$(openssl rand -base64 32 2>/dev/null || python3 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")
  sed -i.bak "s|^TOKEN_ENCRYPTION_KEY=.*|TOKEN_ENCRYPTION_KEY=$key|" .env && rm -f .env.bak
  echo "Created .env with a new encryption key. Back it up: without it, saved keys can't be read."
fi

docker compose up -d --build
web=$(grep '^FRONTEND_URL=' .env | cut -d= -f2-)
echo
echo "Social Studio is starting. Open ${web:-http://localhost:3000} in a minute."
echo "The first account you create there becomes the admin."
