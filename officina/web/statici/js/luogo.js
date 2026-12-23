import { leggiDatiIncorporati, mandaModulo, scattiAParole, siStaScrivendo } from "/statici/js/comune.js";
import { $, avvisa, comeTornato, esitoArrivato, indiceDeiLuoghi, nomeCompleto, vaiCon } from "/statici/js/luoghi_comune.js";
import { scegliIlLuogo } from "/statici/js/luoghi_scelta.js";

const dati = leggiDatiIncorporati("lg-dati") || {};
const voce = dati.luogo;
const { perId, luogoScritto } = indiceDeiLuoghi(dati.luoghi || []);
scegliIlLuogo(() => ({ luoghi: dati.luoghi || [], perId, luogoScritto }));
const finestra = $("lg-finestra");
const pagina = (id) => (id ? `/luoghi/${id}` : "/luoghi");
let aperta = null;

const AZIONI = {
    rinomina: {
        titolo: "Cambia nome",
        testo: () => `Nuovo nome per «${voce.nome}»`,
        valore: () => voce.nome,
        bottone: "Cambia nome",
        fai: async (scritto) => {
            await mandaModulo("/api/luoghi/rinomina", { nodo_id: voce.posto_id, nome: scritto });
            return { testo: `Ora si chiama «${scritto.trim()}».`, vai: voce.posto_id };
        },
    },
    dentro: {
        titolo: "Luogo qui dentro",
        testo: () => `Nome del luogo dentro «${voce.nome}»`,
        segnaposto: "Per esempio Cucina",
        bottone: "Aggiungi",
        fai: async (scritto) => {
            const nuovo = await mandaModulo("/api/luoghi/crea", { nome: scritto, genitore_id: voce.posto_id });
            return { testo: `Aggiunto «${nuovo.nome}».`, vai: nuovo.nodo_id };
        },
    },
    sposta: {
        titolo: "Sposta",
        testo: () => `Dove metto «${voce.nome}»? Con tutto quello che c'è dentro.`,
        segnaposto: "Scrivi il luogo che lo contiene, vuoto = in cima",
        lista: true,
        facoltativo: true,
        bottone: "Sposta",
        fai: async (scritto) => {
            const verso = scritto.trim() ? luogoScritto(scritto) : null;
            if (verso === undefined) throw new Error("Non trovo questo luogo: sceglilo dall'elenco che compare mentre scrivi.");
            await mandaModulo("/api/luoghi/sposta", { nodo_id: voce.posto_id, come: verso ? "figlio" : "radice", destinazione: verso || "" });
            return { testo: verso ? `Ora sta dentro «${perId.get(verso).nome}».` : "Ora sta in cima all'albero.", vai: voce.posto_id };
        },
    },
    unisci: {
        titolo: "Unisci con un altro luogo",
        testo: () => `Con quale luogo unisco «${voce.nome}»? Le sue foto e i luoghi dentro passano a quello, e «${voce.nome}» va nel cestino.`,
        segnaposto: "Il luogo che resta",
        lista: true,
        bottone: "Unisci",
        conferma: true,
        fai: async (scritto) => {
            const verso = luogoScritto(scritto);
            if (!verso) throw new Error("Non trovo questo luogo: sceglilo dall'elenco che compare mentre scrivi.");
            const esito = await mandaModulo("/api/luoghi/unisci", { da: voce.posto_id, verso });
            return { testo: `Fatto: ${scattiAParole(esito.scatti)} ora stanno in «${esito.percorso}».`, vai: verso, mossa: esito.mossa };
        },
    },
    coordinate: {
        titolo: "Coordinate",
        testo: () => `Le coordinate di «${voce.nome}», come le trovi su una mappa`,
        segnaposto: "43.77, 11.25",
        valore: () => (voce.coordinate && voce.coordinate.da !== "padre"
            ? `${voce.coordinate.latitudine.toFixed(6)}, ${voce.coordinate.longitudine.toFixed(6)}` : ""),
        nota: "Due numeri separati da una virgola: prima la latitudine, poi la longitudine.",
        facoltativo: true,
        bottone: "Salva",
        fai: async (scritto) => {
            await mandaModulo("/api/luoghi/coordinate", { nodo_id: voce.posto_id, coordinate: scritto });
            return { testo: "Coordinate salvate.", vai: voce.posto_id };
        },
    },
    togli: {
        titolo: "Togli",
        testo: () => (voce.figli
            ? `Tolgo «${voce.nome}» e i luoghi dentro? Gli scatti restano, senza questo luogo.`
            : `Tolgo «${voce.nome}»? Gli scatti restano, senza questo luogo.`),
        senzaCampo: true,
        bottone: "Sì, togli",
        fai: async () => {
            await mandaModulo("/api/luoghi/cestina", { nodo_id: voce.posto_id });
            return { testo: `«${voce.nome}» è nel cestino dell'albero.`, vai: voce.genitore };
        },
    },
};

