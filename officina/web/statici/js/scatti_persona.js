import { chiedi, comeSiScorre, movimentoAcceso, siStaScrivendo } from "./comune.js";

const tasto = document.getElementById("mostra-scatti-persona");

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const lenta = () => !movimentoAcceso();
const TIPI = { foto: "Foto", live: "Live", video: "Video" };
const A_PASSI = 240;
const CHIAVE_RIAPRI = "officina.scatti-persona";
const RIAPRI_ENTRO = 30 * 60 * 1000;

const I = {
    x: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    cerca: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>',
    piu: '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
    giu: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" class="ms-freccia" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>',
    su: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
    play: '<svg width="9" height="9" viewBox="0 0 24 24" style="fill:var(--su-foto)" aria-hidden="true"><path d="M7 5l13 7-13 7z"/></svg>',
    live: '<svg width="9" height="9" viewBox="0 0 24 24" fill="none" style="stroke:var(--su-foto)" stroke-width="3" aria-hidden="true"><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="9" stroke-dasharray="2 3"/></svg>',
    vuoto: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5M8.5 11h5"/></svg>',
};

const migliaia = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const durata = (ms) => { const s = Math.round(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const piano = (t) => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const conta = (n, uno, tanti) => `${migliaia(n)} ${n === 1 ? uno : tanti}`;
const dove = (s) => s.fuori ? "fuori archivio" : s.da_parte ? "messo da parte" : "";

const S = {
    persona: tasto ? tasto.dataset.persona : "", nome: "",
    scatti: [], perId: new Map(), tipo: "tutti", cerca: "", ordine: "nuove",
    chiuse: new Set(), aperto: false, lista: [], gruppi: [], mostrati: new Map(), fuoco: -1,
};
let scatola, velo, corpo, anteprima, tAnteprima, osservaFondo, osservaMini;

function visibili() {
    const c = piano(S.cerca.trim());
    const l = S.scatti.filter((s) => (S.tipo === "tutti" || s.genere === S.tipo) &&
        (!c || piano([s.data, s.anno, s.ora, TIPI[s.genere], dove(s)].join(" ")).includes(c)));
    if (S.ordine === "vecchie") l.reverse();
    return l;
}

function indirizzoDi(s) {
    const p = new URLSearchParams({ persona: S.persona });
    if (s.fuori) p.set("fuori", "1");
    if (s.da_parte) p.set("stella", "1");
    p.set("da_persona", S.persona);
    return `/scatto/${s.id}?${p.toString()}`;
}

async function apri(ricordo) {
    if (S.aperto) return;
    S.aperto = true;
    Object.assign(S, { fuoco: -1, cerca: "", tipo: "tutti", ordine: "nuove" });
    S.chiuse.clear();
    if (ricordo) {
        Object.assign(S, { tipo: ricordo.tipo || "tutti", cerca: ricordo.cerca || "", ordine: ricordo.ordine || "nuove" });
        (ricordo.chiuse || []).forEach((k) => S.chiuse.add(k));
    }
    velo = document.createElement("div"); velo.className = "ms-velo";
    scatola = document.createElement("div");
    scatola.className = "ms-scatola";
    scatola.id = "scatti-persona";
    scatola.setAttribute("role", "dialog"); scatola.setAttribute("aria-modal", "true");
    scatola.setAttribute("aria-labelledby", "ms-titolo");
    scatola.innerHTML = `
    <div class="ms-testa">
      <div class="ms-riga1"><div><h2 id="ms-titolo">I suoi scatti</h2>
        <p>Dal più recente al più vecchio. Clicca uno scatto per aprirlo: con «Indietro» torni qui.</p></div>
        <button class="ms-chiudi" type="button" aria-label="Chiudi">${I.x}</button></div>
      <div class="ms-conti">
        <div class="ms-grande"><span data-q="quanti">—</span><small data-q="detto"></small></div>
      </div>
      <div class="ms-attrezzi">
        <div class="ms-gruppo-pill" role="group" aria-label="Che tipo"><span class="ms-macchia"></span></div>
        <label class="ms-cerca">${I.cerca}<input type="search" placeholder="Cerca un giorno, un mese, un anno" aria-label="Cerca"><kbd>/</kbd><button class="via" type="button" aria-label="Svuota">${I.x}</button></label>
        <button class="ms-pill ms-menu-tasto" type="button" aria-haspopup="menu" aria-expanded="false">${I.piu} Altro</button>
      </div>
    </div>
    <div class="ms-corpo" tabindex="-1"><div class="ms-scheletro">${"<div></div>".repeat(9)}</div></div>
    <button class="ms-su" type="button" aria-label="Torna su">${I.su}</button>`;
    document.body.append(velo, scatola);
    corpo = $(".ms-corpo", scatola);
    document.documentElement.classList.add("ms-fermo");
    if (ricordo || lenta()) { velo.classList.add("su"); scatola.classList.add("su"); }
    else requestAnimationFrame(() => { velo.classList.add("su"); scatola.classList.add("su"); });
    legaTesta();
    const aspetta = new Promise((ok) => setTimeout(ok, ricordo || lenta() ? 0 : 340));
    try {
        const dati = await chiedi(`/api/persone/${S.persona}/scatti`);
        await aspetta;
        if (!S.aperto) return;
        S.nome = dati.persona || "";
        S.scatti = dati.scatti || [];
        S.perId = new Map(S.scatti.map((s) => [s.id, s]));
    } catch (errore) {
        await aspetta;
        if (!S.aperto) return;
        corpo.innerHTML = `<div class="ms-vuoto">${I.vuoto}<b>Non riesco a leggere gli scatti</b><span>${esc(errore.message)}</span></div>`;
        return;
    }
    $("#ms-titolo", scatola).textContent = S.nome ? `Gli scatti di ${S.nome}` : "I suoi scatti";
    conti();
    pillole();
    const campo = $(".ms-cerca input", scatola);
    if (S.cerca) { campo.value = S.cerca; $(".ms-cerca", scatola).classList.add("scritto"); }
    disegna(!ricordo);
    if (ricordo) rimettiLoScorrimento(ricordo);
    else campo.focus({ preventScroll: true });
}

function rimettiLoScorrimento(ricordo) {
    const voluto = ricordo.scorrimento;
    let giri = 0;
    while (corpo.scrollHeight < voluto + corpo.clientHeight && giri < 200) {
        const prima = corpo.scrollHeight;
        S.gruppi.forEach((g, n) => altri(n, false));
        giri += 1;
        if (corpo.scrollHeight === prima) break;
    }
    corpo.style.scrollBehavior = "auto";
    corpo.scrollTop = voluto;
    corpo.style.removeProperty("scroll-behavior");
    const el = ricordo.scatto && $(`[data-id="${ricordo.scatto}"]`, corpo);
    if (el) {
        S.fuoco = S.lista.findIndex((s) => s.id === ricordo.scatto);
        el.classList.add("fuoco");
        el.focus({ preventScroll: true });
    }
}

function chiudi() {
    if (!S.aperto) return;
    S.aperto = false;
    nascondiAnteprima();
    if (osservaFondo) osservaFondo.disconnect();
    if (osservaMini) { osservaMini.disconnect(); osservaMini = null; }
    const s = scatola, w = velo;
    s.classList.add("esce"); s.classList.remove("su"); w.classList.remove("su");
    document.documentElement.classList.remove("ms-fermo");
    setTimeout(() => { s.remove(); w.remove(); }, lenta() ? 0 : 420);
    if (tasto) tasto.focus({ preventScroll: true });
}

function conti() {
    const quanti = S.scatti.length;
    $('[data-q="quanti"]', scatola).textContent = migliaia(quanti);
    const fuori = S.scatti.filter((s) => s.fuori).length;
    const parte = S.scatti.filter((s) => !s.fuori && s.da_parte).length;
    const pezzi = [quanti === 1 ? "scatto" : "scatti"];
    if (fuori) pezzi.push(`${migliaia(fuori)} fuori archivio`);
    if (parte) pezzi.push(`${migliaia(parte)} ${parte === 1 ? "messo" : "messi"} da parte`);
    $('[data-q="detto"]', scatola).textContent = pezzi.join(" · ");
}

function pillole() {
    const g = $(".ms-gruppo-pill", scatola);
    const quanti = { tutti: S.scatti.length, foto: 0, live: 0, video: 0 };
    S.scatti.forEach((s) => { if (s.genere in quanti) quanti[s.genere] += 1; });
    const tipi = ["tutti", "foto", "live", "video"].filter((t) => t === "tutti" || quanti[t]);
    if (!tipi.includes(S.tipo)) S.tipo = "tutti";
    g.insertAdjacentHTML("beforeend", tipi.map((t) =>
        `<button class="ms-pill" type="button" data-tipo="${t}" aria-pressed="${t === S.tipo}">${t === "tutti" ? "Tutti" : TIPI[t]} <small>${migliaia(quanti[t])}</small></button>`).join(""));
    $$("[data-tipo]", g).forEach((b) => b.onclick = () => {
        S.tipo = b.dataset.tipo; S.fuoco = -1;
        $$("[data-tipo]", g).forEach((x) => x.setAttribute("aria-pressed", x === b));
        macchia(); disegna(true);
    });
    macchia();
}

function macchia() {
    const g = scatola && $(".ms-gruppo-pill", scatola);
    const b = g && $('[aria-pressed="true"]', g);
    if (!b) return;
    const m = $(".ms-macchia", g);
    m.style.left = b.offsetLeft + "px"; m.style.width = b.offsetWidth + "px";
}

function legaTesta() {
    $(".ms-chiudi", scatola).onclick = () => chiudi();
    velo.onclick = () => chiudi();
    const inp = $(".ms-cerca input", scatola), lab = $(".ms-cerca", scatola);
    let t;
    inp.oninput = () => {
        lab.classList.toggle("scritto", !!inp.value);
        clearTimeout(t);
        t = setTimeout(() => { S.cerca = inp.value; S.fuoco = -1; disegna(false); }, 140);
    };
    $(".via", lab).onclick = (e) => { e.preventDefault(); inp.value = ""; inp.oninput(); inp.focus(); };
    const mt = $(".ms-menu-tasto", scatola);
    mt.onclick = (e) => { e.stopPropagation(); if (S.scatti.length) menu(mt); };
    $(".ms-su", scatola).onclick = () => corpo.scrollTo({ top: 0, behavior: comeSiScorre() });
    corpo.addEventListener("scroll", () => {
        $(".ms-testa", scatola).classList.toggle("ombra", corpo.scrollTop > 4);
        $(".ms-su", scatola).classList.toggle("si", corpo.scrollTop > 600);
        nascondiAnteprima();
    }, { passive: true });
}

function menu(btn) {
    const c = $(".ms-menu", scatola);
    if (c) { c.remove(); btn.setAttribute("aria-expanded", "false"); return; }
    const voci = [
        ["o-nuove", "Ordina: dal più recente", S.ordine === "nuove" ? "✓" : ""],
        ["o-vecchie", "Ordina: dal più vecchio", S.ordine === "vecchie" ? "✓" : ""],
        "hr",
        ["apri-tutte", "Apri tutte le fasce", ""],
        ["chiudi-tutte", "Chiudi tutte le fasce", ""],
    ];
    const m = document.createElement("div");
    m.className = "ms-menu"; m.setAttribute("role", "menu");
    let k = 0;
    m.innerHTML = voci.map((v) => Array.isArray(v)
        ? `<button type="button" role="menuitem" data-v="${v[0]}" style="animation-delay:${(k++) * 22}ms">${v[1]}<small>${v[2]}</small></button>`
        : "<hr>").join("");
    $(".ms-testa", scatola).appendChild(m);
    btn.setAttribute("aria-expanded", "true");
    $("button", m).focus();
    const via = () => { m.remove(); btn.setAttribute("aria-expanded", "false"); };
    m.onkeydown = (e) => {
        const b = $$("button", m), i = b.indexOf(document.activeElement);
        if (e.key === "ArrowDown") { e.preventDefault(); b[(i + 1) % b.length].focus(); }
        if (e.key === "ArrowUp") { e.preventDefault(); b[(i - 1 + b.length) % b.length].focus(); }
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); via(); btn.focus(); }
    };
    m.onclick = (e) => { const b = e.target.closest("button"); if (!b) return; via(); fai(b.dataset.v); };
    setTimeout(() => document.addEventListener("click", function fuori(e) {
        if (!m.contains(e.target)) via();
        document.removeEventListener("click", fuori);
    }), 0);
}

