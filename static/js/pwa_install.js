/* Treino Tracker — botão "Instalar app"
   - Qualquer elemento com [data-install-app] vira botão de instalar.
   - Android/Chrome/Edge (e desktop): usa o aviso nativo do navegador (beforeinstallprompt).
   - iPhone/iPad: a Apple não permite instalar por botão, então mostramos o passo a passo.
   - Se o app já está instalado (modo standalone), os botões ficam escondidos.
*/
(function () {
  "use strict";

  var deferred = null; // evento guardado para abrir o aviso quando o usuário clicar

  function buttons() {
    return document.querySelectorAll("[data-install-app]");
  }

  function isStandalone() {
    try {
      return (
        (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
        window.navigator.standalone === true
      );
    } catch (e) {
      return false;
    }
  }

  function isIOS() {
    var ua = navigator.userAgent || "";
    return (
      /iPad|iPhone|iPod/.test(ua) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
    );
  }

  function isIOSSafari() {
    var ua = navigator.userAgent || "";
    return isIOS() && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua);
  }

  function setVisible(v) {
    var list = buttons();
    for (var i = 0; i < list.length; i++) list[i].hidden = !v;
  }

  function refresh() {
    if (isStandalone()) return setVisible(false);
    setVisible(!!deferred || isIOS());
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function closeHelp() {
    var m = document.getElementById("ttInstallHelp");
    if (m) m.remove();
  }

  function openHelp() {
    closeHelp();

    var overlay = el("div", "tt-install-overlay");
    overlay.id = "ttInstallHelp";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", "Como instalar o app");

    var box = el("div", "tt-install-box");
    box.appendChild(el("h3", "tt-install-title", "Instalar o Treino Tracker"));

    var steps = el("ol", "tt-install-steps");
    if (isIOSSafari()) {
      steps.appendChild(el("li", "", "Toque no botão Compartilhar (o quadrado com uma seta para cima), na barra do Safari."));
      steps.appendChild(el("li", "", "Role a lista e toque em “Adicionar à Tela de Início”."));
      steps.appendChild(el("li", "", "Confirme em “Adicionar”. O ícone aparece na sua tela."));
    } else {
      steps.appendChild(el("li", "", "No iPhone, a instalação só funciona pelo Safari."));
      steps.appendChild(el("li", "", "Abra este mesmo link no Safari."));
      steps.appendChild(el("li", "", "Toque em Compartilhar e depois em “Adicionar à Tela de Início”."));
    }
    box.appendChild(steps);

    var ok = el("button", "btn btn-purple w-100", "Entendi");
    ok.type = "button";
    ok.addEventListener("click", closeHelp);
    box.appendChild(ok);

    overlay.appendChild(box);
    overlay.addEventListener("click", function (e) {
      if (e.target === overlay) closeHelp();
    });
    document.addEventListener("keydown", function onKey(e) {
      if (e.key === "Escape") {
        closeHelp();
        document.removeEventListener("keydown", onKey);
      }
    });
    document.body.appendChild(overlay);
    ok.focus();
  }

  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault(); // impede o mini-aviso automático; abrimos só quando o usuário clicar
    deferred = e;
    refresh();
  });

  window.addEventListener("appinstalled", function () {
    deferred = null;
    setVisible(false);
  });

  document.addEventListener("click", function (e) {
    var t = e.target;
    var btn = t && t.closest ? t.closest("[data-install-app]") : null;
    if (!btn) return;
    e.preventDefault();

    if (deferred) {
      var ev = deferred;
      deferred = null; // o aviso só pode ser usado uma vez
      ev.prompt();
      Promise.resolve(ev.userChoice).catch(function () {}).then(refresh);
      return;
    }
    if (isIOS()) openHelp();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", refresh);
  } else {
    refresh();
  }
})();
