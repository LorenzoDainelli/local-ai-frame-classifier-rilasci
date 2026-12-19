import { scriviAvanzamento } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";
import { copiaNegliAppunti, seleziona } from "/statici/js/appunti.js";

const BASE = "/api/prova-sul-video";
const OGNI_LAVORANDO = 3000;
const OGNI_FERMA = 20000;
const $ = (id) => document.getElementById(id);
const NOMI = { lontane: "Memoria lunga", impara: "Impara mentre lavori", insieme: "Tutti e due" };
const MOTIVI = {
    batte: "fa meglio di oggi",
    non_batte_sul_totale: "in tutto non fa meglio di oggi",
    non_batte_sui_difficili: "sui difficili non fa meglio di oggi",
    non_batte_sulle_lontane: "lontano dalle tue sagome non fa meglio di oggi",
    nessun_difficile: "fra le risposte nascoste non ci sono fotogrammi difficili",
    nessuna_lontana: "fra le risposte nascoste nessuna è lontana dalle tue sagome tenute",
    niente_da_provare: "non c'era niente da provare",
};
const GRUPPI = [["totale", "In tutto"], ["difficili", "Sui difficili"], ["vicine", "Vicine"], ["lontane", "Lontane"]];

let stato = null;
let firmaDettagli = "";
let prossimo = null;

function elemento(nome, testo, classe) {
    const fatto = document.createElement(nome);
    if (testo != null) fatto.textContent = testo;
    if (classe) fatto.className = classe;
    return fatto;
}

function percento(valore) {
    return valore == null ? "—" : `${Math.round(valore * 100)}%`;
}

function dico(testo) {
    $("pv-stato").textContent = testo || "";
}

function acceso(valore) {
    return valore ? "acceso" : "spento";
}

function scriviGenerale() {
    $("pv-generale").textContent = `Memoria lunga: ${acceso(stato.lontane)}. Impara mentre lavori: ${acceso(stato.impara)}.`;
}

function comeVa(voce) {
    const esito = voce.esito;
    if (!esito) return "Ancora da provare.";
    const accesi = esito.accesi || {};
    const parti = [];
    for (const cosa of ["lontane", "impara"]) {
        if (!(esito.risultati || {})[cosa]) continue;
        parti.push(`${NOMI[cosa]}: ${accesi[cosa] ? "acceso" : "spento"}`);
    }
    if (!esito.imparato) parti.push("niente modello imparato da provare");
    return parti.join(" · ") || "Provato.";
}

function scriviRighe() {
    const corpo = $("pv-righe");
    corpo.replaceChildren();
    if (!stato.voci.length) {
        const riga = elemento("tr");
        const cella = elemento("td", "Nessun video con almeno 2 sagome tue dello stesso nodo o oggetto.", "tenue");
        cella.colSpan = 5;
        riga.append(cella);
        corpo.append(riga);
        return;
    }
    for (const voce of stato.voci) {
        const riga = elemento("tr");
        const tasto = elemento("button", "Prova", "tasto-comando piccolo");
        tasto.type = "button";
        tasto.disabled = stato.sta_lavorando;
        tasto.addEventListener("click", () => avvia(voce));
        const cella = elemento("td");
        cella.append(tasto);
        const accesa = voce.esito && Object.values(voce.esito.accesi || {}).some(Boolean);
        riga.append(elemento("td", `Video ${voce.numero}`), elemento("td", voce.nome || (voce.oggetto ? "Oggetto" : "Nodo")),
            elemento("td", String(voce.quante), "numeri"),
            elemento("td", comeVa(voce), "pv-come" + (accesa ? " pv-acceso" : "")), cella);
        corpo.append(riga);
    }
}

function scriviLavoro() {
    $("pv-ferma").hidden = !stato.sta_lavorando;
    $("pv-dove").hidden = !(stato.sta_lavorando && stato.dove);
    $("pv-dove").textContent = stato.dove || "";
    const ultima = (stato.righe || []).slice(-1)[0] || "";
    dico(stato.guasto || ultima);
    scriviAvanzamento($("pv-avanza"), stato);
}

