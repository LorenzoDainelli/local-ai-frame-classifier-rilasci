const ATTESA_DEL_PONTE_MS = 1500;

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

export async function copiaNegliAppunti(testo) {
    await aspettaIlPonte();
    if (ponte()) {
        const esito = await window.pywebview.api.copia_negli_appunti(String(testo)).catch(() => null);
        if (esito && esito.copiato) return true;
    }
    try {
        await navigator.clipboard.writeText(String(testo));
        return true;
    } catch (e) {
        return false;
    }
}

export function seleziona(elemento) {
    const dettagli = elemento.closest("details");
    if (dettagli) dettagli.open = true;
    const scelta = document.createRange();
    scelta.selectNodeContents(elemento);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(scelta);
}
