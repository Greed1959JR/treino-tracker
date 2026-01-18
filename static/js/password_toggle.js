(function () {
  function setLabel(btn, visible) {
    btn.textContent = visible ? "Ocultar" : "Mostrar";
    btn.setAttribute("aria-pressed", visible ? "true" : "false");
  }

  function findInput(btn) {
    const targetId = btn.getAttribute("data-target");
    if (targetId) {
      return document.getElementById(targetId);
    }
    // fallback: procura input no mesmo contêiner
    const wrap = btn.closest(".tt-password-wrapper") || btn.parentElement;
    if (!wrap) return null;
    return wrap.querySelector("input");
  }

  function initButton(btn) {
    const input = findInput(btn);
    if (!input) return;

    const update = function () {
      setLabel(btn, input.type === "text");
    };
    update();

    btn.addEventListener("click", function (e) {
      e.preventDefault();
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      update();
      try { input.focus(); } catch (err) {}
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".tt-toggle-password").forEach(initButton);
  });
})();
