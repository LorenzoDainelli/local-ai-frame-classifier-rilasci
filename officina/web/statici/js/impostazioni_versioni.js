const pagina = document.getElementById("pagina-impostazioni");
const sezioni = [...(pagina?.querySelectorAll(".due-colonne > div > section[id]") || [])];
const voci = [...document.querySelectorAll("#indice a[href^='#']")];

function sezioneDi(indirizzo) {
    const quale = decodeURIComponent((indirizzo || "").replace(/^#/, ""));
    return sezioni.find((sezione) => sezione.id === quale && !sezione.hidden) || null;
}

function unGruppoAllaVolta() {
    const campo = document.getElementById("imp-cerca");
    let filtra = null;
    sezioni.forEach((sezione) => {
        const titolo = sezione.querySelector(":scope > h2");
        const icona = voci.find((voce) => voce.getAttribute("href") === `#${sezione.id}`)?.querySelector(".imp-ico");
        if (titolo && icona && !titolo.querySelector(".imp-ico")) titolo.prepend(icona.cloneNode(true));
        if (sezione.id === "c7") sezione.classList.add("imp-rossa");
    });
    const mostra = (sezione, scrivi = true) => {
        const scelta = sezione || sezioni.find((altra) => !altra.hidden && altra.id !== "programma") || sezioni[0];
        sezioni.forEach((altra) => altra.classList.toggle("in-vista", altra === scelta));
        voci.forEach((voce) => voce.classList.toggle("qui", voce.getAttribute("href") === `#${scelta.id}`));
        if (campo?.value) { campo.value = ""; filtra?.(); }
        if (scrivi) history.replaceState(null, "", `#${scelta.id}`);
        pagina.querySelector(".zona-principale, .pagina")?.scrollTo?.(0, 0);
    };
    voci.forEach((voce) => voce.addEventListener("click", (evento) => {
        const sezione = sezioneDi(voce.getAttribute("href"));
        if (!sezione) return;
        evento.preventDefault();
        mostra(sezione);
    }));
    window.addEventListener("hashchange", () => mostra(sezioneDi(location.hash), false));
    window.addEventListener("programma-collegato", () => {
        const chiesta = sezioneDi(location.hash);
        if (chiesta && chiesta.id === "programma") mostra(chiesta, false);
    });
    mostra(sezioneDi(location.hash), false);
    if (campo) {
        filtra = cercaNelleRighe(campo, document.getElementById("imp-niente"), (cercando) => {
            pagina.classList.toggle("cercando", cercando);
            if (cercando) voci.forEach((voce) => voce.classList.remove("qui"));
            else voci.forEach((voce) => voce.classList.toggle("qui", voce.getAttribute("href") === `#${sezioni.find((s) => s.classList.contains("in-vista"))?.id}`));
        });
    }
}

const semplice = (testo) => testo.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

function cercaNelleRighe(campo, niente, dopo = () => {}) {
    const filtra = () => {
        const cosa = semplice(campo.value.trim());
        let trovate = 0;
        sezioni.forEach((sezione) => {
            const sue = [...sezione.querySelectorAll(".riga")];
            let qui = 0;
            sue.forEach((riga) => {
                const dentro = !cosa || semplice(riga.textContent + " " + (riga.dataset.parole || "")).includes(cosa);
                riga.classList.toggle("fuori-ricerca", !dentro);
                if (dentro) qui += 1;
            });
            sezione.querySelectorAll(".riquadro").forEach((riquadro) => {
                const suoi = [...riquadro.querySelectorAll(".riga")];
                riquadro.classList.toggle("fuori-ricerca",
                    Boolean(cosa) && suoi.length > 0 && suoi.every((riga) => riga.classList.contains("fuori-ricerca")));
            });
            const titolo = semplice(sezione.querySelector("h2")?.textContent || "");
            const resta = !cosa || qui > 0 || titolo.includes(cosa);
            sezione.classList.toggle("fuori-ricerca", !resta);
            if (resta && !sezione.hidden) trovate += 1;
        });
        if (niente) {
            niente.hidden = !cosa || trovate > 0;
            niente.querySelector("span").textContent = campo.value.trim();
        }
        dopo(Boolean(cosa));
    };
    campo.addEventListener("input", filtra);
    campo.addEventListener("keydown", (evento) => {
        if (evento.key === "Escape") { campo.value = ""; filtra(); }
    });
    return filtra;
}

if (pagina) unGruppoAllaVolta();
