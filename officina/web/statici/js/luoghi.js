import { chiedi, leggiDatiIncorporati, mandaModulo, numeroAParole, quandoSiFerma, scattiAParole, siStaScrivendo } from "/statici/js/comune.js";
import { $, avvisa, comeTornato, crea, esitoArrivato, indiceDeiLuoghi, momentoAParole, nomeCompleto, semplice, tessera } from "/statici/js/luoghi_comune.js";
import { scegliIlLuogo } from "/statici/js/luoghi_scelta.js";
import { e as tastoDi, usaZona } from "/statici/js/tasti.js";

usaZona("luoghi");

const vecchio = /^#luogo-(\d+)$/.exec(window.location.hash || "");
if (vecchio) window.location.replace(`/luoghi/${vecchio[1]}`);

let luoghi = (leggiDatiIncorporati("lu-dati") || {}).luoghi || [];
let perId = new Map();
let luogoScritto = () => undefined;

function indicizza() {
    ({ perId, luogoScritto } = indiceDeiLuoghi(luoghi));
}

function disegna() {
    const scritto = $("lu-cerca").value.trim();
    const parole = semplice(scritto).split(/\s+/).filter(Boolean);
    const nelNome = (voce) => (parole.every((parola) => semplice(voce.nome).includes(parola)) ? 0 : 1);
    const elenco = parole.length
        ? luoghi.filter((voce) => {
            const intero = semplice(nomeCompleto(voce));
            return parole.every((parola) => intero.includes(parola));
        }).sort((a, b) => nelNome(a) - nelNome(b) || a.nome.localeCompare(b.nome, "it") || a.percorso.localeCompare(b.percorso, "it"))
        : luoghi.filter((voce) => voce.genitore === null);
    $("lu-elenco").replaceChildren(...elenco.map((voce) => tessera(voce, parole.length > 0)));
    $("lu-cerca-riga").hidden = !luoghi.length;
    $("lu-primo").hidden = luoghi.length > 0;
    $("lu-vuoto").textContent = `Nessun luogo si chiama «${scritto}».`;
    $("lu-vuoto").hidden = !luoghi.length || elenco.length > 0;
}

async function rileggi() {
    try {
        luoghi = (await chiedi("/api/luoghi/elenco")).luoghi || [];
    } catch (errore) {
        avvisa(errore.message, true);
        return;
    }
    indicizza();
    disegna();
}

async function ricarica() {
    await rileggi();
    document.dispatchEvent(new CustomEvent("luoghi-cambiati"));
}

$("lu-cerca").addEventListener("input", quandoSiFerma(disegna, 80));
$("lu-cerca").addEventListener("keydown", (evento) => {
    if (evento.key === "Enter") {
        disegna();
        $("lu-elenco").querySelector(".lu-tessera")?.click();
    }
    if (evento.key === "Escape") { $("lu-cerca").value = ""; disegna(); }
});
document.addEventListener("keydown", (evento) => {
    if (siStaScrivendo(evento.target)) return;
    if (tastoDi(evento, "luoghi.cerca") && luoghi.length) { evento.preventDefault(); $("lu-cerca").focus(); }
});

const nuovo = $("lu-nuovo");
for (const tasto of document.querySelectorAll("[data-nuovo-luogo]")) {
    tasto.addEventListener("click", () => {
        nuovo.hidden = false;
        nuovo.elements.nome.focus();
    });
}
nuovo.querySelector("[data-chiudi]").addEventListener("click", () => { nuovo.reset(); nuovo.hidden = true; });
nuovo.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const dentro = nuovo.elements.dentro.value.trim() ? luogoScritto(nuovo.elements.dentro.value) : null;
    if (dentro === undefined) { avvisa("Non trovo il luogo che lo contiene: sceglilo dall'elenco che compare mentre scrivi.", true); return; }
    try {
        const fatto = await mandaModulo("/api/luoghi/crea", { nome: nuovo.elements.nome.value, genitore_id: dentro || "" });
        nuovo.reset();
        nuovo.hidden = true;
        await ricarica();
        avvisa(dentro ? `Aggiunto «${fatto.nome}» dentro «${perId.get(dentro)?.nome}».` : `Aggiunto «${fatto.nome}».`);
    } catch (errore) {
        avvisa(errore.message, true);
    }
});

