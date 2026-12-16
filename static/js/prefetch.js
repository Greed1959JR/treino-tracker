// Prefetch leve para deixar navegação SSR mais "instantânea"
// - Prefetch de rotas comuns quando o browser estiver ocioso
// - Prefetch ao passar o mouse / tocar em links
//
// O objetivo não é baixar tudo, e sim aquecer conexão/cache.
// Para desligar: remova a inclusão em templates/base.html.

(function () {
  // Desliga prefetch em telas sensíveis (ex.: treino em andamento)
  if (document.querySelector('meta[name="tt-disable-prefetch"]')) return;

  // Aparelhos com pouca RAM ou economia de dados: sem prefetch.
  // Cada prefetch baixa e guarda uma página inteira em memória; em celular
  // fraco isso compete com a página atual e piora a fluidez.
  const _nav = navigator || {};
  const _conn = _nav.connection || {};
  if ((_nav.deviceMemory && _nav.deviceMemory <= 2) || _conn.saveData) return;
  const LOW_END = (_nav.deviceMemory && _nav.deviceMemory <= 4) || (_nav.hardwareConcurrency && _nav.hardwareConcurrency <= 4);


  const seen = new Set();

  function normalize(url) {
    try {
      const u = new URL(url, window.location.origin);
      if (u.origin !== window.location.origin) return null;
      u.hash = "";
      return u.pathname + u.search;
    } catch (_) {
      return null;
    }
  }

  async function prefetch(url) {
    const key = normalize(url);
    if (!key || seen.has(key)) return;
    seen.add(key);

    try {
      await fetch(key, {
        method: "GET",
        credentials: "same-origin",
        headers: {
          "X-Prefetch": "1",
          "X-Requested-With": "prefetch"
        }
      });
    } catch (_) {
      // silencioso
    }
  }

  function schedule(fn) {
    if ("requestIdleCallback" in window) {
      window.requestIdleCallback(fn, { timeout: 2000 });
    } else {
      setTimeout(fn, 800);
    }
  }

  // Prefetch básico (bem leve) após o load/idle
  const COMMON = ["/menu", "/ver_treinos", "/grupos", "/historico", "/exercicios", "/analytics"];
  schedule(() => {
    if (document.hidden) return;
    if (LOW_END) return; // em aparelho intermediário: só prefetch por intenção (toque)
    const conn = navigator.connection;
    if (conn && (conn.saveData || String(conn.effectiveType || "").includes("2g"))) return;
    COMMON.forEach((u) => prefetch(u));
  });

  // Prefetch por intenção (hover/touch)
  function onIntent(e) {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;

    const href = a.getAttribute("href");
    if (!href) return;
    if (href.startsWith("#")) return;
    if (href.toLowerCase().startsWith("javascript:")) return;

    prefetch(href);
  }

  document.addEventListener("mouseover", onIntent, { passive: true });
  document.addEventListener("touchstart", onIntent, { passive: true });

  document.addEventListener("visibilitychange", () => {
    // quando voltar para a aba, não dispare prefetch automaticamente
    // (evita chamadas concorrentes que podem derrubar a sessão)
  });
})();
