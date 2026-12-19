/* =====================================================================
   Kit de interações do homelab — interacoes.js v1.1.2 (18/12/2026)
   Servido em https://assets.home/interacoes.js (CT204, data/sites/assets)
   Fonte: /opt/homelab-memory/design/interacoes/  ·  Regra: .claude/rules/design-interacoes.md

   Uso: <link rel="stylesheet" href="https://assets.home/interacoes.css">
        <script src="https://assets.home/interacoes.js" defer></script>
   Liga sozinho tudo que tiver as classes/atributos abaixo, inclusive o que for
   desenhado depois por JS (observa o DOM). API em window.IX.

   01 toggle squash    <button class="ix-toggle" role="switch" aria-checked="false"></button>   evento ix:toggle {ligado}
                       em formulário: <label><input type="checkbox" class="ix-sr"><span class="ix-toggle"></span> Texto</label>
                       botão de estado (aria-pressed) que já existe: <button aria-pressed="true" data-ix-amassa>
   02 hold to confirm  <button data-ix-segurar="1500">Apagar</button>                             evento ix:confirmar
   03 magnetic button  <button data-ix-ima>…</button>   (data-ix-ima="0.35" = força; só com mouse)
   04 tap pill glide   <nav class="ix-pilulas" data-ix-auto>…botões; ativo = .ativo/aria-selected/aria-current
   05 skeleton handoff <div id="x"><i class="ix-esqueleto" style="height:40px"></i></div>  IX.entregar(x, html)
   06 button→progress  const p = IX.progresso(botao); p.definir(.4); p.ok(); p.erro('falhou')
   07 origin-aware     <button data-ix-menu="idDoMenu">  +  <div id="idDoMenu" class="ix-menu" hidden>
   08 search expand    <label class="ix-busca"><button type="button">⌕</button><input type="search"></label>
   09 velocity tilt    <div data-ix-inclina>…   (dentro de [data-ix-rolagem] segue a rolagem daquele elemento)
   10 liquid heart     <button class="ix-coracao" aria-pressed="false" aria-label="Favorito"></button>
                       data-ix-tipo="adquirido" = verde ("já tenho")              evento ix:coracao {marcado}
   ===================================================================== */
