import { durata, quando, scriviAvanzamento } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";
import { copiaNegliAppunti, seleziona } from "/statici/js/appunti.js";

const BASE = "/api/prova-sul-video";
const OGNI_LAVORANDO = 3000;
const OGNI_FERMA = 20000;
const $ = (id) => document.getElementById(id);
const NOMI = { lontane: "Memoria lunga", impara: "Impara mentre lavori", insieme: "Tutti e due" };
const NOMI_MISURE = { due_lati: "Dai due lati", futuro: "Guida dal futuro", lontane_futuro: "Memoria lunga e guida dal futuro insieme", insieme_e_lontane: "Insieme, contro la sola memoria lunga", insieme_e_futuro: "Insieme, contro la sola guida dal futuro", corretto: "Correttore dei bordi", tre: "Memoria lunga, guida dal futuro e correttore", tre_e_due: "Tutti e tre, contro i due senza correttore", prudente: "Correttore prudente, con memoria lunga e guida dal futuro", prudente_e_due: "Correttore prudente, contro i due aiuti senza", prudente_dentro: "Correttore prudente che avvisa SAM", dentro_e_due: "Correttore che avvisa SAM, contro i due aiuti senza", dentro_e_fuori: "Correttore che avvisa SAM, contro quello che non avvisa", pulita: "Memoria pulita (tolta)", tutte: "Tutte e tre (tolta)" };
const MOTIVI = {
    batte: "fa meglio di oggi",
    non_batte_sul_totale: "in tutto non fa meglio di oggi",
    non_batte_sui_difficili: "sui difficili non fa meglio di oggi",
    non_batte_sulle_lontane: "lontano dalle tue sagome non fa meglio di oggi",
    nessun_difficile: "fra le risposte nascoste non ci sono fotogrammi difficili",
    nessuna_lontana: "fra le risposte nascoste nessuna è lontana dalle tue sagome tenute",
    niente_da_provare: "non c'era niente da provare",
};
const PRIMA = { due_lati: "Solo in avanti", insieme_e_lontane: "Memoria lunga", insieme_e_futuro: "Guida dal futuro", tre_e_due: "Senza correttore", prudente_e_due: "Senza correttore", dentro_e_due: "Senza correttore", dentro_e_fuori: "Senza avviso" };
const MOTIVI_MISURE = {
    ...MOTIVI,
    batte: "fa meglio",
    non_batte_sul_totale: "in tutto non fa meglio",
    non_batte_sui_difficili: "sui difficili non fa meglio",
    non_batte_sulle_lontane: "lontano dalle tue sagome non fa meglio",
};
const GRUPPI = [["totale", "In tutto"], ["difficili", "Sui difficili"], ["vicine", "Vicine"], ["lontane", "Lontane"]];

let stato = null;
let firmaDettagli = "";
let prossimo = null;
let firmaRighe = "";
const scelti = new Set();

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

const chiaveDi = (voce) => `${voce.file_id}:${voce.chiave}`;

function fermeAdesso() {
    return stato.coda.ferme || [];
}

function siPuoScegliere(voce) {
    const chiave = chiaveDi(voce);
    return stato.coda.adesso !== chiave && !stato.coda.attesa.includes(chiave);
}

