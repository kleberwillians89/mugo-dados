"""Editorial PDF from the authorized, selected strategic report version.

No model, live metrics, or network access in rendering. Legacy PDF untouched.
"""
from io import BytesIO
from datetime import datetime,timedelta,date
from math import isfinite
from pathlib import Path
from xml.sax.saxutils import escape,quoteattr
from urllib.parse import urlsplit
import json
import re
import unicodedata
from zoneinfo import ZoneInfo

BLUE="#0c4160"
GOLD="#b79830"
IVORY="#f9f5ef"
GRAY="#e7eceb"
SAND="#e6d5bb"
SP=ZoneInfo("America/Sao_Paulo")
TOPICS=("executive","performance","consumer","market","next_steps")
LABELS={"executive":"Síntese executiva","performance":"Desempenho","consumer":"A voz do consumidor","market":"Inteligência de mercado","next_steps":"Insights e próximos passos"}
DECISIONS={"adopted":"Adotada","completed":"Concluída (informada)","declined":"Não adotada","reconsider":"Reconsiderar"}

def filename(company,record):
    slug=re.sub(r"[^A-Za-z0-9_-]+","_",unicodedata.normalize("NFKD",str(company)).encode("ascii","ignore").decode()).strip("_")[:70] or "Empresa"
    start,end=record["period_start"],record["period_end"]
    return f"Relatorio_Estrategico_{slug}_{start}_{end}.pdf"

def display_date(value):
    try:
        if len(value)==10:return date.fromisoformat(value).strftime("%d/%m/%Y")
        return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(SP).strftime("%d/%m/%Y às %Hh%M")
    except (TypeError,ValueError,AttributeError):return "Não informada"

def numeric(value,fmt):
    if type(value) not in (int,float) or not isfinite(value):return "Indisponível"
    n=f"{value:,.0f}" if fmt=="integer" else f"{value:,.2f}"
    n=n.replace(",","_").replace(".",",").replace("_",".")
    return ("R$ "+n if fmt=="currency" else n+("%" if fmt=="percent" else "x" if fmt=="decimal" else ""))

def safe_url(value):
    try:
        u=urlsplit(value)
        if u.scheme in ("https","http") and u.hostname and not u.username and not u.password and len(value)<=2000:return value
    except (TypeError,ValueError):pass
    return None

