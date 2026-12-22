from __future__ import annotations

import hashlib
import io
import os
import random
import re
from contextlib import ExitStack
from pathlib import Path

import pytest

from officina.errori import ErroreOfficina
from officina.sicuro import chiavetta, chiavi, controllo, converti, formato, prendi
from officina.sicuro import elenco as registro
from officina.sicuro.elenco import Elenco
from prove.test_sicuro_controllo import _controllore, _dati_del_blob, _un_file
from prove.test_sicuro_copia import Banco, _dati

CASA = Path(__file__).resolve().parent.parent
BLOCCO = formato.BLOCCO
CHIAVE = chiavi.Chiave(bytes(range(32)))
NUMERO = b"n" * 16
VECCHI = {
    0: "db5c76bd24bff1f278de42f2825f20597cd915d04cfd331f0d47957229a544eb",
    1: "a20d0a6e028dd0d701e71cfeff9ecc9332ce00511be0ba2ce6b5d5fc5a3865a0",
    65520: "b88dbbb704d147d77bcbe922858f4651eb6cd74802b772b44c5690e4913b8768",
    65521: "26416a84bee3e061f621c948e11175913bd7cb41fd66e87a1c5c8becfd4b8cd3",
    3_000_001: "882d3f63a0eba141535e77731caa2d48a74830e9e17dbc6c44cdd869fa72e67c",
}


@pytest.fixture
def chiave():
    return CHIAVE


def _scrivi(dati: bytes, versione: int = 2, informazioni=None,
            numero: bytes = NUMERO) -> tuple[bytes, formato.Scritto]:
    fuori = io.BytesIO()
    informazioni = {"nome": "x"} if informazioni is None else informazioni
    scritto = formato.scrivi_byte(fuori, CHIAVE, dati, informazioni, numero, versione)
    return fuori.getvalue(), scritto


def _apri(blob: bytes, **altro) -> formato.Contenuto:
    return formato.Contenuto(io.BytesIO(blob), CHIAVE, **altro)


def _controlla(blob: bytes, **altro) -> formato.Controllo:
    return formato.controlla(io.BytesIO(blob), CHIAVE, **altro)


def _ripara(blob: bytes, **altro) -> bytes:
    fuori = io.BytesIO()
    formato.ripara(io.BytesIO(blob), fuori, CHIAVE, **altro)
    return fuori.getvalue()


def _primo_dopo(gradino: int) -> int:
    basso, alto = 0, 2 * gradino + 100
    while basso < alto:
        mezzo = (basso + alto) // 2
        if formato.riempita(mezzo) >= gradino:
            alto = mezzo
        else:
            basso = mezzo + 1
    return basso


def _confini() -> list[int]:
    attorno = {0, 1, 15, 16, 17}
    for blocchi in (1, 2, 3, 16, 17):
        attorno |= {blocchi * BLOCCO + passo for passo in (-9, -8, -7, -1, 0, 1)}
    for circa in (4096, 70_000, 300_000, 2_500_000, 5_300_000):
        ultimo = _primo_dopo(formato.riempita(circa) + 1) - 1
        attorno |= {ultimo - 1, ultimo, ultimo + 1}
    caso = random.Random(7)
    attorno |= {caso.randrange(4_000_000) for _ in range(12)}
    return sorted(attorno)


@pytest.mark.parametrize("quanto", _confini())
def test_andata_e_ritorno_byte_per_byte(quanto):
    dati = random.Random(quanto).randbytes(quanto)
    blob, scritto = _scrivi(dati)
    contenuto = _apri(blob)
    assert contenuto.tutto() == dati and contenuto.dimensione == quanto
    assert contenuto.apri().read() == dati
    assert scritto.dimensione == quanto and scritto.peso == len(blob)
    assert scritto.sha256 == hashlib.sha256(dati).hexdigest()
    pezzi = []
    assert _controlla(blob, ogni_pezzo=pezzi.append).buono
    vecchi = []
    assert _controlla(_scrivi(dati, 1)[0], ogni_pezzo=vecchi.append).buono
    assert pezzi == vecchi and b"".join(pezzi) == dati
    caso = random.Random(quanto)
    lettore = contenuto.apri()
    for _ in range(20):
        dove = caso.randrange(quanto + 2)
        lettore.seek(dove)
        assert lettore.read(70_000) == dati[dove:dove + 70_000]


