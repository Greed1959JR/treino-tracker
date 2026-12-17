// Treino Tracker — ver o GIF do exercício em tela cheia
//
// - Imagem solta (tela de treino, detalhes): tocar no GIF abre em tela cheia.
// - Imagem dentro de card selecionável (<label>/<a>): aparece um botão de lupa
//   no canto, para não atrapalhar o "tocar para selecionar".
// - Em tela cheia: toque duplo dá zoom no ponto tocado (arrasta para mover),
//   toque simples fora/no X ou o "voltar" do celular fecham.
(function () {
  "use strict";

  var SEL = "img[data-anim]";
  var box, img, cap, aberto = false, zoom = false;
  var ICON_LUPA = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3M11 8v6M8 11h6"/></svg>';

  function dentroDeClicavel(el) {
    return !!el.closest("label, a, button, [data-no-zoom]");
  }

  function montar() {
    if (box) return;
    box = document.createElement("div");
    box.className = "tt-zoom";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.innerHTML =
      '<button type="button" class="tt-zoom-x" aria-label="Fechar">' +
      '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>' +
      '<div class="tt-zoom-palco"><img alt=""></div>' +
      '<div class="tt-zoom-cap"><b></b><span>Toque duas vezes para aproximar</span></div>';
    document.body.appendChild(box);
    img = box.querySelector("img");
    cap = box.querySelector(".tt-zoom-cap b");

    box.querySelector(".tt-zoom-x").addEventListener("click", function (e) { e.stopPropagation(); fechar(); });
    box.addEventListener("click", function (e) {
      if (e.target === box || e.target.classList.contains("tt-zoom-palco")) fechar();
    });

    // toque duplo (ou duplo clique) = zoom no ponto
    var ultimo = 0;
    img.addEventListener("click", function (e) {
      var agora = Date.now();
      if (agora - ultimo < 320) { alternarZoom(e); ultimo = 0; } else { ultimo = agora; }
    });
    img.addEventListener("dblclick", function (e) { e.preventDefault(); });

    // arrastar quando está com zoom
    var ini = null;
    img.addEventListener("pointerdown", function (e) {
      if (!zoom) return;
      ini = { x: e.clientX, y: e.clientY, ox: parseFloat(img.dataset.ox || 50), oy: parseFloat(img.dataset.oy || 50) };
      img.setPointerCapture && img.setPointerCapture(e.pointerId);
    });
    img.addEventListener("pointermove", function (e) {
      if (!zoom || !ini) return;
      var r = img.getBoundingClientRect();
      var ox = Math.min(100, Math.max(0, ini.ox - (e.clientX - ini.x) / r.width * 100));
      var oy = Math.min(100, Math.max(0, ini.oy - (e.clientY - ini.y) / r.height * 100));
      origem(ox, oy);
    });
    img.addEventListener("pointerup", function () { ini = null; });
    img.addEventListener("pointercancel", function () { ini = null; });

    document.addEventListener("keydown", function (e) { if (aberto && e.key === "Escape") fechar(); });
    window.addEventListener("popstate", function () { if (aberto) fechar(true); });
  }

  function origem(ox, oy) {
    img.dataset.ox = ox; img.dataset.oy = oy;
    img.style.transformOrigin = ox + "% " + oy + "%";
  }

  function alternarZoom(e) {
    zoom = !zoom;
    if (zoom) {
      var r = img.getBoundingClientRect();
      origem((e.clientX - r.left) / r.width * 100, (e.clientY - r.top) / r.height * 100);
    }
    box.classList.toggle("is-zoom", zoom);
  }

  function abrir(fonte) {
    montar();
    var leve = fonte.getAttribute("data-anim") || fonte.currentSrc || fonte.src;
    var full = fonte.getAttribute("data-full");
    img.src = leve; // aparece na hora…
    if (full && full !== leve) { // …e troca pela versão maior quando ela chegar
      var hd = new Image();
      hd.onload = function () { if (aberto && img.getAttribute("src") === leve) img.src = full; };
      hd.src = full;
    }
    img.alt = fonte.alt || "";
    cap.textContent = fonte.alt || "";
    zoom = false; box.classList.remove("is-zoom"); origem(50, 50);
    box.classList.add("is-open");
    document.documentElement.classList.add("tt-zoom-lock");
    aberto = true;
    try { history.pushState({ ttZoom: 1 }, ""); } catch (_) {}
    if (navigator.vibrate) { try { navigator.vibrate(8); } catch (_) {} }
  }

  function fechar(veioDoVoltar) {
    if (!aberto) return;
    aberto = false;
    box.classList.remove("is-open", "is-zoom");
    document.documentElement.classList.remove("tt-zoom-lock");
    img.removeAttribute("src"); // libera memória do GIF grande
    if (!veioDoVoltar) { try { if (history.state && history.state.ttZoom) history.back(); } catch (_) {} }
  }

  // botão de lupa nas imagens que ficam dentro de cards clicáveis
  function prepararBotoes(raiz) {
    (raiz || document).querySelectorAll(SEL).forEach(function (im) {
      if (im.dataset.ttZoom) return;
      im.dataset.ttZoom = "1";
      if (!dentroDeClicavel(im)) { im.classList.add("tt-zoomavel"); return; }
      var pai = im.parentElement;
      if (!pai) return;
      if (getComputedStyle(pai).position === "static") pai.style.position = "relative";
      var b = document.createElement("button");
      b.type = "button";
      b.className = "tt-zoom-btn";
      b.setAttribute("aria-label", "Ver " + (im.alt || "exercício") + " em tela cheia");
      b.innerHTML = ICON_LUPA;
      pai.appendChild(b);
    });
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".tt-zoom-btn");
    if (btn) {
      e.preventDefault(); e.stopPropagation();
      var im = btn.parentElement && btn.parentElement.querySelector(SEL);
      if (im) abrir(im);
      return;
    }
    var alvo = e.target.closest(SEL);
    if (alvo && !dentroDeClicavel(alvo) && !(box && box.contains(alvo))) {
      e.preventDefault();
      abrir(alvo);
    }
  }, true);

  function iniciar() {
    prepararBotoes();
    // telas que adicionam cards depois (ex.: criar exercício) também ganham o botão
    if ("MutationObserver" in window) {
      var pend = false;
      new MutationObserver(function () {
        if (pend) return; pend = true;
        setTimeout(function () { pend = false; prepararBotoes(); }, 120);
      }).observe(document.body, { childList: true, subtree: true });
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();

  window.ttZoomExercicio = abrir;
})();
