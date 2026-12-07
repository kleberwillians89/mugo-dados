from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from services import creator_media_kits as kits
from services import creators
from services.ig_supabase import sb_delete, sb_get_one_by, sb_insert, sb_update
from services.studio_calendar import StudioError
from services.tenant import is_agency_user, require_client_read, require_client_role, require_user_id
from services.error_status import fallback as _fallback_status

# Agência vê o banco inteiro e usa todas as fontes. O cliente vê só os criadores e shortlists da
# própria empresa; client_admin também analisa @ (Meta/YouTube, grátis) e pede sugestões à IA.
# Descoberta paga (Apify) e TikTok ficam só com a agência.
AGENCY_ONLY = ("agency_admin",)
CLIENT_ACTORS = ("agency_admin", "client_admin")
router = APIRouter(prefix="/api/clients/{client_id}/creators", tags=["creators"])
Network = Literal["instagram", "youtube", "tiktok"]
ItemStatus = Literal["candidate", "contacted", "approved", "rejected"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LookupInput(Strict):
    network: Network
    handle: str = Field(min_length=1, max_length=200)
    force: bool = False


class SearchInput(Strict):
    network: Network
    query: str = Field(min_length=1, max_length=80)
    limit: int = Field(default=10, ge=1, le=25)


class SuggestInput(Strict):
    campaign_type: Literal["ugc", "influencer"] = "influencer"
    brief: Optional[str] = Field(default=None, max_length=1000)
    count: int = Field(default=6, ge=1, le=12)


class CompareInput(Strict):
    creator_ids: list[UUID] = Field(min_length=2, max_length=creators.MAX_COMPARE)


class ShortlistInput(Strict):
    name: str = Field(min_length=1, max_length=120)
    campaign_type: Literal["ugc", "influencer"] = "influencer"
    notes: Optional[str] = Field(default=None, max_length=2000)


class ShortlistItemInput(Strict):
    creator_id: UUID
    notes: Optional[str] = Field(default=None, max_length=2000)


class ShortlistItemPatch(Strict):
    status: Optional[ItemStatus] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class PriceInput(Strict):
    deliverable: str = Field(min_length=1, max_length=120)
    amount: Optional[float] = Field(default=None, ge=0, le=10_000_000)
    notes: Optional[str] = Field(default=None, max_length=300)


class KitFileInput(Strict):
    url: str = Field(min_length=9, max_length=1000, pattern=r"^https://")
    name: Optional[str] = Field(default=None, max_length=160)
    kind: Optional[str] = Field(default=None, max_length=40)
    uploaded_at: Optional[str] = Field(default=None, max_length=40)


class DealInput(Strict):
    id: Optional[str] = Field(default=None, max_length=40)
    closed_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    what: str = Field(min_length=1, max_length=300)
    amount: Optional[float] = Field(default=None, ge=0, le=10_000_000)
    notes: Optional[str] = Field(default=None, max_length=500)
    closed_by: Optional[str] = Field(default=None, max_length=80)


class MediaKitInput(Strict):
    files: list[KitFileInput] = Field(default_factory=list, max_length=kits.MAX_FILES)
    prices: list[PriceInput] = Field(default_factory=list, max_length=kits.MAX_PRICES)
    email: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=40)
    contact: Optional[str] = Field(default=None, max_length=300)
    deals: list[DealInput] = Field(default_factory=list, max_length=kits.MAX_DEALS)
    status: Optional[Literal["novo", "contatado", "negociando", "fechado", "nao_fechou"]] = None
    status_note: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=4000)


class KitUploadInput(Strict):
    content_type: str = Field(min_length=3, max_length=80)


async def agency(client_id: str, authorization: Optional[str]) -> str:
    return await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)


async def _scope(cid: str, authorization: Optional[str]) -> tuple[str, Optional[set]]:
    return cid, None if await is_agency_user(authorization) else await creators.linked_ids(cid)


async def reader(client_id: str, authorization: Optional[str]) -> tuple[str, Optional[set]]:
    return await _scope(await require_client_read(client_id, authorization), authorization)


async def actor(client_id: str, authorization: Optional[str]) -> tuple[str, Optional[set]]:
    return await _scope(await require_client_role(client_id, authorization, allowed_roles=CLIENT_ACTORS), authorization)


def _agency_network(network: str, only: Optional[set]) -> None:
    if only is not None and network == "tiktok":
        raise HTTPException(403, "TikTok usa créditos pagos e fica com a equipe Mugô.")


def _invalid(exc: ValueError) -> HTTPException:
    return HTTPException(422, str(exc))


@router.get("")
async def read_creators(
    client_id: str,
    network: Optional[Network] = None,
    q: Optional[str] = Query(default=None, max_length=60),
    min_followers: Optional[int] = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    scope: Optional[str] = Query(default=None, pattern="^(company|bank)$"),
    authorization: Optional[str] = Header(default=None),
):
    # A lista é sempre a da empresa aberta: o que uma marca pesquisou não aparece na outra, nem para a agência.
    # O banco inteiro só abre quando a agência pede (scope=bank).
    cid, only = await reader(client_id, authorization)
    if only is None and scope != "bank":
        only = await creators.linked_ids(cid)
    rows = await creators.list_creators(network=network, q=q, min_followers=min_followers, limit=limit, offset=offset, only_ids=only)
    try:
        rows = await creators.repair_avatars(cid, rows)
    except Exception:  # noqa: BLE001 - a lista vale mais que a foto
        pass
    return {"scope": "bank" if only is None else "company", "creators": rows}


