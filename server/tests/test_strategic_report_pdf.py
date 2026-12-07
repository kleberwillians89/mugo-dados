import unittest
from io import BytesIO
from unittest.mock import AsyncMock,patch
from uuid import UUID
from fastapi import HTTPException
from pypdf import PdfReader
from PIL import Image,ImageDraw
from services import strategic_report_pdf as pdf, strategic_report_logo as logos, strategic_report as report, strategic_memory as memory, intelligence_reports
from routes import studio

A="00000000-0000-4000-8000-000000000001"
U="00000000-0000-4000-8000-000000000002"
BASE="https://example.supabase.co"
PATH="/storage/v1/object/public/ig-media/studio-library/a/"+"a"*32+".png"
RECORD={"id":A,"client_id":"a","period_start":"2026-11-01","period_end":"2026-11-30","completed_at":"2026-12-01T12:00:00Z","status":"completed",
 "metrics_snapshot":[{"id":"orders","label":"Pedidos","value":125,"previous_value":100,"variation_percent":25,"status":"confirmed","source":"commerce","format":"integer"},
 {"id":"revenue","label":"Faturamento","value":34500,"previous_value":30000,"variation_percent":15,"status":"confirmed","source":"commerce","format":"currency"},
 {"id":"sessions","label":"Visitas","value":2300,"previous_value":2000,"variation_percent":15,"status":"confirmed","source":"ga4","format":"integer"}],
 "analysis":{"executive":{"overall":"A operação comercial cresceu, mas a experiência de compra merece atenção. O próximo passo é investigar as dúvidas dos consumidores e preservar o ritmo de crescimento.","main_change":"O volume de pedidos aumentou no período.","opportunity":"Aprofundar a compreensão da jornada de compra.","attention":"Os comentários sinalizam dúvidas sobre entrega.","priority_action":"Revisar a comunicação sobre prazos e diferenciais."},
 "insights":[{"title":"O interesse se converte em compras","interpretation":"As visitas e os pedidos avançaram. A combinação merece acompanhamento, sem atribuir a mudança a uma causa única.","metric_ids":["orders","sessions"]}],
 "actions":[{"recommendation":"Revisar a comunicação da entrega","justification":"As dúvidas registradas sugerem um ponto de investigação.","metric_id":"orders","impact_expected":"Redução de dúvidas, a medir."}]},
 "data_quality":{"message":"Dados demonstrativos. As fontes foram simuladas; nenhum indicador pertence a cliente real."}}
STATE={"captured":True,"captured_at":"2026-12-01","notes":[{"topic":"consumer","author_name":"Equipe demonstrativa","body":"A leitura humana complementa os indicadores. Vamos revisar a clareza dos prazos antes de propor mudanças de mídia.","updated_at":"2026-12-02"}],
 "evidence":{"comments":{"status":"observed","sample_count":24,"sentiment":{"positivo":15,"neutro":5,"negativo":4},"themes":[{"theme":"entrega","sentiment":"negativo","count":3}]},
 "clipping":{"status":"observed","articles":[{"title":"Tendências de experiência de compra no varejo","published_at":"2026-11-12","url":"https://example.org/article"}]},
 "benchmark":{"status":"observed","observations":[{"title":"Concorrentes destacam condições de entrega","observed_at":"2026-11-20"}]},
 "radar":{"status":"historical_not_verified"},
 "memory":{"status":"available","items":[{"recommendation":"Revisar a jornada de compra","decision":"completed","recorded_at":"2026-10-15","comparison":{"before":100,"after":125,"format":"integer","label":"Pedidos","limitation":"A variação não comprova o efeito da ação."}}]},
 "synthesis":{"status":"available","references":{"comments":{"source":"comments"}},"findings":[{"topic":"consumer","kind":"hypothesis","title":"Investigar a experiência de entrega","interpretation":"As manifestações sugerem uma oportunidade de investigação.","recommendation":"Revisar a informação sobre prazos.","metric_ids":["orders"],"evidence_ids":["comments"],"limitation":"Não comprova causalidade."}]}}}
DECISIONS={"status":"available","history":[{"action_key":"x","recommendation":"Revisar a comunicação da entrega","decision":"adopted","author_name":"Equipe demonstrativa","recorded_at":"2026-12-02"}]}
def sample_logo():
    img=Image.new("RGBA",(640,240),"white")
    draw=ImageDraw.Draw(img)
    draw.ellipse((18,18,222,222),fill="#0c4160")
    draw.rectangle((105,45,135,195),fill="#b79830")
    draw.rectangle((250,95,600,115),fill="#0c4160")
    draw.rectangle((250,130,510,150),fill="#b79830")
    out=BytesIO();img.save(out,format="PNG");return out.getvalue()

