import os
import time

import pytest

from officina.archivio import accesso
from officina.impostazioni import PREDEFINITE
from officina.web.strade import tentativi
from prove.test_forziere_sempre import casa  # noqa: F401
from prove.test_sicurezza_strade_accessi import (  # noqa: F401
    _quante_cartelle,
    locale,
    portatile,
)

DI_RETE = ("\\\\server\\condivisa", "//server/condivisa", '"\\\\server\\x"')
JSON = {"accept": "application/json"}


@pytest.mark.parametrize("scritto", DI_RETE)
@pytest.mark.parametrize(("strada", "campo"), [
    ("/sincronia/applica", "quale"),
    ("/importazione/cartella", "percorso"),
    ("/raccolta/conta", "dove"),
    ("/copia-esterna/cartella", "percorso"),
    ("/persone/1/insegna", "cartella"),
])
def test_nessuna_strada_tocca_un_computer_di_rete_scritto_a_mano(
        portatile, archivio_pieno, monkeypatch, strada, campo, scritto):  # noqa: F811
    from pathlib import Path

    toccati = []
    vero = Path.is_dir

    def is_dir(percorso, *altro, **chiavi):
        if "server" in str(percorso):
            toccati.append(str(percorso))
        return vero(percorso, *altro, **chiavi)

    monkeypatch.setattr(Path, "is_dir", is_dir)
    prima = _quante_cartelle(archivio_pieno)
    risposta = portatile.post(strada, data={campo: scritto, "password": "una-password-finta"},
                              headers=JSON)
    assert risposta.status_code == 400
    assert "percorso di rete" in risposta.json()["messaggio"]
    assert not toccati and _quante_cartelle(archivio_pieno) == prima


def test_la_cartella_di_rete_gia_scelta_continua_a_funzionare():
    from officina.errori import ErroreOfficina
    from officina.web.strade import base

    scelta = "\\\\nas\\foto"
    base.niente_rete_scritta_a_mano(scelta, scelta)
    base.niente_rete_scritta_a_mano(scelta + "\\pacchetto", scelta)
    for altra in ("\\\\nas\\foto2", "\\\\nas\\foto\\..\\..\\altro", "\\\\ladro\\foto"):
        with pytest.raises(ErroreOfficina):
            base.niente_rete_scritta_a_mano(altra, scelta, "")


def test_dal_portatile_i_tempi_di_blocco_del_fisso_restano(
        portatile, locale, archivio_pieno):  # noqa: F811
    archivio_pieno.imposta("blocco_dopo_minuti", 3)
    archivio_pieno.imposta("chiusura_dopo_minuti", 5)
    archivio_pieno.imposta("griglia_altezza_riga", 333)
    portatile.post("/impostazioni/riporta-i-valori")
    assert archivio_pieno.impostazione("blocco_dopo_minuti") == 3
    assert archivio_pieno.impostazione("chiusura_dopo_minuti") == 5
    assert archivio_pieno.impostazione("griglia_altezza_riga") == (
        PREDEFINITE["griglia_altezza_riga"])
    locale.post("/impostazioni/riporta-i-valori", follow_redirects=False)
    assert archivio_pieno.impostazione("blocco_dopo_minuti") == PREDEFINITE["blocco_dopo_minuti"]


def test_la_pagina_delle_chiavi_ha_il_freno(locale, monkeypatch):  # noqa: F811
    from officina.web.strade import chiavi

    provate = []

    def mai(_cassa, password):
        provate.append(password)
        return False

    vera = type(chiavi.forziere.per(accesso.aperto().dove))
    monkeypatch.setattr(vera, "acceso", property(lambda cassa: True))
    monkeypatch.setattr(vera, "la_password_e_giusta", mai)
    monkeypatch.setattr(tentativi, "freno", tentativi.FrenoDelleProve(orologio=lambda: 0.0))
    for giro in range(20):
        ultima = locale.post("/chiavi", data={"password": f"finta-{giro}"})
    assert len(provate) == tentativi.LIBERI
    assert "Troppi tentativi" in ultima.text
    assert tentativi.freno.da_aspettare("qui") == 0


PAROLA = "una password finta lunga"
DEL_LADRO = "la password di un altro"


