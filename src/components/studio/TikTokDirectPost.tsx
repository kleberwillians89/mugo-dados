import { useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { http } from "../../app/api";

type Creator = { creator_nickname: string; creator_username: string; privacy_level_options: string[] };

export default function TikTokDirectPost({ itemId, processing, scheduledAt }: { itemId: string; processing: boolean; scheduledAt: string }) {
  const [creator, setCreator] = useState<Creator | null>(null);
  const [privacy, setPrivacy] = useState("");
  const [consent, setConsent] = useState(false);
  const [submitted, setSubmitted] = useState(processing);
  const [finished, setFinished] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const query = `client_id=${encodeURIComponent(getActiveClientId())}`;

  async function run(schedule = false) {
    setBusy(true);
    setFeedback("");
    try {
      if (!creator && !submitted) {
        setCreator(await http<Creator>(`/api/channels/tiktok/creator?${query}`));
        return;
      }
      const result = await http<{ status: string }>(`/api/channels/tiktok/publish/${encodeURIComponent(itemId)}?${query}`, {
        method: "POST", body: JSON.stringify({ privacy: privacy || null, consent, schedule, username: creator?.creator_username }),
      });
      if (result.status === "SCHEDULED") {
        setFinished(true);
        setFeedback("Publicação agendada no Mugô Verso.");
        return;
      }
      setSubmitted(true);
      setFinished(["PUBLISH_COMPLETE", "FAILED"].includes(result.status));
      setFeedback(result.status === "PUBLISH_COMPLETE" ? "Publicado no TikTok."
        : result.status === "FAILED" ? "O TikTok recusou a publicação." : "Aguardando confirmação do TikTok.");
    } catch (error) {
      setFeedback(error instanceof Error ? error.message : "Falha na comunicação com o TikTok.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="postDestinations">
    {creator && !submitted ? <>
      <p>Conta de destino <strong>{creator.creator_nickname} (@{creator.creator_username})</strong></p>
      <label>Visibilidade<select value={privacy} disabled={busy} onChange={(event) => setPrivacy(event.target.value)}>
        <option value="">Escolher visibilidade</option>
        {(creator.privacy_level_options || []).map((option) => (
          <option key={option} value={option}>{({ SELF_ONLY: "Somente eu", PUBLIC_TO_EVERYONE: "Todos", MUTUAL_FOLLOW_FRIENDS: "Amigos", FOLLOWER_OF_CREATOR: "Seguidores" } as Record<string, string>)[option] || option}</option>
        ))}
      </select></label>
      <label className="postDestinationChoice"><input type="checkbox" checked={consent} disabled={busy} onChange={(event) => setConsent(event.target.checked)} />
        <span>Autorizo o envio deste vídeo e da legenda ao TikTok. Aceito a <a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer">confirmação de uso de música</a>.</span>
      </label>
    </> : null}
    {!finished ? <button type="button" className="ds-button" disabled={busy || Boolean(creator && !submitted && (!privacy || !consent))}
      onClick={() => void run()}>{busy ? "Aguarde…" : submitted ? "Consultar publicação" : creator ? "Publicar agora" : "Configurar publicação no TikTok"}</button> : null}
    {creator && !submitted && !finished && new Date(scheduledAt).getTime() > Date.now() ? (
      <button type="button" className="ds-button" disabled={busy || !privacy || !consent} onClick={() => void run(true)}>
        Agendar para {new Date(scheduledAt).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" })}
      </button>
    ) : null}
    {feedback ? <p role="status">{feedback}</p> : null}
  </div>;
}