function fai(v) {
    if (v.startsWith("o-")) S.ordine = v.slice(2);
    if (v === "apri-tutte") S.chiuse.clear();
    if (v === "chiudi-tutte") S.gruppi.forEach((g) => S.chiuse.add(g.k));
    S.fuoco = -1;
    disegna(true);
}

function tessera(s, i) {
    const segno = s.genere === "video" ? `<span class="ms-segno in-alto">${I.play}${durata(s.durata_ms)}</span>`
        : s.genere === "live" ? `<span class="ms-segno in-alto">${I.live}LIVE</span>` : "";
    const mini = s.file ? `<img class="ms-foto" alt="" decoding="async" data-src="/miniatura/${s.file}">` : "";
    const fuori = dove(s) ? `<span class="ms-fuori">${s.fuori ? "FUORI ARCHIVIO" : "DA PARTE"}</span>` : "";
    return `<a class="ms-tessera" href="${indirizzoDi(s)}" data-no-prefetch data-id="${s.id}" style="--i:${i}" aria-label="${esc(TIPI[s.genere] || "Scatto")}, ${esc(s.data || "senza data")}">
    <span class="ms-img carica">${mini}</span>${fuori}${segno}<span class="ms-kb">${esc(s.data || "senza data")}</span></a>`;
}

