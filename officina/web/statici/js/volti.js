import { mandaModulo } from "/statici/js/comune.js";

const finestra = document.getElementById("volto-intero");
const foto = finestra?.querySelector("img");
const riquadro = finestra?.querySelector(".vo-riquadro");
const testo = document.getElementById("volto-intero-testo");

function mostra(tasto) {
    const [x, y, larga, alta] = JSON.parse(tasto.dataset.riquadro);
    riquadro.hidden = true;
    testo.textContent = "Apro la foto…";
    foto.onload = () => {
        riquadro.style.left = `${x * 100}%`;
        riquadro.style.top = `${y * 100}%`;
        riquadro.style.width = `${larga * 100}%`;
        riquadro.style.height = `${alta * 100}%`;
        riquadro.hidden = false;
        testo.textContent = "";
    };
    foto.onerror = () => { testo.textContent = "Questa foto non si è lasciata aprire."; };
    foto.src = `/volto/${tasto.dataset.voltoIntero}/intera`;
    if (!finestra.open) finestra.showModal();
}

finestra?.addEventListener("close", () => {
    foto.onload = foto.onerror = null;
    foto.removeAttribute("src");
});

const scelti = () => [...document.querySelectorAll("[data-volto]:checked")].map((casella) => casella.value);
const nonVolto = document.getElementById("non-e-un-volto");

function contaScelti() {
    if (!nonVolto) return;
    const quanti = scelti().length;
    nonVolto.disabled = quanti === 0;
    nonVolto.querySelector("[data-quanti]").textContent = quanti ? ` · ${quanti}` : "";
}

document.addEventListener("change", (evento) => {
    if (evento.target.matches("[data-volto]")) contaScelti();
});
window.addEventListener("pageshow", contaScelti);
contaScelti();

nonVolto?.addEventListener("click", async () => {
    const quali = scelti();
    if (!quali.length) return;
    nonVolto.disabled = true;
    const fatto = await mandaModulo("/api/persone/non-e-un-volto", { volti: quali.join(","), persona: nonVolto.dataset.persona });
    if (fatto.persona_vuota && nonVolto.dataset.dopo) window.location.href = nonVolto.dataset.dopo;
    else window.location.reload();
});

document.addEventListener("click", async (evento) => {
    const lente = evento.target.closest("[data-volto-intero]");
    if (lente) {
        evento.preventDefault();
        mostra(lente);
        return;
    }
    const rimetti = evento.target.closest("[data-rimetti-volto]");
    if (!rimetti) return;
    rimetti.disabled = true;
    await mandaModulo(`/api/persone/non-volti/${rimetti.dataset.rimettiVolto}/rimetti`, {});
    window.location.reload();
});
