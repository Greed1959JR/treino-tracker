/* Perfil → Avisos no celular: lembrete de treino e resumo da semana.
   Usa window.ttPushLigar (push_descanso.js) para pedir a permissão, sempre num toque da pessoa. */
(function () {
  "use strict";
  const box = document.getElementById("ttAvisos");
  if (!box) return;
  const lem = box.querySelector("#avLembrete"), hora = box.querySelector("#avHora"), res = box.querySelector("#avResumo");
  const msg = box.querySelector("#avMsg");
  const campos = [lem, hora, res];
  let salvo = null;

  const dizer = (t) => { msg.textContent = t || ""; };
  function pintar(d) {
    salvo = d;
    lem.checked = !!d.lembrete; res.checked = !!d.resumo; hora.value = String(d.hora || 18);
    box.querySelector("#avHoraLinha").hidden = !lem.checked;
  }

  async function salvar(e) {
    const novo = { lembrete: lem.checked, hora: parseInt(hora.value, 10), resumo: res.checked };
    campos.forEach((c) => { c.disabled = true; });
    dizer("Salvando…");
    try {
      if (e.target.checked && !(await window.ttPushLigar(dizer))) { pintar(salvo); return; }
      const r = await fetch("/avisos", {
        method: "POST", credentials: "same-origin", body: JSON.stringify(novo),
        headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest", "X-CSRF-Token": window.CSRF_TOKEN || "" },
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) { pintar(salvo); dizer(d.error || "Não consegui salvar agora."); return; }
      pintar(novo);
      dizer("Salvo.");
    } catch (_) {
      pintar(salvo); dizer("Sem conexão. Tente de novo.");
    } finally {
      campos.forEach((c) => { c.disabled = false; });
    }
  }

  (async () => {
    try {
      const [p, k] = await Promise.all([fetch("/avisos", { credentials: "same-origin" }), fetch("/push/chave", { credentials: "same-origin" })]);
      const d = await p.json(), c = await k.json();
      if (!d.ok || !c.ativo) return;      // recurso desligado no servidor: não mostra
      pintar(d);
      box.hidden = false;
      campos.forEach((el) => el.addEventListener("change", salvar));
    } catch (_) {}
  })();
})();
