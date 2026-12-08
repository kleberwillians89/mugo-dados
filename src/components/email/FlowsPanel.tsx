import { useEffect, useState } from "react";
import { Gift, HeartHandshake, Repeat, Sparkles } from "lucide-react";
import {
  FLOW_HELP, getFlows, getWaTemplates, previewFlow, saveFlow, VARIABLE_HINT,
  type CommercialFlow, type FlowKind, type FlowsOverview, type HtmlReport, type SenderStatus, type WaNumber, type WaTemplate,
} from "../../app/emailMarketing";
import type { WaTemplateInput } from "../../app/whatsapp";
import BlockEditor from "./BlockEditor";
import EmailPreview from "./EmailPreview";
import HtmlInput from "./HtmlInput";

const ICON: Record<FlowKind, typeof Gift> = { boas_vindas: Gift, pos_venda: HeartHandshake, segunda_compra: Repeat, reativacao: Sparkles, compra_paga: Gift, rastreio: Gift, remarketing_entrega: Repeat, avaliacao_entrega: HeartHandshake };
const money = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const WA_VARS = [{ id: "nome", label: "Nome" }, { id: "marca", label: "Marca" }, { id: "link", label: "Link da loja" }, { id: "pedido", label: "Pedido" }, { id: "link_rastreio", label: "Link do rastreio" }] as const;

const WA_COPY: Record<FlowKind, string> = {
  compra_paga: "O pagamento do pedido {{1}} na [marca] foi confirmado.",
  rastreio: "O pedido {{1}} foi enviado. Acompanhe a entrega aqui: {{2}}",
  remarketing_entrega: "Oi, {{1}}! Conheça as novidades da [marca]. Estamos à disposição para ajudar.",
  avaliacao_entrega: "Oi, {{1}}! Como foi sua experiência com a [marca]? Conte para nossa equipe o que achou da compra.",
  boas_vindas: "Oi, {{1}}! Obrigado pela sua primeira compra na [marca]. Se tiver dúvidas sobre o pedido, pode responder por aqui.",
  pos_venda: "Oi, {{1}}! Como foi a sua experiência com a [marca]? Se precisar de ajuda com o que comprou, estamos por aqui.",
  segunda_compra: "Oi, {{1}}! Quer descobrir mais produtos da [marca]? Confira a seleção da loja: {{2}}",
  reativacao: "Oi, {{1}}! Faz um tempo desde sua última compra na [marca]. Veja o que chegou na loja: {{2}}",
};

