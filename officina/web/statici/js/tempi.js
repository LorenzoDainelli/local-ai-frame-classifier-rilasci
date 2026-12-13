import { copiaNegliAppunti, seleziona } from "./appunti.js";
const testo = document.getElementById("tempi-testo");
const copia = document.getElementById("tempi-copia");
const azzera = document.getElementById("tempi-azzera");

async function chiedi(indirizzo, opzioni = {}) {
    const risposta = await fetch(indirizzo, { headers: { accept: "application/json" }, ...opzioni });
    let dati = {};
    try { dati = await risposta.json(); } catch (e) { dati = {}; }
    if (!risposta.ok) throw new Error(dati.messaggio || "Qualcosa non va.");
    return dati;
}

function torna(tasto, parola) {
    setTimeout(() => { tasto.textContent = parola; }, 2500);
}

async function prendiITempi() {
    const pezzi = [(await chiedi("/api/tempi")).testo];
    try { pezzi.push((await chiedi("/__schermo/tempi")).testo); } catch (e) { pezzi.push("Collegamento col portatile: non usato da qui."); }
    testo.textContent = pezzi.join("\n\n");
    return testo.textContent;
}

copia?.addEventListener("click", async () => {
    let tutto;
    try {
        tutto = await prendiITempi();
    } catch (e) {
        copia.textContent = e.message;
        torna(copia, "Copia i tempi");
        return;
    }
    if (await copiaNegliAppunti(tutto)) {
        copia.textContent = "Copiato";
    } else {
        seleziona(testo);
        copia.textContent = "Selezionato: premi Ctrl+C";
    }
    torna(copia, "Copia i tempi");
});

azzera?.addEventListener("click", async () => {
    try {
        await chiedi("/api/tempi/azzera", { method: "POST" });
        testo.textContent = "Premi «Copia i tempi».";
        azzera.textContent = "Ricominciato";
    } catch (e) {
        azzera.textContent = e.message;
    }
    torna(azzera, "Ricomincia");
});
