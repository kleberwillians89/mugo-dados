import { Eye, Heart, MessageCircle, Play, Share2 } from "lucide-react";
import { useEffect, useState } from "react";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import { getChannels, syncChannel, type Channel, type ChannelTotals } from "../app/channels";
import { usePeriod } from "../app/PeriodContext";
import { getPathForRoute } from "../app/routes";
import { formatCurrency, formatInteger } from "../app/dataFormat";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import PeriodSelector from "../components/data/PeriodSelector";
import KpiFigure from "../components/data/KpiFigure";
import PageSkeleton from "../components/data/PageSkeleton";
import "../styles/channels.css";

const num = (v: number | string | null | undefined) => (v == null || v === "" ? "—" : formatInteger(Number(v)));

function TikTokPost({ post }: { post: ChannelTotals["top"][number] }) {
  const title = post.name || "Vídeo";
  const url = post.url?.startsWith("https://") ? post.url : undefined;
  const preview = <>
    <Play className="chVideoPlaceholder" aria-hidden="true" />
    {post.cover_url?.startsWith("https://") ? (
      <img key={post.cover_url} src={post.cover_url} alt="" loading="lazy" referrerPolicy="no-referrer"
        onError={(event) => { event.currentTarget.hidden = true; }} />
    ) : null}
    <span className="chVideoViews"><Eye aria-hidden="true" /> {num(post.value)} <span className="chVideoSrOnly">visualizações</span></span>
  </>;

  return <li>
    {url ? (
      <a className="chVideoCover" href={url} target="_blank" rel="noreferrer" aria-label={`Abrir no TikTok: ${title}`}>
        {preview}
      </a>
    ) : <div className="chVideoCover">{preview}</div>}
    <p className="chVideoCaption" title={title}>{title}</p>
    <dl className="chVideoStats">
      <div><dt><Heart aria-hidden="true" /><span className="chVideoSrOnly">Curtidas</span></dt><dd>{num(post.likes)}</dd></div>
      <div><dt><MessageCircle aria-hidden="true" /><span className="chVideoSrOnly">Comentários</span></dt><dd>{num(post.comments)}</dd></div>
      <div><dt><Share2 aria-hidden="true" /><span className="chVideoSrOnly">Compartilhamentos</span></dt><dd>{num(post.shares)}</dd></div>
    </dl>
  </li>;
}

function NotConnected({ channel }: { channel?: Channel }) {
  const waiting = channel && !channel.app_configured;
  return <p className="chMuted">{waiting ? "Aguardando o app da plataforma ser aprovado." : "Ainda não conectado."}{" "}
    <a href={getPathForRoute("integrations")}>Ver em Integrações</a></p>;
}

function Paid({ label, m, channel }: { label: string; m?: ChannelTotals; channel?: Channel }) {
  return <section className="chCard" aria-label={label}>
    <h3>{label}</h3>
    {!m ? <NotConnected channel={channel} /> : <>
      <div className="ds-kpis">
        <KpiFigure label="Investimento" value={formatCurrency(m.spend)} rawValue={m.spend} />
        <KpiFigure label="Impressões" value={num(m.impressions)} />
        <KpiFigure label="Cliques" value={num(m.clicks)} />
        <KpiFigure label="Conversões" value={num(m.conversions)} />
      </div>
      {m.top.length ? <ol className="chTop">{m.top.map((t) => <li key={String(t.name)}><span>{t.name || "Campanha"}</span><b>{formatCurrency(t.value)}</b></li>)}</ol> : null}
    </>}
  </section>;
}

export type Network = "tiktok" | "pinterest" | "linkedin";
const NETWORK_NAME: Record<Network, string> = { tiktok: "TikTok", pinterest: "Pinterest", linkedin: "LinkedIn" };

/** TikTok, Pinterest e LinkedIn: anúncios e orgânico da marca, no período do calendário (o mesmo das outras telas).
 *  Com ``network`` vira a aba daquela rede (como a Meta); sem ele mostra as três (link antigo /canais). */
