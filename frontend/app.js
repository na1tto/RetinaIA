/* RetinaIA · frontend (JavaScript puro, sem build) */

const API = "/api";
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const estado = {
  modelos: [],           // /api/modelos (resumo)
  info: {},              // id → /api/modelos/{id} (detalhes)
  modeloAtual: null,     // id do modelo escolhido no seletor
  ocupado: false,        // uma análise está em andamento
  analise: null,         // análise exibida
  classeSelecionada: null,
  modo: "original",      // "original" | "gradcam"
  cacheGradcam: new Map(),
};

const ICONES = {
  ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
  alerta: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>',
  lixo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg>',
};

/* ------------------------------------------------------------------ utilidades */
function escapar(texto) {
  return String(texto).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const pct = (p) => `${(p * 100).toFixed(p >= 0.995 || p < 0.005 ? 0 : 1).replace(".", ",")}%`;
const num = (v, casas = 3) => v.toFixed(casas).replace(".", ",");
const dataBR = (iso) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

let timerToast;
function toast(msg, erro = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("erro", erro);
  el.classList.add("visivel");
  clearTimeout(timerToast);
  timerToast = setTimeout(() => el.classList.remove("visivel"), 3500);
}

async function api(caminho, opcoes = {}) {
  const resp = await fetch(API + caminho, opcoes);
  if (!resp.ok) {
    let detalhe = `Erro ${resp.status}`;
    try { detalhe = (await resp.json()).detail || detalhe; } catch {}
    throw new Error(detalhe);
  }
  return resp.status === 204 ? null : resp.json();
}

/* ------------------------------------------------------------------ navegação */
function irPara(aba) {
  $$(".aba").forEach((b) => b.classList.toggle("ativa", b.dataset.aba === aba));
  $$(".pagina").forEach((p) => p.classList.toggle("ativa", p.id === `pagina-${aba}`));
  if (location.hash !== `#${aba}`) history.replaceState(null, "", `#${aba}`);
  if (aba === "historico") carregarHistorico();
}
document.addEventListener("click", (e) => {
  const alvo = e.target.closest("[data-aba]");
  if (alvo) { e.preventDefault(); irPara(alvo.dataset.aba); }
});

/* ------------------------------------------------------------------ inicialização */
async function conectar(tentativa = 1) {
  const status = $("#status");
  try {
    const saude = await api("/saude");
    estado.modelos = await api("/modelos");
    const detalhes = await Promise.all(estado.modelos.map((m) => api(`/modelos/${m.id}`)));
    detalhes.forEach((d) => (estado.info[d.id] = d));

    const salvo = localStorage.getItem("retinaia-modelo");
    estado.modeloAtual = estado.info[salvo] ? salvo : saude.modelo_padrao;

    status.classList.remove("erro");
    status.classList.add("ok");
    const n = estado.modelos.length;
    status.querySelector(".status-texto").textContent = `${n} modelo${n > 1 ? "s" : ""} pronto${n > 1 ? "s" : ""}`;
    montarSeletores();
    montarSobre();
  } catch (err) {
    // O servidor pode ainda estar carregando o modelo: tenta de novo a cada 2 s
    status.classList.add("erro");
    status.querySelector(".status-texto").textContent = "Aguardando o servidor…";
    if (tentativa === 3) toast("Servidor indisponível. Ele está rodando?", true);
    setTimeout(() => conectar(tentativa + 1), 2000);
  }
}

function iniciar() {
  conectar();
  const aba = location.hash.replace("#", "");
  irPara(["analisar", "historico", "sobre"].includes(aba) ? aba : "analisar");
}

/* ------------------------------------------------------------------ seletor de modelo */
const nomeModelo = (id) => estado.info[id]?.nome || id || "modelo antigo";

function montarSeletores() {
  const html = estado.modelos.map((m) => `
    <button class="opcao-modelo" role="radio" data-modelo="${m.id}"
            title="${escapar(estado.info[m.id]?.descricao || "")}">
      ${escapar(m.nome)}
      ${m.auc_media_8_classes_teste != null ? `<small>AUC ${num(m.auc_media_8_classes_teste, 2)}</small>` : ""}
    </button>`).join("");
  $$(".seletor-modelo").forEach((el) => (el.innerHTML = html));
  marcarModelo();
}

function marcarModelo() {
  $$(".opcao-modelo").forEach((b) => {
    const ativo = b.dataset.modelo === estado.modeloAtual;
    b.classList.toggle("ativa", ativo);
    b.setAttribute("aria-checked", ativo);
    b.disabled = estado.ocupado;
  });
}

document.addEventListener("click", (e) => {
  const opcao = e.target.closest(".opcao-modelo");
  if (opcao && !opcao.disabled) trocarModelo(opcao.dataset.modelo);
});

async function trocarModelo(id) {
  if (id === estado.modeloAtual) return;
  estado.modeloAtual = id;
  localStorage.setItem("retinaia-modelo", id);
  marcarModelo();
  montarSobre();
  // Se há uma imagem na tela, classifica a mesma imagem com o novo modelo
  if (estado.analise && estado.analise.modelo_id !== id) await reanalisar(estado.analise.id, id);
}

function definirOcupado(valor) {
  estado.ocupado = valor;
  $("#varredura").hidden = !valor;
  marcarModelo();
}

async function reanalisar(analiseId, modelo) {
  definirOcupado(true);
  const inicio = performance.now();
  try {
    const analise = await api(`/analises/${analiseId}/reanalisar?modelo=${encodeURIComponent(modelo)}`, { method: "POST" });
    await new Promise((r) => setTimeout(r, Math.max(0, 600 - (performance.now() - inicio))));
    exibirAnalise(analise);
    toast(`Mesma imagem analisada com: ${nomeModelo(modelo)}`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    definirOcupado(false);
  }
}

/* ------------------------------------------------------------------ envio */
const zona = $("#zona-envio");
const entrada = $("#entrada-arquivo");

["dragenter", "dragover"].forEach((ev) => zona.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.add("arrastando"); }));
["dragleave", "drop"].forEach((ev) => zona.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.remove("arrastando"); }));
zona.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) analisar(f); });
entrada.addEventListener("change", () => { if (entrada.files[0]) analisar(entrada.files[0]); entrada.value = ""; });

