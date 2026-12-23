from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from officina import registro
from officina.programma import NOME, carta, pagine
from officina.programma.ponti import PonteFinestrina, PontePrincipale

ICONA = Path(__file__).resolve().parent.parent / "web" / "statici" / "officina.ico"

MISURA_FINESTRINA = (560, 640)
MISURA_PRINCIPALE = (1320, 860)
MINIMA_PRINCIPALE = (960, 620)
FONDO = "#1B1C1D"
FONDO_CHIARO = "#F5F6F6"
ATTESA_DELLA_PRINCIPALE = 60.0
DURATA_DELL_USCITA = 0.9
PASSI_DELL_APERTURA = ["Apro l'archivio", "Preparo le proposte", "Ci siamo"]
RIPROVA_FRA = 3.0
DURATA_DELL_AVVISO = 10000
NON_RISPONDE = "Il programma non risponde"
RIPROVO = "Riprovo da solo fra qualche secondo."
NAVIGAZIONE_ANNULLATA = "OperationCanceled"


def aspetta_l_uscita() -> None:
    time.sleep(DURATA_DELL_USCITA)


def windows_e_chiaro() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as chiave:
            return bool(winreg.QueryValueEx(chiave, "AppsUseLightTheme")[0])
    except OSError:
        return False


def fondo_della_finestra() -> str:
    from officina.programma import aspetto

    try:
        tema = aspetto.leggi()["tema"]
    except Exception:
        tema = "sistema"
    chiaro = tema == "chiaro" or (tema == "sistema" and windows_e_chiaro())
    return FONDO_CHIARO if chiaro else FONDO


