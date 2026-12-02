const NON_CAMBIANO = new Set(["/api/sei-qui"]);
const vera = window.fetch.bind(window);

function metodoDi(risorsa, opzioni) {
    if (opzioni && opzioni.method) return String(opzioni.method).toUpperCase();
    if (risorsa instanceof Request) return risorsa.method.toUpperCase();
    return "GET";
}

function stradaDi(risorsa) {
    try {
        return new URL(risorsa instanceof Request ? risorsa.url : String(risorsa), location.href).pathname;
    } catch {
        return "";
    }
}

export function buttaLePronte() {
    const vecchie = [...document.querySelectorAll('script[type="speculationrules"]')];
    for (const vecchia of vecchie) {
        const nuova = document.createElement("script");
        nuova.type = "speculationrules";
        nuova.textContent = vecchia.textContent;
        vecchia.replaceWith(nuova);
    }
}

window.fetch = async function (risorsa, opzioni) {
    const cambia = !["GET", "HEAD"].includes(metodoDi(risorsa, opzioni)) && !NON_CAMBIANO.has(stradaDi(risorsa));
    try {
        return await vera(risorsa, opzioni);
    } finally {
        if (cambia) buttaLePronte();
    }
};
