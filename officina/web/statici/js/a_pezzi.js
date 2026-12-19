export const MARGINE = 600;

export function chiScorre(elemento) {
    return elemento.closest(".zona-principale");
}

export function quantiPerVista(contenitore, ultimo, radice = chiScorre(contenitore)) {
    const stile = getComputedStyle(contenitore);
    const colonne = stile.display.includes("grid")
        ? Math.max(1, stile.gridTemplateColumns.split(" ").filter(Boolean).length)
        : 1;
    const alta = ultimo.getBoundingClientRect().height
        + (parseFloat(getComputedStyle(ultimo).marginTop) || 0)
        + (parseFloat(stile.rowGap) || 0);
    if (alta < 1) return colonne;
    const vista = (radice ? radice.clientHeight : window.innerHeight) + MARGINE;
    return colonne * Math.ceil(vista / alta);
}

export function aPezzi(contenitore, { ultimo, aggiungi }) {
    const radice = chiScorre(contenitore);
    let osservato = null;
    const osservatore = new IntersectionObserver((voci) => {
        if (!voci.some((voce) => voce.isIntersecting && voce.target === osservato)) return;
        const fondo = ultimo();
        if (!fondo || !aggiungi(quantiPerVista(contenitore, fondo, radice))) {
            ferma();
            return;
        }
        segui();
    }, { root: radice, rootMargin: `${MARGINE}px` });

    function segui() {
        if (osservato) osservatore.unobserve(osservato);
        osservato = ultimo();
        if (osservato) osservatore.observe(osservato);
    }

    function ferma() {
        osservatore.disconnect();
        osservato = null;
    }

    segui();
    return { segui, ferma };
}

export function righeAPezzi(dove = document) {
    dove.querySelectorAll("template[data-a-pezzi]").forEach((scorta) => {
        const elenco = scorta.parentElement;
        aPezzi(elenco, {
            ultimo: () => scorta.previousElementSibling,
            aggiungi: (quanti) => {
                scorta.before(...[...scorta.content.children].slice(0, quanti));
                if (scorta.content.children.length) return true;
                scorta.remove();
                return false;
            },
        });
    });
}
