"""Fenster-Grundteil unter Windows (Plan docs/superpowers/plans/2026-11-19-windows.md, W4.1).

Was: Ersatz für die dünne Mac-Schicht in routes/fenster.py (Window Server über Quartz, Fakten über AX) und für die
Dialog-Prüfung vor einer Taste in routes/keys.py. Darüber läuft der Mac-Code unverändert.

Gemessen am 19.11.2026 (FL 26.1.7, Fenster oberster Ebene von FL64.exe):
- Projektfenster: Klasse TFruityLoopsMainForm, Titel „<Projekt> - FL Studio 2026“ (passt zu fenster.PROJEKTFENSTER).
  Playlist, Channel Rack, Mixer usw. sind Kindfenster darin, keine eigenen Fenster.
- Menü (Hauptmenü und Kontextmenüs): Klasse TQuickPopupMenuWindow, ohne Titel, WS_EX_TOPMOST, Besitzer Hauptfenster.
  Unter Windows gilt es als „Ebene“ fenster.POPUP_EBENE, wie FLs Menüs am Mac.
- Einstellungen (F10): eigenes Fenster TMIDIForm mit Titel, Besitzer Hauptfenster, Hauptfenster bleibt bedienbar
  (nicht modal; eine Taste ginge dort hinein: AnderesFenster).
- Meldung „Ungültiger Projektdatenordner“: TMsgForm mit Titel. Ein modaler Delphi-Dialog sperrt das Hauptfenster
  (IsWindowEnabled = 0); daran wird „modal“ erkannt.
- TApplication: unsichtbares Hilfsfenster ohne Fläche (fällt in fenster._von_fl heraus).
- Ein Fenster-„id“ ist unter Windows der hwnd; Rahmen in echten Pixeln (DPI-bewusst, w32.dpi_bewusst)."""

import queue
import time

from fl_mcp.windows import w32

HAUPT_KLASSE = "TFruityLoopsMainForm"
MENUE_KLASSEN = frozenset({"TQuickPopupMenuWindow"})
SYSTEM_MENUE = "#32768"     # Windows' eigene Popup-Menüs; in FLs Prozess sonst nie sichtbar (gemessen 20.11.2026)
# Für die Dialog-Prüfung (und damit die Brückenwache): FLs Menüs und ein Windows-Menü in FLs Prozess (Rat der Prüfung zu
# 8ba72b3: kein Lesen über die Brücke, solange in FL ein Menü offen ist)
FL_MENUE_KLASSEN = MENUE_KLASSEN | {SYSTEM_MENUE}
TIPP_KLASSEN = frozenset({"THintWindow", "tooltips_class32"})     # Hinweis-Blasen: kein Fenster, kein Dialog
# FLs kurze Anzeige („Rückgängig gemacht: …“, gemessen 19.11. nach Strg+Z): eigenes Fenster ohne Titel, 24 hoch, das
# kurz FLs aktives Fenster ist. Wie am Mac steht sie auf der Menü-Ebene (fenster._anzeige: Höhe unter
# ANZEIGE_HOEHE_MAX, nie ein Popup, nie ein Escape); vor einer Taste wird bis ANZEIGE_FRIST auf ihr Verschwinden gewartet.
ANZEIGE_KLASSEN = frozenset({"TLightweightLayeredControl"})
RAND_FREI = 2.0
# Fensterklassen, an denen WM_CLOSE live als „Abbrechen“ gemessen ist (20.11.2026, Belege data/windows/fenster/
# wm_close_messung.json): TNameEditForm (Pattern-Name, Halbtöne: Name, Farbe, Verlauf gleich) und TMIDIForm
# (Einstellungen). TTapTempoForm (Tempo-Tapper, 21.11.2026, data/windows/fenster/tempo_tapper_wm_close.json: 3 von 3 zu
# nach 0,05 s, Tempo und Kanäle gleich; FLs Verlauf bekommt wie am Mac „Regleranpassung (Tempo)“). Andere Klassen bekommen
# kein WM_CLOSE (fail closed: der Weg meldet „nichts gesendet“).
# Dialog-Mess-Durchgang unter Windows (Sitzung win-menue, 22.11.2026, data/windows/fenster/dialoge.json unter „gemessen“:
# je Klasse WM_CLOSE, danach Fingerabdruck und FLs Verlauf gleich): Farbauswahl, Plugin-Leistungsanzeige, Skript Ausgabe,
# Touch Tastatur, Plugin-Auswahl (Select effect/generator plugin), Taktart ändern, Remix, Fernsteuerungs- und
# Globale Linkeinstellungen. NICHT darin: TPRChordToolForm (Akkordfolge): WM_CLOSE führt dort zu FLs Frage
# „Ausstehende Änderungen“ (TMsgForm), die erst „Änderungen verwerfen“ schließt.
WM_CLOSE_GEMESSEN = frozenset({"TNameEditForm", "TMIDIForm", "TTapTempoForm", "TPaletteEditorForm", "TPluginMonitorForm",
                               "TPythonForm", "TTouchKeybForm", "TPluginListForm", "TPRTimeSigForm", "TDemucsForm",
                               "TMIDIInputForm", "TMIDIInputForm_Generic",
                               "TParamCtrlForm"})     # Drehregler (Tools > Zuletzt bearbeitet > Einstellen), 29.11.2026: zu, Wert gleich
