import { copiaDalTasto } from "./appunti.js";
const testo = document.getElementById("tempi-testo");
const copia = document.getElementById("tempi-copia");
const azzera = document.getElementById("tempi-azzera");
const ATTESA_MS = 15000;

async function chiedi(indirizzo, opzioni = {}) {
    const risposta = await fetch(indirizzo, { headers: { accept: "application/json" }, ...opzioni });
    let dati = {};
    try { dati = await risposta.json(); } catch (e) { dati = {}; }
    if (!risposta.ok) throw new Error(dati.messaggio || `Qualcosa non va (errore ${risposta.status}).`);
    return dati;
}

function torna(tasto, parola) {
    setTimeout(() => { tasto.textContent = parola; }, 2500);
}

async function parte(indirizzo) {
    try {
        return (await chiedi(indirizzo, { signal: AbortSignal.timeout(ATTESA_MS) })).testo;
    } catch (e) {
        if (e.name === "TimeoutError") throw new Error(`nessuna risposta in ${ATTESA_MS / 1000} secondi`);
        throw e;
    }
}

async function prendiITempi() {
    const [fisso, portatile] = await Promise.allSettled([parte("/api/tempi"), parte("/__schermo/tempi")]);
    testo.textContent = [
        fisso.status === "fulfilled" ? fisso.value : `Tempi del fisso: non arrivati (${fisso.reason.message}).`,
        portatile.status === "fulfilled" ? portatile.value : "Collegamento col portatile: non usato da qui.",
    ].join("\n\n");
    return testo.textContent;
}

copia?.addEventListener("click", () => copiaDalTasto(copia, testo, { prendi: prendiITempi }));

const pesoTesto = document.getElementById("peso-testo");
const pesa = document.getElementById("peso-pesa");
const pesoCopia = document.getElementById("peso-copia");
const OGNI_QUANTO_MS = 2000;

function mostraIlPeso(dati) {
    const inCorso = dati.stato === "in corso";
    pesa.disabled = inCorso;
    pesa.textContent = inCorso ? "Peso…" : "Pesa tutto il database";
    pesoCopia.disabled = dati.stato !== "fatto";
    if (inCorso) pesoTesto.textContent = "Sto leggendo tutto il database…";
    else if (dati.stato === "fatto") pesoTesto.textContent = dati.testo;
    if (inCorso) setTimeout(guardaIlPeso, OGNI_QUANTO_MS);
}

async function guardaIlPeso() {
    try {
        mostraIlPeso(await chiedi("/api/peso-database"));
    } catch (e) {
        pesoTesto.textContent = e.message;
        setTimeout(guardaIlPeso, OGNI_QUANTO_MS * 5);
    }
}

pesa?.addEventListener("click", async () => {
    try {
        mostraIlPeso(await chiedi("/api/peso-database", { method: "POST" }));
    } catch (e) {
        pesoTesto.textContent = e.message;
    }
});

pesoCopia?.addEventListener("click", () => copiaDalTasto(pesoCopia, pesoTesto));

if (pesa) guardaIlPeso();

function stimaEVai(nome, indirizzo, scritta, mentre) {
    const testo = document.getElementById(`${nome}-testo`);
    const stima = document.getElementById(`${nome}-stima`);
    const vai = document.getElementById(`${nome}-vai`);
    if (!stima) return;
    let giro = 0;

    function mostra(dati) {
        const lavora = dati.stato === "in corso";
        const occupato = lavora || dati.stato === "conto";
        stima.disabled = occupato;
        vai.disabled = occupato || !dati.si_puo;
        vai.textContent = lavora ? mentre : scritta;
        if (dati.testo) testo.textContent = dati.testo;
        clearTimeout(giro);
        if (occupato) giro = setTimeout(guarda, OGNI_QUANTO_MS);
    }

    async function guarda() {
        try {
            mostra(await chiedi(indirizzo));
        } catch (e) {
            testo.textContent = e.message;
            giro = setTimeout(guarda, OGNI_QUANTO_MS * 5);
        }
    }

    async function manda(dove) {
        try {
            mostra(await chiedi(dove, { method: "POST" }));
        } catch (e) {
            testo.textContent = e.message;
        }
    }

    stima.addEventListener("click", () => manda(`${indirizzo}/stima`));
    vai.addEventListener("click", () => manda(indirizzo));
    guarda();
}

stimaEVai("compatta", "/api/compatta", "Compatta adesso", "Compatto…");
stimaEVai("copie", "/api/copie-piccole", "Rimpicciolisci", "Rimpicciolisco…");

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