def render_editorial(record,company,state,decisions,logo=None,exported_at=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,PageBreak,KeepTogether,Image
    from reportlab.platypus.tableofcontents import TableOfContents
    class EditorialDocument(SimpleDocTemplate):
        def afterFlowable(self,flowable):
            if isinstance(flowable,Paragraph) and getattr(flowable,"editorial_anchor",None):
                anchor=flowable.editorial_anchor
                self.canv.bookmarkPage(anchor)
                self.canv.addOutlineEntry(flowable.getPlainText(),anchor,level=0,closed=False)
                self.notify("TOCEntry",(0,flowable.getPlainText(),self.page,anchor))
    from reportlab.graphics.shapes import Drawing,Rect,String
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import reportlab
    if not state.get("captured") or not state.get("evidence"):raise RuntimeError("REPORT_NOT_FOUND")
    if len(json.dumps([record,state,decisions],ensure_ascii=False,default=str))>900_000:raise RuntimeError("REPORT_SIZE_LIMIT")
    if len(record.get("metrics_snapshot") or [])>100:raise RuntimeError("REPORT_SIZE_LIMIT")
    fontdir=Path(reportlab.__file__).parent/"fonts"
    # Bundled Bitstream Vera, embedded in the PDF, with a bold companion.
    for name,file in (("Editorial","Vera.ttf"),("EditorialBold","VeraBd.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(fontdir/file)))
    pdfmetrics.registerFontFamily("Editorial",normal="Editorial",bold="EditorialBold")
    C=colors.HexColor
    styles={}
    for name,size,leading,color,font,after in [
        ("body",10.5,16,BLUE,"Editorial",9),("small",8.5,12,"#50616b","Editorial",7),
        ("kicker",9,14,"#806621","EditorialBold",8),("heading",25,31,BLUE,"EditorialBold",13),
        ("sub",13,18,BLUE,"EditorialBold",6),("lead",16,24,BLUE,"Editorial",15),
        ("number",31,39,BLUE,"EditorialBold",3),("cover",34,43,IVORY,"EditorialBold",14),
        ("coverbody",13,19,IVORY,"Editorial",9),("covername",20,27,IVORY,"EditorialBold",10)]:
        styles[name]=ParagraphStyle(name,fontName=font,fontSize=size,leading=leading,textColor=C(color),spaceAfter=after,splitLongWords=True,keepWithNext=name in {"kicker","heading","sub"})
    story=[]
    def p(value,style="body"):
        text=str(value or "").strip()
        if len(text)>12000:raise RuntimeError("REPORT_SIZE_LIMIT")
        if text:story.append(Paragraph(escape(text).replace("\n","<br/>"),styles[style]))
    def link(url,label="Consultar fonte original"):
        url=safe_url(url)
        if url:story.append(Paragraph(f"<link href={quoteattr(url)} color='{BLUE}'><u>{escape(label)}</u></link>",styles["small"]))
    def section(topic,index):
        if index>1:story.append(Spacer(1,8*mm))
        p(f"{index:02d}  /  RELATÓRIO ESTRATÉGICO","kicker");p(LABELS[topic],"heading")
        story[-1].editorial_anchor="chapter-"+topic
    def notes(topic):
        entries=[n for n in state.get("notes") or [] if n.get("topic")==topic and str(n.get("body") or "").strip()]
        if not entries:return
        p("Comentários sobre a análise","sub")
        for note in entries:
            p(note["body"]);p(f"{note.get('author_name') or 'Equipe'} · {display_date(note.get('updated_at'))}","small")
    metrics=record.get("metrics_snapshot") or []
    by={m["id"]:m for m in metrics if m.get("id")}
    source_labels={s["id"]:s.get("label") or s["id"] for s in record.get("sources") or [] if s.get("id")}
    source_labels.update({k:v for k,v in {"commerce":"E-commerce","ga4":"Google Analytics 4","meta":"Meta Ads","google_ads":"Google Ads","instagram":"Instagram","shopify":"Shopify","fbits":"Wake"}.items() if k not in source_labels})
    def origin(value):return str(source_labels.get(value,value or "Fonte não informada"))
    def confirmed(m):return m and m.get("status")=="confirmed" and type(m.get("value")) in (int,float) and isfinite(m["value"])
    def usable(mid):
        m=by.get(mid)
        return m and m.get("status") in ("confirmed","partial") and type(m.get("value")) in (int,float) and isfinite(m["value"])
    def metric_text(mid):
        m=by[mid];return f"{m.get('label',mid)}: {numeric(m['value'],m.get('format'))} · {origin(m.get('source'))}"+(" · cobertura parcial" if m.get("status")=="partial" else "")
    evidence=state["evidence"]; analysis=record.get("analysis") or {}; executive=analysis.get("executive") or {}
    synthesis=evidence.get("synthesis") or {}; refs=synthesis.get("references") or {}
    def findings(topic):
        generated=[i for i in synthesis.get("findings") or [] if i.get("topic")==topic and i.get("evidence_ids") and all(e in refs for e in i["evidence_ids"]) and i.get("metric_ids") and all(confirmed(by.get(mid)) for mid in i["metric_ids"])]
        items=generated or [i for i in state.get("transversal") or [] if i.get("topic")==topic]
        for item in items:
            mids=item.get("metric_ids") or []
            if not mids or not all(usable(mid) for mid in mids):continue
            p(("IA · " if generated else "")+"Hipótese a investigar" if item.get("kind")=="hypothesis" else "Ponto de investigação","kicker")
            p(item.get("title"),"sub");p(item.get("interpretation"));p("Recomendação: "+str(item.get("recommendation") or ""))
            for mid in mids:p(metric_text(mid),"small")
            for eid in item.get("evidence_ids") or []:
                ref=refs.get(eid) or {};source=ref.get("source",eid)
                p({"comments":"Comentários","clipping":"Clipping","benchmark":"Benchmark","brand_context":"Contexto editorial da marca"}.get(source,source)+(": "+ref["title"] if ref.get("title") else ""),"small")
                if source=="brand_context":
                    for key,val in (ref.get("fields") or {}).items():p(f"{key}: {val}","small")
                if source in ("clipping","benchmark") and re.fullmatch(r"(clipping|benchmark):[a-f]",eid):
                    entries=(evidence.get(source) or {}).get("articles" if source=="clipping" else "observations") or []
                    pos=ord(eid[-1])-97
                    if pos<len(entries):link(entries[pos].get("url"))
            p(item.get("limitation"),"small")
    period=f"{display_date(record['period_start'])} a {display_date(record['period_end'])}"
    stamp=exported_at or datetime.now(SP).isoformat()
    story.append(Spacer(1,12*mm))
    if logo:
        from PIL import Image as PILImage
        with PILImage.open(BytesIO(logo)) as im:w,h=im.size
        factor=min(64*mm/w,27*mm/h)
        graphic=Image(BytesIO(logo),width=w*factor,height=h*factor);graphic.hAlign="LEFT"
        # White panel preserves dark or light marks, without recoloring.
        from reportlab.platypus import Table,TableStyle
        panel=Table([[graphic]],colWidths=[76*mm],rowHeights=[35*mm],hAlign="LEFT")
        panel.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.white),("VALIGN",(0,0),(-1,-1),"MIDDLE"),("LEFTPADDING",(0,0),(-1,-1),6*mm)]))
        story.append(panel)
        story.append(Spacer(1,4*mm))
    p(str(company)[:240],"covername")
    story.append(Spacer(1,25*mm))
    p("INTELIGÊNCIA DE NEGÓCIOS","coverbody");p("Relatório\nEstratégico","cover");p(period,"coverbody")
    story.append(Spacer(1,12*mm))
    p("Entender o que passou.\nEnxergar o que vem pela frente.","coverbody")
    p("Análise: "+display_date(record.get("completed_at") or record.get("created_at")),"coverbody")
    story.append(PageBreak())
    section("executive",1);p(executive.get("overall"),"lead")
    for label,key in (("Principal mudança","main_change"),("Oportunidade","opportunity"),("Atenção","attention"),("Prioridade","priority_action")):
        if executive.get(key):p(label,"sub");p(executive[key])
    findings("executive");notes("executive")
    story.append(Spacer(1,12*mm))
    p("Neste relatório","sub")
    toc=TableOfContents()
    toc.levelStyles=[ParagraphStyle(name="EditorialContents",fontName="Editorial",fontSize=11,leading=19,textColor=C(BLUE),spaceBefore=4)]
    toc.dotsMinLevel=0
    story.append(toc)
    story.append(PageBreak())
    section("performance",2)
    for m in [x for x in metrics if confirmed(x)][:3]:
        story.append(KeepTogether([Paragraph(escape(numeric(m["value"],m.get("format"))),styles["number"]),Paragraph(escape(str(m.get("label",m["id"]))+" · "+origin(m.get("source"))),styles["small"])]))
    comparisons=[m for m in metrics if confirmed(m) and all(type(m.get(k)) in (int,float) and isfinite(m[k]) for k in ("previous_value","variation_percent")) and m["value"]>=0 and m["previous_value"]>=0][:2]
    for m in comparisons:
        p(m.get("label"),"sub")
        d=Drawing(445,68);scale=max(m["value"],m["previous_value"],1)
        for j,(label,val,col) in enumerate([("Anterior",m["previous_value"],SAND),("Atual",m["value"],BLUE)]):
            y=44-j*28
            d.add(String(0,y,label,fontName="Editorial",fontSize=9,fillColor=C(BLUE)))
            d.add(Rect(76,y-3,240*val/scale,12,fillColor=C(col),strokeColor=None))
            d.add(String(327,y,numeric(val,m.get("format")),fontName="Editorial",fontSize=9,fillColor=C(BLUE)))
        story.append(d);p("Fonte: "+origin(m.get("source"))+" · janela anterior de igual duração.","small")
    if not comparisons:p("Sem comparação temporal validada.","small")
    for item in analysis.get("insights") or []:
        mids=item.get("metric_ids") or []
        if not mids or not all(usable(mid) for mid in mids):continue
        p(item.get("title"),"sub");p(item.get("interpretation"))
        for mid in mids:p(metric_text(mid),"small")
    findings("performance");notes("performance")
    story.append(PageBreak())
    section("consumer",3)
    comments=evidence.get("comments") or {}
    if comments.get("status")=="observed":
        p(f"{comments.get('sample_count',0)} comentários registrados"+(" (amostra limitada)." if comments.get("truncated") else "."),"lead")
        names={"positivo":"Positivos","neutro":"Neutros","negativo":"Negativos","misto":"Mistos","sem_analise":"Sem análise"}
        p(" · ".join(f"{names.get(k,k)}: {v}" for k,v in (comments.get("sentiment") or {}).items()))
        for t in comments.get("themes") or []:p(f"{t['theme']} · {names.get(t['sentiment'],t['sentiment'])} · {t['count']}","small")
        p("Classificação existente; não representa pesquisa de mercado.","small")
    else:p("Fonte indisponível ou sem registros com cobertura confirmada.")
    findings("consumer");notes("consumer")
    section("market",4)
    for source,key,label in (("clipping","articles","Clipping"),("benchmark","observations","Benchmark")):
        data=evidence.get(source) or {};p(label,"sub")
        if not data.get(key):p("Sem evidência selecionada nesta versão.","small")
        for item in data.get(key) or []:
            p(item.get("title"));p(display_date(item.get("published_at") or item.get("observed_at")),"small");link(item.get("url"))
    p("Radar: sem histórico verificado para este período.","small")
    findings("market");notes("market")
    story.append(PageBreak())
    section("next_steps",5)
    for item in analysis.get("actions") or []:
        mid=item.get("metric_id")
        if not usable(mid):continue
        p(item.get("recommendation"),"sub");p(item.get("justification"));p(metric_text(mid),"small")
        if item.get("impact_expected"):p("Resultado esperado (hipótese): "+str(item["impact_expected"]),"small")
    findings("next_steps")
    memory=evidence.get("memory") or {}
    p("Memória estratégica","sub")
    if memory.get("status")!="available":p("Histórico não registrado ou indisponível nesta versão.","small")
    elif not memory.get("items"):p("Nenhuma decisão anterior registrada até o encerramento do período.","small")
    for item in memory.get("items") or []:
        p(item.get("recommendation"));p(DECISIONS.get(item.get("decision"),"Não informada")+" · "+display_date(item.get("recorded_at")),"small")
        c=item.get("comparison")
        if c:p(f"{c['label']}: {numeric(c['before'],c['format'])} para {numeric(c['after'],c['format'])}");p(c.get("limitation"),"small")
    if memory.get("truncated"):p("Histórico anterior limitado aos registros recuperados.","small")
    p("Decisões desta versão até a exportação","sub")
    if decisions.get("status")!="available":p("Acompanhamento indisponível.","small")
    elif not decisions.get("history"):p("Sem decisões registradas.","small")
    seen=set()
    for item in decisions.get("history") or []:
        if item.get("action_key") in seen:continue
        seen.add(item.get("action_key"));p(item.get("recommendation"));p(f"{DECISIONS.get(item.get('decision'),'Não informada')} · {item.get('author_name','Equipe')} · {display_date(item.get('recorded_at'))}","small")
    if decisions.get("truncated"):p("Registro recente limitado.","small")
    notes("next_steps")
    p("Fontes e metodologia","heading")
    story[-1].editorial_anchor="methodology"
    p((record.get("data_quality") or {}).get("message"))
    for m in metrics:
        p(f"{m.get('label',m.get('id'))}: {numeric(m.get('value'),m.get('format')) if usable(m.get('id')) else 'Indisponível'} · {origin(m.get('source'))} · "+{"confirmed":"confirmado","partial":"parcial"}.get(m.get("status"),"não confirmado"),"small")
    p("Evidências congeladas na análise. Comentários e decisões humanas consultados para esta exportação. Declarações não comprovam execução. Ausência de dados não equivale a zero. Hipóteses não comprovam causalidade. Comparações usam janelas de igual duração. Logo e nome consultados conforme disponibilidade.","small")
    p("Exportado em "+display_date(stamp)+" · Período: "+period,"small")
    output=BytesIO()
    def first(canvas,doc):
        canvas.saveState();canvas.setFillColor(C(BLUE));canvas.rect(0,0,*A4,fill=1,stroke=0)
        canvas.setStrokeColor(C(GOLD));canvas.setLineWidth(.8)
        for r in (65,98,131):canvas.circle(A4[0]-8,12,r,fill=0,stroke=1)
        canvas.setFillColor(C(IVORY));canvas.setFont("EditorialBold",12);canvas.drawString(22*mm,19*mm,"mugoverso.")
        canvas.setFont("Editorial",8);canvas.drawString(22*mm,13*mm,"INTELIGÊNCIA ESTRATÉGICA")
        canvas.restoreState()
    def later(canvas,doc):
        canvas.saveState();canvas.setFillColor(C(IVORY));canvas.rect(0,0,*A4,fill=1,stroke=0)
        canvas.setStrokeColor(C(GOLD));canvas.line(22*mm,A4[1]-15*mm,A4[0]-22*mm,A4[1]-15*mm)
        canvas.setFillColor(C(BLUE));canvas.setFont("Editorial",8)
        canvas.drawString(22*mm,A4[1]-12*mm,"MUGOVERSO  /  RELATÓRIO ESTRATÉGICO")
        canvas.drawString(22*mm,12*mm,period);canvas.drawRightString(A4[0]-22*mm,12*mm,f"{doc.page:02d}")
        canvas.restoreState()
    EditorialDocument(output,pagesize=A4,leftMargin=22*mm,rightMargin=22*mm,topMargin=25*mm,bottomMargin=22*mm,title="Relatório Estratégico - "+str(company)[:120],author="Mugoverso").multiBuild(story,onFirstPage=first,onLaterPages=later,maxPasses=5)
    data=output.getvalue()
    if len(data)>4_000_000:raise RuntimeError("REPORT_SIZE_LIMIT")
    return data
