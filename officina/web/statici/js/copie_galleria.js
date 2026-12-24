import { chiedi, mandaModulo } from "/statici/js/comune.js";

const riga = document.querySelector("[data-copie-galleria]");

if (riga) {
    const testo = riga.querySelector("[data-copie-testo]");
    const conta = riga.querySelector("[data-copie-conta]");
    const crea = riga.querySelector("[data-copie-crea]");
    const ferma = riga.querySelector("[data-copie-ferma]");

    const di = (parole) => {
        testo.textContent = parole;
        testo.hidden = false;
    };

    const mostra = (stato) => {
        di(stato.testo);
        conta.textContent = stato.accese ? "A che punto sono" : "Quanto spazio serve";
        crea.hidden = stato.accese || !stato.si_puo;
        ferma.hidden = !stato.accese;
    };

    const premi = (tasto, chiama, poi) => tasto.addEventListener("click", async () => {
        tasto.disabled = true;
        tasto.classList.add("sta-partendo");
        try {
            mostra(await chiama());
        } catch (errore) {
            di(errore.message);
        } finally {
            tasto.disabled = false;
            tasto.classList.remove("sta-partendo");
            if (tasto.hidden) (poi.hidden ? conta : poi).focus();
        }
    });

    premi(conta, () => chiedi("/api/copie-galleria"), conta);
    premi(crea, () => mandaModulo("/api/copie-galleria", {}), ferma);
    premi(ferma, () => mandaModulo("/api/copie-galleria/ferma", {}), conta);
}
