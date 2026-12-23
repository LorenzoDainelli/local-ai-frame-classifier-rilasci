import { chiedi, leggiDatiIncorporati, manda, mandaModulo, numeroAParole, quandoSiFerma, scattiAParole, siStaScrivendo } from "/statici/js/comune.js";
import { $, SEPARATORE, avvisa, comeTornato, crea, esitoArrivato, giornoAParole, indiceDeiLuoghi, nomeCompleto, periodoBreve, semplice } from "/statici/js/luoghi_comune.js";
import { scegliIlLuogo } from "/statici/js/luoghi_scelta.js";
import { e as tastoDi, usaZona } from "/statici/js/tasti.js";

usaZona("luoghi");

const vecchio = /^#luogo-(\d+)$/.exec(window.location.hash || "");
if (vecchio) window.location.replace(`/luoghi/${vecchio[1]}`);

const CHIAVE_VISTA = "officina.luoghi.vista";
const CHIAVE_ORDINE = "officina.luoghi.ordine";

const iniziali = leggiDatiIncorporati("lu-dati") || {};
let luoghi = iniziali.luoghi || [];
let perId = new Map();
let luogoScritto = () => undefined;
let filtro = "tutti";
let ordine = leggi(CHIAVE_ORDINE, "albero");

function leggi(chiave, predefinito) {
    try { return window.localStorage.getItem(chiave) || predefinito; } catch (errore) { return predefinito; }
}

function scrivi(chiave, valore) {
    try { window.localStorage.setItem(chiave, valore); } catch (errore) {  }
}

async function annulla(mossa, tasto) {
    if (tasto) tasto.disabled = true;
    try {
        const esito = await mandaModulo("/api/luoghi/annulla", { mossa });
        avvisa(comeTornato(esito));
        await ricarica();
        caricaLeGiornate(false);
    } catch (errore) {
        avvisa(errore.message || "Non sono riuscito ad annullare.", true);
        if (tasto) tasto.disabled = false;
    }
}

$("lu-esito").addEventListener("click", (evento) => {
    const tasto = evento.target.closest("[data-annulla]");
    if (tasto) annulla(Number(tasto.dataset.annulla), tasto);
});

function indicizza() {
    ({ perId, luogoScritto } = indiceDeiLuoghi(luoghi));
}

function aggiornaIConti(conti) {
    if (!conti) return;
    for (const elemento of document.querySelectorAll("[data-conto]")) {
        const valore = conti[elemento.dataset.conto];
        if (valore !== undefined) elemento.textContent = numeroAParole(valore);
    }
}

function passaIlFiltro(voce) {
    if (filtro === "senza-gps") return !voce.coordinate;
    if (filtro === "vuoti") return voce.scatti === 0;
    return true;
}

function daMostrare() {
    const parole = semplice($("lu-cerca").value).split(/\s+/).filter(Boolean);
    const cerca = parole.length > 0;
    let elenco = luoghi.filter((voce) => passaIlFiltro(voce)
        && parole.every((parola) => semplice(nomeCompleto(voce)).includes(parola)));
    const piatto = cerca || filtro !== "tutti" || ordine !== "albero";
    if (!piatto) return { elenco: elenco.filter((voce) => voce.genitore === null || voce.genitore === undefined), piatto };
    const confronti = {
        albero: (a, b) => nomeCompleto(a).localeCompare(nomeCompleto(b), "it"),
        scatti: (a, b) => b.scatti - a.scatti || a.nome.localeCompare(b.nome, "it"),
        nome: (a, b) => a.nome.localeCompare(b.nome, "it") || a.percorso.localeCompare(b.percorso, "it"),
        recenti: (a, b) => (b.al || "").localeCompare(a.al || "") || b.scatti - a.scatti,
        vecchi: (a, b) => ((a.dal || "9999").localeCompare(b.dal || "9999")) || b.scatti - a.scatti,
    };
    if (confronti[ordine]) elenco = [...elenco].sort(confronti[ordine]);
    return { elenco, piatto };
}