// Também aceita colar uma imagem (Ctrl+V) na aba Analisar
document.addEventListener("paste", (e) => {
  if (!$("#pagina-analisar").classList.contains("ativa")) return;
  const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
  if (item) analisar(item.getAsFile());
});

$("#btn-nova").addEventListener("click", () => {
  estado.analise = null;
  mostrarEnvio();
  entrada.click();
});

function mostrarEnvio() {
  zona.hidden = false;
  $("#visualizador").hidden = true;
  $("#acoes").hidden = true;
  $("#alternador").hidden = true;
  $("#resultado").hidden = true;
  $("#resultado-vazio").hidden = false;
}

async function analisar(arquivo) {
  if (!/^image\/(png|jpe?g)$/.test(arquivo.type)) return toast("Use uma imagem PNG ou JPG.", true);
  if (arquivo.size > 15 * 1024 * 1024) return toast("A imagem passa de 15 MB.", true);

  irPara("analisar");
  zona.hidden = true;
  $("#visualizador").hidden = false;
  $("#acoes").hidden = false;
  $("#alternador").hidden = true;
  $("#legenda-gradcam").hidden = true;
  $("#arquivo-nome").textContent = arquivo.name;
  const img = $("#imagem-principal");
  img.src = URL.createObjectURL(arquivo);
  definirOcupado(true);

  const dados = new FormData();
  dados.append("arquivo", arquivo);
  const inicio = performance.now();
  try {
    const modelo = encodeURIComponent(estado.modeloAtual || "");
    const analise = await api(`/analises?modelo=${modelo}`, { method: "POST", body: dados });
    // deixa a animação aparecer por pelo menos um instante
    const espera = Math.max(0, 700 - (performance.now() - inicio));
    await new Promise((r) => setTimeout(r, espera));
    exibirAnalise(analise);
  } catch (err) {
    toast(err.message, true);
    mostrarEnvio();
  } finally {
    definirOcupado(false);
  }
}