function quandoSiApre(id, funzione) {
    $(id).addEventListener("toggle", () => { if ($(id).open) funzione(); });
}

let alberoPronto = false;
quandoSiApre("lu-albero", async () => {
    if (!alberoPronto) {
        alberoPronto = true;
        await import("/statici/js/albero.js?genere=luoghi&prefisso=pl-&sopra=0");
    }
    document.dispatchEvent(new CustomEvent("albero-aperto"));
});
document.addEventListener("albero-cambiato", rileggi);

let ultimoVisto = 0;
let scattiInTutto = 0;

function nomeDelCollegamento(voce) {
    if (voce.genere === "non_so") return "segnati «Non so dove»";
    if (!voce.luogo) return "messi in un luogo che non c'è più";
    return `in «${voce.luogo}»${voce.c_e_ancora ? "" : " (nel cestino)"}`;
}

function rigaDelCollegamento(voce) {
    const riga = crea("div", "lu-riga lu-fatto");
    riga.dataset.mossa = String(voce.id);
    const annulla = crea("button", "tasto-comando nudo piccolo", "Annulla");
    annulla.type = "button";
    annulla.dataset.annullaFatto = String(voce.id);
    annulla.setAttribute("aria-label", `Annulla: ${scattiAParole(voce.scatti)} ${nomeDelCollegamento(voce)}`);
    riga.append(
        crea("span", "tenue numeri piccolo", momentoAParole(voce.fatta_il)),
        crea("span", "lu-riga-nome", `${scattiAParole(voce.scatti)} ${nomeDelCollegamento(voce)}`),
        annulla);
    return riga;
}

function chiediSeTutti(sicuro) {
    const tasto = document.querySelector("[data-annulla-tutti]");
    tasto.dataset.sicuro = sicuro ? "1" : "";
    tasto.textContent = sicuro ? "Sì, annulla tutti" : "Annulla tutti";
    tasto.classList.toggle("pericolo", sicuro);
    tasto.disabled = false;
    document.querySelector("[data-lascia-tutti]").hidden = !sicuro;
    const quanti = $("lu-fatti-elenco").children.length;
    $("lu-fatti-conto").textContent = sicuro
        ? `Sicuro? Tocca ${scattiAParole(scattiInTutto)}: ${scattiInTutto === 1 ? "torna" : "tornano"} com'${scattiInTutto === 1 ? "era" : "erano"} prima di ${quanti === 1 ? "questo collegamento" : `questi ${numeroAParole(quanti)} collegamenti, anche quelli fatti in Galleria`}. Le foto restano.`
        : "Dal più recente. Ci sono anche quelli fatti scegliendo gli scatti in Galleria.";
}

async function leggiICollegamenti() {
    const stato = $("lu-fatti-stato");
    let dati;
    try {
        dati = await chiedi("/api/luoghi/collegamenti");
    } catch (errore) {
        stato.textContent = errore.message || "Non riesco a leggere i collegamenti. Riprova fra poco.";
        stato.hidden = false;
        return;
    }
    const fatti = dati.collegamenti || [];
    ultimoVisto = fatti.length ? fatti[0].id : 0;
    scattiInTutto = dati.scatti || 0;
    $("lu-fatti-elenco").replaceChildren(...fatti.map(rigaDelCollegamento));
    $("lu-fatti-tutti").hidden = !fatti.length;
    stato.textContent = "Nessun collegamento da annullare.";
    stato.hidden = fatti.length > 0;
    chiediSeTutti(false);
}

quandoSiApre("lu-fatti", leggiICollegamenti);

