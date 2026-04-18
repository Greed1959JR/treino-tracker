(() => {
  const form = document.getElementById("iaForm");
  if (!form) return;

  // ---------- Wizard (steps) ----------
  const steps = Array.from(document.querySelectorAll(".ia-step"));
  const stepNowEl = document.getElementById("iaStepNow");
  const stepTotalEl = document.getElementById("iaStepTotal");
  const stepBarEl = document.getElementById("iaStepBar");
  const prevBtn = document.getElementById("iaPrev");
  const nextBtn = document.getElementById("iaNext");
  const dots = Array.from(document.querySelectorAll(".ia-stepper__dot"));
  const labels = Array.from(document.querySelectorAll(".ia-stepper__label"));

  let stepIndex = 0;

  function clamp(n, a, b) { return Math.max(a, Math.min(b, n)); }

  function showStep(idx) {
    stepIndex = clamp(idx, 0, steps.length - 1);

    steps.forEach((s, i) => s.classList.toggle("is-on", i === stepIndex));
    dots.forEach((d, i) => d.classList.toggle("is-on", i <= stepIndex));
    labels.forEach((l, i) => l.classList.toggle("is-on", i <= stepIndex));

    if (stepNowEl) stepNowEl.textContent = String(stepIndex + 1);
    if (stepTotalEl) stepTotalEl.textContent = String(steps.length);

    const pct = steps.length <= 1 ? 100 : (stepIndex / (steps.length - 1)) * 100;
    if (stepBarEl) stepBarEl.style.width = `${pct}%`;

    if (prevBtn) prevBtn.disabled = stepIndex === 0;
    if (nextBtn) {
      const isLast = stepIndex === steps.length - 1;
      nextBtn.style.display = isLast ? "none" : "inline-flex";
    }

    // Scroll suave para o topo do wizard
    const top = document.querySelector(".ia-stepper");
    if (top) top.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  prevBtn?.addEventListener("click", () => showStep(stepIndex - 1));
  nextBtn?.addEventListener("click", () => showStep(stepIndex + 1));

  labels.forEach((l) => {
    l.addEventListener("click", () => {
      const s = parseInt(l.getAttribute("data-step-label") || "0", 10);
      showStep(s);
    });
  });

  showStep(0);

  // ---------- Buttons / status ----------
  const btnGerar = document.getElementById("btnGerar");
  const statusEl = document.getElementById("iaStatus");
  const previewSection = document.getElementById("previewSection");

  function setBusy(btn, busy) {
    if (!btn) return;
    btn.disabled = !!busy;
    btn.classList.toggle("is-busy", !!busy);
  }

  function setStatus(el, msg, kind) {
    if (!el) return;
    el.textContent = msg || "";
    el.classList.remove("is-ok", "is-warn", "is-err");
    if (kind) el.classList.add(kind === "ok" ? "is-ok" : kind === "warn" ? "is-warn" : "is-err");
  }

  // ---------- Overlay (loading) ----------
  const overlay = document.getElementById("iaOverlay");
  const overlayTip = document.getElementById("iaOverlayTip");
  const progressFill = document.getElementById("iaProgressFill");
  const progressPct = document.getElementById("iaProgressPct");

  const tips = [
    "Analisando seu objetivo e nível…",
    "Escolhendo exercícios do seu banco…",
    "Ajustando séries e reps para evolução constante…",
    "Equilibrando volume e recuperação…",
    "Definindo descansos e observações…",
    "Montando uma divisão inteligente para a semana…"
  ];

  let tipTimer = null;
  let progTimer = null;
  let fakePct = 0;

  function openOverlay() {
    if (!overlay) return;
    overlay.classList.add("is-on");
    overlay.setAttribute("aria-hidden", "false");

    fakePct = 0;
    if (progressFill) progressFill.style.width = "0%";
    if (progressPct) progressPct.textContent = "0%";
    if (overlayTip) overlayTip.textContent = tips[0];

    // Rotaciona dicas
    let i = 0;
    tipTimer = window.setInterval(() => {
      i = (i + 1) % tips.length;
      if (overlayTip) overlayTip.textContent = tips[i];
    }, 1400);

    // Barra fake: sobe rápido até 70%, depois vai devagar até 95%
    progTimer = window.setInterval(() => {
      const target = fakePct < 70 ? 70 : 95;
      const step = fakePct < 70 ? 6 : 1;
      fakePct = Math.min(target, fakePct + step);

      if (progressFill) progressFill.style.width = `${fakePct}%`;
      if (progressPct) progressPct.textContent = `${fakePct}%`;
    }, 350);
  }

  function closeOverlay(done = false) {
    if (!overlay) return;
    window.clearInterval(tipTimer); tipTimer = null;
    window.clearInterval(progTimer); progTimer = null;

    if (done) {
      if (progressFill) progressFill.style.width = "100%";
      if (progressPct) progressPct.textContent = "100%";
      if (overlayTip) overlayTip.textContent = "Pronto! Preparando a prévia…";
      // pequena pausa para “sentir” o final
      setTimeout(() => {
        overlay.classList.remove("is-on");
        overlay.setAttribute("aria-hidden", "true");
      }, 450);
      return;
    }

    overlay.classList.remove("is-on");
    overlay.setAttribute("aria-hidden", "true");
  }

  // ---------- Chips ----------
  document.querySelectorAll(".ia-chips").forEach((wrap) => {
    wrap.addEventListener("click", (e) => {
      const chip = e.target.closest(".ia-chip");
      if (!chip) return;

      const targetId = wrap.getAttribute("data-target");
      const input = document.getElementById(targetId);
      if (!input) return;

      const value = chip.getAttribute("data-value") || chip.textContent.trim();
      const cur = (input.value || "").trim();
      const parts = cur && cur.toLowerCase() !== "não sei"
        ? cur.split(",").map((p) => p.trim()).filter(Boolean)
        : [];

      const idx = parts.findIndex((p) => p.toLowerCase() === value.toLowerCase());
      if (idx >= 0) {
        parts.splice(idx, 1);
        chip.classList.remove("is-on");
      } else {
        parts.push(value);
        chip.classList.add("is-on");
      }

      input.value = parts.length ? parts.join(", ") : "Não sei";
    });
  });

  // ---------- Preview rendering ----------
  function escapeHtml(s) {
    return String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function renderPreview(preview) {
    if (!previewSection) return;

    if (!preview) {
      previewSection.innerHTML = "";
      return;
    }

    if (preview.type === "non_workout") {
      previewSection.innerHTML = `<div class="ia-alert ia-alert--info">${escapeHtml(preview.message || "Posso te ajudar com treinos.")}</div>`;
      return;
    }

    if (preview.type !== "workouts") {
      previewSection.innerHTML = `<div class="ia-alert ia-alert--warn">Não consegui gerar um treino agora. Tente novamente.</div>`;
      return;
    }

    const workouts = Array.isArray(preview.workouts) ? preview.workouts : [];
    const cards = workouts.map((w) => {
      const title = escapeHtml(w.nome || w.nome_treino || "Treino");
      const desc = w.descricao ? `<div class="ia-workout__desc">${escapeHtml(w.descricao)}</div>` : "";
      const itens = Array.isArray(w.exercicios) ? w.exercicios : [];
      const list = itens.map((ex) => {
        const en = escapeHtml(ex.nome || ex.exercicio_nome || "Exercício");
        const series = escapeHtml(ex.series ?? "");
        const reps = escapeHtml(ex.reps ?? "");
        const obs = ex.observacao ? `<div class="ia-workout__obs">${escapeHtml(ex.observacao)}</div>` : "";
        return `<li><strong>${en}</strong> — ${series} séries • reps: ${reps}${obs}</li>`;
      }).join("");
      return `<div class="ia-workout"><div class="ia-workout__title">${title}</div>${desc}<ol class="ia-workout__list">${list}</ol></div>`;
    }).join("");

    previewSection.innerHTML = `
      <h3 class="ia-preview__title">Prévia</h3>
      <div class="ia-preview__grid">${cards}</div>
      <div class="ia-save">
        <button id="btnSalvar" class="ia-btn ia-btn--success" type="button">
          <span class="ia-btn__text">Salvar treinos</span>
          <span class="ia-spinner" aria-hidden="true"></span>
        </button>
        <div id="iaSaveStatus" class="ia-status" aria-live="polite"></div>
      </div>
    `;

    const newBtnSalvar = document.getElementById("btnSalvar");
    const newSaveStatus = document.getElementById("iaSaveStatus");
    if (newBtnSalvar) {
      newBtnSalvar.addEventListener("click", () => handleSave(newBtnSalvar, newSaveStatus));
    }

    // Leva usuário até a prévia
    previewSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ---------- Generate / Save ----------
  async function handleGenerate() {
    setStatus(statusEl, "", null);
    setBusy(btnGerar, true);
    setStatus(statusEl, "Gerando…", "warn");
    openOverlay();

    try {
      const fd = new FormData(form);
      const resp = await fetch(form.action, {
        method: "POST",
        body: fd,
        headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" }
      });

      if (!resp.ok) {
        const t = await resp.text();
        throw new Error(t || `Erro ${resp.status}`);
      }

      const preview = await resp.json();
      closeOverlay(true);
      renderPreview(preview);

      const hasWorkouts = preview && preview.type === "workouts" && Array.isArray(preview.workouts) && preview.workouts.length > 0;
      if (!hasWorkouts) {
        setStatus(statusEl, "Pronto! Confira a resposta abaixo.", "ok");
        return;
      }

      setStatus(statusEl, "Prévia pronta. Salvando treinos…", "warn");
      const autoSaveBtn = document.getElementById("btnSalvar");
      const autoSaveStatus = document.getElementById("iaSaveStatus");
      if (autoSaveBtn) {
        await handleSave(autoSaveBtn, autoSaveStatus);
      } else {
        setStatus(statusEl, "Treinos gerados. Toque em salvar para concluir.", "ok");
      }
    } catch (err) {
      console.error(err);
      closeOverlay(false);
      setStatus(statusEl, "Não consegui gerar agora. Tente novamente.", "err");
    } finally {
      setBusy(btnGerar, false);
    }
  }

  async function handleSave(btn, el) {
    setStatus(el, "", null);
    setBusy(btn, true);
    setStatus(el, "Salvando…", "warn");
    openOverlay();

    try {
      const csrf = (form.querySelector('input[name="csrf_token"]')?.value || "").trim();
      const fd = new FormData();
      if (csrf) fd.append("csrf_token", csrf);

      const resp = await fetch("/ia_treinos/salvar", {
        method: "POST",
        body: fd,
        headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" }
      });

      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) throw new Error(data.error || `Erro ${resp.status}`);

      closeOverlay(true);
      setStatus(el, `Salvo! (${data.saved} treino(s))`, "ok");
      if (data.redirect) setTimeout(() => { window.location.href = data.redirect; }, 650);
    } catch (err) {
      console.error(err);
      closeOverlay(false);
      setStatus(el, "Não consegui salvar. Gere novamente e tente.", "err");
    } finally {
      setBusy(btn, false);
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    handleGenerate();
  });
})();
