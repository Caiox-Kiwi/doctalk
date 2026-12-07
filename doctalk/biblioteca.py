"""Guarda os documentos enviados (em arquivos JSON) e o índice de busca de cada um."""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .busca import IndiceBM25
from .documento import Trecho, dividir, extrair_paginas


class Biblioteca:
    def __init__(self, pasta: str | Path = "dados/documentos"):
        self.pasta = Path(pasta)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self._indices: dict[str, IndiceBM25] = {}  # cache em memória

    def _arquivo(self, doc_id: str) -> Path:
        if not doc_id.isalnum():  # impede truques como "../../etc"
            raise KeyError(doc_id)
        return self.pasta / f"{doc_id}.json"

    def adicionar(self, nome: str, conteudo: bytes) -> dict:
        paginas = extrair_paginas(conteudo)
        trechos = dividir(paginas)
        doc = {
            "id": uuid.uuid4().hex[:12],
            "nome": nome,
            "paginas": len(paginas),
            "caracteres": sum(len(p) for p in paginas),
            "criado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "trechos": [t.para_dict() for t in trechos],
        }
        self._arquivo(doc["id"]).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return self.resumo(doc)

    def obter(self, doc_id: str) -> dict:
        arquivo = self._arquivo(doc_id)
        if not arquivo.exists():
            raise KeyError(doc_id)
        return json.loads(arquivo.read_text(encoding="utf-8"))

    def listar(self) -> list[dict]:
        docs = [json.loads(a.read_text(encoding="utf-8")) for a in self.pasta.glob("*.json")]
        return sorted((self.resumo(d) for d in docs), key=lambda d: d["criado_em"], reverse=True)

    def remover(self, doc_id: str) -> bool:
        arquivo = self._arquivo(doc_id)
        self._indices.pop(doc_id, None)
        if not arquivo.exists():
            return False
        arquivo.unlink()
        return True

    def buscar(self, doc_id: str, pergunta: str, k: int = 5) -> list[dict]:
        doc = self.obter(doc_id)
        if doc_id not in self._indices:
            self._indices[doc_id] = IndiceBM25([t["texto"] for t in doc["trechos"]])
        resultados = self._indices[doc_id].buscar(pergunta, k)
        # Devolve na ordem do documento, que deixa o contexto mais natural para a IA.
        escolhidos = sorted((doc["trechos"][i] | {"relevancia": round(p, 2)} for i, p in resultados), key=lambda t: t["id"])
        return escolhidos

    @staticmethod
    def resumo(doc: dict) -> dict:
        return {k: doc[k] for k in ("id", "nome", "paginas", "caracteres", "criado_em")} | {"trechos": len(doc["trechos"])}


__all__ = ["Biblioteca", "Trecho"]
