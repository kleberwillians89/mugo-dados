"""Chamada central à OpenAI com credencial e modelo resolvidos por empresa."""
from __future__ import annotations

import json
import os
from typing import Any, Dict

import httpx

# Orientação criativa trazida do iAgência (creative_guidance + "regras de ouro"),
# aplicada a todo texto gerado pelo Studio.
CREATIVE_GUIDANCE = """ORIENTAÇÃO CRIATIVA (vale para tudo que você escrever):
- Parta dos DADOS da marca: o que já performou, o que o cliente aprovou, o que ele pediu para mudar, campanhas que venderam e metas do mês.
- Respeite a voz da marca. Humor, emoção e linguagem popular só quando o perfil permitir.
- Busque uma observação concreta sobre o público e ligue a um diferencial real do produto ou da marca.
- Prefira detalhes específicos e frases curtas (parágrafos de até 3 linhas). Nada que sirva para qualquer concorrente.
- Proibido clichê: "alavancar", "jornada", "transformar", "descubra o segredo", "fique por dentro", "não perca", "imperdível".
- Não invente benefícios, números, preços, depoimentos, garantias, urgência nem promoções que não estejam nos dados.
- Repita o que o cliente aprovou como REFERÊNCIA de tom, nunca como cópia; evite o que ele pediu para ajustar.
- Varie abertura, argumento e CTA entre peças.
- Revise em silêncio: aderência à marca, especificidade, clareza e veracidade. Português do Brasil, salvo quando a regra de IDIOMA do pedido disser outro."""

BANNED_CLICHES = ("alavancar", "jornada", "transformar", "descubra o segredo", "fique por dentro", "não perca", "imperdível")


def profile_model() -> str:
    """Modelo mais forte só para o perfil da marca (roda pouco: no botão e uma vez por mês)."""
    return (os.getenv("OPENAI_PROFILE_MODEL") or "gpt-4.1").strip()


# Modelo por tarefa: o que é estratégico (planejar, campanha, documento, mídia, criadores, análise do mês) roda no modelo
# forte; respostas rápidas (comentários, Direct, WhatsApp) e tarefas técnicas seguem no padrão da empresa.
STRONG_PURPOSES = ("estrategia", "criadores")


def strategy_model() -> str:
    return (os.getenv("OPENAI_STRATEGY_MODEL") or profile_model()).strip()


def task_model(model: str | None, *, brand: str | None = None, tier: str | None = None) -> str | None:
    """Modelo pedido explicitamente vence; senão, tarefa estratégica (pela finalidade ou ``tier="forte"``) usa o forte."""
    if model:
        return model
    if tier == "forte" or (brand in STRONG_PURPOSES and tier != "leve"):
        return strategy_model()
    return None


def _accepts_temperature(model: str) -> bool:
    # Modelos de raciocínio (o1/o3/o4, gpt-5) não aceitam temperature.
    low = model.lower()
    return not (low.startswith(("o1", "o3", "o4", "gpt-5")))


