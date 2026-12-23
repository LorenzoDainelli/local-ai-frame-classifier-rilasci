import { comeSiScorre } from "./comune.js";
import { seguiIModelli, seguiLoSpazio } from "./modelli_in_corso.js";

const PANNELLI = {
    albero: "albero", modelli: "modelli", archivio: "archivio",
    panoramica: "albero", "st-nodi-tutti": "albero", "st-albero": "albero",
    salute: "modelli", "st-macchina": "modelli", "st-impronte": "modelli", "st-vecchi": "modelli",
    copie: "archivio", "st-archivio": "archivio", "st-copie": "archivio",
};
const ANCORE = new Set([...Object.keys(PANNELLI), "dettagli", "dettagli-tecnici", "pagella", "misura"]);

const cercato = () => decodeURIComponent(location.hash.slice(1));

export function neiDettagli(quale) {
    return quale ? ANCORE.has(quale) : new URLSearchParams(location.search).has("dettagli");
}

const tendina = document.getElementById("dettagli-tecnici");
const dentro = tendina?.querySelector("[data-dentro]");
let caricati = null;

const linguette = () => [...dentro.querySelectorAll("[data-linguetta]")];

function mostra(quale, scrivi = true) {
    linguette().forEach((linguetta) => {
        const sua = linguetta.dataset.linguetta === quale;
        linguetta.setAttribute("aria-selected", String(sua));
        linguetta.tabIndex = sua ? 0 : -1;
    });
    dentro.querySelectorAll("[data-pannello]").forEach((pannello) => { pannello.hidden = pannello.dataset.pannello !== quale; });
    if (scrivi) history.replaceState(null, "", `${location.pathname}#${quale}`);
}

const portaA = (dove) => dove?.scrollIntoView({ block: "start", behavior: comeSiScorre() });

function apriNodi() {
    const tutti = document.getElementById("st-nodi-tutti");
    mostra("albero");
    tutti.open = true;
    portaA(tutti);
}

function seguiLIndirizzo() {
    const quale = cercato();
    if (quale === "st-nodi-tutti") apriNodi();
    else if (PANNELLI[quale]) {
        mostra(PANNELLI[quale], false);
        portaA(dentro.querySelector(".st-tessere"));
    }
}

async function carica() {
    dentro.setAttribute("aria-busy", "true");
    try {
        const parametri = new URLSearchParams(location.search);
        const risposta = await fetch(`/impostazioni/dettagli?${parametri}`);
        if (!risposta.ok) throw new Error();
        dentro.innerHTML = await risposta.text();
    } catch {
        dentro.textContent = "I dettagli non si sono aperti. Chiudi e riapri questa voce.";
        caricati = null;
        return;
    } finally {
        dentro.removeAttribute("aria-busy");
    }
    seguiIModelli();
    seguiLoSpazio();
    seguiLIndirizzo();
}

function apri() {
    tendina.open = true;
    caricati ??= carica();
    return caricati;
}

if (tendina) {
    tendina.addEventListener("toggle", () => { if (tendina.open) apri(); });
    document.querySelector('#indice a[href="#dettagli"]')?.addEventListener("click", apri);
    window.addEventListener("hashchange", async () => {
        if (!neiDettagli(cercato())) return;
        const gia = caricati;
        await apri();
        if (gia) seguiLIndirizzo();
    });
    dentro.addEventListener("click", (evento) => {
        const linguetta = evento.target.closest("[data-linguetta]");
        if (linguetta) {
            mostra(linguetta.dataset.linguetta);
            return;
        }
        const verso = evento.target.closest("[data-vai-linguetta]");
        if (evento.target.closest("[data-apri-nodi]") || (verso?.dataset.vaiLinguetta === "albero" && verso.closest("#st-albero"))) {
            evento.preventDefault();
            apriNodi();
        } else if (verso) {
            evento.preventDefault();
            mostra(verso.dataset.vaiLinguetta);
            portaA(dentro.querySelector(".st-tessere"));
        }
    });
    dentro.addEventListener("keydown", (evento) => {
        const passo = { ArrowRight: 1, ArrowLeft: -1 }[evento.key];
        const questa = evento.target.closest("[data-linguetta]");
        if (!passo || !questa) return;
        const tutte = linguette();
        const altra = tutte[(tutte.indexOf(questa) + passo + tutte.length) % tutte.length];
        altra.focus();
        mostra(altra.dataset.linguetta);
    });
    if (neiDettagli(cercato())) apri();
}
