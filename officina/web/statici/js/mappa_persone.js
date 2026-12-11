import { siStaScrivendo } from "/statici/js/comune.js";
import { quale as qualeComando } from "/statici/js/tasti.js";
import { albero_e_aperto, chiudi_albero } from "/statici/js/albero_sopra.js";

const $ = (nome) => document.getElementById(nome);

const SCHEDE = ["cose", "persone", "luoghi"];
const PER_TASTO = { "ovunque.albero_cose": "cose", "ovunque.albero_persone": "persone", "ovunque.albero_luoghi": "luoghi" };

let accesa = "cose";

export function mostra(quale) {
    accesa = quale;

    const cose = $("mappa-cose");
    const chi = $("mappa-persone");
    const dove = $("luoghi-mappa-luoghi");
    if (!cose || !chi) return;

    const seCose = quale === "cose" || quale === null;
    const sePersone = quale === "persone" || quale === null;
    const seLuoghi = quale === "luoghi";
    cose.hidden = !seCose;
    chi.hidden = !sePersone;
    if (dove) dove.hidden = !seLuoghi;

    const velo = $("velo-albero") || document;
    const mappa = velo.querySelector(".mappa");
    if (mappa) mappa.classList.toggle("insieme", seCose && sePersone);

    SCHEDE.forEach((nome) => {
        const scheda = $(`scheda-${nome}`);
        if (scheda) scheda.setAttribute("aria-selected", String(quale === nome));
    });

    const cerca = $("cerca-nella-mappa");
    if (cerca) cerca.hidden = !seCose;
    velo.querySelectorAll(".mappa-testa .solo-cose").forEach((tasto) => {
        tasto.hidden = !seCose;
    });
    velo.querySelectorAll(".mappa-testa .solo-luoghi").forEach((tasto) => {
        tasto.hidden = !seLuoghi;
    });

    if (seCose || seLuoghi) {

        document.dispatchEvent(new CustomEvent("albero-aperto"));
    }
}

function premuta(quale) {
    mostra(accesa === quale && quale !== "luoghi" ? null : quale);
}

SCHEDE.forEach((nome) => {
    const scheda = $(`scheda-${nome}`);
    if (scheda) scheda.addEventListener("click", () => premuta(nome));
});

document.addEventListener("albero-chiuso", () => mostra("cose"));
document.addEventListener("albero-scheda", (evento) => mostra(evento.detail));

document.addEventListener("keydown", (evento) => {
    if (!albero_e_aperto()) return;
    if (siStaScrivendo(evento.target)) return;
    if (document.querySelector("dialog.finestrina[open]")) return;
    const scheda = PER_TASTO[qualeComando(evento, Object.keys(PER_TASTO))];
    if (!scheda) return;
    evento.preventDefault();
    if (accesa === scheda) chiudi_albero();
    else mostra(scheda);
});

mostra("cose");
