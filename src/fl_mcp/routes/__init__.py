"""Routen: bauen aus einer Aktion ein Batch-Aufrufobjekt (api, rec) oder laufen selbst auf dem Mac (menubar)."""

import math
import unicodedata


class AussenFehler(Exception):
    """Ein Schritt ausserhalb des FL-Batches (Menueleiste, spaeter Tasten) scheiterte. Die Meldung ist deutsch
    und geht so an Claude; der Ausfuehrer haengt nur noch an, wie viele Schritte liefen."""


class AussenBeschaeftigt(AussenFehler):
    """FL antwortet nicht, lebt aber: sein Hauptthread haengt (Dialog, offenes Menue). Der Ausfuehrer setzt die
    MIDI-Verbindung dann NICHT zurueck und sagt, dass der Satz gelaufen sein kann. vor_dem_druck: die Pruefung VOR
    der Taste bzw. dem Druck scheiterte (Dialog offen, AX antwortet nicht), in diesem Schritt ging nichts an FL; der
    Ausfuehrer bucht dann, was schon lief, und nennt die Zahl (Finale Fix-Welle M2)."""

    def __init__(self, text: str, vor_dem_druck: bool = False):
        super().__init__(text)
        self.vor_dem_druck = vor_dem_druck


class AussenGelaufen(AussenFehler):
    """Der Schritt lief in FL (zaehlt als ausgefuehrt, steht im Verlauf), aber seine Pruefung danach scheiterte,
    z. B. ein eingefuegtes Plugin mit anderem Namen. Der Satz stoppt; fl_rueckgaengig nimmt den Schritt mit zurueck.
    ergebnis: was der Schritt in FL vorfand (z. B. {"kanal", "name"}); der Ausfuehrer gibt es mit der Meldung zurueck."""

    def __init__(self, text: str, ergebnis=None):
        super().__init__(text)
        self.ergebnis = ergebnis


class AussenUnfertig(AussenFehler):
    """Der Schritt ist ausgeloest, aber bis zur Frist nicht fertig (z. B. ein Plugin laedt noch); er kann noch in FL
    erscheinen. Der Ausfuehrer bucht den Eintrag mit unsicherem Ende (Rueckgaengig fragt dann erst) und nennt keine
    Schrittzahl: ob der Schritt lief, weiss niemand."""


def pruefe(action, params: dict) -> dict:
    """Prueft die Parameter eines Schritts gegen action.params und gibt die angegebenen zurueck.
    Fehlende Pflichtparameter und unbekannte Namen sind ein ValueError (wird als Meldung an Claude gereicht)."""
    bekannt = {p["name"] for p in action.params}
    unbekannt = [n for n in params if n not in bekannt]
    if unbekannt:
        raise ValueError("Unbekannte Parameter für %s: %s (erlaubt: %s)"
                         % (action.id, ", ".join(unbekannt), ", ".join(p["name"] for p in action.params) or "keine"))
    fehlt = [p["name"] for p in action.params if not p.get("optional") and p["name"] not in params]
    if fehlt:
        raise ValueError("Parameter fehlt für %s: %s" % (action.id, ", ".join(fehlt)))
    # Ein fester Parameter (fest: true, Task 16: paramIndex eines Plugin-Reglers) gilt nur mit seinem default, auch im
    # Typ; hier und nicht erst beim Bauen, damit ein falscher Wert vor der Zerstörungs-Sperre auffällt.
    for p in action.params:
        if not p.get("fest"):
            continue
        if "default" not in p:
            raise ValueError("Eintrag %s ist kaputt: der feste Parameter '%s' hat keinen default." % (action.id, p["name"]))
        if p["name"] in params and (type(params[p["name"]]) is not type(p["default"]) or params[p["name"]] != p["default"]):
            raise ValueError("Parameter '%s' ist bei diesem Eintrag fest (%r); %s stellt nur diesen. Lass ihn weg oder "
                             "nimm den Eintrag, der zu %r gehört." % (p["name"], p["default"], action.id, params[p["name"]]))
    # true/false ist in Python eine Zahl (isinstance(True, int)) und ginge als Index sonst als Spur/Kanal 1 bzw. 0 durch;
    # hier, damit es vor der Zerstörungs-Sperre auffällt und keine Route es baut (Phase 8, D-5, Regel 3). Nur Indizes:
    # FLs Handbuch führt Schalter als int (mixer.setCurrentTempo asInt), dort ist false gemeint.
    # Danach (Task 23, Regel 3): jeder gegebene Wert passt zu seinem Typ, nie geraten.
    for p in action.params:
        if p["name"] not in params:
            continue
        wert = params[p["name"]]
        if p.get("index_von") and isinstance(wert, bool):
            raise ValueError("Falscher Typ: '%s' bei %s ist %s; ein Index ist eine ganze Zahl, true/false gilt nicht "
                             "als 1 oder 0." % (p["name"], action.id, "true" if wert else "false"))
        soll = _typ_fehler(p.get("typ"), wert)
        if soll:
            raise ValueError("Falscher Wert: '%s' bei %s ist %s; erwartet ist %s. Nichts gesendet."
                             % (p["name"], action.id, repr(wert)[:40], soll))
        if p["name"] in PFAD_PARAMETER and _pfad(wert):
            raise ValueError("'%s' bei %s nennt einen Pfad (%s); Dateien außerhalb erlaubter Ordner fasse ich nicht an, "
                             "nur ein Dateiname ohne Ordner geht. Nichts gesendet."
                             % (p["name"], action.id, repr(wert)[:40]))
    return dict(params)


