"""Gera a resposta com IA a partir dos trechos encontrados (técnica RAG).

RAG (Retrieval-Augmented Generation): em vez de mandar o PDF inteiro para a IA,
buscamos só os trechos relevantes e pedimos para ela responder *apenas* com base
neles, citando as páginas. Fica mais barato, mais rápido e reduz a chance de a IA
inventar coisas.
"""

import json
from collections.abc import AsyncIterator
from typing import Protocol

import httpx

INSTRUCOES = """Você é um assistente que responde perguntas sobre um documento.
Regras:
- Use SOMENTE as informações dos trechos fornecidos.
- Cite a página de onde tirou cada informação no formato [p. N].
- Se a resposta não estiver nos trechos, diga claramente que o documento não fala sobre isso.
- Responda em português do Brasil, de forma clara e organizada."""


def montar_prompt(pergunta: str, trechos: list[dict]) -> str:
    contexto = "\n\n".join(f"[p. {t['pagina']}]\n{t['texto']}" for t in trechos)
    return f"Trechos do documento:\n\n{contexto}\n\n---\nPergunta: {pergunta}"


class Gerador(Protocol):
    def responder(self, pergunta: str, trechos: list[dict], historico: list[dict]) -> AsyncIterator[str]: ...


class GeradorIA:
    """Cliente para qualquer API no formato da OpenAI, com resposta em streaming."""

    def __init__(self, chave: str, url_base: str, modelo: str, cliente: httpx.AsyncClient | None = None):
        self.chave, self.modelo = chave, modelo
        self.url = url_base.rstrip("/") + "/chat/completions"
        self.cliente = cliente or httpx.AsyncClient(timeout=60)

    async def responder(self, pergunta, trechos, historico):
        mensagens = [{"role": "system", "content": INSTRUCOES}, *historico[-6:],
                     {"role": "user", "content": montar_prompt(pergunta, trechos)}]
        corpo = {"model": self.modelo, "messages": mensagens, "temperature": 0.2, "stream": True}
        cabecalhos = {"Authorization": f"Bearer {self.chave}"}
        async with self.cliente.stream("POST", self.url, json=corpo, headers=cabecalhos) as resposta:
            if resposta.status_code != 200:
                erro = (await resposta.aread()).decode(errors="ignore")[:300]
                yield f"⚠️ A IA respondeu com erro {resposta.status_code}: {erro}"
                return
            # Streaming no formato SSE: linhas "data: {...}" até "data: [DONE]".
            async for linha in resposta.aiter_lines():
                if not linha.startswith("data: "):
                    continue
                dado = linha[6:].strip()
                if dado == "[DONE]":
                    break
                try:
                    pedaco = json.loads(dado)["choices"][0]["delta"].get("content")
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue
                if pedaco:
                    yield pedaco


class GeradorSemIA:
    """Usado quando não há chave de IA: mostra os trechos mais relevantes encontrados."""

    async def responder(self, pergunta, trechos, historico):
        if not trechos:
            yield "Não encontrei nada no documento relacionado a essa pergunta."
            return
        yield ("ℹ️ Modo sem IA: configure `IA_API_KEY` no `.env` para receber respostas escritas. "
               "Estes são os trechos mais relevantes que encontrei:\n\n")
        mais_relevantes = sorted(trechos, key=lambda t: t.get("relevancia", 0), reverse=True)
        for t in mais_relevantes[:3]:
            resumo = t["texto"][:400] + ("…" if len(t["texto"]) > 400 else "")
            yield f"**[p. {t['pagina']}]** {resumo}\n\n"
