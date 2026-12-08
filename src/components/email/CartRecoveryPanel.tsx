import { useCallback, useEffect, useState } from "react";
import { Mail, MessageCircle, Plus, Trash2 } from "lucide-react";
import { formatDateTimeSaoPaulo } from "../../app/dataFormat";
import {
  recoverCartNow, activateImportedCarts, CART_STATUS_LABEL, CART_VARIABLE_HINT, delayLabel, getCartRecovery, getWaTemplates, importShopifyCarts, previewCartEmail, registerCartWebhooks, saveCartSettings,
  type CartOverview, type CartStatus, type CartSettings, type CartStep, type HtmlReport, type WaNumber, type WaTemplate,
} from "../../app/emailMarketing";
import BlockEditor from "./BlockEditor";
import EmailPreview from "./EmailPreview";
import HtmlInput from "./HtmlInput";

const money = (value: number | null | undefined) => Number(value || 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const DELAYS = [15, 30, 60, 120, 180, 360, 720, 1440, 2880, 4320, 10080];
const WA_VARS: { id: CartSettings["whatsapp_variables"][number]; label: string }[] = [
  { id: "nome", label: "Nome" }, { id: "produto", label: "Produto" }, { id: "valor", label: "Valor" }, { id: "link", label: "Link do carrinho" },
];
const TOUCH_LABEL: Record<string, string> = { enviado: "Envio aceito (entrega não confirmada)", simulado: "Simulado — não enviado", pulado: "Não enviado", falhou: "Falha ou envio sem confirmação" };

export default function CartRecoveryPanel({ canEdit }: { canEdit: boolean; onOpenLists?: () => void }) {
  const [emailOpen, setEmailOpen] = useState(false);
  const [configOpen, setConfigOpen] = useState(false);
  const [cartStatus, setCartStatus] = useState<CartStatus | "todos">("todos");
  const [data, setData] = useState<CartOverview | null>(null);
  const [settings, setSettings] = useState<CartSettings | null>(null);
  const [wa, setWa] = useState<{ numbers: WaNumber[]; templates: WaTemplate[]; provider?: string; send_supported?: boolean } | null>(null);
  const [waError, setWaError] = useState(false);
  const [busy, setBusy] = useState("");
  const [htmlMode, setHtmlMode] = useState<boolean | null>(null);
  const [report, setReport] = useState<HtmlReport | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const out = await getCartRecovery(30, canEdit);
      setData(out); setSettings(out.settings);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível ler a recuperação de carrinho."); }
  }, [canEdit]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { getWaTemplates().then(setWa).catch(() => setWaError(true)); }, []);

  async function run(label: string, action: () => Promise<void>) {
    setBusy(label); setError(""); setMessage("");
    try { await action(); } catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível concluir."); } finally { setBusy(""); }
  }

  if (!data || !settings) return error ? <p className="emError" role="alert">{error}</p> : <p className="emMuted">Carregando carrinhos…</p>;
  const shopify = data.provider === "shopify";
  const s = data.summary;
  const visibleCarts = data.recent.filter(cart => cartStatus === "todos" || cart.status === cartStatus);
  const change = (patch: Partial<CartSettings>) => setSettings({ ...settings, ...patch });
  const setStep = (index: number, patch: Partial<CartStep>) => change({ steps: settings.steps.map((st, i) => (i === index ? { ...st, ...patch } : st)) });
  const hasWa = settings.steps.some((st) => st.channel === "whatsapp");
  const hasEmail = settings.steps.some((st) => st.channel === "email");
  const approved = (wa?.templates || []).filter((t) => t.status === "APPROVED");
  const canAutoSendWa = wa?.send_supported === true;
  const chosen = approved.find((t) => t.name === settings.whatsapp_template);
  const usingHtml = htmlMode ?? !!settings.email_custom_html;

  return (
    <div className="emCart">
      <dl className="emKpis">
        <div><dt>Carrinhos abandonados</dt><dd>{s.carts.toLocaleString("pt-BR")}</dd><small>{money(s.abandoned_value)} deixados</small></div>
        <div><dt>Contatados</dt><dd>{s.contacted.toLocaleString("pt-BR")}</dd><small>{s.open} em andamento</small></div>
        <div className="is-accent"><dt>Receita recuperada</dt><dd>{money(s.recovered_value)}</dd><small>{s.recovered} pedidos</small></div>
        <div><dt>Taxa de recuperação</dt><dd>{s.recovery_rate == null ? "—" : `${s.recovery_rate.toLocaleString("pt-BR")}%`}</dd><small>dos contatados, últimos 30 dias</small></div>
      </dl>
      <p className="emHint">“Recuperado” é quem recebeu a mensagem e fechou a compra pelo mesmo carrinho em até {settings.attribution_days} dias. Quem comprou sem receber nada aparece como “comprou sozinho” ({s.bought_without_contact}) e não entra na receita recuperada.</p>

      {(data.simulated.email && hasEmail) || (data.simulated.whatsapp && hasWa) ? (
        <p className="emNotice">Modo simulado{data.simulated.email && hasEmail ? " no e-mail" : ""}{data.simulated.email && hasEmail && data.simulated.whatsapp && hasWa ? " e" : ""}{data.simulated.whatsapp && hasWa ? " no WhatsApp" : ""}: a sequência roda e registra cada passo, mas nada é enviado até liberar no servidor.</p>
      ) : null}

      <section className="emCard">
        <div className="emCardHead"><strong>Recuperação automática: {data.settings.enabled ? "Ativa" : "Pausada"}</strong>
          {canEdit ? <button type="button" className="ds-button is-primary" disabled={!!busy} onClick={() => {
            if (!data.settings.enabled) { setConfigOpen(true); return; }
            void run("pause", async () => { await saveCartSettings({ ...data.settings, enabled: false }); await load(); setMessage("Recuperação automática pausada."); });
          }}>{data.settings.enabled ? "Pausar recuperação" : "Configurar e ativar"}</button> : null}
          {canEdit && data.settings.enabled ? <button type="button" className="ds-button is-primary" disabled={!!busy || (hasWa && (!canAutoSendWa || data.simulated.whatsapp)) || (hasEmail && data.simulated.email)} onClick={() => {
            if (!window.confirm("Colocar os carrinhos elegíveis na fila de recuperação?")) return;
            void run("activate", async () => { const out = await activateImportedCarts(); await load(); setMessage(out.queued + " liberados · " + out.blocked + " bloqueados."); });
          }}>Ativar todos</button> : null}
          <button type="button" className="ds-button" aria-expanded={configOpen} onClick={() => setConfigOpen(!configOpen)}>{configOpen ? "Recolher configurações" : "Configurações"}</button>
        </div>
      </section>
      {error ? <p className="emError" role="alert">{error}</p> : null}
      {message ? <p className="emOk" role="status">{message}</p> : null}
      <section className="emCard">
        <div className="emCardHead">
          <h2>Carrinhos da loja</h2>
          {shopify && canEdit && <button className="ds-button" type="button" disabled={!!busy}
            onClick={() => void run("import", async () => {
              const result = await importShopifyCarts();
              await load();
              setCartStatus("todos");
              setMessage(`${result.imported} importados para revisão · ${result.existing} já cadastrados.`);
            })}>{busy === "import" ? "Importando…" : "Sincronizar loja"}</button>}
          
        </div>
        <label className="emField">Filtrar por situação
          <select value={cartStatus} onChange={event => setCartStatus(event.target.value as CartStatus | "todos")}>
            <option value="todos">Todas as situações</option>
            {Object.entries(CART_STATUS_LABEL).map(([status, label]) => <option key={status} value={status}>{label}</option>)}
          </select>
        </label>
        {data.recent.length === 0 ? <p className="emEmpty">Nenhum carrinho abandonado nos últimos 30 dias{settings.webhooks_registered_at ? "" : " (o aviso de checkout ainda não foi ligado)"}.</p> : (
          visibleCarts.length === 0 ? <p className="emEmpty">Nenhum carrinho recente nesta situação.</p> :
          <div className="emTableWrap">
            <table className="emTable">
              <thead><tr><th>Cliente / data</th><th>Produtos</th><th>Link</th><th>Valor</th><th>Último contato</th><th>Situação</th><th>Ação</th></tr></thead>
              <tbody>
                {visibleCarts.map((c) => (
                  <tr key={c.checkout_id}>
                    <td>{canEdit && <div><strong>{c.customer_name || "Nome não informado"}</strong><div>{c.phone || "Sem telefone"}</div><div>{c.email || "Sem e-mail"}</div><small>{c.accepts_marketing ? "Marketing autorizado no checkout" : "Consentimento não informado no checkout"}</small></div>}<small>{c.created_at ? formatDateTimeSaoPaulo(c.created_at) : "—"}</small></td>
                    <td>{c.products?.length ? c.products.map((p, i) => <div key={i}>{p.quantity} × {p.title || "Produto sem nome"}</div>) : c.first_item || "Produtos não informados"}</td>
                    <td>{c.recovery_url ? <div><a href={c.recovery_url} target="_blank" rel="noopener noreferrer">Abrir carrinho</a><div><button type="button" className="ds-button" onClick={() => void run("copy", async () => { await navigator.clipboard.writeText(c.recovery_url || ""); setMessage("Link copiado."); })}>Copiar link</button></div></div> : "Link indisponível"}</td>
                    <td>{money(c.value)}</td>
                    <td>{c.last_touch ? <div><strong>{c.last_touch.channel === "email" ? "E-mail" : "WhatsApp"} · {TOUCH_LABEL[c.last_touch.status]}</strong>{c.last_touch.reason && <div>{c.last_touch.reason}</div>}<small>{formatDateTimeSaoPaulo(c.last_touch.at)}</small>{!!c.history?.length && <details><summary>Histórico ({c.history.length})</summary>{c.history.map((h, i) => <div key={i}><strong>{h.channel === "whatsapp" ? "WhatsApp" : "E-mail"} · {TOUCH_LABEL[h.status] || h.status}</strong><div>{formatDateTimeSaoPaulo(h.at)}</div>{h.reason && <div>{h.reason}</div>}{h.provider_id && <small title={h.provider_id}>ID: {h.provider_id}</small>}</div>)}</details>}</div> : "Nenhuma tentativa registrada"}</td>
                    <td><span className={`emPill is-${c.status}`}>{CART_STATUS_LABEL[c.status]}</span>{c.recovered_value ? <small> {money(c.recovered_value)}</small> : null}</td>
                    <td>{canEdit && c.status === "pausado" && !c.steps_done ? <><button type="button" className="ds-button is-primary" disabled={!!busy || !c.phone || !c.recovery_url || data.simulated.whatsapp} onClick={() => {
                      if (!settings.whatsapp_template || !settings.whatsapp_variables.includes("link")) { setConfigOpen(true); setError("Selecione o template de WhatsApp e a variável do link do carrinho."); return; }
                      if (!window.confirm("Enviar agora o template "+settings.whatsapp_template+" com o link individual deste carrinho?")) return;
                      void run("recover-now", async () => { const out = await recoverCartNow(String(c.checkout_id)); await load(); if (out.status === "enviado") setMessage("Envio aceito pela Meta. Entrega ainda não confirmada."); else setError("Envio não confirmado: "+(out.reason || out.status)); });
                    }}>{busy === "recover-now" ? "Aguarde…" : "Enviar WhatsApp"}</button>{!c.phone || !c.recovery_url || data.simulated.whatsapp ? <div className="emMuted">{!c.phone ? "Sem telefone. " : ""}{!c.recovery_url ? "Sem link. " : ""}{data.simulated.whatsapp ? "Envio real desativado." : ""}</div> : null}</> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <div hidden={!configOpen}>
      {!shopify ? <section className="emCard emInbound" aria-label="Ligar a loja">
        <h2>Ligar a loja{data.provider ? ` (${data.provider === "fbits" ? "Wake/FBITS" : data.provider})` : ""}</h2>
        <p className="emMuted">Funciona com qualquer plataforma: Wake/FBITS, Nuvemshop, VTEX, Tray, WooCommerce, Loja Integrada ou uma automação (Zapier, Make, n8n).
          Cadastre este endereço no webhook de carrinho abandonado da loja. Quando a pessoa compra, mande o mesmo carrinho com <code>order_id</code> para fechar.</p>
        {data.inbound_url ? <div className="emInboundUrl"><code>{data.inbound_url}</code>
          <button type="button" className="ds-button" onClick={() => { void navigator.clipboard?.writeText(data.inbound_url || ""); setMessage("Endereço copiado."); }}>Copiar</button></div>
          : <p className="emError">O servidor ainda não tem a chave para gerar o endereço (TOKEN_ENCRYPTION_KEY).</p>}
        <details><summary>Formato aceito (JSON)</summary>
          <pre>{`{ "cart_id": "991", "email": "ana@exemplo.com", "telefone": "11999990000", "nome": "Ana",
  "itens": [{ "nome": "Malbec", "quantidade": 2, "preco": 89.9 }],
  "valor_total": 179.8, "link": "https://sualoja.com.br/carrinho/991",
  "aceita_marketing": true, "criado_em": "2026-11-12T10:00:00-03:00" }`}</pre>
          <p className="emMuted">Nomes em inglês também valem (id, email, phone, items, total, checkout_url, created_at). Quem já comprou na loja (pedido sincronizado) não recebe nada.</p>
        </details>
      </section> : null}

      <div className="emEditorGrid">
        <div className="emEditorForm">
          <section className="emCard">
            <header className="emCardHead">
              <div>
                <h2>Sequência de recuperação</h2>
                <p className="emMuted">Contado a partir do abandono. Antes de cada passo o MUGOVERSO confere se a pessoa já comprou.</p>
              </div>
              <label className="emSwitch">
                <input type="checkbox" checked={settings.enabled} disabled={!canEdit} onChange={(e) => change({ enabled: e.target.checked })} />
                <span>{settings.enabled ? "Ligada" : "Desligada"}</span>
              </label>
            </header>
            <ol className="emSteps">
              {settings.steps.map((step, index) => (
                <li key={index} className="emStep">
                  <span className="emStepIcon" aria-hidden="true">{step.channel === "email" ? <Mail size={16} /> : <MessageCircle size={16} />}</span>
                  <select aria-label={`Canal do passo ${index + 1}`} value={step.channel} disabled={!canEdit}
                    onChange={(e) => setStep(index, { channel: e.target.value as CartStep["channel"] })}>
                    <option value="email">E-mail</option>
                    <option value="whatsapp">WhatsApp</option>
                  </select>
                  <span className="emMuted">depois de</span>
                  <select aria-label={`Tempo do passo ${index + 1}`} value={step.delay_minutes} disabled={!canEdit}
                    onChange={(e) => setStep(index, { delay_minutes: Number(e.target.value) })}>
                    {DELAYS.map((d) => <option key={d} value={d}>{delayLabel(d)}</option>)}
                  </select>
                  {canEdit ? <button type="button" className="emIconBtn" aria-label="Remover passo"
                    onClick={() => change({ steps: settings.steps.filter((_, i) => i !== index) })}><Trash2 size={14} /></button> : null}
                </li>
              ))}
            </ol>
            {canEdit && settings.steps.length < 5 ? (
              <button type="button" className="emChip" onClick={() => {
                const last = settings.steps[settings.steps.length - 1]?.delay_minutes || 60;
                change({ steps: [...settings.steps, { channel: "whatsapp", delay_minutes: DELAYS.find((d) => d > last) || 10080 }] });
              }}><Plus size={13} aria-hidden="true" /> Passo</button>
            ) : null}
            <p className="emHint">Instagram não entra: a Meta só deixa a marca mandar Direct para quem escreveu nas últimas 24 h, e o checkout não traz o @ da pessoa.</p>
          </section>

          {hasWa && !canAutoSendWa ? <p className="emNotice" role="status">Modelos desta marca disponíveis para consulta, mas a recuperação automática ainda não envia pelo CRM próprio. O WhatsApp ficará em modo de simulação até integrar esse transmissor.</p> : null}
        {hasWa ? (
            <section className="emCard">
              <h3>WhatsApp — canal principal</h3>
              {waError ? <p className="emError" role="alert">Não foi possível carregar os templates do WhatsApp.</p>
                : !wa ? <p className="emMuted">Carregando templates do WhatsApp…</p>
                : approved.length === 0 ? <p className="emNotice">Nenhum template aprovado foi encontrado para esta marca.</p> : null}
              {wa?.provider === "none" && !wa.numbers.some((n) => n.status === "active") ? (
                <p className="emNotice">Esta marca ainda não tem número de WhatsApp ligado ao MUGOVERSO (Integrações → WhatsApp). Sem ele, o passo de WhatsApp é pulado.</p>
              ) : null}
              <label className="emField"><span>Template aprovado pela Meta</span>
                <select value={settings.whatsapp_template || ""} disabled={!canEdit || approved.length === 0}
                  onChange={(e) => {
                    const t = approved.find((x) => x.name === e.target.value);
                    change({ whatsapp_template: e.target.value || null, whatsapp_language: t?.language || "pt_BR" });
                  }}>
                  <option value="">Escolha…</option>
                  {approved.map((t) => <option key={`${t.name}:${t.language}`} value={t.name}>{t.name} ({t.category.toLowerCase()})</option>)}
                </select></label>
              {chosen ? <blockquote className="emTemplateBody">{chosen.body}</blockquote> : null}
              <div className="emField"><span>O que vai em cada variável do template, na ordem</span>
                <div className="emVarRow">
                  {settings.whatsapp_variables.map((v, i) => (
                    <select key={i} aria-label={`Variável ${i + 1}`} value={v} disabled={!canEdit}
                      onChange={(e) => change({ whatsapp_variables: settings.whatsapp_variables.map((x, j) => (j === i ? e.target.value as typeof v : x)) })}>
                      {WA_VARS.map((o) => <option key={o.id} value={o.id}>{`{{${i + 1}}}`} {o.label}</option>)}
                    </select>
                  ))}
                  {canEdit && settings.whatsapp_variables.length < 4 ? (
                    <button type="button" className="emChip" onClick={() => change({ whatsapp_variables: [...settings.whatsapp_variables, "link"] })}>+ variável</button>
                  ) : null}
                  {canEdit && settings.whatsapp_variables.length ? (
                    <button type="button" className="emChip" onClick={() => change({ whatsapp_variables: settings.whatsapp_variables.slice(0, -1) })}>− variável</button>
                  ) : null}
                </div>
                {chosen && chosen.variables !== settings.whatsapp_variables.length ? (
                  <small className="emWarn">O template tem {chosen.variables} variável(is); aqui estão {settings.whatsapp_variables.length}.</small>
                ) : null}
              </div>
              <label className="emField"><span>Quem recebe</span>
                <select value={settings.whatsapp_consent} disabled={!canEdit} onChange={(e) => change({ whatsapp_consent: e.target.value as CartSettings["whatsapp_consent"] })}>
                  <option value="consentimento">Só quem aceitou receber marketing no checkout</option>
                  <option value="consentimento_ou_conversa">Também quem já conversou com a marca no WhatsApp</option>
                  <option value="todos">Todos com telefone (risco de bloqueio e queda de qualidade do número)</option>
                </select></label>
            </section>
          ) : null}

          {hasEmail ? (
            <section className="emCard">
              <button type="button" className="ds-button" aria-expanded={emailOpen} onClick={() => setEmailOpen(!emailOpen)}>{emailOpen ? "Recolher e-mail" : "Configurar e-mail"}</button>
              <div hidden={!emailOpen}>
              <label className="emField"><span>Assunto</span>
                <input value={settings.email_subject} disabled={!canEdit} onChange={(e) => change({ email_subject: e.target.value })} /></label>
              <label className="emField"><span>Quem recebe</span>
                <select value={settings.email_consent} disabled={!canEdit} onChange={(e) => change({ email_consent: e.target.value as CartSettings["email_consent"] })}>
                  <option value="todos">Todos que deixaram o e-mail no checkout (lembrete, com descadastro)</option>
                  <option value="consentimento">Só quem aceitou receber marketing</option>
                </select></label>
              <div className="emCardHead">
                <span className="emMuted">Conteúdo</span>
                <div className="ds-segmented" role="group" aria-label="Modo do e-mail do carrinho">
                  <button type="button" aria-pressed={!usingHtml} disabled={!canEdit} onClick={() => { setHtmlMode(false); change({ email_custom_html: null }); }}>Blocos</button>
                  <button type="button" aria-pressed={usingHtml} disabled={!canEdit} onClick={() => setHtmlMode(true)}>HTML próprio</button>
                </div>
              </div>
              {usingHtml ? (
                <HtmlInput value={settings.email_custom_html || ""} disabled={!canEdit} report={report}
                  hint={`Variáveis: ${CART_VARIABLE_HINT} · {{produtos}} insere os itens do carrinho`}
                  onChange={(email_custom_html) => change({ email_custom_html })} />
              ) : (
                <>
                  <p className="emHint">Variáveis: {CART_VARIABLE_HINT}</p>
                  <BlockEditor design={settings.email_design} allowProducts disabled={!canEdit} onChange={(email_design) => change({ email_design })} />
                </>
              )}
              </div>
            </section>
          ) : null}


          {canEdit ? (
            <div className="emActions">
              {shopify ? <button type="button" className="ds-button" disabled={!!busy}
                onClick={() => void run("hooks", async () => {
                  const out = await registerCartWebhooks();
                  setMessage(out.failed.length ? `A Shopify recusou: ${out.failed.map((f) => f.topic).join(", ")}.` : "Aviso de checkout ligado na Shopify.");
                  await load();
                })}>{busy === "hooks" ? "Ligando…" : settings.webhooks_registered_at ? "Religar aviso de checkout" : "Ligar aviso de checkout na Shopify"}</button> : null}
              <button type="button" className="ds-button is-primary" disabled={!!busy}
                onClick={() => void run("save", async () => { await saveCartSettings(settings); await load(); setMessage("Recuperação de carrinho salva."); })}>
                {busy === "save" ? "Salvando…" : settings.enabled ? "Salvar e ativar automação" : "Salvar configurações"}</button>
            </div>
          ) : null}
        </div>

        {hasEmail && emailOpen ? (
          <EmailPreview deps={[settings.email_design, settings.email_subject, usingHtml ? settings.email_custom_html : null]} onReport={setReport}
            load={() => previewCartEmail(settings.email_design, settings.email_subject, usingHtml ? settings.email_custom_html : null)} />
        ) : <div />}
      </div>

      </div>
    </div>
  );
}