@router.post("/lookup")
async def lookup_creator(client_id: str, body: LookupInput, authorization: Optional[str] = Header(default=None)):
    cid, only = await actor(client_id, authorization)
    _agency_network(body.network, only)
    try:
        return await creators.lookup(cid, body.network, body.handle, force=body.force)
    except ValueError as exc:
        raise _invalid(exc) from None


@router.get("/resolve")
async def resolve_creator(client_id: str, q: str = Query(min_length=1, max_length=80), network: Network = "instagram",
                          authorization: Optional[str] = Header(default=None)):
    """Sugestões enquanto digita: criadores salvos com foto e, se for um @ válido, a prévia da Meta."""
    cid, only = await actor(client_id, authorization)
    return await creators.resolve(cid, network, q, only)


class PeopleSearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=60)
    limit: int = Field(default=8, ge=1, le=10)


@router.post("/people-search")
async def people_search(client_id: str, body: PeopleSearchInput, authorization: Optional[str] = Header(default=None)):
    """Busca por nome no Instagram (Apify, teto mensal): só a equipe Mugô, porque usa crédito pago."""
    cid = await agency(client_id, authorization)
    try:
        return await creators.people_search(cid, body.query, body.limit)
    except ValueError as exc:
        raise _invalid(exc) from None


@router.post("/search")
async def search_creators(client_id: str, body: SearchInput, authorization: Optional[str] = Header(default=None)):
    cid = await agency(client_id, authorization)
    try:
        return await creators.search(cid, body.network, body.query, body.limit)
    except ValueError as exc:
        raise _invalid(exc) from None


AI_ERRORS = {
    "AI_PROVIDER_NOT_CONFIGURED": (503, "IA não configurada no servidor."),
    "AI_PROVIDER_TIMEOUT": (504, "A IA demorou para responder. Tente novamente."),
}


@router.post("/suggest")
async def suggest_creators(client_id: str, body: SuggestInput, authorization: Optional[str] = Header(default=None)):
    cid, _ = await actor(client_id, authorization)
    try:
        return await creators.suggest(cid, body.campaign_type, body.brief, body.count)
    except StudioError as exc:
        status, detail = AI_ERRORS.get(exc.code) or _fallback_status(exc.code, (502, "A IA não conseguiu gerar sugestões agora."))
        raise HTTPException(status, detail) from None


@router.post("/compare")
async def compare_creators(client_id: str, body: CompareInput, authorization: Optional[str] = Header(default=None)):
    _, only = await reader(client_id, authorization)
    try:
        return {"creators": await creators.compare([str(i) for i in body.creator_ids], only_ids=only)}
    except ValueError as exc:
        raise _invalid(exc) from None


@router.get("/usage")
async def read_usage(client_id: str, authorization: Optional[str] = Header(default=None)):
    cid, only = await reader(client_id, authorization)
    summary = await creators.usage_summary(cid)
    # Custo da Apify e cota do YouTube são da conta Mugô: o cliente vê só o próprio consumo Meta.
    return summary if only is None else {"meta": summary["meta"]}


@router.get("/shortlists")
async def read_shortlists(client_id: str, authorization: Optional[str] = Header(default=None)):
    cid, _ = await reader(client_id, authorization)
    return {"shortlists": await creators.list_shortlists(cid)}


@router.post("/shortlists", status_code=201)
async def create_shortlist(client_id: str, body: ShortlistInput, authorization: Optional[str] = Header(default=None)):
    cid, _ = await actor(client_id, authorization)
    uid = await require_user_id(authorization)
    return await sb_insert("creator_shortlists", {**body.model_dump(), "client_id": cid, "created_by": uid})


