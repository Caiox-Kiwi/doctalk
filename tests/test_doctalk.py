import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from doctalk.app import criar_app
from doctalk.biblioteca import Biblioteca
from doctalk.busca import IndiceBM25, radical, tokenizar
from doctalk.documento import ErroDocumento, dividir, extrair_paginas, limpar
from doctalk.ia import GeradorIA, GeradorSemIA, montar_prompt

PAGINAS = [
    "Contrato de prestação de serviços. O contratante pagará o valor mensal de R$ 2.500,00 até o dia 10 de cada mês.",
    "Cláusula de rescisão: qualquer parte pode encerrar o contrato com aviso prévio de 30 dias, sem multa.",
    "Disposições gerais: o foro eleito é a comarca de São Paulo. Este documento tem validade de 12 meses.",
]


def criar_pdf(paginas: list[str]) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    for texto in paginas:
        y = 800
        for i in range(0, len(texto), 80):
            c.drawString(40, y, texto[i:i + 80])
            y -= 16
        c.showPage()
    c.save()
    return buffer.getvalue()


# ------------------------------------------------------------ documento

def test_extrair_paginas_do_pdf():
    paginas = extrair_paginas(criar_pdf(PAGINAS))
    assert len(paginas) == 3
    assert "Cláusula de rescisão" in paginas[1]


def test_pdf_sem_texto():
    with pytest.raises(ErroDocumento, match="escaneado"):
        extrair_paginas(criar_pdf(["", ""]))


def test_pdf_corrompido():
    with pytest.raises(ErroDocumento):
        extrair_paginas(b"%PDF-1.4 isso nao e um pdf de verdade")


def test_limpar_junta_hifenizacao():
    assert limpar("pres-\ntação   de\tserviços") == "prestação de serviços"


def test_dividir_respeita_tamanho_paginas_e_sobreposicao():
    frase = "Esta é uma frase de teste sobre algoritmos. "
    trechos = dividir([frase * 60, "Página dois curtinha, mas com texto."], tamanho=300, sobreposicao=50)
    assert all(len(t.texto) <= 300 for t in trechos)
    assert trechos[-1].pagina == 2
    assert [t.id for t in trechos] == list(range(len(trechos)))
    # sobreposição: o fim de um trecho aparece no começo do próximo
    assert trechos[0].texto[-30:] in trechos[1].texto


# ------------------------------------------------------------ busca

def test_tokenizar_remove_acentos_stopwords_e_aplica_radical():
    assert tokenizar("A Rescisão dos Contratos") == ["rescisa", "contrat"]
    assert radical("contratos") == radical("contrato") == "contrat"


def test_bm25_encontra_o_trecho_certo():
    indice = IndiceBM25(PAGINAS)
    assert indice.buscar("como faço para rescindir o contrato? tem multa?")[0][0] == 1
    assert indice.buscar("qual o valor mensal a pagar")[0][0] == 0
    assert indice.buscar("onde é o foro")[0][0] == 2


def test_bm25_sem_resultado():
    assert IndiceBM25(PAGINAS).buscar("receita de bolo de chocolate") == []


def test_bm25_palavra_rara_vale_mais():
    indice = IndiceBM25(["gato gato cachorro", "cachorro peixe", "cachorro papagaio"])
    assert indice.buscar("gato cachorro")[0][0] == 0


# ------------------------------------------------------------ IA

def test_prompt_inclui_paginas():
    prompt = montar_prompt("Tem multa?", [{"pagina": 2, "texto": "sem multa"}])
    assert "[p. 2]" in prompt and "Tem multa?" in prompt


