"""Optional demo-only scenario advice; no tenant context, history or actions."""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .rede_shopping_executive import SHOP1, SHOP2

MAX = 10**12
Kind = Literal["hire", "dismiss", "teamIncrease", "teamDecrease", "transfer",
               "expenseIncrease", "expenseDecrease", "mediaIncrease", "mediaDecrease", "extra"]
UnitId = Literal["demo-rede-shopping-1", "demo-rede-shopping-2"]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Kind
    company: UnitId
    target: UnitId | None = None
    amount: int = Field(gt=0, le=MAX)


class AdviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    consent: bool
    months: int = Field(ge=1, le=12)
    a: list[Action] = Field(max_length=50)
    b: list[Action] | None = Field(default=None, max_length=50)

    @field_validator("consent")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("consent required")
        return value


class Advice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    leitura: str = Field(min_length=1, max_length=1500)
    riscos: str = Field(min_length=1, max_length=1500)
    premissas: str = Field(min_length=1, max_length=1500)
    proximos_passos: str = Field(min_length=1, max_length=1500)


def prepare(finance: dict, request: AdviceRequest) -> dict:
    # All baseline numbers originate in the authorized synthetic generator.
    rows = finance["companies"]
    base = {r["client_id"]: {"team": r["team_cost_cents"], "other": r["other_direct_cost_cents"],
                            "media": r["media_spend_cents"], "extra": 0} for r in rows}
    if set(base) != {SHOP1, SHOP2} or len(rows) != 2:
        raise ValueError("scope")
    if any(type(v) is not int or not 0 <= v <= MAX for row in base.values() for v in row.values()):
        raise ValueError("baseline")
    labels = {SHOP1: "Unidade 1", SHOP2: "Unidade 2"}

    def adjust(row, key, amount):
        n = row[key] + amount
        if not 0 <= n <= MAX:
            raise ValueError("balance")
        row[key] = n

    def totals(units):
        def calc(row):
            return {**row, "period_direct": (row["team"] + row["other"])*request.months + row["extra"],
                    "period_media": row["media"]*request.months}
        portfolio = {k: sum(v[k] for v in units.values()) for k in ("team", "other", "media", "extra")}
        return {"portfolio": calc(portfolio), "units": {labels[k]: calc(v) for k,v in units.items()}}

    def project(actions):
        units = {k: dict(v) for k,v in base.items()}
        premises = []
        for action in actions:
            row = units[action.company]
            kind, n = action.kind, action.amount
            if kind == "transfer":
                if action.target is None or action.target == action.company:
                    raise ValueError("target")
                adjust(row, "team", -n)
                adjust(units[action.target], "team", n)
            else:
                key, sign = {
                    "hire": ("team",1), "dismiss": ("team",-1),
                    "teamIncrease": ("team",1), "teamDecrease": ("team",-1),
                    "expenseIncrease": ("other",1), "expenseDecrease": ("other",-1),
                    "mediaIncrease": ("media",1), "mediaDecrease": ("media",-1), "extra": ("extra",1)
                }[kind]
                adjust(row, key, sign*n)
            premises.append({"kind": kind, "unit": labels[action.company], "amount": n,
                             **({"target": labels[action.target]} if kind == "transfer" else {})})
        return {"premises": premises, **totals(units)}

    return {"fictional": True, "currency": "BRL", "amounts": "integer cents", "months": request.months,
            "reference": totals(base), "A": project(request.a),
            "B": project(request.b) if request.b is not None else None}


async def advise(payload: dict) -> Advice:
    from .studio_engines import throttle
    from .studio_llm import llm_json, obj, STR
    # Fixed, reserved demo billing scope. Never derive credentials from a
    # browser header or another portfolio. No brand context, web or actions.
    throttle(SHOP1)
    data = await llm_json(client_id=SHOP1, schema_name="organization_scenario_advice",
        instructions=("Você é a Mugô IA, conselheira gerencial. Responda em português brasileiro, de forma objetiva, "
                      "somente sobre os dados fictícios fornecidos. Valores são centavos de real; converta corretamente. "
                      "Não invente métricas, receita, produtividade, horas, capacidade ou previsões. "
                      "Diferencie fatos calculados de riscos hipotéticos e informações a confirmar. "
                      "Menor custo não demonstra melhor desempenho. Não recomende demitir pessoas nem executar ações; "
                      "sugira verificações e alternativas para decisão humana. Sem dados externos, nomes ou marcas reais."),
        prompt=json.dumps(payload, ensure_ascii=False, separators=(",",":")),
        schema=obj({k:STR for k in Advice.model_fields}), guidance=False, leak_check=False,
        max_output_tokens=1800, timeout=45, temperature=0.2)
    return Advice.model_validate(data)
