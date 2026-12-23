import { righeAPezzi } from "./a_pezzi.js";
import { copiaNegliAppunti, seleziona } from "./appunti.js";
import { chiedi, leggiDatiIncorporati, numeroAParole } from "./comune.js";
import "./finestrina.js";

const OGNI_QUANTO = 1500;
const CONTI_CHE_CONTANO = ["in_coda", "in_lavoro", "da_rivedere", "in_scambio", "fallita"];

const dati = leggiDatiIncorporati("dati-miglioramento")
    || { sta_lavorando: false, conti: {}, genere: "" };

const fatto = document.getElementById("fatto-miglioramento");
const percento = document.getElementById("percento-miglioramento");
const numeri = document.getElementById("numeri-miglioramento");
const righe = document.getElementById("righe-miglioramento");
let vivo = true;
document.addEventListener("miglioramento-rinfrescato", () => { vivo = false; }, { once: true });

function cambiati(prima, adesso) {
    return CONTI_CHE_CONTANO.some((chiave) => (prima || {})[chiave] !== (adesso || {})[chiave]);
}

function aParole(adesso) {
    if (!adesso || !adesso.totale) return "";
    const fatti = numeroAParole(adesso.fatti || 0);
    const totale = numeroAParole(adesso.totale);
    const passo = dati.genere === "video"
        ? `fotogrammi ${fatti} di ${totale}`
        : `passo ${fatti} di ${totale}`;
    return passo;
}

async function comeVa() {
    if (!vivo) return;
    let stato;
    try {
        stato = await chiedi("/api/miglioramento");
    } catch (errore) {
        setTimeout(comeVa, OGNI_QUANTO * 3);
        return;
    }
    if (!vivo) return;
    const ram = JSON.stringify((stato.adesso || {}).ram || null);
    if (stato.sta_lavorando !== dati.sta_lavorando || cambiati(dati.conti, stato.conti)
        || ram !== JSON.stringify(dati.ram || null)) {
        document.dispatchEvent(new CustomEvent("miglioramento-cambiato"));
        return;
    }
    if (fatto) fatto.style.setProperty("--fatto", `${stato.percento || 0}%`);
    if (percento) percento.textContent = `${Math.floor(stato.percento || 0)}%`;
    if (numeri) numeri.textContent = aParole(stato.adesso);
    if (righe) righe.textContent = (stato.righe || []).slice(-1).join(" ");
    if (stato.sta_lavorando) setTimeout(comeVa, OGNI_QUANTO);
}

if (dati.sta_lavorando) comeVa();

const sceltaModelli = document.querySelector("[data-scegli-mg]");
if (sceltaModelli) {
    const gb = (n) => (n / 1e9).toLocaleString("it-IT", { maximumFractionDigits: 1, minimumFractionDigits: n < 1e10 ? 1 : 0 }) + " GB";
    const conta = () => {
        const totale = [...sceltaModelli.querySelectorAll(".casella")]
            .filter((c) => c.checked).reduce((a, c) => a + Number(c.dataset.byte || 0), 0);
        sceltaModelli.querySelector("[data-totale]").textContent = gb(totale);
        const tasto = sceltaModelli.querySelector("[data-tasto]");
        tasto.textContent = totale === 0 && tasto.hasAttribute("data-librerie")
            ? "Prepara le librerie" : `Scarica ${gb(totale)}`;
    };
    sceltaModelli.addEventListener("change", conta);
    sceltaModelli.addEventListener("submit", () => {
        sceltaModelli.querySelectorAll(".casella:disabled:checked").forEach((c) => {
            const nascosto = document.createElement("input");
            nascosto.type = "hidden";
            nascosto.name = c.name;
            nascosto.value = c.value;
            sceltaModelli.append(nascosto);
        });
    });
    conta();
}

