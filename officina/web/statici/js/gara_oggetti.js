import { scriviAvanzamento, durata } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";
import { copiaNegliAppunti, seleziona } from "/statici/js/appunti.js";

const BASE = "/api/gara-oggetti";
const OGNI_LAVORANDO = 3000;
const OGNI_FERMA = 20000;
const $ = (id) => document.getElementById(id);
const FONTI = { pubbliche: "Pubbliche", galleria: "Galleria", video: "Video", decise: "Già decise" };

let stato = null;
let firmaRighe = "";
let firmaDettagli = "";
let prossimo = null;

function elemento(nome, testo, classe) {
    const fatto = document.createElement(nome);
    if (testo != null) fatto.textContent = testo;
    if (classe) fatto.className = classe;
    return fatto;
}

function numero(valore) {
    return valore == null ? "—" : String(valore).replace(".", ",");
}

function coppia(valori) {
    if (!valori) return "—";
    return `${valori[0]} con · ${valori[1]} senza`;
}

function dico(testo) {
    $("go-stato").textContent = testo || "";
}

function cellaClasse(voce) {
    const cella = elemento("td", null, "go-classe");
    const nome = voce.classe ? (voce.classe_nome || voce.classe) : "nessuna";
    const scritta = elemento("span", nome + (voce.classe && !voce.classe_scelta ? " (proposta)" : ""));
    cella.append(scritta);
    const scegli = elemento("span", null, "go-cerca-classe scegli-nodo");
    const campo = elemento("input", null, "campo bs-campo");
    campo.type = "text";
    campo.placeholder = "Cerca una classe…";
    campo.setAttribute("aria-label", "Cerca una classe di Open Images");
    campo.autocomplete = "off";
    campo.spellcheck = false;
    const trovati = elemento("div", null, "trovati");
    trovati.hidden = true;
    scegli.append(campo, trovati);
    let attesa = null;
    campo.addEventListener("input", () => {
        clearTimeout(attesa);
        attesa = setTimeout(async () => {
            trovati.replaceChildren();
            const testo = campo.value.trim();
            if (!testo) { trovati.hidden = true; return; }
            try {
                const esito = await chiedi(`${BASE}/classi?cerca=${encodeURIComponent(testo)}`);
                for (const classe of esito.classi) {
                    const tasto = elemento("button", classe.nome + (classe.riquadri ? "" : " (senza riquadri)"), "bs-tasto");
                    tasto.type = "button";
                    tasto.addEventListener("click", () => mettiClasse(voce.id, classe.etichetta));
                    trovati.append(tasto);
                }
                trovati.hidden = !esito.classi.length;
            } catch (errore) { dico(errore.message); }
        }, 200);
    });
    const nessuna = elemento("button", "Nessuna", "tasto-comando piccolo nudo");
    nessuna.type = "button";
    nessuna.addEventListener("click", () => mettiClasse(voce.id, ""));
    const sola = elemento("button", "Proposta", "tasto-comando piccolo nudo");
    sola.type = "button";
    sola.title = "Torna alla classe proposta dalle parole inglesi";
    sola.addEventListener("click", () => mettiClasse(voce.id, null));
    cella.append(document.createElement("br"), scegli, nessuna, sola);
    return cella;
}

function cellaPubbliche(voce) {
    if (!voce.classe) return elemento("td", "—", "numeri");
    if (voce.da_preparare) return elemento("td", "da preparare", "numeri tenue");
    const cella = elemento("td", coppia(voce.pubbliche), "numeri");
    if (voce.disponibili) cella.title = `Disponibili: ${voce.disponibili[0]} con, ${voce.disponibili[1]} senza`;
    return cella;
}

function cellaGalleria(voce) {
    const cella = elemento("td", coppia(voce.galleria), "numeri");
    const tante = (voce.galleria || [0, 0])[0] + (voce.galleria || [0, 0])[1] + (voce.video || [0, 0])[0] + (voce.video || [0, 0])[1];
    if (tante) {
        const togli = elemento("button", "Togli", "tasto-comando piccolo nudo");
        togli.type = "button";
        togli.title = "Toglie dalla gara le foto e i video scelti dalla Galleria per questo oggetto";
        togli.addEventListener("click", () => premi("galleria/togli", { oggetto: voce.id }));
        cella.append(" ", togli);
    }
    return cella;
}

