const ATTESA_DEL_PONTE_MS = 1500;
const DOPO_COPIATO_MS = 2500;
const DOPO_NON_COPIATO_MS = 10000;
const NON_COPIATO = "Non copiato: il testo è selezionato qui sotto, premi Ctrl+C";

const etichette = new WeakMap();
const orologi = new WeakMap();
const occupati = new WeakSet();

function ponte() {
    return window.pywebview && window.pywebview.api && window.pywebview.api.copia_negli_appunti;
}

function aspettaIlPonte() {
    if (ponte() || !window.pywebview) return Promise.resolve();
    return new Promise((fatto) => {
        const fine = setTimeout(fatto, ATTESA_DEL_PONTE_MS);
        window.addEventListener("pywebviewready", () => { clearTimeout(fine); fatto(); }, { once: true });
    });
}

function colBrowser(pronto) {
    const appunti = navigator.clipboard;
    try {
        if (appunti && appunti.write && typeof ClipboardItem !== "undefined") {
            const pezzo = pronto.then((testo) => new Blob([testo], { type: "text/plain" }));
            return appunti.write([new ClipboardItem({ "text/plain": pezzo })]).then(() => true, () => false);
        }
        if (appunti && appunti.writeText) {
            return pronto.then((testo) => appunti.writeText(testo)).then(() => true, () => false);
        }
    } catch (e) {
        return Promise.resolve(false);
    }
    return Promise.resolve(false);
}

async function colProgramma(testo, segreto = false) {
    await aspettaIlPonte();
    if (!ponte()) return false;
    const esito = await window.pywebview.api.copia_negli_appunti(testo, segreto).catch(() => null);
    return Boolean(esito && esito.copiato);
}

export async function copiaNegliAppunti(testo) {
    const pronto = Promise.resolve(testo).then(String);
    if (await colBrowser(pronto)) return true;
    return colProgramma(await pronto);
}

export function seleziona(elemento) {
    const dettagli = elemento.closest("details");
    if (dettagli) dettagli.open = true;
    const scelta = document.createRange();
    scelta.selectNodeContents(elemento);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(scelta);
    elemento.scrollIntoView({ block: "nearest" });
}

function scrivi(tasto, parola, perQuanto) {
    clearTimeout(orologi.get(tasto));
    tasto.textContent = parola;
    if (perQuanto) orologi.set(tasto, setTimeout(() => { tasto.textContent = etichette.get(tasto); }, perQuanto));
}

export async function copiaDalTasto(tasto, testo, { prendi = null, fatto = "Copiato", segreto = false } = {}) {
    if (occupati.has(tasto)) return false;
    if (!etichette.has(tasto)) etichette.set(tasto, tasto.textContent);
    occupati.add(tasto);
    tasto.setAttribute("aria-busy", "true");
    const pronto = Promise.resolve(prendi ? prendi() : testo.textContent).then(String);
    pronto.catch(() => {});
    if (prendi) scrivi(tasto, "Preparo…", 0);
    try {
        let copiato = segreto ? false : await colBrowser(pronto);
        let scritto;
        try {
            scritto = await pronto;
        } catch (errore) {
            scrivi(tasto, errore.message || "Non sono riuscito a preparare il testo.", DOPO_NON_COPIATO_MS);
            return false;
        }
        if (!copiato) copiato = await colProgramma(scritto, segreto);
        if (!copiato && segreto) copiato = await colBrowser(pronto);
        if (copiato) {
            scrivi(tasto, fatto, DOPO_COPIATO_MS);
            return true;
        }
        seleziona(testo);
        scrivi(tasto, NON_COPIATO, DOPO_NON_COPIATO_MS);
        return false;
    } finally {
        occupati.delete(tasto);
        tasto.removeAttribute("aria-busy");
    }
}
