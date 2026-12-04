import { acceso } from "/statici/js/movimenti.js";

const LINEA_DOPO = 120;
const OSSATURA_DOPO = 350;
const RICORDO_LINEA = "officina-linea";
const UN_ATTIMO_DOPO = 1000;
const PIU_DEL_SOLITO_DOPO = 5000;
const SE_NON_ARRIVA = 20000;

const linea = document.getElementById("linea-caricamento");
const attimo = document.getElementById("un-attimo");
const detto = attimo?.querySelector("[data-detto]");
const contenuto = document.getElementById("contenuto");
let orologi = [];

function smetti() {
    orologi.forEach(clearTimeout);
    orologi = [];
    document.body.classList.remove("sta-andando");
    contenuto?.querySelector(".ossatura")?.remove();
    if (attimo) attimo.hidden = true;
    if (detto) detto.textContent = "Un attimo…";
    if (linea) linea.classList.remove("parte", "finisce");
}

function ossatura(indirizzo) {
    const griglia = /^\/($|\?|persone|luoghi)/.test(indirizzo);
    const pezzo = document.createElement("div");
    pezzo.className = "ossatura" + (griglia ? " di-griglia" : "");
    pezzo.setAttribute("aria-hidden", "true");
    pezzo.innerHTML = griglia
        ? '<i class="osso titolo"></i><div class="ossa-griglia">' + '<i class="osso"></i>'.repeat(24) + "</div>"
        : '<i class="osso titolo"></i><div class="ossa-carte"><i class="osso"></i><i class="osso"></i><i class="osso"></i></div>'
          + '<i class="osso riga"></i><i class="osso riga"></i><i class="osso riga"></i>';
    return pezzo;
}

export function staArrivando(indirizzo = "") {
    smetti();
    if (!linea) return;
    linea.classList.remove("arriva");
    orologi.push(setTimeout(() => {
        void linea.offsetWidth;
        linea.classList.add("parte");
        document.body.classList.add("sta-andando");
    }, LINEA_DOPO));
    orologi.push(setTimeout(() => {
        if (contenuto && indirizzo) contenuto.append(ossatura(indirizzo));
    }, OSSATURA_DOPO));
    orologi.push(setTimeout(() => { if (attimo) attimo.hidden = false; }, UN_ATTIMO_DOPO));
    orologi.push(setTimeout(() => {
        if (detto) detto.textContent = "Ci sta mettendo più del solito, ma sta lavorando…";
    }, PIU_DEL_SOLITO_DOPO));
    orologi.push(setTimeout(smetti, SE_NON_ARRIVA));
}

function eUnaStradaNostra(a) {
    if (!a || a.target || a.hasAttribute("download")) return false;
    if (a.matches("[data-apri-albero], [data-apri-lente], [data-apri-novita], [data-senza-attesa]")) return false;
    const dove = a.getAttribute("href") || "";
    if (!dove || dove.startsWith("#") || dove.startsWith("javascript:")) return false;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin) return false;
    if (url.pathname === location.pathname && url.search === location.search && url.hash) return false;
    return !/^\/(originale|immagine|miniatura|fotogramma|api)\//.test(url.pathname);
}

