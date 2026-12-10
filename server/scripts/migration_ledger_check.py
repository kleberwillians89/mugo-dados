"""Gera a consulta (só leitura) que confere, no banco, se o que cada migration cria existe de verdade.

O registro do Supabase (supabase_migrations.schema_migrations) não é confiável aqui: várias migrations foram
aplicadas à mão sem registro (ver docs/KANBAN_MIGRATION_DRIFT.md). Por isso a conferência é pelo efeito:
tabelas, colunas e funções que cada arquivo cria.

Uso: python server/scripts/migration_ledger_check.py > conferir.sql
Cole no Supabase → SQL Editor e rode. Volta uma linha por objeto que falta, com a migration que o cria.
Resultado vazio = tudo o que o repositório cria existe no banco. Não altera nada.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
_TABLE = re.compile(r"create table if not exists (?:public\.)?([a-z0-9_]+)", re.I)
_COLUMN = re.compile(r"alter table (?:if exists )?(?:only )?(?:public\.)?([a-z0-9_]+)\s+add column if not exists ([a-z0-9_]+)", re.I)
_FUNC = re.compile(r"create (?:or replace )?function (?:public\.)?([a-z0-9_]+)\s*\(", re.I)


def objects() -> list[tuple[str, str, str, str]]:
    """(migration, tipo, tabela/função, coluna) — só o último arquivo que cria cada objeto conta."""
    seen: dict[tuple[str, str, str], str] = {}
    for path in sorted(MIGRATIONS.glob("*.sql")):
        text = re.sub(r"--[^\n]*", "", path.read_text(errors="ignore"))
        if re.search(r"\bdrop table\b", text, re.I):
            for name in re.findall(r"drop table if exists (?:public\.)?([a-z0-9_]+)", text, re.I):
                seen = {k: v for k, v in seen.items() if not (k[0] == "table" and k[1] == name.lower())}
        for name in _TABLE.findall(text):
            seen[("table", name.lower(), "")] = path.stem
        for table, column in _COLUMN.findall(text):
            seen[("column", table.lower(), column.lower())] = path.stem
        for name in _FUNC.findall(text):
            if name.lower().startswith("pg_temp"):
                continue
            seen[("function", name.lower(), "")] = path.stem
    return sorted((m, kind, a, b) for (kind, a, b), m in seen.items())


def query(items: list[tuple[str, str, str, str]]) -> str:
    values = ",\n  ".join(f"('{m}', '{k}', '{a}', '{b}')" for m, k, a, b in items)
    return f"""-- O que o repositório cria e NÃO existe no banco ({len(items)} objetos conferidos).
-- Só leitura. Resultado vazio = banco em dia com o repositório.
with esperado(migration, tipo, objeto, coluna) as (values
  {values}
)
select e.migration, e.tipo, e.objeto, nullif(e.coluna, '') as coluna
from esperado e
where case e.tipo
  when 'table' then not exists (select 1 from information_schema.tables t
                                where t.table_schema = 'public' and t.table_name = e.objeto)
  when 'column' then exists (select 1 from information_schema.tables t
                             where t.table_schema = 'public' and t.table_name = e.objeto)
                 and not exists (select 1 from information_schema.columns c
                                 where c.table_schema = 'public' and c.table_name = e.objeto and c.column_name = e.coluna)
  when 'function' then not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                                   where n.nspname = 'public' and p.proname = e.objeto)
end
order by e.migration, e.tipo, e.objeto;
"""


if __name__ == "__main__":
    sys.stdout.write(query(objects()))
