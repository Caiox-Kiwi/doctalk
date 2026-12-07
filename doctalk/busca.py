"""Busca dos trechos mais relevantes para uma pergunta, com BM25 implementado do zero.

BM25 é o algoritmo clássico de ranqueamento usado por motores de busca (Elasticsearch,
Lucene). A ideia:
  - uma palavra da pergunta que aparece muito num trecho deixa ele mais relevante (TF),
    mas com retorno decrescente (saturação controlada por k1);
  - palavras raras no documento valem mais que palavras comuns (IDF);
  - trechos muito longos são penalizados para não ganharem só por terem mais texto (b).
"""

import math
import re
import unicodedata
from collections import Counter

STOPWORDS = set("""
a o as os um uma uns umas de do da dos das no na nos nas em por para pra com sem sob sobre
e ou mas que se como qual quais quando onde quem cujo ao aos à às pelo pela pelos pelas
é são foi foram ser estar está estão era eram há tem têm ter isso isto esse essa este esta
eu tu ele ela nós vós eles elas me te lhe nos vos lhes meu minha seu sua seus suas nosso
não sim já mais muito muita também só ainda então porque pois entre até após depois antes
the of and to in is are for on with as by be this that it from or an
""".split())


def tokenizar(texto: str) -> list[str]:
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    tokens = []
    for palavra in re.findall(r"[a-z0-9]+", texto):
        if palavra in STOPWORDS or len(palavra) < 2:
            continue
        tokens.append(radical(palavra))
    return tokens


def radical(palavra: str) -> str:
    """Stemming bem simples para português: trata plural e algumas terminações comuns.
    "contratos" -> "contrat", "contratação" -> "contrat"."""
    for sufixo in ("acoes", "acao", "mente", "idade", "ismos", "ismo", "istas", "ista", "ores", "oes", "aes", "ais", "eis", "es", "os", "as", "or", "o", "a", "s", "e"):
        if palavra.endswith(sufixo) and len(palavra) - len(sufixo) >= 4:
            return palavra[: -len(sufixo)]
    return palavra


class IndiceBM25:
    def __init__(self, textos: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenizar(t)) for t in textos]
        self.tamanhos = [sum(d.values()) for d in self.docs]
        self.media_tamanho = (sum(self.tamanhos) / len(self.tamanhos)) if self.docs else 0
        n = len(self.docs)
        frequencia_doc = Counter(termo for d in self.docs for termo in d)
        self.idf = {t: math.log(1 + (n - df + 0.5) / (df + 0.5)) for t, df in frequencia_doc.items()}

    def pontuar(self, consulta: str) -> list[float]:
        termos = tokenizar(consulta)
        pontos = []
        for doc, tamanho in zip(self.docs, self.tamanhos):
            total = 0.0
            for termo in termos:
                tf = doc.get(termo, 0)
                if not tf:
                    continue
                normalizacao = 1 - self.b + self.b * tamanho / (self.media_tamanho or 1)
                total += self.idf.get(termo, 0) * tf * (self.k1 + 1) / (tf + self.k1 * normalizacao)
            pontos.append(total)
        return pontos

    def buscar(self, consulta: str, k: int = 5) -> list[tuple[int, float]]:
        """Devolve os k melhores (índice, pontuação), só os que têm pontuação > 0."""
        pontos = self.pontuar(consulta)
        melhores = sorted(range(len(pontos)), key=lambda i: pontos[i], reverse=True)[:k]
        return [(i, pontos[i]) for i in melhores if pontos[i] > 0]
