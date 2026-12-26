from __future__ import annotations

import os
import random
from pathlib import Path

import pytest

from officina import forziere, registro
from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.importazione import impronta
from officina.importazione.motore import Motore
from officina.modello import file_media
from officina.sicuro import originali_chiusi, ricevuti
from officina.sicuro.dall_archivio import in_lettura
from prove.ricevuti_finti import PAROLA, chiusi, in_chiaro, nel_forziere

pytest.importorskip("sqlcipher3")

CODICE = "ab" + "c" * 62


@pytest.fixture
def aperto(archivio, tmp_path):
    accesso.chiudi(con_copia=False)
    forziere.Forziere(archivio.dove).accendi(PAROLA)
    yield accesso.apri("finto", password=PAROLA)
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


@pytest.fixture
def avvisi(monkeypatch):
    detti = []
    vero = registro.avviso
    monkeypatch.setattr(registro, "avviso",
                        lambda nome, **altro: (detti.append(nome), vero(nome, **altro)))
    return detti


def _arriva(archivio, dati: bytes, nome: str = f"{CODICE}.jpg") -> Path:
    dove = archivio.dove.ricevute / "ab" / nome
    with ricevuti.arrivo_chiuso(dove) as fuori:
        fuori.write(dati)
        fuori.finisci()
    return dove


def _riapri(archivio):
    accesso.chiudi(con_copia=False)
    return accesso.apri("finto", password=PAROLA)


def _leggi(percorso: Path) -> bytes:
    return ricevuti.sul_disco(percorso).read_bytes()


@pytest.mark.parametrize("quanti", [0, 1, 1000, forziere.BLOCCO - 1, forziere.BLOCCO,
                                    forziere.BLOCCO + 1, 2 * forziere.BLOCCO + 77])
def test_un_originale_chiuso_si_legge_a_salti_uguale_al_chiaro(aperto, quanti):
    dati = random.Random(quanti).randbytes(quanti)
    dove = _arriva(aperto, dati)
    assert not dove.exists() and in_chiaro(aperto) == []
    qui = ricevuti.sul_disco(dove)
    assert qui.exists() and qui.is_file() and qui.stat().st_size == quanti
    assert qui.read_bytes() == dati
    caso = random.Random(1)
    with qui.apri() as dentro:
        for _ in range(60):
            da = caso.randrange(quanti + 1)
            lunghi = caso.randrange(300000)
            dentro.seek(da)
            assert dentro.read(lunghi) == dati[da:da + lunghi]
    with qui.apri() as dentro:
        dentro.seek(-min(5, quanti), os.SEEK_END)
        assert dentro.read() == dati[-min(5, quanti):] if quanti else dentro.read() == b""


def test_un_originale_chiuso_rovinato_si_dice_e_non_si_mostra_a_pezzi(aperto):
    dove = _arriva(aperto, b"SEGRETO" * 1000)
    chiuso = dove.with_name(dove.name + ".chiuso")
    dati = bytearray(chiuso.read_bytes())
    dati[-1] ^= 1
    chiuso.write_bytes(bytes(dati))
    with pytest.raises(OSError):
        _leggi(dove)
    assert chiuso.read_bytes() == bytes(dati)


def test_col_forziere_chiuso_il_file_non_si_legge_e_torna_dopo(aperto):
    dove = _arriva(aperto, b"SEGRETO")
    prima = ricevuti.sul_disco(dove)
    accesso.chiudi(con_copia=False)
    assert not ricevuti.sul_disco(dove).exists()
    with pytest.raises(OSError):
        prima.read_bytes()
    accesso.apri("finto", password=PAROLA)
    assert _leggi(dove) == b"SEGRETO" and prima.read_bytes() == b"SEGRETO"


def test_aprire_l_archivio_non_mette_piu_niente_in_chiaro(aperto):
    _arriva(aperto, b"SEGRETO")
    archivio = _riapri(aperto)
    assert in_chiaro(archivio) == [] and len(chiusi(archivio)) == 1


