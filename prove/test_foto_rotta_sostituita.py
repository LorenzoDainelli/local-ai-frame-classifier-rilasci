from __future__ import annotations

import numpy as np
from PIL import Image

from officina.archivio.database import uno
from officina.importazione.motore import Motore
from officina.modello import segnalazioni
from officina.web import da_sistemare


def _foto(percorso, seme: int) -> None:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    numeri = np.random.default_rng(seme).integers(0, 255, (300, 400, 3), np.uint8)
    Image.fromarray(numeri).save(percorso, quality=90)


def _importa(archivio, cartella) -> None:
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()


def _domande(archivio) -> tuple[bool, int, int]:
    with archivio.lettura() as connessione:
        return (da_sistemare._aperti_nell_archivio(connessione)[da_sistemare.MESSI_DA_PARTE],
                da_sistemare.quanti(connessione, da_sistemare.MESSI_DA_PARTE),
                len(segnalazioni.non_si_aprono(connessione)))


def test_la_domanda_sparisce_quando_la_foto_buona_prende_il_posto_di_quella_rotta(
        archivio, tmp_path):
    rotta = tmp_path / "foto" / "a.jpg"
    _foto(rotta, 1)
    _importa(archivio, rotta.parent)
    with archivio.scrittura() as connessione:
        riga = uno(connessione, "SELECT id, scatto_id FROM file_media")
        segnalazioni.segna(connessione, segnalazioni.NON_SI_APRE, riga["scatto_id"],
                           dettaglio="heif_tagliato", file_id=riga["id"])
    assert _domande(archivio) == (True, 1, 1)
    _foto(rotta.with_name("b.jpg"), 3)
    _importa(archivio, rotta.parent)
    assert _domande(archivio) == (True, 1, 1)
    rotta.unlink()
    _foto(rotta, 2)
    _importa(archivio, rotta.parent)
    assert _domande(archivio) == (False, 0, 0)
