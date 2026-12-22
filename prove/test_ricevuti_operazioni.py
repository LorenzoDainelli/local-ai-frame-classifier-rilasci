from __future__ import annotations

from pathlib import Path

import pytest

from officina import forziere
from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.importazione import impronta
from officina.miglioria import coda, scambio
from officina.modello import file_media
from officina.ritocco import copia, elenco, tagli, taglio
from officina.sicuro import originali_chiusi, ricevuti
from prove import test_miglioria as base_miglioria
from prove import test_ritocco as base_ritocco
from prove import test_taglio as base_taglio
from prove.ricevuti_finti import PAROLA, chiusi, in_chiaro, nel_forziere

pytest.importorskip("sqlcipher3")
pytest.importorskip("av")


@pytest.fixture(autouse=True)
def alla_fine():
    yield
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


def _contenuti(archivio) -> dict[str, int]:
    conta: dict[str, int] = {}
    for nome in chiusi(archivio):
        sua = impronta.del_file(ricevuti.sul_disco(
            archivio.dove.radice / nome.removesuffix(".chiuso")))
        conta[sua] = conta.get(sua, 0) + 1
    return conta


def _riapri():
    accesso.chiudi(con_copia=False)
    return accesso.apri("finto", password=PAROLA)


def _primo(archivio, genere: str, larghezza: int | None = None):
    with archivio.lettura() as connessione:
        return uno(connessione, "SELECT * FROM file_media WHERE genere = ? "
                   "AND (? IS NULL OR larghezza = ?) ORDER BY id", genere, larghezza, larghezza)


@pytest.fixture
def con_migliorie(archivio, tmp_path):
    dove = tmp_path / "foto"
    base_miglioria._jpeg(dove / "piccola.jpg", (640, 480), "2016:02:03 04:05:06")
    base_miglioria._mov(dove / "breve.MOV")
    base_miglioria.importato.__wrapped__(archivio, dove)
    return nel_forziere(archivio)


def _migliora(archivio, scatto_id: int):
    with archivio.scrittura() as connessione:
        coda.metti(connessione, [scatto_id])
    base_miglioria._gira(archivio)
    [riga] = base_miglioria._riga(archivio, coda.DA_RIVEDERE)
    return riga


@pytest.mark.parametrize("genere", ["immagine", "video"])
def test_migliorare_un_ricevuto_e_approvarlo_non_lascia_niente_in_chiaro(con_migliorie,
                                                                        genere):
    archivio = con_migliorie
    file = _primo(archivio, genere)
    prima = _contenuti(archivio)
    riga = _migliora(archivio, file["scatto_id"])
    assert in_chiaro(archivio) == []
    nuova = impronta.del_file(ricevuti.sul_disco(Path(riga["in_revisione"])))
    scambio.approva(archivio, riga["id"])
    assert in_chiaro(archivio) == []
    assert _contenuti(archivio) == {**prima, nuova: 1}
    archivio = _riapri()
    with archivio.lettura() as connessione:
        assert file_media.da_mostrare(connessione, file["id"])[1] == nuova
        assert impronta.del_file(file_media.percorso_migliore(connessione, file["id"])) == \
            file["impronta"]
    assert in_chiaro(archivio) == [] and _contenuti(archivio) == {**prima, nuova: 1}


def test_rifiutare_una_miglioria_toglie_solo_lei(con_migliorie):
    archivio = con_migliorie
    prima = _contenuti(archivio)
    riga = _migliora(archivio, _primo(archivio, "immagine")["scatto_id"])
    assert len(_contenuti(archivio)) == len(prima) + 1
    scambio.rifiuta(archivio, riga["id"])
    assert in_chiaro(archivio) == [] and _contenuti(archivio) == prima