@pytest.fixture
def con_la_chiave(archivio, monkeypatch):
    from officina import forziere
    from officina.sicuro import sempre

    monkeypatch.setattr(forziere, "COSTO", 2 ** 10)
    cassa = forziere.per(archivio.dove)
    chiave = bytes(range(32))
    sempre._scrivi_la_testa(cassa, PAROLA, chiave)
    forziere.tieni_la_chiave(cassa.cartella, chiave, PAROLA, cassa.file)
    yield cassa
    forziere.dimentica_la_chiave(cassa.cartella)


def test_togliere_il_file_del_forziere_non_toglie_il_blocco(con_la_chiave):
    from officina.web import blocco

    guardia = blocco.Guardia()
    guardia.blocca_adesso("qui")
    con_la_chiave.file.rename(con_la_chiave.file.with_name("via"))
    assert not con_la_chiave.acceso and con_la_chiave.protetto
    assert guardia.controlla("qui", 10, con_la_chiave.protetto)
    assert not con_la_chiave.la_password_e_giusta(DEL_LADRO)
    assert con_la_chiave.la_password_e_giusta(PAROLA)
    assert con_la_chiave.acceso


def test_un_forziere_messo_da_un_altro_non_apre_e_torna_il_vero(con_la_chiave):
    from officina.sicuro import sempre

    con_la_chiave.file.write_bytes(sempre.testa(DEL_LADRO, bytes(32)))
    assert not con_la_chiave.la_password_e_giusta(DEL_LADRO)
    assert con_la_chiave.la_password_e_giusta(PAROLA)
    assert len(list(con_la_chiave.file.parent.glob("*.estraneo-*"))) == 1
    assert sempre.apri_la_busta(con_la_chiave.file, PAROLA) == bytes(range(32))


def test_il_server_chiede_la_password_anche_senza_il_file(
        locale, archivio_pieno, monkeypatch):  # noqa: F811
    from officina import forziere
    from officina.web import blocco

    vero = forziere._aperta_per
    monkeypatch.setattr(forziere, "_aperta_per", lambda cartella: vero(cartella) or object())
    archivio_pieno.imposta("blocco_dopo_minuti", 10)
    blocco.guardia.blocca_adesso("qui")
    try:
        assert locale.get("/impostazioni", headers=JSON).status_code == 403
    finally:
        blocco.guardia.dimentica_tutti()


def test_un_archivio_nuovo_non_copre_la_copia_di_quello_vecchio(archivio, tmp_path):
    import json

    from officina.archivio import riserva

    disco = tmp_path / "disco"
    disco.mkdir()
    posto_della_copia = riserva.dove_va(disco, archivio.dove.nome)
    assert riserva.parti(archivio, disco, in_sottofondo=False)["fase"] == "fatto"
    assert not list(posto_della_copia.parent.glob("*-di-prima-*"))
    (posto_della_copia / "foto").mkdir(exist_ok=True)
    (posto_della_copia / "foto" / "vecchia.jpg").write_bytes(b"finta")
    (posto_della_copia / riserva.DI_CHI).write_text(json.dumps({"archivio": "un-altro"}), "utf-8")
    prima = (posto_della_copia / "archivio" / f"{archivio.dove.nome}.sqlite").read_bytes()

    esito = riserva.parti(archivio, disco, in_sottofondo=False)
    assert esito["fase"] == "fatto" and "un altro archivio" in esito["errori"][0]
    [tenuta] = posto_della_copia.parent.glob("*-di-prima-*")
    assert (tenuta / "archivio" / f"{archivio.dove.nome}.sqlite").read_bytes() == prima
    assert (tenuta / "foto" / "vecchia.jpg").is_file()
    assert not riserva.parti(archivio, disco, in_sottofondo=False)["errori"]


def test_una_copia_di_prima_senza_nome_si_tiene_una_volta(archivio, tmp_path):
    from officina.archivio import riserva

    disco = tmp_path / "disco"
    posto_della_copia = riserva.dove_va(disco, archivio.dove.nome)
    (posto_della_copia / "archivio").mkdir(parents=True)
    (posto_della_copia / "archivio" / f"{archivio.dove.nome}.sqlite").write_bytes(b"buona")
    for _ in range(2):
        assert not riserva.parti(archivio, disco, in_sottofondo=False)["errori"]
    [tenuta] = posto_della_copia.glob("archivio-di-prima-*")
    assert (tenuta / f"{archivio.dove.nome}.sqlite").read_bytes() == b"buona"


