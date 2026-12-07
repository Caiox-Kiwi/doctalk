const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let docAtual = null;
let historico = []; // conversa atual: [{role, content}]
let fontesAtuais = [];
const conversas = {}; // guarda a conversa de cada documento enquanto a página está aberta

// Markdown mínimo: **negrito**, listas com "-", quebras de linha e citações [p. N] clicáveis.
function formatar(texto) {
  return esc(texto)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/^\s*[-•]\s+(.*)$/gm, "<li>$1</li>")
    .replace(/(<li>.*<\/li>\n?)+/g, (lista) => `<ul>${lista}</ul>`)
    .replace(/\[p\.\s*(\d+)\]/g, '<button class="cita" data-pagina="$1">p. $1</button>')
    .replace(/\n/g, "<br>");
}

async function carregarDocumentos() {
  const [docs, status] = await Promise.all([fetch("/api/documentos").then((r) => r.json()), fetch("/api/status").then((r) => r.json())]);
  $("#modo").textContent = status.ia ? "🟢 IA conectada" : "🟡 Modo busca (sem IA configurada)";
  $("#documentos").innerHTML = docs.length
    ? docs.map((d) => `
      <li class="${d.id === docAtual?.id ? "ativo" : ""}" data-id="${d.id}">
        <span class="doc__nome">📄 ${esc(d.nome)}</span>
        <small>${d.paginas} pág. · ${d.trechos} trechos</small>
        <button class="remover" data-remover="${d.id}" aria-label="Remover">✕</button>
      </li>`).join("")
    : `<li class="vazio">Nenhum PDF ainda.</li>`;
  return docs;
}

function abrir(doc) {
  if (docAtual) conversas[docAtual.id] = { historico, html: $("#mensagens").innerHTML };
  docAtual = doc;
  const salvo = conversas[doc.id];
  historico = salvo?.historico ?? [];
  $("#titulo").textContent = `📄 ${doc.nome}`;
  $("#mensagens").innerHTML = salvo?.html ?? `
    <div class="boas-vindas"><h2>${esc(doc.nome)}</h2><p>${doc.paginas} páginas prontas. Algumas ideias:</p>
      <div class="sugestoes">
        <button>Resuma este documento em 5 tópicos</button>
        <button>Quais são as datas e prazos importantes?</button>
        <button>Quais são as principais conclusões?</button>
      </div></div>`;
  $("#pergunta").disabled = $("#btn-enviar").disabled = false;
  $("#pergunta").focus();
  carregarDocumentos();
}

function adicionarMensagem(papel, html) {
  $(".boas-vindas")?.remove();
  const el = document.createElement("div");
  el.className = `msg msg--${papel}`;
  el.innerHTML = html;
  $("#mensagens").appendChild(el);
  $("#mensagens").scrollTop = $("#mensagens").scrollHeight;
  return el;
}