@router.get("/shortlists/{shortlist_id}")
async def read_shortlist(client_id: str, shortlist_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid, _ = await reader(client_id, authorization)
    shortlist = await creators.get_shortlist(cid, str(shortlist_id))
    if not shortlist:
        raise HTTPException(404, "Shortlist não encontrada.")
    return shortlist


@router.delete("/shortlists/{shortlist_id}", status_code=204)
async def delete_shortlist(client_id: str, shortlist_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid, _ = await actor(client_id, authorization)
    deleted = await sb_delete("creator_shortlists", filters={"id": f"eq.{shortlist_id}", "client_id": f"eq.{cid}"})
    if not deleted:
        raise HTTPException(404, "Shortlist não encontrada.")


@router.post("/shortlists/{shortlist_id}/items", status_code=201)
async def add_shortlist_item(client_id: str, shortlist_id: UUID, body: ShortlistItemInput, authorization: Optional[str] = Header(default=None)):
    cid, only = await actor(client_id, authorization)
    uid = await require_user_id(authorization)
    if not await creators.get_shortlist(cid, str(shortlist_id)):
        raise HTTPException(404, "Shortlist não encontrada.")
    if (only is not None and str(body.creator_id) not in only) or not await sb_get_one_by("creators", filters={"id": f"eq.{body.creator_id}"}, select="id"):
        raise HTTPException(404, "Criador não encontrado.")
    await creators.link_creators(cid, [str(body.creator_id)])
    existing = await sb_get_one_by("creator_shortlist_items", filters={"shortlist_id": f"eq.{shortlist_id}", "creator_id": f"eq.{body.creator_id}", "client_id": f"eq.{cid}"})
    if existing:
        return existing
    return await sb_insert("creator_shortlist_items", {
        "shortlist_id": str(shortlist_id), "client_id": cid, "creator_id": str(body.creator_id),
        "notes": body.notes, "created_by": uid,
    })


@router.patch("/shortlists/{shortlist_id}/items/{item_id}")
async def update_shortlist_item(client_id: str, shortlist_id: UUID, item_id: UUID, body: ShortlistItemPatch, authorization: Optional[str] = Header(default=None)):
    cid, _ = await actor(client_id, authorization)
    patch = body.model_dump(exclude_unset=True)
    if not patch:
        raise HTTPException(422, "Nada para atualizar.")
    rows = await sb_update("creator_shortlist_items", filters={"id": f"eq.{item_id}", "shortlist_id": f"eq.{shortlist_id}", "client_id": f"eq.{cid}"}, patch=patch)
    if not rows:
        raise HTTPException(404, "Item não encontrado.")
    return rows[0]


@router.delete("/shortlists/{shortlist_id}/items/{item_id}", status_code=204)
async def delete_shortlist_item(client_id: str, shortlist_id: UUID, item_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid, _ = await actor(client_id, authorization)
    deleted = await sb_delete("creator_shortlist_items", filters={"id": f"eq.{item_id}", "shortlist_id": f"eq.{shortlist_id}", "client_id": f"eq.{cid}"})
    if not deleted:
        raise HTTPException(404, "Item não encontrado.")


# Mídia kit e valores (migração 000144): por empresa. Quem lê a empresa vê; agência e client_admin editam.
@router.get("/media-kits")
async def list_media_kits(client_id: str, authorization: Optional[str] = Header(default=None)):
    cid, only = await reader(client_id, authorization)
    return {"kits": await kits.list_kits(cid, only)}


@router.post("/media-kits/upload")
async def media_kit_upload(client_id: str, body: KitUploadInput, authorization: Optional[str] = Header(default=None)):
    cid, _ = await actor(client_id, authorization)
    try:
        return await kits.upload_target(cid, body.content_type)
    except StudioError as exc:
        raise HTTPException(422 if exc.code == "MEDIA_KIT_TYPE_INVALID" else 503, str(exc)) from None


@router.put("/{creator_id}/media-kit")
async def save_media_kit(client_id: str, creator_id: UUID, body: MediaKitInput, authorization: Optional[str] = Header(default=None)):
    cid, only = await actor(client_id, authorization)
    if not await creators.get_creator(str(creator_id), only_ids=only):
        raise HTTPException(404, "Criador não encontrado.")
    uid = await require_user_id(authorization)
    try:
        kit = await kits.save_kit(cid, str(creator_id), body.model_dump(mode="json"), user_id=uid)
    except StudioError as exc:
        raise HTTPException(422, str(exc)) from None
    await creators.link_creators(cid, [str(creator_id)])  # o criador passa a ser da marca
    return kit


# Rotas com parâmetro por último: /usage e /shortlists não podem cair aqui.
@router.get("/{creator_id}")
async def read_creator(client_id: str, creator_id: UUID, authorization: Optional[str] = Header(default=None)):
    _, only = await reader(client_id, authorization)
    creator = await creators.get_creator(str(creator_id), only_ids=only)
    if not creator:
        raise HTTPException(404, "Criador não encontrado.")
    return creator


@router.delete("/{creator_id}")
async def delete_creator(client_id: str, creator_id: UUID, scope: Optional[str] = Query(default=None, pattern="^(company|bank)$"),
                         authorization: Optional[str] = Header(default=None)):
    cid, only = await actor(client_id, authorization)
    if only is not None and str(creator_id) not in only:
        raise HTTPException(404, "Criador não encontrado.")
    bank = only is None and scope == "bank"  # tirar do banco inteiro só quando a agência pede
    if not await creators.remove_creator(cid, str(creator_id), agency=bank):
        raise HTTPException(404, "Criador não encontrado.")
    return {"ok": True, "scope": "bank" if bank else "company"}


@router.post("/{creator_id}/refresh")
async def refresh_creator(client_id: str, creator_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid, only = await actor(client_id, authorization)
    creator = await creators.get_creator(str(creator_id), only_ids=only)
    if not creator:
        raise HTTPException(404, "Criador não encontrado.")
    _agency_network(creator["network"], only)
    return await creators.refresh(cid, str(creator_id), only_ids=only)