function tabellaDi(cosa, dati) {
    const scatola = elemento("div", null, "riquadro");
    const tabella = elemento("table", null, "tabella pv-tabella");
    const testa = elemento("thead");
    const intestazione = elemento("tr");
    for (const nome of ["", "Come", "Sovrapposizione", "Di troppo", "Manca", "Trovati", "Persi", "Inventati"]) intestazione.append(elemento("th", nome));
    testa.append(intestazione);
    const corpo = elemento("tbody");
    for (const [chiave, nome] of GRUPPI) {
        const gruppo = (dati.conti || {})[chiave];
        if (!gruppo) continue;
        for (const [come, titolo] of [["parola", "Come oggi"], ["imparato", NOMI[cosa]]]) {
            const numeri = gruppo[come];
            const riga = elemento("tr");
            riga.append(elemento("td", come === "parola" ? nome : ""), elemento("td", titolo),
                elemento("td", percento(numeri.iou), "numeri"),
                elemento("td", percento(numeri.troppo), "numeri"),
                elemento("td", percento(numeri.manca), "numeri"),
                elemento("td", `${numeri.trovati} di ${numeri.con}`, "numeri"),
                elemento("td", String(numeri.persi), "numeri"),
                elemento("td", `${numeri.inventati} di ${numeri.senza}`, "numeri"));
            corpo.append(riga);
        }
    }
    tabella.append(testa, corpo);
    scatola.append(tabella);
    return scatola;
}

function scriviRisultati() {
    const dove = $("pv-tabelle");
    dove.replaceChildren();
    const provate = stato.voci.filter((voce) => voce.esito && voce.esito.risultati);
    if (!provate.length) {
        dove.append(elemento("p", "Ancora nessun risultato.", "ds tenue"));
        return;
    }
    for (const voce of provate) {
        dove.append(elemento("h3", `Video ${voce.numero} · ${voce.nome || ""}`));
        dove.append(elemento("p", `Tenute ${voce.esito.tenute}, nascoste ${voce.esito.nascoste}, difficili ${voce.esito.difficili}, lontane ${voce.esito.lontane}.`, "ds"));
        for (const [cosa, dati] of Object.entries(voce.esito.risultati)) {
            dove.append(elemento("p", `${NOMI[cosa]}: ${MOTIVI[dati.motivo] || dati.motivo}.`, "ds"), tabellaDi(cosa, dati));
        }
    }
}

async function prendiIDettagli() {
    const esito = await chiedi(`${BASE}/dettagli`);
    $("pv-dettagli").textContent = esito.testo;
    return esito.testo;
}

function disegna(nuovo) {
    stato = nuovo;
    scriviGenerale();
    scriviRighe();
    scriviLavoro();
    scriviRisultati();
    const firma = JSON.stringify([stato.voci, stato.sta_lavorando, stato.guasto, stato.lontane, stato.impara]);
    if (firma !== firmaDettagli) {
        firmaDettagli = firma;
        prendiIDettagli().catch(() => {});
    }
    clearTimeout(prossimo);
    prossimo = setTimeout(guarda, stato.sta_lavorando ? OGNI_LAVORANDO : OGNI_FERMA);
}

async function guarda() {
    if (document.hidden) { clearTimeout(prossimo); prossimo = setTimeout(guarda, OGNI_LAVORANDO); return; }
    try { disegna(await chiedi(BASE)); } catch (errore) { dico(errore.message); }
}

async function avvia(voce) {
    try {
        const esito = await manda(`${BASE}/avvia`, { file_id: voce.file_id, chiave: voce.chiave });
        if (esito && esito.voci) disegna(esito); else await guarda();
    } catch (errore) { dico(errore.message); }
}

async function ferma() {
    try {
        const esito = await manda(`${BASE}/ferma`, {});
        if (esito && esito.voci) disegna(esito); else await guarda();
    } catch (errore) { dico(errore.message); }
}

async function copia() {
    const tasto = $("pv-copia-tasto");
    const testo = $("pv-dettagli");
    if (!testo.textContent) {
        try { await prendiIDettagli(); } catch (errore) { dico(errore.message); return; }
    }
    if (await copiaNegliAppunti(testo.textContent)) {
        tasto.textContent = "Copiato";
    } else {
        seleziona(testo);
        tasto.textContent = "Selezionato: premi Ctrl+C";
    }
    setTimeout(() => { tasto.textContent = "Copia i dettagli tecnici"; }, 2500);
}

$("pv-ferma").addEventListener("click", ferma);
$("pv-copia-tasto").addEventListener("click", copia);
document.addEventListener("visibilitychange", () => { if (!document.hidden) guarda(); });
guarda();
