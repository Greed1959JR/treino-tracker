/* Card de compartilhar o treino (imagem 1080×1350 gerada no próprio celular).
   Lê os dados de <script type="application/json" id="ttShareData">.
   - Celular com "Compartilhar" nativo: abre a folha (Instagram, WhatsApp…)
   - Senão: baixa a imagem.
*/
(function () {
  "use strict";
  const btn = document.getElementById("ttShareBtn");
  const dataEl = document.getElementById("ttShareData");
  if (!btn || !dataEl) return;
  const D = JSON.parse(dataEl.textContent || "{}");
  const W = 1080, H = 1350;

  function rr(ctx, x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function corta(ctx, txt, max) {
    if (ctx.measureText(txt).width <= max) return txt;
    while (txt.length && ctx.measureText(txt + "…").width > max) txt = txt.slice(0, -1);
    return txt + "…";
  }

  async function gerar() {
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const x = c.getContext("2d");
    const font = getComputedStyle(document.body).fontFamily || "system-ui, sans-serif";
    try { await document.fonts.ready; } catch (_) {}

    // fundo
    const g = x.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, "#2e1065"); g.addColorStop(0.55, "#4c1d95"); g.addColorStop(1, "#0f0a1f");
    x.fillStyle = g; x.fillRect(0, 0, W, H);
    const glow = x.createRadialGradient(W * 0.85, 120, 10, W * 0.85, 120, 520);
    glow.addColorStop(0, "rgba(167,139,250,.55)"); glow.addColorStop(1, "rgba(167,139,250,0)");
    x.fillStyle = glow; x.fillRect(0, 0, W, H);

    // cabeçalho
    x.fillStyle = "rgba(255,255,255,.7)"; x.font = `700 34px ${font}`;
    x.fillText("TREINO TRACKER", 80, 120);
    x.fillStyle = "rgba(255,255,255,.6)"; x.font = `500 34px ${font}`;
    x.textAlign = "right"; x.fillText(D.data_txt || "", W - 80, 120); x.textAlign = "left";
    x.fillStyle = "#fff"; x.font = `800 84px ${font}`;
    x.fillText(corta(x, D.treino || "Treino concluído", W - 160), 80, 230);
    x.fillStyle = "#c4b5fd"; x.font = `700 40px ${font}`;
    x.fillText("Treino concluído ✓", 80, 295);

    // números
    const stats = [
      [D.minutos ? D.minutos + " min" : "—", "duração"],
      [D.volume_txt ? D.volume_txt + " kg" : "—", "volume"],
      [String(D.series || 0), "séries"],
    ];
    const bw = (W - 160 - 40) / 3;
    stats.forEach(([v, l], i) => {
      const bx = 80 + i * (bw + 20);
      x.fillStyle = "rgba(255,255,255,.08)"; rr(x, bx, 350, bw, 170, 28); x.fill();
      x.fillStyle = "#fff"; x.font = `800 54px ${font}`; x.textAlign = "center";
      x.fillText(corta(x, v, bw - 30), bx + bw / 2, 440);
      x.fillStyle = "rgba(255,255,255,.6)"; x.font = `600 30px ${font}`; x.fillText(l, bx + bw / 2, 487);
      x.textAlign = "left";
    });

    // recordes
    let y = 590;
    const recs = (D.recordes || []).slice(0, 3);
    if (recs.length) {
      x.fillStyle = "#fde68a"; x.font = `800 40px ${font}`;
      x.fillText(recs.length > 1 ? `🏆 ${recs.length} novos recordes` : "🏆 Novo recorde", 80, y); y += 30;
      recs.forEach((r) => {
        x.fillStyle = "rgba(250,204,21,.14)"; rr(x, 80, y, W - 160, 96, 24); x.fill();
        x.fillStyle = "#fff"; x.font = `700 36px ${font}`;
        x.fillText(corta(x, r.nome, W - 460), 110, y + 60);
        x.fillStyle = "#fde68a"; x.font = `800 40px ${font}`; x.textAlign = "right";
        x.fillText(`${r.carga} kg`, W - 110, y + 62); x.textAlign = "left";
        y += 112;
      });
      y += 30;
    }

    // exercícios
    x.fillStyle = "rgba(255,255,255,.75)"; x.font = `800 34px ${font}`;
    x.fillText(`${D.n_exercicios || 0} exercícios`, 80, y); y += 56;
    x.font = `500 36px ${font}`;
    (D.exercicios || []).forEach((n) => {
      if (y > H - 150) return;
      x.fillStyle = "#a78bfa"; x.beginPath(); x.arc(92, y - 12, 8, 0, Math.PI * 2); x.fill();
      x.fillStyle = "#fff"; x.fillText(corta(x, n, W - 220), 116, y); y += 54;
    });

    // rodapé
    x.fillStyle = "rgba(255,255,255,.45)"; x.font = `600 30px ${font}`;
    x.fillText("treino-tracker.onrender.com", 80, H - 70);
    return new Promise((res) => c.toBlob(res, "image/png"));
  }

  btn.addEventListener("click", async () => {
    const old = btn.innerHTML;
    btn.disabled = true; btn.textContent = "Gerando imagem…";
    try {
      const blob = await gerar();
      const file = new File([blob], "meu-treino.png", { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: "Meu treino", text: "Treino concluído no Treino Tracker 💪" });
      } else {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob); a.download = "meu-treino.png";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      }
    } catch (e) {
      if (e && e.name !== "AbortError") alert("Não consegui gerar a imagem neste aparelho.");
    } finally {
      btn.disabled = false; btn.innerHTML = old;
    }
  });

  // prévia na tela
  const prev = document.getElementById("ttSharePreview");
  if (prev) gerar().then((b) => { if (b) { prev.src = URL.createObjectURL(b); prev.hidden = false; } });
})();
