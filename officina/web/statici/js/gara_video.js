import { scriviAvanzamento } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";

const riga = document.querySelector("[data-gara-video]");
const OGNI = 5000;

function esito(cosa, primi) {
    if (!primi) return `${cosa}: non ancora provati.`;
    return primi.length ? `${cosa}: ${primi.join(", ")}.` : `${cosa}: nessun modello è arrivato in fondo.`;
}

const COLONNE = [
    ["Resti visibili", (voto) => percento(voto.resta)],
    ["Somiglianza al vero", (voto) => numero(voto.uguale, 1)],
    ["Ombre tolte", (voto) => percento(voto.ombre)],
    ["Secondi", (voto) => numero(voto.secondi, 0)],
];

const COLONNE_LIVE = [
    ["Resti visibili", (voto) => percento(voto.resta)],
    ["Salto fra foto e movimento", (voto) => numero(voto.salto, 1)],
];

function numero(quanto, cifre) {
    return quanto === null || quanto === undefined ? "—" : quanto.toFixed(cifre).replace(".", ",");
}

function percento(parte) {
    return parte === null || parte === undefined ? "—" : `${Math.round(parte * 100)}%`;
}

function nuovo(nome, testo = "") {
    const pezzo = document.createElement(nome);
    pezzo.textContent = testo;
    return pezzo;
}

function tabella(cosa, righe, colonne) {
    const tutta = nuovo("table");
    tutta.className = "tabella";
    const testa = tutta.createTHead().insertRow();
    testa.append(...[cosa, ...colonne.map(([nome]) => nome)].map((nome) => nuovo("th", nome)));
    const corpo = tutta.createTBody();
    for (const voce of righe) {
        const riga = corpo.insertRow();
        riga.append(nuovo("td", voce.titolo));
        if (voce.fuori) {
            const perche = nuovo("td", voce.fuori);
            perche.colSpan = colonne.length;
            riga.append(perche);
            continue;
        }
        const voto = voce.difficili || {};
        riga.append(...colonne.map(([, dice]) => nuovo("td", dice(voto))));
    }
    return tutta;
}

function scriviIVoti(voti) {
    const scheda = riga.querySelector("[data-gara-video-voti]");
    const tutte = [["Foto difficili", voti.foto || [], COLONNE], ["Video difficili", voti.video || [], COLONNE],
        ["Foto live difficili", voti.live || [], COLONNE_LIVE]]
        .filter(([, righe]) => righe.length);
    scheda.hidden = !tutte.length;
    scheda.querySelector("[data-gara-video-tabelle]")
        .replaceChildren(...tutte.map(([cosa, righe, colonne]) => tabella(cosa, righe, colonne)));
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
        testo.textContent = `Vincitori. ${esito("Foto", primi.foto)} ${esito("Video", primi.video)}${
            stato.live ? ` ${esito("Foto live", stato.live)}` : ""}`;
    } else if ((stato.classifica || []).length) {
        testo.textContent = "Gara a metà: riprende da dove era quando premi «Avvia la gara».";
    } else {
        testo.textContent = "";
    }
    scriviIVoti(stato.voti || {});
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
