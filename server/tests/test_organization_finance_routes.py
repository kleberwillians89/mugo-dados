"""Regression: legacy financial routes cannot read or persist data, even if old flags remain."""
import os
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from routes import organizations as routes

ORG="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
URL="/api/organizations/"+ORG+"/finance?month=2026-12-01"

class RetiredFinanceRoutes(unittest.TestCase):
    def test_old_tabs_cannot_read_or_write_even_with_enabled_flags(self):
        app=FastAPI()
        app.include_router(routes.router)
        client=TestClient(app)
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
            for response in (client.get(URL),client.patch(URL,json={"snapshot":{"salary":12345}})):
                self.assertEqual(response.status_code,410)
                self.assertEqual(response.headers["Cache-Control"],"no-store")
                self.assertNotIn("12345",response.text)
            rpc.assert_not_awaited()