function disegna(daCapo) {
    S.lista = visibili();
    nascondiAnteprima();
    if (osservaFondo) osservaFondo.disconnect();
    if (osservaMini) osservaMini.disconnect();
    if (!S.lista.length) {
        corpo.innerHTML = `<div class="ms-vuoto">${I.vuoto}<b>${S.scatti.length ? "Nessuno scatto così" : "Ancora nessuno scatto"}</b><span>${S.scatti.length ? "Prova un'altra parola, o torna a «Tutti»." : "Quando il programma la riconosce in una foto, la trovi qui."}</span></div>`;
        return;
    }
    const gruppi = [];
    for (const s of S.lista) {
        const k = s.anno || "senza";
        const ultimo = gruppi[gruppi.length - 1];
        if (ultimo && ultimo.k === k) ultimo.l.push(s);
        else gruppi.push({ k, nome: s.anno || "Senza data", l: [s] });
    }
    S.gruppi = gruppi;
    S.mostrati = new Map();
    corpo.innerHTML = gruppi.map((g, n) => {
        const chiusa = S.chiuse.has(g.k);
        return `<div class="ms-fascia${chiusa ? " chiusa" : ""}" data-fascia="${esc(g.k)}"><button class="ms-pill" type="button" data-fascia-apri aria-expanded="${!chiusa}">${I.giu}${esc(g.nome)}</button><span>${conta(g.l.length, "scatto", "scatti")}</span></div>` +
            `<div class="ms-griglia" data-gruppo="${n}"${chiusa ? " hidden" : ""}></div><div class="ms-fondo" data-gruppo="${n}"></div>`;
    }).join("");
    gruppi.forEach((g, n) => { S.mostrati.set(n, 0); if (!S.chiuse.has(g.k)) altri(n, daCapo); });
    $$(".ms-fascia", corpo).forEach((f) => {
        const n = gruppi.findIndex((x) => x.k === f.dataset.fascia);
        const g = gruppi[n];
        $("[data-fascia-apri]", f).onclick = () => {
            S.chiuse.has(g.k) ? S.chiuse.delete(g.k) : S.chiuse.add(g.k);
            const griglia = $(`.ms-griglia[data-gruppo="${n}"]`, corpo);
            const chiusa = S.chiuse.has(g.k);
            f.classList.toggle("chiusa", chiusa);
            $("[data-fascia-apri]", f).setAttribute("aria-expanded", !chiusa);
            griglia.hidden = chiusa;
            if (!chiusa && !S.mostrati.get(n)) altri(n, true);
        };
    });
    osservaFondo = new IntersectionObserver((v) => v.forEach((x) => {
        if (x.isIntersecting) altri(+x.target.dataset.gruppo, false);
    }), { root: corpo, rootMargin: "600px" });
    $$(".ms-fondo", corpo).forEach((e) => osservaFondo.observe(e));
    legaElementi();
    if (daCapo) corpo.scrollTop = 0;
}