@pytest.mark.parametrize("quanto", sorted(VECCHI))
def test_la_versione_1_resta_quella_di_prima_byte_per_byte(quanto):
    dati = random.Random(quanto).randbytes(quanto)
    blob, _ = _scrivi(dati, 1, {"nome": "x", "scritto": 1.5})
    assert hashlib.sha256(blob).hexdigest() == VECCHI[quanto]
    assert _apri(blob).tutto() == dati and _apri(blob).forma.versione == 1


@pytest.mark.parametrize("circa", [0, 5000, 150_000, 1_234_567])
def test_dentro_un_gradino_da_fuori_e_tutto_uguale(circa):
    cima = formato.riempita(circa)
    primo = _primo_dopo(cima)
    ultimo = _primo_dopo(cima + 1) - 1
    assert primo <= circa <= ultimo
    caso = random.Random(circa)
    visti = set()
    for quanto in {primo, ultimo, circa, caso.randint(primo, ultimo)}:
        blob, scritto = _scrivi(random.Random(quanto).randbytes(quanto))
        assert blob[:formato.TESTA.size] == blob[-formato.TESTA.size:] == scritto.testa
        visti.add((blob[:formato.TESTA.size], len(blob)))
        for largo in (3, 4, 8):
            if quanto >= 2 ** 16:
                assert quanto.to_bytes(largo, "big") not in scritto.testa
                assert quanto.to_bytes(largo, "little") not in scritto.testa
    assert len(visti) == 1
    assert formato.riempita(ultimo + 1) > cima
    assert primo == 0 or formato.riempita(primo - 1) < cima


def test_il_nastro_riempie_sempre_i_pezzi_e_lo_spreco_e_piccolo():
    caso = random.Random(3)
    for _ in range(4000):
        quanto = int(10 ** caso.uniform(0, 12))
        forma = formato.Forma.nuova(NUMERO, quanto, 500, 2)
        assert forma.cifrato == forma.pezzi * forma.pezzo
        assert forma.dimensione >= quanto + formato.CODA
        if quanto >= 100_000:
            assert forma.dimensione - quanto <= quanto / 32 + 2 * 4096


def test_i_gradini_sono_pochi():
    gradini = {formato.riempita(quanto) for quanto in range(1_000_000, 10_000_000, 1009)}
    assert len(gradini) < 120


def test_la_lunghezza_delle_informazioni_non_dipende_dal_peso():
    for lungo in range(3850, 3990):
        informazioni = {"nome": "y" * lungo}
        assert len({formato.Forma.nuova(
            NUMERO, 1, formato._spazio_per_la_meta(informazioni, 2), 2).meta}) == 1
    largo = len(formato._meta_in_byte({}, {}, formato.MASSIMA))
    assert largo >= len(formato._meta_in_byte({}, {}, formato.MASSIMA - 1))


def test_le_due_versioni_dello_stesso_numero_non_usano_la_stessa_chiave():
    dati = _dati(3 * BLOCCO + 9, 1)
    uno, due = _scrivi(dati, 1)[0], _scrivi(dati, 2)[0]
    forma = formato.Forma.da_testa(uno[:64])
    tratto = slice(forma.inizio, forma.inizio + 2 * BLOCCO)
    assert sum(a == b for a, b in zip(uno[tratto], due[tratto], strict=True)) < 1000


