/* Notificação de fim do descanso (Web Push)
   - iPhone: só funciona com o app instalado na Tela de Início (iOS 16.4+)
   - a permissão precisa ser pedida num toque do usuário (botão no painel do timer)
*/
(function () {
  "use strict";
  const btn = document.getElementById("ttPushToggle");
  const hint = document.getElementById("ttPushHint");
  const ON_KEY = "tt_push_on";
  let chave = null;

  const suporta = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const instalado = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  function headers() {
    return { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest", "X-CSRF-Token": window.CSRF_TOKEN || "" };
  }
  const post = (url, body) => fetch(url, { method: "POST", headers: headers(), body: JSON.stringify(body || {}), credentials: "same-origin" });

  function b64ToBytes(b64) {
    const pad = "=".repeat((4 - (b64.length % 4)) % 4);
    const s = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(s, (c) => c.charCodeAt(0));
  }

  function ligado() { return localStorage.getItem(ON_KEY) === "1" && Notification.permission === "granted"; }

  function pintar() {
    if (!btn) return;
    const on = ligado();
    btn.classList.toggle("is-on", on);
    btn.querySelector("span").textContent = on ? "Notificação ligada: você será avisado" : "Avisar com notificação quando acabar";
  }

  async function ativar() {
    if (isIOS && !instalado) {
      if (hint) hint.textContent = "No iPhone, instale o app (Compartilhar → Adicionar à Tela de Início) e abra por lá para receber o aviso.";
      return;
    }
    const perm = await Notification.requestPermission();
    if (perm !== "granted") {
      if (hint) hint.textContent = "Permissão negada. Dá para liberar nos Ajustes do celular → Notificações.";
      return;
    }
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(chave) });
    const r = await post("/push/inscrever", sub.toJSON());
    if (!r.ok) {
      if (hint) hint.textContent = "Não consegui ligar agora. Tente de novo mais tarde.";
      return;
    }
    localStorage.setItem(ON_KEY, "1");
    pintar();
    try { ttToast("Pronto! Você será avisado quando o descanso acabar."); } catch (_) {}
  }

  // chamados pelo cronômetro (treino_sessao.html)
  window.ttPushDescanso = function (segundos) {
    if (!ligado() || !(segundos > 0)) return;
    post("/push/descanso", { segundos }).catch(() => {});
  };
  window.ttPushCancelar = function () {
    if (!ligado()) return;
    post("/push/descanso/cancelar").catch(() => {});
  };

  async function init() {
    if (!btn || !suporta) return;
    try {
      const r = await fetch("/push/chave", { credentials: "same-origin" });
      const d = await r.json();
      if (!d.ativo || !d.chave) return;   // servidor sem chaves: não mostra o botão
      chave = d.chave;
    } catch (_) { return; }
    btn.hidden = false;
    pintar();
    btn.addEventListener("click", () => {
      if (ligado()) {   // desligar só no aparelho
        localStorage.removeItem(ON_KEY);
        pintar();
        return;
      }
      ativar().catch(() => { if (hint) hint.textContent = "Não consegui ligar as notificações neste aparelho."; });
    });
  }
  init();
})();