(function () {
  'use strict';
  if (window.IX) return;

  const reduz = matchMedia('(prefers-reduced-motion: reduce)');
  const mouse = matchMedia('(hover: hover) and (pointer: fine)');
  const IX = { versao: '1.1.2' };
  const emite = (el, nome, detail) => el.dispatchEvent(new CustomEvent(nome, { bubbles: true, detail }));
  const reinicia = (el, classe) => { el.classList.remove(classe); void el.offsetWidth; el.classList.add(classe); };
  let seq = 0;

  /* ---------- 01 · toggle squash ---------- */
  function toggle(el) {
    if (!el.querySelector(':scope > i')) el.insertAdjacentHTML('afterbegin', '<i aria-hidden="true"></i>');
    const cx = el.previousElementSibling;
    if (cx && cx.matches('input.ix-sr')) { // checkbox nativo: o input manda, o desenho só acompanha
      el.setAttribute('aria-hidden', 'true');
      cx.addEventListener('change', () => reinicia(el, 'ix-amassa'));
      el.addEventListener('animationend', () => el.classList.remove('ix-amassa'));
      return;
    }
    if (!el.hasAttribute('role')) el.setAttribute('role', 'switch');
    if (!el.hasAttribute('aria-checked')) el.setAttribute('aria-checked', 'false');
    if (el.tagName === 'BUTTON' && !el.hasAttribute('type')) el.type = 'button';
    el.addEventListener('click', () => {
      if (el.disabled) return;
      const ligado = el.getAttribute('aria-checked') !== 'true';
      if (!el.hasAttribute('data-ix-controlado')) el.setAttribute('aria-checked', String(ligado));
      reinicia(el, 'ix-amassa');
      emite(el, 'ix:toggle', { ligado });
    });
    el.addEventListener('animationend', () => el.classList.remove('ix-amassa'));
  }

  function amassaBotao(el) {
    el.addEventListener('click', () => { if (!el.disabled) reinicia(el, 'ix-amassa-bt'); });
    el.addEventListener('animationend', (e) => { if (e.animationName === 'ix-amassa-bt') el.classList.remove('ix-amassa-bt'); });
  }

  /* ---------- 02 · hold to confirm ---------- */
  let dica;
  function mostraDica(el, texto) {
    if (!dica) { dica = document.createElement('div'); dica.className = 'ix-dica'; dica.setAttribute('aria-hidden', 'true'); document.body.append(dica); }
    const r = el.getBoundingClientRect();
    dica.textContent = texto;
    dica.style.left = r.left + r.width / 2 + 'px';
    dica.style.top = Math.max(4, r.top - 30) + 'px';
    dica.classList.add('visivel');
    clearTimeout(dica._t); dica._t = setTimeout(() => dica.classList.remove('visivel'), 1400);
  }
  function segurar(el) {
    const dur = parseInt(el.dataset.ixSegurar, 10) || 1500;
    el.style.setProperty('--ix-dur', dur + 'ms');
    if (!el.hasAttribute('aria-description')) el.setAttribute('aria-description', 'segure para confirmar');
    let timer = null, liberado = false, inicio = 0;
    const comeca = () => {
      if (el.disabled || timer) return;
      inicio = Date.now();
      el.classList.remove('ix-confirmado');
      el.classList.add('ix-segurando');
      timer = setTimeout(() => {
        timer = null;
        el.classList.remove('ix-segurando'); el.classList.add('ix-confirmado');
        if (navigator.vibrate) navigator.vibrate(30);
        emite(el, 'ix:confirmar');
        if (el.form && el.type === 'submit') { liberado = true; el.form.requestSubmit(el); liberado = false; }
        setTimeout(() => el.classList.remove('ix-confirmado'), 900);
      }, dur);
    };
    const para = () => {
      if (!timer) return;
      clearTimeout(timer); timer = null;
      el.classList.remove('ix-segurando');
      if (Date.now() - inicio < 350) mostraDica(el, 'SEGURE PARA CONFIRMAR');
    };
    el.addEventListener('pointerdown', (e) => { if (e.button === 0) { el.setPointerCapture?.(e.pointerId); comeca(); } });
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach((t) => el.addEventListener(t, para));
    el.addEventListener('keydown', (e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); comeca(); } });
    el.addEventListener('keyup', (e) => { if (e.key === ' ' || e.key === 'Enter') para(); });
    el.addEventListener('blur', para);
    el.addEventListener('contextmenu', (e) => e.preventDefault());
    // o clique comum nunca dispara a ação: só o ix:confirmar (ou o submit liberado)
    el.addEventListener('click', (e) => { if (!liberado) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);
  }

  /* ---------- 03 · magnetic button ---------- */
  const imas = new Set();
  let imaRaf = 0, px = -1e4, py = -1e4;
  function ima(el) { imas.add(el); }
  function atualizaImas() {
    imaRaf = 0;
    const ligado = mouse.matches && !reduz.matches;
    for (const el of imas) {
      if (!el.isConnected) { imas.delete(el); continue; }
      if (!ligado || el.disabled) { el.style.translate = ''; continue; }
      const r = el.getBoundingClientRect(), folga = 36;
      const dentro = px > r.left - folga && px < r.right + folga && py > r.top - folga && py < r.bottom + folga;
      if (!dentro) { el.style.translate = ''; el.classList.remove('ix-preso'); continue; }
      const forca = parseFloat(el.dataset.ixIma) || 0.3, max = 10;
      const dx = Math.max(-max, Math.min(max, (px - (r.left + r.width / 2)) * forca));
      const dy = Math.max(-max, Math.min(max, (py - (r.top + r.height / 2)) * forca));
      el.classList.add('ix-preso');
      el.style.translate = `${dx.toFixed(1)}px ${dy.toFixed(1)}px`;
    }
  }
  document.addEventListener('pointermove', (e) => {
    if (e.pointerType !== 'mouse' || !imas.size) return;
    px = e.clientX; py = e.clientY;
    if (!imaRaf) imaRaf = requestAnimationFrame(atualizaImas);
  }, { passive: true });
  document.addEventListener('pointerleave', () => { px = py = -1e4; atualizaImas(); });

  /* ---------- 04 · tap pill glide ---------- */
  const ATIVO = '.ativo, [aria-selected="true"], [aria-current]:not([aria-current="false"]), [aria-pressed="true"]';
  function pilulas(box) {
    const marca = document.createElement('span');
    marca.className = 'ix-pilula-marca sem-anim';
    marca.setAttribute('aria-hidden', 'true');
    box.prepend(marca);
    let ultimo = null;
    const itens = () => [...box.children].filter((c) => c !== marca);
    const posiciona = (anima) => {
      const alvo = itens().find((c) => c.matches(ATIVO));
      if (!alvo) { marca.style.opacity = '0'; return; }
      const geo = { x: alvo.offsetLeft, y: alvo.offsetTop, w: alvo.offsetWidth, h: alvo.offsetHeight };
      marca.style.opacity = '1';
      const vai = (g) => { marca.style.translate = `${g.x}px ${g.y}px`; marca.style.width = g.w + 'px'; marca.style.height = g.h + 'px'; };
      if (!anima || reduz.matches || !ultimo || ultimo.y !== geo.y) { marca.classList.add('sem-anim'); vai(geo); void marca.offsetWidth; marca.classList.remove('sem-anim'); }
      else if (ultimo.x !== geo.x) {
        // estica cobrindo as duas abas, depois encolhe na nova (o "glide")
        const x = Math.min(ultimo.x, geo.x), fim = Math.max(ultimo.x + ultimo.w, geo.x + geo.w);
        vai({ x, y: geo.y, w: fim - x, h: geo.h });
        clearTimeout(marca._t); marca._t = setTimeout(() => vai(geo), 150);
      } else vai(geo);
      ultimo = geo;
    };
    box.addEventListener('click', (e) => {
      const item = itens().find((c) => c.contains(e.target));
      if (!item || !box.hasAttribute('data-ix-auto')) return;
      itens().forEach((c) => { c.classList.toggle('ativo', c === item); if (c.hasAttribute('aria-selected')) c.setAttribute('aria-selected', String(c === item)); });
      emite(box, 'ix:pilula', { item, indice: itens().indexOf(item) });
    });
    new MutationObserver((ms) => { if (ms.some((m) => m.target !== marca)) posiciona(true); }).observe(box, { subtree: true, attributes: true, attributeFilter: ['class', 'aria-selected', 'aria-current', 'aria-pressed'] });
    new ResizeObserver(() => posiciona(false)).observe(box);
    posiciona(false);
  }

  /* ---------- 05 · skeleton handoff ---------- */
  IX.entregar = function (box, conteudo) {
    if (typeof box === 'string') box = document.querySelector(box);
    const troca = () => {
      if (typeof conteudo === 'string') box.innerHTML = conteudo;
      else if (conteudo instanceof Node) box.replaceChildren(conteudo);
      else if (typeof conteudo === 'function') conteudo(box);
    };
    if (reduz.matches) { troca(); return Promise.resolve(); }
    return new Promise((ok) => {
      const antes = box.offsetHeight;
      box.querySelectorAll('.ix-esqueleto').forEach((s) => s.classList.add('ix-saindo'));
      setTimeout(() => {
        box.style.height = antes + 'px';
        box.classList.add('ix-entregando');
        troca();
        [...box.children].forEach((c, i) => { c.style.setProperty('--ix-i', i); c.classList.add('ix-chegou'); });
        box.style.height = 'auto';
        const depois = box.offsetHeight;
        box.style.height = antes + 'px'; void box.offsetHeight;
        box.style.height = depois + 'px';
        setTimeout(() => {
          box.classList.remove('ix-entregando'); box.style.height = '';
          box.querySelectorAll('.ix-chegou').forEach((c) => c.classList.remove('ix-chegou'));
          ok();
        }, 600);
      }, 160);
    });
  };

  /* ---------- 06 · button to progress ---------- */
  IX.progresso = function (btn, opcoes = {}) {
    const original = btn.innerHTML, caixaOriginal = btn.style.boxSizing;
    // offsetWidth é a largura de borda; com border-box o botão não cresce (botões com all:unset são content-box)
    btn.style.minWidth = btn.offsetWidth + 'px';
    btn.style.boxSizing = 'border-box';
    btn.classList.add('ix-prog');
    btn.setAttribute('aria-busy', 'true');
    const rotulo = opcoes.rotulo || 'Aguarde';
    const escreve = (t) => { btn.textContent = t; };
    const api = {
      definir(p, texto) {
        if (p == null) { btn.dataset.ixEstado = 'indeterminado'; escreve(texto || rotulo + '…'); return api; }
        p = Math.max(0, Math.min(1, p));
        btn.dataset.ixEstado = 'andando';
        btn.style.setProperty('--ix-p', p);
        escreve(texto || `${rotulo}… ${Math.round(p * 100)}%`);
        return api;
      },
      ok(texto = '✓ Pronto', ms = 1800) { btn.dataset.ixEstado = 'ok'; escreve(texto); btn.removeAttribute('aria-busy'); setTimeout(api.reset, ms); return api; },
      erro(texto = '✗ Falhou', ms = 2600) { btn.dataset.ixEstado = 'erro'; escreve(texto); btn.removeAttribute('aria-busy'); setTimeout(api.reset, ms); return api; },
      reset() {
        btn.classList.remove('ix-prog'); delete btn.dataset.ixEstado; btn.style.removeProperty('--ix-p');
        btn.style.minWidth = ''; btn.style.boxSizing = caixaOriginal; btn.removeAttribute('aria-busy'); btn.innerHTML = original; return api;
      },
    };
    return api.definir(opcoes.inicio ?? null);
  };

  /* ---------- 07 · origin-aware menu ---------- */
  IX.abrirMenu = function (menu, origem) {
    if (typeof menu === 'string') menu = document.getElementById(menu);
    menu.classList.add('ix-menu');
    menu.classList.remove('ix-fechando');
    if (menu.tagName === 'DIALOG') { if (!menu.open) menu.showModal(); } else menu.hidden = false;
    menu._origem = origem;
    if (origem) {
      const o = origem.getBoundingClientRect(), m = menu.getBoundingClientRect();
      menu.style.transformOrigin = `${o.left + o.width / 2 - m.left}px ${o.top + o.height / 2 - m.top}px`;
      origem.setAttribute('aria-expanded', 'true');
    }
    reinicia(menu, 'ix-abrindo');
    emite(menu, 'ix:menu', { aberto: true });
  };
  IX.fecharMenu = function (menu) {
    if (typeof menu === 'string') menu = document.getElementById(menu);
    if (menu.hidden || (menu.tagName === 'DIALOG' && !menu.open)) return;
    menu._origem?.setAttribute('aria-expanded', 'false');
    const fim = () => { menu.classList.remove('ix-fechando'); if (menu.tagName === 'DIALOG') menu.close(); else menu.hidden = true; };
    if (reduz.matches) return fim();
    menu.classList.remove('ix-abrindo');
    reinicia(menu, 'ix-fechando');
    menu.addEventListener('animationend', fim, { once: true });
    emite(menu, 'ix:menu', { aberto: false });
  };
  function gatilhoMenu(btn) {
    btn.setAttribute('aria-haspopup', 'true');
    btn.setAttribute('aria-expanded', 'false');
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const menu = document.getElementById(btn.dataset.ixMenu);
      if (!menu) return;
      const aberto = menu.tagName === 'DIALOG' ? menu.open : !menu.hidden;
      aberto ? IX.fecharMenu(menu) : IX.abrirMenu(menu, btn);
    });
  }
  document.addEventListener('click', (e) => {
    document.querySelectorAll('.ix-menu:not([hidden]):not(dialog)').forEach((m) => { if (!m.contains(e.target)) IX.fecharMenu(m); });
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    document.querySelectorAll('.ix-menu:not([hidden]):not(dialog)').forEach((m) => { IX.fecharMenu(m); m._origem?.focus(); });
  });

  /* ---------- 08 · search expand ---------- */
  function busca(box) {
    const btn = box.querySelector('button'), inp = box.querySelector('input');
    if (!btn || !inp) return;
    btn.type = 'button';
    if (!btn.hasAttribute('aria-label')) btn.setAttribute('aria-label', 'Buscar');
    const abre = () => { box.classList.add('aberta'); btn.setAttribute('aria-expanded', 'true'); inp.focus(); };
    const fecha = () => { box.classList.remove('aberta'); btn.setAttribute('aria-expanded', 'false'); };
    btn.addEventListener('click', () => (box.classList.contains('aberta') && !inp.value ? fecha() : abre()));
    inp.addEventListener('blur', () => setTimeout(() => { if (!inp.value && !box.contains(document.activeElement)) fecha(); }, 120));
    inp.addEventListener('keydown', (e) => { if (e.key === 'Escape') { inp.value = ''; inp.dispatchEvent(new Event('input', { bubbles: true })); fecha(); btn.focus(); } });
    if (inp.value) box.classList.add('aberta');
    document.addEventListener('keydown', (e) => {
      if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName) && !document.activeElement?.isContentEditable) { e.preventDefault(); abre(); }
    });
  }
  IX.abrirBusca = (box) => box.querySelector('button')?.click();

  /* ---------- 09 · velocity tilt ---------- */
  const fontes = new Map(); // elemento de rolagem (ou window) -> {pos, vel, alvos:Set}
  let incRaf = 0;
  function fonteDe(el) {
    const cont = el.closest('[data-ix-rolagem]');
    const chave = cont || window;
    if (!fontes.has(chave)) {
      const horiz = !!cont && cont.scrollWidth > cont.clientWidth;
      const ler = () => (cont ? (horiz ? cont.scrollLeft : cont.scrollTop) : scrollY);
      const f = { pos: ler(), t: performance.now(), vel: 0, horiz, alvos: new Set() };
      fontes.set(chave, f);
      (cont || window).addEventListener('scroll', () => {
        const pos = ler(), agora = performance.now();
        const v = (pos - f.pos) / Math.max(8, Math.min(100, agora - f.t)); // px/ms
        f.vel = f.vel * 0.5 + v * 0.5; f.pos = pos; f.t = agora;
        if (!incRaf) incRaf = requestAnimationFrame(passoInclina);
      }, { passive: true });
    }
    return fontes.get(chave);
  }
  function inclina(el) { fonteDe(el).alvos.add(el); }
  function passoInclina() {
    incRaf = 0;
    let mexendo = false;
    for (const f of fontes.values()) {
      f.vel *= 0.9; // amortece até parar
      if (Math.abs(f.vel) > 0.002) mexendo = true; else f.vel = 0;
      const graus = reduz.matches ? 0 : Math.max(-7, Math.min(7, f.vel * 3.2));
      for (const el of f.alvos) {
        if (!el.isConnected) { f.alvos.delete(el); continue; }
        el.style.setProperty(f.horiz ? '--ix-ry' : '--ix-rx', (f.horiz ? -graus : graus).toFixed(2) + 'deg');
      }
    }
    if (mexendo) incRaf = requestAnimationFrame(passoInclina);
  }

  /* ---------- 10 · liquid heart ---------- */
  const CORACAO = 'M12 21.2s-7.6-4.6-10.1-9.4C.2 8.3 2.1 3.8 6.1 3.8c2.3 0 3.7 1.2 5.9 3.6 2.2-2.4 3.6-3.6 5.9-3.6 4 0 5.9 4.5 4.2 8C19.6 16.6 12 21.2 12 21.2z';
  function coracao(el) {
    const id = 'ixc' + (++seq);
    if (el.tagName === 'BUTTON' && !el.hasAttribute('type')) el.type = 'button';
    if (!el.hasAttribute('aria-pressed')) el.setAttribute('aria-pressed', 'false');
    if (!el.hasAttribute('aria-label')) el.setAttribute('aria-label', el.dataset.ixTipo === 'adquirido' ? 'Já tenho' : 'Favorito');
    el.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">
      <defs>
        <clipPath id="${id}c"><path d="${CORACAO}"/></clipPath>
        <linearGradient id="${id}g" x1="0" y1="0" x2="0.35" y2="1">
          <stop offset="0" stop-color="var(--g2)"/><stop offset=".55" stop-color="var(--g1)"/><stop offset="1" stop-color="var(--g3)"/>
        </linearGradient>
      </defs>
      <g clip-path="url(#${id}c)"><g class="ix-c-nivel"><path class="ix-c-onda" fill="url(#${id}g)"
        d="M0 2 Q6 -0.8 12 2 T24 2 T36 2 T48 2 V30 H0 Z"/></g></g>
      <path class="ix-c-contorno" d="${CORACAO}"/></svg>`;
    el.addEventListener('click', () => {
      const marcado = el.getAttribute('aria-pressed') !== 'true';
      if (!el.hasAttribute('data-ix-controlado')) el.setAttribute('aria-pressed', String(marcado));
      if (!reduz.matches) {
        el.classList.add('ix-mexendo'); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove('ix-mexendo'), 1000);
        if (marcado) reinicia(el, 'ix-pulo');
      }
      emite(el, 'ix:coracao', { marcado });
    });
    el.addEventListener('animationend', (e) => { if (e.animationName === 'ix-pulo') el.classList.remove('ix-pulo'); });
  }

  /* ---------- ligação automática ---------- */
  const REGRAS = [
    ['.ix-toggle', toggle], ['[data-ix-amassa]', amassaBotao], ['[data-ix-segurar]', segurar], ['[data-ix-ima]', ima], ['.ix-pilulas', pilulas],
    ['[data-ix-menu]', gatilhoMenu], ['.ix-busca', busca], ['[data-ix-inclina]', inclina], ['.ix-coracao', coracao],
  ];
  const feitos = new WeakMap();
  IX.iniciar = function (raiz = document) {
    for (const [sel, fn] of REGRAS) {
      const lista = [...raiz.querySelectorAll(sel)];
      if (raiz.matches?.(sel)) lista.push(raiz);
      for (const el of lista) {
        const ja = feitos.get(el) || new Set();
        if (ja.has(sel)) continue;
        ja.add(sel); feitos.set(el, ja);
        try { fn(el); } catch (err) { console.warn('[IX]', sel, err); }
      }
    }
  };
  let pend = 0;
  const obs = new MutationObserver(() => { if (!pend) pend = requestAnimationFrame(() => { pend = 0; IX.iniciar(); }); });
  const liga = () => { IX.iniciar(); obs.observe(document.body, { childList: true, subtree: true }); };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', liga) : liga();
  window.IX = IX;
})();
