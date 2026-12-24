import { scriviAvanzamento } from "/statici/js/avanzamento.js";
import { chiedi, manda } from "/statici/js/comune.js";

const riga = document.querySelector("[data-modelli-togli]");
const OGNI = 3000;
const MINIMO_DA_DIRE = 1e8;

const gb = (byte) => `${(byte / 1e9).toLocaleString("it-IT", { maximumFractionDigits: 1 })} GB`;

function frase(stato) {
    if (stato.sta_lavorando) {
        const ultima = (stato.righe || []).slice(-1)[0] || "Comincio a scaricare…";
        if (!(stato.byte_totali >= MINIMO_DA_DIRE)) return ultima;
        return `Arrivati ${gb(stato.byte_totali - stato.byte_mancano)} di ${gb(stato.byte_totali)} · ${ultima}`;
    }
    if (stato.guasto) return stato.guasto.split("\n")[0];
    if (stato.in_casa) return `Arrivati tutti: ${gb(stato.byte_totali)}.`;
    const liberi = stato.byte_liberi == null ? "" : ` Liberi sul disco: ${gb(stato.byte_liberi)}.`;
    const da = stato.byte_mancano < stato.byte_totali ? "Mancano" : "Da scaricare:";
    return `${da} ${gb(stato.byte_mancano)}.${liberi}`;
}

function scrivi(stato) {
    riga.querySelector("[data-modelli-togli-avvia]").hidden = stato.sta_lavorando || stato.in_casa;
    riga.querySelector("[data-modelli-togli-ferma]").hidden = !stato.sta_lavorando;
    const detto = riga.querySelector("[data-modelli-togli-stato]");
    const testo = frase(stato);
    if (detto.textContent !== testo) detto.textContent = testo;
    scriviAvanzamento(riga.querySelector("[data-modelli-togli-avanza]"), stato);
    clearTimeout(riga.tra);
    if (stato.sta_lavorando) riga.tra = setTimeout(guarda, OGNI);
}

async function chiama(cosa, riprova = false) {
    try {
        scrivi(await cosa());
    } catch (errore) {
        riga.querySelector("[data-modelli-togli-stato]").textContent = errore.message;
        if (!riprova && !errore.zitto) return;
        clearTimeout(riga.tra);
        riga.tra = setTimeout(guarda, OGNI);
    }
}

function guarda() {
    return chiama(() => chiedi("/api/modelli-togli"), true);
}

if (riga) {
    riga.querySelector("[data-modelli-togli-avvia]").addEventListener("click",
        () => chiama(() => manda("/api/modelli-togli/avvia", {})));
    riga.querySelector("[data-modelli-togli-ferma]").addEventListener("click",
        () => chiama(() => manda("/api/modelli-togli/ferma", {})));
    guarda();
}
