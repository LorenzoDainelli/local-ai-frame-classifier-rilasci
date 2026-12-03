(() => {
    const COL_CONTROL = new Set(["r", "p", "s", "u", "o", "j", "h", "=", "+", "-", "_", "0"]);
    const DA_SOLI = new Set(["F5", "F7", "BrowserRefresh", "BrowserHome", "BrowserSearch", "BrowserFavorites"]);

    function daBloccare(evento) {
        if (DA_SOLI.has(evento.key)) return true;
        if (!(evento.ctrlKey || evento.metaKey) || evento.altKey) return false;
        return COL_CONTROL.has(String(evento.key).toLowerCase());
    }

    window.addEventListener("keydown", (evento) => {
        if (daBloccare(evento)) evento.preventDefault();
    });

    function collegamentoDiCasa(evento) {
        const link = evento.target instanceof Element ? evento.target.closest("a[href]") : null;
        if (!link || link.hasAttribute("download")) return null;
        const indirizzo = new URL(link.href, location.href);
        return indirizzo.origin === location.origin ? indirizzo : null;
    }

    window.addEventListener("click", (evento) => {
        if (evento.defaultPrevented || evento.button !== 0) return;
        if (!(evento.ctrlKey || evento.metaKey || evento.shiftKey)) return;
        const indirizzo = collegamentoDiCasa(evento);
        if (!indirizzo) return;
        evento.preventDefault();
        location.href = indirizzo.pathname + indirizzo.search + indirizzo.hash;
    });

    window.addEventListener("auxclick", (evento) => {
        if (evento.button === 1 && collegamentoDiCasa(evento)) evento.preventDefault();
    });

    window.addEventListener("dragstart", (evento) => {
        const chi = evento.target instanceof Element ? evento.target : null;
        if (!chi || chi.closest("[draggable=true]")) return;
        if (chi.closest("img, a, svg, video")) evento.preventDefault();
    });
})();