@pytest.mark.parametrize("quanto", [0, 17, 90_000, 3_300_000])
@pytest.mark.parametrize("via", [1, 63, 64, 5000, 70_000])
def test_un_file_tagliato_si_rimette_o_si_dice(quanto, via):
    dati = random.Random(quanto).randbytes(quanto)
    blob, scritto = _scrivi(dati)
    corto = blob[:len(blob) - via] if via < len(blob) else b""
    if not corto:
        return
    esito = _controlla(corto, testa=scritto.testa)
    assert not esito.buono and esito.tagliato
    if esito.leggibile:
        assert _apri(corto, testa=scritto.testa).tutto() == dati
        assert _ripara(corto, testa=scritto.testa) == blob
    else:
        with pytest.raises(formato.ContenutoRovinato):
            _ripara(corto, testa=scritto.testa)


@pytest.mark.parametrize("seme", range(30))
def test_un_bit_cambiato_dove_capita_si_vede_e_si_rimette(seme):
    caso = random.Random(seme)
    dati = caso.randbytes(caso.choice([1, 5000, 200_000, 2_200_000]))
    blob, scritto = _scrivi(dati)
    rotto = bytearray(blob)
    rotto[caso.randrange(len(rotto))] ^= 1 << caso.randrange(8)
    esito = _controlla(bytes(rotto), testa=scritto.testa)
    assert esito.leggibile and not esito.buono
    assert _apri(bytes(rotto), testa=scritto.testa).tutto() == dati
    assert _ripara(bytes(rotto), testa=scritto.testa) == blob


def test_due_blocchi_scambiati_si_scoprono():
    dati = _dati(5 * BLOCCO, 3)
    blob, _ = _scrivi(dati)
    forma = formato.Forma.da_testa(blob[:64])
    rotto = bytearray(blob)
    lungo = BLOCCO + 16
    uno, due = forma.dove_blocco(1), forma.dove_blocco(3)
    rotto[uno:uno + lungo], rotto[due:due + lungo] = (blob[due:due + lungo],
                                                      blob[uno:uno + lungo])
    esito = _controlla(bytes(rotto))
    assert not esito.buono and esito.blocchi_rovinati
    with pytest.raises(formato.ContenutoRovinato):
        _apri(bytes(rotto)).blocco(1)


def _con_la_coda(dati: bytes, coda: bytes, monkeypatch) -> bytes:
    vera = formato.Scrittore._riempi

    def finta(self):
        manca = self.forma.dimensione - self.dimensione - formato.CODA
        self._accoda(bytes(manca))
        self._accoda(coda)

    monkeypatch.setattr(formato.Scrittore, "_riempi", finta)
    try:
        return _scrivi(dati)[0]
    finally:
        monkeypatch.setattr(formato.Scrittore, "_riempi", vera)


def _senza_meta(blob: bytes) -> bytes:
    forma = formato.Forma.da_testa(blob[:64])
    rotto = bytearray(blob)
    rotto[70] ^= 1
    rotto[forma.peso - forma.inizio + 6] ^= 1
    return bytes(rotto)


def test_una_lunghezza_falsa_in_fondo_non_passa_per_buona(monkeypatch):
    dati = _dati(100_000, 5)
    blob = _con_la_coda(dati, (99_999).to_bytes(8, "big"), monkeypatch)
    esito = _controlla(blob)
    assert esito.riempimento_rovinato and not esito.buono and esito.leggibile
    assert _apri(blob).tutto() == dati
    with pytest.raises(formato.ContenutoRovinato):
        _ripara(blob)
    troppa = _senza_meta(_con_la_coda(dati, b"\xff" * 8, monkeypatch))
    assert not _controlla(troppa).leggibile
    with pytest.raises(formato.ContenutoRovinato):
        _apri(troppa).tutto()


@pytest.mark.parametrize("falsa", [99_999, 100_001, 0, -1, 2 ** 40, "100000", None, True])
def test_una_lunghezza_falsa_nelle_informazioni_non_passa(monkeypatch, falsa):
    vera = formato._meta_in_byte
    monkeypatch.setattr(formato, "_meta_in_byte", lambda impronte, dati, dimensione=None: vera(
        impronte, dati, falsa if dimensione == 100_000 else dimensione))
    dati = _dati(100_000, 6)
    blob, scritto = _scrivi(dati)
    esito = _controlla(blob, impronte={"blake2b": scritto.blake2b,
                                       "sha256": scritto.sha256})
    assert not esito.buono
    if esito.leggibile:
        assert _apri(blob).tutto() == dati


