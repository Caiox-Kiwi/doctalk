# 💬 DocTalk: converse com seus PDFs

Envie um PDF (contrato, apostila, artigo, edital) e faça perguntas em linguagem natural. As respostas usam **só o conteúdo do documento** e **citam a página** de onde cada informação saiu. Clicando na citação, você vê o trecho original.

Feito com **Python + FastAPI**, usando a técnica **RAG** (Retrieval-Augmented Generation), com o algoritmo de busca **BM25 implementado do zero** e respostas em **streaming**.

![Captura de tela](docs/screenshot.png)

## Funcionalidades

- **Upload de PDF** com arrastar e soltar
- **Extração de texto** página por página, com limpeza (junta palavras hifenizadas, espaços)
- **Busca dos trechos relevantes** com BM25 + stemming para português
- **Chat com IA** baseado no documento, com memória das últimas mensagens
- **Citações clicáveis** `[p. 3]` que abrem o trecho original
- **Streaming:** a resposta aparece enquanto é gerada, como no ChatGPT
- **Vários documentos**, cada um com sua conversa
- **Modo busca sem IA:** sem chave configurada, mostra os trechos mais relevantes

## Como funciona (RAG)

```
PDF ──► extrair texto ──► dividir em trechos ──► índice BM25
                                                     │
pergunta ──────────────────────────► buscar os 5 trechos mais relevantes
                                                     │
                     IA recebe: instruções + trechos [p. N] + pergunta
                                                     │
                          resposta com citações ◄────┘ (streaming via SSE)
```

Em vez de mandar o PDF inteiro para a IA (caro, lento e limitado pelo tamanho do contexto), o DocTalk acha os trechos que importam e pede para a IA responder **só com base neles**. Isso reduz bastante as respostas inventadas ("alucinações").

### Detalhes da implementação

- **Divisão em trechos com sobreposição:** trechos de ~900 caracteres, cortados de preferência no fim de uma frase, com 150 caracteres repetidos entre um trecho e o próximo. Assim, a informação que cai na "emenda" não se perde.
- **BM25** (o mesmo algoritmo base do Elasticsearch):
  - **TF com saturação:** repetir a palavra ajuda, mas cada repetição ajuda menos
  - **IDF:** palavras raras no documento valem mais
  - **normalização por tamanho:** trechos longos não ganham só por terem mais texto
- **Pré-processamento em português:** remove acentos e stopwords ("de", "que", "para"...) e aplica um stemmer simples ("contratos" e "contratação" viram `contrat`).
- **Server-Sent Events:** a API envia primeiro as fontes e depois a resposta em pedaços. O front-end lê o stream com `ReadableStream`.

## Como rodar

Requisitos: Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate           # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # Linux/Mac: cp .env.example .env

python -m doctalk                # http://localhost:8100
python -m pytest                 # 16 testes
```

**IA:** crie uma chave grátis em [console.groq.com](https://console.groq.com/keys) e coloque em `IA_API_KEY`. Funciona com qualquer API compatível com a da OpenAI (OpenAI, Groq, Gemini, OpenRouter): basta trocar `IA_BASE_URL` e `IA_MODELO`.

## API

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/api/documentos` | Envia um PDF (multipart, campo `arquivo`) |
| `GET` | `/api/documentos` | Lista os documentos |
| `DELETE` | `/api/documentos/{id}` | Remove |
| `POST` | `/api/documentos/{id}/perguntar` | `{"pergunta", "historico"}` → stream SSE |
| `GET` | `/api/documentos/{id}/trechos/{n}` | Texto de um trecho citado |

## Arquitetura

```
doctalk/
├── app.py         # FastAPI: upload com validação, streaming SSE
├── documento.py   # extração do PDF (pypdf), limpeza e divisão em trechos
├── busca.py       # tokenização, stemming e BM25 do zero
├── biblioteca.py  # armazenamento dos documentos e cache dos índices
├── ia.py          # prompt RAG e cliente de IA com streaming (+ modo sem IA)
└── static/        # interface de chat
tests/             # 16 testes: PDF gerado na hora, ranking do BM25, streaming e API
```

Segurança e robustez:
- Valida extensão, assinatura `%PDF` e tamanho (máx. 20 MB)
- PDFs protegidos por senha, corrompidos ou escaneados (sem texto) geram mensagens claras
- IDs de documento validados contra *path traversal* (`../../`)
- Texto vindo do PDF e da IA é escapado antes de ir para o HTML (sem XSS)

## Próximos passos

- [ ] Busca híbrida: BM25 + embeddings (busca semântica)
- [ ] OCR para PDFs escaneados (Tesseract)
- [ ] Destacar o trecho citado dentro do PDF original
