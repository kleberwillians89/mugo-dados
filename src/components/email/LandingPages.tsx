import { useEffect, useRef, useState, type FormEvent } from "react";
import { http, publicLandingUrl } from "../../app/api";
import "./landingPages.css";
import LandingBlockEditor from "./LandingBlockEditor";
import { landingBlock, renderLandingBlocks, type LandingBlock } from "./landingBlocks";

type Content = { blocks?: LandingBlock[] | null; campaign: string; html: string; whatsapp: string; whatsapp_message: string; pix: string };
type PageSummary = { id: string; name: string; active: boolean };
type LandingPage = PageSummary & { landing_page: Content };
type Metric = { metric: "visits" | "whatsapp" | "pix"; total: number };
type Draft = Content & { name: string; active: boolean };
const EMPTY: Draft = { name: "", campaign: "", html: "", whatsapp: "", whatsapp_message: "", pix: "", active: false };
const BLOCKS = [
  { marker: "{{formulario}}", label: "Inserir formulário" },
  { marker: "{{whatsapp}}", label: "Inserir WhatsApp" },
  { marker: "{{pix}}", label: "Inserir Pix" },
];

export default function LandingPages({ clientId, canEdit, onUseForCampaign }: {
  clientId: string;
  canEdit: boolean;
  onUseForCampaign: (landing: { url: string; campaign: string }) => void;
}) {
  const [pages, setPages] = useState<PageSummary[]>([]);
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState("");
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [preview, setPreview] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [mobile, setMobile] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const editor = useRef<HTMLTextAreaElement>(null);
  const path = "/api/relationship/landing-pages";
  const query = `?client_id=${encodeURIComponent(clientId)}`;

  useEffect(() => {
    if (!clientId) return;
    const controller = new AbortController();
    void http<{ pages: PageSummary[] }>(path + query, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setPages(result.pages); })
      .catch((err: unknown) => { if (!controller.signal.aborted) setError(String(err)); });
    return () => controller.abort();
  }, [clientId, query]);

  const [savedCampaign, setSavedCampaign] = useState("");
  const published = pages.some(page => page.id === selected && page.active);

  function start(blocks: LandingBlock[] | null) {
    setSelected("");
    setDraft({ ...EMPTY, blocks, html: blocks ? renderLandingBlocks(blocks) : "" });
    setMetrics([]);
    setError("");
    setNotice("");
    setPreview("");
    setPreviewError("");
    setEditing(true);
  }

  function change<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft(previous => ({ ...previous, [key]: value }));
  }

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try { await work(); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }

  function load(id: string) {
    return run(async () => {
      const { page, metrics } = await http<{ page: LandingPage; metrics: Metric[] }>(`${path}/${id}${query}`);
      setSelected(id);
      setSavedCampaign(page.landing_page.campaign);
      setDraft({ ...page.landing_page, name: page.name, active: page.active });
      setMetrics(metrics);
        setPreview("");
      setPreviewError("");
      setEditing(true);
    });
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
    const active = action === "publish" || (published && action !== "unpublish");
    void run(async () => {
      const { page } = await http<{ page: LandingPage }>(`${path}${selected ? `/${selected}` : ""}${query}`, {
        method: selected ? "PUT" : "POST",
        body: JSON.stringify({ ...draft, active }),
      });
      setSelected(page.id);
      setSavedCampaign(page.landing_page.campaign);
      setDraft({ ...page.landing_page, active: page.active, name: page.name });
      setPages(current => [page, ...current.filter(item => item.id !== page.id)]);
      setNotice(page.active ? "Página publicada." : "Rascunho salvo.");
    });
  }

  useEffect(() => {
    if (!editing || !canEdit || !clientId || !draft.html.trim() || draft.blocks?.length === 0) return;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => {
      setPreviewError("");
      void http<{ html: string }>(`${path}/preview${query}`, {
        method: "POST",
        signal: controller.signal,
        body: JSON.stringify({ ...draft, name: draft.name.trim() || "Prévia", campaign: "previa" }),
      }).then(result => {
        if (!controller.signal.aborted) setPreview(result.html);
      }).catch((err: unknown) => {
        if (!controller.signal.aborted) setPreviewError(err instanceof Error ? err.message : "Prévia indisponível.");
      });
    }, 350);
    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [canEdit, clientId, draft, editing, query]);

  function insert(marker: string) {
    const field = editor.current;
    const start = field?.selectionStart ?? draft.html.length;
    const end = field?.selectionEnd ?? start;
    change("html", draft.html.slice(0, start) + marker + draft.html.slice(end));
    requestAnimationFrame(() => {
      field?.focus();
      field?.setSelectionRange(start + marker.length, start + marker.length);
    });
  }

  async function upload(file?: File) {
    if (!file) return;
    await run(async () => {
      if (!/\.html?$/i.test(file.name) || file.size > 300_000) {
        throw new Error("Selecione um arquivo HTML de até 300 KB.");
      }
      change("html", await file.text());
    });
  }

  function copy(publicUrl: string) {
    return run(async () => {
      await navigator.clipboard.writeText(publicUrl);
      setNotice("Link copiado.");
    });
  }

  const selectedPage = pages.find(page => page.id === selected);
  const total = (metric: Metric["metric"]) => metrics.filter(row => row.metric === metric).reduce((sum, row) => sum + Number(row.total), 0);

  return <section className="emCapturePanel mugoLandingPages" aria-label="Landing pages">
    <header className="emCapturePanelHead">
      <h2>Landing pages</h2>
      <p>Publique uma página para a campanha e receba os cadastros em Captação.</p>
    </header>
    {error && <p className="studioError" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {canEdit && <div className="mugoLandingActions">
      <button className="ds-button" type="button" disabled={busy} onClick={() => start([
        landingBlock("title", "Conheça nossa oferta"), landingBlock("text", "Conte o que o visitante vai encontrar."), landingBlock("form"),
      ])}>Criar com blocos</button>
      <button className="ds-button" type="button" disabled={busy} onClick={() => start([])}>Começar em branco</button>
      <button className="ds-button" type="button" disabled={busy} onClick={() => start(null)}>Importar HTML</button>

    </div>}
    {pages.length > 0 && <ul className="mugoLandingList">
      {pages.map(page => <li key={page.id}>
        <strong>{page.name}</strong><span>{page.active ? "Publicada" : "Rascunho"}</span>
        {canEdit && <button className="ds-button" type="button" disabled={busy} onClick={() => void load(page.id)}>Editar</button>}
        {page.active && <a href={publicLandingUrl(page.id)} target="_blank" rel="noreferrer">Abrir página</a>}
      </li>)}
    </ul>}
    {canEdit && editing && <form className="mugoLandingLayout" onSubmit={save}>
      <div className="mugoLandingForm">
        <div className="mugoLandingFields">
          <label>Nome da página<input required maxLength={100} value={draft.name} onChange={event => {
            const name = event.target.value;
            const slug = (value: string) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
            setDraft(previous => ({ ...previous, name, campaign: !selected && (!previous.campaign || previous.campaign === slug(previous.name)) ? slug(name) : previous.campaign }));
          }} /></label>
          <label>Identificador da campanha<input required pattern="[a-z0-9_\-]{2,80}" maxLength={80} value={draft.campaign} onChange={event => change("campaign", event.target.value)} /></label>
        </div>
        {draft.blocks ? <LandingBlockEditor blocks={draft.blocks} disabled={busy} onChange={blocks => {
          setDraft(previous => ({ ...previous, blocks, html: renderLandingBlocks(blocks) }));
        }} /> : <div className="mugoLandingForm">
        <label>Arquivo HTML<input type="file" accept=".html,.htm,text/html" disabled={busy}
          onChange={event => { void upload(event.target.files?.[0]); event.target.value = ""; }} /></label>
        <p>Use CSS no próprio HTML e URLs HTTPS para imagens. Os scripts do arquivo ficam desativados.</p>
        <div className="mugoLandingActions">
          {BLOCKS.map(block => <button key={block.marker} className="ds-button" type="button" onClick={() => insert(block.marker)}>{block.label}</button>)}
        </div>
        <label>Código HTML<textarea ref={editor} required rows={12} maxLength={300_000} spellCheck={false} value={draft.html} onChange={event => change("html", event.target.value)} /></label>
        </div>}
        {draft.html.includes("{{whatsapp}}") && <div className="mugoLandingFields">
          <label>Número do WhatsApp com DDI<input type="tel" placeholder="+5511999999999" value={draft.whatsapp} onChange={event => change("whatsapp", event.target.value)} /></label>
          <label>Mensagem inicial<input maxLength={500} value={draft.whatsapp_message} onChange={event => change("whatsapp_message", event.target.value)} /></label>
        </div>}
        {draft.html.includes("{{pix}}") && <label>Pix Copia e Cola<textarea rows={2} maxLength={1000} value={draft.pix} onChange={event => change("pix", event.target.value)} /></label>}
        <div className="mugoLandingActions">
          <button className="ds-button" type="submit" disabled={busy || (!published && draft.blocks?.length === 0)} value={published ? "publish" : "draft"}>{published ? "Atualizar publicação" : "Salvar rascunho"}</button>
          {!published && <button className="ds-button" type="submit" disabled={busy || draft.blocks?.length === 0} value="publish">Publicar</button>}
          {published && <button className="ds-button" type="submit" disabled={busy} value="unpublish">Tirar do ar</button>}
          {published && <button className="ds-button" type="button" disabled={busy} onClick={() => void copy(publicLandingUrl(selected))}>Copiar link</button>}
        </div>
        {published && <button className="ds-button" type="button" onClick={() => {
          onUseForCampaign({ url: publicLandingUrl(selected), campaign: savedCampaign });
          setNotice("Página selecionada para gerar links de campanha abaixo.");
        }}>Gerar links de campanha</button>}
        {selectedPage && <p>Visitas registradas <strong>{total("visits")}</strong> · Cliques no WhatsApp <strong>{total("whatsapp")}</strong> · Cópias de Pix <strong>{total("pix")}</strong></p>}
      </div>
      <aside className="mugoLandingPreview" aria-label="Prévia da página">
        <h3>Prévia da página</h3>
        <div className="mugoLandingActions">
          <button className="ds-button" type="button" aria-pressed={!mobile} onClick={() => setMobile(false)}>Desktop</button>
          <button className="ds-button" type="button" aria-pressed={mobile} onClick={() => setMobile(true)}>Celular</button>
        </div>
        {previewError && <p role="status">{previewError}</p>}
        {!draft.html.trim() || draft.blocks?.length === 0
          ? <p>Adicione um bloco ou importe HTML para ver a página aqui.</p>
          : preview
            ? <iframe title="Prévia da landing page" sandbox="" srcDoc={preview} className={mobile ? "is-mobile" : ""} />
            : !previewError && <p role="status">Carregando prévia…</p>}
      </aside>
    </form>}
  </section>;
}
