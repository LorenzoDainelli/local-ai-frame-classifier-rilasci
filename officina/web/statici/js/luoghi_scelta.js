import { crea, nomeCompleto, semplice } from "/statici/js/luoghi_comune.js";

const CAMPI = "input[data-scegli-luogo]";
const QUANTI = 200;
const LARGO = 460;
const MARGINE = 12;

export function scegliIlLuogo(leggi) {
    const lista = crea("div", "lu-scelta");
    lista.id = "lu-scelta";
    lista.setAttribute("role", "listbox");
    lista.setAttribute("aria-label", "I tuoi luoghi");
    lista.setAttribute("popover", "manual");
    let campo = null;
    let attiva = -1;

    const voci = () => [...lista.querySelectorAll("[role=option]")];

    function trova(testo) {
        const { luoghi } = leggi();
        const parole = semplice(testo).split(/[\s›]+/).filter(Boolean);
        const buoni = luoghi.filter((voce) => {
            const dove = semplice(nomeCompleto(voce));
            return parole.every((parola) => dove.includes(parola));
        });
        if (!parole.length) return buoni;
        const nelNome = (voce) => (parole.every((parola) => semplice(voce.nome).includes(parola)) ? 0 : 1);
        return buoni.sort((a, b) => nelNome(a) - nelNome(b));
    }

    function posiziona() {
        if (!campo) return;
        const qui = campo.getBoundingClientRect();
        if (!campo.isConnected || qui.bottom < 0 || qui.top > window.innerHeight) { chiudi(); return; }
        const largo = Math.min(Math.max(qui.width, LARGO), window.innerWidth - 2 * MARGINE);
        const sotto = window.innerHeight - qui.bottom - MARGINE;
        const sopra = qui.top - MARGINE;
        const inGiu = sotto >= 260 || sotto >= sopra;
        lista.style.width = `${largo}px`;
        lista.style.left = `${Math.max(MARGINE, Math.min(qui.left, window.innerWidth - largo - MARGINE))}px`;
        lista.style.maxHeight = `${Math.min(420, (inGiu ? sotto : sopra) - 4)}px`;
        lista.style.top = inGiu ? `${qui.bottom + 4}px` : "auto";
        lista.style.bottom = inGiu ? "auto" : `${window.innerHeight - qui.top + 4}px`;
    }

    function accendi(quale) {
        const tutte = voci();
        attiva = tutte.length ? (quale + tutte.length) % tutte.length : -1;
        tutte.forEach((voce, numero) => voce.setAttribute("aria-selected", numero === attiva ? "true" : "false"));
        if (attiva >= 0) {
            tutte[attiva].scrollIntoView({ block: "nearest" });
            campo.setAttribute("aria-activedescendant", tutte[attiva].id);
        } else campo.removeAttribute("aria-activedescendant");
    }

    function riempi(tutti) {
        const trovati = trova(tutti ? "" : campo.value);
        lista.replaceChildren();
        trovati.slice(0, QUANTI).forEach((voce, numero) => {
            const riga = crea("div", "lu-scelta-voce");
            riga.id = `lu-scelta-${numero}`;
            riga.setAttribute("role", "option");
            riga.setAttribute("aria-selected", "false");
            riga.dataset.valore = nomeCompleto(voce);
            riga.append(crea("b", "", voce.nome));
            if (voce.percorso) riga.append(crea("span", "minuscolo tenue", voce.percorso));
            lista.append(riga);
        });
        if (!trovati.length) {
            lista.append(crea("p", "piccolo tenue", leggi().luoghi.length
                ? "Nessun luogo con questo nome. Per aggiungerlo premi «Nuovo luogo» in alto."
                : "Non hai ancora luoghi. Per aggiungere il primo premi «Nuovo luogo» in alto."));
        }
        if (trovati.length > QUANTI) lista.append(crea("p", "minuscolo tenue", "Ce ne sono altri: scrivi una parte del nome."));
        lista.scrollTop = 0;
        attiva = -1;
        campo.removeAttribute("aria-activedescendant");
    }

    function apri(quale, tutti = Boolean(leggi().luogoScritto(quale.value))) {
        campo = quale;
        const casa = campo.closest("dialog") || document.body;
        if (lista.parentElement !== casa) casa.append(lista);
        campo.setAttribute("aria-controls", lista.id);
        campo.setAttribute("aria-expanded", "true");
        riempi(tutti);
        if (!lista.matches(":popover-open")) lista.showPopover();
        posiziona();
    }

    function chiudi() {
        if (!campo) return;
        campo.setAttribute("aria-expanded", "false");
        campo.removeAttribute("aria-activedescendant");
        campo = null;
        if (lista.isConnected && lista.matches(":popover-open")) lista.hidePopover();
    }

    function perEsteso(quale) {
        const { perId, luogoScritto } = leggi();
        const posto = perId.get(luogoScritto(quale.value));
        let riga = quale.parentElement.querySelector(":scope > .lu-scelto");
        if (!posto) { riga?.remove(); return; }
        if (!riga) {
            riga = crea("p", "lu-scelto piccolo");
            if (quale.closest("dialog")) quale.after(riga);
            else quale.parentElement.append(riga);
        }
        riga.replaceChildren("Hai scelto: ", crea("b", "", nomeCompleto(posto)));
    }

    function prendi(riga) {
        const quale = campo;
        quale.value = riga.dataset.valore;
        chiudi();
        perEsteso(quale);
    }

    lista.addEventListener("pointerdown", (evento) => { if (evento.target.closest("[role=option]")) evento.preventDefault(); });
    lista.addEventListener("mousedown", (evento) => evento.preventDefault());
    lista.addEventListener("click", (evento) => {
        const riga = evento.target.closest("[role=option]");
        if (riga && campo) prendi(riga);
    });
    document.addEventListener("focusin", (evento) => { if (evento.target.matches?.(CAMPI)) apri(evento.target); });
    document.addEventListener("click", (evento) => {
        if (evento.target.matches?.(CAMPI) && !campo) apri(evento.target);
    });
    document.addEventListener("focusout", (evento) => { if (evento.target === campo) chiudi(); });
    document.addEventListener("input", (evento) => {
        if (!evento.target.matches?.(CAMPI)) return;
        perEsteso(evento.target);
        if (leggi().luogoScritto(evento.target.value) && trova(evento.target.value).length === 1) chiudi();
        else apri(evento.target, false);
    });
    document.addEventListener("reset", (evento) => {
        for (const riga of evento.target.querySelectorAll(".lu-scelto")) riga.remove();
    });
    document.addEventListener("keydown", (evento) => {
        if (!evento.target.matches?.(CAMPI)) return;
        if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
            evento.preventDefault();
            if (!campo) apri(evento.target, false);
            const giu = evento.key === "ArrowDown";
            accendi(attiva < 0 ? (giu ? 0 : -1) : attiva + (giu ? 1 : -1));
        } else if (evento.key === "Enter" && campo) {
            const tutte = voci();
            const unica = tutte.length === 1 && !leggi().luogoScritto(campo.value) && campo.value.trim() ? tutte[0] : null;
            const riga = tutte[attiva] || unica;
            if (riga) { evento.preventDefault(); prendi(riga); }
        } else if (evento.key === "Escape" && campo) {
            evento.preventDefault();
            evento.stopPropagation();
            chiudi();
        }
    }, true);
    window.addEventListener("scroll", (evento) => { if (evento.target !== lista) posiziona(); }, true);
    window.addEventListener("resize", posiziona);
}