def test_una_dimensione_falsa_nell_intestazione_non_si_apre():
    import zlib
    blob, _ = _scrivi(_dati(100_000, 7))
    testa = bytearray(blob[:60])
    testa[40:48] = (99_000).to_bytes(8, "big")
    testa = bytes(testa) + zlib.crc32(bytes(testa)).to_bytes(4, "big")
    falso = testa + blob[64:-64] + testa
    assert not _controlla(falso).leggibile
    mezzo = testa + blob[64:]
    assert _controlla(mezzo).leggibile and _ripara(mezzo) == blob


@pytest.mark.parametrize("quanto", [0, 5, 100_000, 2_100_000])
def test_senza_informazioni_la_lunghezza_si_legge_in_fondo(quanto):
    dati = random.Random(quanto).randbytes(quanto)
    blob, scritto = _scrivi(dati)
    rotto = _senza_meta(blob)
    contenuto = _apri(rotto)
    assert contenuto.meta is None and contenuto.dimensione == quanto
    assert contenuto.tutto() == dati
    impronte = {"blake2b": scritto.blake2b, "sha256": scritto.sha256}
    assert _controlla(rotto, impronte=impronte).leggibile
    assert _ripara(rotto, impronte=impronte, dati={"nome": "x"}) == blob


def test_i_blocchi_di_solo_riempimento_si_rifanno_dal_nulla():
    quanto = next(q for q in range(4_200_000, 8_000_000, 5000)
                  if formato.riempita(q) - q > 2 * BLOCCO)
    dati = _dati(quanto, 8)
    blob, _ = _scrivi(dati)
    contenuto = _apri(blob)
    forma = contenuto.forma
    vuoti = range(contenuto.blocchi, forma.blocchi)
    assert len(vuoti) >= 1
    rotto = bytearray(blob)
    for blocco in vuoti:
        dove = forma.dove_blocco(blocco)
        rotto[dove:dove + forma.lunghezza(blocco) + 16] = os.urandom(
            forma.lunghezza(blocco) + 16)
    for riserva in range(forma.riserve_in(0)):
        dove = forma.dove_fascia(0) + (forma.pezzi_in(0) + riserva) * forma.pezzo
        rotto[dove] ^= 1
    esito = _controlla(bytes(rotto))
    assert esito.leggibile and not esito.buono and not esito.blocchi_persi
    assert esito.blocchi_rovinati == list(vuoti)
    assert _apri(bytes(rotto)).tutto() == dati
    assert _ripara(bytes(rotto)) == blob


def _rovina(percorso: Path, blocchi) -> None:
    dati = bytearray(percorso.read_bytes())
    forma = formato.Forma.da_testa(bytes(dati[:64]))
    for blocco in blocchi:
        dove = forma.dove_blocco(blocco)
        dati[dove:dove + BLOCCO] = os.urandom(BLOCCO)
    percorso.write_bytes(bytes(dati))


@pytest.mark.parametrize("prima, seconda", [(1, 2), (2, 1)])
def test_si_legge_un_pezzo_da_una_copia_e_uno_dall_altra(tmp_path, prima, seconda):
    dati = _dati(6 * BLOCCO + 11, 4)
    blob_uno, scritto = _scrivi(dati, prima)
    blob_due, _ = _scrivi(dati, seconda)
    uno, due = tmp_path / "uno.ofs", tmp_path / "due.ofs"
    uno.write_bytes(blob_uno)
    due.write_bytes(blob_due)
    _rovina(uno, [0, 1, 6])
    _rovina(due, [3, 4])
    informazioni = {"testa": scritto.testa, "dimensione": scritto.dimensione,
                    "blake2b": scritto.blake2b, "sha256": scritto.sha256}
    with ExitStack() as pila:
        fonti = prendi.Fonti(NUMERO.hex(), informazioni, CHIAVE, pila)
        fonti.aggiungi(uno, NUMERO.hex(), scritto.testa)
        fonti.aggiungi(due, NUMERO.hex(), scritto.testa)
        assert prendi.tutto(fonti, informazioni).getvalue() == dati


