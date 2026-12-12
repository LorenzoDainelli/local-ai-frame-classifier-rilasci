const testo = document.getElementById("tempi-testo");
const copia = document.getElementById("tempi-copia");
const azzera = document.getElementById("tempi-azzera");

async function chiedi(indirizzo, opzioni = {}) {
    const risposta = await fetch(indirizzo, { headers: { accept: "application/json" }, ...opzioni });
    let dati = {};
    try { dati = await risposta.json(); } catch (e) { dati = {}; }
    if (!risposta.ok) throw new Error(dati.messaggio || "Qualcosa non va.");
    return dati;
}

function torna(tasto, parola) {
    setTimeout(() => { tasto.textContent = parola; }, 2500);
}

async function prendiITempi() {
    const pezzi = [(await chiedi("/api/tempi")).testo];
    try { pezzi.push((await chiedi("/__schermo/tempi")).testo); } catch (e) { pezzi.push("Collegamento col portatile: non usato da qui."); }
    testo.textContent = pezzi.join("\n\n");
    return testo.textContent;
}

function seleziona() {
    testo.closest("details").open = true;
    const scelta = document.createRange();
    scelta.selectNodeContents(testo);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(scelta);
    copia.textContent = "Selezionato: premi Ctrl+C";
}

copia?.addEventListener("click", async () => {
    const pronto = prendiITempi();
    pronto.catch(() => {});
    try {
        if (typeof ClipboardItem === "undefined" || !navigator.clipboard?.write) throw new Error("niente appunti");
        await navigator.clipboard.write([new ClipboardItem({ "text/plain": pronto.then((t) => new Blob([t], { type: "text/plain" })) })]);
        copia.textContent = "Copiato";
    } catch (e) {
        try {
            await pronto;
        } catch (e2) {
            copia.textContent = e2.message;
            torna(copia, "Copia i tempi");
            return;
        }
        try {
            await navigator.clipboard.writeText(testo.textContent);
            copia.textContent = "Copiato";
        } catch (e3) {
            seleziona();
        }
    }
    torna(copia, "Copia i tempi");
});

azzera?.addEventListener("click", async () => {
    try {
        await chiedi("/api/tempi/azzera", { method: "POST" });
        testo.textContent = "Premi «Copia i tempi».";
        azzera.textContent = "Ricominciato";
    } catch (e) {
        azzera.textContent = e.message;
    }
    torna(azzera, "Ricomincia");
});