@pytest.fixture
def carta(monkeypatch, tmp_path):
    from officina.programma import carta

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    monkeypatch.setattr(carta, "PAUSA_DI_LETTURA", 0)
    monkeypatch.setattr(carta, "_letta", [None, ""])
    return carta


def test_il_foglio_del_programma_occupato_non_si_svuota(carta, monkeypatch):
    carta.scrivi({"cartella_dati": "/finta", "copia_esterna": "/disco"})

    def occupato(_dove):
        raise PermissionError("occupato")

    with monkeypatch.context() as finto:
        finto.setattr(carta, "_testo_della_carta", occupato)
        assert carta.leggi()["cartella_dati"] == "/finta"
        carta.aggiorna(altro=1)
        carta.file_copia().unlink()
        with pytest.raises(PermissionError):
            carta.aggiorna(altro=2)
    assert carta.leggi()["copia_esterna"] == "/disco" and carta.leggi()["altro"] == 1


def test_il_foglio_del_programma_rovinato_torna_dalla_copia(carta):
    carta.scrivi({"cartella_dati": "/finta"})
    carta.file_carta().write_text('{"cartella_d', encoding="utf-8")
    assert carta.leggi()["cartella_dati"] == "/finta"
    assert carta.leggi()["cartella_dati"] == "/finta"
    carta.file_carta().unlink()
    assert carta.leggi() == {}


def test_un_heic_che_dichiara_troppe_voci_si_ferma_subito():
    from officina.miglioria import heif_scatole

    with pytest.raises(heif_scatole.ScatolaStrana):
        heif_scatole._numero(b"\x00\x01", 1, 4)


def _video(posto, colore=(200, 30, 30)):
    import av
    import numpy

    with av.open(str(posto), "w", format="mp4") as fuori:
        traccia = fuori.add_stream("libx264", rate=10)
        traccia.width, traccia.height = 64, 48
        for _ in range(5):
            quadro = av.VideoFrame.from_ndarray(
                numpy.full((48, 64, 3), colore, "uint8"), format="rgb24")
            fuori.mux(traccia.encode(quadro))
        fuori.mux(traccia.encode())
    return posto


def test_un_video_con_una_sigla_sconosciuta_non_fa_cadere_il_programma(tmp_path):
    import subprocess
    import sys

    buono = _video(tmp_path / "buono.mp4")
    strano = tmp_path / "strano.mp4"
    strano.write_bytes(buono.read_bytes().replace(b"avc1", b"zzQ9"))
    fatto = subprocess.run([sys.executable, "-c", (
        "import sys; from pathlib import Path; from officina.immagini import fotogrammi as f\n"
        "assert f._da_decodificatore(Path(sys.argv[1]))\n"
        "try:\n    f._da_decodificatore(Path(sys.argv[2])); print('letto')\n"
        "except (OSError, ValueError):\n    print('rifiutato')\n")
        , str(buono), str(strano)], capture_output=True, text=True, timeout=90, check=False)
    assert fatto.returncode == 0, fatto.stderr
    assert fatto.stdout.strip() == "rifiutato"


def test_un_elenco_travestito_da_video_non_legge_i_file_vicini(tmp_path):
    from officina.immagini import fotogrammi

    _video(tmp_path / "vero.mp4")
    finto = tmp_path / "finto.mp4"
    finto.write_text("ffconcat version 1.0\nfile vero.mp4\n")
    with pytest.raises((OSError, ValueError)):
        fotogrammi._da_decodificatore(finto)


def test_le_domande_in_sottofondo_non_tengono_sveglio_il_blocco():
    from officina.web import blocco

    for strada in ("/api/avvisi", "/api/in-corso", "/api/schermo"):
        assert blocco.e_attivita(strada) is False
    assert blocco.e_attivita("/api/sei-qui") is True


