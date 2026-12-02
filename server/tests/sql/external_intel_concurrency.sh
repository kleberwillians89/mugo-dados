#!/usr/bin/env bash
# Concorrência real: 30 sessões simultâneas disputando uma franquia de 10 (8 utilizáveis).
# Uso: external_intel_concurrency.sh "<conninfo>"  (banco já com a fixture external_intel.sql aplicada)
set -euo pipefail
DB="$1"
psql "$DB" -v ON_ERROR_STOP=1 -q -c "set role service_role; delete from public.intel_usage_ledger where provider='apify';
  update public.intel_providers set enabled=true, monthly_limit_units=10, min_interval_ms=0, reported_remaining=null where provider='apify';"
out="$(mktemp -d)"
for i in $(seq 1 30); do
  psql "$DB" -At -c "set role service_role; select public.intel_reserve('apify', null, 1, 'carga', 'social') ->> 'ok'" \
    > "$out/$i" 2>&1 &
done
wait
ok="$(grep -h '^true$' "$out"/* | wc -l | tr -d ' ')"
rows="$(psql "$DB" -At -c "select count(*) from public.intel_usage_ledger where provider='apify' and status='reserved'")"
echo "reservas aprovadas=$ok linhas=$rows"
[ "$ok" = "8" ] && [ "$rows" = "8" ] || { echo "FALHOU: esperado 8"; exit 1; }
echo "external_intel_concurrency: OK"