async def llm_json(*, instructions: str, prompt: str, schema_name: str, schema: Dict[str, Any],
                   temperature: float = 0.6, timeout: float = 90, model: str | None = None,
                   images: tuple | list = (), client_id: str | None = None, leak_check: bool = True,
                   guidance: bool = True, max_output_tokens: int | None = None,
                   brand: str | None = None, tier: str | None = None,
                   on_text: Any = None) -> Dict[str, Any]:
    """Resposta da IA em JSON. Com a marca conhecida (client_id ou a empresa já autorizada na requisição),
    passa pela auditoria anti-vazamento: citou outra marca da Mugô → refaz 1 vez avisando; citou de novo → bloqueia.

    ``guidance=False`` não anexa a orientação criativa (para conversas que não escrevem peças: menos tokens).
    ``max_output_tokens`` limita o tamanho da resposta.
    ``brand`` (atendimento, conteudo, estrategia, dados, criadores) anexa o cérebro da marca às instruções.
    ``tier`` ("forte"/"leve") força o modelo; sem ele, estratégia e criadores usam o modelo forte (``task_model``)."""
    model = task_model(model, brand=brand, tier=tier)
    cid = client_id
    if cid is None and leak_check:
        from .tenant import _REQUEST_CLIENT
        cid = _REQUEST_CLIENT.get()
    if cid is None:
        from .tenant import _REQUEST_CLIENT
        cid = _REQUEST_CLIENT.get()
    if brand and cid:
        from .brand_brain import brand_block
        block = await brand_block(cid, brand)
        if block:
            instructions = f"{instructions}\n\n{block}"
    context_markers = ("perfil da marca", "contexto estratégico", "contexto do negócio", "memória da marca",
                       "conhecimento da marca", "conhecimento_da_marca", "brand_memory", "brand_context", '"marca"', '"negocio"')
    if cid and (brand or any(marker in prompt.casefold() for marker in context_markers)):
        instructions += (
            "\n\nGOVERNANÇA DA MARCA: ao utilizar o contexto, Perfil e Contexto Estratégico salvos pela equipe "
            "prevalecem sobre memória aprendida, históricos e documentos. Correções humanas salvas prevalecem "
            "sobre material original. Em extrações e importações, descreva fielmente a fonte para revisão; "
            "não trate propostas de alteração como fatos oficiais antes de confirmação humana."
            " Aprovações finais são evidências editoriais complementares, não regras permanentes. "
            "Pedido de ajuste não é conteúdo aprovado; planejamento aprovado não aprova peças. "
            "Desempenho, comentários, referências e Biblioteca são sinais contextuais; nunca sobrescrevem diretrizes manuais. "
            "Não reutilize promoções, preços ou condições antigas como fatos atuais apenas porque foram aprovados."
        )
    extra = {"guidance": guidance, "max_output_tokens": max_output_tokens, "client_id": cid}
    if on_text is not None:
        # Texto aparecendo enquanto é escrito: passa pela mesma auditoria de marca, trecho a trecho.
        from .mugo_ia_stream import AnswerStream
        from .tenant_guard import leak_terms as _terms
        extra["on_delta"] = AnswerStream(await _terms(cid) if cid else [], on_text).feed
    data = await _llm_json_once(instructions=instructions, prompt=prompt, schema_name=schema_name, schema=schema,
                                temperature=temperature, timeout=timeout, model=model, images=images, **extra)
    if not (leak_check and cid):
        return data
    from .brand_guard import flatten
    from .tenant_guard import find_leaks, leak_terms
    terms = await leak_terms(cid)
    found = find_leaks(flatten(data), terms) if terms else []
    if not found:
        return data
    extra.pop("on_delta", None)
    if on_text is not None:
        on_text(None)  # apaga o rascunho da tela: a resposta será refeita
    print(f"[tenant_guard] leak schema={schema_name} client_id={cid} terms={len(found)} action=retry")
    warn = ("\n\nREGRA DE CONFIDENCIALIDADE: esta resposta é só para esta marca. NUNCA cite estas outras marcas, "
            f"que são de outros clientes da agência: {', '.join(found)}.")
    data = await _llm_json_once(instructions=instructions + warn, prompt=prompt, schema_name=schema_name, schema=schema,
                                temperature=temperature, timeout=timeout, model=model, images=images, **extra)
    again = find_leaks(flatten(data), terms)
    if again:
        print(f"[tenant_guard] leak schema={schema_name} client_id={cid} terms={len(again)} action=blocked")
        from .studio_calendar import StudioError
        raise StudioError("AI_TENANT_LEAK", "A IA citou outra marca atendida pela Mugô e a resposta foi bloqueada.")
    return data


async def _llm_json_once(*, instructions: str, prompt: str, schema_name: str, schema: Dict[str, Any],
                         temperature: float = 0.6, timeout: float = 90, model: str | None = None,
                         images: tuple | list = (), guidance: bool = True,
                         max_output_tokens: int | None = None, client_id: str | None = None,
                         on_delta: Any = None) -> Dict[str, Any]:
    from .ai_summary import _extract_output_text
    from .ai_usage import track, track_response
    from .studio_calendar import StudioError

    from .ai_runtime import AiRuntimeError, bounded_output_tokens, resolve
    try:
        runtime = await resolve(client_id, requested_model=model)
    except AiRuntimeError as exc:
        raise StudioError(exc.code, exc.message) from None
    operation = "mugo_ia" if schema_name == "mugo_ia" else "default"
    for schema_kind in ("matrix", "calendar", "chat"):
        if schema_kind in schema_name:
            operation = schema_kind
            break
    if runtime.provider != "openai":
        from .ai_providers import structured_json
        try:
            return await structured_json(runtime, instructions=f"{instructions}\n\n{CREATIVE_GUIDANCE}" if guidance else instructions,
                                         prompt=prompt, schema=schema, feature=schema_name, operation=operation,
                                         images=images, max_output_tokens=max_output_tokens, timeout=timeout)
        except AiRuntimeError as exc:
            raise StudioError(exc.code, exc.message) from None
    api_key = runtime.api_key
    chosen = runtime.model
    # Imagens (data URLs já baixadas por nós) vão junto do texto, na mesma mensagem.
    user_input: Any = prompt
    if images:
        user_input = [{"role": "user", "content": [{"type": "input_text", "text": prompt},
                                                   *({"type": "input_image", "image_url": url, "detail": "low"} for url in images)]}]
    payload: Dict[str, Any] = {
        "model": chosen,
        "instructions": f"{instructions}\n\n{CREATIVE_GUIDANCE}" if guidance else instructions,
        "input": user_input,
        "text": {"format": {"type": "json_schema", "name": schema_name, "schema": schema, "strict": True}},
    }
    if _accepts_temperature(chosen):
        payload["temperature"] = temperature
    payload["max_output_tokens"] = bounded_output_tokens(operation, max_output_tokens, chosen)
    streamed: Dict[str, Any] | None = None
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if on_delta is None:
                response = await client.post("https://api.openai.com/v1/responses",
                                             headers={"Authorization": f"Bearer {api_key}"}, json=payload)
            else:
                async with client.stream("POST", "https://api.openai.com/v1/responses",
                                         headers={"Authorization": f"Bearer {api_key}"}, json={**payload, "stream": True}) as response:
                    if response.status_code >= 400:
                        await response.aread()
                    else:
                        streamed = await _read_stream(response, on_delta)
    except httpx.TimeoutException:
        track(feature=schema_name, model=chosen, client_id=client_id, credential_mode=runtime.mode, error_code="timeout")
        raise StudioError("AI_PROVIDER_TIMEOUT") from None
    except httpx.HTTPError:
        track(feature=schema_name, model=chosen, client_id=client_id, credential_mode=runtime.mode, error_code="network")
        raise StudioError("AI_PROVIDER_ERROR") from None
    if streamed is not None:
        failure = streamed.get("error_code")
        track(feature=schema_name, model=chosen, client_id=client_id, credential_mode=runtime.mode,
              body=streamed["body"], error_code=failure)
        if failure:
            print(f"[studio][llm] schema={schema_name} model={chosen} stream_error={failure}")
            raise StudioError(provider_error_code(failure), failure)
    else:
        track_response(response, feature=schema_name, model=chosen, client_id=client_id, credential_mode=runtime.mode)
    if response.status_code >= 400:
        detail = provider_error_detail(response)
        print(f"[studio][llm] schema={schema_name} model={chosen} credential_mode={runtime.mode} images={len(images)} status={response.status_code} detail={detail}")
        raise StudioError(provider_error_code(detail), detail)
    try:
        body = streamed["body"] if streamed is not None else response.json()
        if isinstance(body, dict) and body.get("status") == "incomplete":
            reason = str((body.get("incomplete_details") or {}).get("reason") or "?")
            print(f"[studio][llm] schema={schema_name} model={chosen} status=incomplete reason={reason} max_output_tokens={max_output_tokens}")
        data = json.loads(streamed["text"] if streamed is not None else _extract_output_text(body))
    except (ValueError, TypeError):
        raise StudioError("AI_INVALID_OUTPUT") from None
    if not isinstance(data, dict):
        raise StudioError("AI_INVALID_OUTPUT")
    return data


