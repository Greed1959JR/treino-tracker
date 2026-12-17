// Treino Tracker — GIFs leves (pensado para celulares com pouca RAM)
//
// Problema: cada GIF de exercício (500x500, ~180 quadros) ocupa dezenas/centenas
// de MB depois de decodificado. Com vários cards na tela, o navegador fica sem
// memória e o app trava.
//
// Solução:
// - o HTML vem com um poster estático (JPG ~10 KB) em <img data-anim="...">
// - só anima o GIF quando a imagem está VISÍVEL na tela
// - quando sai da tela, volta para o poster (o navegador libera os quadros)
// - limita quantos GIFs animam ao mesmo tempo (menos em aparelhos fracos)
// - em "economia de dados" ou "reduzir movimento": só anima ao tocar
//
// Também marca <html class="tt-lite"> em aparelhos fracos (ver style.css).

(function () {
  "use strict";

  var BLANK = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";

  var nav = window.navigator || {};
  var mem = nav.deviceMemory || 0;          // GB (Chrome/Android); 0 = desconhecido
  var cores = nav.hardwareConcurrency || 0;
  var conn = nav.connection || {};
  var saveData = !!conn.saveData;
  var reduceMotion = false;
  try { reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (_) {}

  var lowEnd = (mem && mem <= 4) || (cores && cores <= 4);
  var veryLowEnd = (mem && mem <= 2);
  // (quem liga o modo leve <html class="tt-lite"> é o script no <head> do base.html,
  //  que também respeita a chave "Modo leve" do Perfil)

  // Quantos GIFs podem animar ao mesmo tempo
  var MAX_PLAYING = veryLowEnd ? 1 : (lowEnd ? 2 : 4);
  // Só anima ao tocar (não automaticamente)
  var TAP_ONLY = saveData || reduceMotion;

  var playing = [];      // ordem de início (o mais antigo é parado primeiro)
  var visible = new Set();
  var io = null;

  function posterOf(img) { return img.getAttribute("data-poster") || BLANK; }

  function stop(img) {
    var i = playing.indexOf(img);
    if (i !== -1) playing.splice(i, 1);
    if (img.dataset.ttState === "stop") return;
    img.dataset.ttState = "stop";
    img.src = posterOf(img);
    img.classList.remove("tt-anim-on");
  }

  function play(img) {
    var anim = img.getAttribute("data-anim");
    if (!anim) return;
    if (img.dataset.ttState === "play") return;
    while (playing.length >= MAX_PLAYING) stop(playing[0]);
    img.dataset.ttState = "play";
    playing.push(img);
    img.src = anim;
    img.classList.add("tt-anim-on");
  }

  function setup(img) {
    if (img.dataset.ttMedia === "1") return;
    img.dataset.ttMedia = "1";
    img.dataset.ttState = "stop";
    img.classList.add("tt-anim");

    // Sem poster: mostra o GIF assim que ficar visível (mesmo em TAP_ONLY),
    // senão o card ficaria vazio.
    if (!img.getAttribute("data-poster")) img.dataset.ttNoPoster = "1";

    // Tocar alterna animar/parar
    img.addEventListener("click", function (e) {
      if (!img.getAttribute("data-poster")) return;
      // dentro de links/labels, não impede a navegação/seleção normal
      if (img.closest("a, label, button, [role=button]")) return;
      e.preventDefault();
      if (img.dataset.ttState === "play") { img.dataset.ttUserStop = "1"; stop(img); }
      else { delete img.dataset.ttUserStop; play(img); }
    });

    if (io) io.observe(img);
    else play(img); // navegador antigo: comportamento original
  }

  function onIntersect(entries) {
    entries.forEach(function (en) {
      var img = en.target;
      if (en.isIntersecting && en.intersectionRatio >= 0.35) {
        visible.add(img);
        if (img.dataset.ttUserStop === "1") return;
        if (TAP_ONLY && img.dataset.ttNoPoster !== "1") return;
        play(img);
      } else {
        visible.delete(img);
        stop(img);
      }
    });
  }

  if ("IntersectionObserver" in window) {
    io = new IntersectionObserver(onIntersect, { threshold: [0, 0.35, 0.6] });
  }

  function scan(root) {
    (root || document).querySelectorAll("img[data-anim]").forEach(setup);
  }

  // Aba em segundo plano: para tudo (economiza CPU/RAM/bateria)
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      playing.slice().forEach(stop);
    } else {
      visible.forEach(function (img) {
        if (img.dataset.ttUserStop === "1") return;
        if (TAP_ONLY && img.dataset.ttNoPoster !== "1") return;
        play(img);
      });
    }
  });

  // Página saindo do bfcache / navegando: solta os GIFs
  window.addEventListener("pagehide", function () { playing.slice().forEach(stop); });

  // Troca a mídia de uma imagem já controlada (ex.: botões de variação)
  function swap(img, anim, poster) {
    if (!img) return;
    img.setAttribute("data-anim", anim || "");
    if (poster) { img.setAttribute("data-poster", poster); delete img.dataset.ttNoPoster; }
    else { img.removeAttribute("data-poster"); img.dataset.ttNoPoster = "1"; }
    if (img.dataset.ttState === "play") img.src = anim || posterOf(img);
    else img.src = poster || (visible.has(img) ? anim : BLANK);
  }

  // API pública (para conteúdo inserido via JS)
  window.ttMediaScan = scan;
  window.ttMediaSwap = swap;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { scan(); });
  } else {
    scan();
  }
})();
