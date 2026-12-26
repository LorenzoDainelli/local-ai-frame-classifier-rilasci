import { chiedi, manda, numeroAParole } from "./comune.js";
import { chiediSeSi } from "./finestrina.js";

const finestra = document.getElementById("insegna");
const chi = finestra.dataset.persona;
const zona = document.getElementById("im-zona");
const corso = document.getElementById("im-corso");
const titolo = document.getElementById("im-titolo");
const conto = document.getElementById("im-conto");
const barra = document.getElementById("im-barra");
const ferma = document.getElementById("im-ferma");
const esito = document.getElementById("im-esito");
const BUONI = /\.(jpe?g|png|webp|avif|heic|heif|tiff?|bmp|gif|dng|cr2|cr3|nef|arw|mp4|mov|m4v|avi|mkv|webm|mts|m2ts)$/i;
let carico = false;
let basta = false;
let orologio = null;

function mostra(quale, fatti, totale) {
    if (!corso) return;
    zona.hidden = true;
    corso.hidden = false;
    titolo.textContent = quale;
    conto.textContent = totale ? `${numeroAParole(fatti)} di ${numeroAParole(totale)}` : "";
    barra.style.width = totale ? `${Math.min(100, fatti / totale * 100)}%` : "0";
}

function riposa() {
    if (!corso) return;
    corso.hidden = true;
    zona.hidden = false;
}

async function rileggi() {
    const risposta = await fetch(`/persone/${chi}`);
    if (!risposta.ok) return;
    const nuova = new DOMParser().parseFromString(await risposta.text(), "text/html");
    for (const id of ["im-ha"]) {
        const vecchio = document.getElementById(id);
        const altro = nuova.getElementById(id);
        if (vecchio && altro) vecchio.replaceWith(altro);
    }
}

async function guarda() {
    let dati;
    try {
        dati = await chiedi("/api/riferimento");
    } catch {
        return;
    }
    if (carico) return;
    if (dati.sta_lavorando || dati.aspetta_la_copia) {
        const numeri = dati.numeri || {};
        const attesa = numeri.in_attesa_della_scheda || dati.aspetta_la_copia;
        mostra(attesa ? "Aspetto che la scheda video si liberi" : "Guardo le foto", numeri.fatti || 0, numeri.totale || 0);
        return;
    }
    clearInterval(orologio);
    orologio = null;
    riposa();
    if (dati.guasto) esito.textContent = dati.guasto;
    await rileggi();
}

function segui() {
    if (orologio === null) orologio = setInterval(guarda, 1000);
    guarda();
}

async function dai(file, nome) {
    if (carico || orologio !== null) return;
    const buoni = file.filter((f) => BUONI.test(f.name));
    if (!buoni.length) {
        esito.textContent = "Qui non ci sono foto o video.";
        return;
    }
    carico = true;
    basta = false;
    esito.textContent = "";
    const lotto = Array.from(crypto.getRandomValues(new Uint8Array(12)), (n) => n.toString(16).padStart(2, "0")).join("");
    const etichetta = nome || (buoni.length === 1 ? buoni[0].name : `${numeroAParole(buoni.length)} file scelti da te`);
    const scartati = [];
    let messe = 0;
    try {
        for (const [quale, uno] of buoni.entries()) {
            if (basta) break;
            mostra("Leggo i file", quale, buoni.length);
            const modulo = new FormData();
            modulo.append("lotto", lotto);
            modulo.append("nome", etichetta);
            modulo.append("file", uno, uno.name);
            const fatto = await chiedi(`/api/persone/${chi}/aiuti`, { method: "POST", body: modulo });
            messe += fatto.messe;
            scartati.push(...fatto.perche);
        }
        if (!basta && messe) await manda(`/api/persone/${chi}/aiuti/guarda`, {});
    } catch (errore) {
        esito.textContent = errore.message;
        messe = 0;
        await manda(`/api/persone/${chi}/aiuti/ferma`, {}).catch(() => {});
    } finally {
        carico = false;
    }
    if (basta) await manda(`/api/persone/${chi}/aiuti/ferma`, {}).catch(() => {});
    if (scartati.length) {
        const altri = scartati.length > 3 ? ` e altri ${numeroAParole(scartati.length - 3)}` : "";
        esito.textContent = `Saltati: ${scartati.slice(0, 3).join(" · ")}${altri}`;
    }
    if (messe && !basta) segui();
    else { riposa(); await rileggi(); }
}

function tuttiDellaCartella(voce) {
    const lettore = voce.createReader();
    const trovati = [];
    return new Promise((va, no) => {
        const avanti = () => lettore.readEntries((pezzo) => {
            if (!pezzo.length) va(trovati);
            else { trovati.push(...pezzo); avanti(); }
        }, no);
        avanti();
    });
}

async function fileDi(voce) {
    if (voce.isFile) return [await new Promise((va, no) => voce.file(va, no))];
    const dentro = await Promise.all((await tuttiDellaCartella(voce)).map(fileDi));
    return dentro.flat();
}

if (zona) {
    const file = document.getElementById("im-file");
    const cartella = document.getElementById("im-cartella");
    document.getElementById("im-scegli-file").addEventListener("click", () => file.click());
    document.getElementById("im-scegli-cartella").addEventListener("click", () => cartella.click());
    file.addEventListener("change", () => {
        const scelti = Array.from(file.files);
        file.value = "";
        if (scelti.length) dai(scelti, "");
    });
    cartella.addEventListener("change", () => {
        const scelti = Array.from(cartella.files);
        cartella.value = "";
        if (scelti.length) dai(scelti, `Cartella «${scelti[0].webkitRelativePath.split("/")[0]}»`);
    });
    finestra.addEventListener("dragover", (evento) => { evento.preventDefault(); zona.classList.add("sopra"); });
    finestra.addEventListener("dragleave", (evento) => {
        if (!finestra.contains(evento.relatedTarget)) zona.classList.remove("sopra");
    });
    finestra.addEventListener("drop", async (evento) => {
        evento.preventDefault();
        zona.classList.remove("sopra");
        const voci = Array.from(evento.dataTransfer.items).map((x) => x.webkitGetAsEntry()).filter(Boolean);
        const sciolti = Array.from(evento.dataTransfer.files);
        const sola = voci.length === 1 && voci[0].isDirectory ? `Cartella «${voci[0].name}»` : "";
        try {
            dai(voci.length ? (await Promise.all(voci.map(fileDi))).flat() : sciolti, sola);
        } catch {
            esito.textContent = "Non riesco a leggere quello che hai trascinato.";
        }
    });
    ferma.addEventListener("click", async () => {
        if (carico) { basta = true; return; }
        ferma.disabled = true;
        try {
            await manda(`/api/persone/${chi}/aiuti/ferma`, {});
        } catch (errore) {
            esito.textContent = errore.message;
        }
        ferma.disabled = false;
        guarda();
    });
}

finestra.addEventListener("click", async (evento) => {
    const tasto = evento.target.closest("[data-togli-imparato]");
    if (!tasto) return;
    const si = await chiediSeSi({
        titolo: `Togliere «${tasto.dataset.nome}»?`,
        sotto: "Quello che ho imparato da qui non conta più e cancello le mie copie. I tuoi file restano dove sono.",
        tasto: "Togli",
    });
    if (!si) return;
    try {
        await manda(`/api/persone/${chi}/imparato/togli`, { quale: tasto.dataset.togliImparato });
        await rileggi();
    } catch (errore) {
        esito.textContent = errore.message;
    }
});

if (finestra.dataset.lavora) segui();
