"""Read-only synthetic scenario, exclusively for the reserved demo portfolio.

Called only AFTER the standard executive RPC authorizes the actual actor and
returns the exact active portfolio. Never accesses finance storage or grants
finance privileges, and never creates users, links, credentials or integrations.
"""
from datetime import date
from uuid import UUID

from .organization_finance import Allocation, ClientCost, DirectCostItem, MonthlyFinance, WorkerCost, calculate_month
from .rede_shopping_demo import CLIENT_IDS

ORGANIZATION_ID = "9e5a0000-0000-4000-8000-000000000001"
SHOP1, SHOP2 = sorted(CLIENT_IDS)


def scenario(result: dict, month: date) -> dict:
    if result.get("organization_id") != ORGANIZATION_ID or result.get("month") != month.strftime("%Y-%m"):
        return result
    rows = result.get("clients")
    if not isinstance(rows, list) or len(rows) != 2 or any(
        not isinstance(r, dict) or r.get("status") != "active" for r in rows
    ) or {r.get("client_id") for r in rows} != CLIENT_IDS:
        return result

    # Deterministic fictitious scenario per competency. December keeps the approved baseline. No real users.
    phase = (12 - month.month) % 6
    media1, media2 = 5000000 - phase * 180000, 4000000 - phase * 90000
    names = ("Mariana", "Rafael", "Camila", "Lucas", "Beatriz", "Pedro", "Isabela", "Gabriel")
    departments = ("Atendimento", "Planejamento", "Criação", "Digital", "Mídia", "Criação", "Digital", "Produção")
    workers = [
        WorkerCost(user_id=UUID(int=i), kind="employee", department=departments[i-1], total_cost_cents=400000-phase*5000,
                   allocations=[Allocation(client_id=SHOP1, basis_points=5000),
                                Allocation(client_id=SHOP2, basis_points=5000)])
        for i in range(1, 6)
    ]
    workers += [
        WorkerCost(user_id=UUID(int=i), kind="employee", department=departments[i-1], total_cost_cents=cost-phase*3000,
                   allocations=[Allocation(client_id=SHOP2, basis_points=10000)])
        for i, cost in enumerate((300000, 300000, 400000), 6)
    ]
    snapshot = MonthlyFinance(month=month, management_model="network", roster_reviewed=True, workers=workers, companies=[
        ClientCost(client_id=SHOP1, kind="internal", other_direct_cost_cents=0, other_direct_cost_items=[], planned_work_count=50, media_spend_cents=media1),
        ClientCost(client_id=SHOP2, kind="internal", other_direct_cost_cents=100000, other_direct_cost_items=[
            DirectCostItem(category="Produção", description="Produção terceirizada", amount_cents=60000),
            DirectCostItem(category="Licenças", description="Banco de imagens", amount_cents=15000),
            DirectCostItem(category="Serviços", description="Serviços externos", amount_cents=25000),
        ], planned_work_count=45, media_spend_cents=media2),
    ])
    calculated = calculate_month(snapshot, company_ids=set(CLIENT_IDS), worker_ids={w.user_id for w in workers})
    # The names and identities are synthetic, never from auth.users.
    for row in calculated["companies"]:
        for person in row["team"]:
            person["name"] = names[UUID(person["user_id"]).int-1]
    facts = {SHOP1: (45-phase, 4+phase, media1), SHOP2: (70-2*phase, 21-phase, media2)}
    return {**result, "demo_finance": calculated, "clients": [
        {**r, "metrics": {"registered_deliveries": facts[r["client_id"]][0],
                         "unclassified_completed_tasks": 0,
                         "registered_client_requests": facts[r["client_id"]][1],
                         "media_spend_cents": facts[r["client_id"]][2],
                         "coverage": "demo"}}
        for r in rows
    ]}