# win-kuerzel 29.11.2026: die Werkzeug-Fenster der Piano Roll (Kürzel-Läufer windows/kuerzel_live.py, Gruppe pr_dialoge,
# Rohwerte data/windows/abnahme/kuerzel/pr_dialoge_20261129_033048.json und _033551.json): je 3 von 3 per WM_CLOSE zu,
# danach Notenfläche (Bild), FLs Verlauf und Kanalzahl wie vorher, also „Abbrechen“ ohne Anwenden.
WM_CLOSE_GEMESSEN = WM_CLOSE_GEMESSEN | frozenset({
    "TPRArpForm", "TPRFlamForm", "TPRLegatoForm", "TPRSliceForm", "TPRTripletForm", "TPRLFOForm", "TPRKeyLimitForm",
    "TPRRandomForm", "TPRLevelScaleForm", "TPRFlipForm", "TPRStrumForm", "TPRTimeSigForm", "TPRQuantizeForm",
    "TWAVRenderForm"})      # Mixer „Rendern mixer track“: 3 von 3 zu, nichts gerendert (dialoge_sonst_20261129_033851.json)


def _routes():
    from fl_mcp.routes import fenster
    return fenster


def _fl_pid() -> int:
    from fl_mcp.routes import menubar
    return menubar.fl_pid()


# --- Window Server (fenster._cg_*) ---

def _roh(w: dict) -> dict:
    return {"id": w["hwnd"], "pid": w["pid"], "titel": w["titel"], "app": w["klasse"], "rahmen": w["rahmen"],
            "auf_bildschirm": w["sichtbar"] and not w["minimiert"] and not w["verborgen"],
            "ebene": _routes().POPUP_EBENE if w["klasse"] in MENUE_KLASSEN | ANZEIGE_KLASSEN else 0, "alpha": 1.0}