# Zahlen, die FL annimmt: ganze Zahlen in 32 Bit (mit Vorzeichen oder ohne, wie FLs Farben); größere, NaN und unendlich
# sind nie gemeint (Task 23, Regel 3)
ZAHL_VON, ZAHL_BIS = -(2 ** 31), 2 ** 32


def _typ_fehler(typ, wert) -> str | None:
    """Was ein Wert dieses Katalog-Typs sein muss, wenn er es nicht ist; sonst None. true/false bleibt bei int erlaubt
    (FLs Handbuch führt Schalter als int, Phase 8 D-5; Indizes prüft pruefe davor) und bei bool auch eine ganze Zahl (die
    Leser der Gegenschritte liefern 1 und 0). Namen, Noten und „any“ prüfen ihre eigenen Wege."""
    ist_bool = isinstance(wert, bool)
    if typ in ("float", "float | int"):
        ok, soll = isinstance(wert, (int, float)) and not ist_bool, "eine Zahl (nicht true/false)"
    elif typ in ("int", "Optional[int]"):
        ok, soll = isinstance(wert, int) or (wert is None and typ == "Optional[int]"), "eine ganze Zahl"
    elif typ == "bool":
        ok, soll = isinstance(wert, int), "true oder false"
    elif typ == "str":
        ok, soll = isinstance(wert, str), "ein Text"
    else:
        return None
    if not ok:
        return soll
    if isinstance(wert, float) and not (math.isfinite(wert) and ZAHL_VON <= wert < ZAHL_BIS):
        return "eine endliche Zahl in FLs Bereich (nicht NaN, unendlich oder riesig)"
    if isinstance(wert, int) and not ist_bool and not ZAHL_VON <= wert < ZAHL_BIS:
        return "eine Zahl in FLs Bereich (32 Bit)"
    return None


# Parameter, die FL als Datei liest (ui.launchAudioEditor: filename, preset). Ein Ordner darin, ~, „..“, ein Laufwerk,
# eine Freigabe oder eine Adresse ginge über erlaubte Ordner hinaus: nur ein Dateiname geht (Task 23, Regel 2; B-8)
PFAD_PARAMETER = frozenset({"filename", "preset"})
_PFAD_ZEICHEN = frozenset("/\\:~∕⁄⧸")      # dazu Divisions-, Bruch- und großer Schrägstrich


def _pfad(wert) -> bool:
    """Nennt der Text einen Pfad statt eines bloßen Dateinamens (auch in Vollbreite oder ähnlichen Zeichen, NFKC)?"""
    text = unicodedata.normalize("NFKC", wert) if isinstance(wert, str) else ""
    return bool(set(text) & _PFAD_ZEICHEN) or ".." in text