@pytest.fixture
def con_foto_da_ritoccare(archivio, tmp_path):
    from officina.importazione.motore import Motore

    dove = tmp_path / "foto"
    base_ritocco._jpeg(dove / "piccola.jpg", base_ritocco._exif_semplice())
    motore = Motore(archivio)
    motore.prepara([dove])
    motore.esegui()
    return nel_forziere(archivio)


def test_ritoccare_un_ricevuto_e_tornare_indietro_tiene_l_originale(con_foto_da_ritoccare):
    archivio = con_foto_da_ritoccare
    file = _primo(archivio, "immagine")
    prima = _contenuti(archivio)
    copia.metti(archivio, file["id"], [base_ritocco._volto(base_ritocco.ZONA_A, misura=1)])
    assert in_chiaro(archivio) == []
    dentro = _contenuti(archivio)
    assert dentro[file["impronta"]] == 1 and len(dentro) == 2 and set(dentro.values()) == {1}
    with archivio.lettura() as connessione:
        mostrato, sua = file_media.da_mostrare(connessione, file["id"])
        [ritocco] = elenco.di_file(connessione, file["id"])
    assert sua != file["impronta"] and impronta.del_file(mostrato) == sua
    archivio = _riapri()
    copia.togli(archivio, ritocco["id"])
    assert in_chiaro(archivio) == [] and _contenuti(archivio) == prima


@pytest.mark.parametrize("quando", range(1, 9))
def test_un_crash_a_meta_di_un_ritocco_non_perde_mai_l_originale(con_foto_da_ritoccare,
                                                                 monkeypatch, quando):
    import os

    archivio = con_foto_da_ritoccare
    file = _primo(archivio, "immagine")

    class Ucciso(BaseException):
        pass

    vera = os.replace
    fatte = []

    def rinomina(da, verso):
        fatte.append(verso)
        if len(fatte) >= quando:
            raise Ucciso
        return vera(da, verso)

    monkeypatch.setattr(ricevuti, "_rendi", lambda *_, **__: True)
    monkeypatch.setattr(os, "replace", rinomina)
    try:
        copia.metti(archivio, file["id"],
                    [base_ritocco._volto(base_ritocco.ZONA_A, misura=1)])
    except Ucciso:
        pass
    monkeypatch.undo()
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(archivio.dove.radice.parent))
    ricevuti._prestiti.clear()
    archivio = _riapri()
    copia.ripara(archivio)
    assert in_chiaro(archivio) == []
    assert _contenuti(archivio).get(file["impronta"], 0) >= 1
    assert not list(archivio.dove.radice.glob(".prestito-*"))


@pytest.fixture
def con_video(archivio, tmp_path):
    dove = tmp_path / "foto"
    base_taglio._video(dove / "IMG_0100.MP4")
    base_taglio._importa(archivio, dove)
    return nel_forziere(archivio)


def test_tagliare_un_video_ricevuto_lascia_tutto_chiuso(con_video):
    archivio = con_video
    file = _primo(archivio, "video")
    esito = tagli.fai(archivio, file["scatto_id"], [(1.2, 1.8), (3.1, 3.9)], "entrambi")
    assert len(esito["nomi"]) == 3
    assert in_chiaro(archivio) == []
    dentro = _contenuti(archivio)
    assert dentro[file["impronta"]] == 1 and len(dentro) == 4
    with archivio.lettura() as connessione:
        volute = {r["impronta"] for r in tutti(connessione, "SELECT impronta FROM file_media")}
    assert set(dentro) == volute
    with pytest.raises(taglio.TaglioFermato, match="ci sono già"):
        tagli.fai(archivio, file["scatto_id"], [(1.2, 1.8), (3.1, 3.9)], "separati")


def test_un_taglio_andato_male_non_tocca_niente(con_video, monkeypatch):
    archivio = con_video
    file = _primo(archivio, "video")
    prima = _contenuti(archivio)

    def rotto(*_, **__):
        raise OSError("disco pieno")

    monkeypatch.setattr(taglio, "_scrivi", rotto)
    with pytest.raises(taglio.TaglioFermato):
        tagli.fai(archivio, file["scatto_id"], [(1.2, 1.8)], "separati")
    assert in_chiaro(archivio) == [] and _contenuti(archivio) == prima


