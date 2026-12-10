#!/usr/bin/env bash
# Disposable homologation stack: PostgreSQL 17 + GoTrue + PostgREST + local
# gateway + FastAPI backend. Synthetic accounts only. Never point at production.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../../../.." && pwd)"
PY="${PYTHON:-python3}"; NET=mugo-homolog; STATE="${HOMOLOG_STATE:-/tmp/mugo-homolog}"
SECRET="${HOMOLOG_JWT_SECRET:-homolog-only-secret-0123456789abcdef0123}"
mkdir -p "$STATE"
down() {
  for c in mh-pg mh-auth mh-rest; do docker rm -f "$c" >/dev/null 2>&1 || true; done
  docker network rm "$NET" >/dev/null 2>&1 || true
  for p in gateway backend; do [ -f "$STATE/$p.pid" ] && kill "$(cat "$STATE/$p.pid")" 2>/dev/null || true; rm -f "$STATE/$p.pid"; done
  pkill -f "uvicorn gateway:app --app-dir $HERE --port 58000" 2>/dev/null || true
  pkill -f "uvicorn app:app --port 58080" 2>/dev/null || true
  sleep 1
}
wait_http() { for _ in $(seq 1 60); do curl -s -o /dev/null "$1" && return 0; sleep 1; done; echo "timeout $1" >&2; return 1; }
up() {
  down
  docker network create "$NET" >/dev/null
  docker run -d --name mh-pg --network "$NET" -e POSTGRES_PASSWORD=homolog -p 56432:5432 postgres:17 >/dev/null
  for _ in $(seq 1 60); do PGPASSWORD=homolog psql -h localhost -p 56432 -U postgres -c 'select 1' >/dev/null 2>&1 && break; sleep 1; done; sleep 2
  PGPASSWORD=homolog psql -h localhost -p 56432 -U postgres -X -q -v ON_ERROR_STOP=1 -f "$HERE/base.sql"
  docker run -d --name mh-auth --network "$NET" -p 59999:9999 \
    -e GOTRUE_API_HOST=0.0.0.0 -e PORT=9999 -e API_EXTERNAL_URL=http://localhost:58000/auth/v1 \
    -e GOTRUE_DB_DRIVER=postgres -e "DATABASE_URL=postgres://supabase_auth_admin:homolog-auth@mh-pg:5432/postgres?search_path=auth" \
    -e GOTRUE_SITE_URL=http://localhost:5173 -e GOTRUE_JWT_SECRET="$SECRET" -e GOTRUE_JWT_EXP=3600 \
    -e GOTRUE_JWT_AUD=authenticated -e GOTRUE_JWT_DEFAULT_GROUP_NAME=authenticated -e GOTRUE_JWT_ADMIN_ROLES=service_role \
    -e GOTRUE_DISABLE_SIGNUP=true -e GOTRUE_EXTERNAL_EMAIL_ENABLED=true -e GOTRUE_MAILER_AUTOCONFIRM=true \
    -e GOTRUE_RATE_LIMIT_TOKEN_REFRESH=1000 -e GOTRUE_RATE_LIMIT_VERIFY=1000 \
    supabase/gotrue:v2.177.0 >/dev/null
  wait_http http://localhost:59999/health
  PGPASSWORD=homolog psql -h localhost -p 56432 -U postgres -d postgres -X -q -v ON_ERROR_STOP=1 -f "$HERE/schema.sql" > "$STATE/schema.log"
  docker run -d --name mh-rest --network "$NET" -p 53000:3000 \
    -e "PGRST_DB_URI=postgres://authenticator:homolog-authenticator@mh-pg:5432/postgres" \
    -e PGRST_DB_SCHEMAS=public -e PGRST_DB_ANON_ROLE=anon -e PGRST_JWT_SECRET="$SECRET" \
    postgrest/postgrest:v12.2.12 >/dev/null
  wait_http http://localhost:53000/
  HOMOLOG_AUTH_URL=http://localhost:59999 HOMOLOG_REST_URL=http://localhost:53000 \
    "$PY" -m uvicorn gateway:app --app-dir "$HERE" --port 58000 --log-level warning > "$STATE/gateway.log" 2>&1 &
  echo $! > "$STATE/gateway.pid"
  wait_http http://localhost:58000/
  eval "$("$PY" "$HERE/keys.py" "$SECRET")"
  (cd "$ROOT/server" && env -i PATH="$PATH" HOME="$HOME" APP_ENV=homolog SUPABASE_URL=http://localhost:58000 \
     SUPABASE_ANON_KEY="$ANON_KEY" SUPABASE_SERVICE_ROLE_KEY="$SERVICE_KEY" \
     ORGANIZATION_ADMIN_PILOT_IDS="${ORGANIZATION_ADMIN_PILOT_IDS:-}" \
     ORGANIZATION_OPERATIONAL_PILOT_IDS="${ORGANIZATION_OPERATIONAL_PILOT_IDS:-}" \
     ORGANIZATION_FIRST_ACCESS_WAIVER_IDS="${ORGANIZATION_FIRST_ACCESS_WAIVER_IDS:-}" \
     COMMERCIAL_ENFORCEMENT_TENANTS="${COMMERCIAL_ENFORCEMENT_TENANTS:-}" \
     "$PY" -m uvicorn app:app --port 58080 --log-level warning > "$STATE/backend.log" 2>&1 &
   echo $! > "$STATE/backend.pid")
  wait_http http://localhost:58080/docs
  echo "stack up"
}
case "${1:-up}" in up) up ;; down) down ;; *) echo "usage: $0 up|down" >&2; exit 2 ;; esac