def test_una_copia_con_la_lunghezza_impossibile_si_salta(tmp_path, monkeypatch):
    dati = _dati(100_000, 5)
    storta = tmp_path / "storta.ofs"
    storta.write_bytes(_senza_meta(_con_la_coda(dati, b"\xff" * 8, monkeypatch)))
    buona = tmp_path / "buona.ofs"
    blob, scritto = _scrivi(dati)
    buona.write_bytes(blob)
    informazioni = {"testa": scritto.testa, "dimensione": scritto.dimensione,
                    "blake2b": scritto.blake2b, "sha256": scritto.sha256}
    with ExitStack() as pila:
        fonti = prendi.Fonti(NUMERO.hex(), informazioni, CHIAVE, pila)
        fonti.aggiungi(storta, NUMERO.hex(), scritto.testa)
        fonti.aggiungi(buona, NUMERO.hex(), scritto.testa)
        assert prendi.tutto(fonti, informazioni).getvalue() == dati


class Misto:

    def __init__(self, tmp_path, monkeypatch, archivio: int, copia: int):
        monkeypatch.setattr(formato, "SCRIVE", archivio)
        self.banco = Banco(tmp_path, CHIAVE)
        self.numero, self.dati = _un_file(self.banco, "a.jpg", 7 * BLOCCO + 123)
        self.copia = tmp_path / "copia.ofs"
        dati = _dati_del_blob(self.banco, self.numero)
        with open(self.copia, "wb") as fuori:
            formato.scrivi_byte(fuori, CHIAVE, self.dati, dati,
                                bytes.fromhex(self.numero), copia)
        monkeypatch.setattr(formato, "SCRIVE", 2)
        (self.banco.sorgente / "a.jpg").rename(tmp_path / "via.jpg")

    def ripara(self):
        controllore = _controllore(self.banco, copie=[lambda numero: self.copia])
        return controllore.controlla([self.numero])

    def tutto_bene(self) -> None:
        informazioni = self.banco.elenco.contenuto(self.numero)
        blob = self.banco.blob(self.numero).read_bytes()
        assert informazioni["testa"] == blob[:64] and informazioni["peso"] == len(blob)
        assert informazioni["dimensione"] == len(self.dati)
        assert _controlla(blob, testa=informazioni["testa"]).buono
        assert self.banco.dati(self.numero) == self.dati


@pytest.mark.parametrize("archivio, copia", [(1, 2), (2, 1)])
def test_una_copia_di_altra_versione_ripara_l_archivio(tmp_path, monkeypatch, archivio,
                                                       copia):
    misto = Misto(tmp_path, monkeypatch, archivio, copia)
    _rovina(misto.banco.blob(misto.numero), range(7))
    rapporto = misto.ripara()
    assert rapporto.come == {"copia": 1} and rapporto.riparati == [misto.numero]
    misto.tutto_bene()
    assert misto.banco.elenco.contenuto(misto.numero)["testa"][9] == copia
    numero = misto.numero
    misto.banco.riapri()
    riaperto = Elenco.apri(misto.banco.archivio, CHIAVE, sola_lettura=True)
    assert riaperto.contenuto(numero)["testa"][9] == copia
    riaperto.chiudi()