def test_un_avanzo_in_chiaro_si_chiude_all_apertura(aperto):
    dove = aperto.dove
    accesso.chiudi(con_copia=False)
    for relativo in ("ricevute/ab/avanzo.jpg", "rovinati/avanzo.jpg",
                     ".in-revisione/7-avanzo.jpg"):
        (dove.radice / relativo).parent.mkdir(parents=True, exist_ok=True)
        (dove.radice / relativo).write_bytes(b"SEGRETO " + relativo.encode())
    archivio = accesso.apri("finto", password=PAROLA)
    assert in_chiaro(archivio) == []
    assert _leggi(dove.radice / "rovinati/avanzo.jpg") == b"SEGRETO rovinati/avanzo.jpg"
    assert _leggi(dove.radice / ".in-revisione/7-avanzo.jpg").startswith(b"SEGRETO")


def test_un_arrivo_interrotto_o_sbagliato_non_lascia_niente(aperto):
    dove = aperto.dove.ricevute / "ab" / f"{CODICE}.jpg"
    with pytest.raises(RuntimeError), ricevuti.arrivo_chiuso(dove) as fuori:
        fuori.write(b"SEGRETO")
        raise RuntimeError
    with ricevuti.arrivo_chiuso(dove) as fuori:
        fuori.write(b"SEGRETO")
    assert list(dove.parent.iterdir()) == []


def test_il_prestito_apre_solo_i_suoi_e_li_richiude(aperto):
    mio = _arriva(aperto, b"mio")
    altro = _arriva(aperto, b"altro", f"ab{'d' * 62}.jpg")
    with ricevuti.presta(aperto, [mio]):
        assert mio.read_bytes() == b"mio" and not altro.exists()
        with ricevuti.presta(aperto, [mio]):
            pass
        assert mio.read_bytes() == b"mio"
    assert in_chiaro(aperto) == [] and _leggi(mio) == b"mio" and _leggi(altro) == b"altro"
    assert not list(aperto.dove.radice.glob(".prestito-*"))


def test_nel_prestito_si_sposta_si_scrive_e_si_cancella(aperto, avvisi):
    mio = _arriva(aperto, b"originale")
    spostato = mio.parent / "Originali" / mio.name
    con_un_taglio = mio.with_name(f"{CODICE} (1).jpg")
    with ricevuti.presta(aperto, [mio]):
        spostato.parent.mkdir()
        mio.rename(spostato)
        mio.write_bytes(b"migliorata")
        con_un_taglio.write_bytes(b"taglio")
    assert in_chiaro(aperto) == []
    assert (_leggi(mio), _leggi(spostato), _leggi(con_un_taglio)) == (
        b"migliorata", b"originale", b"taglio")
    assert len(chiusi(aperto)) == 3
    with ricevuti.presta(aperto, [mio]):
        con_un_taglio.unlink()
        mio.unlink()
        spostato.rename(mio)
    assert in_chiaro(aperto) == [] and len(chiusi(aperto)) == 1
    assert _leggi(mio) == b"originale"
    assert avvisi == []


def test_se_il_lavoro_si_rompe_o_il_file_serve_ancora_la_copia_chiusa_resta(aperto, avvisi):
    mio = _arriva(aperto, b"unica copia")
    with pytest.raises(RuntimeError), ricevuti.presta(aperto, [mio]):
        mio.unlink()
        raise RuntimeError
    assert _leggi(mio) == b"unica copia"
    assert avvisi.count("forziere.originale_sparito_tenuto") == 1
    with aperto.scrittura() as connessione:
        connessione.execute("INSERT INTO file_media (impronta, dimensione, genere, "
                            "aggiunto_il) VALUES (?, 3, 'immagine', '2026')", (CODICE,))
        connessione.execute("INSERT INTO percorsi (file_id, percorso, nome, presente, "
                            "visto_il) VALUES ((SELECT max(id) FROM file_media), ?, 'x', 1, "
                            "'2026')", (str(mio),))
    with ricevuti.presta(aperto, [mio]):
        mio.unlink()
    assert _leggi(mio) == b"unica copia"


