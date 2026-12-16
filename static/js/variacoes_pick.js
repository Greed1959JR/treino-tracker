// Treino Tracker — botões de variação nas telas de escolher exercícios
//
// Marcação esperada:
//   <div data-vfam>                        ← card da família (ex.: Supino)
//     <button class="tt-var-chip" data-var="ID">Reto<span class="tt-var-dot"></span></button> …
//     <div data-vvar="ID">  …card com <input type=checkbox value="ID">…  </div>
//     <div data-vvar="ID2" hidden> … </div>
//   </div>
// - tocar no botão mostra o card daquela variação (os outros ficam escondidos,
//   mas continuam no formulário: o que foi marcado é enviado)
// - variação marcada ganha um pontinho verde no botão
(function () {
  "use strict";

  function marcarPontos(fam) {
    fam.querySelectorAll(".tt-var-chip[data-var]").forEach(function (c) {
      var box = fam.querySelector('[data-vvar="' + c.dataset.var + '"] input[type=checkbox]');
      c.classList.toggle("tt-var-on", !!(box && box.checked));
    });
  }

  document.addEventListener("click", function (ev) {
    var chip = ev.target.closest(".tt-var-chip[data-var]");
    if (!chip) return;
    var fam = chip.closest("[data-vfam]");
    if (!fam) return;
    ev.preventDefault();
    fam.querySelectorAll(".tt-var-chip[data-var]").forEach(function (c) {
      c.setAttribute("aria-pressed", c === chip ? "true" : "false");
    });
    fam.querySelectorAll("[data-vvar]").forEach(function (v) {
      v.hidden = v.getAttribute("data-vvar") !== chip.dataset.var;
    });
  });

  document.addEventListener("change", function (ev) {
    if (!ev.target.matches || !ev.target.matches("input[type=checkbox]")) return;
    var fam = ev.target.closest("[data-vfam]");
    if (fam) marcarPontos(fam);
  });

  // ao voltar para a página (botão voltar), o navegador pode restaurar caixas marcadas
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("[data-vfam]").forEach(marcarPontos);
  });
})();
