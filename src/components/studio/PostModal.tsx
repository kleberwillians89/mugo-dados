import { CalendarDays, ShoppingBag, TrendingUp, TriangleAlert, Zap } from "lucide-react";
import { importArt, uploadArt } from "../../app/artUpload";
import TikTokDirectPost from "./TikTokDirectPost";
import PostReferences from "./PostReferences";
import PostReview from "./PostReview";
import { useEffect, useRef, useState, type CSSProperties, type FormEvent, type PointerEvent } from "react";
import { AUTO_PUBLISH_CHANNELS, STUDIO_CHANNELS, STUDIO_FORMATS, STUDIO_STATUS, localParts, type CalendarItem, type StudioChannel, type StudioFormat, type StudioStatus } from "../../app/studio";
import { PLATFORM_FORMATS } from "../../app/contentOps";
import type { PostDraft } from "../../app/studioCalendar";
import { getActiveClientName } from "../../app/activeClient";
import AiAssist from "./AiAssist";
import BriefingPanel, { BriefingAssignment } from "./BriefingPanel";
import CreativeDirection from "./CreativeDirection";
import PostComments from "./PostComments";
import ArtLink from "./ArtLink";
import ArtFiles from "./ArtFiles";
import ItemHistory from "./ItemHistory";
import Collaborators from "./Collaborators";
import ProductTags from "./ProductTags";
import ReelsOptions from "./ReelsOptions";
import ReelsMusicPicker from "./ReelsMusicPicker";
import { frameSrc } from "./reelsOptions.helpers";
import AiSuggestionCard from "./AiSuggestionCard";
import { ART_URL_MAX_LENGTH, artList, artSlides, isDriveFolder } from "../../app/artLinks";
import ArtCarousel from "./ArtCarousel";

const PUBLISHER_URL = "https://business.facebook.com/latest/composer";
const VERTICAL: StudioFormat[] = ["reels", "stories", "video"];

type Props = {
  item: CalendarItem | null;          // null = nova pauta
  initial: PostDraft;
  handle: string;
  pillars: string[];
  canManage: boolean;
  busy: boolean;
  error: string | null;
  onClose: () => void;
  onSave: (draft: PostDraft) => Promise<boolean>;
  onStatus: (status: StudioStatus, note?: string) => Promise<void>;
  onDelete: () => Promise<void>;
  /** Cliente: edita texto e data, aprova ou pede ajuste; formato, pilar, IA, publicar e excluir ficam com a Mugô. */
  clientMode?: boolean;
  /** Troca a arte da pauta (ordem = slides). */
  /** Equipe: abre o envio ao cliente já com esta pauta (link de aprovação + WhatsApp oficial). */
  onSendForApproval?: () => void;
  /** Equipe: valida o agendamento de um post aprovado, na data e horário do post. */
  onConfirmSchedule?: (now?: boolean) => Promise<void>;
  /** Equipe: depois de corrigir o link da arte, devolve a pauta para a fila de publicação. */
  onRetryPublish?: () => Promise<void>;
  /** Business Suite já na Página desta marca (vem da conexão do Instagram). */
  publisherUrl?: string;
  /** Equipe: o post mudou fora do formulário (ex.: aplicou a sugestão da IA). */
  onItemChange?: (item: CalendarItem) => void;
};

