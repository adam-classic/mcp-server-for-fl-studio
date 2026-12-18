"""Windows-Teil des FL-Studio-MCP: die Weiche (Plan docs/superpowers/plans/2026-11-19-windows.md, Task W1.1).

Was: `einschalten()` tauscht in den gemeinsamen Kernmodulen jeden Mac-eigenen Namen (AX, Quartz, Prozessliste über
`ps`, `os.kill`, Mac-Pfade) gegen eine Windows-Fassung aus. Solange es keine gibt, gegen eine Sperre
(sperre.WindowsNochNichtGebaut, fail closed).

Warum so: Die Hauptregel (19.11.2026) ist die strikte Trennung. Mac und Windows leben im selben Repo, aber
Windows ändert keine gemeinsame Datei. Der Mac-Code bleibt die Schablone, getauscht wird nur die unterste Schicht.

Wann: Nur der Windows-Startbefehl (`python -m fl_mcp.windows.start`) und die Werkzeuge unter `windows/` rufen
`einschalten()` auf, nie der Import von fl_mcp. Windows-Tests tauschen nur über `_tauschen(TAUSCH, monkeypatch.setattr)`,
damit nichts in andere Tests (oder in die Mac-Suite, die tests/windows mitsammelt) hinüberreicht.

Schutz vor Umbenennungen: Fehlt ein Name aus TAUSCH im Mac-Modul (die Mac-Seite hat umbenannt), bricht `_tauschen`
laut ab, bevor irgendetwas gesetzt ist."""

import importlib
from typing import Callable

from fl_mcp.windows.sperre import sperre

SPERREN = None      # Wert in TAUSCH: an dieser Stelle steht eine Sperre (sperre.sperre)


class Fabrik:
    """Wert in TAUSCH, der erst beim Tauschen entsteht (z. B. Pfade aus %APPDATA%, das es beim Import auf dem Mac
    nicht gibt). bauen(modul, name) -> Ersatz."""

    def __init__(self, bauen):
        self.bauen = bauen


NOTEN_GESPERRT = "FL-Benutzerordner nicht gesetzt (das macht der Windows-Startbefehl fl_mcp.windows.start)"


def _nie_gesperrt() -> bool:
    """bridge.midi_gesperrt liest auf dem Mac das macOS-Systemprotokoll (/usr/bin/log). Unter Windows gibt es das nicht:
    „nicht gesperrt“, bis eine Sperre von loopMIDI gemessen ist (Plan W2.3)."""
    return False


def _undo_titel_nicht_lesbar(_b=None):
    """undo._undo_titel/_schritt_titel lesen auf dem Mac FLs Menü über AX. „Nicht lesbar“ heißt dort None, damit bleibt
    Rückgängig sicher (Prüfung 1. Runde). Der echte Leser kommt mit dem Menüweg (Plan W6.1)."""
    return None


def _aus(modul: str, name: str) -> Fabrik:
    """Ersatz aus einem Windows-Modul, erst beim Tauschen importiert."""
    return Fabrik(lambda _m, _n: getattr(importlib.import_module("fl_mcp.windows." + modul), name))


def _menubar() -> dict:
    namen = ("_ax_vertraut", "_ax_element", "_ax_lesen", "_ax_aktion", "_eltern_pfade",   # aus tests/unit/conftest.py
             "_prozess_name")                                                            # Mac-Prozessname (.app)
    tausch = dict.fromkeys(namen, SPERREN)
    tausch.update({                                     # FL finden (W2.1): die Mac-Logik darüber bleibt
        "_ws_pids": _aus("prozess", "keine_ws_pids"), "_ps_liste": _aus("prozess", "ps_liste"),
        "_programm_pfad": _aus("prozess", "programm_pfad"), "_lebt": _aus("prozess", "lebt"),
        "_info_plist": _aus("prozess", "kein_info_plist"), "_ist_fl_programm": _aus("prozess", "ist_fl_programm")})
    tausch.update({"press_menu": _aus("menue", "press_menu"), "haekchen": _aus("menue", "haekchen_lesen"),   # W6.1
                   "menue_offen": _aus("menue", "menue_offen"), "read_tree": _aus("menue", "read_tree"),
                   "list_menu": _aus("menue", "list_menu"), "vorab": _aus("menue", "vorab"),
                   "fl_element": _aus("menue", "fl_element")})       # W9: menue_offen(fl_element()) ohne AX
    return tausch


