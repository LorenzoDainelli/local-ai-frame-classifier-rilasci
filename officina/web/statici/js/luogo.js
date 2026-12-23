import { chiedi, leggiDatiIncorporati, mandaModulo, numeroAParole, scattiAParole, siStaScrivendo } from "/statici/js/comune.js";
import { $, avvisa, comeTornato, crea, esitoArrivato, indiceDeiLuoghi, nomeCompleto, tessera, vaiCon } from "/statici/js/luoghi_comune.js";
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
        titolo: "Nuovo luogo qui dentro",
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
        titolo: "Elimina il luogo",
        testo: () => (voce.figli
            ? `Elimino «${voce.nome}» e i luoghi dentro? Le foto restano, senza questo luogo.`
            : `Elimino «${voce.nome}»? Le foto restano, senza questo luogo.`),
        senzaCampo: true,
        bottone: "Sì, elimina",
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

const mosaico = $("lg-foto");
const PER_VOLTA = dati.foto_per_volta || 120;
let quante = voce.scatti;
let stoLeggendo = false;

function fotoTessera(foto) {
    const casella = crea("div", "lg-foto");
    casella.dataset.scatto = String(foto.scatto_id);
    const tocca = crea("button", "lg-tocca");
    tocca.type = "button";
    tocca.setAttribute("aria-pressed", "false");
    tocca.setAttribute("aria-label", `${foto.genere === "video" ? "Video" : "Foto"}${foto.giorno ? ` del ${foto.giorno.split("-").reverse().join("/")}` : " senza data"}`);
    if (foto.file_id) {
        const immagine = document.createElement("img");
        immagine.src = `/miniatura/${Number(foto.file_id)}`;
        immagine.alt = "";
        immagine.loading = "lazy";
        immagine.decoding = "async";
        tocca.append(immagine);
    }
    if (foto.genere === "video") {
        const video = crea("span", "lg-video");
        video.append($("lg-segno-video").content.cloneNode(true));
        tocca.append(video);
    }
    const segno = crea("span", "lg-segno");
    segno.append($("lg-segno-scelta").content.cloneNode(true));
    tocca.append(segno);
    const apriLa = crea("a", "lg-apri");
    apriLa.href = `/scatto/${Number(foto.scatto_id)}?luogo=${Number(voce.posto_id)}`;
    apriLa.title = "Apri la foto intera";
    apriLa.setAttribute("aria-label", "Apri la foto intera");
    apriLa.append($("lg-segno-apri").content.cloneNode(true));
    casella.append(tocca, apriLa);
    return casella;
}

const scelte = () => [...mosaico.querySelectorAll('.lg-tocca[aria-pressed="true"]')].map((tocca) => tocca.parentElement);

function aggiornaLeScelte() {
    const numero = scelte().length;
    $("lg-scelte").hidden = !numero;
    $("lg-invito").hidden = numero > 0;
    $("lg-togli").textContent = `Togli da qui (${numeroAParole(numero)})`;
}

function deseleziona() {
    for (const casella of scelte()) casella.firstElementChild.setAttribute("aria-pressed", "false");
    aggiornaLeScelte();
}

function aggiornaLaPagina(arrivato) {
    quante = arrivato.scatti;
    $("lg-quante").textContent = `${numeroAParole(quante)} foto`;
    $("lg-galleria").hidden = !quante;
    $("lg-foto-tutte").hidden = !quante;
    $("lg-senza-foto").hidden = quante > 0;
    $("lg-figli").replaceChildren(...arrivato.figli.map((figlio) => tessera(figlio)));
    $("lg-dentro").hidden = !arrivato.figli.length;
    $("lg-altre").hidden = mosaico.children.length >= quante;
}

const leggiLeFoto = (da, numero) => chiedi(`/api/luoghi/luogo/${voce.posto_id}/foto?da=${da}&quante=${numero}`);

async function rileggi(numero) {
    const arrivato = await leggiLeFoto(0, Math.max(PER_VOLTA, numero));
    mosaico.replaceChildren(...arrivato.foto.map(fotoTessera));
    aggiornaLaPagina(arrivato);
    aggiornaLeScelte();
}

async function mostraAltre() {
    if (stoLeggendo || mosaico.children.length >= quante) return;
    stoLeggendo = true;
    try {
        const arrivato = await leggiLeFoto(mosaico.children.length, PER_VOLTA);
        const gia = new Set([...mosaico.children].map((casella) => casella.dataset.scatto));
        mosaico.append(...arrivato.foto.filter((foto) => !gia.has(String(foto.scatto_id))).map(fotoTessera));
        aggiornaLaPagina(arrivato);
        if (!arrivato.foto.length) $("lg-altre").hidden = true;
    } catch (errore) {
        avvisa(errore.message || "Non riesco a leggere le altre foto.", true);
    } finally {
        stoLeggendo = false;
    }
}

async function togliLeScelte() {
    const caselle = scelte();
    if (!caselle.length) return;
    $("lg-togli").disabled = true;
    try {
        const esito = await mandaModulo(`/api/luoghi/luogo/${voce.posto_id}/togli`, { scatti: caselle.map((casella) => casella.dataset.scatto).join(",") });
        await rileggi(mosaico.children.length - caselle.length);
        avvisa(`${esito.tolti === 1 ? "1 foto tolta" : `${numeroAParole(esito.tolti)} foto tolte`} da «${voce.nome}»`, false, esito.mossa, true);
        $("lu-esito").dataset.quante = String(mosaico.children.length + esito.tolti);
    } catch (errore) {
        avvisa(errore.message || "Non sono riuscito a toglierle.", true);
    } finally {
        $("lg-togli").disabled = false;
    }
}

mosaico.addEventListener("click", (evento) => {
    const tocca = evento.target.closest(".lg-tocca");
    if (!tocca) return;
    tocca.setAttribute("aria-pressed", tocca.getAttribute("aria-pressed") === "true" ? "false" : "true");
    aggiornaLeScelte();
});
$("lg-togli").addEventListener("click", togliLeScelte);
$("lg-scelte").querySelector("[data-deseleziona]").addEventListener("click", deseleziona);
$("lg-altre").addEventListener("click", mostraAltre);
new IntersectionObserver((visti) => { if (visti.some((visto) => visto.isIntersecting)) mostraAltre(); }, { rootMargin: "600px" }).observe($("lg-altre"));

$("lg-riassunto").addEventListener("toggle", async () => {
    if (!$("lg-riassunto").open) return;
    const dentro = $("lg-riassunto-dentro");
    try {
        const risposta = await fetch(`/luoghi/${voce.posto_id}/riassunto`);
        if (!risposta.ok) throw new Error("niente riassunto");
        dentro.innerHTML = await risposta.text();
    } catch (errore) {
        dentro.replaceChildren(crea("p", "piccolo tenue", "Non riesco a leggere questi numeri. Riprova fra poco."));
    }
});

async function annulla(mossa, tasto) {
    if (tasto) tasto.disabled = true;
    try {
        const esito = await mandaModulo("/api/luoghi/annulla", { mossa });
        if (esito.genere === "tolto") {
            await rileggi(Number($("lu-esito").dataset.quante) || 0);
            avvisa(comeTornato(esito));
            return;
        }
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
    if (scelte().length) { deseleziona(); return; }
    window.location.href = pagina(voce.genitore);
});

mosaico.replaceChildren(...(dati.foto || []).map(fotoTessera));
$("lg-altre").hidden = mosaico.children.length >= quante;
esitoArrivato();
