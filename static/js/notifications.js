(function(){
  const btn = document.getElementById('ttNotifBtn');
  const drawer = document.getElementById('ttNotifDrawer');
  const overlay = document.getElementById('ttNotifOverlay');
  const closeBtn = document.getElementById('ttNotifClose');
  const clearAllBtn = document.getElementById('ttNotifClearAll');
  const body = document.getElementById('ttNotifBody');
  const dot = document.getElementById('ttNotifDot');
  const csrf = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';

  if(!btn || !drawer || !overlay || !body) return;

  function sanitizeNotifHtml(html){
    // Sanitização defensiva: remove scripts, handlers inline e URLs javascript:
    const parser = new DOMParser();
    const doc = parser.parseFromString(String(html || ''), 'text/html');

    // remove tags perigosas
    doc.querySelectorAll('script, iframe, object, embed, link[rel="import"], meta').forEach(n => n.remove());

    // remove atributos perigosos e valida href/src
    const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_ELEMENT, null);
    while(walker.nextNode()){
      const el = walker.currentNode;
      // remove on* handlers
      [...el.attributes].forEach(attr => {
        const name = attr.name.toLowerCase();
        const value = String(attr.value || '');
        if(name.startsWith('on')) el.removeAttribute(attr.name);
        if((name === 'href' || name === 'src') && value.trim().toLowerCase().startsWith('javascript:')){
          el.removeAttribute(attr.name);
        }
      });
    }

    return doc.body.innerHTML;
  }

  function openDrawer(){
    overlay.hidden = false;
    drawer.classList.add('open');
    drawer.setAttribute('aria-hidden','false');
    loadPanel();
    // marcou como visto (remove bolinha) — backend também vai atualizar last_seen
    if(dot) dot.classList.remove('on');
  }
  function closeDrawer(){
    drawer.classList.remove('open');
    drawer.setAttribute('aria-hidden','true');
    overlay.hidden = true;
  }

  async function loadPanel(){
    body.innerHTML = '<div class="tt-notif-loading">Carregando…</div>';
    try{
      const res = await fetch('/notificacoes/painel', { headers: { 'X-Requested-With': 'fetch' }});
      const html = await res.text();
      body.innerHTML = sanitizeNotifHtml(html);
      bindSwipe();
    }catch(e){
      body.innerHTML = '<div class="tt-notif-empty">Não foi possível carregar as notificações.</div>';
    }
  }

  async function post(url, data){
    const res = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type':'application/json',
        'X-CSRF-Token': csrf,
        'X-Requested-With':'fetch'
      },
      body: JSON.stringify(data || {})
    });
    if(!res.ok) throw new Error('HTTP ' + res.status);
    return res;
  }

  async function dismiss(id, el){
    if(!id) return;
    try{
      await post('/notificacoes/dismiss', { id });
    }catch(e){}
    if(el){
      el.style.opacity = '0';
      el.style.transform = 'translateX(120%)';
      setTimeout(()=> el.remove(), 180);
    }
  }

  function bindSwipe(){
    const items = body.querySelectorAll('.tt-notif-item[data-notif-id]');
    items.forEach(el => {
      let startX = 0, curX = 0, dragging = false;
      const id = el.getAttribute('data-notif-id');

      function onStart(e){
        dragging = true;
        startX = (e.touches ? e.touches[0].clientX : e.clientX);
        curX = 0;
        el.style.transition = 'none';
      }
      function onMove(e){
        if(!dragging) return;
        const x = (e.touches ? e.touches[0].clientX : e.clientX);
        curX = x - startX;
        if(curX < 0) curX = 0; // só arrasta para direita
        el.style.transform = `translateX(${curX}px)`;
        if(curX > 8) el.style.opacity = `${Math.max(0.35, 1 - curX/240)}`;
      }
      async function onEnd(){
        if(!dragging) return;
        dragging = false;
        el.style.transition = 'transform .18s ease, opacity .18s ease';
        if(curX > 90){
          await dismiss(id, el);
        }else{
          el.style.transform = 'translateX(0)';
          el.style.opacity = '1';
        }
      }

      el.addEventListener('touchstart', onStart, {passive:true});
      el.addEventListener('touchmove', onMove, {passive:true});
      el.addEventListener('touchend', onEnd);
      // desktop drag (opcional)
      el.addEventListener('mousedown', onStart);
      window.addEventListener('mousemove', onMove);
      window.addEventListener('mouseup', onEnd);

      // botões internos
      el.querySelectorAll('[data-notif-action]').forEach(btn=>{
        btn.addEventListener('click', async (ev)=>{
          ev.preventDefault();
          const action = btn.getAttribute('data-notif-action');
          const payload = JSON.parse(btn.getAttribute('data-notif-payload') || '{}');
          try{
            btn.disabled = true;
            await post(action, payload);
            await dismiss(id, el);
          }catch(e){
            // antes o botão não fazia nada e a pessoa não sabia que tinha falhado
            btn.disabled = false;
            btn.textContent = 'Não deu. Tentar de novo';
          }
        });
      });

      // botão "dispensar" explícito
      el.querySelectorAll('[data-notif-dismiss]').forEach(b=>{
        b.addEventListener('click', async (ev)=>{
          ev.preventDefault();
          await dismiss(id, el);
        });
      });
    });

    const emptyCheck = ()=> {
      if(!body.querySelector('.tt-notif-item')) {
        body.innerHTML = '<div class="tt-notif-empty">Sem notificações no momento.</div>';
      }
    };
    setTimeout(emptyCheck, 300);
  }

  btn.addEventListener('click', (e)=>{ e.preventDefault(); openDrawer(); });
  overlay.addEventListener('click', closeDrawer);
  closeBtn?.addEventListener('click', closeDrawer);

  clearAllBtn?.addEventListener('click', async ()=>{
    try{
      await post('/notificacoes/clear_all', {});
    }catch(e){}
    body.innerHTML = '<div class="tt-notif-empty">Sem notificações no momento.</div>';
  });
})();