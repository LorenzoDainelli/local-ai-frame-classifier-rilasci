import { manda } from "/statici/js/comune.js";

const pagina = document.getElementById("tt-pagina");
const $ = (id) => document.getElementById(id);
const mattonelle = [...pagina.querySelectorAll(".tt-mattonella")];
const scelti = [];
let domanda = 0;

function avvisa(testo) {
    const avviso = $("tt-avviso");
    if (!avviso) return;
    avviso.textContent = testo || "";
    avviso.hidden = !testo;
}

function disegna() {
    if (!mattonelle.length) return;
    mattonelle.forEach((m) => {
        const dove = scelti.indexOf(Number(m.dataset.scatto));
        m.setAttribute("aria-pressed", dove >= 0 ? "true" : "false");
        m.querySelector(".tt-spunta").textContent = dove >= 0 ? String(dove + 1) : "";
    });
    const quanti = scelti.length;
    $("tt-presi").textContent = quanti === 0 ? "Scegli due o più tagli."
        : quanti === 1 ? "1 taglio scelto: scegli il prossimo." : `${quanti} tagli scelti, in quest'ordine.`;
    $("tt-va").textContent = quanti > 1 ? "✓ Si uniscono senza perdite" : "";
    $("tt-unisci").disabled = quanti < 2;
    $("tt-editor").disabled = quanti < 2;
}

function spegni(no) {
    const perche = new Map(no.map((n) => [n.scatto, n.perche]));
    mattonelle.forEach((m) => {
        const motivo = perche.get(Number(m.dataset.scatto));
        m.classList.toggle("non-va", Boolean(motivo));
        m.setAttribute("aria-disabled", motivo ? "true" : "false");
        m.title = motivo ? `Non si unisce senza perdite: ${motivo}` : "";
    });
}

async function controlla() {
    const numero = ++domanda;
    if (!scelti.length) {
        spegni([]);
        return;
    }
    const altri = mattonelle.map((m) => Number(m.dataset.scatto)).filter((s) => s !== scelti[0]);
    if (!altri.length) return;
    try {
        const esito = await manda("/api/tagli/prova-l-unione", { scatti: [scelti[0], ...altri] });
        if (numero !== domanda) return;
        spegni(esito.no || []);
        avvisa("");
    } catch (errore) {
        if (numero !== domanda) return;
        avvisa(errore.message);
    }
}

mattonelle.forEach((m) => m.addEventListener("click", () => {
    if (m.classList.contains("non-va")) return;
    const scatto = Number(m.dataset.scatto);
    const dove = scelti.indexOf(scatto);
    const primo = scelti[0];
    if (dove >= 0) scelti.splice(dove, 1); else scelti.push(scatto);
    $("tt-editor")?.addEventListener("click", () => {
    if (scelti.length < 2) return;
    window.location.href = `/ritocco/tagli/anteprima?scatti=${scelti.join(",")}`;
});

disegna();
    if (scelti[0] !== primo) controlla();
}));

$("tt-unisci")?.addEventListener("click", async () => {
    const tasto = $("tt-unisci");
    tasto.disabled = true;
    tasto.textContent = "Unisco…";
    avvisa("");
    try {
        const esito = await manda("/api/tagli/unisci", { scatti: scelti });
        window.location.href = esito.indirizzo;
    } catch (errore) {
        avvisa(errore.message);
        tasto.textContent = "Unisci";
        $("tt-editor")?.addEventListener("click", () => {
    if (scelti.length < 2) return;
    window.location.href = `/ritocco/tagli/anteprima?scatti=${scelti.join(",")}`;
});

disegna();
    }
});

$("tt-editor")?.addEventListener("click", () => {
    if (scelti.length < 2) return;
    window.location.href = `/ritocco/tagli/anteprima?scatti=${scelti.join(",")}`;
});

disegna();
