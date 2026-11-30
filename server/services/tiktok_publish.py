"""Manual Direct Post from an approved Calendar item."""
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import channel_providers as api, channels
from .ig_supabase import sb_select, sb_update
from .studio_calendar import ITEMS_TABLE
from fastapi import HTTPException


class TikTokRejection(HTTPException):
    pass


def enabled():
    return api.env("TIKTOK_DIRECT_POST") == "true"


async def _call(client_id, endpoint, payload):
    if not enabled():
        raise HTTPException(503, "Publicação direta do TikTok desativada neste ambiente.")
    connection = await channels._connection(client_id, "tiktok")
    token = channels._token(connection or {})
    if not token.get("access_token") or "video.publish" not in str(token.get("scope") or "").replace(",", " ").split():
        raise HTTPException(409, "Reconecte o TikTok e autorize a publicação de vídeos.")
    result = await api._json("tiktok", "POST", f"{api.TIKTOK_API}/post/publish/{endpoint}/",
                             headers={"Authorization": f"Bearer {token['access_token']}"}, json=payload)
    error = result.get("error") or {}
    if error.get("code") != "ok":
        raise TikTokRejection(502, str(error.get("message") or "O TikTok recusou a solicitação.")[:200])
    return result.get("data") or {}


async def creator(client_id):
    return await _call(client_id, "creator_info/query", {})


async def post(client_id, item_id, privacy, consent, username):
    filters = {"client_id": f"eq.{client_id}", "id": f"eq.{item_id}", "channel": "eq.tiktok",
               "status": "eq.aprovado", "deleted_at": "is.null"}
    rows = await sb_select(ITEMS_TABLE, filters=filters, limit=1)
    if not rows:
        raise HTTPException(404, "Pauta aprovada do TikTok não encontrada.")
    item = rows[0]
    if item.get("publish_status") == "publicando":
        publish_id = item.get("published_media_id")
        if not publish_id:
            raise HTTPException(409, "Envio sem confirmação. Confira o TikTok antes de reenviar.")
        data = await _call(client_id, "status/fetch", {"publish_id": publish_id})
        status = data.get("status")
        if status == "PUBLISH_COMPLETE":
            await sb_update(ITEMS_TABLE, filters={**filters, "publish_status": "eq.publicando"}, patch={
                "publish_status": "publicado", "status": "publicado", "published_at": datetime.now(timezone.utc).isoformat(),
            })
        elif status == "FAILED":
            await sb_update(ITEMS_TABLE, filters={**filters, "publish_status": "eq.publicando"}, patch={
                "publish_status": "falhou", "publish_error": str(data.get("fail_reason") or "Publicação recusada.")[:300],
            })
        return {"status": status}
    if not consent or not privacy or item.get("publish_status"):
        raise HTTPException(409, "Confirme a publicação de uma pauta ainda não enviada.")
    media = str(item.get("art_url") or "").strip().splitlines()
    prefix = api.env("TIKTOK_VERIFIED_MEDIA_PREFIX").rstrip("/") + "/"
    if item.get("format") != "video" or len(media) != 1 or not prefix.startswith("https://") or not media[0].startswith(prefix) or urlsplit(media[0]).scheme != "https":
        raise HTTPException(422, "Use um vídeo em um endereço de mídia verificado no TikTok.")
    info = await creator(client_id)
    if username != info.get("creator_username"):
        raise HTTPException(409, "A conta de destino mudou. Reabra a configuração de publicação.")
    if privacy not in (info.get("privacy_level_options") or []):
        raise HTTPException(422, "Escolha uma visibilidade disponível para essa conta.")
    claimed = await sb_update(ITEMS_TABLE, filters={**filters, "publish_status": "is.null"}, patch={"publish_status": "publicando"})
    if not claimed:
        raise HTTPException(409, "A pauta já está sendo processada.")
    try:
        data = await _call(client_id, "video/init", {
            "post_info": {
                "title": str(item.get("caption_draft") or "")[:2200], "privacy_level": privacy,
                "disable_duet": True, "disable_stitch": True, "disable_comment": True,
            },
            "source_info": {"source": "PULL_FROM_URL", "video_url": media[0]},
        })
    except TikTokRejection as exc:
        await sb_update(ITEMS_TABLE, filters={**filters, "publish_status": "eq.publicando"}, patch={
            "publish_status": None, "publish_error": str(exc.detail)[:300],
        })
        raise
    if not data.get("publish_id"):
        raise HTTPException(502, "O TikTok não retornou o identificador da publicação.")
    await sb_update(ITEMS_TABLE, filters={**filters, "publish_status": "eq.publicando"}, patch={"published_media_id": data["publish_id"]})
    return {"status": "PROCESSING"}