async def _read_stream(response: Any, on_delta: Any) -> Dict[str, Any]:
    """Eventos da Responses API → {text, body, error_code}. Sem o evento final, a resposta é tratada como incompleta."""
    text, body, error = "", {}, None
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "response.output_text.delta":
            delta = str(event.get("delta") or "")
            text += delta
            on_delta(delta)
        elif kind in ("response.completed", "response.incomplete"):
            body = event.get("response") or {}
        elif kind in ("response.failed", "error"):
            body = event.get("response") or {}
            detail = body.get("error") or event.get("error") or event
            code = str((detail or {}).get("code") or "failed")[:60] if isinstance(detail, dict) else "failed"
            error = ("http_429:" if "rate_limit" in code else "http_500:") + code
    if not body and not error:
        error = "http_500:stream_interrupted"
    return {"text": text, "body": body, "error_code": error}


def provider_error_detail(response: Any) -> str:
    """'http_429:insufficient_quota', 'http_401:invalid_api_key'… Só status e código: nunca o corpo inteiro."""
    detail = f"http_{getattr(response, 'status_code', '?')}"
    try:
        err = (response.json() or {}).get("error") or {}
        code = str(err.get("code") or err.get("type") or "").strip()[:60]
    except Exception:  # noqa: BLE001
        code = ""
    return f"{detail}:{code}" if code else detail


def provider_error_code(detail: str) -> str:
    """Traduz o erro da OpenAI num código que a tela explica (sem crédito, chave, limite por minuto...)."""
    if any(code in detail for code in ("insufficient_quota", "billing_hard_limit", "credit_balance_exhausted")):
        return "AI_PROVIDER_QUOTA"
    if detail.startswith("http_401") or "invalid_api_key" in detail:
        return "AI_PROVIDER_AUTH"
    if detail.startswith("http_403"):
        return "AI_PROVIDER_PERMISSION"
    if detail.startswith("http_404") or "model_not_found" in detail:
        return "AI_MODEL_UNAVAILABLE"
    if detail.startswith("http_429"):
        return "AI_PROVIDER_RATE"
    if detail.startswith("http_400") or detail.startswith("http_404"):
        return "AI_PROVIDER_REQUEST"
    return "AI_PROVIDER_ERROR"


def obj(properties: Dict[str, Any]) -> Dict[str, Any]:
    """Schema estrito: todos os campos obrigatórios, nada além deles."""
    return {"type": "object", "additionalProperties": False, "properties": properties, "required": list(properties)}


STR = {"type": "string"}
INT = {"type": "integer"}
NUM = {"type": "number"}


def arr(items: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "array", "items": items}


def flag_words(text: str, extra: tuple | list = ()) -> list[str]:
    low = (text or "").lower()
    return sorted({w for w in (*BANNED_CLICHES, *(x.lower() for x in extra if x)) if w and w in low})