def _menues_merken(liste: list[dict]) -> list[dict]:
    """Ein sichtbares FL-Menü (Klasse in MENUE_KLASSEN) ist ein Popup, auch in ungemessener Größe und auch, wenn es kein
    Popup-Schritt geöffnet hat: Die Klasse belegt es (gemessen 19.11.2026, Modulkopf), so wie am Mac der eigene Schritt
    (routes.fenster.popup_merken). Darum kommt es in die Merkung _POPUP_IDS; dann sieht es fenster.popups, und
    fl_fenster schließt es per WM_CLOSE (POPUP_WM_CLOSE, gemessen). E-Termin 4.12.2026, Befund 5: selectBrowserMenuItem
    öffnete über die Brücke ein Kontextmenü, das sonst niemand schließen konnte. Nie FLs schmale Anzeige (Höhe unter
    ANZEIGE_HOEHE_MAX) und nie ein gesperrtes Fenster (SPERR_IDS). Aus der Merkung fällt es wie am Mac (popups)."""
    rf = _routes()
    rf._POPUP_IDS.update(w["hwnd"] for w in liste
                         if w["klasse"] in MENUE_KLASSEN and w["sichtbar"] and not w["minimiert"]
                         and w["rahmen"][3] >= rf.ANZEIGE_HOEHE_MAX and w["hwnd"] not in rf.SPERR_IDS)
    return liste


def cg_alle() -> list[dict]:
    return [_roh(w) for w in _menues_merken(w32.fenster_liste())]


def cg_sichtbar(pid: int | None = None) -> list[dict]:
    return [_roh(w) for w in _menues_merken(w32.fenster_liste(nur_sichtbar=True)) if pid is None or w["pid"] == pid]


def cg_darueber(fid: int) -> list[dict]:
    """Sichtbare Fenster vor fid. Klickdurchlässige (w32.durchlaessig: WS_EX_TRANSPARENT und WS_EX_LAYERED) zählen
    nicht: Ein Klick geht durch sie hindurch an FL (E-Termin 4.12.2026, Befund 1: die Computer-Use-Ebene der
    Claude-App brach sonst jeden Klick ab). Ob FL den Klick wirklich bekommt, prüft danach _trifft_fl (WindowFromPoint)."""
    darueber = []
    for w in w32.fenster_liste(nur_sichtbar=True):
        if w["hwnd"] == fid:
            return darueber
        if w.get("durchlaessig"):
            continue
        darueber.append(_roh(w))
    return []           # fid gibt es nicht mehr: nichts darüber (der Aufrufer prüft das Fenster selbst)


# --- Fakten statt AX (fenster._ax_fenster, _ax_arten, _ax_rahmen) ---

def _fl_fenster() -> list[dict]:
    pid = _fl_pid()
    return [w for w in w32.fenster_liste(nur_sichtbar=True)
            if w["pid"] == pid and w["rahmen"][2] > 1 and w["rahmen"][3] > 1]


def _fakten(fl: list[dict]) -> list[dict]:
    """Je FL-Fenster: el (hwnd), klasse, titel, rahmen, modal, haupt, fokus (das aktive Fenster von FLs Faden)."""
    haupt = [w for w in fl if w["klasse"] == HAUPT_KLASSE]
    gesperrt = any(not w["aktiv"] for w in haupt)
    aktiv = {w32.aktives_fenster(w["tid"]) for w in haupt} - {0}
    return [{"el": w["hwnd"], "klasse": w["klasse"], "titel": w["titel"], "rahmen": w["rahmen"],
             "haupt": w["klasse"] == HAUPT_KLASSE,
             "modal": gesperrt and w["klasse"] != HAUPT_KLASSE and w["aktiv"] and w["klasse"] not in TIPP_KLASSEN,
             "fokus": w["hwnd"] in aktiv} for w in fl]


def ax_fenster() -> tuple[list[dict], str]:
    try:
        return _fakten(_fl_fenster()), ""
    except Exception as e:      # wie am Mac: Fakten fehlen, Grund als Text (der Aufrufer bleibt vorsichtig)
        return [], "Fenster nicht lesbar: %s" % e


def ax_arten() -> list[dict]:
    """Wie fenster._ax_arten: Rolle (AXHelpTag für Hinweis-Blasen, sonst AXWindow), Titel, Rahmen, modal, fokus."""
    return [{"rolle": "AXHelpTag" if f["klasse"] in TIPP_KLASSEN else "AXWindow", "titel": f["titel"],
             "rahmen": f["rahmen"], "modal": f["modal"], "fokus": f["fokus"]} for f in _fakten(_fl_fenster())]


