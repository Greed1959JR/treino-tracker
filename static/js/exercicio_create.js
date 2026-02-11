/* Treino Tracker - Criar exercício (usuário)
   - Abre modal via data-tt-open-create-ex
   - Envia POST /exercicios/criar com CSRF
   - Emite evento: window.dispatchEvent(new CustomEvent('tt:exercicio-criado', {detail: exercicio}))
*/
(function () {
  function qs(sel, root) { return (root || document).querySelector(sel); }
  function qsa(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  function getCsrfToken() {
    var meta = qs('meta[name="csrf-token"]');
    return meta ? (meta.getAttribute('content') || '') : '';
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  // estado do modal (permite reaproveitar em páginas diferentes)
  var _endpoint = '/exercicios/criar';
  var _after = ''; // ex: 'reload'

  function openModal(prefillGrupo, endpoint, afterAction) {
    var modalEl = qs('#ttCreateExerciseModal');
    if (!modalEl) return;

    _endpoint = (endpoint || '').trim() || '/exercicios/criar';
    _after = (afterAction || '').trim();

    // Prefill
    var nomeEl = qs('#ttCreateExNome', modalEl);
    var grupoEl = qs('#ttCreateExGrupo', modalEl);
    var instrEl = qs('#ttCreateExInstr', modalEl);
    var errEl = qs('#ttCreateExErr', modalEl);

    if (errEl) errEl.textContent = '';
    if (nomeEl) nomeEl.value = '';
    if (instrEl) instrEl.value = '';
    if (grupoEl) {
      if (prefillGrupo) grupoEl.value = prefillGrupo;
      if (!grupoEl.value) grupoEl.value = '';
    }

    // Show (Bootstrap)
    if (window.bootstrap && window.bootstrap.Modal) {
      var m = window.bootstrap.Modal.getOrCreateInstance(modalEl);
      m.show();
      setTimeout(function(){ if (nomeEl) nomeEl.focus(); }, 150);
    } else {
      // fallback simples
      modalEl.style.display = 'block';
    }
  }

  async function submitCreate() {
    var modalEl = qs('#ttCreateExerciseModal');
    if (!modalEl) return;

    var nome = (qs('#ttCreateExNome', modalEl)?.value || '').trim();
    var grupo = (qs('#ttCreateExGrupo', modalEl)?.value || '').trim();
    var instrucoes = (qs('#ttCreateExInstr', modalEl)?.value || '').trim();

    var errEl = qs('#ttCreateExErr', modalEl);
    function setErr(msg){ if (errEl) errEl.textContent = msg || ''; }

    if (!nome) { setErr('Nome é obrigatório.'); return; }
    if (!grupo) { setErr('Grupo muscular é obrigatório.'); return; }

    setErr('');
    var btn = qs('#ttCreateExSubmit', modalEl);
    var prevText = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = 'Criando...'; }

    try {
      var resp = await fetch(_endpoint || '/exercicios/criar', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': getCsrfToken()
        },
        body: JSON.stringify({ nome: nome, grupo: grupo, instrucoes: instrucoes })
      });

      var data = await resp.json().catch(function(){ return null; });
      if (!resp.ok || !data || !data.ok) {
        setErr((data && data.error) ? data.error : 'Erro ao criar exercício.');
        return;
      }

      var ex = data.exercicio;
      // Dispara evento global pra página decidir como inserir
      window.dispatchEvent(new CustomEvent('tt:exercicio-criado', { detail: ex }));

      // Ação pós-criação (ex: recarregar página)
      if (_after === 'reload') {
        setTimeout(function(){ window.location.reload(); }, 250);
      }

      // Fecha modal
      if (window.bootstrap && window.bootstrap.Modal) {
        var m = window.bootstrap.Modal.getInstance(modalEl);
        if (m) m.hide();
      } else {
        modalEl.style.display = 'none';
      }
    } catch (e) {
      setErr('Falha de rede ao criar exercício.');
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = prevText; }
    }
  }

  // Bind: botões que abrem modal
  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('[data-tt-open-create-ex],#ttOpenCreateExercise');
    if (!btn) return;
    ev.preventDefault();
    var prefillGrupo = btn.getAttribute('data-tt-prefill-grupo') || '';
    var endpoint = btn.getAttribute('data-tt-create-endpoint') || '/exercicios/criar';
    var afterAction = btn.getAttribute('data-tt-after') || 'reload';
    openModal(prefillGrupo, endpoint, afterAction);
  });

  // Bind submit no modal
  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('#ttCreateExSubmit');
    if (!btn) return;
    ev.preventDefault();
    submitCreate();
  });

  // Enter no campo nome ou instruções
  document.addEventListener('keydown', function(ev){
    var modalEl = qs('#ttCreateExerciseModal');
    if (!modalEl) return;
    if (modalEl.classList && !modalEl.classList.contains('show')) return;
    if (ev.key === 'Enter') {
      var tag = (ev.target && ev.target.tagName || '').toLowerCase();
      if (tag === 'textarea') return; // deixa enter em textarea
      if (ev.target && (ev.target.id === 'ttCreateExNome' || ev.target.id === 'ttCreateExGrupo')) {
        ev.preventDefault();
        submitCreate();
      }
    }
  });

  // Export helpers (se precisar)
  window.TTCreateExercise = { openModal: openModal, submit: submitCreate, _escape: escapeHtml };
})();