function altri(n, anima) {
    const g = S.gruppi[n], griglia = $(`.ms-griglia[data-gruppo="${n}"]`, corpo);
    if (!g || !griglia || griglia.hidden) return;
    const da = S.mostrati.get(n) || 0;
    if (da >= g.l.length) return;
    const a = Math.min(g.l.length, da + A_PASSI);
    griglia.insertAdjacentHTML("beforeend", g.l.slice(da, a).map((s, i) => tessera(s, anima && da === 0 ? i : 0)).join(""));
    S.mostrati.set(n, a);
    const nuove = [...griglia.children].slice(da);
    if (!anima || da > 0 || lenta()) nuove.forEach((e) => { e.style.animation = "none"; });
    miniature(nuove);
}

function mostraFino(id) {
    S.gruppi.forEach((g, n) => {
        const i = g.l.findIndex((s) => s.id === id);
        if (i < 0) return;
        if (S.chiuse.has(g.k)) $("[data-fascia-apri]", $(`[data-fascia="${CSS.escape(g.k)}"]`, corpo)).click();
        while ((S.mostrati.get(n) || 0) <= i) altri(n, false);
    });
}

function miniature(els) {
    if (!osservaMini) {
        osservaMini = new IntersectionObserver((v) => v.forEach((x) => {
            if (!x.isIntersecting) return;
            osservaMini.unobserve(x.target);
            const img = $("img[data-src]", x.target);
            const sotto = $(".ms-img", x.target);
            if (!img) { sotto.classList.remove("carica"); return; }
            img.onload = () => {
                sotto.classList.remove("carica");
                if (!lenta()) img.animate([{ opacity: .3, filter: "blur(6px)" }, { opacity: 1, filter: "blur(0)" }], { duration: 380 });
            };
            img.onerror = () => { sotto.classList.remove("carica"); img.remove(); };
            img.src = img.dataset.src;
            img.removeAttribute("data-src");
        }), { root: corpo, rootMargin: "300px" });
    }
    els.forEach((e) => osservaMini.observe(e));
}