function tessera(voce, piatto) {
    const scheda = crea("a", "lu-tessera");
    scheda.href = `/luoghi/${Number(voce.id)}`;
    scheda.dataset.id = String(voce.id);
    const foto = crea("span", "lu-tessera-foto");
    if (voce.copertina) {
        const immagine = document.createElement("img");
        immagine.src = `/miniatura/${Number(voce.copertina)}`;
        immagine.alt = "";
        immagine.loading = "lazy";
        immagine.decoding = "async";
        foto.append(immagine);
    } else {
        foto.append(document.getElementById("lu-segno-luogo").content.cloneNode(true));
    }
    const testo = crea("span", "lu-tessera-testo");
    testo.append(crea("b", "", voce.nome));
    if (piatto && voce.percorso) testo.append(crea("span", "minuscolo tenue", voce.percorso));
    else if (voce.figli) testo.append(crea("span", "minuscolo tenue", `${voce.figli} ${voce.figli === 1 ? "luogo" : "luoghi"} dentro`));
    const conti = crea("span", "lu-tessera-conti minuscolo tenue");
    conti.append(crea("span", voce.scatti ? "numeri" : "numeri tenue", `${numeroAParole(voce.scatti)} ${voce.scatti === 1 ? "scatto" : "scatti"}`));
    const quando = periodoBreve(voce);
    if (quando) conti.append(crea("span", "numeri", quando));
    if (!voce.coordinate) {
        const senza = crea("span", "bollino attenzione lu-gps", "senza GPS");
        senza.title = "Senza coordinate";
        conti.append(senza);
    }
    testo.append(conti);
    scheda.append(foto, testo);
    return scheda;
}

function disegnaLElenco() {
    const { elenco, piatto } = daMostrare();
    const frammento = document.createDocumentFragment();
    for (const voce of elenco) frammento.append(tessera(voce, piatto));
    $("lu-elenco").replaceChildren(frammento);
    const vuoto = $("lu-vuoto");
    if (!luoghi.length) {
        vuoto.textContent = "Nessun luogo, ancora. Premi «Nuovo luogo» per cominciare, oppure trasforma un albero che hai già.";
    } else if (!elenco.length) {
        vuoto.textContent = $("lu-cerca").value.trim()
            ? `Nessun luogo si chiama «${$("lu-cerca").value.trim()}».`
            : "Nessun luogo in questo gruppo.";
    }
    vuoto.hidden = elenco.length > 0;
}

async function ricarica() {
    try {
        const dati = await chiedi("/api/luoghi/elenco");
        luoghi = dati.luoghi || [];
        aggiornaIConti(dati.conti);
    } catch (errore) {
        avvisa(errore.message, true);
        return;
    }
    indicizza();
    disegnaLElenco();
    document.dispatchEvent(new CustomEvent("luoghi-cambiati"));
}

$("lu-cerca").addEventListener("input", quandoSiFerma(disegnaLElenco, 80));
$("lu-cerca").addEventListener("keydown", (evento) => {
    if (evento.key === "Enter") {
        const primo = $("lu-elenco").querySelector(".lu-tessera");
        if (primo) window.location.href = primo.href;
    }
    if (evento.key === "Escape") { $("lu-cerca").value = ""; disegnaLElenco(); }
});
$("lu-ordine").value = ordine;
$("lu-ordine").addEventListener("change", () => {
    ordine = $("lu-ordine").value;
    scrivi(CHIAVE_ORDINE, ordine);
    disegnaLElenco();
});
for (const bottone of document.querySelectorAll("[data-filtro]")) {
    bottone.addEventListener("click", () => {
        filtro = bottone.dataset.filtro;
        for (const altro of document.querySelectorAll("[data-filtro]")) {
            altro.setAttribute("aria-pressed", altro === bottone ? "true" : "false");
        }
        disegnaLElenco();
    });
}

const nuovo = $("lu-nuovo");
$("lu-apri-nuovo").addEventListener("click", () => {
    nuovo.hidden = !nuovo.hidden;
    if (!nuovo.hidden) {
        mostra("lista");
        nuovo.elements.nome.focus();
    }
});
nuovo.querySelector("[data-chiudi]").addEventListener("click", () => { nuovo.hidden = true; });
nuovo.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const dentro = nuovo.elements.dentro.value.trim() ? luogoScritto(nuovo.elements.dentro.value) : null;
    if (dentro === undefined) { avvisa("Non trovo il luogo che lo contiene: sceglilo dall'elenco che compare mentre scrivi.", true); return; }
    try {
        const fatto = await mandaModulo("/api/luoghi/crea", { nome: nuovo.elements.nome.value, genitore_id: dentro || "" });
        nuovo.elements.nome.value = "";
        nuovo.elements.dentro.value = "";
        nuovo.hidden = true;
        avvisa(`Aggiunto «${fatto.nome}».`);
        await ricarica();
    } catch (errore) {
        avvisa(errore.message, true);
    }
});

