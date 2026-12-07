"""Extração de texto do PDF e divisão em trechos (chunks)."""

import io
import re
from dataclasses import asdict, dataclass

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ErroDocumento(Exception):
    pass


@dataclass
class Trecho:
    id: int
    pagina: int
    texto: str

    def para_dict(self) -> dict:
        return asdict(self)


def extrair_paginas(conteudo: bytes) -> list[str]:
    """Devolve o texto de cada página do PDF."""
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        if leitor.is_encrypted:
            raise ErroDocumento("O PDF está protegido por senha.")
        paginas = [limpar(p.extract_text() or "") for p in leitor.pages]
    except PdfReadError as erro:
        raise ErroDocumento(f"Não consegui ler esse PDF: {erro}") from erro
    if not any(paginas):
        raise ErroDocumento("Não encontrei texto no PDF. Ele pode ser só imagem (escaneado).")
    return paginas


def limpar(texto: str) -> str:
    texto = re.sub(r"-\n(\w)", r"\1", texto)           # junta palavras hifenizadas no fim da linha
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def dividir(paginas: list[str], tamanho: int = 900, sobreposicao: int = 150) -> list[Trecho]:
    """Divide o texto em trechos de ~`tamanho` caracteres, tentando cortar no fim de frases.

    A sobreposição faz o final de um trecho se repetir no começo do próximo. Assim,
    uma resposta que fica bem na "emenda" entre dois trechos não se perde.
    """
    trechos: list[Trecho] = []
    for numero, texto in enumerate(paginas, start=1):
        inicio = 0
        while inicio < len(texto):
            fim = min(inicio + tamanho, len(texto))
            if fim < len(texto):
                # Procura um ponto final (ou quebra de linha) perto do fim para cortar ali.
                corte = max(texto.rfind(". ", inicio + tamanho // 2, fim), texto.rfind("\n", inicio + tamanho // 2, fim))
                if corte != -1:
                    fim = corte + 1
            pedaco = texto[inicio:fim].strip()
            if len(pedaco) > 20:
                trechos.append(Trecho(len(trechos), numero, pedaco))
            if fim >= len(texto):
                break
            inicio = max(fim - sobreposicao, inicio + 1)
    return trechos