function apri(nome) {
    const azione = AZIONI[nome];
    if (!azione) return;
    aperta = { nome, confermata: false };
    const campo = $("lu-pannello-campo");
    $("lg-finestra-titolo").textContent = azione.titolo;
    $("lu-pannello-testo").textContent = azione.testo();
    $("lu-pannello-nota").textContent = azione.nota || "";
    $("lu-pannello-nota").hidden = !azione.nota;
    $("lu-pannello-si").textContent = azione.bottone;
    $("lu-pannello-si").classList.toggle("pericolo", nome === "togli");
    $("lu-pannello-si").disabled = false;
    campo.hidden = Boolean(azione.senzaCampo);
    campo.required = !azione.senzaCampo && !azione.facoltativo;
    campo.value = azione.valore ? azione.valore() : "";
    campo.placeholder = azione.segnaposto || "";
    campo.setAttribute("aria-label", azione.testo());
    if (azione.lista) campo.dataset.scegliLuogo = "1"; else delete campo.dataset.scegliLuogo;
    $("lu-pannello").querySelector(".lu-scelto")?.remove();
    finestra.showModal();
    if (azione.senzaCampo) $("lu-pannello-si").focus();
    else { campo.focus(); campo.select(); }
}

async function fai() {
    if (!aperta) return;
    const azione = AZIONI[aperta.nome];
    const scritto = $("lu-pannello-campo").value;
    if (azione.conferma && !aperta.confermata) {
        const verso = luogoScritto(scritto);
        if (!verso) { $("lu-pannello-nota").textContent = "Non trovo questo luogo: sceglilo dall'elenco che compare mentre scrivi."; $("lu-pannello-nota").hidden = false; return; }
        if (verso === voce.posto_id) { $("lu-pannello-nota").textContent = "È lo stesso luogo: scegline un altro."; $("lu-pannello-nota").hidden = false; return; }
        aperta.confermata = true;
        $("lu-pannello-testo").textContent = `Sicuro? «${voce.nome}» si unisce a «${nomeCompleto(perId.get(verso))}». Potrai annullare subito dopo, oppure più avanti dalla pagina di «${perId.get(verso).nome}».`;
        $("lu-pannello-nota").hidden = true;
        $("lu-pannello-si").textContent = "Sì, unisci";
        $("lu-pannello-si").classList.add("pericolo");
        return;
    }
    const tasto = $("lu-pannello-si");
    tasto.disabled = true;
    try {
        const esito = await azione.fai(scritto);
        vaiCon(pagina(esito.vai), esito.testo, esito.mossa || null);
    } catch (errore) {
        $("lu-pannello-nota").textContent = errore.message || "Qualcosa non ha funzionato.";
        $("lu-pannello-nota").hidden = false;
        tasto.disabled = false;
    }
}

async function annulla(mossa, tasto) {
    if (tasto) tasto.disabled = true;
    try {
        const esito = await mandaModulo("/api/luoghi/annulla", { mossa });
        vaiCon(pagina(esito.genere === "unione" && esito.da_id ? esito.da_id : voce.posto_id), comeTornato(esito));
    } catch (errore) {
        avvisa(errore.message || "Non sono riuscito ad annullare.", true);
        if (tasto) tasto.disabled = false;
    }
}

$("lu-pannello").addEventListener("submit", (evento) => { evento.preventDefault(); fai(); });
finestra.addEventListener("close", () => { aperta = null; });

document.addEventListener("click", (evento) => {
    const azione = evento.target.closest("[data-azione]");
    if (azione) { apri(azione.dataset.azione); return; }
    const subito = evento.target.closest("#lu-esito [data-annulla]");
    if (subito) { annulla(Number(subito.dataset.annulla), subito); return; }
    const unione = evento.target.closest("[data-annulla-unione]");
    if (unione) {
        if (unione.dataset.sicuro !== "1") {
            unione.dataset.sicuro = "1";
            unione.textContent = "Sì, annulla l'unione";
            unione.classList.add("pericolo");
            return;
        }
        annulla(Number(unione.dataset.annullaUnione), unione);
    }
});

document.addEventListener("keydown", (evento) => {
    if (evento.key !== "Escape" || finestra.open || siStaScrivendo(evento.target)) return;
    if (document.querySelector("dialog[open]")) return;
    $("lg-indietro").click();
});

esitoArrivato();