document.addEventListener("keydown", (evento) => {
    if (siStaScrivendo(evento.target)) return;
    if (tastoDi(evento, "luoghi.cerca")) { evento.preventDefault(); $("lu-cerca").focus(); }
});

const bottoni = [...document.querySelectorAll("[data-vista]")];
const viste = [...document.querySelectorAll("[data-vista-di]")];
let alberoCambiato = false;
document.addEventListener("albero-cambiato", () => { alberoCambiato = true; });

function mostra(quale) {
    bottoni.forEach((bottone) => bottone.setAttribute("aria-pressed", bottone.dataset.vista === quale ? "true" : "false"));
    viste.forEach((vista) => { vista.hidden = vista.dataset.vistaDi !== quale; });
    document.querySelector(".lu-barra").hidden = quale === "albero";
    if (quale === "albero") $("lu-nuovo").hidden = true;
    if (quale === "albero") document.dispatchEvent(new CustomEvent("albero-aperto"));
    if (quale === "lista" && alberoCambiato) { alberoCambiato = false; ricarica(); }
}

bottoni.forEach((bottone) => bottone.addEventListener("click", () => {
    mostra(bottone.dataset.vista);
    scrivi(CHIAVE_VISTA, bottone.dataset.vista);
}));

const giornate = $("lu-giornate");
let giaGiornate = 0;

function giornata(voce) {
    const carta = crea("article", "lu-giornata");
    carta.dataset.giorno = voce.giorno || "";
    const testa = crea("div", "lu-giornata-testa");
    const titolo = crea("div", "");
    titolo.append(crea("b", "", voce.giorno ? giornoAParole(voce.giorno, true) : "Senza data"));
    const dettagli = [scattiAParole(voce.quanti)];
    if (voce.col_gps) dettagli.push(`${numeroAParole(voce.col_gps)} col GPS`);
    titolo.append(crea("span", "minuscolo tenue", dettagli.join(" · ")));
    testa.append(titolo);
    const destra = crea("div", "lu-giornata-destra");
    if (voce.giorno) {
        const apri = crea("a", "tasto-comando nudo piccolo", "Apri la giornata");
        apri.href = `/?dal=${voce.giorno}&al=${voce.giorno}`;
        destra.append(apri);
    }
    const prendi = crea("label", "lu-prendi minuscolo");
    const spunta = document.createElement("input");
    spunta.type = "checkbox";
    spunta.dataset.prendi = "1";
    spunta.setAttribute("aria-label", `Scegli ${voce.giorno ? giornoAParole(voce.giorno, true) : "gli scatti senza data"} insieme ad altre giornate`);
    prendi.append(spunta, document.createTextNode("Scegli"));
    prendi.title = "Spunta più giornate fatte nello stesso posto e dai il luogo a tutte in un colpo";
    destra.append(prendi);
    testa.append(destra);
    carta.append(testa);

    const foto = crea("div", "lu-giornata-foto");
    for (const scatto of voce.foto) {
        const bottone = crea("button", "lu-giornata-scatto");
        bottone.type = "button";
        bottone.dataset.scatto = String(scatto.scatto_id);
        bottone.setAttribute("aria-pressed", "true");
        bottone.title = "Clicca per lasciarlo fuori";
        const immagine = document.createElement("img");
        immagine.src = `/miniatura/${Number(scatto.file_id)}`;
        immagine.alt = "";
        immagine.loading = "lazy";
        bottone.append(immagine);
        foto.append(bottone);
    }
    if (voce.quanti > voce.foto.length) {
        foto.append(crea("span", "lu-giornata-altre minuscolo tenue numeri", `+${numeroAParole(voce.quanti - voce.foto.length)}`));
    }
    carta.append(foto);

    const scelte = crea("form", "lu-giornata-scelte");
    if (voce.proposta) {
        const proposta = crea("div", "lu-proposta");
        const nome = voce.proposta.percorso ? `${voce.proposta.percorso}${SEPARATORE}${voce.proposta.nome}` : voce.proposta.nome;
        const parole = crea("span", "piccolo");
        parole.append("Forse ", crea("b", "", nome));
        proposta.append(parole, crea("span", "minuscolo tenue", voce.proposta.perche));
        const si = crea("button", "tasto-comando accento piccolo", "Sì, mettili lì");
        si.type = "button";
        si.dataset.metti = String(voce.proposta.posto_id);
        proposta.append(si);
        scelte.append(proposta);
    }
    const riga = crea("div", "lu-giornata-riga");
    const campo = document.createElement("input");
    campo.className = "campo";
    campo.name = "luogo";
    campo.autocomplete = "off";
    campo.setAttribute("role", "combobox");
    campo.dataset.scegliLuogo = "1";
    campo.placeholder = voce.proposta ? "Oppure scegli un altro luogo" : "Clicca e scegli il luogo";
    campo.setAttribute("aria-label", "Il luogo di questa giornata");
    const metti = crea("button", "tasto-comando piccolo", "Metti");
    metti.type = "submit";
    const nonSo = crea("button", "tasto-comando nudo piccolo", "Non so dove");
    nonSo.type = "button";
    nonSo.dataset.nonSo = "1";
    riga.append(campo, metti, nonSo);
    scelte.append(riga);
    carta.append(scelte);
    return carta;
}