function ricorda(id) {
    try {
        sessionStorage.setItem(CHIAVE_RIAPRI, JSON.stringify({
            persona: S.persona, scatto: id, tipo: S.tipo, cerca: S.cerca, ordine: S.ordine,
            chiuse: [...S.chiuse], scorrimento: corpo.scrollTop, quando: Date.now(),
        }));
    } catch (errore) { }
}

function legaElementi() {
    corpo.onclick = (e) => {
        const el = e.target.closest("[data-id]");
        if (el && !e.defaultPrevented) ricorda(+el.dataset.id);
    };
    corpo.onauxclick = corpo.onclick;
    corpo.onmouseover = (e) => {
        const el = e.target.closest("[data-id]"); if (!el) return;
        clearTimeout(tAnteprima);
        tAnteprima = setTimeout(() => mostraAnteprima(+el.dataset.id, el), 420);
    };
    corpo.onmouseout = (e) => {
        const da = e.target.closest("[data-id]");
        if (!e.relatedTarget || !e.relatedTarget.closest || e.relatedTarget.closest("[data-id]") !== da) nascondiAnteprima();
    };
}

function mostraAnteprima(id, el) {
    if (!S.aperto) return;
    const s = S.perId.get(id);
    if (!s) return;
    if (!anteprima) { anteprima = document.createElement("div"); anteprima.className = "ms-anteprima"; anteprima.setAttribute("aria-hidden", "true"); document.body.appendChild(anteprima); }
    const altrove = dove(s);
    anteprima.innerHTML = `<span class="ms-img ken${s.genere === "video" ? " video" : ""}">${s.file ? `<img class="ms-foto" alt="" src="/miniatura/${s.file}">` : ""}</span>
    <h4>${esc(TIPI[s.genere] || "Scatto")}</h4><dl>
    <dt>Quando</dt><dd>${esc(s.data || "senza data")}${s.ora ? " · " + esc(s.ora) : ""}</dd>
    ${s.genere === "video" && s.durata_ms ? `<dt>Durata</dt><dd>${durata(s.durata_ms)}</dd>` : ""}
    <dt>In Galleria</dt><dd class="${altrove ? "ms-no" : "ms-si"}">${altrove ? "No, " + altrove : "Sì"}</dd></dl>`;
    const r = el.getBoundingClientRect(), W = 280, H = anteprima.offsetHeight || 300;
    let x = r.right + 14;
    if (x + W > innerWidth - 10) x = r.left - W - 14;
    if (x < 10) x = Math.min(innerWidth - W - 10, Math.max(10, r.left));
    const y = Math.max(10, Math.min(innerHeight - H - 10, r.top + r.height / 2 - H / 2));
    anteprima.style.left = x + "px"; anteprima.style.top = y + "px";
    anteprima.style.transformOrigin = x > r.left ? "left center" : "right center";
    requestAnimationFrame(() => anteprima.classList.add("su"));
}
function nascondiAnteprima() { clearTimeout(tAnteprima); if (anteprima) anteprima.classList.remove("su"); }

