import io
from pathlib import Path

import pytest
from PIL import Image

from officina import forziere
from officina.archivio import accesso
from officina.miglioria import confronto_pezzi, stampa
from officina.miglioria import gara_motori_file as gs
from officina.sicuro import cassetto, sempre
from prove.test_forziere_sempre import PAROLA, _riempi, casa  # noqa: F401


def _foto(colore=(200, 40, 30)) -> io.BytesIO:
    dentro = io.BytesIO()
    Image.new("RGB", (120, 80), colore).save(dentro, "PNG")
    dentro.seek(0)
    return dentro


@pytest.fixture
def archivio(casa):  # noqa: F811
    _riempi()
    archivio = accesso.apri("finto")
    dove = archivio.dove
    stampa_di_prima = stampa.Stampa(archivio)
    stampa_di_prima.aggiungi("SEGRETO_mare.png", _foto())
    accesso.chiudi(con_copia=False)
    cassa = forziere.Forziere(dove)
    cassa.accendi(PAROLA)
    if forziere.chiave_aperta(cassa.cartella) is None:
        cassa.apri(PAROLA)
    yield accesso.apri("finto", password=PAROLA)


def _a_riposo(archivio) -> list[Path]:
    return [file for nome in cassetto.CARTELLE
            for file in (Path(archivio.dove.modelli) / nome).rglob("*") if file.is_file()]


def _niente_si_legge(archivio) -> None:
    trovati = _a_riposo(archivio)
    assert trovati
    for file in trovati:
        assert file.name.endswith(cassetto.CODA) and "SEGRETO" not in str(file)
        dati = file.read_bytes()
        assert b"PNG" not in dati[:8] and b"SEGRETO" not in dati and not dati.startswith(b"\xff\xd8")


def test_le_foto_di_prima_si_chiudono_e_si_vedono_ancora(archivio):
    assert any("SEGRETO" in file.name for file in _a_riposo(archivio))
    assert cassetto.chiudi_gli_avanzi(archivio.dove) == 2
    _niente_si_legge(archivio)
    fatta = stampa.Stampa(archivio)
    uno = fatta._stato()["foto"][0]
    assert uno["nome"] == "SEGRETO_mare.png"
    assert fatta.file_di(uno, stampa.ORIGINALI).read_bytes() == _foto().getvalue()
    vista = fatta.vista(uno["id"], stampa.ORIGINALI)
    assert vista.read_bytes().startswith(b"\xff\xd8")
    _niente_si_legge(archivio)


def test_il_processo_a_parte_trova_i_file_e_poi_si_richiudono(archivio, tmp_path, monkeypatch):
    cassetto.chiudi_gli_avanzi(archivio.dove)
    fatta = stampa.Stampa(archivio)
    fatta.aggiungi("SEGRETO_monte.png", _foto((1, 2, 3)))
    _niente_si_legge(archivio)
    visti = []

    def corri(sosta):
        for uno in fatta._stato()["foto"]:
            originale = Path(fatta._per_il_lavoro(fatta.file_di(uno, stampa.ORIGINALI)))
            visti.append(Image.open(originale).size)
            for quale in (stampa.SEEDVR2, stampa.GRANA):
                verso = Path(fatta._per_il_lavoro(fatta.file_di(uno, quale)))
                verso.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (240, 160), (9, 9, 9)).save(verso)

    with cassetto.al_lavoro(archivio.dove, fatta.cartella):
        corri(None)
        assert cassetto.chiudi_tutto(archivio.dove, fatta.cartella) == 0
    assert visti == [(120, 80)] * 2
    _niente_si_legge(archivio)
    uno = fatta._stato()["foto"][0]
    assert fatta.file_di(uno, stampa.GRANA).is_file()
    with fatta.file_di(uno, stampa.GRANA).apri() as dentro:
        assert Image.open(dentro).size == (240, 160)


def test_togli_e_svuota_non_lasciano_niente(archivio):
    cassetto.chiudi_gli_avanzi(archivio.dove)
    fatta = stampa.Stampa(archivio)
    uno = fatta._stato()["foto"][0]
    fatta.vista(uno["id"], stampa.ORIGINALI)
    fatta.togli(uno["id"])
    assert fatta._stato()["foto"] == []


def test_il_confronto_pezzi_resta_chiuso(archivio):
    confronto = confronto_pezzi.ConfrontoPezzi(archivio)
    confronto.aggiungi("SEGRETO_a.png", _foto())
    uno, modo = confronto.da_fare()[0]
    with confronto.al_lavoro():
        assert confronto.originale_per_il_lavoro(uno).is_file()
        parziale = confronto.parziale_di(uno, modo)
        parziale.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (120, 80), (5, 5, 5)).save(parziale)
        confronto.salva(uno, modo, parziale, {"secondi": 3})
    for file in _a_riposo(archivio):
        if "confronto-pezzi" in file.parts:
            assert file.name.endswith(cassetto.CODA)
    assert (uno["id"], modo) not in [(u["id"], m) for u, m in confronto.da_fare()]
    assert confronto._posto(gs.file_fatto(confronto.cartella_di(uno), modo, gs.NIENTE)).is_file()


def test_un_file_chiuso_rovinato_non_cancella_e_non_inventa(archivio):
    cassetto.chiudi_gli_avanzi(archivio.dove)
    for file in _a_riposo(archivio):
        file.write_bytes(file.read_bytes()[:-1] + b"x")
    fatta = stampa.Stampa(archivio)
    quanti = len(_a_riposo(archivio))
    with pytest.raises(Exception, match=""):
        fatta.aggiungi("nuova.png", _foto())
    assert len(_a_riposo(archivio)) >= quanti


def test_togliendo_la_cifratura_tornano_come_erano(archivio):
    dove = archivio.dove
    cassetto.chiudi_gli_avanzi(dove)
    accesso.chiudi(con_copia=False)
    cassa = forziere.Forziere(dove)
    sempre.spegni(cassa, PAROLA)
    archivio = accesso.apri("finto")
    fatta = stampa.Stampa(archivio)
    uno = fatta._stato()["foto"][0]
    assert type(fatta.file_di(uno, stampa.ORIGINALI)) is type(Path())
    assert fatta.file_di(uno, stampa.ORIGINALI).read_bytes() == _foto().getvalue()
    assert not [f for f in _a_riposo(archivio) if f.name.endswith(cassetto.CODA)]
