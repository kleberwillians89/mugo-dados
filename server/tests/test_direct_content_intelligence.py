"""Explicit local editorial scope; all data and authorization are synthetic."""
import json
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from services import studio_intelligence as si, commercial_access as ca, team_access as ta

CID="fictional-a"
UID="fictional-user"
CONTRACT={"enforced":True,"module_keys":["social_media"]}
ACCESS={"status":"active","role":"viewer","codes":{"social_media.view","social_media.edit"}}
PROFILE={"client_id":CID,"profile":{
    "tone_of_voice":"acolhedor","content_language":"pt-BR","audience":"adultos",
    "pillars":[{"name":"Bem-estar","weight":50,"description":"Dicas práticas","secret":"não incluir"}],
    "keywords_use":["movimento","user@example.test",{"private":"não incluir"}],
    "keywords_avoid":["milagre"],"visual_identity":"tons naturais",
    "internal_secret":"não incluir","custom_dates":[{"label":"não incluir","date":"01-01"}]}}
BUSINESS={"client_id":CID,"segment":"atividade física","product_description":"Aulas individuais",
          "goals":"Atrair novos alunos","strategic_notes":"não incluir","commercial_context":"não incluir",
          "brand_memory":"não incluir","differentiators":{"private":"não incluir"}}

class DirectContentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.contract=AsyncMock(return_value=CONTRACT)
        self.access=AsyncMock(return_value=ACCESS)
        async def read(table,**kwargs):
            self.assertEqual(kwargs["filters"],{"client_id":"eq."+CID})
            return [PROFILE] if table=="studio_brand_profiles" else [BUSINESS]
        self.read=AsyncMock(side_effect=read)
        for target,attribute,mock in [(ca,"contract_for",self.contract),(ta,"_member_access",self.access),(si,"sb_select",self.read)]:
            p=patch.object(target,attribute,mock);p.start();self.addCleanup(p.stop)

    async def test_direct_social_and_writing_same_minimal_sources_no_legacy_cache(self):
        old=dict(si._CACHE)
        self.addCleanup(lambda:(si._CACHE.clear(),si._CACHE.update(old)))
        si._CACHE[f"{CID}:90"]=(0,{"negocio":{"secret":"legado privado"}})
        with patch.object(si,"build_content_intelligence",AsyncMock()) as broad,patch.object(si,"passages_for",AsyncMock()) as docs:
            for purpose in ("social_media.create","redacao.create"):
                result=await si.build_direct_content_intelligence(CID,UID,purpose=purpose)
                self.assertEqual(result["_content_scope"],"direct-content-v1:"+purpose)
                self.assertEqual(result["marca"]["tone_of_voice"],"acolhedor")
                self.assertEqual(result["marca"]["keywords_use"],["movimento"])
                self.assertEqual(result["marca"]["pillars"],[{"name":"Bem-estar","weight":50,"description":"Dicas práticas"}])
                self.assertEqual(result["negocio"],{"segment":"atividade física","product_description":"Aulas individuais","goals":"Atrair novos alunos"})
                payload=json.loads(si.to_prompt(result))
                self.assertEqual(set(payload),{"marca","negocio","lacunas"})
                self.assertNotIn("não incluir",str(result))
                self.assertNotIn("legado privado",str(result))
            broad.assert_not_awaited();docs.assert_not_awaited()
        self.assertEqual(self.read.await_count,4)
        self.assertEqual({a.args[0] for a in self.read.await_args_list},{"studio_brand_profiles","client_business_context"})
        self.assertEqual(self.contract.await_count,4)
        self.contract.assert_awaited_with(CID,fresh=True)
        self.access.assert_awaited_with(CID,UID,fresh=True)
        self.assertEqual(si._CACHE[f"{CID}:90"][1],{"negocio":{"secret":"legado privado"}})

    async def test_no_briefing_or_planning_or_source_modules_required(self):
        result=await si.build_direct_content_intelligence(CID,UID,purpose="redacao.create")
        self.assertIn("marca",result)
        self.assertNotIn("briefings_aprovados",result)
        self.assertNotIn("planos_aprovados",result)
        self.assertNotIn("kpis",result)

    async def test_denied_before_data_queries(self):
        for contract,access,purpose in [
            (None,ACCESS,"social_media.create"),
            ({"enforced":False,"module_keys":["social_media"]},ACCESS,"social_media.create"),
            ({"enforced":True,"module_keys":["planning"]},ACCESS,"social_media.create"),
            (CONTRACT,None,"social_media.create"),
            (CONTRACT,{**ACCESS,"status":"inactive"},"redacao.create"),
            (CONTRACT,{**ACCESS,"codes":{"social_media.view"}},"redacao.create"),
            (CONTRACT,{**ACCESS,"codes":{"social_media.edit"}},"social_media.create"),
            (CONTRACT,ACCESS,"reports.generate"),
        ]:
            self.contract.return_value=contract;self.access.return_value=access
            with self.assertRaises(HTTPException) as exc:
                await si.build_direct_content_intelligence(CID,UID,purpose=purpose)
            self.assertEqual(exc.exception.status_code,403)
        self.read.assert_not_awaited()

    async def test_authorization_failure_does_not_fallback(self):
        self.contract.side_effect=RuntimeError("unavailable")
        with self.assertRaises(HTTPException) as exc:
            await si.build_direct_content_intelligence(CID,UID,purpose="social_media.create")
        self.assertEqual(exc.exception.status_code,503)
        self.read.assert_not_awaited()

    async def test_missing_and_unavailable_are_not_zero_or_invented_context(self):
        async def read(table,**kwargs):
            if table=="studio_brand_profiles":return []
            raise RuntimeError("unavailable")
        self.read.side_effect=read
        result=await si.build_direct_content_intelligence(CID,UID,purpose="social_media.create")
        self.assertEqual(result["marca"],{})
        self.assertEqual(result["negocio"],{})
        self.assertIn("perfil_da_marca_no_data",result["lacunas"])
        self.assertIn("contexto_do_negocio_unavailable",result["lacunas"])
        self.assertNotIn("kpis",result)

    async def test_cross_tenant_row_fails_closed(self):
        self.read.side_effect=None
        self.read.return_value=[{**PROFILE,"client_id":"fictional-b"}]
        with self.assertRaises(HTTPException) as exc:
            await si.build_direct_content_intelligence(CID,UID,purpose="social_media.create")
        self.assertEqual(exc.exception.status_code,503)

    async def test_revocation_during_read_never_returns_context(self):
        self.access.side_effect=[ACCESS,{**ACCESS,"status":"inactive"}]
        with self.assertRaises(HTTPException) as exc:
            await si.build_direct_content_intelligence(CID,UID,purpose="social_media.create")
        self.assertEqual(exc.exception.status_code,403)
        self.assertEqual(self.read.await_count,2)


    async def test_contract_removal_during_read_never_returns_context(self):
        self.contract.side_effect=[CONTRACT,{"enforced":True,"module_keys":["planning"]}]
        with self.assertRaises(HTTPException) as exc:
            await si.build_direct_content_intelligence(CID,UID,purpose="redacao.create")
        self.assertEqual(exc.exception.status_code,403)
        self.assertEqual(self.read.await_count,2)
