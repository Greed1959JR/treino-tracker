/* Treino IA: perguntas -> prévia (trocar, tirar, renomear) -> salvar. */
(() => {
  const form = document.getElementById("ttIa");
  if (!form) return;
  const espera = document.getElementById("iaEspera");
  const previa = document.getElementById("iaPrevia");
  const erro = document.getElementById("iaErro");
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || window.CSRF_TOKEN || "";
  // as respostas e a prévia ficam só nesta aba: recarregar a página não perde o treino
  const CHAVE = "tt_ia_" + form.dataset.dono;
  const VARIOS = ["dores", "foco", "novos"];
  let dados = null;   // resposta do servidor
  let ficha = "";     // identifica esta prévia: salvar duas vezes não duplica
  let ocupado = false;

  function respostas() {
    const fd = new FormData(form), r = {};
    for (const n of ["local", "objetivo", "nivel", "quantidade", "tempo", "divisao", "texto"]) r[n] = fd.get(n) || "";
    for (const n of VARIOS) r[n] = fd.getAll(n);
    r.novos = r.novos.length ? ["1"] : [];
    return r;
  }

  function guardar() {
    try { sessionStorage.setItem(CHAVE, JSON.stringify({ r: respostas(), dados, ficha })); } catch (e) {}
  }

  function mostrar(qual) {
    for (const el of [form, espera, previa]) el.hidden = el !== qual;
    window.scrollTo(0, 0);
  }

  function el(tag, classe, texto) {
    const x = document.createElement(tag);
    if (classe) x.className = classe;
    if (texto != null) x.textContent = texto;
    return x;
  }

  function botao(texto, classe, acao, rotulo) {
    const b = el("button", classe, texto);
    b.type = "button";
    if (rotulo) b.setAttribute("aria-label", rotulo);
    b.addEventListener("click", acao);
    return b;
  }

  function foto(ex) {
    if (!ex.foto) return el("span", "tt-ia-foto" + (ex.novo ? " is-novo" : ""), ex.novo ? "IA" : null);
    const i = el("img", "tt-ia-foto");
    i.src = ex.foto; i.alt = ""; i.loading = "lazy"; i.width = i.height = 56;
    return i;
  }

  async function enviar(url, corpo) {
    const ctrl = new AbortController(), t = setTimeout(() => ctrl.abort(), 90000);
    try {
      const r = await fetch(url, {
        method: "POST", signal: ctrl.signal,
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, "X-Requested-With": "fetch", "Accept": "application/json" },
        body: JSON.stringify(corpo),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) throw new Error(d.error || "Não deu certo agora. Tente de novo em instantes.");
      return d;
    } catch (e) {
      if (e.name === "AbortError" || e instanceof TypeError) throw new Error("Sem resposta. Confira a internet e tente de novo.");
      throw e;
    } finally { clearTimeout(t); }
  }

  function linha(treino, item) {
    const ex = dados.exercicios[item.id];
    const li = el("div", "tt-ia-ex");
    li.append(foto(ex));
    const meio = el("div");
    meio.append(el("b", "", ex.nome), el("small", "", `${item.series} séries de ${item.reps}${item.nota ? " segundos" : ""}`));
    const acoes = el("div", "tt-ia-acoes");
    const livres = item.opcoes.filter((id) => id !== item.id && !treino.exercicios.some((e) => e.id === id)).slice(0, 8);
    if (livres.length) {
      const trocar = botao("Trocar", "", () => {
        const aberta = li.querySelector(".tt-ia-ops");
        trocar.setAttribute("aria-expanded", String(!aberta));
        if (aberta) { aberta.remove(); return; }
        const ops = el("div", "tt-ia-ops");
        for (const id of livres) {
          const b = botao("", "", () => {
            item.id = id;
            item.nota = /^(prancha( lateral)?|cadeira na parede)$/i.test(dados.exercicios[id].nome) ? "Segundos parado, não repetições" : "";
            if (item.nota) item.reps = 30; else if (item.reps > 20) item.reps = 12;
            guardar(); desenhar();
          });
          b.append(foto(dados.exercicios[id]), el("span", "", dados.exercicios[id].nome));
          ops.append(b);
        }
        li.append(ops);
      }, "Trocar " + ex.nome);
      acoes.append(trocar);
    }
    acoes.append(botao("✕", "", () => {
      treino.exercicios.splice(treino.exercicios.indexOf(item), 1);
      if (!treino.exercicios.length) dados.treinos.splice(dados.treinos.indexOf(treino), 1);
      if (!dados.treinos.length) { dados = null; guardar(); mostrar(form); return; }
      guardar(); desenhar();
    }, "Tirar " + ex.nome));
    li.append(meio, acoes);
    if (ex.novo) {
      const como = el("details", "tt-ia-como"), lista = el("ol");
      for (const p of ex.como) lista.append(el("li", "", p));
      como.append(el("summary", "", "Novo, criado pela IA · como fazer"), lista);
      li.append(como);
    }
    return li;
  }

  function desenhar() {
    previa.textContent = "";
    const n = dados.treinos.length;
    const cab = el("div", "tt-page-head"), txt = el("div");
    txt.append(el("h1", "tt-h1", n === 1 ? "Seu treino" : `Seus ${n} treinos`),
      el("div", "tt-subtle", "Troque ou tire o que quiser. Depois é só salvar."));
    cab.append(txt); previa.append(cab);
    if (dados.resumo) previa.append(el("p", "tt-ia-aviso", dados.resumo));
    for (const a of dados.avisos || []) previa.append(el("p", "tt-ia-aviso", a));
    for (const t of dados.treinos) {
      const c = el("section", "tt-card p-3 tt-ia-treino");
      const nome = el("input", "tt-ia-nome");
      nome.value = t.nome; nome.maxLength = 60; nome.setAttribute("aria-label", "Nome do treino");
      nome.addEventListener("input", () => { t.nome = nome.value; guardar(); });
      c.append(nome);
      for (const item of t.exercicios) c.append(linha(t, item));
      previa.append(c);
    }
    const fim = el("div", "tt-ia-fim"), aviso = el("p", "tt-ia-erro");
    aviso.setAttribute("role", "alert"); aviso.hidden = true;
    const salvar = botao(n === 1 ? "Salvar treino" : "Salvar treinos", "tt-btn tt-btn-primary tt-btn-block", async () => {
      if (ocupado) return;
      ocupado = true; salvar.disabled = true; salvar.textContent = "Salvando…"; aviso.hidden = true;
      try {
        const d = await enviar(form.dataset.salvar, { ficha, treinos: dados.treinos.map((t) => ({
          nome: t.nome, exercicios: t.exercicios.map(({ id, series, reps, nota }) => {
            const ex = dados.exercicios[id];
            return { id, series, reps, nota, novo: ex.novo ? { nome: ex.nome, grupo: ex.grupo, como: ex.como } : undefined };
          }) })) });
        try { sessionStorage.removeItem(CHAVE); } catch (e) {}
        location.href = d.redirect;
      } catch (e) {
        ocupado = false; salvar.disabled = false; salvar.textContent = "Tentar salvar de novo";
        aviso.textContent = e.message; aviso.hidden = false;
      }
    });
    fim.append(aviso, salvar,
      botao("Montar outra versão", "tt-btn tt-btn-ghost tt-btn-block", () => gerar(true)),
      botao("Mudar respostas", "tt-btn tt-btn-ghost tt-btn-block", () => mostrar(form)));
    previa.append(fim);
  }

  async function gerar(outra) {
    if (ocupado) return;
    ocupado = true; erro.hidden = true;
    const evitar = outra && dados ? [...new Set(dados.treinos.flatMap((t) => t.exercicios.map((e) => e.id)))] : [];
    mostrar(espera);
    try {
      dados = await enviar(form.dataset.gerar, { ...respostas(), evitar });
      ficha = Date.now() + "-" + Math.random().toString(36).slice(2);
      guardar(); desenhar(); mostrar(previa);
    } catch (e) {
      // já havia uma prévia? ela continua guardada e volta para a tela
      mostrar(outra && dados ? previa : form);
      const onde = outra && dados ? previa.querySelector(".tt-ia-erro") : erro;
      onde.textContent = e.message; onde.hidden = false;
      onde.scrollIntoView({ block: "center" });
    } finally { ocupado = false; }
  }

  form.addEventListener("submit", (e) => { e.preventDefault(); gerar(false); });

  try {
    const s = JSON.parse(sessionStorage.getItem(CHAVE) || "null");
    if (s && s.r) {
      for (const i of form.querySelectorAll("input")) {
        i.checked = VARIOS.includes(i.name) ? (s.r[i.name] || []).includes(i.value) : s.r[i.name] === i.value;
      }
      form.elements.texto.value = s.r.texto || "";
      if (s.dados) { dados = s.dados; ficha = s.ficha; desenhar(); mostrar(previa); }
    }
  } catch (e) {}
})();
