import { scriviAvanzamento } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";

const riga = document.querySelector("[data-gara-video]");
const OGNI = 5000;

function esito(cosa, primi) {
    if (!primi) return `${cosa}: non ancora provati.`;
    return primi.length ? `${cosa}: ${primi.join(", ")}.` : `${cosa}: nessun modello è arrivato in fondo.`;
}

function scrivi(stato) {
    const avvia = riga.querySelector("[data-gara-video-avvia]");
    const ferma = riga.querySelector("[data-gara-video-ferma]");
    const testo = riga.querySelector("[data-gara-video-stato]");
    const primi = stato.primi || {};
    avvia.hidden = stato.sta_lavorando || Boolean(primi.foto && primi.video);
    ferma.hidden = !stato.sta_lavorando;
    if (stato.sta_lavorando) {
        testo.textContent = (stato.righe || []).slice(-1)[0] || "La gara sta lavorando…";
    } else if (stato.guasto) {
        testo.textContent = stato.guasto;
    } else if (primi.foto || primi.video) {
        testo.textContent = `Vincitori. ${esito("Foto", primi.foto)} ${esito("Video", primi.video)}`;
    } else if ((stato.classifica || []).length) {
        testo.textContent = "Gara a metà: riprende da dove era quando premi «Avvia la gara».";
    } else {
        testo.textContent = "";
    }
    scriviAvanzamento(riga.querySelector("[data-gara-video-avanza]"), stato,
        Boolean(stato.aspetta_la_copia));
    clearTimeout(riga.tra);
    if (stato.sta_lavorando) riga.tra = setTimeout(guarda, OGNI);
}

async function guarda() {
    try {
        scrivi(await chiedi("/api/gara-video"));
    } catch (errore) {
        riga.querySelector("[data-gara-video-stato]").textContent = errore.message;
        clearTimeout(riga.tra);
        riga.tra = setTimeout(guarda, OGNI);
    }
}

async function premi(dove) {
    try {
        scrivi(await manda(`/api/gara-video/${dove}`, {}));
    } catch (errore) {
        riga.querySelector("[data-gara-video-stato]").textContent = errore.message;
        if (!errore.zitto) return;
        clearTimeout(riga.tra);
        riga.tra = setTimeout(guarda, OGNI);
    }
}

if (riga) {
    riga.querySelector("[data-gara-video-avvia]").addEventListener("click", () => premi("avvia"));
    riga.querySelector("[data-gara-video-ferma]").addEventListener("click", () => premi("ferma"));
    guarda();
}
