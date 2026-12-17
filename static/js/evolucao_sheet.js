// Treino Tracker — painel "Evolução" na tela de treino
// Botão: <button class="tt-evo-btn" data-ex="ID" data-nome="Supino">…</button>
// Abre uma gaveta com o gráfico do exercício (carga máx. / 1RM estimado) sem sair do treino.
// Usa ttMiniChart (mini_chart.js) e GET /api/exercicio/<id>/evolucao.
(function () {
  "use strict";
  var cache = {};
  var sheet, box, tit, res, ajuda, atual = null;

  var TIPOS = {
    carga: { un: "kg", tit: "Carga máxima", help: "Maior carga que você usou em cada treino." },
    e1rm: { un: "kg", tit: "1RM estimado", help: "Quanto você levantaria em 1 repetição (estimativa pela carga × reps)." }
  };

  function montar() {
    if (sheet) return;
    sheet = document.createElement("div");
    sheet.className = "tt-plates tt-evo";
    sheet.innerHTML =
      '<div class="tt-plates-back" data-fechar></div>' +
      '<div class="tt-plates-card" role="dialog" aria-modal="true" aria-labelledby="ttEvoTit">' +
      '  <div class="d-flex align-items-center justify-content-between mb-2">' +
      '    <b id="ttEvoTit" class="tt-evo-tit"></b>' +
      '    <button type="button" class="btn btn-sm btn-light" data-fechar aria-label="Fechar">Fechar</button>' +
      '  </div>' +
      '  <div class="tt-evo-res"></div>' +
      '  <div class="tt-seg" role="tablist" aria-label="Tipo de gráfico">' +
      '    <button type="button" class="is-on" data-k="carga">Carga</button>' +
      '    <button type="button" data-k="e1rm">1RM estimado</button>' +
      '  </div>' +
      '  <div class="tt-evo-box"></div>' +
      '  <div class="tt-seg-help small text-muted"></div>' +
      '  <a class="tt-evo-mais small" href="#">Ver página completa</a>' +
      '</div>';
    document.body.appendChild(sheet);
    box = sheet.querySelector(".tt-evo-box");
    tit = sheet.querySelector(".tt-evo-tit");
    res = sheet.querySelector(".tt-evo-res");
    ajuda = sheet.querySelector(".tt-seg-help");
    sheet.addEventListener("click", function (e) {
      if (e.target.closest("[data-fechar]")) fechar();
      var b = e.target.closest(".tt-seg button");
      if (b) desenhar(b.dataset.k);
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") fechar(); });
  }

  function fmt(v) { return (Math.round(v * 10) / 10).toLocaleString("pt-BR"); }

  function desenhar(k) {
    sheet.querySelectorAll(".tt-seg button").forEach(function (b) { b.classList.toggle("is-on", b.dataset.k === k); });
    var d = cache[atual];
    if (!d || !d.pontos) return;
    var t = TIPOS[k];
    ajuda.textContent = t.help;
    window.ttMiniChart(box, d.pontos.map(function (p) { return { x: p.d, y: p[k] }; }),
      { unidade: t.un, titulo: t.tit });
  }

  function mostrarResumo(r) {
    if (!r) { res.innerHTML = ""; return; }
    var evo = r.evolucao;
    res.innerHTML =
      '<div class="tt-evo-kpis">' +
      '<div><span>Recorde</span><b>' + fmt(r.max_carga) + ' kg</b></div>' +
      '<div><span>Última</span><b>' + fmt(r.ultima) + ' kg</b></div>' +
      '<div><span>Evolução</span><b class="' + (evo > 0 ? "is-up" : "") + '">' +
      (evo === null || evo === undefined ? "—" : (evo > 0 ? "+" : "") + fmt(evo) + " kg") + '</b></div>' +
      '</div>';
  }

  function abrir(btn) {
    montar();
    atual = btn.dataset.ex;
    tit.textContent = btn.dataset.nome || "Evolução";
    sheet.querySelector(".tt-evo-mais").href = "/analytics/exercicio/" + encodeURIComponent(atual);
    sheet.classList.add("open");
    if (typeof window.closePanel === "function") { try { window.closePanel(); } catch (_) {} }

    if (cache[atual]) { mostrarResumo(cache[atual].resumo); desenhar("carga"); return; }
    res.innerHTML = "";
    ajuda.textContent = "";
    box.innerHTML = '<div class="tt-skeleton" style="height:190px;border-radius:12px"></div>';
    fetch("/api/exercicio/" + encodeURIComponent(atual) + "/evolucao", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.ok) throw new Error((d && d.error) || "erro");
        cache[btn.dataset.ex] = d;
        if (atual !== btn.dataset.ex) return;
        if (!d.pontos.length) {
          box.innerHTML = '<div class="text-muted small p-3 text-center">Finalize um treino com este exercício para ver a evolução aqui.</div>';
          return;
        }
        mostrarResumo(d.resumo);
        desenhar("carga");
      })
      .catch(function () {
        box.innerHTML = '<div class="text-muted small p-3 text-center">Sem conexão agora. Tente de novo daqui a pouco.</div>';
      });
  }

  function fechar() { if (sheet) sheet.classList.remove("open"); }

  document.addEventListener("click", function (e) {
    var b = e.target.closest(".tt-evo-btn");
    if (!b) return;
    e.preventDefault();
    abrir(b);
  });
})();
