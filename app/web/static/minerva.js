// minerva // interface: caixa 3D (proporção, mídia sob demanda, giro do disco), entrada dos cards e transição entre páginas.
(() => {
  const calmo = matchMedia("(prefers-reduced-motion: reduce)");
  const comMouse = matchMedia("(hover: hover)");

  // ---- capa: proporção real quando carrega, e só aparece (fade) depois de pronta
  const pronta = i => {
    const c = i.closest(".caixa3d");
    if (c && i.naturalWidth) c.style.setProperty("--ar", Math.min(1.5, Math.max(.55, i.naturalWidth / i.naturalHeight)).toFixed(3));
    i.classList.add("pronta");
  };
  const preparar = r => r.querySelectorAll && r.querySelectorAll("img.frente").forEach(i => {
    if (i.complete) pronta(i);
    i.addEventListener("error", () => i.classList.add("pronta"), { once: true });
  });
  document.addEventListener("load", e => e.target.classList && e.target.classList.contains("frente") && pronta(e.target), true);

  // ---- mídia (lombada/disco/cartucho) só no primeiro hover/toque
  const pedirMidia = c => {
    if (c.dataset.midia) return;
    c.dataset.midia = "1";
    c.querySelectorAll("img[data-src]").forEach(i => {
      i.onload = () => i.classList.add("ok"); i.onerror = () => i.remove(); i.src = i.dataset.src; });
  };

  // ---- giro do disco: acelera ao abrir, freia ao fechar e para no ângulo em que estava (sem voltar ao zero)
  const giros = new WeakMap();
  const girar = (c, ligar) => {
    const g = c.querySelector(".disco .giro");
    if (!g || calmo.matches) return;
    let s = giros.get(g);
    if (!s) {
      if (!ligar) return;
      s = { a: g.animate([{ transform: "rotate(0turn)" }, { transform: "rotate(1turn)" }], { duration: 2600, iterations: Infinity }), raf: 0, on: false };
      s.a.playbackRate = 0; giros.set(g, s);
    }
    if (s.on === ligar) return;
    s.on = ligar;
    if (ligar && s.a.playState === "paused") s.a.play();
    cancelAnimationFrame(s.raf);
    const t0 = performance.now(), r0 = s.a.playbackRate, alvo = ligar ? 1 : 0, dur = ligar ? 1100 : 1400;
    const passo = t => {
      const k = Math.min(1, (t - t0) / dur), e = ligar ? k * k * (3 - 2 * k) : 1 - (1 - k) * (1 - k);
      s.a.playbackRate = r0 + (alvo - r0) * e;
      if (k < 1) s.raf = requestAnimationFrame(passo); else if (!ligar) s.a.pause();
    };
    s.raf = requestAnimationFrame(passo);
  };
  const aberta = c => c.classList.contains("aberta") || (comMouse.matches && (c.closest(".card") || c).matches(":hover"));
  const conferir = c => girar(c, aberta(c));

  let pendente = new Set(), agendado = 0;
  const depois = c => { pendente.add(c); if (!agendado) agendado = requestAnimationFrame(() => { agendado = 0; pendente.forEach(conferir); pendente = new Set(); }); };
  const caixaDe = alvo => {
    const a = alvo && alvo.closest && alvo.closest(".card, .caixa3d");
    return a && (a.classList.contains("caixa3d") ? a : a.querySelector(".caixa3d"));
  };
  document.addEventListener("pointerover", e => { const c = caixaDe(e.target); if (c) { pedirMidia(c); depois(c); } });
  document.addEventListener("pointerout", e => { const c = caixaDe(e.target); if (c) depois(c); });
  // capa grande da página do jogo: o Alpine liga/desliga .aberta no toque/clique
  new MutationObserver(ms => ms.forEach(m => m.target.classList && m.target.classList.contains("caixa3d") && (pedirMidia(m.target), depois(m.target))))
    .observe(document.documentElement, { subtree: true, attributes: true, attributeFilter: ["class"] });

  // ---- cards entram em cascata curta (carga da página, busca, "carregando mais")
  const entrar = r => {
    if (calmo.matches || !r.querySelectorAll) return;
    let i = 0;
    r.querySelectorAll(".grade > .card, .faixa > .card").forEach(c => {
      if (c.dataset.entrou) return;
      c.dataset.entrou = "1";
      if (c.getBoundingClientRect().top > innerHeight + 200) return;   // fora da tela: sem animação
      c.style.setProperty("--i", i++); c.classList.add("entra");
      c.addEventListener("animationend", () => c.classList.remove("entra"), { once: true });
    });
  };

  document.addEventListener("DOMContentLoaded", () => { preparar(document); entrar(document); });
  document.addEventListener("htmx:afterSwap", e => { preparar(e.target); entrar(e.target.parentNode || e.target); });

  // ---- card → página do jogo: a caixa do card vira a capa grande (View Transitions entre documentos)
  const nomear = c => { document.querySelectorAll(".caixa3d[style*='view-transition-name']").forEach(x => x.style.viewTransitionName = ""); if (c) c.style.viewTransitionName = "capa"; };
  document.addEventListener("click", e => {
    const a = e.target.closest && e.target.closest("a.card[href^='/jogo/']");
    if (a && !e.defaultPrevented && !e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) nomear(a.querySelector(".caixa3d"));
  }, true);
  // voltando do jogo para a lista (sem bfcache; com bfcache o card clicado ainda tem o nome): o card daquele jogo recebe a capa
  addEventListener("pagereveal", e => {
    if (!e.viewTransition) return;
    const de = window.navigation && navigation.activation && navigation.activation.from && navigation.activation.from.url;
    const m = de && new URL(de).pathname.match(/^\/jogo\/(\d+)/);
    if (!m || document.querySelector(".jogo .caixa3d.grande")) return;
    const card = [...document.querySelectorAll(`a.card[href="/jogo/${m[1]}"] .caixa3d`)].find(c => {
      const r = c.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; });
    if (!card) return;
    nomear(card);
    e.viewTransition.finished.finally(() => { card.style.viewTransitionName = ""; });
  });
})();