/* ------------------------------------------------------------------ resultado */
function exibirAnalise(analise) {
  estado.analise = analise;
  estado.cacheGradcam.clear();
  estado.modo = "original";
  // O seletor passa a mostrar o modelo que gerou o resultado exibido (ex.: aberto do histórico)
  if (estado.info[analise.modelo_id] && estado.modeloAtual !== analise.modelo_id) {
    estado.modeloAtual = analise.modelo_id;
    marcarModelo();
    montarSobre();
  }

  zona.hidden = true;
  $("#visualizador").hidden = false;
  $("#acoes").hidden = false;
  $("#alternador").hidden = false;
  $("#arquivo-nome").textContent = analise.nome_arquivo;
  $("#imagem-principal").src = analise.url_imagem;
  $("#legenda-gradcam").hidden = true;
  atualizarAlternador();

  // Veredito
  // Mais provável primeiro
  const detectadas = analise.predicoes.filter((p) => p.detectada).sort((a, b) => b.probabilidade - a.probabilidade);
  const veredito = $("#veredito");
  veredito.className = `veredito ${analise.normal ? "normal" : "alterado"}`;
  $("#veredito-icone").innerHTML = analise.normal ? ICONES.ok : ICONES.alerta;
  $("#veredito-rotulo").textContent = analise.normal ? "Resultado" : `${detectadas.length} alteraç${detectadas.length > 1 ? "ões" : "ão"} acima do limiar`;
  $("#veredito-titulo").textContent = analise.normal
    ? "Nenhuma alteração detectada"
    : detectadas.map((p) => p.nome).join(" · ");

  // Lista de classes (maior probabilidade primeiro)
  const ordenadas = [...analise.predicoes].sort((a, b) => b.probabilidade - a.probabilidade);
  const classesInfo = (estado.info[analise.modelo_id] || estado.info[estado.modeloAtual])?.classes || [];
  const descricoes = Object.fromEntries(classesInfo.map((c) => [c.codigo, c.descricao]));
  $("#lista-classes").innerHTML = ordenadas.map((p, i) => `
    <li class="classe ${p.detectada ? "detectada" : ""}" data-codigo="${p.codigo}" style="animation-delay:${i * 45}ms"
        title="${escapar(descricoes[p.codigo] || "")}">
      <div class="classe-nome">
        <span class="codigo">${p.codigo}</span>
        <span class="classe-titulo">${escapar(p.nome)}</span>
      </div>
      <div class="barra-area">
        <div class="barra">
          <div class="barra-preench" data-largura="${(p.probabilidade * 100).toFixed(2)}"></div>
          <div class="barra-limiar" style="left:${p.limiar * 100}%"></div>
        </div>
        <span class="pct">${pct(p.probabilidade)}</span>
      </div>
    </li>`).join("");
  requestAnimationFrame(() => requestAnimationFrame(() => {
    $$(".barra-preench").forEach((b) => (b.style.width = `${b.dataset.largura}%`));
  }));
  $$(".classe").forEach((li) => li.addEventListener("click", () => selecionarClasse(li.dataset.codigo)));
  estado.classeSelecionada = ordenadas[0].codigo;
  marcarSelecionada();

  $("#meta").innerHTML = `
    <span>Tempo de inferência <b>${num(analise.tempo_inferencia_ms, 0)} ms</b></span>
    <span>Imagem original <b>${analise.largura_original}×${analise.altura_original}</b></span>
    <span>Modelo <b>${escapar(analise.modelo_nome)}</b></span>
    <span>Análise <b>#${analise.id}</b></span>`;

  $("#resultado-vazio").hidden = true;
  $("#resultado").hidden = false;
}

function marcarSelecionada() {
  $$(".classe").forEach((li) => li.classList.toggle("selecionada", li.dataset.codigo === estado.classeSelecionada));
}

function selecionarClasse(codigo) {
  estado.classeSelecionada = codigo;
  marcarSelecionada();
  mostrarGradcam();
}

/* ------------------------------------------------------------------ Grad-CAM */
$$(".alt-btn").forEach((b) => b.addEventListener("click", () => {
  if (b.dataset.modo === "gradcam") mostrarGradcam();
  else mostrarOriginal();
}));

function atualizarAlternador() {
  $$(".alt-btn").forEach((b) => b.classList.toggle("ativo", b.dataset.modo === estado.modo));
}

function mostrarOriginal() {
  estado.modo = "original";
  atualizarAlternador();
  $("#imagem-principal").src = estado.analise.url_imagem;
  $("#legenda-gradcam").hidden = true;
}