def _keys() -> dict:
    # _klaviatur_an fehlt mit Absicht: am Mac nur menubar.haekchen(KLAVIATUR), und haekchen ist getauscht (Menü kurz auf,
    # Texterkennung, zu); gefragt wird nur, wenn FL eine Taste als Note nahm oder schluckte (W9, 21.11.)
    namen = ("_fl_ist_vorne", "_aktivieren", "_posten", "_layout_tabelle", "_gesperrt",
             "_carbon", "parse_combo", "_kein_dialog", "_dialog_lesen")
    tausch = dict.fromkeys(namen, SPERREN)
    tausch.update({"_fl_ist_vorne": _aus("fenster", "fl_vorne"), "_aktivieren": _aus("fenster", "aktivieren"),   # W4.1
                   "_gesperrt": _aus("fenster", "bildschirm_gesperrt"), "_kein_dialog": _aus("fenster", "kein_dialog"),
                   "_dialog_lesen": _aus("fenster", "dialog_lesen"),
                   # Tasten (W5.1): (WinTaste, 0) statt (Mac-Keycode, Flags); SendInput nur mit FL vorne
                   "parse_combo": _aus("tasten", "parse_combo"), "_posten": _aus("tasten", "posten"),
                   "GESPERRT": _aus("tasten", "GESPERRT")})
    return tausch


def _fenster() -> dict:
    namen = ("_cg_alle", "_cg_sichtbar", "_cg_darueber", "_aufnahme", "_aufnahmen_versetzt", "_ax_rahmen", "_ax_aktionen", "_maus_ruhe",
             "_tasten_ruhe", "_maustaste_unten", "_modifikator_unten", "_im_freien_bereich", "_maus_ort", "_maus_setzen",
             "_maus_bewegen", "_klick", "_vorne_pid", "_aktivieren", "_fl_vorne", "_taste", "_treffer_pid",
             "_tasten_ruhe_sitzung", "_modifikator_ruhe", "_ziehen", "_lauscher_starten", "_lauscher_alter",
             "_png", "_png_aus", "_referenz", "_lauscher_merken")
    tausch = dict.fromkeys(namen, SPERREN)
    # Fenster-Grundteil (W4.1): Fensterliste, Fakten statt AX, Vordergrund, Ruhe, Lauscher
    tausch.update({mac: _aus("fenster", win) for mac, win in (
        ("_cg_alle", "cg_alle"), ("_cg_sichtbar", "cg_sichtbar"), ("_cg_darueber", "cg_darueber"),
        ("_ax_fenster", "ax_fenster"), ("_ax_arten", "ax_arten"), ("_ax_rahmen", "ax_rahmen"), ("_ax_zeigt", "ax_zeigt"),
        ("_treffer_pid", "treffer_pid"), ("_vorne_pid", "vorne_pid"), ("_aktivieren", "aktivieren"),
        ("_fl_vorne", "fl_vorne"), ("_im_freien_bereich", "im_freien_bereich"),
        ("_lauscher_starten", "lauscher_starten"), ("_lauscher_alter", "lauscher_alter"),
        ("_lauscher_merken", "lauscher_merken"), ("_tasten_ruhe", "tasten_ruhe"),
        ("_tasten_ruhe_sitzung", "tasten_ruhe"), ("_maus_ruhe", "maus_ruhe"), ("_modifikator_ruhe", "modifikator_ruhe"),
        ("_modifikator_unten", "modifikator_unten"), ("_maustaste_unten", "maustaste_unten"))})
    tausch.update({"_taste": _aus("tasten", "taste_an_fl"), "ESCAPE": _aus("tasten", "ESCAPE")})     # W5.1
    tausch["_escape"] = _aus("fenster", "wm_schliessen")      # W9: Dialoge zu per WM_CLOSE (gemessen), nie Escape
    tausch["_popup_schliessen"] = _aus("fenster", "popup_schliessen_wm")      # W9: Menü-Popups ebenso (gemessen)
    tausch.update({mac: _aus("bild", win) for mac, win in (                                           # W7.1
        ("_aufnahme", "aufnahme"), ("_aufnahmen_versetzt", "aufnahmen_versetzt"), ("_png", "png"), ("_png_aus", "png_aus"), ("_referenz", "referenz"),
        ("_ax_aktionen", "ax_aktionen"), ("_maus_ort", "maus_ort"), ("_maus_setzen", "maus_setzen"),
        ("_maus_bewegen", "maus_bewegen"), ("_klick", "klick"), ("_ziehen", "ziehen"))})
    # Dialog-Bilder (W1.3): eigener Ordner; TABELLE leert beim Tausch den Zwischenspeicher von tabelle()
    tausch.update({"ORDNER": Fabrik(lambda m, n: _katalog().FENSTER),
                   "TABELLE": Fabrik(lambda m, n: _katalog().tabelle_neu(m, n)),
                   # englisches FL (16.12.2026, Falle 5 des Auftrags): die unter Windows gemessenen Dialoge, nie die Mac-Maße
                   "TABELLE_EN": Fabrik(lambda m, n: _katalog().FENSTER / "en" / "dialoge.json")})
    return tausch


def _katalog_modul(name: str):
    return importlib.import_module("fl_mcp.windows." + name)