function segnaFuoco() {
    $$(".fuoco", corpo).forEach((e) => e.classList.remove("fuoco"));
    const s = S.lista[S.fuoco]; if (!s) return;
    let el = $(`[data-id="${s.id}"]`, corpo);
    if (!el) { mostraFino(s.id); el = $(`[data-id="${s.id}"]`, corpo); }
    if (!el) return;
    el.classList.add("fuoco");
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: "nearest", behavior: comeSiScorre() });
}

function colonne() {
    const t = $(".ms-griglia:not([hidden]) .ms-tessera", corpo);
    const gr = t && t.parentElement;
    if (!t || !gr) return 1;
    return Math.max(1, Math.round(gr.clientWidth / (t.offsetWidth + 10)));
}

window.addEventListener("keydown", (e) => {
    if (!S.aperto) return;
    const inp = $(".ms-cerca input", scatola), scrive = siStaScrivendo(document.activeElement);
    if (e.key === "Escape") {
        if ($(".ms-menu", scatola)) return;
        e.preventDefault();
        e.stopPropagation();
        if (document.activeElement === inp && inp.value) { inp.value = ""; inp.oninput(); } else chiudi();
        return;
    }
    if (e.key === "/" && !scrive) { e.preventDefault(); inp.focus(); inp.select(); return; }
    const n = S.lista.length; if (!n) return;
    const col = colonne();
    const passi = { ArrowDown: col, ArrowUp: -col, ArrowRight: 1, ArrowLeft: -1, PageDown: col * 4, PageUp: -col * 4, Home: -1e9, End: 1e9 };
    if (e.key in passi && (!scrive || e.key === "ArrowDown")) {
        e.preventDefault();
        e.stopPropagation();
        if (scrive) inp.blur();
        S.fuoco = Math.max(0, Math.min(n - 1, (S.fuoco < 0 ? -1 : S.fuoco) + passi[e.key]));
        segnaFuoco();
    }
}, true);

function daRiaprire() {
    let ricordo = null;
    try {
        ricordo = JSON.parse(sessionStorage.getItem(CHIAVE_RIAPRI) || "null");
        sessionStorage.removeItem(CHIAVE_RIAPRI);
    } catch (errore) { return null; }
    if (!ricordo || String(ricordo.persona) !== String(S.persona)) return null;
    if (Date.now() - (ricordo.quando || 0) > RIAPRI_ENTRO) return null;
    return ricordo;
}

if (tasto) {
    tasto.addEventListener("click", () => apri(null));
    addEventListener("resize", () => { if (S.aperto) macchia(); nascondiAnteprima(); });
    addEventListener("pageshow", () => {
        const ricordo = daRiaprire();
        if (ricordo && !S.aperto) apri(ricordo);
    });
}