function soloScelti(carta) {
    const tutte = [...carta.querySelectorAll("[data-scatto]")];
    const tolti = tutte.filter((b) => b.getAttribute("aria-pressed") === "false");
    if (!tolti.length) return "";
    if (tolti.length === tutte.length) return null;
    return tutte.filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.dataset.scatto).join(",");
}

async function sistemaLaGiornata(carta, campi) {
    const quanti = carta.querySelectorAll("[data-scatto]").length;
    const solo = soloScelti(carta);
    if (solo === null) { avvisa("Hai lasciato fuori tutti gli scatti: riaccendine almeno uno.", true); return; }
    const conteggio = Number(carta.dataset.quanti || quanti);
    for (const tasto of carta.querySelectorAll("button")) tasto.disabled = true;
    try {
        const esito = await mandaModulo("/api/luoghi/giornata", { giorno: carta.dataset.giorno, solo, ...campi });
        const resta = solo ? conteggio - esito.messi : 0;
        avvisa(campi.non_so ? `${scattiAParole(esito.messi)} segnati «Non so dove».` : `${scattiAParole(esito.messi)} messi in «${perId.get(Number(campi.posto_id))?.nome || "quel luogo"}».`, false, esito.mossa);
        if (resta > 0) await caricaLeGiornate(false);
        else {
            carta.classList.add("fatta");
            setTimeout(() => carta.remove(), 220);
            giaGiornate = Math.max(0, giaGiornate - 1);
        }
        await ricarica();
        if (!giornate.querySelector(".lu-giornata:not(.fatta)")) caricaLeGiornate(false);
    } catch (errore) {
        avvisa(errore.message, true);
        for (const tasto of carta.querySelectorAll("button")) tasto.disabled = false;
    }
}

giornate.addEventListener("click", (evento) => {
    const carta = evento.target.closest(".lu-giornata");
    if (!carta) return;
    const scatto = evento.target.closest("[data-scatto]");
    if (scatto) {
        scatto.setAttribute("aria-pressed", scatto.getAttribute("aria-pressed") === "true" ? "false" : "true");
        scatto.title = scatto.getAttribute("aria-pressed") === "true" ? "Clicca per lasciarlo fuori" : "Lasciato fuori: clicca per riprenderlo";
        aggiornaLInsieme();
        return;
    }
    const metti = evento.target.closest("[data-metti]");
    if (metti) { sistemaLaGiornata(carta, { posto_id: metti.dataset.metti }); return; }
    if (evento.target.closest("[data-non-so]")) sistemaLaGiornata(carta, { non_so: 1 });
});

giornate.addEventListener("submit", (evento) => {
    evento.preventDefault();
    const carta = evento.target.closest(".lu-giornata");
    const scritto = evento.target.elements.luogo.value;
    const posto = luogoScritto(scritto);
    if (!posto) {
        avvisa(scritto.trim() ? "Non trovo questo luogo: sceglilo dall'elenco che compare mentre scrivi." : "Scrivi il luogo, oppure premi «Non so dove».", true);
        return;
    }
    sistemaLaGiornata(carta, { posto_id: posto });
});

async function caricaLeGiornate(altre) {
    const stato = $("lu-giornate-stato");
    const da = altre ? giaGiornate : 0;
    if (!altre) stato.textContent = "Cerco gli scatti senza luogo…";
    stato.hidden = false;
    let dati;
    try {
        dati = await chiedi(`/api/luoghi/senza-luogo?da=${da}`);
    } catch (errore) {
        stato.textContent = "Non riesco a leggere gli scatti senza luogo. Riprova fra poco.";
        return;
    }
    if (!altre) { giornate.replaceChildren(); giaGiornate = 0; aggiornaLInsieme(); }
    for (const voce of dati.giornate || []) {
        const carta = giornata(voce);
        carta.dataset.quanti = String(voce.quanti);
        giornate.append(carta);
    }
    giaGiornate += (dati.giornate || []).length;
    const tutte = dati.tutte || 0;
    $("lu-senza-sotto").textContent = tutte
        ? `${numeroAParole(tutte)} ${tutte === 1 ? "giornata" : "giornate"}, dalla più recente.`
        : "Nessuno: ogni scatto ha un luogo, o un «Non so dove».";
    stato.hidden = Boolean(giornate.children.length) || !tutte;
    if (!tutte) stato.hidden = true;
    $("lu-altre-giornate").hidden = giaGiornate >= tutte;
}

