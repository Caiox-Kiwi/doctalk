"""API e interface web do DocTalk."""

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .biblioteca import Biblioteca
from .documento import ErroDocumento
from .ia import Gerador, GeradorIA, GeradorSemIA

ESTATICOS = Path(__file__).parent / "static"
TAMANHO_MAXIMO = 20 * 1024 * 1024  # 20 MB


class Mensagem(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=8000)


class Pergunta(BaseModel):
    pergunta: str = Field(min_length=1, max_length=2000)
    historico: list[Mensagem] = Field(default_factory=list, max_length=20)


def gerador_padrao() -> Gerador:
    chave = os.getenv("IA_API_KEY")
    if not chave:
        return GeradorSemIA()
    return GeradorIA(chave, os.getenv("IA_BASE_URL", "https://api.groq.com/openai/v1"),
                     os.getenv("IA_MODELO", "llama-3.3-70b-versatile"))


def criar_app(biblioteca: Biblioteca | None = None, gerador: Gerador | None = None) -> FastAPI:
    biblioteca = biblioteca or Biblioteca(os.getenv("DT_PASTA", "dados/documentos"))
    gerador = gerador or gerador_padrao()

    app = FastAPI(title="DocTalk", description="Converse com seus PDFs")
    app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")

    @app.get("/", include_in_schema=False)
    def inicio():
        return FileResponse(ESTATICOS / "index.html")

    @app.get("/api/status")
    def status():
        return {"ia": not isinstance(gerador, GeradorSemIA)}

    @app.get("/api/documentos")
    def listar():
        return biblioteca.listar()

    @app.post("/api/documentos", status_code=201)
    async def enviar(arquivo: UploadFile):
        if not (arquivo.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400, "Envie um arquivo .pdf")
        conteudo = await arquivo.read(TAMANHO_MAXIMO + 1)
        if len(conteudo) > TAMANHO_MAXIMO:
            raise HTTPException(413, "O PDF pode ter no máximo 20 MB")
        if not conteudo.startswith(b"%PDF"):
            raise HTTPException(400, "Esse arquivo não parece ser um PDF válido")
        try:
            return biblioteca.adicionar(arquivo.filename, conteudo)
        except ErroDocumento as erro:
            raise HTTPException(422, str(erro)) from erro

    @app.delete("/api/documentos/{doc_id}", status_code=204)
    def remover(doc_id: str):
        try:
            if not biblioteca.remover(doc_id):
                raise KeyError(doc_id)
        except KeyError:
            raise HTTPException(404, "Documento não encontrado")

    @app.get("/api/documentos/{doc_id}/trechos/{trecho_id}")
    def trecho(doc_id: str, trecho_id: int):
        try:
            return biblioteca.obter(doc_id)["trechos"][trecho_id]
        except (KeyError, IndexError):
            raise HTTPException(404, "Trecho não encontrado")

    @app.post("/api/documentos/{doc_id}/perguntar")
    async def perguntar(doc_id: str, dados: Pergunta):
        try:
            trechos = biblioteca.buscar(doc_id, dados.pergunta)
        except KeyError:
            raise HTTPException(404, "Documento não encontrado")

        async def eventos():
            # Server-Sent Events: primeiro as fontes, depois a resposta pedaço por pedaço.
            fontes = [{"id": t["id"], "pagina": t["pagina"], "previa": t["texto"][:160]} for t in trechos]
            yield f"event: fontes\ndata: {json.dumps(fontes, ensure_ascii=False)}\n\n"
            historico = [m.model_dump() for m in dados.historico]
            async for pedaco in gerador.responder(dados.pergunta, trechos, historico):
                yield f"data: {json.dumps(pedaco, ensure_ascii=False)}\n\n"
            yield "event: fim\ndata: {}\n\n"

        return StreamingResponse(eventos(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def principal() -> None:
    import uvicorn

    from .config import carregar_env
    carregar_env()
    porta = int(os.getenv("PORTA", "8100"))
    app = criar_app()
    print(f"DocTalk em http://localhost:{porta}")
    if not os.getenv("IA_API_KEY"):
        print("Sem IA_API_KEY: rodando em modo busca (mostra os trechos relevantes).")
    uvicorn.run(app, host="127.0.0.1", port=porta, log_level="warning")