$("lu-fatti").addEventListener("click", async (evento) => {
    const uno = evento.target.closest("[data-annulla-fatto]");
    const tutti = evento.target.closest("[data-annulla-tutti]");
    if (evento.target.closest("[data-lascia-tutti]")) { chiediSeTutti(false); return; }
    if (!uno && !tutti) return;
    if (tutti && tutti.dataset.sicuro !== "1") { chiediSeTutti(true); return; }
    (uno || tutti).disabled = true;
    try {
        const esito = uno
            ? await mandaModulo("/api/luoghi/annulla", { mossa: uno.dataset.annullaFatto })
            : await mandaModulo("/api/luoghi/collegamenti/annulla", { fino_a: ultimoVisto });
        avvisa(comeTornato(esito));
        await Promise.all([leggiICollegamenti(), ricarica()]);
    } catch (errore) {
        avvisa(errore.message || "Non sono riuscito ad annullare.", true);
        (uno || tutti).disabled = false;
    }
});

function rigaSenzaCoordinate(voce) {
    const riga = crea("div", "lu-riga lu-dove-riga");
    riga.dataset.posto = String(voce.posto_id);
    const nome = crea("span", "lu-riga-nome");
    nome.append(crea("b", "", voce.nome));
    if (voce.percorso) nome.append(crea("span", "piccolo tenue", voce.percorso));
    riga.append(nome);
    if (voce.foto.length) {
        const foto = crea("div", "lu-dove-foto");
        for (const scatto of voce.foto) {
            const tasto = crea("button", "");
            tasto.type = "button";
            tasto.title = `Questa foto è stata fatta a «${voce.nome}»: usa il suo punto sulla mappa`;
            tasto.setAttribute("aria-label", tasto.title);
            tasto.dataset.scatto = String(scatto.scatto_id);
            const immagine = document.createElement("img");
            immagine.src = `/miniatura/${Number(scatto.file_id)}`;
            immagine.alt = "";
            immagine.loading = "lazy";
            tasto.append(immagine);
            foto.append(tasto);
        }
        riga.append(foto);
    }
    const scrivi = crea("form", "lu-dove-scrivi");
    const campo = crea("input", "campo");
    campo.name = "coordinate";
    campo.required = true;
    campo.placeholder = "43.77, 11.25";
    campo.setAttribute("aria-label", `Le coordinate di ${voce.nome}`);
    const salva = crea("button", "tasto-comando piccolo", "Salva");
    salva.type = "submit";
    scrivi.append(campo, salva);
    riga.append(scrivi);
    return riga;
}

async function leggiIDove() {
    const stato = $("lu-dove-stato");
    try {
        const dati = await chiedi("/api/luoghi/senza-coordinate");
        $("lu-dove-elenco").replaceChildren(...dati.luoghi.map(rigaSenzaCoordinate));
        stato.textContent = dati.luoghi.length
            ? "Tocca una foto fatta lì, oppure scrivi le coordinate."
            : (luoghi.length ? "Tutti i tuoi luoghi sono già sulla mappa." : "Non hai ancora luoghi.");
    } catch (errore) {
        stato.textContent = errore.message || "Non riesco a leggere i luoghi. Riprova fra poco.";
    }
}

quandoSiApre("lu-dove", leggiIDove);

async function salvaIlPunto(riga, campi) {
    try {
        await mandaModulo("/api/luoghi/coordinate", { nodo_id: riga.dataset.posto, ...campi });
        avvisa(`Ora so dov'è «${perId.get(Number(riga.dataset.posto))?.nome}».`);
        await Promise.all([leggiIDove(), ricarica()]);
    } catch (errore) {
        avvisa(errore.message, true);
    }
}

$("lu-dove-elenco").addEventListener("click", (evento) => {
    const scatto = evento.target.closest("[data-scatto]");
    if (scatto) salvaIlPunto(scatto.closest(".lu-dove-riga"), { scatto_id: scatto.dataset.scatto });
});
$("lu-dove-elenco").addEventListener("submit", (evento) => {
    evento.preventDefault();
    salvaIlPunto(evento.target.closest(".lu-dove-riga"), { coordinate: evento.target.elements.coordinate.value });
});

indicizza();
scegliIlLuogo(() => ({ luoghi, perId, luogoScritto }));
disegna();
esitoArrivato();