def _katalog():
    from fl_mcp.windows import katalog
    return katalog


def _huelle(art: str) -> Fabrik:
    """Hülle um die Mac-Funktion gleichen Namens (katalog.<art>_huelle), gebaut aus der Fassung, die gerade gilt."""
    return Fabrik(lambda m, n: getattr(_katalog(), art + "_huelle")(getattr(importlib.import_module(m), n)))


def _clicks() -> dict:
    tausch = {"_png": _aus("bild", "karten_png"), "_ax_fokus_titel": _aus("bild", "fokus_titel"),     # W7.1
              "_ax_fokus_rahmen": _aus("bild", "fokus_rahmen")}
    # Klick-Karten (W1.3): eigener Ordner; die Standardwerte ordner=KARTEN sind beim Laden gebunden, darum Hüllen
    tausch["DIALOG_TASTEN"] = _aus("tasten", "DIALOG_TASTEN")                                           # W5.1
    tausch.update({"KARTEN": Fabrik(lambda m, n: _katalog().KARTEN), "karten_pfad": _huelle("karten_pfad"),
                   "pruefe_karte": _huelle("pruefe_karte"), "load_map": _huelle("load_map")})
    # Slot-Pfeil des Mixers (mixer.slot_*, Schritt C 3.12.2026): wie am Mac am Kopf „Mixer -“ der rechten Leiste gemessen
    # (Windows-Karte: Ersatz-Anker mixer.kopf_slots.png, 40 × 22). Unter Windows liegt der Pfeil 12,5 rechts vom Kopfbild,
    # die Mitte von Slot 1 57 + 13,5 darunter, die Slots 27 Pixel auseinander (Mac 12 / 52,8 / 20,44 Punkte).
    tausch["MIXER_SLOT"] = {"dx": 12.5, "dy": 57.0, "zeile_px": 27.0, "anzahl": 10, "kopf_teil": (0, 0, 40, 22)}
    return tausch


