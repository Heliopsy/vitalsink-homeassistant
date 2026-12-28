#!/usr/bin/env bash
# Starts Home Assistant, vitalsink and PostgreSQL in one pod, so that localhost works between
# them, and removes everything at the end. KEEP=1 leaves it running for a look in the browser,
# "e2e/run.sh down" removes it then.
set -euo pipefail
cd "$(dirname "$0")/.."

HA=${HA_IMAGE:-ghcr.io/home-assistant/home-assistant:2026.12.4}
VITALSINK=${VITALSINK_IMAGE:-ghcr.io/heliopsy/vitalsink:0.6.0}
POSTGRES=docker.io/library/postgres:19.0
POD=vitalsink-ha-e2e
work=${E2E_DIR:-$HOME/.cache/$POD}

down() {
    podman pod rm -f -t 5 "$POD" >/dev/null 2>&1 || true
    podman volume rm "$POD-db" >/dev/null 2>&1 || true
    rm -rf "$work"
}
[ "${1:-}" = down ] && { down; exit; }

down
trap '[ "${KEEP:-}" ] || down' EXIT
umask 077
mkdir -p "$work/ha"
cp e2e/configuration.yaml "$work/ha/"
password=$(openssl rand -hex 16)
url() { echo "postgres://vitalsink_$1:$password@localhost:5432/vitalsink?sslmode=disable"; }
cat >"$work/roles.sql" <<SQL
CREATE ROLE vitalsink_app LOGIN PASSWORD '$password';
CREATE ROLE vitalsink_admin LOGIN PASSWORD '$password';
SQL
chmod 644 "$work/roles.sql"
chmod 755 "$work"

podman pod create --name "$POD" -p 127.0.0.1:18123:8123 -p 127.0.0.1:18080:8080 >/dev/null
podman run -d --pod "$POD" --name "$POD-postgres" -v "$POD-db:/var/lib/postgresql" \
    -v "$work/roles.sql:/docker-entrypoint-initdb.d/roles.sql:ro" \
    -e POSTGRES_USER=vitalsink_owner -e POSTGRES_DB=vitalsink -e POSTGRES_PASSWORD="$password" \
    "$POSTGRES" >/dev/null
until podman exec "$POD-postgres" pg_isready -q -h 127.0.0.1 -U vitalsink_owner; do sleep 1; done
podman run --rm --pod "$POD" -e VITALSINK_MIGRATE_URL="$(url owner)" "$VITALSINK" migrate
podman run -d --pod "$POD" --name "$POD-vitalsink" -e VITALSINK_LISTEN=0.0.0.0:8080 \
    -e VITALSINK_DATABASE_URL="$(url app)" -e VITALSINK_ADAPTERS=generic "$VITALSINK" serve >/dev/null
admin() {
    podman run --rm --pod "$POD" --log-driver none -e VITALSINK_ADMIN_URL="$(url admin)" \
        "$VITALSINK" "$@"
}
admin tenant add --time-zone Europe/Berlin anna >/dev/null
printf '%s\n' "$(url admin)" >"$work/admin_url"
podman run -d --pod "$POD" --name "$POD-homeassistant" -v "$work/ha:/config" \
    -v "$PWD/custom_components/vitalsink:/config/custom_components/vitalsink:ro" \
    -v "$PWD/e2e/king_smith:/config/custom_components/king_smith:ro" \
    -e PYTHONDONTWRITEBYTECODE=1 "$HA" >/dev/null

POD="$POD" VITALSINK_IMAGE="$VITALSINK" E2E_DIR="$work" uv run python e2e/drive.py