function scriviRighe() {
    const corpo = $("go-righe");
    if (corpo.contains(document.activeElement) && document.activeElement.tagName === "INPUT" && document.activeElement.type === "text") return;
    const firma = JSON.stringify(stato.oggetti) + stato.sta_lavorando;
    if (firma === firmaRighe) return;
    firmaRighe = firma;
    corpo.replaceChildren();
    if (!stato.oggetti.length) {
        const riga = elemento("tr");
        const cella = elemento("td", "Non ci sono oggetti con la parola inglese: aggiungili in Oggetti.", "tenue");
        cella.colSpan = 8;
        riga.append(cella);
        corpo.append(riga);
        return;
    }
    for (const voce of stato.oggetti) {
        const riga = elemento("tr");
        const spunta = elemento("input");
        spunta.type = "checkbox";
        spunta.checked = voce.scelto;
        spunta.disabled = stato.sta_lavorando;
        spunta.dataset.oggetto = voce.id;
        spunta.setAttribute("aria-label", "In gara");
        spunta.addEventListener("change", scegli);
        const prima = elemento("td");
        prima.append(spunta);
        const nome = elemento("td");
        nome.append(elemento("b", (voce.lettera ? voce.lettera + " · " : "") + voce.nome), document.createElement("br"),
            elemento("span", voce.parole.join(", "), "tenue minuscolo"));
        riga.append(prima, nome, cellaClasse(voce), cellaPubbliche(voce), cellaGalleria(voce),
            elemento("td", coppia(voce.video), "numeri"), elemento("td", coppia(voce.decise), "numeri"),
            elemento("td", numero(voce.esempi_dei_figli), "numeri"));
        corpo.append(riga);
    }
}

function scriviStima() {
    const stima = stato.stima;
    $("go-peso-indici").textContent = numero(stato.peso_indici_gb);
    $("go-senza-elenco").hidden = Boolean(stato.indici_pronti);
    if (!stima) { $("go-stima").textContent = "—"; return; }
    if (!stima.passi) {
        $("go-stima").textContent = "Niente da fare: scegli gli oggetti e le loro foto.";
        return;
    }
    const velocita = stima.misurata ? "con la velocità misurata qui" : "con una velocità prevista, si corregge dopo i primi passi";
    let testo = `Circa ${durata(stima.secondi)} (${numero(stima.ore)} ore) · ${stima.passi} prove · da scaricare ${numero(stima.gb)} GB · ${velocita}.`;
    if (stima.troppo) testo += ` Più di ${stato.ore_al_massimo} ore: non parte. Togli qualche oggetto o qualche foto.`;
    $("go-stima").textContent = testo;
}

function scriviLavoro() {
    $("go-avvia").hidden = stato.sta_lavorando;
    $("go-prepara").hidden = stato.sta_lavorando;
    $("go-ferma").hidden = !stato.sta_lavorando;
    $("go-dove").hidden = !(stato.sta_lavorando && stato.dove);
    $("go-dove").textContent = stato.dove || "";
    const ultima = (stato.righe || []).slice(-1)[0] || "";
    const punto = stato.sta_lavorando && stato.unita === "byte" && stato.da_scaricare
        ? ` (${numero((stato.scaricati / 1e9).toFixed(2))} di ${numero((stato.da_scaricare / 1e9).toFixed(2))} GB)` : "";
    if (stato.guasto) dico(stato.guasto);
    else dico(ultima + punto);
    scriviAvanzamento($("go-avanza"), stato);
}

function trovati(voce) {
    if (!voce || voce.trovati_pct == null) return "—";
    return `${numero(voce.trovati_pct)}% (${voce.con})`;
}

function falsi(voce) {
    if (!voce || voce.falsi_pct == null) return "—";
    return `${numero(voce.falsi_pct)}% (${voce.senza})`;
}

function intestazione(tabella, nomi) {
    const testa = elemento("thead");
    const riga = elemento("tr");
    for (const nome of nomi) riga.append(elemento("th", nome));
    testa.append(riga);
    tabella.append(testa);
}