@pytest.mark.parametrize("archivio, copia", [(1, 2), (2, 1)])
def test_due_copie_rovinate_di_versioni_diverse_ne_fanno_una_buona(
        tmp_path, monkeypatch, archivio, copia):
    misto = Misto(tmp_path, monkeypatch, archivio, copia)
    sano = misto.banco.blob(misto.numero).read_bytes()
    _rovina(misto.banco.blob(misto.numero), [0, 1, 2])
    _rovina(misto.copia, [4, 5, 6])
    rapporto = misto.ripara()
    assert rapporto.come == {"pezzi": 1} and not rapporto.gemelli
    assert misto.banco.blob(misto.numero).read_bytes() == sano
    misto.tutto_bene()


@pytest.mark.parametrize("archivio, copia", [(1, 2), (2, 1)])
def test_le_informazioni_si_prendono_dalla_copia_di_altra_versione(
        tmp_path, monkeypatch, archivio, copia):
    misto = Misto(tmp_path, monkeypatch, archivio, copia)
    blob = misto.banco.blob(misto.numero)
    sano = blob.read_bytes()
    blob.write_bytes(_senza_meta(sano))
    _rovina(misto.copia, [0, 1, 2])
    rapporto = misto.ripara()
    assert rapporto.riparati == [misto.numero] and not rapporto.gemelli
    assert blob.read_bytes() == sano


def test_un_archivio_nuovo_non_scrive_da_nessuna_parte_il_peso_vero(tmp_path, chiave):
    banco = Banco(tmp_path, chiave)
    pesi = [70_001, 1_234_577, 333_333]
    for indice, peso in enumerate(pesi):
        banco.metti(f"{indice}.jpg", _dati(peso, indice))
    banco.giro()
    banco.copiatore._scrivi_nota()
    banco.elenco.fissa()
    trovati = list(banco.archivio.rglob("*.ofs"))
    assert len(trovati) >= 4
    for percorso in trovati:
        testa = percorso.read_bytes()[:64]
        assert testa[9] == 2
        forma = formato.Forma.da_testa(testa)
        assert forma.cifrato % forma.pezzo == 0
        assert percorso.stat().st_size == forma.peso
    tutto = b"".join(p.read_bytes() for p in banco.archivio.rglob("*") if p.is_file())
    for peso in pesi:
        assert str(peso).encode() not in tutto
        assert peso.to_bytes(8, "big") not in tutto
    grandezze = {p.stat().st_size for p in trovati}
    assert not grandezze & set(pesi)


def _come_un_programma_vecchio(monkeypatch) -> None:
    monkeypatch.setattr(formato, "VERSIONE", 1)
    monkeypatch.setattr(formato, "SCRIVE", 1)


def _foto_dell_archivio(cartella: Path) -> dict:
    return {p: p.read_bytes() for p in cartella.rglob("*") if p.is_file()}


def test_un_programma_vecchio_si_ferma_e_non_tocca_niente(tmp_path, monkeypatch):
    monkeypatch.setattr(formato, "SCRIVE", 1)
    banco = Banco(tmp_path, CHIAVE)
    _un_file(banco, "a.jpg", 5000)
    banco.elenco.fissa()
    monkeypatch.setattr(formato, "SCRIVE", 2)
    banco = banco.riapri()
    banco.chiudi()
    prima = _foto_dell_archivio(banco.archivio)
    _come_un_programma_vecchio(monkeypatch)
    for sola_lettura in (True, False):
        with pytest.raises(ErroreOfficina) as rifiuto:
            Elenco.apri(banco.archivio, CHIAVE, sola_lettura=sola_lettura)
        assert rifiuto.value.codice == "versione_piu_nuova"
        assert "Aggiorna il programma" in str(rifiuto.value)
    assert _foto_dell_archivio(banco.archivio) == prima


def test_la_fotografia_che_ferma_c_e_prima_del_primo_file(tmp_path):
    banco = Banco(tmp_path, CHIAVE)
    fotografie = list((banco.archivio / registro.ELENCO).glob("fotografia-*.ofs"))
    assert [p.name for p in fotografie] == ["fotografia-00000000.ofs"]
    assert fotografie[0].read_bytes()[9] == 2
    assert not list((banco.archivio / registro.CONTENUTI).rglob("*.ofs"))