@pytest.mark.parametrize("cade", ["mentre apre", "appena aperto", "dopo lo scambio",
                                  "mentre richiude"])
def test_un_crash_nel_prestito_non_perde_niente_e_al_riavvio_si_finisce(aperto, monkeypatch,
                                                                       cade):
    mio = _arriva(aperto, b"originale")
    altro = _arriva(aperto, b"secondo", f"{CODICE}-b.jpg")
    spostato = mio.parent / "Originali" / mio.name

    class Ucciso(BaseException):
        pass

    def ucciso(*_, **__):
        raise Ucciso

    vera = originali_chiusi.decifra_verificato
    conta = []

    def decifra(*argomenti):
        conta.append(1)
        if cade == "mentre apre" and len(conta) == 2:
            raise Ucciso
        return vera(*argomenti)

    monkeypatch.setattr(originali_chiusi, "decifra_verificato", decifra)
    monkeypatch.setattr(ricevuti, "_lascia", ucciso)
    if cade == "mentre apre":
        monkeypatch.setattr(ricevuti, "_rendi", ucciso)
    with pytest.raises(Ucciso), ricevuti.presta(aperto, [mio]):
        if cade in ("dopo lo scambio", "mentre richiude"):
            spostato.parent.mkdir()
            mio.rename(spostato)
            mio.write_bytes(b"migliorata")
        if cade == "mentre richiude":
            originali_chiusi.chiudi_uno(aperto.dove.radice, spostato,
                                        forziere.chiave_aperta(aperto.dove.radice))
    monkeypatch.undo()
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(aperto.dove.radice.parent))
    ricevuti._prestiti.clear()
    archivio = _riapri(aperto)
    assert in_chiaro(archivio) == []
    assert not list(archivio.dove.radice.glob(".prestito-*"))
    assert _leggi(altro) == b"secondo"
    tutte = {_leggi(archivio.dove.radice / nome.removesuffix(".chiuso"))
             for nome in chiusi(archivio)}
    if cade in ("mentre apre", "appena aperto"):
        assert _leggi(mio) == b"originale" and tutte == {b"originale", b"secondo"}
    else:
        assert _leggi(mio) == b"migliorata" and _leggi(spostato) == b"originale"
        assert tutte == {b"migliorata", b"originale", b"secondo"}


def test_se_non_si_riesce_a_richiudere_resta_il_foglietto_e_si_ritenta(aperto, monkeypatch):
    mio = _arriva(aperto, b"originale")

    def tenuto(*_, **__):
        raise PermissionError("aperto da un altro programma")

    with monkeypatch.context() as finto, ricevuti.presta(aperto, [mio]):
        finto.setattr(originali_chiusi, "chiudi_uno", tenuto)
        mio.write_bytes(b"cambiato")
        finto.setattr(ricevuti, "_togli_le_vuote", tenuto)
        ricevuti._lascia(aperto, next(iter(ricevuti._prestiti)), True)
    assert list(aperto.dove.radice.glob(".prestito-*"))
    archivio = _riapri(aperto)
    assert in_chiaro(archivio) == [] and _leggi(mio) == b"cambiato"


def _importa(archivio, cartella):
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()


def _unico_file(archivio, genere: str) -> int:
    with archivio.lettura() as connessione:
        return uno(connessione, "SELECT id FROM file_media WHERE genere = ? ORDER BY id",
                   genere)["id"]


@pytest.fixture
def con_foto(archivio, tmp_path):
    from officina.finto import generatore

    dove = tmp_path / "foto"
    generatore.genera(dove, quanti=6, seme=7, con_rotti=False, leggero=True)
    _importa(archivio, dove)
    yield nel_forziere(archivio)
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