function scriviRisultati() {
    const tabella = $("go-tabella-risultati");
    const figli = $("go-tabella-figli");
    tabella.replaceChildren();
    figli.replaceChildren();
    const risultati = stato.risultati;
    if (!risultati || !risultati.tutto || !risultati.tutto.righe) {
        $("go-consigliata").textContent = "Ancora nessun risultato.";
    } else {
        const variante = document.querySelector("input[name=go-variante]:checked").value;
        const voce = risultati.tutto.varianti[variante];
        const consigliata = voce.consigliata;
        $("go-consigliata").textContent = consigliata == null
            ? "Soglia consigliata: non si può dire (servono foto senza l'oggetto)."
            : `Soglia consigliata: ${numero(consigliata)} (la più alta resa sui difficili con al massimo 5% di falsi). Oggi il programma usa 0,5.`;
        intestazione(tabella, ["Oggetto", "Fonte", "Soglia", "Trovati facili", "Trovati difficili", "Trovati molto difficili", "Falsi facili", "Falsi difficili"]);
        const corpo = elemento("tbody");
        const nomi = Object.fromEntries(stato.oggetti.map((o) => [String(o.id), o.nome]));
        for (const [oggetto, dati] of Object.entries(voce.oggetti)) {
            for (const [fonte, perSoglia] of Object.entries(dati.fonti)) {
                for (const [soglia, presenza] of Object.entries(perSoglia)) {
                    const riga = elemento("tr");
                    const segno = Number(soglia) === dati.consigliata ? " (sua)" : Number(soglia) === consigliata ? " (consigliata)" : "";
                    riga.append(elemento("td", `${risultati.lettere[oggetto] || "?"} · ${nomi[oggetto] || ""}`),
                        elemento("td", FONTI[fonte] || fonte), elemento("td", numero(soglia) + segno, "numeri"),
                        elemento("td", trovati(presenza.facili), "numeri"), elemento("td", trovati(presenza.difficili), "numeri"),
                        elemento("td", trovati(presenza["molto difficili"]), "numeri"),
                        elemento("td", falsi(presenza.facili), "numeri"), elemento("td", falsi(presenza.difficili), "numeri"));
                    corpo.append(riga);
                }
            }
        }
        const posto = risultati.tutto.posto_giusto[String(consigliata ?? 0.5)];
        if (posto && posto.tutti && posto.tutti.quante) {
            const riga = elemento("tr");
            const cella = elemento("td", `Posto giusto sulle pubbliche: facili ${numero(posto.facili?.giuste_pct)}% · difficili ${numero(posto.difficili?.giuste_pct)}%`, "tenue");
            cella.colSpan = 8;
            riga.append(cella);
            corpo.append(riga);
        }
        tabella.append(corpo);
    }
    const voci = Object.entries((risultati && risultati.figli) || {});
    if (!voci.length) return;
    intestazione(figli, ["Figli di", "Esempi", "Con quanti esempi", "Giusti", "Precisione", "Giusti sui difficili", "Basta da"]);
    const corpo = elemento("tbody");
    const nomi = Object.fromEntries(stato.oggetti.map((o) => [String(o.id), o.nome]));
    for (const [oggetto, voce] of voci) {
        const titolo = `${risultati.lettere[oggetto] || "?"} · ${nomi[oggetto] || ""}`;
        if (voce.motivo) {
            const riga = elemento("tr");
            riga.append(elemento("td", titolo), elemento("td", numero(voce.esempi), "numeri"));
            const cella = elemento("td", { pochi_figli: "servono esempi di almeno 2 figli", pochi_esempi: "troppo pochi esempi", senza_dinov3: "manca DINOv3", prova_illeggibile: "non riesco a leggere le foto di prova" }[voce.motivo] || voce.motivo, "tenue");
            cella.colSpan = 5;
            riga.append(cella);
            corpo.append(riga);
            continue;
        }
        for (const [quanti, punto] of Object.entries(voce.punti)) {
            const riga = elemento("tr");
            riga.append(elemento("td", titolo), elemento("td", numero(voce.esempi), "numeri"), elemento("td", quanti, "numeri"),
                elemento("td", `${numero(punto.giusti_pct)}%`, "numeri"), elemento("td", `${numero(punto.precisione_pct)}%`, "numeri"),
                elemento("td", `${numero(punto.difficili_giusti_pct)}%`, "numeri"), elemento("td", numero(voce.basta_da), "numeri"));
            corpo.append(riga);
        }
    }
    figli.append(corpo);
}

async function prendiIDettagli() {
    const esito = await chiedi(`${BASE}/dettagli`);
    $("go-dettagli").textContent = esito.testo;
    return esito.testo;
}

function disegna(nuovo) {
    stato = nuovo;
    scriviRighe();
    scriviStima();
    scriviLavoro();
    scriviRisultati();
    const firma = JSON.stringify([stato.risultati, stato.sta_lavorando, stato.guasto]);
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

async function premi(dove, dati = {}) {
    try {
        const esito = await manda(`${BASE}/${dove}`, dati);
        if (esito && esito.oggetti) disegna(esito); else await guarda();
    } catch (errore) { dico(errore.message); }
}

function scegli() {
    const scelti = [...document.querySelectorAll("#go-righe input[type=checkbox]:checked")].map((spunta) => Number(spunta.dataset.oggetto));
    premi("scegli", { oggetti: scelti });
}

function mettiClasse(oggetto, etichetta) {
    firmaRighe = "";
    document.activeElement?.blur?.();
    premi("classe", { oggetto, etichetta });
}

async function copia() {
    const tasto = $("go-copia-tasto");
    const testo = $("go-dettagli");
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

async function autori() {
    const dove = $("go-autori");
    if (dove.dataset.pronti) return;
    try {
        const esito = await chiedi(`${BASE}/autori`);
        dove.replaceChildren();
        if (!esito.autori.length) { dove.textContent = "Ancora nessuna foto scaricata."; return; }
        for (const [numero_, autore, pagina] of esito.autori) {
            const riga = elemento("div");
            const vai = elemento("a", autore || numero_);
            vai.href = pagina;
            vai.target = "_blank";
            vai.rel = "noopener noreferrer";
            riga.append(vai, elemento("span", ` · ${numero_}`, "tenue numeri"));
            dove.append(riga);
        }
        dove.dataset.pronti = "1";
    } catch (errore) { dove.textContent = errore.message; }
}

$("go-prepara").addEventListener("click", () => premi("prepara"));
$("go-avvia").addEventListener("click", () => premi("avvia"));
$("go-ferma").addEventListener("click", () => premi("ferma"));
$("go-copia-tasto").addEventListener("click", copia);
$("go-autori-tendina").addEventListener("toggle", (evento) => { if (evento.target.open) autori(); });
for (const scelta of document.querySelectorAll("input[name=go-variante]")) {
    scelta.addEventListener("change", () => { if (stato) scriviRisultati(); });
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) guarda(); });
guarda();