TAUSCH: dict[str, dict[str, object]] = {
    "fl_mcp.routes.menubar": _menubar(),
    "fl_mcp.routes.keys": _keys(),
    "fl_mcp.routes.fenster": _fenster(),
    "fl_mcp.routes.clicks": _clicks(),
    "fl_mcp.catalog": {"load_catalog": _aus("katalog", "load_catalog"),       # Windows-Ebene (W1.3)
                       "unbekannt_grund": _aus("katalog", "unbekannt_grund")},
    # Noten: gesperrt, bis pfade.setzen() den echten FL-Ordner kennt (der braucht Win32). notes.route selbst bleibt,
    # executor.AUSSEN hält es als Kopie; die Sperre sitzt in den zwei Funktionen, die per Modulname gesucht werden.
    "fl_mcp.routes.notes": {
        "schreibe_datei": Fabrik(lambda m, n: sperre(m, n, NOTEN_GESPERRT)),
        "_entschaerfen": Fabrik(lambda m, n: sperre(m, n, NOTEN_GESPERRT)),
        "NOTENDATEI": Fabrik(lambda m, n: _pfade().platzhalter_notendatei()),
        "ANTWORT": Fabrik(lambda m, n: _pfade().platzhalter_notendatei().with_name("claude_notes_antwort.json")),
        "RETURN": _aus("tasten", "RETURN"),                                                             # W5.1
    },
    # Suchergebnis zeigt das Kürzel auch so, wie es unter Windows heißt (W5.1)
    "fl_mcp.server": {"_kurz": Fabrik(lambda m, n: importlib.import_module("fl_mcp.windows.tasten").kurz_mit_windows(
        getattr(importlib.import_module(m), n))),
                      # Plugin-Texte, die FL unter Windows doppelt kodiert liefert (W9, windows/bruecke.py)
                      "FLBridge": _aus("bruecke", "Bruecke")},
    "fl_mcp.names": {"PLUGIN_CACHE": Fabrik(lambda m, n: _pfade().appdata() / "plugins.json"),
                     "FL_PROGRAMM": Fabrik(lambda m, n: _pfade().fl_installordner())},
    "fl_mcp.knowledge": {"DEFAULT_DB": Fabrik(lambda m, n: _pfade().appdata() / "manual.db")},
    # Gemeinsamer Datenordner der Mac-Seite (phase-7, E22): kennt %APPDATA% schon selbst; hier nur, damit dieselbe
    # Stelle wie appdata() gilt und eine Umbenennung auf der Mac-Seite die Weiche laut stoppt.
    # fl_app (Auto-Update A4, Mac liest Info.plist): unter Windows der FL-Ordner wie names.FL_PROGRAMM (W2.2)
    "fl_mcp.pfade": {"DATEN": Fabrik(lambda m, n: _pfade().appdata()), "fl_app": _aus("pfade", "fl_app")},
    # FLBridge: dieselbe Klasse für alle, die sie zur Laufzeit aus fl_mcp.bridge holen (tests/conftest.py,
    # Abnahme-Läufer); bruecke.Bruecke erbt von der Mac-Fassung, die es beim ersten Import gebunden hat
    "fl_mcp.bridge": {"midi_gesperrt": _nie_gesperrt, "FLBridge": _aus("bruecke", "Bruecke")},
    "fl_mcp.executor": {"midi_gesperrt": _nie_gesperrt,          # Kopie aus `from fl_mcp.bridge import …`
                        # VORAB hält menubar.vorab als Wert fest: die Kopie mit dem Windows-Menüweg (W6.1)
                        "VORAB": Fabrik(lambda m, n: {**getattr(importlib.import_module(m), n),
                                                      "menubar": _katalog_modul("menue").vorab})},
    # Zelle der Playlist (playlist.pattern_setzen, Schritt C 3.12.2026): Die Mac-Spalten der Spurköpfe (164 bis 254) sind
    # unter Windows 90 breit um einen nur 10 Pixel breiten Knopf; im Mittel liegt er unter HELL_UEBER, live 0 Knöpfe.
    # Gemessen in „Claude Test“, 1920 × 1080 bei 100 %: Knopf bei 240 bis 251 ab dem Ursprung der Karte, Spurhöhe 48,
    # dunkle Gitterkante bei 67 (Mac 68), Knopfmitte 10 über dem Spurende (Mac 9). Damit Anfang 147 = Kante + 1.
    "fl_mcp.routes.playlist_raster": {"KOPF_X": (240, 251), "GITTER_OBEN": 67, "KNOPF_AB_ENDE": 10},
    # Zählweg (W9, Haken der Mac-Seite fix-26-1-7): künstlicher Titel aus Verlaufs-Signatur und Eingabe-Lauscher, der
    # echte Name an Claudes Marker nur über das sichtbare Bearbeiten-Menü (nach dem Ja des Nutzers). Plugin-Rückgängig
    # (_schritt_titel) bleibt „nicht lesbar“, bis es mit dem Nutzer gemessen ist.
    # FLs Sprache (englisches FL, 16.12.2026): Erkennung über die Titelleiste statt AX; die Sprachpaare mit den unter
    # Windows gemessenen Geschwistern der Menüs und eigenen Kartenbildern (Falle 4 des Auftrags: nie die des Mac).
    "fl_mcp.sprache": {"aktiv": _aus("sprache", "aktiv"), "englisch_paare": _aus("sprache", "englisch_paare")},
    "fl_mcp.undo": {"_undo_titel": _aus("verlauf", "titel"), "_eintrag_name": _aus("verlauf", "eintrag_name"),
                    "_name_an_marke": _aus("menue", "undo_titel"), "_menue_frei": _aus("menue", "menue_frei"),
                    "_schritt_titel": _undo_titel_nicht_lesbar},
}

_AN = False
_MAC: dict[tuple[str, str], object] = {}     # (modul, name) -> die Mac-Fassung vor dem ersten Tausch


def _pfade():
    from fl_mcp.windows import pfade
    return pfade


def _ersatz(m: str, n: str, w):
    if w is SPERREN:
        return sperre(m, n)
    return w.bauen(m, n) if isinstance(w, Fabrik) else w


def _tauschen(tabelle: dict, setzen: Callable[[object, str, object], None]) -> None:
    """Prüft erst jeden Namen (fehlt einer: RuntimeError, nichts gesetzt), baut dann alle Ersatzwerte, setzt zuletzt."""
    module = {m: importlib.import_module(m) for m in tabelle}
    fehlt = ["%s.%s" % (m, n) for m, namen in tabelle.items() for n in namen if not hasattr(module[m], n)]
    if fehlt:
        raise RuntimeError("Windows-Weiche: Diese Mac-Namen gibt es nicht mehr (umbenannt?): %s" % ", ".join(fehlt))
    neu = [(m, n, _ersatz(m, n, w)) for m, namen in tabelle.items() for n, w in namen.items()]
    for m, n, w in neu:
        _MAC.setdefault((m, n), getattr(module[m], n))
        setzen(module[m], n, w)


def mac_fassung(modul: str, name: str):
    """Die Mac-Fassung eines getauschten Namens (für Teile, die unter Windows unverändert laufen, sobald ihre
    Voraussetzung steht, z. B. notes.schreibe_datei nach pfade.setzen)."""
    return _MAC[(modul, name)]


def einschalten() -> None:
    """Schaltet den Windows-Teil im laufenden Prozess ein (einmal; ein zweiter Aufruf tut nichts)."""
    global _AN
    if _AN:
        return
    _tauschen(TAUSCH, setattr)
    _AN = True


def ist_an() -> bool:
    return _AN
