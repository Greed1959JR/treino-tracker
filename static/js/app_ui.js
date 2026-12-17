// UI helpers (mobile-first)
// - ativa item do bottom nav conforme rota
// - vibração opcional em ações importantes
// - micro feedback de "pressed" em botões
// - onboarding (1 minuto) + primeiro treino guiado
// - toasts + celebração "treino concluído"

(function(){
  const path = window.location.pathname || "";

  // -------------------------
  // Toast (global)
  // -------------------------
  function ensureToastEl(){
    let el = document.querySelector(".tt-toast");
    if (!el) {
      el = document.createElement("div");
      el.className = "tt-toast";
      document.body.appendChild(el);
    }
    return el;
  }

  window.ttToast = window.ttToast || function ttToast(msg, opts){
    const o = opts || {};
    const el = ensureToastEl();
    el.textContent = msg;
    el.classList.toggle("is-error", !!o.error);
    el.classList.add("show");
    clearTimeout(el._ttTimer);
    el._ttTimer = setTimeout(()=> el.classList.remove("show"), o.duration || 1600);
  };

  // -------------------------
  // Haptics (global)
  // -------------------------
  window.ttHaptic = window.ttHaptic || function ttHaptic(ms=14){
    try{ if (navigator.vibrate) navigator.vibrate(Math.max(8, Math.min(40, ms))); }catch(_){}
  };

  // -------------------------
  // Evita envio duplo de formulários (toque duplo no botão)
  // - Bug real: no cadastro, o 2º envio respondia "nome já existe" (o 1º já
  //   tinha criado a conta) e ainda sobrescrevia o cookie de login.
  // - Trava o form no 1º envio; destrava se outro handler cancelou o envio
  //   (ex.: confirm() respondido com "Cancelar") ou ao voltar pelo histórico.
  // -------------------------
  function ttFormButtons(f){
    return f.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"]');
  }
  function ttUnlockForm(f){
    delete f.dataset.ttLock;
    ttFormButtons(f).forEach(b => { b.disabled = false; });
  }
  document.addEventListener("submit", (e) => {
    const f = e.target;
    if (!(f instanceof HTMLFormElement)) return;
    if ((f.getAttribute("method") || "get").toLowerCase() !== "post") return;
    if (f.hasAttribute("data-allow-resubmit")) return;

    if (f.dataset.ttLock === "1") { e.preventDefault(); return; }
    f.dataset.ttLock = "1";

    setTimeout(() => {
      // outro handler cancelou e não vai enviar depois → destrava
      if (e.defaultPrevented && f.dataset.ttSubmitting !== "1") { ttUnlockForm(f); return; }
      ttFormButtons(f).forEach(b => { b.disabled = true; });
      // segurança: se a resposta demorar muito/falhar, libera de novo
      setTimeout(() => ttUnlockForm(f), 15000);
    }, 0);
  }, true);
  window.addEventListener("pageshow", () => {
    document.querySelectorAll("form[data-tt-lock]").forEach(ttUnlockForm);
  });

  // -------------------------
  // Bottom nav active
  // -------------------------
  document.querySelectorAll(".tt-bottomnav-item").forEach(a => {
    const match = a.getAttribute("data-match") || "";
    if (!match) return;
    const isActive = (path === match) || (match !== "/" && path.startsWith(match));
    if (isActive) a.classList.add("active");
  });

  // -------------------------
  // Pressed feedback
  // -------------------------
  const pressables = document.querySelectorAll(".tt-press, .btn, .tt-card, .tt-bottomnav-item, .tt-home-card");
  pressables.forEach(el => {
    el.addEventListener("touchstart", () => el.classList.add("is-pressed"), {passive:true});
    el.addEventListener("touchend", () => el.classList.remove("is-pressed"), {passive:true});
    el.addEventListener("touchcancel", () => el.classList.remove("is-pressed"), {passive:true});
  });

  // Optional haptics via attribute
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-vibrate]");
    if (!t) return;
    const ms = parseInt(t.getAttribute("data-vibrate") || "12", 10);
    window.ttHaptic(ms);
  });

  // -------------------------
  // Menu popover (⋮) - Meus Treinos / outros
  // - abre/fecha ao clicar no botão
  // - fecha ao clicar fora ou apertar Esc
  // -------------------------
  function closeAllMenus(exceptPop){
    document.querySelectorAll('.tt-menu-pop.open').forEach(pop => {
      if (exceptPop && pop === exceptPop) return;
      pop.classList.remove('open');
      const card = pop.closest('.tt-card, .tt-treino-card');
      if (card) card.classList.remove('tt-menu-open');
    });
  }

  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.tt-menu-btn');
    if (btn){
      e.preventDefault();
      e.stopPropagation();
      const wrap = btn.closest('.tt-menu');
      const pop = wrap ? wrap.querySelector('.tt-menu-pop') : null;
      if (!pop) return;

      const willOpen = !pop.classList.contains('open');
      closeAllMenus();
      if (willOpen) {
        pop.classList.add('open');
        const card = wrap.closest('.tt-card, .tt-treino-card');
        if (card) card.classList.add('tt-menu-open');
      }
      return;
    }

    // clique dentro do menu não fecha
    if (e.target.closest('.tt-menu-pop')) return;
    closeAllMenus();
  }, true);

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeAllMenus();
  });

  // -------------------------
  // Search filter helper (reutilizável)
  // -------------------------
  const normalize = (s) => (s || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "");

  document.querySelectorAll("[data-tt-search]").forEach((search) => {
    const targetSel = search.getAttribute("data-tt-target");
    const list = targetSel ? document.querySelector(targetSel) : document.querySelector("[data-tt-list]");
    if (!list) return;

    const items = () => Array.from(list.querySelectorAll("[data-tt-item]"));

    search.addEventListener("input", () => {
      const q = normalize(search.value.trim());
      items().forEach((li) => {
        const txt = normalize(li.getAttribute("data-tt-name") || li.textContent);
        const show = !q || txt.includes(q);
        li.style.display = show ? "" : "none";
      });
    });
  });

  // -------------------------
  // Celebrate (global)
  // -------------------------
  function removeCelebrate(){
    const overlay = document.querySelector(".tt-celebrate");
    if (overlay) overlay.remove();
  }

  window.ttCelebrate = window.ttCelebrate || function ttCelebrate(message, opts){
    removeCelebrate();
    const o = opts || {};
    const overlay = document.createElement("div");
    overlay.className = "tt-celebrate";
    overlay.innerHTML = `
      <div class="tt-celebrate-backdrop"></div>
      <div class="tt-celebrate-card" role="dialog" aria-modal="true">
        <div class="tt-celebrate-icon" aria-hidden="true"><svg class="tt-ic tt-ic-xl" viewBox="0 0 24 24"><path d="M8 4h8v5a4 4 0 0 1-8 0V4Z"/><path d="M8 6H4v1a4 4 0 0 0 4 4M16 6h4v1a4 4 0 0 1-4 4M12 13v4M8 21h8M9 17h6"/></svg></div>
        <div class="tt-celebrate-title">Mandou bem!</div>
        <div class="tt-celebrate-msg">${(message || "Treino concluído!").replace(/</g,"&lt;")}</div>
        <div class="tt-celebrate-actions">
          <button type="button" class="btn btn-purple w-100" data-tt-celebrate-close>Continuar</button>
        </div>
      </div>
    `;

    const conf = document.createElement("div");
    conf.className = "tt-confetti";
    // 24 partículas
    for (let i=0;i<24;i++){
      const p = document.createElement("i");
      p.style.left = (Math.random()*100).toFixed(2) + "%";
      p.style.animationDelay = (Math.random()*0.35).toFixed(2) + "s";
      p.style.transform = `translateY(-20px) rotate(${Math.floor(Math.random()*180)}deg)`;
      conf.appendChild(p);
    }
    overlay.appendChild(conf);
    document.body.appendChild(overlay);

    const close = () => {
      overlay.classList.add("out");
      setTimeout(()=> overlay.remove(), 240);
      try{ if (o.onClose) o.onClose(); }catch(_){}
    };

    overlay.addEventListener("click", (e)=>{
      if (e.target.closest("[data-tt-celebrate-close]") || e.target.classList.contains("tt-celebrate-backdrop")) close();
    });

    // auto close opcional
    if (o.autoCloseMs){
      setTimeout(close, o.autoCloseMs);
    }
  };

  // -------------------------
  // Onboarding Tour (1 minuto)
  // -------------------------
  function qs(sel){ return document.querySelector(sel); }

  function createTour(){
    const tour = document.createElement("div");
    tour.className = "tt-tour";
    tour.innerHTML = `
      <div class="tt-tour-backdrop"></div>
      <div class="tt-tour-spotlight" aria-hidden="true"></div>
      <div class="tt-tour-card" role="dialog" aria-modal="true">
        <div class="tt-tour-step">Bem-vindo 👋</div>
        <div class="tt-tour-title"></div>
        <div class="tt-tour-text"></div>
        <div class="tt-tour-actions">
          <button type="button" class="btn btn-outline-secondary tt-tour-skip">Pular</button>
          <button type="button" class="btn btn-purple tt-tour-next">Próximo</button>
        </div>
      </div>
    `;
    document.body.appendChild(tour);
    return tour;
  }

  function placeSpotlight(tour, target){
    const sp = tour.querySelector(".tt-tour-spotlight");
    const card = tour.querySelector(".tt-tour-card");
    if (!target){
      sp.style.opacity = "0";
      card.style.transform = "translate(-50%, 0)";
      card.style.left = "50%";
      card.style.top = "auto";
      card.style.bottom = "18px";
      return;
    }
    const r = target.getBoundingClientRect();
    const pad = 10;
    sp.style.opacity = "1";
    sp.style.left = (r.left - pad) + "px";
    sp.style.top = (r.top - pad) + "px";
    sp.style.width = (r.width + pad*2) + "px";
    sp.style.height = (r.height + pad*2) + "px";

    // posiciona card acima ou abaixo
    const spaceBelow = window.innerHeight - r.bottom;
    const top = (spaceBelow > 180) ? (r.bottom + 12) : Math.max(16, r.top - 160);
    card.style.left = Math.min(Math.max(16, r.left), window.innerWidth - 16) + "px";
    card.style.top = top + "px";
    card.style.bottom = "auto";
    card.style.transform = "translate(0, 0)";
  }

  function runTour(steps, storageKey){
    const already = localStorage.getItem(storageKey) === "1";
    if (already) return;

    const tour = createTour();
    let idx = 0;

    const title = tour.querySelector(".tt-tour-title");
    const text = tour.querySelector(".tt-tour-text");
    const stepLabel = tour.querySelector(".tt-tour-step");
    const btnNext = tour.querySelector(".tt-tour-next");
    const btnSkip = tour.querySelector(".tt-tour-skip");

    const render = ()=>{
      const s = steps[idx];
      stepLabel.textContent = `Passo ${idx+1} de ${steps.length}`;
      title.textContent = s.title;
      text.textContent = s.text;
      const target = s.target ? qs(s.target) : null;
      placeSpotlight(tour, target);
      if (s.onShow) { try{s.onShow(tour);}catch(_){ } }
      btnNext.textContent = (idx === steps.length-1) ? "Finalizar" : "Próximo";
    };

    const finish = ()=>{
      localStorage.setItem(storageKey, "1");
      tour.classList.add("out");
      setTimeout(()=> tour.remove(), 200);
    };

    btnNext.addEventListener("click", ()=>{
      window.ttHaptic(12);
      idx += 1;
      if (idx >= steps.length) finish();
      else render();
    });

    btnSkip.addEventListener("click", ()=>{
      window.ttHaptic(10);
      finish();
    });

    tour.querySelector(".tt-tour-backdrop").addEventListener("click", finish);

    render();
  }

  // Tour para primeira vez (Home)
  const isLogged = !!document.querySelector(".tt-shell");
  const isHome = !!document.querySelector(".tt-home");
  if (isLogged && isHome) {
    // pequena espera pro layout estabilizar
    setTimeout(()=>{
      runTour([
        {
          target: null,
          title: "Seu app de treinos em 1 minuto",
          text: "Vou te mostrar rapidinho como usar e você já começa o primeiro treino."
        },
        {
          target: "#ttStartWorkout",
          title: "Comece por aqui",
          text: "Toque em “Iniciar treino” para escolher um treino e começar agora."
        },
        {
          target: ".tt-bottomnav",
          title: "Navegação rápida",
          text: "Use a barra inferior para Treinos, Histórico e Perfil."
        },
        {
          target: "#ttNotifBtn",
          title: "Notificações",
          text: "Aqui você acompanha avisos, lembretes e novidades."
        }
      ], "tt_onboarding_v1");
      // dica extra: se nunca fez treino guiado, marca intenção
      if (localStorage.getItem("tt_first_workout_done") !== "1") {
        localStorage.setItem("tt_should_guided_workout", "1");
      }
    }, 450);
  }

  // -------------------------
  // Primeiro treino guiado (sessão)
  // -------------------------
  const isSession = !!document.querySelector(".tt-series-done-btn") && !!document.querySelector("[data-sxe]");
  if (isLogged && isSession) {
    const should = localStorage.getItem("tt_should_guided_workout") === "1";
    const done = localStorage.getItem("tt_first_workout_done") === "1";
    if (should && !done){
      setTimeout(()=>{
        runTour([
          {
            target: ".tt-series-done-btn",
            title: "Conclua uma série",
            text: "Quando terminar a série, toque aqui. O app marca e já inicia o descanso."
          },
          {
            target: "#ttTimerFab",
            title: "Timer de descanso",
            text: "Use o botão do cronômetro para controlar o descanso entre séries."
          },
          {
            target: ".tt-advanced-toggle",
            title: "Ajuste carga e reps",
            text: "Se precisar, abra “Ajustar detalhes” para editar carga, séries, repetições ou notas."
          },
          {
            target: "form[action*='finalizar'] button",
            title: "Finalize e veja a celebração",
            text: "Ao terminar, finalize o treino. Você vai receber um resumo e motivação 🙂"
          }
        ], "tt_guided_workout_v1");
        // marca como feito quando terminar o tour
        localStorage.setItem("tt_first_workout_done", "1");
        localStorage.removeItem("tt_should_guided_workout");
      }, 650);
    }
  }

})();

// ===== Aviso de "sem internet" (o app mostra a última cópia salva das telas) =====
(function () {
  "use strict";
  var barra = null;
  function mostrar(off) {
    if (off && !barra) {
      barra = document.createElement("div");
      barra.className = "tt-offline";
      barra.setAttribute("role", "status");
      barra.textContent = "Sem internet: mostrando a última versão salva. As séries marcadas sobem quando a conexão voltar.";
      document.body.appendChild(barra);
    }
    if (barra) barra.hidden = !off;
  }
  window.addEventListener("offline", function () { mostrar(true); });
  window.addEventListener("online", function () {
    mostrar(false);
    if (window.ttToast) window.ttToast("Conexão de volta");
  });
  if (navigator.onLine === false) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { mostrar(true); });
    else mostrar(true);
  }
})();