function comeVa(voce) {
    const chiave = chiaveDi(voce);
    if (stato.coda.adesso === chiave) return "In prova adesso.";
    const posto = stato.coda.attesa.indexOf(chiave);
    if (posto >= 0) return posto === 0 ? "In coda: è la prossima." : `In coda: ne ha ${posto} davanti.`;
    if (fermeAdesso().includes(chiave)) return "In fila, ferma.";
    if (stato.coda.guasti[chiave]) return `Non riuscita: ${stato.coda.guasti[chiave]}`;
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

function scriviScelti() {
    const libere = stato.voci.filter(siPuoScegliere);
    const quante = libere.filter((voce) => scelti.has(chiaveDi(voce))).length;
    $("pv-in-coda").disabled = !quante;
    $("pv-in-coda").textContent = quante ? `Metti in coda (${quante})` : "Metti in coda";
    $("pv-tutti").disabled = !libere.length;
    $("pv-tutti").checked = Boolean(quante) && quante === libere.length;
    $("pv-tutti").indeterminate = quante > 0 && quante < libere.length;
}

function casella(voce, nome) {
    const chiave = chiaveDi(voce);
    const segno = elemento("input");
    segno.type = "checkbox";
    segno.disabled = !siPuoScegliere(voce);
    segno.checked = !segno.disabled && scelti.has(chiave);
    segno.setAttribute("aria-label", `Scegli: video ${voce.numero}, ${nome}`);
    segno.addEventListener("change", () => {
        if (segno.checked) scelti.add(chiave); else scelti.delete(chiave);
        scriviScelti();
    });
    const cella = elemento("td");
    cella.append(segno);
    return cella;
}

function scriviRighe() {
    const firma = JSON.stringify([stato.voci, stato.coda]);
    if (firma === firmaRighe) return;
    firmaRighe = firma;
    const corpo = $("pv-righe");
    corpo.replaceChildren();
    if (!stato.voci.length) {
        const riga = elemento("tr");
        const cella = elemento("td", "Nessun video con almeno 2 sagome tue dello stesso nodo o oggetto.", "tenue");
        cella.colSpan = 6;
        riga.append(cella);
        corpo.append(riga);
        return;
    }
    for (const voce of stato.voci) {
        const riga = elemento("tr");
        const chiave = chiaveDi(voce);
        const nome = voce.nome || (voce.oggetto ? "Oggetto" : "Nodo");
        const cella = elemento("td");
        if (stato.coda.attesa.includes(chiave) || fermeAdesso().includes(chiave)) {
            const tasto = elemento("button", "Togli", "tasto-comando piccolo nudo");
            tasto.type = "button";
            tasto.title = "Togli dalla coda";
            tasto.addEventListener("click", () => premi("togli", { file_id: voce.file_id, chiave: voce.chiave }));
            cella.append(tasto);
        }
        const guasta = Boolean(stato.coda.guasti[chiave]) && siPuoScegliere(voce);
        const accesa = !guasta && voce.esito && Object.values(voce.esito.accesi || {}).some(Boolean);
        riga.append(casella(voce, nome), elemento("td", `Video ${voce.numero}`), elemento("td", nome),
            elemento("td", String(voce.quante), "numeri"),
            elemento("td", comeVa(voce), "pv-come" + (guasta ? " pv-guasto" : accesa ? " pv-acceso" : "")), cella);
        corpo.append(riga);
    }
}

function scriviLavoro() {
    const ferme = stato.sta_lavorando ? 0 : fermeAdesso().length;
    $("pv-ferma").hidden = !stato.sta_lavorando;
    $("pv-riprendi").hidden = !ferme;
    $("pv-riprendi").textContent = `Riprendi (${ferme})`;
    $("pv-svuota").hidden = !ferme;
    $("pv-dove").hidden = !(stato.sta_lavorando && (stato.dove || stato.coda.totale > 1));
    const tante = stato.coda.totale > 1 ? `Prova ${stato.coda.numero} di ${stato.coda.totale} · ` : "";
    const fine = stato.coda.manca == null ? "" : ` · tutta la coda finisce ${quando(stato.coda.manca)} (circa ${durata(stato.coda.manca)})`;
    $("pv-dove").textContent = tante + (stato.dove || "") + fine;
    const ultima = (stato.righe || []).slice(-1)[0] || "";
    dico(stato.sta_lavorando ? ultima : stato.guasto || ultima);
    scriviAvanzamento($("pv-avanza"), stato);
}

function tabellaDi(nuovo, dati, prima = "Come oggi") {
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
        for (const [come, titolo] of [["parola", prima], ["imparato", nuovo]]) {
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

function scriviMisure(dove, esito) {
    const misure = Object.entries(esito.misure || {});
    dove.append(elemento("h4", "I confronti di SAM"));
    if (!misure.length) {
        dove.append(elemento("p", "Questa prova è di prima dei confronti: rifalla per averli.", "ds tenue"));
        return;
    }
    if (!esito.misure.lontane_futuro) dove.append(elemento("p", "Qui manca «Memoria lunga e guida dal futuro insieme»: rifai la prova per averla.", "ds tenue"));
    else if (!esito.misure.prudente_dentro) dove.append(elemento("p", "Qui manca «Correttore prudente che avvisa SAM»: rifai la prova per averlo. I modi già misurati non si rifanno.", "ds tenue"));
    for (const [cosa, dati] of misure) {
        const nome = NOMI_MISURE[cosa] || cosa;
        const corto = cosa.startsWith("insieme_e_") ? "Insieme" : cosa.startsWith("tre") ? "Tutti e tre" : cosa.startsWith("prudente") || cosa.startsWith("dentro") ? "Prudente" : nome;
        dove.append(elemento("p", `${nome}: ${MOTIVI_MISURE[dati.motivo] || dati.motivo}.`, "ds"), tabellaDi(corto, dati, esito.misure.lontane_futuro ? PRIMA[cosa] : "Solo in avanti"));
    }
}

const NOMI_CAUSA = { lontane_futuro: "Sagome di adesso", futuro: "Sagome di adesso", doppie: "Il doppio, a distanza uguale", scelte: "Il doppio, dove SAM è incerto", quadruple: "Ancora di più" };

function tabellaSemplice(testate, righe) {
    const scatola = elemento("div", null, "riquadro");
    const tabella = elemento("table", null, "tabella pv-tabella");
    const testa = elemento("thead");
    const prima = elemento("tr");
    for (const nome of testate) prima.append(elemento("th", nome));
    testa.append(prima);
    const corpo = elemento("tbody");
    for (const celle of righe) {
        const riga = elemento("tr");
        celle.forEach((cella, posto) => riga.append(elemento("td", String(cella), posto ? "numeri" : "")));
        corpo.append(riga);
    }
    tabella.append(testa, corpo);
    scatola.append(tabella);
    return scatola;
}

const NOMI_DI_CHI = { tue: "Fatte da te", sam: "Fatte da SAM e controllate" };

function scriviDiChi(dove, causa) {
    const diChi = causa.di_chi;
    const conti = diChi && (diChi.modi || {})[causa.modo];
    if (!conti) return;
    dove.append(elemento("p", "Quanto sbaglia sulle tue sagome e su quelle di SAM:", "ds"), tabellaSemplice(["", "Sagome", "Di troppo", "Manca", "Persi"],
        Object.keys(NOMI_DI_CHI).filter((chi) => conti[chi]).map((chi) => [NOMI_DI_CHI[chi], conti[chi].con, percento(conti[chi].troppo), percento(conti[chi].manca), conti[chi].persi])));
    const strette = (diChi.contro || {}).strette || [];
    if (strette.length) {
        dove.append(elemento("p", "Qui le tue sono più piccole di quelle di SAM lì vicino:", "ds"), tabellaSemplice(["Fotogrammi", "Più piccole"],
            strette.map(([da, a, , quanto]) => [da === a ? da + 1 : `${da + 1}-${a + 1}`, percento(1 - quanto)])));
    }
}

function scriviLaCausa(dove, esito) {
    const causa = esito.causa;
    dove.append(elemento("h4", "Da dove viene l'errore"));
    if (!causa) {
        dove.append(elemento("p", "Rifai la prova per saperlo. I modi già misurati non si rifanno.", "ds tenue"));
        return;
    }
    if (causa.non_serve) {
        dove.append(elemento("p", "Con i due aiuti l'errore è già basso.", "ds"));
        return;
    }
    scriviDiChi(dove, causa);
    const confronto = Object.keys(NOMI_CAUSA).filter((nome) => (causa.confronto || {})[nome]).map((nome) => [nome, causa.confronto[nome]]);
    if (confronto.length) {
        dove.append(elemento("p", "Se disegni più sagome:", "ds"), tabellaSemplice(["", "Sagome", "Di troppo", "Manca", "Persi"],
            confronto.map(([nome, numeri]) => [NOMI_CAUSA[nome], ((causa.prove || {})[nome] || {}).tenute || esito.tenute, percento(numeri.troppo), percento(numeri.manca), numeri.persi])));
    }
    if ((causa.peggiori || []).length) {
        dove.append(elemento("p", "I fotogrammi dove SAM sbaglia di più:", "ds"), tabellaSemplice(["Fotogramma", "Di troppo", "Manca"],
            causa.peggiori.map(([fotogramma, troppo, manca]) => [fotogramma + 1, percento(troppo), percento(manca)])));
    }
    if (causa.salti && causa.salti.salti) {
        dove.append(elemento("p", "Qui la tua sagoma cambia di colpo rispetto a quella accanto:", "ds"), tabellaSemplice(["Fotogramma", "Cambio"],
            causa.salti.dove.map(([fotogramma, area]) => [fotogramma + 1, percento(area)])));
    }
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
            dove.append(elemento("p", `${NOMI[cosa]}: ${MOTIVI[dati.motivo] || dati.motivo}.`, "ds"), tabellaDi(NOMI[cosa], dati));
        }
        scriviLaCausa(dove, voce.esito);
        scriviMisure(dove, voce.esito);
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
    scriviScelti();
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
    try {
        disegna(await chiedi(BASE));
    } catch (errore) {
        dico(errore.message);
        clearTimeout(prossimo);
        prossimo = setTimeout(guarda, OGNI_LAVORANDO * 2);
    }
}

async function premi(dove, dati) {
    try {
        const esito = await manda(`${BASE}/${dove}`, dati);
        if (esito && esito.voci) disegna(esito); else await guarda();
        return true;
    } catch (errore) {
        dico(errore.message);
        return false;
    }
}

async function riprendi() {
    const voci = fermeAdesso().map((chiave) => {
        const [file, cosa] = chiave.split(":").map(Number);
        return { file_id: file, chiave: cosa };
    });
    if (!voci.length) return;
    $("pv-riprendi").disabled = true;
    await premi("avvia", { voci });
    $("pv-riprendi").disabled = false;
}

async function mettiInCoda() {
    const voci = stato.voci.filter((voce) => siPuoScegliere(voce) && scelti.has(chiaveDi(voce)))
        .map((voce) => ({ file_id: voce.file_id, chiave: voce.chiave }));
    if (!voci.length) return;
    $("pv-in-coda").disabled = true;
    if (await premi("avvia", { voci })) {
        scelti.clear();
        firmaRighe = "";
        scriviRighe();
    }
    scriviScelti();
}

function scegliTutti() {
    const tutti = $("pv-tutti").checked;
    scelti.clear();
    if (tutti) stato.voci.filter(siPuoScegliere).forEach((voce) => scelti.add(chiaveDi(voce)));
    firmaRighe = "";
    scriviRighe();
    scriviScelti();
}

async function copia() {
    const tasto = $("pv-copia-tasto");
    const testo = $("pv-dettagli");
    try { await prendiIDettagli(); } catch (errore) { dico(errore.message); return; }
    if (await copiaNegliAppunti(testo.textContent)) {
        tasto.textContent = "Copiato";
    } else {
        seleziona(testo);
        tasto.textContent = "Selezionato: premi Ctrl+C";
    }
    setTimeout(() => { tasto.textContent = "Copia i dettagli tecnici"; }, 2500);
}

$("pv-ferma").addEventListener("click", () => premi("ferma", {}));
$("pv-riprendi").addEventListener("click", riprendi);
$("pv-svuota").addEventListener("click", () => premi("svuota", {}));
$("pv-in-coda").addEventListener("click", mettiInCoda);
$("pv-tutti").addEventListener("change", scegliTutti);
$("pv-copia-tasto").addEventListener("click", copia);
document.addEventListener("visibilitychange", () => { if (!document.hidden) guarda(); });
guarda();
