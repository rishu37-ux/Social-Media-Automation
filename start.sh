#!/usr/bin/env sh
# Start (or update) Social Studio.
#   ./start.sh                      on your computer  -> http://localhost:3000
#   ./start.sh studio.example.com   on a server       -> https://studio.example.com (automatic HTTPS)
# The first run creates .env with a fresh encryption key; later runs keep it.
set -e
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is needed: https://docs.docker.com/engine/install/" >&2
  exit 1
fi

if [ ! -f .env ]; then
  cp .env.example .env
  key=$(openssl rand -base64 32 2>/dev/null || python3 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")
  sed -i.bak "s|^TOKEN_ENCRYPTION_KEY=.*|TOKEN_ENCRYPTION_KEY=$key|" .env && rm -f .env.bak
  echo "Created .env with a new encryption key. Keep a copy somewhere safe: without it, saved keys can't be read."
fi

set_env() {  # set_env NAME VALUE: replace or add a line in .env
  if grep -q "^$1=" .env; then sed -i.bak "s|^$1=.*|$1=$2|" .env && rm -f .env.bak; else echo "$1=$2" >> .env; fi
}

if [ -n "$1" ]; then
  domain=$(echo "$1" | sed -e 's|^https\?://||' -e 's|/.*$||')
  set_env DOMAIN "$domain"
  set_env PUBLIC_BASE_URL "https://$domain"
  set_env FRONTEND_URL "https://$domain"
  set_env COMPOSE_PROFILES public
  echo "Using https://$domain (make sure its DNS A record points to this server, and ports 80 and 443 are open)."
fi

docker compose up -d --build --remove-orphans
url=$(grep '^FRONTEND_URL=' .env | cut -d= -f2-)
echo
echo "Social Studio is starting. In a minute, open ${url:-http://localhost:3000}"
echo "The first account you create there becomes the admin. Then follow 'Get started'."
