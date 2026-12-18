/* ==========================================================
   Séries do treino em andamento (tabela kg × reps × ✓)
   - salva cada série no banco (com fila offline)
   - "Concluir próxima série" marca a próxima linha e inicia o descanso
   - toque no número da série: Normal → Aquecimento (A) → Drop-set (D)
   - recorde (PR) comemorado na hora
   - "Usar" sugestão de progressão
   - calculadora de anilhas
   - "Aquecer": cria as séries de aquecimento a partir da carga do dia
   - mantém a tela do celular acesa durante o treino (pode desligar)
   - bi-set (2 exercícios seguidos sem descanso)
   Usa funções da página: setTimer, openPanel, startTimer, setConcluido,
   ttToast, timerPreset (definidas no script de treino_sessao.html).
   ========================================================== */
(function () {
  "use strict";
  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
  const toast = (m, e) => { try { ttToast(m, e); } catch (_) {} };
  const num = (v) => { const n = parseFloat(String(v || "").replace(",", ".")); return Number.isFinite(n) ? n : null; };
  const fmt = (n) => (Math.round(n * 100) / 100).toString().replace(".", ",");
  const QKEY = "tt_set_queue_v1";

  // ---------------- rede + fila offline ----------------
  function headers() {
    return { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest", "X-CSRF-Token": window.CSRF_TOKEN || "" };
  }
  function readQ() { try { return JSON.parse(localStorage.getItem(QKEY) || "{}"); } catch (_) { return {}; } }
  function writeQ(q) { try { localStorage.setItem(QKEY, JSON.stringify(q)); } catch (_) {} }

  async function post(url, body) {
    const r = await fetch(url, { method: "POST", headers: headers(), body: JSON.stringify(body || {}), credentials: "same-origin" });
    if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
    return r.json().catch(() => ({}));
  }

  // guarda a série no celular antes de enviar; só sai da fila quando o servidor confirmar
  function enfileirar(card, row) {
    const sxe = card.dataset.sxe;
    const body = {
      numero: +row.dataset.n,
      carga: $('[data-set="carga"]', row).value.trim(),
      repeticoes: $('[data-set="reps"]', row).value.trim(),
      concluida: row.classList.contains("is-done"),
      tipo: row.dataset.tipo || "N",
    };
    const key = sxe + ":" + body.numero;
    const q = readQ(); q[key] = { sxe, body }; writeQ(q);
    return { sxe, body, key };
  }

  // só tira da fila se a série não mudou enquanto o servidor respondia
  function tirarDaFila(key, body) {
    const q = readQ();
    if (q[key] && JSON.stringify(q[key].body) === JSON.stringify(body)) { delete q[key]; writeQ(q); }
  }
  // o servidor respondeu que a série não vale (exercício removido, carga impossível): insistir não adianta.
  // 400 fica de fora na fila antiga: pode ser só a tela velha, e a série ainda pode ser salva depois.
  function recusada(err) { return err && (err.status === 404 || err.status === 400); }

  async function salvarSerie(card, row) {
    const { sxe, body, key } = enfileirar(card, row);
    espelharResumo(card);
    try {
      await post(`/sessao_exercicio/${sxe}/serie`, body);
      tirarDaFila(key, body);
      row.classList.remove("is-pending");
    } catch (err) {
      if (recusada(err)) {
        tirarDaFila(key, body);
        toast("Confira a carga e as repetições desta série", true);
      } else row.classList.add("is-pending");
    }
  }

  async function flushFila() {
    for (const [key, it] of Object.entries(readQ())) {
      try {
        await post(`/sessao_exercicio/${it.sxe}/serie`, it.body);
        tirarDaFila(key, it.body);
        const row = $(`[data-sxe="${it.sxe}"] .tt-set[data-n="${it.body.numero}"]`);
        if (row) row.classList.remove("is-pending");
      } catch (err) {
        // uma série que não existe mais não pode travar as outras que estão esperando
        if (err.status === 404) { tirarDaFila(key, it.body); continue; }
        if (err.status === 400) continue;
        break;
      }
    }
  }
  window.addEventListener("online", flushFila);

  // mantém os campos antigos ("Ajustar detalhes") iguais à tabela, para o autosave antigo não sobrescrever
  function espelharResumo(card) {
    const rows = $$(".tt-set", card);
    const ser = $('input[data-field="series"]', card);
    if (ser) ser.value = String(rows.filter((r) => r.dataset.tipo !== "A").length || 1); // aquecimento não entra no plano
    const feitas = rows.filter((r) => r.classList.contains("is-done") && r.dataset.tipo !== "A");
    const base = feitas.length ? feitas : rows.filter((r) => r.dataset.tipo !== "A");
    let best = null;
    base.forEach((r) => {
      const c = num($('[data-set="carga"]', r).value), p = parseInt($('[data-set="reps"]', r).value, 10) || 0;
      if (c !== null && (!best || c > best.c || (c === best.c && p > best.p))) best = { c, p };
    });
    if (best) {
      const ic = $('input[data-field="carga"]', card), ir = $('input[data-field="repeticoes"]', card);
      if (ic) ic.value = fmt(best.c);
      if (ir && best.p) ir.value = String(best.p);
    }
    try { setSeriesDone(card); } catch (_) {}
    try { ttUpdateQuickStats(card); } catch (_) {}
  }

  // ---------------- numeração (A e D não contam como série "de trabalho") ----------------
  function renumerar(card) {
    let n = 0;
    $$(".tt-set", card).forEach((r) => {
      const b = $(".tt-set-tipo", r), t = r.dataset.tipo || "N";
      if (t === "A") { b.textContent = "A"; b.title = "Aquecimento (não conta para recorde)"; }
      else if (t === "D") { b.textContent = "D"; b.title = "Drop-set"; }
      else { n += 1; b.textContent = String(n); b.title = "Toque para marcar como aquecimento (A) ou drop-set (D)"; }
      r.classList.toggle("is-warm", t === "A");
      r.classList.toggle("is-drop", t === "D");
    });
  }

  // ---------------- marcar série ----------------
  async function marcar(card, row, feito) {
    if (feito) {
      // se deixou vazio, usa o valor de exemplo (placeholder) ou o da série de cima
      const prev = row.previousElementSibling && row.previousElementSibling.classList.contains("tt-set") ? row.previousElementSibling : null;
      ["carga", "reps"].forEach((f) => {
        const inp = $(`[data-set="${f}"]`, row);
        if (!inp.value.trim() && prev) inp.value = $(`[data-set="${f}"]`, prev).value;
      });
      // erro de digitação (ex.: 800 no lugar de 80 passa, 99999 não): não marca nem vira recorde
      const c = num($('[data-set="carga"]', row).value), p = num($('[data-set="reps"]', row).value);
      if ((c !== null && (c < 0 || c > 2000)) || (p !== null && (p < 0 || p > 1000))) {
        toast("Confira a carga e as repetições desta série", true);
        return;
      }
    }
    row.classList.toggle("is-done", feito);
    $(".tt-set-check", row).setAttribute("aria-pressed", feito ? "true" : "false");
    salvarSerie(card, row);

    const total = $$(".tt-set", card).length, done = $$(".tt-set.is-done", card).length;
    if (!feito) {
      if (card.dataset.concluido === "1") { try { await setConcluido(card, false); } catch (_) {} }
      return;
    }
    try { if (navigator.vibrate) navigator.vibrate(40); } catch (_) {}
    checarRecorde(card, row);

    const parceiro = parceiroBiset(card);
    if (done >= total) {
      try { await setConcluido(card, true); toast("Exercício concluído"); } catch (_) { toast("Concluído (sincronizando…)"); }
    } else if (!parceiro) {
      toast(`Série ${done}/${total}`);
    }
    if (parceiro && !(done >= total && $$(".tt-set.is-done", parceiro).length >= $$(".tt-set", parceiro).length)) {
      // bi-set: vai direto para o outro exercício, sem descanso
      toast("Bi-set: agora " + ($(".fw-semibold", parceiro)?.textContent || "o próximo"));
      parceiro.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    try { setTimer(window.timerPresetAtual ? window.timerPresetAtual() : timerPreset); openPanel(); startTimer(); } catch (_) {}
  }

  function checarRecorde(card, row) {
    if (row.dataset.tipo === "A") return;
    const w = $(".tt-series-widget", card);
    const pr = num(w.dataset.pr), c = num($('[data-set="carga"]', row).value);
    if (c === null || c <= 0) return;
    if (pr !== null && c > pr) {
      w.dataset.pr = String(c);
      row.classList.add("is-pr");
      const nome = $(".fw-semibold", card)?.textContent || "";
      if (window.ttCelebrate) {
        window.ttCelebrate(`Novo recorde em ${nome}: ${fmt(c)} kg (antes ${fmt(pr)} kg).`, { autoCloseMs: 2600 });
      } else {
        toast(`Novo recorde: ${fmt(c)} kg!`);
      }
    } else if (pr === null) {
      w.dataset.pr = String(c);
    }
  }

  // ---------------- aquecimento automático ----------------
  // Sobe até a carga do dia: 40% × 10, 60% × 6, 80% × 3. Carga leve pede menos séries.
  function seriesAquecimento(carga) {
    const plano = carga < 20 ? [[0.5, 10]] : carga < 40 ? [[0.5, 10], [0.75, 5]] : [[0.4, 10], [0.6, 6], [0.8, 3]];
    const passo = carga < 20 ? 1 : 2.5;
    const out = [];
    plano.forEach(([p, reps]) => {
      const kg = Math.round((carga * p) / passo) * passo;
      if (kg > 0 && kg < carga && !out.some((s) => s.kg === kg)) out.push({ kg, reps });
    });
    return out;
  }
  async function aquecer(card, btn) {
    const rows = $$(".tt-set", card);
    if (rows.some((r) => r.dataset.tipo === "A")) { toast("O aquecimento já está na lista"); return; }
    if (rows.some((r) => r.classList.contains("is-done"))) { toast("O aquecimento entra antes da primeira série"); return; }
    const carga = Math.max(0, ...rows.map((r) => num($('[data-set="carga"]', r).value) || 0));
    if (!carga) { toast("Escreva primeiro o peso que vai usar hoje"); return; }
    const novas = seriesAquecimento(carga);
    if (!novas.length || rows.length + novas.length > 30) { toast("Com esse peso não precisa de aquecimento"); return; }
    btn.disabled = true;
    const primeira = rows[0];
    novas.forEach((s) => {
      const nova = primeira.cloneNode(true);
      nova.dataset.tipo = "A";
      nova.classList.remove("is-pr", "is-pending", "is-drop");
      $('[data-set="carga"]', nova).value = fmt(s.kg);
      $('[data-set="reps"]', nova).value = String(s.reps);
      $(".tt-set-prev", nova).textContent = "—";
      primeira.before(nova);
    });
    const todas = $$(".tt-set", card);
    todas.forEach((r, i) => { r.dataset.n = String(i + 1); });
    renumerar(card);
    toast(`Aquecimento pronto: ${novas.map((s) => fmt(s.kg) + " kg × " + s.reps).join(", ")}`);
    // todas mudaram de número: guarda tudo já (se fechar o app agora, nada se perde) e envia uma por vez
    todas.forEach((r) => enfileirar(card, r));
    for (const r of todas) if (r.isConnected) await salvarSerie(card, r);
    btn.disabled = false;
  }

  // ---------------- tela acesa ----------------
  const TELA_KEY = "tt_tela_acesa";
  let trava = null;
  const querTela = () => { try { return localStorage.getItem(TELA_KEY) !== "0"; } catch (_) { return true; } };
  async function acenderTela() {
    if (!navigator.wakeLock || !querTela() || document.hidden || (trava && !trava.released)) return;
    try { trava = await navigator.wakeLock.request("screen"); } catch (_) {} // economia de bateria pode negar
  }
  function iniciarTela() {
    const b = $("#ttTelaAcesa");
    if (!navigator.wakeLock) return; // celular antigo: o botão continua escondido
    const pintar = () => { b.setAttribute("aria-checked", String(querTela())); };
    if (b) {
      b.hidden = false;
      pintar();
      b.addEventListener("click", () => {
        const liga = !querTela();
        try { localStorage.setItem(TELA_KEY, liga ? "1" : "0"); } catch (_) {}
        pintar();
        if (liga) acenderTela(); else if (trava) { trava.release().catch(() => {}); trava = null; }
        toast(liga ? "A tela fica acesa durante o treino" : "A tela vai apagar normalmente");
      });
    }
    document.addEventListener("visibilitychange", acenderTela); // o celular solta a trava ao trocar de app
    document.addEventListener("click", acenderTela, { passive: true });
    acenderTela();
  }

  // ---------------- bi-set ----------------
  function cards() { return $$("[data-sxe]"); }
  function grupoBiset(card) { return ($(".tt-biset-btn", card)?.dataset.superset || "").trim(); }
  function parceiroBiset(card) {
    const g = grupoBiset(card);
    if (!g) return null;
    const lista = cards().filter((c) => grupoBiset(c) === g);
    if (lista.length < 2) return null;
    const i = lista.indexOf(card);
    return lista[(i + 1) % lista.length];
  }
  function pintarBiset(card) {
    const b = $(".tt-biset-btn", card), g = grupoBiset(card);
    const label = b.lastChild;
    if (label && label.nodeType === 3) label.textContent = g ? " Bi-set " + g : " Bi-set";
    b.classList.toggle("is-on", !!g);
    card.classList.toggle("tt-in-biset", !!g);
  }
  async function alternarBiset(card) {
    const lista = cards(), i = lista.indexOf(card);
    const g = grupoBiset(card);
    if (g) { // desfaz o grupo inteiro
      const membros = lista.filter((c) => grupoBiset(c) === g);
      for (const c of membros) { $(".tt-biset-btn", c).dataset.superset = ""; pintarBiset(c); post(`/sessao_exercicio/${c.dataset.sxe}/biset`, { grupo: null }).catch(() => {}); }
      toast("Bi-set desfeito");
      return;
    }
    const prox = lista[i + 1];
    if (!prox) { toast("Bi-set junta este exercício com o próximo. Este é o último."); return; }
    const usados = new Set(lista.map(grupoBiset).filter(Boolean));
    const letra = "ABCDEFGH".split("").find((l) => !usados.has(l)) || "A";
    try {
      await post(`/sessao_exercicio/${card.dataset.sxe}/biset`, { grupo: letra });
      await post(`/sessao_exercicio/${prox.dataset.sxe}/biset`, { grupo: letra });
    } catch (_) { toast("Não deu para criar o bi-set agora.", true); return; }
    [card, prox].forEach((c) => { $(".tt-biset-btn", c).dataset.superset = letra; pintarBiset(c); });
    toast("Bi-set " + letra + ": faça os dois seguidos e descanse no fim");
  }

  // ---------------- calculadora de anilhas ----------------
  const ANILHAS = [25, 20, 15, 10, 5, 2.5, 1.25];
  function calcAnilhas(total, barra) {
    let lado = (total - barra) / 2;
    if (lado < 0) return null;
    const out = [];
    for (const a of ANILHAS) { while (lado + 1e-9 >= a) { out.push(a); lado -= a; } }
    return { lista: out, sobra: Math.round(lado * 2 * 100) / 100 };
  }
  function abrirAnilhas(card) {
    const alvoRow = $(".tt-set:not(.is-done)", card) || $$(".tt-set", card).pop();
    const total0 = num(alvoRow && $('[data-set="carga"]', alvoRow).value) || 60;
    let sheet = $("#ttPlates");
    if (!sheet) {
      sheet = document.createElement("div");
      sheet.id = "ttPlates";
      sheet.className = "tt-plates";
      sheet.innerHTML = `
        <div class="tt-plates-back" data-close></div>
        <div class="tt-plates-card" role="dialog" aria-modal="true" aria-labelledby="ttPlatesT">
          <div class="d-flex justify-content-between align-items-center mb-2">
            <div class="fw-semibold" id="ttPlatesT">Calculadora de anilhas</div>
            <button type="button" class="btn btn-sm btn-outline-secondary" data-close aria-label="Fechar">✕</button>
          </div>
          <label class="small text-muted">Peso total (kg)</label>
          <input id="ttPlTot" class="form-control mb-2" inputmode="decimal">
          <label class="small text-muted">Barra</label>
          <div class="tt-pl-bars mb-2">
            ${[20, 15, 10, 0].map((b) => `<button type="button" data-bar="${b}">${b ? b + " kg" : "Sem barra"}</button>`).join("")}
          </div>
          <div class="small text-muted mb-1">Em cada lado da barra:</div>
          <div id="ttPlOut" class="tt-pl-out"></div>
        </div>`;
      document.body.appendChild(sheet);
      sheet.addEventListener("click", (e) => {
        if (e.target.closest("[data-close]")) sheet.classList.remove("open");
        const b = e.target.closest("[data-bar]");
        if (b) { try { localStorage.setItem("tt_bar", b.dataset.bar); } catch (_) {} render(); }
      });
      $("#ttPlTot", sheet).addEventListener("input", render);
    }
    function render() {
      const barra = num(localStorage.getItem("tt_bar") ?? "20") ?? 20;
      $$("[data-bar]", sheet).forEach((b) => b.classList.toggle("is-on", num(b.dataset.bar) === barra));
      const tot = num($("#ttPlTot", sheet).value);
      const out = $("#ttPlOut", sheet);
      if (tot === null) { out.innerHTML = '<span class="text-muted small">Digite o peso.</span>'; return; }
      const r = calcAnilhas(tot, barra);
      if (!r) { out.innerHTML = `<span class="text-muted small">O peso é menor que a barra (${barra} kg).</span>`; return; }
      if (!r.lista.length) { out.innerHTML = '<span class="small">Só a barra.</span>'; return; }
      out.innerHTML = r.lista.map((a) => `<span class="tt-plate" data-kg="${a}" style="--h:${40 + a * 2.2}px">${fmt(a)}</span>`).join("") +
        (r.sobra ? `<div class="small text-muted w-100 mt-1">Faltam ${fmt(r.sobra)} kg (não fecha com as anilhas comuns).</div>` : "");
    }
    try { closePanel(); } catch (_) {}
    $("#ttPlTot", sheet).value = fmt(total0);
    render();
    sheet.classList.add("open");
  }

  // ---------------- eventos ----------------
  const timers = new WeakMap();
  document.addEventListener("input", (e) => {
    const inp = e.target.closest(".tt-set-in");
    if (!inp) return;
    const row = inp.closest(".tt-set"), card = inp.closest("[data-sxe]");
    clearTimeout(timers.get(row));
    timers.set(row, setTimeout(() => salvarSerie(card, row), 700));
  });
  document.addEventListener("keydown", (e) => {
    const inp = e.target.closest && e.target.closest(".tt-set-in");
    if (!inp || e.key !== "Enter") return;
    e.preventDefault();
    const todos = $$(".tt-set-in", inp.closest("[data-sxe]"));
    const prox = todos[todos.indexOf(inp) + 1];
    if (prox) prox.focus(); else inp.blur();
  });

  document.addEventListener("click", async (e) => {
    const card = e.target.closest("[data-sxe]");
    if (!card) return;

    const chk = e.target.closest(".tt-set-check");
    if (chk) { const row = chk.closest(".tt-set"); marcar(card, row, !row.classList.contains("is-done")); return; }

    if (e.target.closest(".tt-series-done-btn")) {
      const row = $(".tt-set:not(.is-done)", card);
      if (!row) { toast("Todas as séries já foram feitas"); return; }
      try { ttInitAudio(); } catch (_) {}
      marcar(card, row, true);
      return;
    }

    const tipo = e.target.closest(".tt-set-tipo");
    if (tipo) {
      const row = tipo.closest(".tt-set");
      row.dataset.tipo = { N: "A", A: "D", D: "N" }[row.dataset.tipo || "N"];
      renumerar(card);
      salvarSerie(card, row);
      toast({ N: "Série normal", A: "Aquecimento (não conta recorde)", D: "Drop-set" }[row.dataset.tipo]);
      return;
    }

    if (e.target.closest(".tt-set-add")) {
      const rows = $$(".tt-set", card), last = rows[rows.length - 1];
      if (rows.length >= 30) return;
      const novo = last.cloneNode(true);
      const n = (+last.dataset.n || rows.length) + 1;
      novo.dataset.n = String(n);
      novo.dataset.tipo = "N";
      novo.classList.remove("is-done", "is-pr", "is-pending", "is-warm", "is-drop");
      $(".tt-set-check", novo).setAttribute("aria-pressed", "false");
      $(".tt-set-prev", novo).textContent = "—";
      last.after(novo);
      renumerar(card);
      if (card.dataset.concluido === "1") { try { await setConcluido(card, false); } catch (_) {} }
      salvarSerie(card, novo);
      return;
    }

    if (e.target.closest(".tt-set-del")) {
      const rows = $$(".tt-set", card);
      if (rows.length <= 1) { toast("O exercício precisa de pelo menos 1 série"); return; }
      const last = rows[rows.length - 1], n = +last.dataset.n;
      last.remove();
      renumerar(card);
      espelharResumo(card);
      post(`/sessao_exercicio/${card.dataset.sxe}/serie/${n}/remover`).catch(() => toast("Sem conexão: a série volta ao recarregar", true));
      return;
    }

    const sug = e.target.closest(".tt-sug-btn");
    if (sug) {
      const c = num(sug.dataset.sugCarga), reps = sug.dataset.sugReps;
      $$(".tt-set:not(.is-done)", card).forEach((r) => {
        if (r.dataset.tipo === "A") return;
        if (c !== null) $('[data-set="carga"]', r).value = fmt(c);
        if (reps) $('[data-set="reps"]', r).value = reps;
        salvarSerie(card, r);
      });
      sug.closest(".tt-sug").classList.add("is-used");
      sug.textContent = "Aplicado";
      sug.disabled = true;
      return;
    }

    const aq = e.target.closest(".tt-warm-btn");
    if (aq) { aquecer(card, aq); return; }
    if (e.target.closest(".tt-plates-btn")) { abrirAnilhas(card); return; }
    if (e.target.closest(".tt-biset-btn")) { alternarBiset(card); return; }
  });

  // ---------------- início ----------------
  function init() {
    cards().forEach((c) => { renumerar(c); pintarBiset(c); try { setSeriesDone(c); } catch (_) {} });
    flushFila();
    iniciarTela();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
