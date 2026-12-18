/* Imagem do treino (ou da semana) para postar, desenhada no próprio celular.
   Dados: <script type="application/json" id="ttShareData">. Formatos: story 1080×1920 e feed 1080×1350.
   - Celular com "Compartilhar" nativo: abre a folha (Instagram, WhatsApp…)
   - Senão: baixa a imagem.
*/
(function () {
  "use strict";
  const btn = document.getElementById("ttShareBtn");
  const dataEl = document.getElementById("ttShareData");
  const prev = document.getElementById("ttSharePreview");
  const fmt = document.getElementById("ttShareFmt");
  if (!btn || !dataEl) return;
  const D = JSON.parse(dataEl.textContent || "{}");
  const W = 1080, M = 80;
  const prontos = {};          // formato -> Promise<Blob>
  let formato = "story";

  function rr(x, px, py, w, h, r) {
    x.beginPath(); x.moveTo(px + r, py); x.arcTo(px + w, py, px + w, py + h, r); x.arcTo(px + w, py + h, px, py + h, r);
    x.arcTo(px, py + h, px, py, r); x.arcTo(px, py, px + w, py, r); x.closePath();
  }
  function corta(x, txt, max) {
    txt = String(txt || "");
    if (x.measureText(txt).width <= max) return txt;
    while (txt.length && x.measureText(txt + "…").width > max) txt = txt.slice(0, -1);
    return txt + "…";
  }
  function carregar(src) {
    return new Promise((ok) => {
      if (!src) return ok(null);
      const i = new Image();
      i.onload = () => ok(i); i.onerror = () => ok(null);
      i.src = src;
    });
  }
  const figura = carregar(D.figura);

  async function desenhar(f) {
    const H = f === "story" ? 1920 : 1350;
    const topo = f === "story" ? 230 : 90;      // no story, o Instagram cobre o alto e o pé da tela
    const pe = f === "story" ? H - 250 : H - 60;
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const x = c.getContext("2d");
    const font = getComputedStyle(btn).fontFamily || "system-ui, sans-serif";
    // a letra do app só vale no desenho depois de carregada, peso por peso
    try { await Promise.all([500, 600, 700, 800].map((p) => document.fonts.load(`${p} 40px ${font}`, "Aç1"))); } catch (_) {}
    const img = await figura;
    const txt = (t, px, py, peso, tam, cor, lado) => {
      x.font = `${peso} ${tam}px ${font}`; x.fillStyle = cor; x.textAlign = lado || "left"; x.fillText(t, px, py); x.textAlign = "left";
    };

    // fundo
    const g = x.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, "#2e1065"); g.addColorStop(0.55, "#4c1d95"); g.addColorStop(1, "#0f0a1f");
    x.fillStyle = g; x.fillRect(0, 0, W, H);
    const luz = x.createRadialGradient(W * 0.85, topo, 10, W * 0.85, topo, 560);
    luz.addColorStop(0, "rgba(167,139,250,.5)"); luz.addColorStop(1, "rgba(167,139,250,0)");
    x.fillStyle = luz; x.fillRect(0, 0, W, H);

    // cabeçalho
    let y = topo;
    txt("TREINO TRACKER", M, y, 700, 32, "rgba(255,255,255,.7)");
    txt(D.data_txt || "", W - M, y, 500, 32, "rgba(255,255,255,.7)", "right");
    y += 95;
    x.font = `800 78px ${font}`;
    txt(corta(x, D.treino || "Treino", W - 2 * M), M, y, 800, 78, "#fff");
    y += 56;
    txt(D.subtitulo || "Treino concluído", M, y, 700, 38, "#c4b5fd");
    y += 40;

    // figura do exercício, com o músculo em destaque
    const recs = (D.recordes || []).slice(0, f === "story" ? 3 : 2);
    if (img) {
      const alt = f === "story" ? (recs.length ? 560 : 640) : (recs.length ? 400 : 470);
      x.fillStyle = "#fff"; rr(x, M, y, W - 2 * M, alt, 36); x.fill();
      x.save(); rr(x, M, y, W - 2 * M, alt, 36); x.clip();
      const k = Math.min((W - 2 * M) / img.naturalWidth, alt / img.naturalHeight);
      const iw = img.naturalWidth * k, ih = img.naturalHeight * k;
      x.drawImage(img, (W - iw) / 2, y + (alt - ih) / 2, iw, ih);
      x.restore();
      y += alt;
    }
    y += 28;

    // números
    const stats = D.stats || [
      [D.minutos ? D.minutos + " min" : "—", "duração"],
      [D.volume_txt ? D.volume_txt + " kg" : "—", "volume"],
      [String(D.series || 0), "séries"],
    ];
    const bw = (W - 2 * M - 40) / 3;
    stats.slice(0, 3).forEach(([v, l], i) => {
      const bx = M + i * (bw + 20);
      x.fillStyle = "rgba(255,255,255,.1)"; rr(x, bx, y, bw, 150, 28); x.fill();
      let tam = 54;
      do { x.font = `800 ${tam}px ${font}`; tam -= 2; } while (x.measureText(v).width > bw - 30 && tam > 28);
      txt(v, bx + bw / 2, y + 80, 800, tam + 2, "#fff", "center");
      txt(l, bx + bw / 2, y + 122, 600, 29, "rgba(255,255,255,.7)", "center");
    });
    y += 150;

    // recordes
    if (recs.length) {
      const n = (D.recordes || []).length;
      y += 62;
      txt(n > 1 ? `${n} novos recordes` : "Novo recorde", M, y, 800, 36, "#fde68a");
      y += 22;
      recs.forEach((r) => {
        x.fillStyle = "rgba(250,204,21,.16)"; rr(x, M, y, W - 2 * M, 84, 22); x.fill();
        x.font = `700 34px ${font}`;
        txt(corta(x, r.nome, W - 2 * M - 270), M + 28, y + 54, 700, 34, "#fff");
        txt(`${r.carga} kg`, W - M - 28, y + 55, 800, 38, "#fde68a", "right");
        y += 98;
      });
    }

    // exercícios: só os que couberem
    const jaFoi = recs.map((r) => r.nome);
    const nomes = (D.exercicios || []).filter((n) => !jaFoi.includes(n));
    const linhas = Math.min(nomes.length, Math.floor((pe - 60 - (y + 50)) / 50));
    if (linhas > 0) {
      y += 62;
      nomes.slice(0, linhas).forEach((n) => {
        x.fillStyle = "#a78bfa"; x.beginPath(); x.arc(M + 10, y - 11, 8, 0, Math.PI * 2); x.fill();
        x.font = `500 34px ${font}`;
        txt(corta(x, n, W - 2 * M - 40), M + 36, y, 500, 34, "#fff");
        y += 50;
      });
    }

    txt("treino-tracker.onrender.com", W / 2, pe, 600, 29, "rgba(255,255,255,.6)", "center");
    return new Promise((ok, erro) => c.toBlob((b) => (b ? ok(b) : erro(new Error("sem imagem"))), "image/png"));
  }
  const gerar = (f) => prontos[f] || (prontos[f] = desenhar(f));

  async function mostrar() {
    if (!prev) return;
    const f = formato;
    try {
      const b = await gerar(f);
      if (f !== formato) return;               // trocou de formato enquanto desenhava
      const velho = prev.src;
      prev.src = URL.createObjectURL(b); prev.hidden = false;
      if (velho) URL.revokeObjectURL(velho);
    } catch (_) {}
  }

  if (fmt) fmt.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-f]");
    if (!b || b.dataset.f === formato) return;
    formato = b.dataset.f;
    fmt.querySelectorAll("button").forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
    mostrar();
  });

  btn.addEventListener("click", async () => {
    const old = btn.innerHTML;
    btn.disabled = true; btn.textContent = "Gerando imagem…";
    try {
      const blob = await gerar(formato);
      const file = new File([blob], "meu-treino.png", { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file] });
      } else {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob); a.download = "meu-treino.png";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      }
    } catch (e) {
      if (e && e.name !== "AbortError") {
        prontos[formato] = null;
        alert("Não consegui gerar a imagem neste aparelho.");
      }
    } finally {
      btn.disabled = false; btn.innerHTML = old;
    }
  });

  mostrar();
})();