def ax_zeigt(titel: set) -> bool:
    """Wie fenster._ax_zeigt: Steht eins dieser FL-Fenster in der Liste? Unter Windows sieht EnumWindows alle Fenster
    (auch auf anderen virtuellen Desktops); die Mac-„Blindheit“ (AX sieht nur den aktuellen Space) gibt es hier nicht."""
    pid = _fl_pid()
    return any(w["titel"] in titel for w in w32.fenster_liste() if w["pid"] == pid)


def ax_rahmen(el) -> tuple | None:
    return w32.rahmen(el) if el else None


# --- Vordergrund ---

def vorne_pid() -> int | None:
    h = w32.vorne_hwnd()
    return w32.pid_von(h) if h else None


def fl_vorne() -> bool:
    return vorne_pid() == _fl_pid()


def aktivieren(pid: int) -> bool:
    """Holt FLs oberstes bedienbares Fenster nach vorne (ein offener Dialog vor dem Hauptfenster, wie am Mac die App)."""
    kandidaten = [w for w in w32.fenster_liste(nur_sichtbar=True) if w["pid"] == pid and w["aktiv"]
                  and w["rahmen"][2] > 1 and w["rahmen"][3] > 1 and w["klasse"] not in MENUE_KLASSEN | TIPP_KLASSEN]
    return bool(kandidaten) and w32.nach_vorne(kandidaten[0]["hwnd"])


def klasse(hwnd: int) -> str | None:
    return next((w["klasse"] for w in w32.fenster_liste() if w["hwnd"] == hwnd), None)


def wm_schliessen(f) -> tuple | None:
    """Ersatz für routes.fenster._escape (Escape gibt es unter Windows nie): derselbe geprüfte modale Dialog wie direkt
    davor (_noch_der_dialog, Pixelvergleich, Fokus egal), Klasse in WM_CLOSE_GEMESSEN, dann WM_CLOSE an sein Fenster.
    Kein Zeiger, keine Taste, FL muss nicht vorne sein. Ausnahme Picker (Klasse in POPUP_TASTE): FLs eigene Taste über
    popup_schliessen_wm, nur mit FL vorne. (Weg, Fakten) oder None: nichts gesendet."""
    rf = _routes()
    if klasse(f.id) in POPUP_TASTE:     # der Picker ist unter Windows ein modales Fenster „PlugList“ (gemessen 21.11.)
        r = popup_schliessen_wm(f)
        return (r["weg"], {"fl_geholt": False, "vorige_app_zurueck": None, "vordergrund": None}) if r["geschlossen"] \
            else None
    if rf._noch_der_dialog(f, fokus=False) is None or klasse(f.id) not in WM_CLOSE_GEMESSEN:
        return None
    if not w32.fenster_schliessen(f.id):
        return None
    rf._warten(rf.NACH_KLICK)
    return "wm_close", {"fl_geholt": False, "vorige_app_zurueck": None, "vordergrund": None}


# Popups (FLs Menüfenster), an denen WM_CLOSE live gemessen ist (20.11.2026, data/windows/fenster/wm_close_messung.json:
# Optionen-Menü dreimal, zu nach 0,05 s, keine Auswahl, Häkchen gleich). Andere Popup-Klassen: ungemessen. Der Plugin-
# Picker (TPlugListForm) ist gemessen und NICHT sicher: nach WM_CLOSE blieb FLs Hauptfenster gesperrt (IsWindowEnabled 0).
POPUP_WM_CLOSE = frozenset({"TQuickPopupMenuWindow"})
# Popups, die FL über seine eigene Taste schließt (gemessen 21.11.2026, data/windows/fenster/picker_f8_messung.json):
# F8 an den offenen Picker, 4 von 4 zu nach 0,45 s, Hauptfenster danach frei, FL vorne, Kanäle und Verlauf gleich.
POPUP_TASTE = {"TPlugListForm": 0x77}
POPUP_FRIST = 1.0