def test_un_portatile_tolto_mentre_entra_resta_fuori(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from officina.programma import carta
    from officina.schermo import patto, porta

    scritti = {"portatili": {"p1": {"nome": "x", "gettone": patto.impronta_del_gettone("g")}}}
    monkeypatch.setattr(carta, "leggi", lambda: scritti)
    monkeypatch.setattr(carta, "aggiorna", lambda **cose: scritti.update(cose))
    mia = porta.Porta()
    mia.aperta = True
    monkeypatch.setattr(porta, "porta", mia)

    def e_giusta(_password):
        porta.dimentica("p1")
        return True

    mia.chi_password = SimpleNamespace(serve=lambda: True, e_giusta=e_giusta)
    with pytest.raises(porta.NoDallaPorta):
        mia.entra("p1", "g", "x")
    assert mia.collegato() is None and scritti["portatili"] == {}
    scritti["portatili"] = {"p1": {"nome": "x", "gettone": patto.impronta_del_gettone("g")}}
    mia.chi_password = None
    assert mia.chi_e(mia.entra("p1", "g", "x")) == "p1"


def test_senza_elenco_un_originale_guasto_non_copre_la_copia_buona(tmp_path):
    from officina.archivio import riserva

    originale = tmp_path / "a.jpg"
    verso = tmp_path / "copia" / "a.jpg"
    originale.write_bytes(b"buona" * 100)
    attesa = riserva._impronta(originale)
    lavoro = riserva.Lavoro()
    assert riserva._una_foto(originale, attesa, verso, None, lavoro)["impronta"] == attesa
    originale.write_bytes(b"rotta" * 90)
    assert riserva._una_foto(originale, attesa, verso, None, lavoro) is None
    assert verso.read_bytes() == b"buona" * 100
    assert lavoro.diversi == 1 and not list(verso.parent.glob("*" + riserva.IN_ARRIVO))


def test_una_chiave_copiata_resta_fuori_dalla_cronologia_di_windows(monkeypatch):
    import ctypes

    from officina.programma import appunti

    messi, memoria = [], {}

    class Utente:
        numero = 7

        def __getattr__(self, nome):
            return lambda *cosa: 1

        def GetClipboardSequenceNumber(self):
            return self.numero

        def RegisterClipboardFormatW(self, nome):
            messi.append(nome)
            return 500 + len(messi)

        def SetClipboardData(self, formato, blocco):
            memoria[formato] = blocco.raw
            return 1

        def EmptyClipboard(self):
            memoria.clear()
            return 1

    class Nucleo:
        def GlobalAlloc(self, _come, quanto):
            return ctypes.create_string_buffer(quanto)

        def GlobalLock(self, blocco):
            return blocco

        GlobalUnlock = GlobalFree = lambda self, blocco: None

    utente = Utente()
    monkeypatch.setattr(appunti.sys, "platform", "win32")
    monkeypatch.setattr(appunti, "_funzioni", lambda: (ctypes, utente, Nucleo()))
    appunti.copia("normale")
    assert not messi and list(memoria) == [appunti.TESTO_UNICODE]
    appunti.copia("una chiave", segreto=True)
    assert tuple(messi) == appunti.FUORI_DALLA_CRONOLOGIA
    assert memoria[appunti.TESTO_UNICODE].decode("utf-16-le").startswith("una chiave")
    assert all(memoria[500 + n] == bytes(4) for n in (1, 2, 3))
    utente.numero = 8
    assert appunti.svuota_se_e_ancora(7) is False and memoria
    assert appunti.svuota_se_e_ancora(8) is True and not memoria


def test_le_copie_in_attesa_di_una_foto_chiusa_stanno_nella_cartella_dell_archivio(
        archivio_pieno, tmp_path, monkeypatch):
    from officina.importazione import scansione
    from officina.miglioria import attesa

    cartella = tmp_path / "FotoMie"
    cartella.mkdir()
    monkeypatch.setattr(scansione, "cartelle",
                        lambda _c, solo_attive: [{"percorso": str(cartella)}])
    radice = archivio_pieno.dove.radice
    foto = cartella / "Maria.jpg"
    aperta = {}
    monkeypatch.setattr(attesa.forziere, "chiave_aperta", aperta.get)
    with archivio_pieno.lettura() as connessione:
        assert attesa.cartella(connessione, foto, radice) == cartella / attesa.NOME
        aperta[radice] = b"k"
        assert attesa.cartella(connessione, foto, radice) == radice / attesa.NOME
        assert attesa.cartella(connessione, foto) == cartella / attesa.NOME
        assert attesa.cantieri(connessione, foto, radice) == [
            radice / attesa.NOME, cartella / attesa.NOME]
        foto.write_bytes(b"x")
        assert attesa.cartella(connessione, foto, radice) == cartella / attesa.NOME


def test_un_orologio_sbagliato_non_cancella_le_copie_delle_settimane():
    from pathlib import Path

    from officina.archivio import copie

    ora = copie.PRIMO_LUNEDI + 2900 * copie.UNA_SETTIMANA + 50 * copie.UN_GIORNO

    def fatta(quando):
        return copie.Copia(Path(f"{quando}.sqlite"), str(quando), "x", 1, quando)

    tutte = [fatta(ora - giorno * copie.UN_GIORNO) for giorno in (0, 1, 2, 9, 16, 23)]
    giuste = copie.da_tenere(tutte, ora)
    assert len(giuste) == 5
    for salto in (-4000, -400, -40, -10):
        adesso = ora + salto * copie.UN_GIORNO
        nuova = fatta(adesso)
        insieme = sorted([*tutte, nuova], key=lambda c: c.nato_il, reverse=True)
        tenute = copie.da_tenere(insieme, adesso)
        assert nuova.nome in tenute
        assert giuste <= tenute


def test_senza_il_file_della_cassaforte_la_password_giusta_lo_rimette(casa):  # noqa: F811
    from officina import forziere
    from officina.sicuro import sempre
    from prove.test_forziere_sempre import ALTRA, PAROLA, _acceso

    cassa = _acceso(casa)
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()
    testa = cassa.file.read_bytes()
    cassa.file.unlink()
    assert cassa.la_password_e_giusta(ALTRA) is False and not cassa.file.exists()
    assert cassa.la_password_e_giusta(PAROLA) is True
    assert cassa.file.read_bytes() == testa
    cassa.file.unlink()
    altra = sempre.testa(ALTRA, b"k" * 32)
    sempre._riserva(cassa).write_bytes(altra)
    assert cassa.la_password_e_giusta(ALTRA) is False and not cassa.file.exists()


def test_la_copia_esterna_senza_il_file_della_cassaforte_si_ferma_e_lo_dice(
        casa, tmp_path):  # noqa: F811
    from officina.archivio import riserva
    from prove.test_forziere_sempre import PAROLA, _acceso

    cassa = _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)
    cassa.file.rename(cassa.file.with_name("da-parte"))
    fuori = tmp_path / "disco"
    fuori.mkdir()
    esito = riserva.parti(archivio, fuori, in_sottofondo=False)
    assert esito["fase"] == "rotta" and riserva.SENZA_LA_TESTA in esito["errori"]
    assert not list(fuori.rglob("*.sqlite"))