@pytest.mark.anyio
async def test_gerador_ia_le_streaming():
    linhas = [
        'data: {"choices":[{"delta":{"content":"Não há "}}]}',
        'data: {"choices":[{"delta":{"content":"multa [p. 2]."}}]}',
        "data: [DONE]",
    ]

    def responder(req: httpx.Request):
        corpo = json.loads(req.content)
        assert corpo["stream"] is True and req.headers["authorization"] == "Bearer chave"
        return httpx.Response(200, text="\n\n".join(linhas))

    gerador = GeradorIA("chave", "https://api.exemplo/v1", "modelo", httpx.AsyncClient(transport=httpx.MockTransport(responder)))
    pedacos = [p async for p in gerador.responder("tem multa?", [{"pagina": 2, "texto": "sem multa"}], [])]
    assert "".join(pedacos) == "Não há multa [p. 2]."


@pytest.mark.anyio
async def test_gerador_ia_mostra_erro_da_api():
    cliente = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, text="chave inválida")))
    pedacos = [p async for p in GeradorIA("x", "https://a/v1", "m", cliente).responder("oi", [], [])]
    assert "401" in pedacos[0]


@pytest.fixture
def anyio_backend():
    return "asyncio"


# ------------------------------------------------------------ API

class GeradorFalso:
    async def responder(self, pergunta, trechos, historico):
        yield f"{len(trechos)} trechos; "
        yield f"histórico com {len(historico)} mensagens"


def ler_sse(texto: str) -> tuple[list, str]:
    fontes, resposta = [], ""
    for evento in texto.strip().split("\n\n"):
        tipo = next((l[7:] for l in evento.splitlines() if l.startswith("event: ")), None)
        dado = next(l[6:] for l in evento.splitlines() if l.startswith("data: "))
        if tipo == "fontes":
            fontes = json.loads(dado)
        elif tipo is None:
            resposta += json.loads(dado)
    return fontes, resposta


@pytest.fixture
def cliente(tmp_path):
    return TestClient(criar_app(Biblioteca(tmp_path), GeradorFalso()))


def test_fluxo_completo(cliente):
    r = cliente.post("/api/documentos", files={"arquivo": ("contrato.pdf", criar_pdf(PAGINAS), "application/pdf")})
    assert r.status_code == 201
    doc = r.json()
    assert doc["paginas"] == 3 and doc["nome"] == "contrato.pdf"
    assert [d["id"] for d in cliente.get("/api/documentos").json()] == [doc["id"]]

    r = cliente.post(f"/api/documentos/{doc['id']}/perguntar",
                     json={"pergunta": "Posso rescindir sem multa?", "historico": [{"role": "user", "content": "oi"}]})
    assert r.headers["content-type"].startswith("text/event-stream")
    fontes, resposta = ler_sse(r.text)
    assert fontes[0]["pagina"] == 2
    assert resposta.endswith("histórico com 1 mensagens")

    trecho = cliente.get(f"/api/documentos/{doc['id']}/trechos/{fontes[0]['id']}").json()
    assert "rescisão" in trecho["texto"]

    assert cliente.delete(f"/api/documentos/{doc['id']}").status_code == 204
    assert cliente.post(f"/api/documentos/{doc['id']}/perguntar", json={"pergunta": "x"}).status_code == 404


def test_upload_invalido(cliente):
    assert cliente.post("/api/documentos", files={"arquivo": ("a.txt", b"oi", "text/plain")}).status_code == 400
    assert cliente.post("/api/documentos", files={"arquivo": ("falso.pdf", b"nao sou pdf", "application/pdf")}).status_code == 400
    assert cliente.post("/api/documentos", files={"arquivo": ("vazio.pdf", criar_pdf([""]), "application/pdf")}).status_code == 422


def test_id_malicioso_nao_acessa_outros_arquivos(cliente):
    assert cliente.delete("/api/documentos/..%2F..%2Fsegredo").status_code == 404


@pytest.mark.anyio
async def test_modo_sem_ia_mostra_trechos():
    pedacos = [p async for p in GeradorSemIA().responder("multa", [{"pagina": 2, "texto": "sem multa"}], [])]
    assert "[p. 2]" in "".join(pedacos)