def popup_schliessen_wm(f) -> dict:
    """Ersatz für routes.fenster._popup_schliessen (dort Escape an FLs pid): WM_CLOSE an genau dieses Popup, nur für eine
    gemessene Klasse (POPUP_WM_CLOSE), oder FLs eigene Taste für den Picker (POPUP_TASTE, nur mit FL vorne, über
    keys._posten); sonst nichts gesendet und „geschlossen“ False mit Grund. Beim Picker zählt „zu“ nur, wenn FLs
    Hauptfenster danach wieder frei ist. Antwort wie dort."""
    rf = _routes()
    versucht: list = []
    ergebnis = {"geschlossen": False, "weg": None, "versucht": versucht, "fl_geholt": False, "vorige_app_zurueck": None,
                "auch_zu": [], "noch_offen": []}
    vorher = {p.id: p for p in rf.popups()}
    vorher[f.id] = f
    k = klasse(f.id)
    if k is None:
        return {**ergebnis, "geschlossen": True, "weg": "schon zu, kein WM_CLOSE"}
    if k not in POPUP_WM_CLOSE and k not in POPUP_TASTE:
        versucht.append("kein WM_CLOSE: Fensterklasse %s ist unter Windows nicht gemessen" % k)
        return ergebnis
    rf._benutzer_ruhig()
    if k in POPUP_TASTE:
        from fl_mcp.routes import AussenFehler, keys
        from fl_mcp.windows import tasten
        pid = _fl_pid()
        if w32.pid_von(f.id) != pid:    # Prüfung Schritt B, K5: nur an FLs geprüfte pid; eben zu (pid 0) ist kein Admin-Fall
            versucht.append("F8 nicht gesendet: der Picker gehört nicht (mehr) zu FL")
            return ergebnis
        try:
            keys._posten(pid, tasten.WinTaste(POPUP_TASTE[k]), 0)
        except AussenFehler as e:
            versucht.append("F8 nicht gesendet: %s" % e)
            return ergebnis
        weg = "f8"
    elif not w32.fenster_schliessen(f.id):
        versucht.append("WM_CLOSE nicht angenommen")
        return ergebnis
    else:
        weg = "wm_close"
    versucht.append(weg)
    ende = time.monotonic() + POPUP_FRIST
    while True:
        sichtbar = {w["hwnd"] for w in w32.fenster_liste(nur_sichtbar=True)}
        if f.id not in sichtbar or time.monotonic() >= ende:
            break
        time.sleep(0.05)
    zu = f.id not in sichtbar
    if zu and k in POPUP_TASTE and not haupt_frei(pid):
        versucht.append("Picker zu, aber FLs Hauptfenster ist noch gesperrt")
        zu = False
    return {**ergebnis, "geschlossen": zu, "weg": weg if zu else None,
            "auch_zu": [p.name() for i, p in vorher.items() if i != f.id and i not in sichtbar],
            "noch_offen": [p.name() for i, p in vorher.items() if i != f.id and i in sichtbar]}


def haupt_frei(pid: int) -> bool:
    """FLs Hauptfenster (HAUPT_KLASSE) ist sichtbar und nimmt Eingaben an (nach einem modalen Picker wieder frei)."""
    return any(w.get("aktiv") for w in w32.fenster_liste(nur_sichtbar=True)
               if w.get("pid") == pid and w.get("klasse") == HAUPT_KLASSE)


def treffer_pid(x: float, y: float) -> int | None:
    h = w32.fenster_an(x, y)
    return w32.pid_von(h) if h else None


def im_freien_bereich(x: float, y: float) -> bool:
    b = w32.arbeitsbereich(x, y)
    return b is not None and b[0] + RAND_FREI <= x <= b[0] + b[2] - RAND_FREI and b[1] + RAND_FREI <= y <= b[1] + b[3] - RAND_FREI