export default function ChannelsPage({ network }: { network?: Network } = {}) {
  const { period } = usePeriod();
  const clientId = getActiveClientId();
  const [state, setState] = useState<{ key: string; rows: Channel[] | null; error: string | null }>({ key: "", rows: null, error: null });
  const [refreshCount, setRefreshCount] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshFeedback, setRefreshFeedback] = useState<{ message: string; error: boolean } | null>(null);
  const key = `${clientId}|${period.start}|${period.end}`;
  const { start, end } = period;
  useEffect(() => {
    let alive = true;
    getChannels({ start, end }).then((r) => { if (alive) setState({ key, rows: r.channels, error: null }); })
      .catch((e) => { if (alive) setState({ key, rows: null, error: e instanceof Error ? e.message : "Não foi possível ler os canais." }); });
    return () => { alive = false; };
  }, [key, start, end, refreshCount]);

  async function refreshTikTok() {
    if (refreshing) return;
    setRefreshing(true);
    setRefreshFeedback(null);
    try {
      const result = await syncChannel("tiktok");
      if (result.status !== "ok" && result.status !== "recent") {
        setRefreshFeedback({ message: result.message || "Não foi possível atualizar o TikTok.", error: true });
        return;
      }
      setRefreshCount((count) => count + 1);
      setRefreshFeedback({
        message: result.status === "recent" ? "O TikTok já foi atualizado há pouco." : "Dados do TikTok atualizados.",
        error: false,
      });
    } catch (error) {
      setRefreshFeedback({
        message: error instanceof Error ? error.message : "Não foi possível atualizar o TikTok.",
        error: true,
      });
    } finally {
      setRefreshing(false);
    }
  }

  const loading = state.key !== key;
  const by = (p: Channel["provider"]) => state.rows?.find((c) => c.provider === p);
  const tiktok = by("tiktok")?.metrics.tiktok;
  const pin = by("pinterest")?.metrics.pinterest;
  const li = by("linkedin")?.metrics.linkedin;
  const show = (n: Network) => !network || network === n;
  const title = network ? NETWORK_NAME[network] : "TikTok, Pinterest e LinkedIn";

  return <Shell title={title} variant="editorial"><div className="ds-page chPage">
    <PageHeader company={getActiveClientName() || "Empresa"} title={title} controls={<PeriodSelector />} />
    {state.error ? <p role="alert" className="chError">{state.error}</p> : null}
    {loading ? <PageSkeleton label={`Carregando ${network ? NETWORK_NAME[network] : "os canais"}…`} /> : state.rows ? <>
      {/* Um bloco por canal, com anúncios e orgânico lado a lado. */}
      {show("tiktok") ? <section className="chChannel" aria-label="TikTok">
        {!network ? <h2 className="chSection">TikTok</h2> : null}
        <div className="chGrid">
          <Paid label="Anúncios" m={by("tiktok_ads")?.metrics.tiktok_ads} channel={by("tiktok_ads")} />
          <section className="chCard" aria-label="TikTok orgânico">
            <div className="chHead">
              <h3 className="chName">Orgânico</h3>
              {by("tiktok")?.status === "connected" ? (
                <button type="button" className="btn btnGhost" disabled={refreshing} onClick={() => void refreshTikTok()}>
                  {refreshing ? "Atualizando…" : "Atualizar dados"}
                </button>
              ) : null}
            </div>
            {refreshFeedback ? (
              <p role={refreshFeedback.error ? "alert" : "status"} className={refreshFeedback.error ? "chError" : "chNotice"}>
                {refreshFeedback.message}
              </p>
            ) : null}
            {!tiktok ? <NotConnected channel={by("tiktok")} /> : <>
              <div className="ds-kpis">
                <KpiFigure label="Seguidores" value={num(tiktok.latest?.followers)} />
                <KpiFigure label="Curtidas" value={num(tiktok.latest?.likes)} />
                <KpiFigure label="Vídeos" value={num(tiktok.latest?.videos)} />
              </div>
            </>}
          </section>
        </div>
        {tiktok?.top.length ? <section className="chVideoGallery" aria-label="Publicações do TikTok">
          <h3>Publicações</h3>
          <ul className="chVideoGrid">{tiktok.top.map((post) => (
            <TikTokPost key={post.id ?? post.url ?? post.name} post={post} />
          ))}</ul>
        </section> : null}
      </section> : null}
      {show("pinterest") ? <section className="chChannel" aria-label="Pinterest">
        {!network ? <h2 className="chSection">Pinterest</h2> : null}
        <div className="chGrid">
          <Paid label="Anúncios" m={by("pinterest")?.metrics.pinterest_ads} channel={by("pinterest")} />
          <section className="chCard" aria-label="Pinterest orgânico"><h3>Orgânico</h3>
            {!pin ? <NotConnected channel={by("pinterest")} /> : <div className="ds-kpis">
              <KpiFigure label="Impressões" value={num(pin.impressions)} />
              <KpiFigure label="Salvamentos" value={num(pin.sums?.saves)} />
              <KpiFigure label="Cliques para o site" value={num(pin.clicks)} />
            </div>}
          </section>
        </div>
      </section> : null}
      {show("linkedin") ? <section className="chChannel" aria-label="LinkedIn">
        {!network ? <h2 className="chSection">LinkedIn</h2> : null}
        <div className="chGrid">
          <Paid label="Anúncios" m={by("linkedin")?.metrics.linkedin_ads} channel={by("linkedin")} />
          <section className="chCard" aria-label="LinkedIn página"><h3>Página (orgânico)</h3>
            {!li ? <NotConnected channel={by("linkedin")} /> : <div className="ds-kpis">
              <KpiFigure label="Seguidores" value={num(li.latest?.followers)} />
              <KpiFigure label="Impressões" value={num(li.impressions)} />
              <KpiFigure label="Cliques" value={num(li.clicks)} />
              <KpiFigure label="Curtidas" value={num(li.sums?.likes)} />
            </div>}
          </section>
        </div>
      </section> : null}
      <p className="chMuted">Instagram e Facebook continuam em Mídia → Meta. Os números seguem o período escolhido no calendário acima.</p>
    </> : null}
  </div></Shell>;
}