def test_la_presenza_il_controllo_e_le_miniature_leggono_i_chiusi(con_foto):
    from officina.importazione import miniature
    from officina.modello import salute_file

    archivio = con_foto
    esito = file_media.controlla_presenza_senza_fermare(archivio)
    assert esito["spariti"] == 0 and esito["file_non_trovati"] == 0
    for _ in range(10):
        if not salute_file.un_giro(archivio, secondi=30).guardati:
            break
    with archivio.lettura() as connessione:
        assert {r["esito"] for r in tutti(connessione, "SELECT esito FROM salute_file")} == {
            salute_file.SANO}
        righe = tutti(connessione, "SELECT * FROM file_media")
    for riga in righe:
        if riga["miniatura"]:
            archivio.butta_miniatura(riga["miniatura"])
        assert miniature.per_file(archivio, riga) is not None
    assert in_chiaro(archivio) == []


def test_l_originale_si_serve_dal_chiuso_anche_a_pezzi(con_foto):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    with con_foto.lettura() as connessione:
        righe = tutti(connessione, "SELECT f.id, f.impronta, f.scatto_id FROM file_media f")
    for riga in righe:
        with con_foto.lettura() as connessione:
            tutto = file_media.percorso_migliore(connessione, riga["id"]).read_bytes()
        intera = cliente.get(f"/originale/{riga['id']}?vero=1")
        assert intera.status_code == 200 and intera.content == tutto
        pezzo = cliente.get(f"/originale/{riga['id']}?vero=1",
                            headers={"Range": "bytes=100-299",
                                     "If-Range": intera.headers["etag"]})
        assert pezzo.status_code == 206 and pezzo.content == tutto[100:300]
        assert pezzo.headers["content-range"] == f"bytes 100-299/{len(tutto)}"
        vecchio = cliente.get(f"/originale/{riga['id']}?vero=1",
                              headers={"Range": "bytes=100-299", "If-Range": '"altro"'})
        assert vecchio.status_code == 200 and vecchio.content == tutto
        assert cliente.get(f"/scatto/{riga['scatto_id']}").status_code == 200
    assert in_chiaro(con_foto) == []


def test_la_copia_esterna_e_la_raccolta_portano_gli_originali_chiusi(con_foto, tmp_path):
    from officina.archivio import riserva
    from officina.importazione import raccolta

    fuori = tmp_path / "chiavetta"
    fuori.mkdir()
    esito = riserva.parti(con_foto, fuori, in_sottofondo=False)
    assert esito["fase"] == "fatto" and esito["mancanti"] == 0
    con_impronta = {impronta.del_file(f) for f in fuori.rglob("*") if f.is_file()}
    with con_foto.lettura() as connessione:
        volute = {r["impronta"] for r in tutti(connessione, "SELECT impronta FROM file_media")}
        numero = uno(connessione, "SELECT max(importazione_id) AS n FROM scatti")["n"]
        assert volute <= con_impronta
        fatta = raccolta.raccogli(connessione, numero, "prova", tmp_path / "raccolta")
    assert fatta.guasti == [] and fatta.copiati == len(volute)
    assert {impronta.del_file(f) for f in (tmp_path / "raccolta").rglob("*")
            if f.is_file()} == volute
    assert in_chiaro(con_foto) == []