def bildschirm_gesperrt() -> bool:
    """Gesperrt, wenn der Eingabe-Desktop nicht „Default“ ist oder sich nicht lesen lässt (fail closed)."""
    return w32.eingabe_desktop().casefold() != "default"


# --- Tasten und Maus gerade gedrückt ---

MOD_TASTEN = (0x10, 0x11, 0x12, 0x5B, 0x5C)          # Shift, Strg, Alt, Windows links/rechts
MAUS_TASTEN = (0x01, 0x02, 0x04)


def modifikator_unten() -> bool:
    return any(w32.taste_unten(vk) for vk in MOD_TASTEN)


def maustaste_unten() -> bool:
    return any(w32.taste_unten(vk) for vk in MAUS_TASTEN)


# --- Lauscher: Low-Level-Hooks; der Rückruf legt nur in eine Warteschlange ---

_EINGANG: "queue.SimpleQueue" = queue.SimpleQueue()
SITZUNG_SPIEL = 0.05    # s: GetTickCount zählt in Schritten von etwa 16 ms
_GESCHEITERT = float("-inf")
_LAEUFT = None          # None: noch nicht gestartet, False: Windows setzt die Hooks nicht, True: läuft


def lauscher_merken(arten: tuple, alter: float = 0.0) -> None:
    """Rückruf aus dem Hook-Faden: nur die Zeit und die Arten ablegen, nichts sonst (Windows entfernt langsame Hooks).
    alter: wie alt das Ereignis beim Rückruf schon war (w32.ereignis_alter); abgelegt wird die Zeit des Ereignisses,
    nicht die des Rückrufs (E-Termin 4.12.2026, Befund 2: ein spät gemeldetes Ereignis galt sonst als „gerade eben“)."""
    _EINGANG.put_nowait((arten, time.monotonic() - alter))


NEUER_VERSUCH = 60.0    # s: so lange nach einem gescheiterten Start, bis der Lauscher es noch einmal versucht


def lauscher_starten() -> bool:
    """Startet den Lauscher einmal. Scheitert der Start, gilt bis zum nächsten Versuch (NEUER_VERSUCH) jede Eingabe der
    Sitzung als fremd (lauscher_alter); danach wird es noch einmal versucht, nicht für immer aufgegeben (Hinweis 15)."""
    global _LAEUFT, _GESCHEITERT, _GENERATION, _GESTARTET
    if _LAEUFT is None or (_LAEUFT is False and time.monotonic() - _GESCHEITERT >= NEUER_VERSUCH):
        _LAEUFT = bool(w32.lauscher_starten(lauscher_merken))
        if _LAEUFT:
            _GENERATION += 1
            _GESTARTET = time.monotonic()
        else:
            _GESCHEITERT = time.monotonic()
    return _LAEUFT


# Zählweg des Rückgängig (W9, windows/verlauf.py): fremde Ereignisse, die FLs Verlauf ändern können (Taste unten,
# Maustaste unten, Mausrad; w32._tasten_arten/_maus_arten), genau gezählt, nie gerundet
_VERLAUF = 0
_GENERATION = 0         # zählt jeden geglückten Start des Lauscher-Hooks
_GESTARTET = float("-inf")  # time.monotonic des letzten geglückten Starts (ältere Eingaben belegen nichts)


