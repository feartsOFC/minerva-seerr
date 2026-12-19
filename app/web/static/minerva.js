// minerva // interface: caixa 3D (proporção, mídia sob demanda, giro do disco), entrada dos cards e transição entre páginas.
(() => {
  const calmo = matchMedia("(prefers-reduced-motion: reduce)");
  const comMouse = matchMedia("(any-hover: hover)");   // iPad com mouse/trackpad também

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

  // ---- giro do disco: acelera ao abrir, freia ao fechar e para no ângulo em que estava (sem voltar ao zero).
  // Duas camadas, tudo na GPU e sem JS por quadro: .giro faz a rampa (aceleração constante, uma animação só) e
  // .eixo, dentro dela, gira em velocidade constante depois da rampa. Ao trocar de sentido, o ângulo e a velocidade
  // do instante entram na rampa seguinte, então não há salto.
  const VOLTA = 2600, V = 1 / VOLTA;                      // velocidade de cruzeiro (voltas/ms)
  const giros = new WeakMap();
  const angulo = el => { const m = getComputedStyle(el).transform; if (!m || m === "none") return 0;
    const [a, b] = m.slice(m.indexOf("(") + 1).split(",").map(parseFloat); return Math.atan2(b, a) / (2 * Math.PI); };
  const girar = (c, ligar) => {
    const g = c.querySelector(".disco .giro");
    if (!g || calmo.matches) return;
    let s = giros.get(g);
    if (!s) {
      if (!ligar) return;
      let e = g.querySelector(".eixo");
      if (!e) { e = document.createElement("div"); e.className = "eixo"; e.append(...[...g.childNodes]); g.append(e); }
      s = { e, on: false, rampa: null, roda: null, t0: 0, T: 0, v0: 0, v1: 0 }; giros.set(g, s);
    }
    if (s.on === ligar) return;
    s.on = ligar;
    const agora = document.timeline.currentTime;
    // velocidade agora: na rampa, interpola; depois dela, cruzeiro (ligado) ou parado
    const k = s.T ? Math.min(1, (agora - s.t0) / s.T) : 1, v = s.v0 + (s.v1 - s.v0) * k;
    const a0 = angulo(g) + angulo(s.e);
    if (s.rampa) s.rampa.cancel(); if (s.roda) s.roda.cancel();
    const v1 = ligar ? V : 0, T = Math.max(160, (ligar ? 950 : 1300) * Math.abs(v1 - v) / V), d = (v + v1) * T / 2;
    // curva com a inclinação certa nas pontas: x(t) = t; y'(0) = v·T/d, y'(1) = v1·T/d
    const s0 = d ? v * T / d : 0, s1 = d ? v1 * T / d : 0;
    s.rampa = g.animate([{ transform: `rotate(${a0}turn)` }, { transform: `rotate(${a0 + d}turn)` }],
      { duration: T, easing: `cubic-bezier(.3333,${(s0 / 3).toFixed(4)},.6667,${(1 - s1 / 3).toFixed(4)})`, fill: "forwards" });
    s.roda = ligar ? s.e.animate([{ transform: "rotate(0turn)" }, { transform: "rotate(1turn)" }], { duration: VOLTA, iterations: Infinity, delay: T }) : null;
    Object.assign(s, { t0: agora, T, v0: v, v1 });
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

  // ---- listas que se atualizam a cada 5 s (#status no jogo, #lista nas solicitações): em vez de trocar tudo (o que
  // fechava o "MAGNET ENVIADO", recriava as miniaturas, reiniciava o pulso do "●" e fazia a barra pular), troca só o
  // pedido que mudou, mantendo <details> aberto e imagens, e a barra anda do valor antigo até o novo
  const itens = r => { const c = r.children.length === 1 && r.firstElementChild.children.length && r.firstElementChild.matches("div:not([class*=meu])") ? r.firstElementChild : r;
    return { c, l: [...c.children] }; };
  const pulsoNoRelogio = () => { if (!calmo.matches) document.getAnimations().forEach(a => { if (a.animationName === "pulsa" || a.animationName === "pisca") a.startTime = 0; }); };
  // o kit de interações (segurar para confirmar) põe atributos/classes no botão: na comparação, valem só os do servidor
  const semKit = x => { const k = x.cloneNode(true);
    k.querySelectorAll("[data-ix-segurar]").forEach(b => { b.style.removeProperty("--ix-dur"); if (!b.getAttribute("style")) b.removeAttribute("style");
      b.removeAttribute("aria-description"); b.classList.remove("ix-segurando", "ix-confirmado"); });
    return k; };
  const mesclar = (alvo, html) => {
    if (alvo.querySelector(".ix-segurando")) return;   // alguém está segurando Cancelar/Apagar: troca na próxima rodada
    const t = document.createElement("template"); t.innerHTML = html;
    const v = itens(alvo), n = itens(t.content);
    const mesmos = v.l.length === n.l.length && v.l.every((x, i) => x.tagName === n.l[i].tagName && x.className === n.l[i].className)
      && (v.c === alvo) === (n.c === t.content);
    if (!mesmos) { alvo.innerHTML = html; if (window.htmx) htmx.process(alvo); return pulsoNoRelogio(); }
    v.l.forEach((velho, i) => {
      const novo = n.l[i];
      if (velho.isEqualNode(novo) || semKit(velho).isEqualNode(novo)) return;
      const ab = [...velho.querySelectorAll("details")].map(d => d.open);
      novo.querySelectorAll("details").forEach((d, k) => { if (ab[k]) d.open = true; });
      const imgs = [...velho.querySelectorAll("img")];
      novo.querySelectorAll("img").forEach(im => { const o = imgs.find(x => x.getAttribute("src") === im.getAttribute("src")); if (o) im.replaceWith(o); });
      const larg = [...velho.querySelectorAll(".barrinha i")].map(b => b.style.width);
      velho.replaceWith(novo); if (window.htmx) htmx.process(novo);
      novo.querySelectorAll(".barrinha i").forEach((b, k) => {
        if (calmo.matches || larg[k] === undefined || larg[k] === b.style.width) return;
        const fim = b.style.width; b.style.width = larg[k]; void b.offsetWidth; b.style.width = fim; });
    });
    pulsoNoRelogio();
  };
  document.addEventListener("htmx:beforeSwap", e => {
    const alvo = e.detail.target;
    // conteúdo que chega por fetch com esqueleto no lugar (cartão do R36S): entrega pelo kit (IX.entregar), sem salto
    if (window.IX && alvo && alvo.querySelector && alvo.querySelector(":scope > .ix-esqueleto") && e.detail.xhr && e.detail.xhr.status === 200) {
      e.detail.shouldSwap = false;
      alvo.removeAttribute("aria-busy");
      IX.entregar(alvo, b => { b.innerHTML = e.detail.serverResponse; if (window.htmx) htmx.process(b); });
      return;
    }
    if (!alvo || !alvo.matches || !alvo.matches("#status, #lista") || !e.detail.xhr || e.detail.xhr.status !== 200) return;
    e.detail.shouldSwap = false;
    mesclar(alvo, e.detail.serverResponse);
  });
  document.addEventListener("DOMContentLoaded", pulsoNoRelogio);

  // ---- botão → progresso (kit IX): ações que demoram (pedir, validar chaves) mostram o andamento no próprio botão
  // ([data-progresso] = rótulo) e terminam pelo resultado real: erro = resposta com .erro-msg / .ruim ou HTTP com falha
  const progressos = new WeakMap();
  document.addEventListener("htmx:beforeRequest", e => {
    const elt = e.detail.elt;
    if (!window.IX || !elt || !elt.matches || !elt.matches("form")) return;
    const sub = e.detail.requestConfig && e.detail.requestConfig.triggeringEvent && e.detail.requestConfig.triggeringEvent.submitter;
    const b = sub && sub.matches("[data-progresso]") ? sub : elt.querySelector("button[data-progresso]:not([type=button])");
    if (!b || progressos.has(elt)) return;
    progressos.set(elt, IX.progresso(b, { rotulo: b.dataset.progresso }));
  });
  document.addEventListener("htmx:afterRequest", e => {
    const elt = e.detail.elt, p = elt && progressos.get(elt);
    if (!p) return;
    progressos.delete(elt);
    const txt = (e.detail.xhr && e.detail.xhr.responseText) || "";
    if (!e.detail.successful || /class="(erro-msg|ruim)"/.test(txt)) p.erro();
    else p.ok(elt.querySelector("[data-progresso-ok]") ? elt.querySelector("[data-progresso-ok]").dataset.progressoOk : "✓ Pronto");
  });

  // ---- card → página do jogo: a caixa do card vira a capa grande (View Transitions entre documentos)
  const nomear = c => { document.querySelectorAll(".caixa3d[style*='view-transition-name']").forEach(x => x.style.viewTransitionName = ""); if (c) c.style.viewTransitionName = "capa"; };
  document.addEventListener("click", e => {
    const a = e.target.closest && e.target.closest("a.card[href^='/jogo/']");
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    const c = a.querySelector(".caixa3d"); nomear(c);
    if (c && document.startViewTransition) c.classList.add("fechando");   // fecha rápido enquanto a página do jogo carrega
  }, true);
  // na hora da foto da página que sai, a caixa que vai voar é fechada sem transição e sem mídia: aberta (virada a 70°
  // com o disco fora) ela se misturava com a capa grande fechada e aparecia um disco "fantasma" no meio do voo
  addEventListener("pageswap", e => {
    if (!e.viewTransition) return;
    document.querySelectorAll(".caixa3d").forEach(c => { if (getComputedStyle(c).viewTransitionName === "capa") c.classList.add("voando"); });
  });
  addEventListener("pageshow", () => document.querySelectorAll(".caixa3d.voando, .caixa3d.fechando").forEach(c => c.classList.remove("voando", "fechando")));
  // voltando do jogo para a lista (sem bfcache; com bfcache o card clicado ainda tem o nome): o card daquele jogo recebe a capa
  addEventListener("pagereveal", e => {
    if (!e.viewTransition) return;
    const de = window.navigation && navigation.activation && navigation.activation.from && navigation.activation.from.url;
    const m = de && new URL(de).pathname.match(/^\/jogo\/(\d+)/);
    if (!m || document.querySelector(".jogo .caixa3d.grande")) return;
    const card = [...document.querySelectorAll(`a.card[href="/jogo/${m[1]}"] .caixa3d`)].find(c => {
      const r = c.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; });
    if (!card) return;
    // só voa para o card se a capa dele já está carregada (senão a capa grande pousaria numa caixa vazia)
    const img = card.querySelector("img.frente");
    if (!img || !img.complete || !img.naturalWidth) return;
    img.style.transition = "none"; pronta(img);
    nomear(card);
    e.viewTransition.finished.finally(() => { card.style.viewTransitionName = ""; });
  });
})();

// Coração do jogo (v0.13.0, kit do homelab): favorito (vermelho) e "já tenho" (verde) gravados por usuário.
// O kit já trocou o aria-pressed; se o servidor recusar, volta como estava.
document.addEventListener("ix:coracao", (e) => {
  const b = e.target.closest(".ix-coracao[data-marca]");
  if (!b) return;
  const ligado = e.detail.marcado;
  const corpo = new URLSearchParams({ tipo: b.dataset.marca, ligado: String(ligado) });
  fetch(b.dataset.url, { method: "POST", body: corpo, credentials: "same-origin" })
    .then((r) => { if (!r.ok) throw new Error(r.status); })
    .catch(() => { b.setAttribute("aria-pressed", String(!ligado)); b.title = "Não salvou — tente de novo"; });
});