def test_se_la_fotografia_non_si_scrive_l_archivio_si_apre_e_poi_riprova(tmp_path,
                                                                        monkeypatch):
    monkeypatch.setattr(formato, "SCRIVE", 1)
    banco = Banco(tmp_path, CHIAVE)
    numero, dati = _un_file(banco, "a.jpg", 5000)
    banco.chiudi()
    monkeypatch.setattr(formato, "SCRIVE", 2)
    vera = Elenco._fotografa

    def pieno(self, generazione):
        raise OSError(28, "disco pieno")

    monkeypatch.setattr(Elenco, "_fotografa", pieno)
    banco = Banco(tmp_path, CHIAVE)
    assert banco.dati(numero) == dati
    assert banco.elenco._versione < 2
    monkeypatch.setattr(Elenco, "_fotografa", vera)
    banco.elenco.registra([registro.fatto_radice("r2", "/finta", quando=1.0)])
    assert banco.elenco._versione == 2
    assert banco.elenco.fotografia_attuale().read_bytes()[9] == 2


def _vecchio(tmp_path, monkeypatch, quanto: int = 200_123):
    monkeypatch.setattr(formato, "SCRIVE", 1)
    banco = Banco(tmp_path, CHIAVE)
    numero, dati = _un_file(banco, "a.jpg", quanto)
    monkeypatch.setattr(formato, "SCRIVE", 2)
    return banco, numero, dati


@pytest.mark.parametrize("quanto", [0, 1, BLOCCO, 200_123, 2_300_000])
def test_la_conversione_non_cambia_un_byte_della_foto(tmp_path, monkeypatch, quanto):
    banco, numero, dati = _vecchio(tmp_path, monkeypatch, quanto)
    informazioni = _dati_del_blob(banco, numero)
    prima = banco.elenco.contenuto(numero)
    assert converti.converti(banco.archivio, banco.elenco, CHIAVE,
                             numero) == converti.CONVERTITO
    dopo = banco.elenco.contenuto(numero)
    assert banco.dati(numero) == dati and _dati_del_blob(banco, numero) == informazioni
    assert dopo["testa"] == banco.blob(numero).read_bytes()[:64] and dopo["testa"][9] == 2
    assert dopo["peso"] == banco.blob(numero).stat().st_size
    for uguale in ("dimensione", "blake2b", "sha256", "stato"):
        assert dopo[uguale] == prima[uguale]
    assert banco.elenco.fotografia_attuale().read_bytes()[9] == 2
    assert not banco.provvisori()
    assert converti.converti(banco.archivio, banco.elenco, CHIAVE,
                             numero) == converti.GIA_NUOVO


class Crollo(BaseException):
    pass


@pytest.mark.parametrize("dove", ["scrittura", "prima_dello_scambio", "dopo_lo_scambio"])
def test_un_crollo_a_meta_conversione_lascia_sempre_un_file_buono(tmp_path, monkeypatch,
                                                                 dove):
    banco, numero, dati = _vecchio(tmp_path, monkeypatch)
    banco.elenco.fissa()
    originale = banco.blob(numero).read_bytes()

    def crolla(*argomenti, **altri):
        raise Crollo

    with monkeypatch.context() as finto:
        finto.setattr(Path, "unlink", lambda self, missing_ok=False: None)
        if dove == "scrittura":
            finto.setattr(formato.Scrittore, "finisci", crolla)
        elif dove == "prima_dello_scambio":
            finto.setattr(converti.os, "replace", crolla)
        else:
            finto.setattr(converti, "_segna", crolla)
        with pytest.raises(Crollo):
            converti.converti(banco.archivio, banco.elenco, CHIAVE, numero)
    assert banco.dati(numero) == dati
    assert bool(banco.provvisori()) == (dove != "dopo_lo_scambio")
    if dove != "dopo_lo_scambio":
        assert banco.blob(numero).read_bytes() == originale
    banco = banco.riapri()
    rapporto = _controllore(banco).controlla([numero])
    assert rapporto.verde and rapporto.come == {"intatto": 1}
    atteso = converti.GIA_NUOVO if dove == "dopo_lo_scambio" else converti.CONVERTITO
    assert converti.converti(banco.archivio, banco.elenco, CHIAVE, numero) == atteso
    assert banco.dati(numero) == dati and not banco.provvisori()
    assert banco.elenco.contenuto(numero)["testa"][9] == 2


