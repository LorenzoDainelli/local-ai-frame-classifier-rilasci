import { scriviAvanzamento } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";
import { copiaNegliAppunti, seleziona } from "/statici/js/appunti.js";

const BASE = "/api/prova-oggetti-imparati";
const OGNI_LAVORANDO = 3000;
const OGNI_FERMA = 20000;
const $ = (id) => document.getElementById(id);
const MOTIVI = {
    batte: "Acceso: fa meglio della sola parola.",
    non_batte_sul_totale: "Spento: in tutto non fa meglio della sola parola.",
    non_batte_sui_difficili: "Spento: sui difficili non fa meglio della sola parola.",
    nessun_difficile: "Spento: nei video non ci sono fotogrammi difficili su cui provarlo.",
    niente_da_provare: "Spento: non c'era niente da provare.",
    pochi_esempi: "Spento: le sagome non bastano per imparare.",
};
const GRUPPI = [["totale", "In tutto"], ["difficili", "Sui difficili"]];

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
    $("oi-stato").textContent = testo || "";
}

function comeVa(voce) {
    if (!voce.si_puo) {
        if (voce.video < stato.minimo_video) return `Servono le sagome di almeno ${stato.minimo_video} video diversi.`;
        return "Servono più sagome.";
    }
    if (voce.cambiate) return "Le sagome sono cambiate: si spegne e si rimisura.";
    if (!voce.misura) return "Ancora da provare.";
    return MOTIVI[voce.misura.motivo] || "Spento.";
}

function scriviRighe() {
    const corpo = $("oi-righe");
    corpo.replaceChildren();
    if (!stato.oggetti.length) {
        const riga = elemento("tr");
        const cella = elemento("td", "Nessun oggetto con la parola inglese.", "tenue");
        cella.colSpan = 6;
        riga.append(cella);
        corpo.append(riga);
        return;
    }
    for (const voce of stato.oggetti) {
        const riga = elemento("tr");
        const come = elemento("td", comeVa(voce), "oi-come" + (voce.acceso ? " oi-acceso" : ""));
        riga.append(elemento("td", voce.nome), elemento("td", String(voce.video), "numeri"),
            elemento("td", String(voce.sagome), "numeri"), elemento("td", String(voce.assenti), "numeri"),
            elemento("td", String(voce.non_buone), "numeri"), come);
        corpo.append(riga);
    }
}

function scriviLavoro() {
    $("oi-avvia").hidden = stato.sta_lavorando;
    $("oi-ferma").hidden = !stato.sta_lavorando;
    $("oi-avvia").disabled = !stato.oggetti.some((voce) => voce.si_puo);
    $("oi-dove").hidden = !(stato.sta_lavorando && stato.dove);
    $("oi-dove").textContent = stato.dove || "";
    const ultima = (stato.righe || []).slice(-1)[0] || "";
    dico(stato.guasto || ultima);
    scriviAvanzamento($("oi-avanza"), stato);
}

function tabellaDi(voce) {
    const scatola = elemento("div", null, "riquadro");
    const tabella = elemento("table", null, "tabella oi-tabella");
    const testa = elemento("thead");
    const intestazione = elemento("tr");
    for (const nome of ["", "Come", "Sovrapposizione", "Trovati", "Persi", "Inventati"]) intestazione.append(elemento("th", nome));
    testa.append(intestazione);
    const corpo = elemento("tbody");
    for (const [chiave, nome] of GRUPPI) {
        const gruppo = voce.misura.conti[chiave];
        if (!gruppo) continue;
        for (const [come, titolo] of [["parola", "Sola parola"], ["imparato", "Parola + imparato"]]) {
            const dati = gruppo[come];
            const riga = elemento("tr");
            riga.append(elemento("td", come === "parola" ? nome : ""), elemento("td", titolo),
                elemento("td", percento(dati.iou), "numeri"),
                elemento("td", `${dati.trovati} di ${dati.con}`, "numeri"),
                elemento("td", String(dati.persi), "numeri"),
                elemento("td", `${dati.inventati} di ${dati.senza}`, "numeri"));
            corpo.append(riga);
        }
    }
    tabella.append(testa, corpo);
    scatola.append(tabella);
    return scatola;
}

function scriviRisultati() {
    const dove = $("oi-tabelle");
    dove.replaceChildren();
    const misurati = stato.oggetti.filter((voce) => voce.misura && voce.misura.conti);
    if (!misurati.length) {
        dove.append(elemento("p", "Ancora nessun risultato.", "ds tenue"));
        return;
    }
    for (const voce of misurati) {
        dove.append(elemento("h3", voce.nome), elemento("p", MOTIVI[voce.misura.motivo] || "", "ds"), tabellaDi(voce));
    }
}

async function prendiIDettagli() {
    const esito = await chiedi(`${BASE}/dettagli`);
    $("oi-dettagli").textContent = esito.testo;
    return esito.testo;
}

function disegna(nuovo) {
    stato = nuovo;
    scriviRighe();
    scriviLavoro();
    scriviRisultati();
    const firma = JSON.stringify([stato.oggetti, stato.sta_lavorando, stato.guasto]);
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

async function premi(dove) {
    try {
        const esito = await manda(`${BASE}/${dove}`, {});
        if (esito && esito.oggetti) disegna(esito); else await guarda();
    } catch (errore) { dico(errore.message); }
}

async function copia() {
    const tasto = $("oi-copia-tasto");
    const testo = $("oi-dettagli");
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

$("oi-avvia").addEventListener("click", () => premi("avvia"));
$("oi-ferma").addEventListener("click", () => premi("ferma"));
$("oi-copia-tasto").addEventListener("click", copia);
document.addEventListener("visibilitychange", () => { if (!document.hidden) guarda(); });
guarda();
