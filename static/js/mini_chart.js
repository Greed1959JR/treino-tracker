/* Gráfico de linha leve em SVG (substitui o Chart.js: ~3 KB em vez de ~200 KB).
   Uso: ttMiniChart(elemento, [{x:"12/03", y: 40}, ...], {unidade: "kg", cor: "#7c3aed"})
   - toque/arraste no gráfico mostra o valor do ponto
*/
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const el = (n, a) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const fmt = (v) => (Math.round(v * 10) / 10).toLocaleString("pt-BR");

  function niceStep(range) {
    const raw = range / 4, p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    const n = raw / p;
    return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * p;
  }

  window.ttMiniChart = function (box, pts, opt) {
    opt = opt || {};
    box.innerHTML = "";
    pts = (pts || []).filter((p) => p.y !== null && p.y !== undefined && isFinite(p.y));
    if (!pts.length) { box.innerHTML = '<div class="text-muted small p-3 text-center">Sem dados ainda.</div>'; return; }

    const W = 340, H = 190, L = 38, R = 10, T = 14, B = 26;
    const cor = opt.cor || "#7c3aed";
    let min = Math.min(...pts.map((p) => p.y)), max = Math.max(...pts.map((p) => p.y));
    if (min === max) { min -= 1; max += 1; }
    const step = niceStep(max - min);
    min = Math.floor(min / step) * step; max = Math.ceil(max / step) * step;
    const X = (i) => L + (pts.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (pts.length - 1));
    const Y = (v) => T + (H - T - B) * (1 - (v - min) / (max - min));

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "tt-mchart", role: "img",
      "aria-label": `${opt.titulo || "Gráfico"}: de ${fmt(pts[0].y)} a ${fmt(pts[pts.length - 1].y)} ${opt.unidade || ""}` });

    // grade + eixo Y
    for (let v = min; v <= max + 1e-9; v += step) {
      svg.appendChild(el("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: "tt-mchart-grid" }));
      const t = el("text", { x: L - 6, y: Y(v) + 3, class: "tt-mchart-lbl", "text-anchor": "end" });
      t.textContent = fmt(v); svg.appendChild(t);
    }
    // eixo X (no máx. 5 datas)
    const cada = Math.max(1, Math.ceil(pts.length / 5));
    pts.forEach((p, i) => {
      if (i % cada && i !== pts.length - 1) return;
      const ancora = pts.length > 1 && i === pts.length - 1 ? "end" : (pts.length > 1 && i === 0 ? "start" : "middle");
      const t = el("text", { x: X(i), y: H - 8, class: "tt-mchart-lbl", "text-anchor": ancora });
      t.textContent = p.x; svg.appendChild(t);
    });

    // área + linha
    const d = pts.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p.y).toFixed(1)}`).join(" ");
    const gid = "g" + Math.random().toString(36).slice(2, 8);
    const defs = el("defs", {}), grad = el("linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 });
    grad.appendChild(el("stop", { offset: "0", "stop-color": cor, "stop-opacity": ".28" }));
    grad.appendChild(el("stop", { offset: "1", "stop-color": cor, "stop-opacity": "0" }));
    defs.appendChild(grad); svg.appendChild(defs);
    svg.appendChild(el("path", { d: `${d} L${X(pts.length - 1)},${H - B} L${X(0)},${H - B} Z`, fill: `url(#${gid})` }));
    svg.appendChild(el("path", { d, fill: "none", stroke: cor, "stroke-width": 2.5, "stroke-linejoin": "round", "stroke-linecap": "round" }));

    // pontos (recorde em dourado)
    const best = Math.max(...pts.map((p) => p.y));
    pts.forEach((p, i) => {
      const top = opt.destaque !== false && p.y === best;
      svg.appendChild(el("circle", { cx: X(i), cy: Y(p.y), r: top ? 4.5 : 3, fill: top ? "#f59e0b" : cor, stroke: "#fff", "stroke-width": 1.5 }));
    });

    // dica ao tocar
    const guia = el("line", { y1: T, y2: H - B, class: "tt-mchart-guide", visibility: "hidden" });
    const dica = el("g", { visibility: "hidden" });
    const bg = el("rect", { rx: 6, height: 20, class: "tt-mchart-tip" });
    const tt = el("text", { class: "tt-mchart-tiptxt", "text-anchor": "middle" });
    dica.appendChild(bg); dica.appendChild(tt);
    svg.appendChild(guia); svg.appendChild(dica);
    function mostrar(ev) {
      const r = svg.getBoundingClientRect();
      const cx = ((ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left) * (W / r.width);
      let i = 0, dmin = Infinity;
      pts.forEach((_, k) => { const dd = Math.abs(X(k) - cx); if (dd < dmin) { dmin = dd; i = k; } });
      const x = X(i), y = Y(pts[i].y);
      tt.textContent = `${pts[i].x}: ${fmt(pts[i].y)} ${opt.unidade || ""}`;
      const w = tt.textContent.length * 6.2 + 12;
      const bx = Math.min(Math.max(x - w / 2, 2), W - w - 2), by = Math.max(y - 30, 0);
      bg.setAttribute("x", bx); bg.setAttribute("y", by); bg.setAttribute("width", w);
      tt.setAttribute("x", bx + w / 2); tt.setAttribute("y", by + 14);
      guia.setAttribute("x1", x); guia.setAttribute("x2", x);
      guia.setAttribute("visibility", "visible"); dica.setAttribute("visibility", "visible");
    }
    svg.addEventListener("pointerdown", mostrar);
    svg.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" || e.buttons) mostrar(e); });
    svg.addEventListener("pointerleave", () => { guia.setAttribute("visibility", "hidden"); dica.setAttribute("visibility", "hidden"); });
    box.appendChild(svg);
  };
})();