async function perguntar(texto) {
  if (!docAtual || !texto.trim()) return;
  adicionarMensagem("user", esc(texto));
  const bolha = adicionarMensagem("bot", `<div class="digitando"><span></span><span></span><span></span></div>`);
  $("#pergunta").value = "";
  $("#btn-enviar").disabled = true;

  let resposta = "";
  try {
    const r = await fetch(`/api/documentos/${docAtual.id}/perguntar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pergunta: texto, historico }),
    });
    if (!r.ok) throw new Error((await r.json()).detail);

    // Lê o stream SSE pedaço por pedaço para a resposta aparecer enquanto é gerada.
    const leitor = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    while (true) {
      const { value, done } = await leitor.read();
      if (done) break;
      buffer += value;
      const eventos = buffer.split("\n\n");
      buffer = eventos.pop();
      for (const ev of eventos) {
        const tipo = ev.match(/^event: (.*)$/m)?.[1];
        const dado = ev.match(/^data: (.*)$/m)?.[1];
        if (dado === undefined) continue;
        if (tipo === "fontes") fontesAtuais = JSON.parse(dado);
        else if (!tipo) {
          resposta += JSON.parse(dado);
          bolha.innerHTML = formatar(resposta);
          $("#mensagens").scrollTop = $("#mensagens").scrollHeight;
        }
      }
    }
    const paginas = [...new Set(fontesAtuais.map((f) => f.pagina))];
    if (paginas.length) bolha.innerHTML += `<div class="fontes">Fontes: ${paginas.map((p) => `<button class="cita" data-pagina="${p}">p. ${p}</button>`).join(" ")}</div>`;
    bolha.dataset.fontes = JSON.stringify(fontesAtuais);
    historico.push({ role: "user", content: texto }, { role: "assistant", content: resposta });
    historico = historico.slice(-12);
  } catch (erro) {
    bolha.innerHTML = `⚠️ ${esc(erro.message)}`;
  } finally {
    $("#btn-enviar").disabled = false;
    $("#pergunta").focus();
  }
}

async function mostrarFonte(botao) {
  const pagina = Number(botao.dataset.pagina);
  const fontes = JSON.parse(botao.closest(".msg")?.dataset.fontes || "[]");
  const fonte = fontes.find((f) => f.pagina === pagina);
  $("#fonte-titulo").textContent = `Página ${pagina}`;
  $("#fonte-texto").textContent = "Carregando…";
  $("#painel-fonte").hidden = false;
  if (!fonte) { $("#fonte-texto").textContent = "Trecho citado pela IA nesta página."; return; }
  const trecho = await fetch(`/api/documentos/${docAtual.id}/trechos/${fonte.id}`).then((r) => r.json());
  $("#fonte-texto").textContent = trecho.texto;
}

async function enviarArquivo(arquivo) {
  if (!arquivo) return;
  $("#aviso-upload").textContent = `Lendo ${arquivo.name}…`;
  const dados = new FormData();
  dados.append("arquivo", arquivo);
  const r = await fetch("/api/documentos", { method: "POST", body: dados });
  const corpo = await r.json();
  if (!r.ok) { $("#aviso-upload").textContent = `❌ ${corpo.detail}`; return; }
  $("#aviso-upload").textContent = "";
  abrir(corpo);
}

// ------------------------------------------------------------ eventos

$("#arquivo").addEventListener("change", (e) => enviarArquivo(e.target.files[0]));
const zona = $("#upload");
["dragenter", "dragover"].forEach((t) => zona.addEventListener(t, (e) => { e.preventDefault(); zona.classList.add("arrastando"); }));
["dragleave", "drop"].forEach((t) => zona.addEventListener(t, (e) => { e.preventDefault(); zona.classList.remove("arrastando"); }));
zona.addEventListener("drop", (e) => enviarArquivo(e.dataTransfer.files[0]));

$("#documentos").addEventListener("click", async (e) => {
  const remover = e.target.dataset.remover;
  if (remover) {
    if (!confirm("Remover este documento?")) return;
    await fetch(`/api/documentos/${remover}`, { method: "DELETE" });
    delete conversas[remover];
    if (docAtual?.id === remover) { docAtual = null; location.reload(); }
    return carregarDocumentos();
  }
  const item = e.target.closest("li[data-id]");
  if (item) {
    const docs = await fetch("/api/documentos").then((r) => r.json());
    abrir(docs.find((d) => d.id === item.dataset.id));
  }
});

$("#form-pergunta").addEventListener("submit", (e) => { e.preventDefault(); perguntar($("#pergunta").value); });
$("#pergunta").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); perguntar(e.target.value); }
});
$("#pergunta").addEventListener("input", (e) => { e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px"; });
$("#mensagens").addEventListener("click", (e) => {
  if (e.target.classList.contains("cita")) mostrarFonte(e.target);
  if (e.target.closest(".sugestoes button")) perguntar(e.target.textContent);
});
$("#fechar-fonte").addEventListener("click", () => { $("#painel-fonte").hidden = true; });

carregarDocumentos().then((docs) => { if (docs.length) abrir(docs[0]); });