async function mostrarGradcam() {
  if (!estado.analise) return;
  const codigo = estado.classeSelecionada;
  estado.modo = "gradcam";
  atualizarAlternador();

  const img = $("#imagem-principal");
  const chave = `${estado.analise.id}-${codigo}`;
  let url = estado.cacheGradcam.get(chave);
  if (!url) {
    img.classList.add("carregando");
    try {
      const resp = await fetch(`${API}/analises/${estado.analise.id}/gradcam?classe=${encodeURIComponent(codigo)}`);
      if (!resp.ok) throw new Error("Não foi possível gerar o mapa de atenção.");
      url = URL.createObjectURL(await resp.blob());
      estado.cacheGradcam.set(chave, url);
    } catch (err) {
      img.classList.remove("carregando");
      return toast(err.message, true);
    }
  }
  // o usuário pode ter trocado de classe ou de modo enquanto carregava
  if (estado.modo !== "gradcam" || estado.classeSelecionada !== codigo) return;
  img.src = url;
  img.classList.remove("carregando");
  const pred = estado.analise.predicoes.find((p) => p.codigo === codigo);
  $("#legenda-classe").textContent = `${pred.nome} (${pct(pred.probabilidade)})`;
  $("#legenda-gradcam").hidden = false;
}

/* ------------------------------------------------------------------ histórico */
async function carregarHistorico() {
  const grade = $("#grade-historico");
  try {
    const itens = await api("/analises?limite=200");
    $("#historico-contagem").textContent = `${itens.length} análise${itens.length === 1 ? "" : "s"} salva${itens.length === 1 ? "" : "s"} no banco de dados`;
    $("#historico-vazio").hidden = itens.length > 0;
    grade.innerHTML = itens.map((a) => `
      <article class="item-hist" data-id="${a.id}">
        <img src="${a.url_imagem}" alt="" loading="lazy">
        <button class="btn-excluir" data-excluir="${a.id}" title="Excluir">${ICONES.lixo}</button>
        <div class="item-corpo">
          <div class="item-data">#${a.id} · ${dataBR(a.criado_em)}</div>
          <div class="item-arquivo">${escapar(a.nome_arquivo)}</div>
          <div class="chips">
            <span class="chip modelo">${escapar(a.modelo_nome)}</span>
            ${a.normal ? '<span class="chip normal">Sem alterações</span>' : a.detectadas.map((c) => `<span class="chip">${c}</span>`).join("")}
          </div>
        </div>
      </article>`).join("");
  } catch (err) {
    toast(err.message, true);
  }
}

$("#grade-historico").addEventListener("click", async (e) => {
  const excluir = e.target.closest("[data-excluir]");
  if (excluir) {
    e.stopPropagation();
    if (!confirm("Excluir esta análise do histórico?")) return;
    try {
      await api(`/analises/${excluir.dataset.excluir}`, { method: "DELETE" });
      if (estado.analise?.id === Number(excluir.dataset.excluir)) { estado.analise = null; mostrarEnvio(); }
      toast("Análise excluída.");
      carregarHistorico();
    } catch (err) { toast(err.message, true); }
    return;
  }
  const item = e.target.closest(".item-hist");
  if (!item) return;
  try {
    const analise = await api(`/analises/${item.dataset.id}`);
    irPara("analisar");
    exibirAnalise(analise);
  } catch (err) { toast(err.message, true); }
});

/* ------------------------------------------------------------------ sobre */
function montarSobre() {
  const m = estado.info[estado.modeloAtual];
  if (!m) return;
  const met = m.metricas;

  $("#sobre-descricao").textContent = m.descricao;
  $("#sobre-versao").textContent = m.versao;
  $("#ficha-parametros").textContent = m.parametros.toLocaleString("pt-BR");
  $("#ficha-entrada").textContent =
    `${m.recorte_retina ? "Recorte da retina → " : ""}${m.tamanho_imagem} × ${m.tamanho_imagem} × 3, pixels ÷ 255`;
  $("#arquitetura-nome").textContent = `(${m.nome})`;
  $("#tabela-classes-nome").textContent = `(${m.nome})`;

  const metricas = [
    [met.auc_media_8_classes_teste, (v) => num(v), "AUC média no teste", "8 classes frequentes"],
    [met.auc_macro_teste, (v) => num(v), "AUC macro no teste", "9 saídas, com a classe Outros"],
    [met.normais_reconhecidas_teste, (v) => `${Math.round(v * 100)}%`, "Retinas normais reconhecidas", "no teste"],
    [met.epocas, (v) => v, "Épocas de treino", "com parada antecipada"],
    [met.imagens_treino, (v) => v.toLocaleString("pt-BR"), "Imagens de treino",
      `${met.imagens_validacao} validação · ${met.imagens_teste} teste`],
  ].filter(([v]) => v != null).slice(0, 4);
  $("#grade-metricas").innerHTML = metricas.map(([v, fmt, r, s]) => `
    <div class="metrica">
      <div class="metrica-valor">${fmt(v)}</div>
      <div class="metrica-rotulo">${r}</div>
      <div class="metrica-sub">${s}</div>
    </div>`).join("");

  montarComparacao();
  montarTabelaClasses(m);
  montarArquitetura(m);
}