document.addEventListener("click", (evento) => {
    if (evento.defaultPrevented || evento.button !== 0 || evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
    const a = evento.target.closest("a[href]");
    if (!eUnaStradaNostra(a)) return;
    const url = new URL(a.href, location.href);
    setTimeout(() => { if (!evento.defaultPrevented) staArrivando(url.pathname + url.search); }, 0);
});

document.addEventListener("submit", (evento) => {
    const modulo = evento.target;
    if (!(modulo instanceof HTMLFormElement) || modulo.target || modulo.hasAttribute("data-senza-attesa")) return;
    if ((modulo.getAttribute("method") || "get").toLowerCase() === "post") return;
    setTimeout(() => { if (!evento.defaultPrevented) staArrivando(""); }, 0);
});

function ricorda() {
    orologi.forEach(clearTimeout);
    if (!linea || !linea.classList.contains("parte") || !linea.offsetParent) return;
    const quanto = linea.getBoundingClientRect().width / linea.offsetParent.getBoundingClientRect().width;
    try { sessionStorage.setItem(RICORDO_LINEA, String(Math.min(Math.max(quanto, 0), 1))); } catch { }
}

function finisci() {
    let quanto = null;
    try {
        quanto = sessionStorage.getItem(RICORDO_LINEA);
        sessionStorage.removeItem(RICORDO_LINEA);
    } catch { }
    if (!linea || quanto === null || !acceso()) return;
    linea.style.width = `${Number(quanto) * 100}%`;
    linea.classList.add("finisce");
    void linea.offsetWidth;
    linea.style.removeProperty("width");
    linea.classList.remove("finisce");
    linea.classList.add("arriva");
    linea.addEventListener("transitionend", (evento) => {
        if (evento.propertyName === "opacity") linea.classList.remove("arriva");
    });
}

finisci();
window.addEventListener("pageshow", smetti);
window.addEventListener("pagehide", ricorda);
document.addEventListener("keydown", (evento) => { if (evento.key === "Escape" && orologi.length) smetti(); });


const riquadro = document.getElementById("in-corso");

function unLavoro(l) {
    const a = document.createElement("a");
    a.className = "un-lavoro";
    a.href = l.dove;
    const riga = document.createElement("span");
    riga.className = "riga";
    const nome = document.createElement("span");
    nome.textContent = l.nome;
    const quanto = document.createElement("span");
    quanto.textContent = l.percento != null ? `${l.percento}%` : (l.detto || "");
    riga.append(nome, quanto);
    const barra = document.createElement("span");
    barra.className = "barretta" + (l.percento == null ? " ink sta-girando" : "");
    const pieno = document.createElement("span");
    pieno.style.width = (l.percento != null ? l.percento : 35) + "%";
    barra.append(pieno);
    a.append(riga, barra);
    return a;
}

if (riquadro) {
    riquadro.addEventListener("click", (evento) => {
        if (evento.target.closest("a")) return;
        const primo = riquadro.querySelector(".un-lavoro");
        if (primo && primo.getAttribute("href") && primo.getAttribute("href") !== "#") location.href = primo.href;
    });
}

const PAROLE = ["niente", "una cosa", "due cose", "tre cose", "quattro cose", "cinque cose", "sei cose"];

function disegnaLavori(lavori) {
    const quanti = lavori.length;
    if (riquadro) {
        riquadro.querySelector("[data-lavori]").replaceChildren(...lavori.map(unLavoro));
        const inScena = window.movimenti && window.movimenti.lavoriCambiati(lavori, riquadro);
        if (!inScena && !riquadro.dataset.mvScena) riquadro.hidden = quanti === 0;
    } else if (window.movimenti) {
        window.movimenti.lavoriCambiati(lavori, null);
    }
    document.querySelectorAll("[data-lavori-qui]").forEach((dove) => dove.replaceChildren(...lavori.map(unLavoro)));
    document.querySelectorAll("[data-lavori-vuoto]").forEach((scritta) => { scritta.hidden = quanti > 0; });
    document.querySelectorAll("[data-lavori-frase]").forEach((frase) => {
        frase.textContent = quanti
            ? `Nel frattempo sto lavorando a ${PAROLE[quanti] || `${quanti} cose`}:`
            : "Nel frattempo non sto facendo niente di lungo.";
    });
}

async function guardaILavori() {
    if (document.hidden) return;
    try {
        const risposta = await fetch("/api/in-corso", { headers: { accept: "application/json" } });
        if (risposta.ok) disegnaLavori((await risposta.json()).lavori || []);
    } catch { }
}

if (riquadro || document.querySelector("[data-lavori-qui]")) {
    guardaILavori();
    setInterval(guardaILavori, 5000);
    document.addEventListener("visibilitychange", guardaILavori);
}

document.addEventListener("toggle", (evento) => {
    const tendina = evento.target;
    if (!(tendina instanceof HTMLDetailsElement) || !tendina.open) return;
    const dentro = tendina.querySelector(":scope > .tendina-dentro, :scope > .sd-uno-dentro");
    if (!dentro) return;
    dentro.classList.remove("a-destra");
    if (dentro.getBoundingClientRect().right > document.documentElement.clientWidth - 8) {
        dentro.classList.add("a-destra");
    }
}, true);