/** Prévia no formato de um post do Instagram + painel de edição e aprovação. */
export default function PostModal({ item, initial, handle, canManage, busy, error, onClose, onSave, onStatus, onDelete, clientMode = false, onSendForApproval, onConfirmSchedule, onRetryPublish, publisherUrl, onItemChange }: Props) {
  const [draft, setDraft] = useState<PostDraft>(initial);
  const [dragArt, setDragArt] = useState(false);
  const [ratio, setRatio] = useState<number | null>(null);
  const [linkInput, setLinkInput] = useState("");
  const [importing, setImporting] = useState<number | null>(null);
  const [importNote, setImportNote] = useState<string | null>(null);
  const [captionOpen, setCaptionOpen] = useState(false);
  const [rejectNote, setRejectNote] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [shareCopied, setShareCopied] = useState(false);
  // Arte do Drive (ou link de imagem) vira a imagem grande da prévia; se não carregar, volta a capa com o gancho.
  const [artFailed, setArtFailed] = useState<string | null>(null);
  const [uploading, setUploading] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  // Reels: prévia como aparece na aba Reels ou na grade do perfil, com as áreas que o app cobre.
  const [reelsView, setReelsView] = useState<"reels" | "grade">("reels");
  const [showSafe, setShowSafe] = useState(false);
  const stickerPointer = useRef<number | null>(null);
  const slides = artSlides(draft.art_url);
  const folderLink = artList(draft.art_url).some(isDriveFolder);
  const art = slides.length && slides[0] !== artFailed ? slides : null;
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) onClose(); };
    window.addEventListener("keydown", onKey);
    dialogRef.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const vertical = VERTICAL.includes(draft.format);
  const channel: StudioChannel = draft.channel || "instagram";
  const isReels = draft.format === "reels" && channel === "instagram";
  const firstArt = artList(draft.art_url)[0] || "";
  const reelsVideo = /\.(mp4|mov)$/i.test(firstArt.split("?")[0]) ? firstArt : null;
  const reelsOpts = draft.reels_options || {};
  const coverImage = reelsOpts.cover_mode === "image" && reelsOpts.cover_url ? reelsOpts.cover_url : null;
  const channelLabel = STUDIO_CHANNELS[channel];
  // Stories com sticker nativo exigem publicação manual no Instagram, sem fallback automático silencioso.
  const interactiveStory = channel === "instagram" && draft.format === "stories" && Boolean(reelsOpts.story_sticker);
  const storyLines = (reelsOpts.story_instruction || "").split("\n").map((line) => line.trim()).filter(Boolean);
  const storyQuestion = storyLines[0] || (reelsOpts.story_sticker === "poll" ? "Sua pergunta aqui" : "Interação do Story");
  const storyOptions = storyLines.slice(1, 5);
  const stickerPosition = reelsOpts.story_sticker_position || { x: 50, y: 50 };
  const stickerScale = Math.max(60, Math.min(140, reelsOpts.story_sticker_scale ?? 100));
  const stickerScaleFactor = stickerScale / 100;
  const setStickerScale = (scale: number) => setDraft((current) => ({
    ...current,
    reels_options: { ...(current.reels_options || {}), story_sticker_scale: Math.max(60, Math.min(140, Math.round(scale))) },
  }));
  const placeSticker = (x: number, y: number) => {
    setDraft((current) => ({
      ...current,
      reels_options: {
        ...(current.reels_options || {}),
        story_sticker_position: { x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 },
      },
    }));
  };
  const moveSticker = (e: PointerEvent<HTMLDivElement>) => {
    if (stickerPointer.current !== e.pointerId) return;
    const card = e.currentTarget;
    const frame = card.parentElement;
    if (!frame) return;
    const rect = frame.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const scale = Math.max(0.6, Math.min(1.4, Number(card.dataset.scale || 1)));
    const halfWidth = card.offsetWidth * scale / 2;
    const halfHeight = card.offsetHeight * scale / 2;
    const x = Math.min(rect.width - halfWidth, Math.max(halfWidth, e.clientX - rect.left));
    const y = Math.min(rect.height - halfHeight, Math.max(halfHeight, e.clientY - rect.top));
    placeSticker((x / rect.width) * 100, (y / rect.height) * 100);
  };
  const autoPublish = AUTO_PUBLISH_CHANNELS.includes(channel) && !interactiveStory;
  const destinations = draft.destinations || [];
  const incompatible = destinations.filter((target) => !PLATFORM_FORMATS[target.channel].includes(target.format || draft.format));
  const formatsFor = PLATFORM_FORMATS[channel] || (Object.keys(STUDIO_FORMATS) as StudioFormat[]);
  const when = draft.date ? localParts(`${draft.date}T${draft.time || "12:00"}:00-03:00`) : null;
  const caption = draft.caption_draft || "";
  const shortCaption = caption.length > 125 && !captionOpen ? `${caption.slice(0, 125).trimEnd()}…` : caption;
  const signals = item?.signals;

  const set = (patch: Partial<PostDraft>) => setDraft((d) => ({ ...d, ...patch }));
  /** Traz a arte de um link do Drive/Canva. index = troca o link existente nessa posição; sem index = acrescenta no fim. */
  async function bringFromLink(url: string, index?: number) {
    if (!url.trim() || uploading || importing !== null) return;
    setUploadError(null); setImportNote(null); setImporting(index ?? -1);
    try {
      const out = await importArt(item?.id || null, url);
      setDraft((d) => {
        const list = artList(d.art_url);
        if (index !== undefined && index >= 0 && index < list.length) list[index] = out.public_url; else list.push(out.public_url);
        return { ...d, art_url: list.slice(0, 12).join("\n") };
      });
      if (index === undefined) setLinkInput("");
      setImportNote(out.note);
    } catch (cause) { setUploadError(cause instanceof Error ? cause.message : "Não foi possível trazer a arte do link."); }
    finally { setImporting(null); }
  }

  /** Sobe a arte (antes ou depois de a pauta existir) e acrescenta os links na ordem dos slides. */
  async function sendArt(files: File[]) {
    if (!files.length || uploading) return;
    setUploadError(null);
    try {
      const links: string[] = [];
      for (const [i, file] of files.entries()) { setUploading(`Enviando ${i + 1} de ${files.length}…`); links.push(await uploadArt(item?.id || null, file)); }
      setDraft((d) => ({ ...d, art_url: [...artList(d.art_url), ...links].slice(0, 12).join("\n") }));
    } catch (cause) { setUploadError(cause instanceof Error ? cause.message : "Não foi possível enviar a arte."); }
    finally { setUploading(null); }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (incompatible.length) return;
    // Mantém o título automático quando a pauta é salva sem nome.
    const firstLine = (draft.caption_draft || "").split("\n").map((l) => l.trim()).find(Boolean) || "";
    const title = draft.title?.trim() || (firstLine ? firstLine.slice(0, 80) : `${STUDIO_FORMATS[draft.format]} de ${draft.date.split("-").reverse().slice(0, 2).join("/")}`);
    if (await onSave({ ...draft, title }) && !item) onClose();
  }

  async function copyCaption() {
    try { await navigator.clipboard.writeText(draft.caption_draft || draft.title); setCopied(true); window.setTimeout(() => setCopied(false), 2500); }
    catch { /* o texto continua visível para copiar à mão */ }
  }

  // Cliente revisando uma peça: tela enxuta (celular, legenda, comentário, Aprovar / Pedir ajuste).
  if (clientMode && item) {
    return <PostReview item={item} handle={handle} busy={busy} error={error} onClose={onClose} onDecide={(status, note) => onStatus(status, note)} />;
  }

  return <div className="postModalBackdrop" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}>
    <div className="postModal" role="dialog" aria-modal="true" aria-label={item ? item.title : "Nova pauta"} tabIndex={-1} ref={dialogRef}>
      <button type="button" className="postModalClose" aria-label="Fechar" onClick={onClose} disabled={busy}>×</button>

      <section className={channel === "tiktok" ? "igPreview postPreviewTikTok" : "igPreview"} aria-label="Prévia do post">
        <header className="igHeader"><span className="igAvatar">{handle.slice(1, 3).toUpperCase()}</span>
          <div><strong>{handle.slice(1)}{draft.collaborators?.length && draft.format !== "stories" ? <> e {draft.collaborators.length === 1 ? draft.collaborators[0] : `${draft.collaborators.length} outros`}</> : null}</strong>{reelsOpts.music && channel === "instagram" ? <small>♫ {[reelsOpts.music.title, reelsOpts.music.artist].filter(Boolean).join(" · ") || "Música escolhida"}</small> : draft.format === "reels" ? <small>Áudio original</small> : null}</div><span className="igDots">•••</span></header>
        {isReels && reelsView === "grade" ? <div className="reelsGrid" aria-label="Prévia na grade do perfil">
          <div className="is-new">{coverImage ? <img src={coverImage} alt="" />
            : reelsVideo ? <video src={frameSrc(reelsVideo, reelsOpts.thumb_offset_ms ?? 0)} preload="metadata" muted playsInline aria-hidden="true" />
            : <span>Capa</span>}</div>
          {Array.from({ length: 5 }, (_, i) => <div key={i} />)}
          <small>{reelsOpts.share_to_feed === false ? "“Mostrar também no Feed” está desligado: este Reels não entra na grade."
            : "Na grade do perfil o Instagram mostra o centro da capa."}</small>
        </div> : <div className={`igMedia ${vertical ? "is-vertical" : ""} is-${draft.format}${art ? " has-art" : ""}`}
          style={art && !vertical && ratio ? { aspectRatio: String(ratio) } : undefined}>
          <span className="igFormat">{STUDIO_FORMATS[draft.format]}</span>
          {art ? <ArtCarousel images={art} onBroken={() => setArtFailed(art[0])} onRatio={setRatio} />
            : folderLink ? <p className="igCover igCoverWarn">Link de <b>pasta</b> do Drive não mostra a arte.<small>Use o link de cada arquivo ou envie o arquivo aqui do lado.</small></p>
            : <p className="igCover">{isReels ? "Envie o vídeo do Reels" : "Envie a arte do post"}</p>}
          {draft.format === "carrossel" && !art ? <span className="igCarouselDots"><i className="on" /><i /><i /><i /></span> : null}
          {draft.product_tags?.length && draft.format !== "stories" ? <span className="igShopBadge" title="Produtos da loja marcados"><ShoppingBag className="uiGlyph" size={13} aria-hidden="true" /> {draft.product_tags.length}</span> : null}
          {isReels && showSafe ? <div className="reelsSafe" aria-hidden="true"><span>área da grade</span></div> : null}
          {interactiveStory ? <div className="storyStickerPreview" aria-label="Posição da prévia do sticker">
            <div className="storyStickerCard" role="button" tabIndex={canManage && !clientMode && !busy ? 0 : -1}
              aria-label="Mover sticker da prévia; arraste ou use as setas do teclado"
              data-scale={stickerScaleFactor}
              style={{ left: `${stickerPosition.x}%`, top: `${stickerPosition.y}%`, "--story-sticker-scale": stickerScaleFactor, ...(stickerScale > 100 ? { width: `min(${95 / stickerScaleFactor}%, 270px)` } : {}) } as CSSProperties}
              onPointerDown={(e) => {
                if (!canManage || clientMode || busy) return;
                stickerPointer.current = e.pointerId;
                e.currentTarget.setPointerCapture(e.pointerId);
                e.preventDefault();
              }}
              onPointerMove={moveSticker}
              onPointerUp={(e) => {
                if (stickerPointer.current !== e.pointerId) return;
                moveSticker(e);
                stickerPointer.current = null;
                if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
              }}
              onPointerCancel={() => { stickerPointer.current = null; }}
              onKeyDown={(e) => {
                if (!canManage || clientMode || busy) return;
                const delta = e.shiftKey ? 5 : 1;
                const dx = e.key === "ArrowRight" ? delta : e.key === "ArrowLeft" ? -delta : 0;
                const dy = e.key === "ArrowDown" ? delta : e.key === "ArrowUp" ? -delta : 0;
                if (!dx && !dy) return;
                e.preventDefault();
                placeSticker(Math.max(0, Math.min(100, stickerPosition.x + dx)),
                  Math.max(0, Math.min(100, stickerPosition.y + dy)));
              }}>
              {reelsOpts.story_sticker === "poll" ? <>
                <strong>{storyQuestion}</strong>
                {(storyOptions.length ? storyOptions.slice(0, 2) : ["Sim", "Não"]).map((option, index) => <span className="storyStickerOption" key={index}>{option}</span>)}
              </> : reelsOpts.story_sticker === "question" ? <>
                <strong>{storyQuestion}</strong><span className="storyStickerOption">Digite sua resposta...</span>
              </> : reelsOpts.story_sticker === "quiz" ? <>
                <strong>{storyQuestion}</strong>
                {(storyOptions.length ? storyOptions : ["Opção 1", "Opção 2", "Opção 3"]).map((option, index) => <span className="storyStickerOption" key={index}>{option}</span>)}
              </> : reelsOpts.story_sticker === "emoji_slider" ? <>
                <strong>{storyQuestion}</strong><span className="storyStickerOption">😍 ━━━━━●━━</span>
              </> : reelsOpts.story_sticker === "link" ? <>
                <strong>Visite o link</strong><span className="storyStickerOption">{storyQuestion}</span>
              </> : reelsOpts.story_sticker === "countdown" ? <>
                <strong>{storyQuestion}</strong><span className="storyStickerOption">00 : 00 : 00</span>
              </> : <><strong>♫ Música no Instagram</strong><span className="storyStickerOption">{storyQuestion}</span></>}
            </div>
          </div> : null}
        </div>}
        <div className="igActions" aria-hidden="true">
          <svg viewBox="0 0 24 24"><path d="M12 21s-7.5-4.6-9.6-9.2C1 8.6 3 5 6.4 5c2 0 3.4 1.1 4.1 2.4h3C14.2 6.1 15.6 5 17.6 5 21 5 23 8.6 21.6 11.8 19.5 16.4 12 21 12 21z" /></svg>
          <svg viewBox="0 0 24 24"><path d="M20.5 12a8.5 8.5 0 1 1-3.1-6.6L21 4l-1 4.1A8.4 8.4 0 0 1 20.5 12z" /></svg>
          <svg viewBox="0 0 24 24"><path d="M22 3 2 10.5l7.5 3L22 3zM9.5 13.5 12 21l10-18" /></svg>
          <svg className="igSave" viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4.5L6 21z" /></svg>
        </div>
        <div className="igCaption">
          <p><strong>{handle.slice(1)}</strong> {shortCaption || <em>Sem legenda ainda.</em>}
            {caption.length > 125 ? <button type="button" onClick={() => setCaptionOpen(!captionOpen)}>{captionOpen ? " menos" : " mais"}</button> : null}</p>
          {when ? <small>{when.weekday}, {when.label} · {when.time}</small> : null}
        </div>
        {isReels ? <div className="reelsPreviewBar">
          <div className="reelsSeg" role="group" aria-label="Ver a prévia como">
            <button type="button" className={reelsView === "reels" ? "is-on" : ""} aria-pressed={reelsView === "reels"} onClick={() => setReelsView("reels")}>Reels</button>
            <button type="button" className={reelsView === "grade" ? "is-on" : ""} aria-pressed={reelsView === "grade"} onClick={() => setReelsView("grade")}>Grade do perfil</button>
          </div>
          {reelsView === "reels" ? <label><input type="checkbox" checked={showSafe} onChange={(e) => setShowSafe(e.target.checked)} /> Mostrar áreas seguras</label> : null}
        </div> : null}
      </section>

      <form className="postPanel" onSubmit={submit}>
        <div className="postPanelHead">
          {item ? <span className={`studioStatus is-${item.status}`}>{STUDIO_STATUS[item.status]}</span> : <span className="studioStatus">Nova pauta</span>}
          {item?.origin === "ia" ? <span className="studioChip">Sugerida pela IA</span> : null}
          {item?.origin === "matriz" ? <span className="studioChip">Da Matriz de conteúdo</span> : null}
          {channel !== "instagram" ? <span className={`studioChip is-platform is-${channel}`}>{channelLabel}</span> : null}
        </div>
        <label>Título da pauta
          <textarea className="postTitleField" rows={2} value={draft.title} maxLength={200} readOnly={!canManage || busy}
            onChange={(e) => set({ title: e.target.value.replace(/\r?\n/g, " ") })} />
        </label>
        {item && canManage && !clientMode ? <div className="postTeamActions">
          <BriefingAssignment key={item.id} itemId={item.id} disabled={busy} pending={dirty} />
          <button type="button" className="ds-button" onClick={async () => {
            const url = new URL("/calendario", window.location.origin);
            url.searchParams.set("item", item.id);
            url.searchParams.set("data", localParts(item.scheduled_at).date);
            setShareUrl(url.href);
            try {
              await navigator.clipboard.writeText(url.href);
              setShareCopied(true);
            } catch {
              setShareCopied(false);
            }
          }}>{shareCopied ? "Link copiado" : "Copiar link"}</button>
          {shareUrl && !shareCopied ? <label className="postTeamLink">Link da pauta
            <input value={shareUrl} readOnly onFocus={(event) => event.currentTarget.select()} />
            <small>Abra com acesso à marca {getActiveClientName() || "da pauta"} selecionada.</small>
          </label> : null}
        </div> : null}
        {canManage && !clientMode ? (
        <details className="postEditorSection">
          <summary>Briefing e referências</summary>
          <div className="postEditorSectionBody">
            {item ? <BriefingPanel key={item.id} item={item} hook={draft.hook} disabled={busy} showAssignment={false}
              piece={draft.piece} onPiece={(piece) => set({ piece })} direction={draft.creative_direction || {}} onDirection={(creative_direction) => set({ creative_direction })} /> : null}
            {!item ? <CreativeDirection value={draft.creative_direction || {}} onChange={(creative_direction) => set({ creative_direction })}
              itemId={null} disabled={busy} /> : null}
            {item ? <PostReferences itemId={item.id} isAgency={!clientMode} /> : null}
          </div>
        </details>
        ) : null}
        <label>Formato<select value={draft.format} disabled={!canManage || clientMode} onChange={(e) => set({ format: e.target.value as StudioFormat })}>
            {[...new Set([draft.format, ...formatsFor])].map((k) => <option key={k} value={k}>{STUDIO_FORMATS[k]}</option>)}</select></label>
        {canManage && !clientMode ? <div className="postArt">
          <span className="postArtTitle">{isReels ? "Vídeo do Reels" : "Arte do post"} {artList(draft.art_url).length ? <em>{artList(draft.art_url).length} arquivo{artList(draft.art_url).length > 1 ? "s" : ""}</em> : null}</span>
          <label className={`postArtDrop${dragArt ? " is-drag" : ""}${uploading ? " is-busy" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDragArt(true); }} onDragLeave={() => setDragArt(false)}
            onDrop={(e) => { e.preventDefault(); setDragArt(false); void sendArt(Array.from(e.dataTransfer.files || [])); }}>
            <b>{uploading ? uploading : "Arraste a arte aqui ou clique para escolher"}</b>
            <small>Imagem (JPG/PNG) ou vídeo (MP4/MOV) · no carrossel, envie os slides na ordem · é o formato que publica sozinho no Instagram</small>
            <input type="file" multiple accept="image/*,video/mp4,video/quicktime" disabled={Boolean(uploading) || busy} onChange={(e) => {
              const files = Array.from(e.target.files || []); e.target.value = ""; void sendArt(files);
            }} />
          </label>
          <div className="postArtFromLink">
            <input type="url" value={linkInput} placeholder="ou cole o link do Google Drive (arquivo) ou do Canva" aria-label="Link da arte no Drive ou Canva"
              onChange={(e) => setLinkInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void bringFromLink(linkInput); } }} />
            <button type="button" className="ds-button is-primary" disabled={!linkInput.trim() || importing !== null || Boolean(uploading) || busy}
              onClick={() => void bringFromLink(linkInput)}>{importing === -1 ? "Trazendo…" : "Trazer arte"}</button>
          </div>
          {uploadError ? <small className="studioError">{uploadError}</small> : null}
          {importNote ? <small className="postArtHint">{importNote}</small> : null}
          <ArtFiles value={draft.art_url} disabled={Boolean(uploading) || busy || importing !== null} onChange={(art_url) => set({ art_url })}
            onImport={(url, i) => void bringFromLink(url, i)} importing={importing} />
          {item && (draft.art_url || "") !== (initial.art_url || "") ? <small className="postArtHint is-pending">A arte mudou. Clique em <b>Salvar alterações</b>, aqui embaixo, para valer.</small> : null}
          <details className="postArtLink" open={Boolean(draft.art_url) && !artList(draft.art_url).every((u) => u.includes("/storage/v1/object/public/"))}>
            <summary>editar os links à mão</summary>
            <textarea rows={Math.min(6, Math.max(2, (draft.art_url || "").split("\n").length + 1))} maxLength={ART_URL_MAX_LENGTH} placeholder="https://drive.google.com/file/d/… (um link por linha, na ordem dos slides)"
              value={draft.art_url || ""} onChange={(e) => set({ art_url: e.target.value })} aria-label="Link da arte" />
          </details>
          {folderLink ? <p className="postArtWarn">Esse é o link de uma <b>pasta</b> do Drive: não aparece na prévia, o cliente não vê a arte e não publica sozinho. No Drive, clique com o botão direito no <b>arquivo</b> → Compartilhar → Copiar link (deixe como "qualquer pessoa com o link"). Ou baixe e envie o arquivo aqui em cima.</p> : null}
          {!item && artList(draft.art_url).length ? <small className="postArtHint">A arte já subiu. Ela fica salva na pauta quando você clicar em <b>Criar pauta</b>.</small> : null}
        </div> : null}
        <div className="studioRow">
          <label>Data<input type="date" required value={draft.date} disabled={!canManage} onChange={(e) => set({ date: e.target.value })} /></label>
          <label>Horário<input type="time" required value={draft.time} disabled={!canManage} onChange={(e) => set({ time: e.target.value })} /></label>
        </div>
        <label>Legenda<textarea rows={7} maxLength={4000} value={draft.caption_draft} disabled={!canManage} onChange={(e) => set({ caption_draft: e.target.value })} /></label>
        <ArtLink url={artList(draft.art_url)[0] || null} preview={!art} count={artList(draft.art_url).length} />

        {canManage && !clientMode ? <>
        <details className="postEditorSection" open={!item || interactiveStory}>
          <summary>Opções de publicação</summary>
          <div className="postEditorSectionBody">
            <fieldset className="postPlatformPicker">
              <legend>Plataforma principal</legend>
              <div className="postPlatformGrid" role="radiogroup" aria-label="Plataforma principal">
                {(Object.entries(STUDIO_CHANNELS) as [StudioChannel, string][]).map(([key, label]) => (
                  <label key={key} className="postPlatformOption">
                    <input type="radio" name="post-primary-platform" value={key} checked={channel === key} disabled={busy}
                      onChange={() => {
                        const allowed = PLATFORM_FORMATS[key];
                        set({ channel: key, destinations: destinations.filter((entry) => entry.channel !== key),
                          format: allowed.includes(draft.format) ? draft.format : allowed[0] });
                      }} />
                    <span>{label}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            {!item ? <fieldset className="postDestinations">
              <legend>Publicar também em</legend>
              {(Object.entries(STUDIO_CHANNELS) as [StudioChannel, string][]).filter(([key]) => key !== channel).map(([key, label]) => {
                const target = destinations.find((entry) => entry.channel === key);
                const update = (patch: Partial<NonNullable<PostDraft["destinations"]>[number]>) =>
                  set({ destinations: destinations.map((entry) => entry.channel === key ? { ...entry, ...patch } : entry) });
                return <div key={key} className="postDestination">
                  <label className="postDestinationChoice"><input type="checkbox" checked={Boolean(target)} disabled={busy} onChange={(event) => set({
                    publication_group_id: draft.publication_group_id || crypto.randomUUID(),
                    destinations: event.target.checked ? [...destinations, { channel: key }] : destinations.filter((entry) => entry.channel !== key),
                  })} /><span>{label}</span>{key !== "instagram" ? <small>Manual</small> : null}</label>
                  {target ? <details><summary>Adaptar para {label}</summary>
                    <label>Formato<select value={target.format || ""} onChange={(event) => update({ format: (event.target.value || undefined) as StudioFormat | undefined })}>
                      <option value="">Usar formato principal</option>
                      {PLATFORM_FORMATS[key].map((format) => <option key={format} value={format}>{STUDIO_FORMATS[format]}</option>)}
                    </select></label>
                    <label>Legenda<textarea value={target.caption_draft ?? draft.caption_draft} onChange={(event) => update({ caption_draft: event.target.value })} /></label>
                    <label>URL da mídia<input value={target.art_url ?? draft.art_url ?? ""} onChange={(event) => update({ art_url: event.target.value })} /></label>
                    <label>Data e horário<input type="datetime-local" value={target.scheduled_at || `${draft.date}T${draft.time}`}
                      onChange={(event) => update({ scheduled_at: event.target.value || undefined })} /></label>
                  </details> : null}
                </div>;
              })}
              {incompatible.length ? <p role="alert">Escolha um formato compatível em {incompatible.map(({ channel: key }) => STUDIO_CHANNELS[key]).join(", ")}.</p> : null}
            </fieldset> : null}
            {channel !== "instagram" ? <small className="postManualNotice">{channel === "tiktok" ? "Para publicar pelo Verso, abra uma pauta aprovada e configure o envio ao TikTok." : `Publicação manual no ${channelLabel}. Após a aprovação, o agendamento envia um lembrete à equipe.`}</small> : null}
            {channel === "instagram" ? <ReelsMusicPicker value={reelsOpts.music} format={draft.format} disabled={busy}
              onChange={(music) => set({ reels_options: { ...reelsOpts, music } })} /> : null}
            {channel === "instagram" && draft.format === "stories" ? <div className="postArt" role="group" aria-label="Interação do Story">
              <strong>Interação do Story</strong>
              <label>Como este Story será publicado?
                <select value={reelsOpts.story_sticker || ""} disabled={!canManage || clientMode || busy}
                  onChange={(e) => set({ reels_options: { ...reelsOpts, story_sticker: (e.target.value || undefined) as typeof reelsOpts.story_sticker, story_instruction: e.target.value ? reelsOpts.story_instruction : undefined } })}>
                  <option value="">Story simples — publicação automática</option>
                  <option value="poll">Enquete</option>
                  <option value="question">Caixa de perguntas</option>
                  <option value="quiz">Quiz</option>
                  <option value="emoji_slider">Controle deslizante de emoji</option>
                  <option value="link">Link clicável</option>
                  <option value="countdown">Contagem regressiva</option>
                  <option value="music">Música do Instagram</option>
                </select>
              </label>
              {interactiveStory ? <>
                <label>{["poll", "quiz"].includes(reelsOpts.story_sticker || "") ? "Pergunta e alternativas (uma por linha)" : "Texto ou instruções para o sticker"}
                  <textarea rows={3} maxLength={500} disabled={!canManage || clientMode || busy}
                    placeholder={reelsOpts.story_sticker === "poll" ? "Qual você prefere?\\nOpção A\\nOpção B" : reelsOpts.story_sticker === "quiz" ? "Qual é a resposta?\\nAlternativa 1\\nAlternativa 2\\nAlternativa 3" : "Texto, link ou orientação para o sticker"}
                    value={reelsOpts.story_instruction || ""}
                    onChange={(e) => set({ reels_options: { ...reelsOpts, story_instruction: e.target.value } })} />
                </label>
                <div className="storyStickerControls">
                  <small>Arraste a caixa sobre a arte para posicionar. Também é possível usar as setas do teclado.</small>
                  <button type="button" className="studioLink" disabled={!canManage || clientMode || busy}
                    onClick={() => placeSticker(50, 50)}>Centralizar caixa</button>
                </div>
                <div className="storyStickerSize" role="group" aria-label="Tamanho da caixa do Story">
                  <label htmlFor="story-sticker-size">Tamanho da caixa <b>{stickerScale}%</b></label>
                  <div className="storyStickerSizeRow">
                    <button type="button" className="ds-button" aria-label="Diminuir caixa" disabled={!canManage || clientMode || busy || stickerScale <= 60}
                      onClick={() => setStickerScale(stickerScale - 10)}>−</button>
                    <input id="story-sticker-size" type="range" min={60} max={140} step={5} value={stickerScale}
                      disabled={!canManage || clientMode || busy} onChange={(e) => setStickerScale(Number(e.target.value))}
                      aria-valuetext={`${stickerScale}%`} />
                    <button type="button" className="ds-button" aria-label="Aumentar caixa" disabled={!canManage || clientMode || busy || stickerScale >= 140}
                      onClick={() => setStickerScale(stickerScale + 10)}>+</button>
                    <button type="button" className="studioLink" disabled={!canManage || clientMode || busy || stickerScale === 100}
                      onClick={() => setStickerScale(100)}>Tamanho original</button>
                  </div>
                </div>
                <p className="postArtWarn" role="status">Este Story precisa ser finalizado no aplicativo do Instagram. O Mugô Verso guarda a arte, o horário e as instruções. <b>No horário marcado, publique pelo Instagram e adicione o sticker nativo.</b></p>
              </> : <small className="postArtHint">A imagem ou vídeo será publicado automaticamente, sem stickers interativos.</small>}
            </div> : null}
            {isReels ? <ReelsOptions part="capa" value={reelsOpts} onChange={(reels_options) => set({ reels_options })}
              videoUrl={reelsVideo} itemId={item?.id || null} disabled={busy} /> : null}
            {channel === "instagram" ? <Collaborators value={draft.collaborators || []} onChange={(collaborators) => set({ collaborators })}
              disabled={busy} isStory={draft.format === "stories"} /> : null}
            {channel === "instagram" && draft.format !== "stories" ? <ProductTags value={draft.product_tags || []} onChange={(product_tags) => set({ product_tags })}
              format={draft.format} slides={slides} disabled={busy} /> : null}
            {isReels ? <ReelsOptions part="extras" value={reelsOpts} onChange={(reels_options) => set({ reels_options })}
              videoUrl={reelsVideo} itemId={item?.id || null} disabled={busy} /> : null}
          </div>
        </details>
        <details className="postEditorSection">
          <summary>Ajuda da IA</summary>
          <div className="postEditorSectionBody">
            <AiAssist draft={draft} disabled={busy} itemId={item?.id} onApply={(patch) => set(patch)} />
            {item && onItemChange ? <AiSuggestionCard item={item} onItemChange={onItemChange} /> : null}
          </div>
        </details>
        </> : null}
        {item && (item.rationale || signals || (canManage && !clientMode)) ? (
        <details className="postEditorSection">
          <summary>Contexto e histórico</summary>
          <div className="postEditorSectionBody">
            {(canManage && !clientMode) || item.rationale || signals ? <details className="postWhy">
              <summary>Por que esta pauta, neste dia</summary>
              {canManage && !clientMode ? <textarea style={{ width: "100%" }} aria-label="Por que esta pauta, neste dia"
                rows={3} maxLength={1200} value={draft.rationale} disabled={busy}
                onChange={(event) => set({ rationale: event.target.value })} />
                : item.rationale ? <p>{item.rationale}</p> : null}
              <ul className="studioSignals">
                {signals?.seasonal ? <li><CalendarDays className="uiGlyph" size={14} aria-hidden="true" /> {signals.seasonal}</li> : null}
                {signals?.basis?.hours ? <li>⏱ Melhor faixa: {signals.basis.hours}{signals.basis.slot_reach_index ? ` (alcance ${signals.basis.slot_reach_index.toLocaleString("pt-BR")}x a média)` : ""}{signals.basis.confidence ? ` · confiança ${signals.basis.confidence}` : ""}</li> : null}
                {signals?.trend ? <li><TrendingUp className="uiGlyph" size={14} aria-hidden="true" /> Em alta: <a href={signals.trend.source_url} target="_blank" rel="noreferrer noopener">{signals.trend.topic}</a></li> : null}
                {(signals?.repetido || []).map((r) => <li key={r} className="is-warning">↻ Parece repetido: {r}</li>)}
                {signals?.palavras_evitar_encontradas?.length ? <li className="is-warning"><TriangleAlert className="uiGlyph" size={14} aria-hidden="true" /> Palavra a evitar: {signals.palavras_evitar_encontradas.join(", ")}</li> : null}
                {(signals?.fora_da_marca || []).map((g) => <li key={`${g.type}:${g.text}`} className="is-warning"><TriangleAlert className="uiGlyph" size={14} aria-hidden="true" /> {g.fix}</li>)}
              </ul>
            </details> : null}
            {item && canManage && !clientMode ? <ItemHistory itemId={item.id} refreshKey={`${item.updated_at || ""}:${item.status}`} /> : null}
          </div>
        </details>
        ) : null}
        {item?.client_edited_at ? <p className="postEdited">Editado pelo cliente em {new Date(item.client_edited_at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}{item.client_edited_fields?.length ? ` (${item.client_edited_fields.map((f) => ({ title: "título", hook: "gancho", caption_draft: "legenda", scheduled_at: "data" } as Record<string, string>)[f] || f).join(", ")})` : ""}. {clientMode ? "A equipe Mugô já foi avisada." : "Confira antes de publicar."}</p> : null}


        {item?.boost ? <p className="postBoost"><Zap className="uiGlyph" size={14} aria-hidden="true" /> Impulsionar de {item.boost.start.slice(8, 10)}/{item.boost.start.slice(5, 7)} a {item.boost.end.slice(8, 10)}/{item.boost.end.slice(5, 7)} com {item.boost.budget.toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 })} (plano do Mídia On). {item.boost.why}.</p> : null}
        {item?.review_note ? <p className="studioReview">Nota da revisão: {item.review_note}</p> : null}
        {error ? <p role="alert" className="studioError">{error}</p> : null}

        {item?.status === "aprovado" || item?.status === "publicado" ? <div className="studioPublish">
          <button type="button" onClick={() => void copyCaption()}>{copied ? "Legenda copiada ✓" : "Copiar legenda"}</button>
          {interactiveStory ? <>
            {slides[0] ? <a href={slides[0]} target="_blank" rel="noreferrer noopener">Abrir arte ↗</a> : null}
            <a href="https://www.instagram.com/" target="_blank" rel="noreferrer noopener">Abrir Instagram ↗</a>
          </> : channel === "instagram" || channel === "facebook" ? <a href={publisherUrl || PUBLISHER_URL} target="_blank" rel="noreferrer noopener">Abrir no Meta Business Suite ↗</a> : null}
        </div> : null}

        {rejectNote !== null ? <div className="postReject">
          <label>O que precisa mudar?<textarea rows={3} maxLength={1000} value={rejectNote} onChange={(e) => setRejectNote(e.target.value)} /></label>
          <div className="studioActions"><button type="button" className="ds-button" onClick={() => setRejectNote(null)}>Cancelar</button>
            <button type="button" className="ds-button is-primary" disabled={busy || (clientMode && !rejectNote.trim())} onClick={() => void onStatus("rejeitado", rejectNote).then(() => setRejectNote(null))}>{clientMode ? "Enviar pedido de ajuste" : "Rejeitar"}</button></div>
        </div> : null}

        {item && (!canManage || clientMode) ? <>
        <details className="postEditorSection">
          <summary>Referências</summary>
          <div className="postEditorSectionBody">
            {item ? <PostReferences itemId={item.id} isAgency={!clientMode} /> : null}
          </div>
        </details>
        </> : null}
        {item ? <>
        <details className="postEditorSection">
          <summary>Comentários</summary>
          <div className="postEditorSectionBody">
            <PostComments itemId={item.id} clientMode={clientMode} />
          </div>
        </details>
        </> : null}
        {canManage && clientMode && item ? <div className="postActions">
          {dirty ? <button className="ds-button is-primary" disabled={busy}>{busy ? "Salvando…" : "Salvar alterações"}</button> : <>
            {item.status !== "aprovado" && item.status !== "publicado" ? <button type="button" className="ds-button is-primary" disabled={busy} onClick={() => void onStatus("aprovado")}>Aprovar</button> : null}
            {item.status !== "publicado" && rejectNote === null ? <button type="button" className="ds-button" disabled={busy} onClick={() => setRejectNote("")}>Pedir ajuste</button> : null}
          </>}
          {dirty ? <button type="button" className="ds-button" disabled={busy} onClick={() => setDraft(initial)}>Descartar</button> : null}
        </div> : null}
        {canManage && !clientMode && item && !dirty && item.status === "aprovado" && !item.schedule_confirmed_at ? (autoPublish ? <p className="postPublishWarn">
          Aprovado, mas <b>ainda não vai para o Instagram</b>. Clique em <b>{new Date(item.scheduled_at).getTime() > Date.now() ? "Agendar" : "Publicar agora"}</b> para sair sozinho.</p>
          : <p className="postPublishWarn">Aprovado. <b>{interactiveStory ? "Este Story exige sticker manual" : channelLabel + " não publica sozinho"}</b>: reserve o horário para a publicação manual, ou marque <b>Já publiquei à mão</b>.</p>) : null}
        {canManage && !clientMode && item && item.status === "publicado" && !item.publish_status ? <p className="postPublishWarn is-muted">
          Marcado como publicado à mão: o Mugoverso não enviou este post ao {channelLabel}.</p> : null}
        {canManage && !clientMode ? <div className="postActions">
          {dirty || !item ? <button className="ds-button is-primary" disabled={busy}>{busy ? "Salvando…" : item ? "Salvar alterações" : "Criar pauta"}</button> : null}
          {item && !dirty ? <>
            {channel === "tiktok" && item.status === "aprovado" && (!item.publish_status || item.publish_status === "publicando")
              ? <TikTokDirectPost key={item.id} itemId={item.id} processing={item.publish_status === "publicando"} scheduledAt={item.scheduled_at} /> : null}
            {item.status !== "aprovado" && item.status !== "publicado" ? <details className="postApprovalMenu">
              <summary className="ds-button is-primary">Enviar para aprovação</summary>
              <div className="postApprovalOptions">
                {["rascunho", "rejeitado"].includes(item.status) ? <button type="button" className="ds-button" disabled={busy} onClick={() => void onStatus("em_revisao")}>Aprovação interna</button> : null}
                {onSendForApproval && ["rascunho", "em_revisao", "rejeitado"].includes(item.status) ? <button type="button" className="ds-button" disabled={busy} onClick={onSendForApproval}>Aprovação final</button> : null}
              </div>
            </details> : null}
            {channel !== "tiktok" && onConfirmSchedule && item.status === "aprovado" && !item.schedule_confirmed_at && new Date(item.scheduled_at).getTime() > Date.now() ? <button type="button" className="ds-button is-primary" disabled={busy} onClick={() => void onConfirmSchedule(false)}>
              {interactiveStory ? "Agendar publicação manual para" : "Agendar para"} {new Date(item.scheduled_at).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</button> : null}
            {onConfirmSchedule && autoPublish && item.status === "aprovado" && !item.schedule_confirmed_at ? <button type="button" className={`ds-button${new Date(item.scheduled_at).getTime() > Date.now() ? "" : " is-primary"}`} disabled={busy}
              onClick={() => { if (window.confirm("Publicar agora no Instagram? O post sai em até 5 minutos.")) void onConfirmSchedule(true); }}>Publicar agora</button> : null}
            {item.status === "aprovado" && item.schedule_confirmed_at && !item.publish_status ? <span className="studioOk">✓ Agendado para {new Date(item.scheduled_at).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}: {channel === "tiktok" ? "confira a configuração do TikTok" : autoPublish ? "publica sozinho no Instagram" : `na hora fica marcado para publicar à mão no ${channelLabel}`}</span> : null}
            {item.publish_status === "publicado" ? <a className="studioOk" href={item.published_permalink || undefined} target="_blank" rel="noreferrer noopener">✓ Publicado no {channelLabel}{item.published_at ? ` em ${new Date(item.published_at).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}` : ""}{item.published_permalink ? " ↗" : ""}</a> : null}
            {item.publish_status === "simulado" ? <span className="libHint">Publicação simulada (IG_PUBLISH_ENABLED desligado).</span> : null}
            {item.publish_status === "falhou" || item.publish_status === "manual" ? <span className="studioError">{item.publish_status === "manual" ? "Publicação manual: " : "Falhou: "}{item.publish_error}</span> : null}
            {onRetryPublish && autoPublish && (item.publish_status === "falhou" || item.publish_status === "manual") ? <button type="button" className="ds-button" disabled={busy} onClick={() => void onRetryPublish()}>Tentar de novo</button> : null}
            {item.status !== "aprovado" && item.status !== "publicado" ? <details className="postApprovalMenu"><summary className="ds-button">Aprovar ou pedir ajuste</summary><div className="postApprovalOptions">
              <button type="button" className="ds-button" disabled={busy} onClick={() => void onStatus("aprovado")}>Aprovar</button>
              {item.status !== "rejeitado" && rejectNote === null ? <button type="button" className="ds-button" disabled={busy} onClick={() => setRejectNote(item.review_note || "")}>Pedir ajuste</button> : null}
            </div></details> : null}
            {item.status === "aprovado" && (!item.schedule_confirmed_at || item.publish_status === "manual" || (interactiveStory && !item.publish_status)) ? <button type="button" className="studioLink" disabled={busy}
              onClick={() => { if (window.confirm(`Isso NÃO publica no ${channelLabel}: só marca no Mugoverso que você já publicou à mão. Continuar?`)) void onStatus("publicado"); }}>Já publiquei à mão</button> : null}
            {item.status === "aprovado" || item.status === "rejeitado" || item.status === "publicado" ? <button type="button" className="ds-button" disabled={busy} onClick={() => void onStatus("rascunho")}>Reabrir</button> : null}
            <button type="button" className="studioLink" disabled={busy} onClick={() => void onDelete()}>Excluir</button>
          </> : null}
          {dirty && item ? <button type="button" className="ds-button" disabled={busy} onClick={() => setDraft(initial)}>Descartar</button> : null}
        </div> : null}
      </form>
    </div>
  </div>;
}