/* AUC por classe dos modelos lado a lado; o modelo escolhido vem primeiro */
function montarComparacao() {
  const ids = [estado.modeloAtual, ...estado.modelos.map((x) => x.id).filter((id) => id !== estado.modeloAtual)];
  const infos = ids.map((id) => estado.info[id]).filter(Boolean);
  const aucDe = (info, codigo) => info.classes.find((c) => c.codigo === codigo)?.auc_teste;

  $("#legenda-comparacao").innerHTML = infos.map((info, i) => `
    <span><i style="background:${i === 0 ? "var(--ciano)" : "var(--laranja)"}"></i>${escapar(info.nome)}</span>`).join("");

  $("#tabela-auc").innerHTML = [...infos[0].classes]
    .sort((a, b) => (b.auc_teste ?? 0) - (a.auc_teste ?? 0))
    .map((c) => `
      <div class="auc-linha dupla" title="${escapar(c.nome)}: ${escapar(c.descricao)}">
        <span class="codigo">${c.codigo}</span>
        <div class="auc-pares">
          ${infos.map((info, i) => {
            const v = aucDe(info, c.codigo);
            return `<div class="auc-par m${i + 1}">
              <div class="auc-barra"><i style="width:${(v ?? 0) * 100}%"></i></div>
              <span class="auc-valor">${v != null ? num(v) : "—"}</span>
            </div>`;
          }).join("")}
        </div>
      </div>`).join("");
}

function montarTabelaClasses(m) {
  const f = (v) => (v != null ? num(v) : "—");
  const p = (v) => (v != null ? `${Math.round(v * 100)}%` : "—");
  $("#tabela-classes").innerHTML = `
    <thead><tr>
      <th>Classe</th><th>Limiar</th><th>AUC</th><th>Sensibilidade</th><th>Especificidade</th><th>Precisão</th><th>F1</th>
    </tr></thead>
    <tbody>${m.classes.map((c) => `
      <tr>
        <td><span class="codigo">${c.codigo}</span><span class="nome">${escapar(c.nome)}</span></td>
        <td class="destaque">${f(c.limiar)}</td>
        <td>${f(c.auc_teste)}</td>
        <td>${p(c.sensibilidade)}</td>
        <td>${p(c.especificidade)}</td>
        <td>${p(c.precisao)}</td>
        <td>${f(c.f1)}</td>
      </tr>`).join("")}
    </tbody>`;
}

/* Diagrama da arquitetura a partir das camadas reais do modelo */
function montarArquitetura(m) {
  const somas = m.camadas.filter((c) => c.tipo === "Add");
  const residual = somas.length > 0;
  const blocos = residual
    ? somas.map((c, i) => `<div class="bloco">Bloco ${i + 1} · ${c.saida?.[2] ?? ""}<small>2× Conv · BN · + atalho</small></div>`)
    : m.camadas.filter((c) => c.tipo === "Conv2D")
        .map((c) => `<div class="bloco">Conv ${c.saida?.[2] ?? ""}<small>BN · ReLU · Pool</small></div>`);
  const dropout = m.dropout != null ? `Dropout ${String(m.dropout).replace(".", ",")}` : "Dropout";
  $("#arquitetura").innerHTML = [
    `<div class="bloco entrada">Entrada<small>${m.tamanho_imagem}×${m.tamanho_imagem}×3</small></div>`,
    ...blocos,
    `<div class="bloco gap">GAP<small>média global</small></div>`,
    `<div class="bloco dense">Dense 512<small>${dropout}</small></div>`,
    `<div class="bloco saida">${m.classes.length} saídas<small>sigmoide</small></div>`,
  ].join('<span class="seta">→</span>');
}

iniciar();