# FLs eigene Tasten aus der Skript-API (W9, live 20.11.2026): ui.up/down/left/right drückt FL selbst als echte
# Pfeiltaste (der Hook meldet „taste“, GetLastInputInfo springt auf 0), obwohl nur Claude über die Brücke fragte. Die
# Brücke (windows/bruecke.py) meldet jedes solche Zeitfenster; ein Tastenereignis ohne Modifikator darin ist Claudes.
# s nach der Antwort. Gemessen 20.11. (14 Aufrufe ui.down/up/left/right): die Taste kam jedes Mal noch während des
# Aufrufs im Hook an (0,0 s nach dem Ende). So eng wie möglich, weil eine echte Taste des Nutzers in diesem Fenster
# nicht als fremd zählt (Hinweis der Hauptsitzung); 0,05 s = gut drei Ticks von GetTickCount.
FL_TASTEN_NACHLAUF = 0.05
_EIGENE_FL_TASTEN: list = []


def fl_tasten_eigen(von: float, bis: float) -> None:
    """Merkt das Zeitfenster [von, bis] eines eigenen API-Aufrufs, bei dem FL selbst eine Taste drückt."""
    _EIGENE_FL_TASTEN[:] = [z for z in _EIGENE_FL_TASTEN if z[1] > bis - 60.0] + [(von, bis)]


def _eigene_fl_taste(arten: tuple, t: float) -> bool:
    return "modifikator" not in arten and "taste" in arten and any(v <= t <= b for v, b in _EIGENE_FL_TASTEN)


def _leeren() -> None:
    """Holt die gemeldeten Ereignisse aus der Warteschlange: Zeit je Art (nur bekannte Arten) und Verlaufs-Zähler."""
    global _VERLAUF
    zeit = _routes()._LAUSCHER_ZEIT
    while True:
        try:
            arten, t = _EINGANG.get_nowait()
        except queue.Empty:
            return
        if _eigene_fl_taste(arten, t):
            continue
        for a in arten:
            if a in zeit:
                zeit[a] = max(zeit[a], t)
        if "verlauf" in arten:
            _VERLAUF += 1


def verlauf_stand() -> tuple[int, int] | None:
    """(Hook-Generation, Zahl fremder Verlaufs-Ereignisse) oder None, wenn das nichts belegt: Lauscher läuft nicht, oder
    die letzte Eingabe der Sitzung (GetLastInputInfo) ist jünger als alles, was der Hook gemeldet hat, und jünger als
    Claudes eigene Eingabe (Windows hat den Hook still entfernt)."""
    if not lauscher_starten():
        return None
    _leeren()
    from fl_mcp.routes import keys
    jetzt = time.monotonic()
    bekannt = max(*_routes()._LAUSCHER_ZEIT.values(), keys.EIGENE_TASTE, _routes().EIGENE_MAUS, _GESTARTET)
    if w32.letzte_eingabe_alter() + SITZUNG_SPIEL < jetzt - bekannt:
        return None
    return _GENERATION, _VERLAUF


def lauscher_alter(art: str) -> float:
    """Sekunden seit dem letzten fremden Ereignis dieser Art (maus, taste, modifikator). Läuft der Lauscher nicht, zählt
    jede Eingabe der Sitzung (GetLastInputInfo, auch eigene): vorsichtig statt blind."""
    if not lauscher_starten():
        return w32.letzte_eingabe_alter()
    zeit = _routes()._LAUSCHER_ZEIT
    _leeren()
    jetzt = time.monotonic()
    hook = jetzt - zeit[art]
    # Gegenprobe (Prüfung W4–W8, Blocker 3): Windows entfernt einen Hook still, wenn er zu langsam antwortet. Ist die
    # letzte Eingabe der Sitzung jünger als Claudes eigene letzte Maus- oder Tasten-Eingabe, war jemand anderes da,
    # auch wenn der Hook nichts gemeldet hat. Die Sitzung kennt die Art nicht: Sie zählt dann für jede Art.
    from fl_mcp.routes import keys
    sitzung = w32.letzte_eingabe_alter()
    eigen = jetzt - max(keys.EIGENE_TASTE, _routes().EIGENE_MAUS)
    return min(hook, sitzung) if sitzung + SITZUNG_SPIEL < eigen else hook


def tasten_ruhe() -> float:
    return lauscher_alter("taste")