class Finestre:

    def _schermo(self) -> dict:
        try:
            schermi = self.webview.screens
        except Exception:
            return {}
        return {"screen": schermi[0]} if schermi else {}

    def _geometria(self) -> dict:
        scritta = carta.leggi().get("finestra")
        return scritta if isinstance(scritta, dict) else {}

    def _si_vede(self, x: int, y: int, larga: int, alta: int) -> bool:
        try:
            schermi = list(self.webview.screens)
        except Exception:
            return False
        for schermo in schermi:
            sx, sy = int(getattr(schermo, "x", 0)), int(getattr(schermo, "y", 0))
            sl, sa = int(schermo.width), int(schermo.height)
            if (min(x + larga, sx + sl) - max(x, sx) >= 200
                    and sy <= y + 20 <= sy + sa - 40):
                return True
        return False

    def crea_la_principale(self, indirizzo: str | None = None):
        from officina.web import sfoglia

        geometria = self._geometria()
        larga = int(geometria.get("larga") or MISURA_PRINCIPALE[0])
        alta = int(geometria.get("alta") or MISURA_PRINCIPALE[1])
        opzioni = dict(width=max(larga, MINIMA_PRINCIPALE[0]),
                       height=max(alta, MINIMA_PRINCIPALE[1]),
                       min_size=MINIMA_PRINCIPALE, background_color=fondo_della_finestra(),
                       js_api=PontePrincipale(self),
                       maximized=bool(geometria.get("massimizzata")),
                       text_select=True)
        if (geometria.get("x") is not None and geometria.get("y") is not None
                and self._si_vede(int(geometria["x"]), int(geometria["y"]), opzioni["width"], opzioni["height"])):
            opzioni.update(x=int(geometria["x"]), y=int(geometria["y"]))
        else:
            opzioni.update(self._schermo())
        if indirizzo:
            opzioni["url"] = indirizzo
        else:
            opzioni["html"] = pagine.attesa(self.apertura["titolo"], self.apertura["detto"],
                                            versione=self.versione,
                                            passi=PASSI_DELL_APERTURA)
        finestra = self.webview.create_window(NOME, **opzioni)
        finestra.events.closing += self._quando_chiude
        finestra.events.loaded += self._accendi_i_tasti_del_browser
        finestra.events.maximized += lambda: self._segna_massimizzata(True)
        finestra.events.restored += lambda: self._segna_massimizzata(False)
        self.principale = finestra
        sfoglia.imposta_chi_sceglie(self.scegli_cartella)
        return finestra

    def _impostazioni_di_webview2(self, cosa):
        return self._nella_finestra(lambda forma: cosa(forma.webview.CoreWebView2))

    def _nella_finestra(self, cosa):
        if sys.platform != "win32" or self.principale is None:
            return None
        from System import Func, Type

        forma = self.principale.native
        esito: dict = {}

        def dentro():
            try:
                esito["valore"] = cosa(forma)
            except Exception as guasto:
                esito["guasto"] = guasto

        forma.Invoke(Func[Type](dentro))
        if "guasto" in esito:
            raise esito["guasto"]
        return esito.get("valore")

    def tocca_la_finestra(self) -> None:
        finestra = self.principale or self.finestrina
        if sys.platform != "win32" or finestra is None:
            return
        from System import Func, InvalidOperationException, Type

        forma = getattr(finestra, "native", None)
        if forma is None or forma.IsDisposed or not forma.IsHandleCreated:
            return
        try:
            forma.Invoke(Func[Type](lambda: None))
        except InvalidOperationException:
            return

    def _accendi_i_tasti_del_browser(self) -> None:
        def accendi(nucleo):
            nucleo.Settings.AreBrowserAcceleratorKeysEnabled = True
            nucleo.Settings.IsZoomControlEnabled = False
            nucleo.Settings.IsBuiltInErrorPageEnabled = False
            if not self._guardia_accesa:
                nucleo.NavigationCompleted += self._quando_non_risponde
                self._guardia_accesa = True
            if not self._richieste_libere:
                from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext

                nucleo.RemoveWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All)
                self._richieste_libere = True
            return True

        try:
            self._impostazioni_di_webview2(accendi)
            self.guasto_dei_tasti = ""
        except Exception as guasto:
            self.guasto_dei_tasti = f"{type(guasto).__name__}: {guasto}"
            registro.avviso("programma.tasti_non_accesi", **registro.dove_si_e_rotto(guasto))

    def da_riprovare(self, esito, indirizzo: str) -> bool:
        if bool(esito.IsSuccess) or not indirizzo.startswith("http"):
            return False
        if int(getattr(esito, "HttpStatusCode", 0) or 0):
            return False
        return str(esito.WebErrorStatus) != NAVIGAZIONE_ANNULLATA

    def _quando_non_risponde(self, nucleo, esito) -> None:
        indirizzo = str(nucleo.Source or "")
        if not self.da_riprovare(esito, indirizzo):
            if bool(esito.IsSuccess) and indirizzo.startswith("http"):
                self._giro_di_riprova += 1
            return
        self._giro_di_riprova += 1
        giro = self._giro_di_riprova
        nucleo.NavigateToString(pagine.attesa(NON_RISPONDE, RIPROVO, versione=self.versione,
                                              fotina="ferma"))

        def riprova():
            if giro == self._giro_di_riprova and self.principale is not None:
                self.principale.load_url(indirizzo)

        tempo = threading.Timer(RIPROVA_FRA, riprova)
        tempo.daemon = True
        tempo.start()

    def impostazioni_della_finestra(self) -> dict | None:
        try:
            return self._impostazioni_di_webview2(lambda nucleo: {
                "tasti": bool(nucleo.Settings.AreBrowserAcceleratorKeysEnabled),
                "zoom": bool(nucleo.Settings.IsZoomControlEnabled),
                "menu": bool(nucleo.Settings.AreDefaultContextMenusEnabled),
                "strumenti": bool(nucleo.Settings.AreDevToolsEnabled),
                "barra": bool(nucleo.Settings.IsStatusBarEnabled),
                "pagina_di_edge": bool(nucleo.Settings.IsBuiltInErrorPageEnabled)})
        except Exception as guasto:
            return {"guasto": type(guasto).__name__}

    def avvisa(self, titolo: str, testo: str) -> bool:
        def mostra(forma):
            from System.Drawing import Icon
            from System.Windows.Forms import NotifyIcon, ToolTipIcon

            if self._icona_degli_avvisi is None:
                icona = NotifyIcon()
                icona.Icon = Icon(str(ICONA))
                icona.Text = NOME[:63]
                icona.BalloonTipClicked += lambda *_: self._davanti(forma)
                icona.Click += lambda *_: self._davanti(forma)
                self._icona_degli_avvisi = icona
            icona = self._icona_degli_avvisi
            icona.Visible = True
            icona.ShowBalloonTip(DURATA_DELL_AVVISO, str(titolo)[:63] or NOME,
                                 str(testo)[:255] or " ", getattr(ToolTipIcon, "None"))
            return True

        try:
            return bool(self._nella_finestra(mostra))
        except Exception as guasto:
            registro.avviso("programma.avviso_non_mostrato", **registro.dove_si_e_rotto(guasto))
            return False

    def _davanti(self, forma) -> None:
        from System.Windows.Forms import FormWindowState

        if forma.WindowState == FormWindowState.Minimized:
            forma.WindowState = FormWindowState.Normal
        forma.Activate()

    def togli_l_icona_degli_avvisi(self) -> None:
        icona, self._icona_degli_avvisi = self._icona_degli_avvisi, None
        if icona is None:
            return
        try:
            self._nella_finestra(lambda _forma: (setattr(icona, "Visible", False), icona.Dispose()))
        except Exception as guasto:
            registro.avviso("programma.icona_non_tolta", **registro.dove_si_e_rotto(guasto))

    def avanzamento(self, percento) -> bool:
        def mostra(forma):
            self._barra.mostra(int(forma.Handle.ToInt64()), percento)
            return True

        try:
            return bool(self._nella_finestra(mostra))
        except Exception as guasto:
            registro.avviso("programma.barra_non_aggiornata", **registro.dove_si_e_rotto(guasto))
            return False

    def tasti_del_browser_accesi(self) -> bool | None:
        try:
            risposta = self._impostazioni_di_webview2(
                lambda nucleo: bool(nucleo.Settings.AreBrowserAcceleratorKeysEnabled))
        except Exception as guasto:
            self.guasto_dei_tasti = f"{type(guasto).__name__}: {guasto}"
            return None
        return None if risposta is None else bool(risposta)

    def _segna_massimizzata(self, si: bool) -> None:
        self._massimizzata = si

    def fai_uscire(self, finestra) -> None:
        if finestra is None:
            return
        try:
            uscita = finestra.evaluate_js("window.finisci ? window.finisci() : false")
        except Exception:
            return
        if uscita is True:
            aspetta_l_uscita()

    def segna_l_apertura(self, fase: int) -> None:
        self.fase_apertura = fase
        if self.principale is None:
            return
        try:
            self.principale.evaluate_js(f"window.segna && window.segna({int(fase)})")
        except Exception:
            pass

    def _mostra_la_principale(self, indirizzo: str) -> None:
        if self.principale is None:
            self.fai_uscire(self.finestrina)
            self.crea_la_principale(indirizzo)
        else:
            self.fai_uscire(self.principale)
            self.principale.load_url(indirizzo)
        if self.finestrina is not None:
            self.principale.events.loaded.wait(ATTESA_DELLA_PRINCIPALE)
            vecchia, self.finestrina = self.finestrina, None
            vecchia.destroy()
        threading.Thread(target=self._guarda_gli_aggiornamenti, name="aggiornamenti",
                         daemon=True).start()

    def crea_la_finestrina(self):
        larga, alta = MISURA_FINESTRINA
        finestra = self.webview.create_window(
            NOME, html=pagine.finestrina(self.versione), js_api=PonteFinestrina(self),
            width=larga, height=alta, resizable=False, background_color=fondo_della_finestra(),
            **self._schermo())
        finestra.events.closing += self._quando_chiude_la_finestrina
        self.finestrina = finestra
        return finestra

    def _quando_chiude_la_finestrina(self) -> bool:
        if self.principale is None:
            self.installatore.ferma()
        return True
