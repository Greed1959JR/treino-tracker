// Treino Tracker — estica o desenho do corpo (templates/_corpo.html) conforme as medidas.
// ttCorpoForma(svg, forma): forma = {ombro, peito, cintura, quadril, braco, perna}; 1 = desenho original.
// forma.musculo (0 a 1) diz quanto os músculos aparecem.
// Cada ponto do desenho original (metade direita, centro em x = 100) é movido; as curvas acompanham.
(function () {
  "use strict";
  var suave = function (t) { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); };
  // liga pontos [y, valor] com uma curva suave
  function curva(pts, y) {
    if (y <= pts[0][0]) return pts[0][1];
    for (var i = 1; i < pts.length; i++) {
      if (y <= pts[i][0]) {
        var a = pts[i - 1], b = pts[i];
        return a[1] + (b[1] - a[1]) * suave((y - a[0]) / (b[0] - a[0]));
      }
    }
    return pts[pts.length - 1][1];
  }
  function ponto(x, y, parte, f) {
    if (parte === "cabeca") return [x, y];
    var tronco = curva([[42, 1], [60, 1 + (f.ombro - 1) * 0.6], [76, f.ombro], [98, f.peito], [140, f.cintura], [162, f.cintura], [198, f.quadril]], y);
    var noTronco = 100 + (x - 100) * tronco;
    if (parte === "braco") {
      // o braço anda junto com o ombro e se afasta se o tronco alargar
      var meia = curva([[76, 40], [108, 38], [140, 36], [160, 38], [190, 45]], y);
      var anda = Math.max(44 * (f.ombro - 1), meia * (tronco - 1));
      var eixo = curva([[70, 146], [100, 147], [138, 152], [186, 163], [211, 166]], y);
      var mao = y > 186 ? 1 + (f.braco - 1) * 0.3 : f.braco;
      var noBraco = eixo + anda + (x - eixo) * mao;
      var b = suave((y - 72) / 36);
      return [noTronco + (noBraco - noTronco) * b, y];
    }
    if (y < 190) return [noTronco, y];
    var grossa = curva([[200, f.perna], [270, f.perna], [320, 1 + (f.perna - 1) * 0.7], [362, 1]], y);
    var naPerna = 124 + 24 * (f.quadril - 1) + (x - 124) * grossa;
    var p = suave((y - 190) / 40);
    return [x <= 100.5 ? x : Math.max(100.6, noTronco + (naPerna - noTronco) * p), y];
  }
  window.ttCorpoForma = function (svg, f) {
    svg.querySelectorAll("path[data-p]").forEach(function (el) {
      var d = el.ttD || (el.ttD = el.getAttribute("d"));
      el.setAttribute("d", d.replace(/(-?[\d.]+)[ ,](-?[\d.]+)/g, function (_, x, y) {
        var q = ponto(+x, +y, el.dataset.p, f);
        return q[0].toFixed(1) + " " + q[1];
      }));
    });
    svg.style.setProperty("--musculo", f.musculo);
    svg.ttForma = f;
  };
  // passa de uma forma para outra aos poucos
  window.ttCorpoAnimar = function (svg, para, ms) {
    var de = svg.ttForma || para, t0 = null, vez = (svg.ttVez = (svg.ttVez || 0) + 1);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { window.ttCorpoForma(svg, para); return; }
    requestAnimationFrame(function quadro(t) {
      if (vez !== svg.ttVez) return; // já pediram outra forma
      t0 = t0 === null ? t : t0;
      var k = suave((t - t0) / ms), f = {};
      Object.keys(para).forEach(function (c) { f[c] = de[c] + (para[c] - de[c]) * k; });
      window.ttCorpoForma(svg, f);
      if (k < 1) requestAnimationFrame(quadro);
    });
  };
  function iniciar() {
    document.querySelectorAll("svg.tt-corpo[data-forma]").forEach(function (s) {
      window.ttCorpoForma(s, JSON.parse(s.dataset.forma));
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar); else iniciar();
})();
