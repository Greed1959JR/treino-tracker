// UI helpers (mobile-first)
// - ativa item do bottom nav conforme rota
// - vibração opcional em ações importantes
// - micro feedback de "pressed" em botões

(function(){
  const path = window.location.pathname || "";

  // Bottom nav active
  document.querySelectorAll(".tt-bottomnav-item").forEach(a => {
    const match = a.getAttribute("data-match") || "";
    if (!match) return;

    // match exato ou prefixo (para páginas internas)
    const isActive = (path === match) || (match !== "/" && path.startsWith(match));
    if (isActive) a.classList.add("active");
  });

  // Pressed feedback (sem depender de libs)
  const pressables = document.querySelectorAll(".tt-press, .btn, .tt-card, .tt-bottomnav-item");
  pressables.forEach(el => {
    el.addEventListener("touchstart", () => el.classList.add("is-pressed"), {passive:true});
    el.addEventListener("touchend", () => el.classList.remove("is-pressed"), {passive:true});
    el.addEventListener("touchcancel", () => el.classList.remove("is-pressed"), {passive:true});
  });

  // Optional haptics
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-vibrate]");
    if (!t) return;
    const ms = parseInt(t.getAttribute("data-vibrate") || "10", 10);
    if (navigator.vibrate) navigator.vibrate(Math.max(5, Math.min(40, ms)));
  });

  // Search filter helper (Meus Treinos)
  const search = document.querySelector("[data-tt-search]");
  const list = document.querySelector("[data-tt-list]");
  if (search && list){
    const items = Array.from(list.querySelectorAll("[data-tt-item]"));
    const normalize = (s) => (s || "").toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "");
    search.addEventListener("input", () => {
      const q = normalize(search.value.trim());
      items.forEach(li => {
        const txt = normalize(li.getAttribute("data-tt-name") || li.textContent);
        const show = !q || txt.includes(q);
        li.style.display = show ? "" : "none";
      });
    });
  }
})();