def _rovina_l_inizio(file):
    dati = bytearray(file.read_bytes())
    dati[:200] = b"\x07" * 200
    file.write_bytes(bytes(dati))


@pytest.mark.parametrize("password", [None, "una password lunga di prova"])
def test_con_il_database_rotto_si_rimette_l_ultima_copia_buona(archivio, password):
    from officina import forziere
    from officina.archivio import accesso, copie
    from officina.modello import nodi
    from officina.sicuro import sempre

    dove = archivio.dove
    if password:
        pytest.importorskip("sqlcipher3")
        accesso.chiudi(con_copia=False)
        forziere.Forziere(dove).accendi(password)
        archivio = accesso.apri("finto", password=password)
    with archivio.scrittura() as connessione:
        nodi.crea(connessione, "nodo_salvato")
    archivio.copia_adesso("manuale")
    rovinata = archivio.copia_adesso("manuale")
    os.utime(rovinata.percorso, (time.time() + 60, time.time() + 60))
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()
    _rovina_l_inizio(rovinata.percorso)
    _rovina_l_inizio(dove.database)
    rotto = dove.database.read_bytes()
    with pytest.raises(Exception) as preso:
        accesso.apri("finto", password=password)
    assert (getattr(preso.value, "codice", None) == sempre.DATABASE_ROTTO
            or copie.database_rovinato(preso.value))
    accesso.chiudi(con_copia=False)
    sempre.rimetti_una_copia(forziere.per(dove), password)
    assert not password or not forziere._aperte
    riaperto = accesso.apri("finto", password=password)
    assert [n["nome"] for n in nodi.elenco(riaperto.connessione)] == ["nodo_salvato"]
    [da_parte] = [f for f in dove.database.parent.glob(f"*{copie.ROTTO}*")
                  if not f.name.endswith(("-wal", "-shm"))]
    assert da_parte.read_bytes() == rotto