$("lu-altre-giornate").addEventListener("click", () => caricaLeGiornate(true));

function carteScelte() {
    return [...giornate.querySelectorAll(".lu-giornata:not(.fatta)")]
        .filter((carta) => carta.querySelector("[data-prendi]")?.checked);
}

function quantiNellaCarta(carta) {
    const solo = soloScelti(carta);
    if (solo === null) return 0;
    if (solo === "") return Number(carta.dataset.quanti || carta.querySelectorAll("[data-scatto]").length);
    return solo.split(",").length;
}

function aggiornaLInsieme() {
    const carte = carteScelte();
    for (const carta of giornate.querySelectorAll(".lu-giornata")) {
        carta.classList.toggle("scelta", carte.includes(carta));
    }
    const barra = $("lu-insieme");
    barra.hidden = !carte.length;
    if (!carte.length) return;
    const quanti = carte.reduce((somma, carta) => somma + quantiNellaCarta(carta), 0);
    $("lu-insieme-conto").textContent = `${scattiAParole(quanti)} da ${numeroAParole(carte.length)} ${carte.length === 1 ? "giornata" : "giornate"}`;
}

function lasciaLInsieme() {
    for (const spunta of giornate.querySelectorAll("[data-prendi]")) spunta.checked = false;
    aggiornaLInsieme();
}

async function sistemaLInsieme(campi) {
    const carte = carteScelte();
    const giorni = [];
    const scatti = [];
    for (const carta of carte) {
        const solo = soloScelti(carta);
        if (solo === null) continue;
        if (solo === "") giorni.push(carta.dataset.giorno || null);
        else scatti.push(...solo.split(",").map(Number));
    }
    if (!giorni.length && !scatti.length) {
        avvisa("Nelle giornate scelte hai lasciato fuori tutti gli scatti: riaccendine almeno uno.", true);
        return;
    }
    const barra = $("lu-insieme");
    for (const tasto of barra.querySelectorAll("button")) tasto.disabled = true;
    try {
        const esito = await manda("/api/luoghi/scatti", { giorni, scatti, ...campi });
        avvisa(campi.non_so
            ? `${scattiAParole(esito.messi)} segnati «Non so dove».`
            : `${scattiAParole(esito.messi)} messi in «${esito.percorso || "quel luogo"}».`, false, esito.mossa);
        barra.elements.luogo.value = "";
        barra.hidden = true;
        await ricarica();
        await caricaLeGiornate(false);
    } catch (errore) {
        avvisa(errore.message, true);
    } finally {
        for (const tasto of barra.querySelectorAll("button")) tasto.disabled = false;
    }
}

giornate.addEventListener("change", (evento) => {
    if (evento.target.matches("[data-prendi]")) aggiornaLInsieme();
});

$("lu-insieme").addEventListener("submit", (evento) => {
    evento.preventDefault();
    const scritto = evento.target.elements.luogo.value;
    const posto = luogoScritto(scritto);
    if (!posto) {
        avvisa(scritto.trim() ? "Non trovo questo luogo: sceglilo dall'elenco che compare mentre scrivi." : "Scrivi il luogo, oppure premi «Non so dove».", true);
        return;
    }
    sistemaLInsieme({ posto_id: posto });
});
$("lu-insieme").querySelector("[data-insieme-non-so]").addEventListener("click", () => sistemaLInsieme({ non_so: 1 }));
$("lu-insieme").querySelector("[data-insieme-lascia]").addEventListener("click", lasciaLInsieme);

indicizza();
scegliIlLuogo(() => ({ luoghi, perId, luogoScritto }));
disegnaLElenco();
aggiornaIConti(iniziali.conti);

if (document.getElementById("pl-albero-tela")) {
    await import("/statici/js/albero.js?genere=luoghi&prefisso=pl-&sopra=0");
}
mostra(leggi(CHIAVE_VISTA, "lista") === "albero" ? "albero" : "lista");

esitoArrivato();

caricaLeGiornate(false);
