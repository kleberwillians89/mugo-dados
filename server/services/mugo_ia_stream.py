"""Resposta da Mugô IA aparecendo enquanto é escrita.

A IA devolve um JSON; aqui só o campo "answer" vira texto na tela. A auditoria anti-vazamento vale durante a escrita:
um pedaço do fim fica retido até dar para saber que não é o nome de outra marca, e ao achar um a tela para de receber.
A resposta final continua passando pela auditoria de sempre (``studio_llm.llm_json``)."""
from __future__ import annotations

import json
import re
from typing import Callable, Iterable, Optional

_START = re.compile(r'^\s*\{\s*"answer"\s*:\s*"')


def partial_answer(raw: str) -> tuple[str, bool]:
    """(texto até agora, terminou?) a partir do JSON ainda incompleto. Puro."""
    match = _START.match(raw)
    if not match:
        return "", False
    body, i, done = raw[match.end():], 0, False
    while i < len(body):
        if body[i] == '"':
            done = True
            break
        if body[i] == "\\":
            size = 6 if body[i + 1:i + 2] == "u" else 2
            if i + size > len(body):
                break  # escape pela metade: espera o resto
            i += size
        else:
            i += 1
    try:
        text = json.loads(f'"{body[:i]}"', strict=False)
    except ValueError:
        return "", False
    if text and 0xD800 <= ord(text[-1]) <= 0xDBFF:
        text = text[:-1]  # metade de um emoji
    return text, done


class AnswerStream:
    def __init__(self, terms: Iterable[str], emit: Callable[[str], None]):
        self._terms = list(terms)
        self._hold = max((len(t) for t in self._terms), default=0) + 8 if self._terms else 0
        self._emit = emit
        self._raw, self._sent, self._stopped = "", 0, False

    def feed(self, delta: Optional[str]) -> None:
        if self._stopped or not delta:
            return
        self._raw += delta
        text, done = partial_answer(self._raw)
        from .tenant_guard import find_leaks
        if self._terms and find_leaks(text, self._terms):
            self._stopped = True
            return
        ready = text if done else text[:max(0, len(text) - self._hold)]
        if len(ready) > self._sent:
            self._emit(ready[self._sent:])
            self._sent = len(ready)