def test_un_file_rovinato_non_si_converte(tmp_path, monkeypatch):
    banco, numero, _ = _vecchio(tmp_path, monkeypatch)
    blob = banco.blob(numero)
    rotto = bytearray(blob.read_bytes())
    rotto[formato.Forma.da_testa(bytes(rotto[:64])).inizio + 40] ^= 1
    blob.write_bytes(bytes(rotto))
    assert converti.converti(banco.archivio, banco.elenco, CHIAVE,
                             numero) == converti.NON_SANO
    assert blob.read_bytes() == bytes(rotto) and not banco.provvisori()


def test_se_il_disco_scrive_male_resta_il_vecchio(tmp_path, monkeypatch):
    banco, numero, _ = _vecchio(tmp_path, monkeypatch)
    prima = banco.blob(numero).read_bytes()
    vera = os.fsync

    def sporca(fd):
        os.pwrite(fd, b"\x00\x01\x02", 6000)
        vera(fd)

    banco.elenco.fissa()
    with monkeypatch.context() as finto:
        finto.setattr(converti.os, "fsync", sporca)
        with pytest.raises(ErroreOfficina) as guaio:
            converti.converti(banco.archivio, banco.elenco, CHIAVE, numero)
    assert guaio.value.codice == "scritto_male"
    assert banco.blob(numero).read_bytes() == prima and not banco.provvisori()


def test_dopo_la_conversione_la_chiavetta_si_rimette_in_pari(tmp_path, monkeypatch):
    banco, numero, dati = _vecchio(tmp_path, monkeypatch)
    sopra = tmp_path / "chiavetta"
    sopra.mkdir()

    def aggiorna():
        lavoro = chiavetta.Chiavetta(banco.archivio, banco.elenco, CHIAVE,
                                     stesso_disco=lambda uno, altro: False)
        lavoro.prepara(sopra)
        return lavoro.aggiorna(sopra)

    assert aggiorna().finito
    la = registro.percorso_contenuto(sopra / chiavetta.CARTELLA, numero)
    assert la.read_bytes()[9] == 1
    converti.converti(banco.archivio, banco.elenco, CHIAVE, numero)
    resoconto = aggiorna()
    assert resoconto.finito and not resoconto.guai
    assert resoconto.copiati == 1 and resoconto.problemi == ["chiave_non_copiata"]
    assert la.read_bytes() == banco.blob(numero).read_bytes()
    assert _apri(la.read_bytes()).tutto() == dati


def test_il_programma_non_converte_mai_da_solo():
    chi = [percorso.name for percorso in (CASA / "officina").rglob("*.py")
           if percorso.name != "converti.py"
           and re.search(r"sicuro\.converti\b|sicuro import [^\n]*\bconverti\b",
                         percorso.read_text("utf-8"))]
    assert chi == []


def test_un_controllo_non_riscrive_i_file_vecchi(tmp_path, monkeypatch):
    banco, numero, _ = _vecchio(tmp_path, monkeypatch)
    prima = banco.blob(numero).read_bytes()
    assert _controllore(banco).controlla().verde
    assert banco.blob(numero).read_bytes() == prima and prima[9] == 1
    rotto = bytearray(prima)
    rotto[formato.Forma.da_testa(prima[:64]).inizio + 40] ^= 1
    banco.blob(numero).write_bytes(bytes(rotto))
    assert _controllore(banco).controlla([numero]).come == {"pezzetti": 1}
    assert banco.blob(numero).read_bytes() == prima
    assert controllo.STATI_BUONI