def test_la_prenotazione_resta_finche_la_copia_non_e_rimessa(archivio, monkeypatch):
    from officina.archivio import accesso, copie

    copia = archivio.copia_adesso("manuale")
    dove = archivio.dove
    copie.prenota(dove, copia.nome)
    accesso.chiudi(con_copia=False)
    viste = []
    monkeypatch.setattr(copie, "ripristina",
                        lambda posizione, nome: viste.append(copie.prenotata(posizione)))
    copie.rimetti_se_prenotata(dove)
    assert viste == [copia.nome] and copie.prenotata(dove) is None


def test_un_ricevuto_troncato_durante_un_lavoro_non_copre_quello_buono(archivio):
    from officina import forziere
    from officina.archivio import accesso
    from officina.importazione import impronta
    from officina.sicuro import ricevuti
    from prove.ricevuti_finti import PAROLA, chiusi, in_chiaro

    pytest.importorskip("sqlcipher3")
    accesso.chiudi(con_copia=False)
    forziere.Forziere(archivio.dove).accendi(PAROLA)
    aperto = accesso.apri("finto", password=PAROLA)
    dati = b"foto finta" * 500
    segno = impronta.dei_byte(dati)
    mio = aperto.dove.ricevute / segno[:2] / f"{segno}.jpg"
    with ricevuti.arrivo_chiuso(mio) as fuori:
        fuori.write(dati)
        fuori.finisci()
    with aperto.scrittura() as connessione:
        connessione.execute("INSERT INTO file_media (impronta, dimensione, genere, "
                            "aggiunto_il) VALUES (?, 3, 'immagine', '2026')", (segno,))
        connessione.execute("INSERT INTO percorsi (file_id, percorso, nome, presente, "
                            "visto_il) VALUES ((SELECT max(id) FROM file_media), ?, 'x', 1, "
                            "'2026')", (str(mio),))
    with ricevuti.presta(aperto, [mio]):
        mio.write_bytes(dati[:50])
    assert ricevuti.sul_disco(mio).read_bytes() == dati
    assert len(chiusi(aperto)) == 2 and in_chiaro(aperto) == []
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


class _PortaFinta:
    def proteggi(self, dati):
        return b"chiuso:" + dati[::-1]

    def sproteggi(self, dati):
        if not dati.startswith(b"chiuso:"):
            raise OSError("non e mio")
        return dati[7:][::-1]


def test_la_chiave_del_collegamento_si_protegge_senza_riabbinare(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    import ssl

    from officina.schermo import certificato

    prima = certificato.carica_o_crea(tmp_path)
    assert load_pem_private_key(prima.chiave.read_bytes(), None) and prima.parola is None
    monkeypatch.setattr(certificato, "_windows", _PortaFinta)
    for _ in range(2):
        dopo = certificato.carica_o_crea(tmp_path)
        assert dopo.impronta == prima.impronta
        assert certificato.CHIUSA in dopo.chiave.read_bytes()
        assert dopo.parola and dopo.parola not in dopo.chiave.read_bytes()
        assert repr(dopo.parola) not in repr(dopo)
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
        dopo.certificato, dopo.chiave, dopo.parola)


def test_se_windows_non_protegge_la_chiave_il_collegamento_resta(tmp_path, monkeypatch):
    from officina.schermo import certificato

    prima = certificato.carica_o_crea(tmp_path)

    class Rotta(_PortaFinta):
        def proteggi(self, dati):
            raise OSError("niente DPAPI")

    monkeypatch.setattr(certificato, "_windows", Rotta)
    dopo = certificato.carica_o_crea(tmp_path)
    assert dopo.impronta == prima.impronta and dopo.parola is None