const scaricaModelli = document.querySelector('[data-mg-modelli][data-scarica="1"]');
if (scaricaModelli) {
    let ultimo = "";
    const orologio = setInterval(async () => {
        if (!vivo) {
            clearInterval(orologio);
            return;
        }
        if (document.hidden) return;
        let dati;
        try { dati = await (await fetch("/api/miglioramento/modelli")).json(); } catch (errore) { return; }
        const barra = scaricaModelli.querySelector("[data-barra]");
        if (barra) barra.style.width = `${dati.percento_tutto || 0}%`;
        const segno = `${dati.adesso}|${dati.aspetta_la_rete}|${(dati.fatti_modelli || []).length}`;
        if (!dati.sta_lavorando || (ultimo && segno !== ultimo)) {
            clearInterval(orologio);
            location.reload();
        }
        ultimo = segno;
    }, 1500);
}

const COPIATI_MS = 3000;
const tecnici = document.querySelector("[data-mg-copia]");
if (tecnici && !tecnici.dataset.pronto) {
    tecnici.dataset.pronto = "1";
    const testa = tecnici.parentElement;
    const riserva = testa.querySelector("[data-mg-riserva]");
    const testo = testa.querySelector("[data-mg-resoconto]");
    const detto = testa.querySelector("[data-mg-detto]");
    const larga = (nome) => {
        const pezzo = tecnici.querySelector(nome);
        const riga = document.createRange();
        riga.selectNodeContents(pezzo);
        tecnici.style.width = `${Math.ceil(riga.getBoundingClientRect().width) + 36}px`;
    };
    let orologio;
    tecnici.addEventListener("click", async () => {
        if (tecnici.hasAttribute("aria-busy")) return;
        tecnici.setAttribute("aria-busy", "true");
        const preso = chiedi("/api/miglioramento/resoconto").then((r) => r.testo || "");
        try {
            const copiato = await copiaNegliAppunti(preso);
            riserva.hidden = copiato;
            if (!copiato) {
                testo.textContent = await preso;
                seleziona(testo);
                return;
            }
            larga(".mg-t-prima");
            tecnici.getBoundingClientRect();
            tecnici.classList.add("copiati");
            larga(".mg-t-dopo");
            detto.textContent = "Copiati!";
            clearTimeout(orologio);
            orologio = setTimeout(() => {
                tecnici.classList.remove("copiati");
                larga(".mg-t-prima");
                detto.textContent = "";
            }, COPIATI_MS);
        } catch (errore) {
            riserva.hidden = false;
            testo.textContent = errore.message;
        } finally {
            tecnici.removeAttribute("aria-busy");
        }
    });
}

const QUALE_SCHEDA = "miglioramento.scheda";
const linguette = [...document.querySelectorAll("[data-mg-scheda]")];
if (linguette.length) {
    const segno = document.querySelector(".mg-segno-scheda");
    const misura = () => {
        const accesa = linguette.find((l) => l.getAttribute("aria-selected") === "true");
        segno.style.width = `${accesa.offsetWidth}px`;
        segno.style.transform = `translateX(${accesa.offsetLeft}px)`;
    };
    const apri = (nome, muovi) => {
        linguette.forEach((l) => {
            const sua = l.dataset.mgScheda === nome;
            l.setAttribute("aria-selected", String(sua));
            l.tabIndex = sua ? 0 : -1;
            const pannello = document.getElementById(l.getAttribute("aria-controls"));
            pannello.hidden = !sua;
            pannello.classList.toggle("arriva", sua && muovi);
        });
        misura();
        try { sessionStorage.setItem(QUALE_SCHEDA, nome); } catch (errore) { return; }
    };
    let ricordata = null;
    try { ricordata = sessionStorage.getItem(QUALE_SCHEDA); } catch (errore) { ricordata = null; }
    const nomi = linguette.map((l) => l.dataset.mgScheda);
    apri(nomi.includes(ricordata) ? ricordata : nomi[0], false);
    linguette.forEach((l, i) => {
        l.addEventListener("click", () => apri(l.dataset.mgScheda, true));
        l.addEventListener("keydown", (evento) => {
            const passo = { ArrowRight: 1, ArrowLeft: -1 }[evento.key];
            if (!passo) return;
            evento.preventDefault();
            evento.stopPropagation();
            const altra = linguette[(i + passo + linguette.length) % linguette.length];
            apri(altra.dataset.mgScheda, true);
            altra.focus();
        });
    });
    new ResizeObserver(misura).observe(segno.parentElement);
}

righeAPezzi(document.querySelector(".pagina-miglioramento") || document);
