import { chiediSeSi } from "./finestrina.js";

const barra = document.getElementById("pe-barra-unisci");
const testo = barra?.querySelector("[data-unisci-testo]");
const avanti = barra?.querySelector("[data-unisci-avanti]");
const via = barra?.querySelector("[data-ignora-scelti]");
const scelti = new Set();
let fase = "";

function facce() {
    return [...document.querySelectorAll(".pe-faccia[data-gruppo]")];
}

function nomeDi(faccia) {
    return faccia.querySelector("b")?.textContent || "questa persona";
}

function facceScelte() {
    return facce().filter((faccia) => scelti.has(faccia.dataset.gruppo));
}

function tuttiIgnorati() {
    const quali = facceScelte();
    return quali.length > 0 && quali.every((faccia) => faccia.dataset.ignorata);
}

function puoIgnorare() {
    const quali = facceScelte();
    if (!quali.length || quali.some((faccia) => faccia.dataset.haNome)) return false;
    return !tuttiIgnorati() || quali.length > 1;
}

function disegna() {
    document.body.classList.toggle("pe-sceglie", fase === "spunta");
    document.body.classList.toggle("pe-sceglie-meta", fase === "meta");
    facce().forEach((faccia) => faccia.classList.toggle("scelto", scelti.has(faccia.dataset.gruppo)));
    if (!barra) return;
    barra.hidden = !fase;
    if (fase === "spunta") {
        testo.textContent = scelti.size
            ? `${scelti.size} ${scelti.size === 1 ? "gruppo spuntato" : "gruppi spuntati"}. Cosa ne faccio?`
            : "Clicca i gruppi che sono la stessa persona.";
        via.hidden = false;
        via.disabled = !puoIgnorare();
        via.textContent = tuttiIgnorati() ? "Sono la stessa persona" : "Non m'interessa";
        via.title = facceScelte().some((faccia) => faccia.dataset.haNome)
            ? "Hai spuntato anche una persona con un nome: toglila per usare questo tasto." : "";
        avanti.hidden = false;
        avanti.disabled = scelti.size === 0 || !facce().some((faccia) => faccia.dataset.haNome);
    } else if (fase === "meta") {
        testo.textContent = "Ora clicca la persona con il nome in cui vanno.";
        avanti.hidden = true;
        via.hidden = true;
    }
}

function smetti() {
    fase = "";
    scelti.clear();
    disegna();
}

async function unisciIn(faccia) {
    const verso = faccia.dataset.gruppo;
    const gruppi = [...scelti].filter((id) => id !== verso);
    if (!gruppi.length) return;
    const si = await chiediSeSi({
        titolo: `Unire ${gruppi.length === 1 ? "il gruppo" : `${gruppi.length} gruppi`} in «${nomeDi(faccia)}»?`,
        sotto: "Nessun volto si cancella: se sbagli, dalla persona usi «non è lui».",
        tasto: "Unisci",
    });
    if (!si) return;
    const dati = new FormData();
    gruppi.forEach((id) => dati.append("gruppi", id));
    dati.append("verso", verso);
    const risposta = await fetch("/persone/unisci", { method: "POST", body: dati });
    if (risposta.ok) location.reload();
}

async function ignoraScelti() {
    if (!puoIgnorare()) return;
    const quanti = scelti.size;
    const gia = tuttiIgnorati();
    const insieme = "Diventano una persona sola: spunta insieme solo gruppi della stessa persona.";
    const resta = "Foto e volti restano, e con «Rimetti» torna fra le persone.";
    const si = await chiediSeSi({
        titolo: gia ? `Unire ${quanti} ignorati in uno solo?`
            : `Mettere ${quanti === 1 ? "il gruppo" : `${quanti} gruppi`} fra gli ignorati?`,
        sotto: quanti > 1 ? `${insieme} ${resta}` : resta,
        tasto: gia ? "Unisci" : "Non m'interessa",
    });
    if (!si) return;
    const dati = new FormData();
    scelti.forEach((id) => dati.append("gruppi", id));
    const risposta = await fetch("/persone/ignora", { method: "POST", body: dati });
    if (risposta.ok) location.reload();
}

via?.addEventListener("click", ignoraScelti);

document.querySelectorAll("[data-unisci-via]").forEach((tasto) => {
    tasto.addEventListener("click", () => {
        fase = fase ? "" : "spunta";
        scelti.clear();
        disegna();
        barra?.scrollIntoView({ block: "nearest" });
    });
});

avanti?.addEventListener("click", () => {
    if (!scelti.size) return;
    fase = "meta";
    disegna();
    document.getElementById("pe-linguetta-persone")?.click();
});

barra?.querySelector("[data-unisci-annulla]")?.addEventListener("click", smetti);

document.addEventListener("keydown", (evento) => {
    if (evento.key === "Escape" && fase) smetti();
});

document.addEventListener("click", (evento) => {
    if (!fase) return;
    const faccia = evento.target.closest(".pe-faccia[data-gruppo]");
    if (!faccia) return;
    evento.preventDefault();
    const id = faccia.dataset.gruppo;
    if (fase === "spunta") {
        if (scelti.has(id)) scelti.delete(id); else scelti.add(id);
        disegna();
    } else if (fase === "meta" && faccia.dataset.haNome) {
        unisciIn(faccia);
    }
}, true);
