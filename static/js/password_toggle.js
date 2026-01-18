/* ==========================================
   PASSWORD TOGGLE – ARQUIVO COMPLETO
   Arquivo: static/js/password_toggle.js
   ========================================== */

(function () {
  function setState(btn, visible) {
    btn.setAttribute("aria-pressed", visible ? "true" : "false");
    btn.setAttribute("aria-label", visible ? "Ocultar senha" : "Mostrar senha");
    btn.textContent = visible ? "🙈" : "👁️";
    btn.classList.toggle("visible", visible);
  }

  function findInput(btn) {
    const targetId = btn.getAttribute("data-target");
    if (targetId) return document.getElementById(targetId);

    const wrap = btn.closest(".tt-password-wrapper") || btn.parentElement;
    if (!wrap) return null;

    return wrap.querySelector('input[type="password"], input[type="text"]');
  }

  function initButton(btn) {
    const input = findInput(btn);
    if (!input) return;

    setState(btn, input.type === "text");

    btn.addEventListener("click", function (e) {
      e.preventDefault();

      const willShow = input.type === "password";
      input.type = willShow ? "text" : "password";

      setState(btn, willShow);

      try { input.focus(); } catch (err) {}
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".tt-toggle-password").forEach(initButton);
  });
})();