class EditorialTests(unittest.IsolatedAsyncioTestCase):
    def test_pdf_selectable_logo_and_all_chapters(self):
        raw=pdf.render_editorial(RECORD,"Empresa demonstração",STATE,DECISIONS,sample_logo(),"2026-12-07T12:00:00Z")
        reader=PdfReader(BytesIO(raw))
        text=" ".join(p.extract_text() for p in reader.pages)
        for phrase in ("Relatório","Estratégico","Empresa demonstração","Síntese executiva","Desempenho","A voz do consumidor","Inteligência de mercado","Insights e próximos passos","Comentários sobre a análise","Equipe demonstrativa","Memória estratégica","Decisões desta versão"):
            self.assertIn(phrase,text)
        self.assertTrue(reader.pages[0].images)
        self.assertTrue(any(p.get("/Annots") for p in reader.pages))
        self.assertNotIn(A,text)
        self.assertGreater(len(reader.pages),2)
    def test_missing_logo_and_sparse_sources(self):
        state={"captured":True,"notes":[],"evidence":{"comments":{"status":"no_data"},"clipping":{"status":"unavailable"}}}
        record={**RECORD,"metrics_snapshot":[],"analysis":{"executive":{"overall":"Dados ainda insuficientes."}}}
        r=PdfReader(BytesIO(pdf.render_editorial(record,"Sem logo",state,{"status":"unavailable"})))
        self.assertIn("Sem logo",r.pages[0].extract_text())
        self.assertEqual(len(r.pages[0].images),0)
        self.assertNotIn("Comentários sobre a análise"," ".join(p.extract_text() for p in r.pages))
    def test_multiple_comments_grouped_by_topic(self):
        state={**STATE,"notes":[*STATE["notes"],{"topic":"consumer","body":"Segunda contribuição.","author_name":"Ana","updated_at":"2026-12-03"},{"topic":"market","body":"   ","author_name":"Vazio"}]}
        reader=PdfReader(BytesIO(pdf.render_editorial(RECORD,"Empresa",state,DECISIONS)))
        text=" ".join(p.extract_text() for p in reader.pages)
        self.assertEqual(text.count("Comentários sobre a análise"),1)
        self.assertIn("Segunda contribuição.",text)
        self.assertIn("Ana",text)
        self.assertNotIn("Vazio",text)
        self.assertNotIn("especialista",text.lower())
    def test_toc_uses_actual_page_destinations(self):
        reader=PdfReader(BytesIO(pdf.render_editorial(RECORD,"Empresa",STATE,DECISIONS,sample_logo())))
        self.assertEqual(len(reader.outline),6)
        contents=[p for p in reader.pages if "Neste relatório" in p.extract_text()]
        self.assertEqual(len(contents),1)
        for destination in reader.outline:
            index=reader.get_destination_page_number(destination)
            self.assertGreaterEqual(index,1)
            self.assertIn(destination.title,reader.pages[index].extract_text())
            self.assertIn(destination.title,contents[0].extract_text())
        self.assertTrue(contents[0].get("/Annots"))
    def test_safe_url_exact_origin_path_and_extension(self):
        self.assertEqual(logos.trusted_url(BASE+PATH,"a",BASE,"ig-media","image/png"),BASE+PATH)
        for bad in ("https://evil.test"+PATH,BASE+PATH.replace("/a/","/b/"),BASE+PATH+"?token=123",BASE+PATH.replace("/a/","/a/../b/"),BASE+PATH.replace(".png",".svg")):
            self.assertIsNone(logos.trusted_url(bad,"a",BASE,"ig-media","image/png"))
        self.assertIsNone(logos.trusted_url(BASE+PATH,"a",BASE,"ig-media","image/svg+xml"))
        self.assertTrue(logos.normalize_logo(sample_logo()))
        self.assertIsNone(logos.normalize_logo(b"<svg/>"))
    def test_safe_filename(self):
        self.assertEqual(pdf.filename("Ruah / São Paulo",RECORD),"Relatorio_Estrategico_Ruah_Sao_Paulo_2026-11-01_2026-11-30.pdf")
    async def test_route_denies_before_loading_any_data(self):
        with patch.object(studio,"require_client_read",AsyncMock(side_effect=HTTPException(403,"Sem acesso"))),patch.object(report,"read",AsyncMock()) as read:
            with self.assertRaises(HTTPException):
                await studio.strategic_report_pdf("a",UUID(A),"Bearer token")
        read.assert_not_awaited()
    async def test_route_exports_only_captured_selected_version_and_no_ai(self):
        with patch.object(studio,"require_client_read",AsyncMock(return_value="a")),patch.object(studio,"require_user_id",AsyncMock(return_value=U)),patch.object(report,"read",AsyncMock(return_value=STATE)) as read,patch.object(intelligence_reports,"load_report",AsyncMock(return_value=(RECORD,"Empresa demonstração"))) as load,patch.object(memory,"state",AsyncMock(return_value=DECISIONS)),patch.object(logos,"load_logo",AsyncMock(return_value=sample_logo())) as logo:
            response=await studio.strategic_report_pdf("a",UUID(A),"Bearer token")
        self.assertEqual(response.media_type,"application/pdf")
        self.assertEqual(response.headers["cache-control"],"private, no-store")
        self.assertTrue(response.body.startswith(b"%PDF"))
        read.assert_awaited_once_with("a",A,U)
        load.assert_awaited_once_with("a",A)
        logo.assert_awaited_once_with("a")
        from services.team_access import route_module
        self.assertEqual(route_module("GET","/api/clients/a/studio/social-report/strategic/"+A+"/pdf"),("social_report","social_report.view"))