def test_i_file_di_passaggio_stanno_nell_archivio_e_si_puliscono(archivio):
    from officina.web import passaggio

    dove = archivio.dove
    avanzo = dove.radice / passaggio.NOME / "vecchia"
    avanzo.mkdir(parents=True)
    (avanzo / "foto.zip").write_bytes(b"finta")
    mia = passaggio.nuova(dove)
    (mia / "foto.zip").write_bytes(b"in uso")
    assert passaggio.pulisci(dove) == 1
    assert not avanzo.exists() and (mia / "foto.zip").exists()
    passaggio.butta(mia)
    assert not (dove.radice / passaggio.NOME).exists()


def test_i_caricamenti_lasciano_libero_il_disco(archivio, monkeypatch):
    import asyncio

    from officina.web import passaggio, server

    def prova(strada, dichiarata, libero):
        monkeypatch.setattr(passaggio, "spazio_libero", lambda dove=None: libero)
        passati, usciti = [], []

        async def dentro(scope, receive, send):
            passati.append(1)

        async def manda(messaggio):
            usciti.append(messaggio)

        scope = {"type": "http", "path": strada, "method": "POST", "headers": [
            (b"content-type", b"multipart/form-data; boundary=x"),
            (b"content-length", str(dichiarata).encode())]}
        asyncio.run(server.CorpoLimitato(dentro)(scope, None, manda))
        return "passa" if passati else usciti[0]["status"]

    un_giga = 2 ** 30
    assert prova("/api/stampa/aggiungi", 5 * un_giga, 100 * un_giga) == "passa"
    assert prova("/api/stampa/aggiungi", 5 * un_giga, 6 * un_giga) == 413
    assert prova("/api/stampa/aggiungi", 2 ** 20, 0) == "passa"
    assert prova(server.STRADA_DEL_CAVO, un_giga, 100 * un_giga) == 413
    assert prova(server.STRADA_DEL_CAVO, 2 ** 20, 0) == "passa"


@pytest.mark.parametrize("minuti", [0, 10])
def test_entrando_dal_portatile_il_fisso_resta_bloccato(archivio_pieno, tmp_path, monkeypatch,
                                                        minuti):
    from fastapi.testclient import TestClient

    from officina.schermo import patto
    from officina.schermo import porta as porta_mod
    from officina.web import blocco, server
    from officina.web.strade import base, schermo

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))

    class Finto:
        acceso = aperto = protetto = sempre_cifrato = True

        def la_password_e_giusta(self, password):
            return password == "giusta"

    monkeypatch.setattr(base.forziere, "per", lambda dove: Finto())
    archivio_pieno.imposta("blocco_dopo_minuti", minuti)
    blocco.guardia.dimentica_tutti()
    porta = porta_mod.Porta()
    monkeypatch.setattr(porta_mod, "porta", porta)
    monkeypatch.setattr(porta_mod, "portatili", lambda: {
        "abc": {"nome": "Portatile", "gettone": patto.impronta_del_gettone("gettone")}})
    porta.aperta, porta.chi_password = True, schermo._PasswordDelForziere()
    fisso = TestClient(server.app, client=("127.0.0.1", 51000), follow_redirects=False)
    pagina = {"accept": "text/html"}
    try:
        assert fisso.get("/", headers=pagina).status_code == 200
        sessione = porta.entra("abc", "gettone", "giusta")
        portatile = TestClient(porta_mod.app_della_porta, follow_redirects=False,
                               headers={"x-schermo-sessione": sessione})
        assert portatile.get("/", headers=pagina).status_code == 200
        assert fisso.get("/", headers=pagina).headers["location"] == "/schermo/coperta"
        assert fisso.get("/schermo/coperta", headers=pagina).status_code == 200
        assert fisso.get("/api/in-corso").status_code == 200
        assert fisso.get("/miniatura/1").headers.get("location") == "/blocco"
        assert fisso.post("/schermo/stacca").status_code == 303
        assert fisso.get("/", headers=pagina).headers["location"] == "/blocco"
        assert fisso.get("/api/in-corso",
                         headers={"accept": "application/json"}).status_code == 403
        assert fisso.post("/blocco/apri", data={"password": "giusta"}).status_code == 303
        assert fisso.get("/", headers=pagina).status_code == 200
    finally:
        porta.stacca()
        blocco.guardia.dimentica_tutti()
