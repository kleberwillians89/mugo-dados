"""Reproducible offline inventory of registered OpenAPI operations.
Run with PYTHONPATH=server python server/tests/check_commercial_route_inventory.py.
This is an audit, not an authorization list. Does not make network requests.
"""
from __future__ import annotations
import json
from collections import Counter
from app import app
from services.commercial_access import REVIEWED_ROUTES, route_requirement

METHODS = {"get","post","put","patch","delete","head","options","trace"}

def inventory():
    reviewed={(method,path): (modules,codes) for (method,path,_,_), (modules,codes) in REVIEWED_ROUTES.items()}
    rows=[]
    for path, operations in sorted(app.openapi()["paths"].items()):
        for method, operation in sorted(operations.items()):
            if method not in METHODS:
                continue
            key=(method.upper(),path)
            candidate=route_requirement(*key)
            rows.append({"method":key[0],"path":path,"operation":operation.get("operationId"),
                         "candidate_modules":candidate,"reviewed":key in reviewed,
                         "status":"reviewed_canonical_read" if key in reviewed else "pending_review"})
    actual={(row["method"],row["path"]) for row in rows}
    assert set(reviewed).issubset(actual), "Reviewed route no longer registered"
    return rows

if __name__=="__main__":
    rows=inventory()
    print(json.dumps({"summary":dict(Counter(row["status"] for row in rows)),
                      "operations":rows},ensure_ascii=False,indent=2))