def maus_ruhe() -> float:
    return lauscher_alter("maus")


def modifikator_ruhe() -> float:
    return lauscher_alter("modifikator")


# --- Dialog-Prüfung vor einer Taste (keys._kein_dialog / _dialog_lesen) ---

def _text(f: dict) -> str:
    return "„%s“ (%s)" % (f["titel"][:64], f["klasse"])


def dialog_lesen(hauptfenster: bool, projekt: str | None, erlaubte_popups: frozenset) -> None:
    """Die Regeln von keys._dialog_lesen mit Windows-Fakten: Bildschirm gesperrt, Menü offen (außer erlaubte Popups),
    ein modales FL-Fenster, ein Popup oder gesperrtes Fenster, kein Fenster im Fokus, Fokus nicht im Projektfenster."""
    from fl_mcp.routes import keys
    if bildschirm_gesperrt():
        raise keys.MacGesperrt()
    fakten = _fakten(_fl_fenster())
    if any(f["klasse"] in FL_MENUE_KLASSEN and f["el"] not in erlaubte_popups for f in fakten):
        raise keys.DialogOffen("ein Menü ist offen")
    for f in fakten:
        if f["modal"]:
            raise keys.DialogOffen("modales Fenster " + _text(f))
    keys._popup_pruefen(erlaubte_popups)
    fokus = next((f for f in fakten if f["fokus"]), None)
    if fokus is None:
        if hauptfenster:
            raise keys.KeinFensterImFokus()
        return
    if fokus["klasse"] in FL_MENUE_KLASSEN:
        raise keys.DialogOffen("im Fokus ein Menü")
    if fokus["klasse"] in ANZEIGE_KLASSEN:
        raise _anzeige_fehler()(fokus["titel"], "im Fokus FLs kurze Anzeige %s" % _text(fokus))
    if not hauptfenster:
        return
    if not fokus["haupt"]:
        raise keys.AnderesFenster(fokus["titel"], "im Fokus %s, nicht das Projektfenster" % _text(fokus))
    if projekt is None:
        raise keys.AussenFehler("FLs Projekttitel ist unbekannt; ohne ihn erkenne ich das Projektfenster nicht und "
                                "drücke keine Taste. (im Fokus %s)" % _text(fokus))
    if not keys.ist_projektfenster(fokus["titel"], projekt):
        raise keys.AnderesFenster(fokus["titel"], "im Fokus %s, Projekt „%s“" % (_text(fokus), projekt[:64]))


_ANZEIGE_FEHLER = []


def _anzeige_fehler():
    """Die Ausnahme „FLs kurze Anzeige hat den Fokus“ (eine keys.AnderesFenster), einmal gebaut: keys wird erst
    importiert, wenn der Windows-Teil läuft."""
    if not _ANZEIGE_FEHLER:
        from fl_mcp.routes import keys

        class AnzeigeImFokus(keys.AnderesFenster):
            """FLs kurze Anzeige hält gerade den Fokus; kein_dialog wartet bis ANZEIGE_FRIST, dann gilt AnderesFenster."""
        _ANZEIGE_FEHLER.append(AnzeigeImFokus)
    return _ANZEIGE_FEHLER[0]


def kein_dialog(hauptfenster: bool = True, projekt: str | None = None, erlaubte_popups: frozenset = frozenset()) -> None:
    """dialog_lesen; hält FLs kurze Anzeige den Fokus, wird bis fenster.ANZEIGE_FRIST neu gelesen (wie am Mac beim
    Einordnen neuer Fenster), dann bleibt die Ablehnung."""
    ende = time.monotonic() + _routes().ANZEIGE_FRIST
    while True:
        try:
            return dialog_lesen(hauptfenster, projekt, erlaubte_popups)
        except _anzeige_fehler():
            if time.monotonic() >= ende:
                raise
        time.sleep(_routes().ANZEIGE_TAKT)