def test_una_copia_rovinata_si_ripara_e_il_rotto_resta_chiuso_nei_rovinati(con_foto,
                                                                           monkeypatch):
    from officina.modello import salute_file

    monkeypatch.setattr(ricevuti, "_non_e_quello_scritto", lambda archivio, percorso: False)

    with con_foto.lettura() as connessione:
        riga = uno(connessione, "SELECT p.id, p.percorso, p.file_id, f.impronta "
                   "FROM percorsi p JOIN file_media f ON f.id = p.file_id ORDER BY p.id")
    buono = Path(riga["percorso"])
    sana = buono.with_name(f"{riga['impronta']}-due{buono.suffix}")
    with ricevuti.presta(con_foto, [buono]):
        sana.write_bytes(buono.read_bytes())
        tempi = buono.stat()
        rotto = bytearray(buono.read_bytes())
        rotto[len(rotto) // 2] ^= 0xFF
        buono.write_bytes(bytes(rotto))
        os.utime(buono, ns=(tempi.st_atime_ns, tempi.st_mtime_ns))
    with con_foto.scrittura() as connessione:
        connessione.execute("INSERT INTO percorsi (file_id, percorso, nome, presente, "
                            "visto_il) VALUES (?, ?, 'due', 1, '2026')",
                            (riga["file_id"], str(sana)))
    for _ in range(10):
        if not salute_file.un_giro(con_foto, secondi=30).guardati:
            break
    salute_file.ripara(con_foto, riga["id"])
    assert impronta.del_file(ricevuti.sul_disco(buono)) == riga["impronta"]
    rovinati = [n for n in chiusi(con_foto) if n.startswith("rovinati/")]
    assert len(rovinati) == 1
    assert _leggi(con_foto.dove.radice / rovinati[0].removesuffix(".chiuso")) == bytes(rotto)
    assert in_chiaro(con_foto) == []


def test_un_pacchetto_dal_portatile_arriva_gia_chiuso(aperto, tmp_path, monkeypatch):
    from officina.telefono import cifratura

    chiave = cifratura.Chiave(b"k" * 32)
    dati = b"SEGRETO" * 400000
    sorgente = tmp_path / "originale"
    sorgente.write_bytes(dati)
    chiave.cifra_file(sorgente, tmp_path / "chiuso.dat", "o/1")
    from types import SimpleNamespace

    from officina.sincronia import fusione, lettore

    monkeypatch.setattr(lettore.formato, "dentro", lambda cartella, posto: tmp_path / "chiuso.dat")
    pacchetto = lettore.Aperto(carta=None, cartella=tmp_path, chiave=chiave, dati=None)
    sua = impronta.del_file(sorgente)
    riga = {"impronta": sua, "formato": "jpg", "dimensione": len(dati), "posto": "o/1"}
    esito = SimpleNamespace(originali_copiati=0, note=[])
    assert fusione._tira_fuori_l_originale(aperto, pacchetto, riga, esito)
    assert fusione._tira_fuori_l_originale(aperto, pacchetto, riga, esito)
    assert esito.originali_copiati == 1 and in_chiaro(aperto) == []
    dove = fusione._dove_va(aperto, sua, "jpg")
    assert _leggi(dove) == dati
    altra = {**riga, "impronta": "f" * 64}
    assert not fusione._tira_fuori_l_originale(aperto, pacchetto, altra, esito)
    assert len(chiusi(aperto)) == 1 and in_chiaro(aperto) == []


def test_un_file_chiuso_va_a_un_altro_processo_con_la_sola_sua_chiave(aperto):
    import pickle

    from officina.web import ritocco

    dove = _arriva(aperto, b"SEGRETO")
    mandato = pickle.loads(pickle.dumps(ritocco._da_mandare(ricevuti.sul_disco(dove))))
    assert bytes(forziere.chiave_aperta(aperto.dove.radice)) not in pickle.dumps(mandato)
    accesso.chiudi(con_copia=False)
    with ritocco._la_foto(mandato) as la_foto, in_lettura(la_foto) as dentro:
        assert dentro.read() == b"SEGRETO"


def test_un_pezzo_in_chiaro_lasciato_da_un_crash_si_toglie_solo_se_c_e_l_intero(aperto):
    mio = _arriva(aperto, b"SEGRETO intero" * 1000)
    accesso.chiudi(con_copia=False)
    pezzo = mio.with_name(f"{mio.name}.1234abcd.in-arrivo")
    pezzo.write_bytes((b"SEGRETO intero" * 1000)[:5000])
    altro = mio.with_name(f"{mio.name}.5678abcd.in-arrivo")
    altro.write_bytes(b"SEGRETO diverso")
    solo = mio.with_name("solo.jpg.1234abcd.in-arrivo")
    solo.write_bytes(b"SEGRETO unica copia")
    archivio = accesso.apri("finto", password=PAROLA)
    assert in_chiaro(archivio) == []
    assert not pezzo.exists() and not pezzo.with_name(pezzo.name + ".chiuso").exists()
    assert _leggi(altro) == b"SEGRETO diverso" and _leggi(solo) == b"SEGRETO unica copia"
    assert _leggi(mio) == b"SEGRETO intero" * 1000


def test_il_confronto_a_pezzi_prende_i_ricevuti_chiusi(con_foto, tmp_path):
    from officina.miglioria import confronto_pezzi

    with con_foto.lettura() as connessione:
        scatti = [r["scatto_id"] for r in tutti(
            connessione, "SELECT DISTINCT scatto_id FROM file_media WHERE genere = 'immagine'")]
    confronto = confronto_pezzi.ConfrontoPezzi(con_foto, tmp_path / "confronto")
    esito = confronto.aggiungi_scatti(scatti[:1])
    assert esito == {"aggiunte": 1, "sbagliate": []}
    assert in_chiaro(con_foto) == []


def _occupa(monkeypatch, finisce: str) -> None:
    vero = Path.unlink

    def occupato(self, *argomenti, **opzioni):
        if self.name.startswith(ricevuti.GIORNALE) and self.name.endswith(finisce):
            raise PermissionError(13, "occupato")
        return vero(self, *argomenti, **opzioni)

    monkeypatch.setattr(Path, "unlink", occupato)


@pytest.mark.parametrize("finisce", [".json", ".json.tmp"])
def test_un_foglietto_occupato_non_impedisce_di_aprire_l_archivio(aperto, monkeypatch, finisce):
    dove = _arriva(aperto, b"foto" * 5000)
    foglietto = aperto.dove.radice / f"{ricevuti.GIORNALE}abc{finisce}"
    accesso.chiudi(con_copia=False)
    foglietto.write_text('{"stato": "aperto", "cima": ["ricevute", "ab"], "segno": "'
                         + CODICE + '", "nomi": {}}', encoding="utf-8")
    with monkeypatch.context() as finto:
        _occupa(finto, finisce)
        accesso.apri("finto", password=PAROLA)
        assert foglietto.exists() and _leggi(dove) == b"foto" * 5000
        accesso.chiudi(con_copia=False)
    accesso.apri("finto", password=PAROLA)
    assert not foglietto.exists() and _leggi(dove) == b"foto" * 5000


@pytest.mark.parametrize("nomi", ['{"ricevute/ab/x.jpg": 5}', '["ab"]', '7'])
def test_un_foglietto_storto_non_impedisce_di_aprire_l_archivio(aperto, nomi):
    dove = _arriva(aperto, b"foto" * 5000)
    radice = aperto.dove.radice
    accesso.chiudi(con_copia=False)
    (radice / f"{ricevuti.GIORNALE}abc.json").write_text(
        '{"stato": "aperto", "cima": ["ricevute", 3], "segno": 4, "nomi": ' + nomi + '}',
        encoding="utf-8")
    accesso.apri("finto", password=PAROLA)
    assert _leggi(dove) == b"foto" * 5000


def test_se_un_prestito_non_si_rende_gli_altri_si_rendono_lo_stesso(aperto, monkeypatch):
    altro = "ab" + "d" * 62
    primo = _arriva(aperto, b"uno" * 5000)
    secondo = _arriva(aperto, b"due" * 5000, f"{altro}.jpg")
    with monkeypatch.context() as finto, ricevuti.presta(aperto, [primo, secondo]):
        assert primo.exists() and secondo.exists()
        _occupa(finto, ".json")
    assert not ricevuti._prestiti and in_chiaro(aperto) == []
    assert _leggi(primo) == b"uno" * 5000 and _leggi(secondo) == b"due" * 5000
