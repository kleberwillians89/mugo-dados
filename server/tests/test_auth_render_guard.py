import os
import unittest
from unittest.mock import patch

from server.services import auth


class _Resp:
    status_code = 401

    def json(self):
        return {}


class _Client:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, *args, **kwargs):
        return _Resp()


class UnverifiedJwtGuardTests(unittest.IsolatedAsyncioTestCase):
    """O atalho local de JWT sem assinatura nunca vale no Render, mesmo sem APP_ENV."""

    def setUp(self):
        self.env = patch.dict(os.environ, {
            "SUPABASE_URL": "https://exemplo.supabase.co",
            "SUPABASE_ANON_KEY": "a" * 40,
            "ALLOW_UNVERIFIED_JWT_DEV": "true",
        })
        self.env.start()
        os.environ.pop("APP_ENV", None)
        os.environ.pop("RENDER", None)
        self.addCleanup(self.env.stop)

    async def _user_id(self, token):
        with patch.object(auth.httpx, "AsyncClient", _Client), \
             patch.object(auth, "_decode_jwt_claims_no_verify", return_value={"sub": "u-local"}), \
             patch.object(auth, "_validate_claims_for_local", return_value="u-local"):
            return await auth.get_user_id_from_bearer(f"Bearer {token}")

    async def test_local_fallback_still_works_off_render(self):
        self.assertEqual(await self._user_id("token-local-1"), "u-local")

    async def test_local_fallback_refused_on_render_without_app_env(self):
        os.environ["RENDER"] = "true"
        self.assertIsNone(await self._user_id("token-render-1"))


if __name__ == "__main__":
    unittest.main()