def test_un_disco_pieno_ferma_prima_di_aprire(con_video, monkeypatch):
    from types import SimpleNamespace

    archivio = con_video
    file = _primo(archivio, "video")
    monkeypatch.setattr(ricevuti.shutil, "disk_usage",
                        lambda *_: SimpleNamespace(free=1000))
    with pytest.raises(ricevuti.ErroreOfficina, match="spazio"):
        tagli.fai(archivio, file["scatto_id"], [(1.2, 1.8)], "separati")
    assert in_chiaro(archivio) == []
    assert all(n.endswith(originali_chiusi.CODA) for n in chiusi(archivio))


def test_i_fotogrammi_della_fusione_stanno_sul_disco_solo_cifrati(tmp_path):
    import zlib

    import numpy

    from officina.miglioria import fusione120

    deposito = fusione120.Deposito(tmp_path)
    quadro = numpy.arange(4 * 6 * 3, dtype=numpy.uint8).reshape(4, 6, 3)
    deposito.metti(3, quadro)
    [scritto] = deposito.casa.iterdir()
    with pytest.raises(zlib.error):
        zlib.decompress(scritto.read_bytes()[12:])
    assert numpy.array_equal(deposito.prendi(3), quadro)
    deposito.butta()
    assert list(tmp_path.iterdir()) == []


def test_le_misure_di_un_ricevuto_chiuso_si_leggono(con_foto_da_ritoccare):
    from officina.miglioria import qualita

    file = _primo(con_foto_da_ritoccare, "immagine")
    with con_foto_da_ritoccare.lettura() as connessione:
        percorso = file_media.percorso_migliore(connessione, file["id"])
    assert qualita._misura(percorso, "immagine") == (base_ritocco.LARGA, base_ritocco.ALTA)


def test_il_file_giusto_caricato_resta_chiuso_e_sostituisce_il_rotto(archivio, tmp_path):
    from officina.finto import generatore
    from officina.importazione.motore import Motore
    from officina.impronte import giusto
    from prove import test_impronte_giusto as base_giusto

    generatore.genera(tmp_path / "foto", quanti=4, seme=7, con_rotti=False, leggero=True)
    motore = Motore(archivio)
    motore.prepara([tmp_path / "foto"])
    motore.esegui()
    [scatto] = base_giusto._foto(archivio, 1)
    posto, sano, file_id = base_giusto._rompi(archivio, scatto, tmp_path / "rotte")
    rotto = impronta.del_file(posto)
    intero = impronta.del_file(sano)
    archivio = nel_forziere(archivio)

    def carica():
        with open(sano, "rb") as flusso:
            return giusto.ricevi(archivio, scatto, sano.name, flusso)["esito"]

    casa = giusto.arrivi(archivio)
    assert carica() == giusto.GIUSTO
    assert all(f.name.endswith(".chiuso") for f in casa.iterdir()) and list(casa.iterdir())
    giusto.togli(archivio, scatto)
    assert list(casa.iterdir()) == [] and giusto.caricati(archivio) == {}
    assert carica() == giusto.GIUSTO
    archivio = _riapri()
    assert giusto.caricati(archivio)[scatto]["esito"] == giusto.GIUSTO
    fatto = giusto.salva(archivio)
    assert fatto["fermi"] == [] and len(fatto["fatti"]) == 1
    assert in_chiaro(archivio) == [] and list(casa.iterdir()) == []
    dentro = _contenuti(archivio)
    assert dentro[intero] == 1 and dentro[rotto] == 1
    with archivio.lettura() as connessione:
        assert impronta.del_file(file_media.percorso_migliore(connessione, file_id)) == intero