function FlowEditor({ flow, canEdit, templates, waSendSupported, emailReady, onSaved, whatsappOnly, brandName, onCreateModel }: {
  flow: CommercialFlow; canEdit: boolean; templates: WaTemplate[]; waSendSupported: boolean; emailReady: boolean; whatsappOnly?: boolean; brandName?: string; onCreateModel?: (draft: WaTemplateInput) => void; onSaved: (flow: CommercialFlow) => void;
}) {
  const evaluation = flow.kind === "avaliacao_entrega";
  const marketingConsent = evaluation || flow.kind === "remarketing_entrega";
  const [draft, setDraft] = useState(() => whatsappOnly && !flow.enabled ? { ...flow, channel: "whatsapp" as const, consent: "consentimento" as const } : flow);
  const [html, setHtml] = useState(!!flow.custom_html);
  const [report, setReport] = useState<HtmlReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const change = (patch: Partial<CommercialFlow>) => setDraft((d) => ({ ...d, ...patch }));
  const incompatibility = (t: WaTemplate) => t.status !== "APPROVED" ? `Status Meta: ${t.status}` : ["compra_paga", "rastreio"].includes(flow.kind) && t.category !== "UTILITY" ? "Requer modelo Utility" : t.variables > 3 ? "Mais de 3 variáveis" : "";
  const approved = templates.filter((t) => !incompatibility(t));
  const chosen = approved.find((t) => t.name === draft.whatsapp_template && t.language === draft.whatsapp_language);

  const channelReady = draft.channel === "email" ? emailReady : waSendSupported && Boolean(chosen && chosen.variables === draft.whatsapp_variables.length);

  async function save(patch: Partial<CommercialFlow> = {}) {
    if (!channelReady && (patch.enabled ?? draft.enabled)) {
      setError("Configure o canal e valide a mensagem antes de ligar o fluxo.");
      return;
    }
    setBusy(true); setError(""); setMessage("");
    const next = { ...draft, ...patch, custom_html: html ? draft.custom_html || "" : null };
    try {
      const out = await saveFlow(flow.kind, next);
      setDraft({ ...out.flow, result: flow.result }); onSaved({ ...out.flow, result: flow.result });
      setMessage(out.flow.enabled ? "Fluxo ligado e salvo." : "Fluxo salvo.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível salvar.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="emFlowEditor">
      <div className="emEditorGrid">
        <div className="emEditorForm">
          <div className="emFlowRow">
            <label className="emField"><span>Canal</span>
              <select value={draft.channel} disabled={!canEdit} onChange={(e) => change({ channel: e.target.value as CommercialFlow["channel"] })}>
                <option value="email">E-mail</option><option value="whatsapp">WhatsApp</option>
              </select></label>
            <label className="emField"><span>Quando</span>
              <span className="emInline"><input type="number" min={0} max={365} value={draft.delay_days} disabled={!canEdit}
                onChange={(e) => change({ delay_days: Number(e.target.value) })} /> {FLOW_HELP[flow.kind].delay}</span></label>
            <label className="emField"><span>Quem recebe</span>
              <select value={draft.consent} disabled={!canEdit || marketingConsent} onChange={(e) => change({ consent: e.target.value as CommercialFlow["consent"] })}>
                <option value="consentimento">Só quem aceitou marketing</option>
                <option value="todos">{draft.channel === "email" ? "Todos (com descadastro)" : "Aceitou marketing ou já conversou no WhatsApp"}</option>
              </select></label>
          </div>
          {draft.channel === "email" ? (
            <>
              <label className="emField"><span>Assunto</span><input value={draft.subject} disabled={!canEdit} onChange={(e) => change({ subject: e.target.value })} /></label>
              <label className="emField"><span>Pré-cabeçalho</span><input value={draft.preheader} disabled={!canEdit} onChange={(e) => change({ preheader: e.target.value })} /></label>
              <div className="emCardHead">
                <span className="emMuted">Conteúdo</span>
                {evaluation ? <span className="emMuted">Preencha o link HTTPS no botão Avaliar minha compra.</span> : <div className="ds-segmented" role="group" aria-label="Modo do e-mail do fluxo">
                  <button type="button" aria-pressed={!html} disabled={!canEdit} onClick={() => setHtml(false)}>Blocos</button>
                  <button type="button" aria-pressed={html} disabled={!canEdit} onClick={() => setHtml(true)}>HTML próprio</button>
                </div>}
              </div>
              {html ? (
                <HtmlInput value={draft.custom_html || ""} disabled={!canEdit} report={report} hint={`Variáveis: ${VARIABLE_HINT}`}
                  onChange={(custom_html) => change({ custom_html })} />
              ) : (
                <BlockEditor design={draft.design} disabled={!canEdit} onChange={(design) => change({ design })} />
              )}
            </>
          ) : (
            <>
              {!waSendSupported ? <p className="emNotice">O envio real por WhatsApp depende de uma conexão compatível e da liberação dos envios.</p> : null}
              {whatsappOnly ? <details><summary>Sugestão de mensagem para a loja</summary>
                <p>{WA_COPY[flow.kind].replace("[marca]", brandName || "nossa loja")}</p>
                {canEdit && onCreateModel ? <button type="button" className="emLink" onClick={() => {
                  const body = WA_COPY[flow.kind].replace("[marca]", brandName || "nossa loja");
                  onCreateModel({ name: flow.kind, category: ["compra_paga", "rastreio"].includes(flow.kind) ? "UTILITY" : "MARKETING", language: "pt_BR", body,
                    footer: "", examples: body.includes("{{2}}") ? ["Ana", "https://exemplo.com/colecao"] : ["Ana"] });
                }}>Criar modelo com este texto</button> : null}
                <p className="emHint">Use uma versão aprovada pela Meta no modelo abaixo. Nas sugestões com link, {"{{2}}"} representa o link da loja.</p>
              </details> : null}
              <label className="emField"><span>Modelos da Meta ({templates.length} encontrados · {approved.length} compatíveis)</span>
                <select value={chosen ? JSON.stringify([chosen.name, chosen.language]) : ""} disabled={!canEdit}
                  onChange={(e) => {
                    const model = approved.find((t) => JSON.stringify([t.name, t.language]) === e.target.value);
                    change({ whatsapp_template: model?.name ?? null, whatsapp_language: model?.language ?? "pt_BR",
                      whatsapp_variables: Array.from({ length: Math.min(model?.variables ?? 0, 3) }, (_, i) => draft.whatsapp_variables[i] ?? (i === 0 ? "nome" : "link")) });
                  }}>
                  <option value="">Escolha…</option>
                  {templates.map((t) => <option key={`${t.name}:${t.language}`} value={JSON.stringify([t.name, t.language])} disabled={Boolean(incompatibility(t))}>{t.name} ({t.language}){incompatibility(t) ? ` — ${incompatibility(t)}` : ""}</option>)}
                </select></label>
              {chosen ? <blockquote className="emTemplateBody">{chosen.body}</blockquote> : null}
              {chosen && chosen.variables !== draft.whatsapp_variables.length ? <p className="emNotice">Este modelo precisa de {chosen.variables} variável(is). Ajuste abaixo antes de ativar.</p> : null}
              {!approved.length ? <p className="emNotice">Nenhum modelo compatível com este fluxo. Confira os status e categorias na lista acima.</p> : null}
              <div className="emVarRow">
                {draft.whatsapp_variables.map((v, i) => (
                  <select key={i} aria-label={`Variável ${i + 1}`} value={v} disabled={!canEdit}
                    onChange={(e) => change({ whatsapp_variables: draft.whatsapp_variables.map((x, j) => (j === i ? e.target.value as typeof v : x)) })}>
                    {WA_VARS.map((o) => <option key={o.id} value={o.id}>{`{{${i + 1}}}`} {o.label}</option>)}
                  </select>
                ))}
                {canEdit && draft.whatsapp_variables.length < 3 ? <button type="button" className="emChip" onClick={() => change({ whatsapp_variables: [...draft.whatsapp_variables, "link"] })}>+ variável</button> : null}
                {canEdit && draft.whatsapp_variables.length ? <button type="button" className="emChip" onClick={() => change({ whatsapp_variables: draft.whatsapp_variables.slice(0, -1) })}>− variável</button> : null}
              </div>
            </>
          )}
          {error ? <p className="emError" role="alert">{error}</p> : null}
          {canEdit ? (
            <div className="emActions">
              {message ? <span className="emOk">{message}</span> : null}
              <button type="button" className="ds-button" disabled={busy} onClick={() => void save()}>Salvar</button>
              <button type="button" className={`ds-button${draft.enabled ? "" : " is-primary"}`} disabled={busy || (!draft.enabled && !channelReady)}
                onClick={() => void save({ enabled: !draft.enabled })}>{draft.enabled ? "Desligar fluxo" : "Salvar e ligar"}</button>
            </div>
          ) : null}
        </div>
        {draft.channel === "email" ? (
          <EmailPreview deps={[draft.subject, draft.preheader, draft.design, html ? draft.custom_html : null]} onReport={setReport}
            load={() => previewFlow(flow.kind, { ...draft, custom_html: html ? draft.custom_html : null })} />
        ) : <div />}
      </div>
    </div>
  );
}

export default function FlowsPanel({ canEdit, sender, onOpenSender, onOpenIntegrations, onOpenCampaigns, whatsappOnly, brandName, onCreateModel }: {
  canEdit: boolean; sender: SenderStatus | null; onOpenSender: () => void; onOpenIntegrations?: () => void; onOpenCampaigns?: () => void; whatsappOnly?: boolean; brandName?: string; onCreateModel?: (draft: WaTemplateInput) => void;
}) {
  const [data, setData] = useState<FlowsOverview | null>(null);
  const [open, setOpen] = useState<FlowKind | null>(null);
  const [whatsapp, setWhatsapp] = useState<{ numbers: WaNumber[]; templates: WaTemplate[]; provider?: string; send_supported?: boolean } | null>(null);
  const [whatsappError, setWhatsappError] = useState(false);
  const [error, setError] = useState("");

  const refreshTemplates = () => getWaTemplates().then((value) => { setWhatsapp(value); setWhatsappError(false); }).catch(() => setWhatsappError(true));
  useEffect(() => {
    getFlows(30).then(setData).catch((cause) => setError(cause instanceof Error ? cause.message : "Não foi possível ler os fluxos."));
    void refreshTemplates();
    const timer = window.setInterval(() => { void refreshTemplates(); }, 30000);
    return () => window.clearInterval(timer);
  }, []);

  if (!data) return error ? <p className="emError" role="alert">{error}</p> : <p className="emMuted">Carregando fluxos…</p>;
  const emailReady = sender?.ready === true && !data.simulated.email;
  const waConnected = whatsapp?.numbers.some((number) => number.status === "active") === true;
  const waSendSupported = whatsapp?.send_supported === true && !data.simulated.whatsapp;
  const waApproved = whatsapp?.templates.some((template) => template.status === "APPROVED") === true;
  const waLabel = whatsappError ? "Falha ao consultar" : !whatsapp ? "Consultando…" :
    waSendSupported ? (waApproved ? "Pronto para enviar" : "Aguardando modelo aprovado") :
    waConnected ? "Conectado · automações em modo simulado" :
    whatsapp.provider && whatsapp.provider !== "none" ? "Modelos do CRM disponíveis · envio automático indisponível" : "Conexão pendente";
  const replace = (flow: CommercialFlow) => setData({ ...data, flows: data.flows.map((f) => (f.kind === flow.kind ? flow : f)) });

  return (
    <div className="emCart">
      <section className="emCard">
        <header className="emCardHead">
          <div>
            <h2>Fluxos automáticos</h2>
            <p className="emMuted">Mensagens que saem sozinhas quando o cliente cruza um marco. Só quem está cruzando agora recebe: ligar não dispara para a base inteira.</p>
          </div>
        </header>
        <div className="emFlowRow" aria-label="Canais de envio">
          {!whatsappOnly ? <div><strong>E-mail</strong><p className="emMuted">{emailReady ? "Pronto para enviar" : sender ? "Remetente ou envio pendente" : "Consultando…"}</p>
            {!emailReady && canEdit ? <button type="button" className="emLink" onClick={onOpenSender}>Configurar remetente</button> : null}</div> : null}
          <div><strong>WhatsApp</strong><p className="emMuted">{waLabel}</p><button type="button" className="emLink" onClick={() => void refreshTemplates()}>Atualizar modelos da Meta</button>
            {!waConnected && onOpenIntegrations ? <button type="button" className="emLink" onClick={onOpenIntegrations}>Abrir integrações</button> : null}
            {waConnected && onOpenCampaigns ? <button type="button" className="emLink" onClick={onOpenCampaigns}>Testar e criar campanha no WhatsApp</button> : null}</div>
        </div>
        {!data.journey_built_at ? <p className="emNotice">A medição de quem comprou depois da mensagem começa assim que a jornada do cliente for montada (automático, toda madrugada).</p> : null}
        <div className="emFlows">
          {data.flows.map((flow) => {
            const help = Object.hasOwn(FLOW_HELP, flow.kind) ? FLOW_HELP[flow.kind] : undefined;
            if (!help) return null;
            const Icon = ICON[flow.kind];
            const r = flow.result;
            const activeEmail = Boolean(whatsappOnly && flow.enabled && flow.channel === "email");
            return (
              <article key={flow.kind} className={`emFlow${flow.enabled ? " is-on" : ""}`}>
                <div className="emFlowHead">
                  <span className="emStepIcon" aria-hidden="true"><Icon size={16} /></span>
                  <div className="emFlowTitle">
                    <strong>{flow.label}</strong>
                    <small>{help.when} · {flow.delay_days} {help.delay} · {flow.channel === "email" ? "E-mail" : "WhatsApp"}</small>
                  </div>
                  <span className={`emPill ${flow.enabled ? "is-ok" : ""}`}>{flow.enabled ? "Ligado" : "Desligado"}</span>
                </div>
                <dl className="emFlowStats">
                  <div><dt>Enviados</dt><dd>{r.sent.toLocaleString("pt-BR")}</dd></div>
                  <div><dt>Compraram</dt><dd>{r.buyers.toLocaleString("pt-BR")}</dd></div>
                  <div><dt>Receita</dt><dd>{money(r.revenue)}</dd></div>
                  <div><dt>Conversão</dt><dd>{r.conversion == null ? "—" : `${r.conversion.toLocaleString("pt-BR")}%`}</dd></div>
                </dl>
                <button type="button" className="emLink" onClick={() => setOpen(open === flow.kind ? null : flow.kind)}>
                  {open === flow.kind ? "Fechar" : canEdit && !activeEmail ? "Configurar mensagem" : "Ver mensagem"}
                </button>
                {activeEmail ? <p className="emHint">Este gatilho está ativo por e-mail. Cada gatilho usa um canal.</p> : null}
                {open === flow.kind ? <FlowEditor flow={flow} canEdit={canEdit && !activeEmail} whatsappOnly={whatsappOnly} brandName={brandName} onCreateModel={onCreateModel} templates={whatsapp?.templates ?? []} waSendSupported={waSendSupported} emailReady={emailReady} onSaved={replace} /> : null}
              </article>
            );
          })}
        </div>
        <p className="emHint">“Compraram” conta quem recebeu a mensagem e comprou em até 7 dias (olhando os últimos 30 dias). Cada pedido conta uma vez por fluxo.
          {data.simulated.email || data.simulated.whatsapp ? " Em modo simulado os envios são registrados, mas não saem." : ""}</p>
      </section>
    </div>
  );
}
