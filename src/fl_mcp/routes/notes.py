"""Noten-Route (Phase 4, Task 12): Noten in die Piano Roll schreiben, über die Datei claude_notes.json und das
Piano-Roll-Skript „Claude Notes“ (fl/pianoroll/Claude Notes.pyscript, läuft in FL). FLs Script-API hat keinen Weg, Noten
zu schreiben oder zu lesen; ein Piano-Roll-Skript kann es, FL startet es aber nur aus dem Menü der Piano Roll oder über
„letztes Skript“ (Cmd+Opt+Y).

Leitsätze (Review Focus von Task 12); im Zweifel wird abgelehnt:
- „Ersetzen“ löscht keine fremden Noten ohne das Ja des Nutzers. Drei Riegel: die Rückfrage im Ausführer (sperre, auch über
  fl_ausfuehren), das Ja gilt nur für das gefragte Pattern (pattern), und das Skript selbst leert nur mit
  ersetzen_bestaetigt in der Datei.
- Nichts geht über die Brücke, solange ein Popup oder der Skript-Dialog offen sein kann (Sperrpunkt in write_notes).
- Dieses Modul schreibt nur drei Pfade im Skript-Ordner: claude_notes.json.neu, daraus per replace claude_notes.json,
  und es löscht claude_notes_antwort.json (die schreibt nur das Skript). Der Ordner wird nie angelegt.
"""

import contextlib
import json
import math
import os

import secrets
import time
from pathlib import Path

from fl_mcp.bridge import FLCallError, FLNotReachable
from fl_mcp.routes import AussenBeschaeftigt, AussenFehler, AussenGelaufen, api, clicks, fenster, keys, menubar, rec

NOTENDATEI = Path.home() / "Documents/Image-Line/FL Studio/Settings/Piano roll scripts/claude_notes.json"
ANTWORT = NOTENDATEI.with_name("claude_notes_antwort.json")
MODI = ("ersetzen", "hinzufuegen")
ERLEDIGT = "erledigt"              # Modus der entschärften Datei: Das Skript tut bei jedem anderen als MODI nichts
MAX_NOTEN = 4096
MAX_STEP = 16 * 999                # Sechzehntel: FLs Patterns reichen bis Takt 999
FELDER = ("key", "step", "len", "vel", "pan")
SKRIPT_NAME = "Claude Notes"       # Name des Skripts in FLs Liste (Datei „Claude Notes.pyscript“)
STARTER = "pianoroll.script_starten"   # Katalog-Eintrag des Klick-Wegs (Menü der Piano Roll › Tools › Skripte › Name)
KUERZEL = "cmd+opt+y"              # FL: „letztes Skript noch einmal“
RETURN = 0x24                      # Keycode Return, nur per CGEventPostToPid an FLs pid (fenster._taste)
DIALOG_TITEL = "Claude Notes"      # nach Messung N2 der gemessene Fenstertitel
DIALOG_FRIST = 1.0                 # s nach dem Auslösen, in denen der Skript-Dialog erscheinen muss
# s, die _bestaetigen einen eben erschienenen Dialog erneut ansieht, bis er als bekannt geprüft ist (live 16.11., Step 12:
# das erste Bild nach dem Kürzel war 496 statt 494 breit, FL legt den Dialog noch einmal an). Bestätigt wird nur geprüft.
BILD_FRIST = 0.5
# s: FLs AXFocusedWindow zeigt einen eben erschienenen Dialog erst etwas später (Live T13, Kürzel-Weg 3 von 3: die eine
# Lesung sah „nicht im Fokus“, danach meldete AX ihn fokussiert); so lange wartet die Bestätigung darauf
FOKUS_FRIST = 0.5
# Schalter, die erst eine Messung in Teil B umlegt; bis dahin gilt je die vorsichtige Seite.
# Messung N2 (16.11.): Cmd+Opt+Y kam mit dem deutschen Layout nach einem Lauf über den Klick-Weg 2 von 2 als „letztes
# Skript“ an (Dialog „Claude Notes“ nach 0,14 und 0,17 s). Der Kürzel-Weg gilt weiter nur nach _kuerzel_erlaubt.
KUERZEL_GEMESSEN = True
# Messung N1 (16.11.): Das Skript schreibt seine Antwortdatei (4 von 4 Läufen, id und Zahlen stimmten); sie ist die Prüfung
ANTWORTDATEI = True
# Messung N4 (16.11.): patterns.isPatternDefault folgt den Noten (1 → 0 nach dem Schreiben, 0 → 1 nach dem Rückgängig;
# Läufe ohne Noten ließen es bei 1). „ersetzen“ fragt darum nicht, wenn das aktuelle Pattern leer ist.
LEER_BELEGT = True
# Messung N3 (16.11.): Jeder Lauf des Skripts legt genau einen Verlaufs-Eintrag mit diesem Titel an, auch ein apply,
# das nichts ändert (entschärfte Datei, unbestätigtes Ersetzen mit Noten im Pattern) und auch ein Abbruch mit Escape.
# Ohne Antwortdatei belegt bei „ersetzen“ darum nur eine geänderte Pattern-Länge den Lauf, nicht der Verlauf.
VERLAUF_TITEL = "Piano Roll Skript"
VERLAUF_BELEGT_ERSETZEN = False
# Messung N6 (16.11.): Der Titel der Piano Roll (ui.getFocusedFormCaption) heißt nur „Piano Roll“ und nennt den Kanal
# nicht. Eine offene Piano Roll folgt channels.selectOneChannel nicht (6 von 6 blieb sie beim vorigen Kanal), eine vorher
# versteckte zeigt danach den gewählten (6 von 6, Bild der Titelzeile). Darum: verstecken, PR_VERSTECKT_PAUSE warten
# (so gemessen), wählen, zeigen.
PR_VERSTECKT_PAUSE = 0.4

_GELAUFEN_PID: int | None = None       # FLs pid, in der „Claude Notes“ zuletzt belegt lief (dann ist es dort das letzte Skript)
_LETZTE_SIGNATUR: tuple | None = None  # FLs Verlaufs-Signatur am Ende dieses Laufs
_SPERRPUNKT = False                    # ab hier kann ein Popup oder der Skript-Dialog offen sein: kein Brücken-Aufruf
_AUSGELOEST = False                    # der Sperrpunkt war erreicht: das Skript kann gelaufen sein (Phase 8, C-6)

# Messung N2 (16.11.): AX meldet den Skript-Dialog modal (6 von 6), die Wache sperrt ihn also schon darüber. Sein Titel
# bleibt trotzdem in SPERR_TITEL (zweiter Riegel; zu viel sperren ist erlaubt, durchlassen nie). Ob er dort bleiben
# soll, entscheidet der Koordinator (Bericht Block N).
fenster.SPERR_TITEL.add(DIALOG_TITEL)

SPERR_TEXT = ("Ersetzen löscht alle Noten von Kanal %d %s im Pattern %d %s. Ob dort welche liegen, kann ich vorher nicht "
              "sicher lesen. Frag den Nutzer zuerst; nur nach seinem ausdrücklichen Ja erneut mit bestaetigt=true, "
              "pattern=%d und kanal_name (genau der Kanalname oben, ohne den Zusatz in Klammern) aufrufen.")
ANDERES_SKRIPT = ("Nach dem Auslösen erschien kein Dialog, aber FLs Verlauf hat einen neuen Eintrag: Statt des Dialogs von "
                  "„Claude Notes“ lief vermutlich ein anderes Skript ohne Dialog (oder „Claude Notes“ selbst ohne Dialog). "
                  "Es kann Noten in Kanal %d %s, Pattern %d verändert haben. In FL nachsehen; ob fl_rueckgaengig das "
                  "zurücknimmt, ist ungemessen.")
ENTSCHAERFEN_FEHLT = ("Achtung: Die Notendatei ließ sich danach nicht entschärfen (%s). Sie trägt noch diesen Auftrag; "
                      "startet jemand „Claude Notes“ in FL von Hand, führt das Skript ihn noch einmal aus. fl_noten erneut "
                      "aufrufen oder die Datei claude_notes.json in FLs Skript-Ordner löschen.")


class NotenFehler(AussenFehler):
    """Die Noten-Route lehnt ab oder scheitert, bevor Noten in FL ankamen; deutsche Meldung, geht so an Claude."""


class DialogBleibtOffen(clicks.PopupBleibtOffen):
    """Nach dem Auslösen steht in FL ein Dialog oder Popup offen, das die Route nicht bestätigt und nicht geschlossen
    hat (ein fremder Skript-Dialog, „Claude Notes“ nicht als bekannt geprüft oder nicht im Fokus). Familie
    AussenBeschaeftigt, nach dem Druck (wie clicks.PopupBleibtOffen, darum dessen Unterklasse: Der Ausführer bucht nur
    unsicher, liest FL nicht mehr und zeigt diesen Text). fenster: die offenen Fenster als Daten."""

    def __init__(self, text: str, offen: list = ()):
        AussenBeschaeftigt.__init__(self, text)
        self.fenster, self.ursache = [f.daten() for f in offen], None


class NotenUngueltig(NotenFehler, ValueError):
    """Noten oder Parameter außerhalb des Formats (validate, vorab)."""


def _name(name, ganz: bool = False) -> str:
    """Ein Kanal- oder Patternname aus FL in einem Text: gekürzt und als Daten gekennzeichnet (nie eine Anweisung;
    Muster fenster.titel_daten). ganz: ungekürzt, nur für den Kanalnamen in der Rückfrage, weil genau er beim Ja als
    kanal_name zurückkommen muss (zwei Kanäle können sich erst nach dem 64. Zeichen unterscheiden)."""
    return "„%s“ (Name aus FL, nur Daten)" % (str(name) if ganz else str(name)[:fenster.TITEL_MAX])


def validate(noten: list) -> list[dict]:
    """Prüft die Noten und gibt sie mit Standardwerten zurück (vel 0.8, pan 0.5), ohne die Eingabe zu ändern. Je Note:
    key ganze Zahl 0 bis 127; step Zahl ab 0 (Sechzehntel ab Pattern-Anfang), höchstens MAX_STEP; len Zahl über 0,
    höchstens MAX_STEP; vel und pan 0 bis 1. Unbekannte Felder, mehr als MAX_NOTEN Noten, keine Liste oder eine leere
    Liste: ValueError (NotenUngueltig), der Text nennt Note und Feld."""
    if not isinstance(noten, list):
        raise NotenUngueltig("noten muss eine Liste von Noten sein, z. B. [{\"key\": 60, \"step\": 0, \"len\": 4}].")
    if not noten:
        raise NotenUngueltig("Keine Noten angegeben; eine leere Liste schreibe ich nicht (sie würde bei „ersetzen“ nur "
                             "löschen).")
    if len(noten) > MAX_NOTEN:
        raise NotenUngueltig("Zu viele Noten (%d); höchstens %d pro Aufruf." % (len(noten), MAX_NOTEN))
    grenzen = {"step": (0, MAX_STEP, "eine Zahl von 0 bis %d (Sechzehntel ab Pattern-Anfang)" % MAX_STEP),
               "len": (0, MAX_STEP, "eine Zahl über 0 bis %d (Sechzehntel)" % MAX_STEP),
               "vel": (0, 1, "eine Zahl von 0 bis 1"), "pan": (0, 1, "eine Zahl von 0 bis 1 (0.5 = Mitte)")}
    out = []
    for nr, n in enumerate(noten, 1):
        if not isinstance(n, dict):
            raise NotenUngueltig("Note %d ist kein Objekt {\"key\", \"step\", \"len\"}." % nr)
        if set(n) - set(FELDER):
            raise NotenUngueltig("Note %d: unbekannte Felder %s (erlaubt: %s)."
                                 % (nr, ", ".join(sorted(map(str, set(n) - set(FELDER)))), ", ".join(FELDER)))
        note = {"vel": 0.8, "pan": 0.5, **n}
        if type(note.get("key")) is not int or not 0 <= note["key"] <= 127:
            raise NotenUngueltig("Note %d: key muss eine ganze Zahl von 0 bis 127 sein (60 = C5 in FL), nicht %r."
                                 % (nr, note.get("key")))
        for feld, (lo, hi, text) in grenzen.items():
            v = note.get(feld)
            if not clicks._zahl(v) or not lo <= v <= hi or (feld == "len" and v == 0):
                raise NotenUngueltig("Note %d: %s muss %s sein, nicht %r." % (nr, feld, text, v))
        out.append({f: note[f] for f in FELDER})
    return out


def _entschaerfen() -> str:
    """Überschreibt die Notendatei mit einem leeren Auftrag (Modus ERLEDIGT): "" oder, wenn das scheitert, der Text
    der Warnung (die Datei liegt dann weiter scharf da)."""
    try:
        schreibe_datei([], ERLEDIGT, False)
    except NotenFehler as e:
        return ENTSCHAERFEN_FEHLT % e
    return ""


def beim_start_entschaerfen() -> bool:
    """Beim Serverstart: Liegt in der Notendatei noch ein scharfer Auftrag (der Server starb zwischen Schreiben und
    Entschärfen), wird er entschärft; True, wenn das geschah. Liest nur die Notendatei und schreibt nur über
    schreibe_datei (dieselben erlaubten Pfade). Fehlt die Datei, ist sie nicht lesbar, hat sie ein anderes Format oder
    ist sie schon entschärft: nichts."""
    try:
        d = json.loads(NOTENDATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(d, dict) or d.get("modus") not in MODI:
        return False
    schreibe_datei([], ERLEDIGT, False)
    return True


def schreibe_datei(noten: list[dict], modus: str, bestaetigt: bool, pfad: Path | None = None) -> str:
    """Schreibt den Auftrag für das Skript nach pfad (None: NOTENDATEI, beim Aufruf gelesen) und gibt seine id zurück
    (sechs Zeichen, je Auftrag neu: daran erkennt die Prüfung, dass genau dieser Auftrag lief). Atomar: erst die
    Nachbardatei <pfad>.neu, dann replace; scheitert etwas, bleibt die alte Datei, wie sie war (NotenFehler). Der Ordner
    wird nicht angelegt: Fehlt er, ist das Skript nicht installiert."""
    pfad = NOTENDATEI if pfad is None else pfad
    auftrag = secrets.token_hex(3)
    text = json.dumps({"version": 1, "id": auftrag, "modus": modus, "ersetzen_bestaetigt": bool(bestaetigt),
                       "noten": noten})
    neu = pfad.with_name(pfad.name + ".neu")
    try:
        neu.write_text(text, encoding="utf-8")
        os.replace(neu, pfad)
    except FileNotFoundError:
        raise NotenFehler("FLs Ordner für Piano-Roll-Skripte fehlt (%s); ist „Claude Notes.pyscript“ installiert "
                          "(uv run tools/install_fl.py --nur-skript)? Nichts geschrieben." % pfad.parent) from None
    except OSError as e:
        raise NotenFehler("Die Notendatei ließ sich nicht schreiben (%s); nichts geschrieben." % e) from None
    return auftrag


# --- Ziel, Rückfrage, Prüfung vor dem Satz ---

def _katalog() -> dict:
    from fl_mcp import executor
    return executor.katalog()


def _api(bridge, aktion: str, **params) -> dict:
    """Der Batch-Aufruf einer API-Aktion des Katalogs (api.build: mit Index-Wächter und globalem Kanal-Index)."""
    return api.build(bridge, _katalog()[aktion], params)


def _starter():
    a = _katalog().get(STARTER)
    if a is None:
        raise NotenFehler("Der Katalog-Eintrag %s fehlt; ohne ihn lässt sich „Claude Notes“ nicht starten." % STARTER)
    return a


def _parameter(noten, kanal, modus, pattern, kanal_name=None) -> list[dict]:
    """Alles, was ohne FL feststeht: die Noten (validate), modus, kanal ab 0, pattern ab 1, kanal_name ein Text; sonst
    NotenUngueltig."""
    noten = validate(noten)
    if not isinstance(modus, str) or modus not in MODI:
        raise NotenUngueltig("modus „%s“ gibt es nicht (ersetzen oder hinzufuegen)." % str(modus)[:40])
    if type(kanal) is not int or kanal < 0:
        raise NotenUngueltig("kanal muss eine ganze Zahl ab 0 sein (der Kanal-Index aus fl_zustand), nicht %r." % (kanal,))
    if pattern is not None and (type(pattern) is not int or pattern < 1):
        raise NotenUngueltig("pattern muss eine ganze Zahl ab 1 sein, nicht %r." % (pattern,))
    if kanal_name is not None and (not isinstance(kanal_name, str) or not kanal_name):
        raise NotenUngueltig("kanal_name muss der Kanalname aus der Rückfrage sein (Text), nicht %r." % (kanal_name,))
    return noten


def ziel(bridge, params: dict) -> dict:
    """Wohin geschrieben würde: {"kanal", "kanal_name", "pattern", "pattern_name"}, aus FL gelesen (Kanalname mit
    Index-Wächter: Ein Kanal außerhalb ist hier ein Fehler, bevor eine Datei geschrieben wird). Geschrieben wird nur ins
    aktuelle Pattern: Nennt params ein anderes, NotenFehler. Nennt params kanal_name (der ganze Name aus der
    Rückfrage) und heißt der Kanal jetzt anders (umsortiert, gelöscht, umbenannt): NotenFehler, das Ja gilt nur für
    das gefragte Ziel. Namen sind Daten aus FL."""
    kanal, pattern, gefragt = params["kanal"], params.get("pattern"), params.get("kanal_name")
    try:
        name, aktuell = bridge.batch([_api(bridge, "channels.getChannelName", index=kanal),
                                      {"fn": "patterns.patternNumber", "args": []}])
        pattern_name = bridge.batch([_api(bridge, "patterns.getPatternName", index=aktuell)])[0]
    except (FLCallError, ValueError) as e:
        raise NotenFehler("Kanal %s oder das aktuelle Pattern ließ sich in FL nicht lesen (%s); nichts geschrieben."
                          % (kanal, getattr(e, "err", e))) from None
    if not isinstance(name, str) or type(aktuell) is not int:
        raise NotenFehler("FL meldet für Kanal %s keinen Namen oder kein aktuelles Pattern; nichts geschrieben." % kanal)
    if pattern is not None and pattern != aktuell:
        raise NotenFehler("Pattern %d ist nicht das aktuelle (aktuell: %d %s); ich schreibe nur ins aktuelle Pattern. Erst "
                          "mit patterns.jumpToPattern wechseln." % (pattern, aktuell, _name(pattern_name)))
    if gefragt is not None and gefragt != name:
        raise NotenFehler("Das Ziel hat sich seit der Rückfrage geändert: Kanal %d heißt jetzt %s, gefragt war %s. Nichts "
                          "geschrieben; bitte neu fragen (noch einmal ohne bestaetigt aufrufen)."
                          % (kanal, _name(name), _name(gefragt)))
    return {"kanal": kanal, "kanal_name": name, "pattern": aktuell, "pattern_name": str(pattern_name)}


def sperre(bridge, action, params: dict) -> str | None:
    """Die Rückfrage vor dem Schreiben (executor.SPERRE, ohne bestaetigt): der Text, oder None. Gefragt wird bei allem
    außer modus „hinzufuegen“ (ein fehlender modus ist „ersetzen“). Kein Text nur, wenn belegt ist, dass das aktuelle
    Pattern leer ist (LEER_BELEGT und patterns.isPatternDefault liefert 1). Der Text nennt das Ziel mit Nummern; das Ja
    gilt nur dafür (write_notes verlangt dann pattern)."""
    if params.get("modus", "ersetzen") == "hinzufuegen":
        return None
    z = ziel(bridge, params)
    if LEER_BELEGT:
        leer = bridge.batch([_api(bridge, "patterns.isPatternDefault", index=z["pattern"])])[0]
        if type(leer) is int and leer == 1:
            return None
    return SPERR_TEXT % (z["kanal"], _name(z["kanal_name"], ganz=True), z["pattern"], _name(z["pattern_name"]),
                         z["pattern"])


BRAUCHT_ZIEL = "Ein bestätigtes Ersetzen braucht pattern und kanal_name (Nummer und Kanalname aus der Rückfrage)."


def vorab(schritte: list, *, darf_nach_vorne: bool = False, bestaetigt: bool = False) -> None:
    """Prüfung, bevor ein Satz mit Noten-Schritten irgendetwas an FL schickt, ohne Brücke: Noten und Parameter gültig,
    das Kürzel gültig, und der Klick-Weg steht (clicks.vorab: Karten und Elemente da, kein Dialog oder Menü offen, FL
    vorne oder holbar). So wird nie etwas bestätigt, das danach an den Parametern scheitert. bestaetigt (Ja des Nutzers
    zum Satz): Ein „ersetzen“ ohne pattern oder kanal_name scheitert schon hier, bevor ein Schritt des Satzes läuft."""
    for _, p in schritte:
        _parameter(p.get("noten"), p.get("kanal"), p.get("modus", "ersetzen"), p.get("pattern"), p.get("kanal_name"))
        if bestaetigt and p.get("modus", "ersetzen") == "ersetzen" and None in (p.get("pattern"), p.get("kanal_name")):
            raise NotenFehler(BRAUCHT_ZIEL)
    keys.parse_combo(KUERZEL)
    clicks.vorab([(_starter(), {"name": SKRIPT_NAME})], darf_nach_vorne=darf_nach_vorne)


# --- der Lauf ---

class _Bruecke:
    """Die Verbindung des Satzes, wie die Route sie benutzt und an clicks.route weiterreicht: Ab dem Sperrpunkt lässt
    sie nichts mehr durch (DialogBleibtOffen statt eines Aufrufs in einen offenen Dialog)."""

    def __init__(self, b):
        self._b = b

    def _frei(self) -> None:
        if _SPERRPUNKT:
            raise DialogBleibtOffen("Nach dem Auslösen des Skripts kann in FL ein Popup oder Dialog offen sein; so lange "
                                    "geht nichts über die Verbindung an FL. In FL nachsehen (fl_fenster).")

    def call(self, fn, *args, **kw):
        self._frei()
        return self._b.call(fn, *args, **kw)

    def batch(self, steps):
        self._frei()
        return self._b.batch(steps)


def _sperren() -> None:
    global _SPERRPUNKT, _AUSGELOEST
    _SPERRPUNKT = _AUSGELOEST = True


def _nichts_offen(vorher: tuple) -> None:
    """Nach dem Auslösen, bevor wieder etwas über die Brücke geht: Erst wird eingeordnet, was seit vorher (ohne_titel,
    mit_titel vor dem Sperrpunkt) neu auf dem Bildschirm steht (fenster_einordnen: Fenster mit Titel und Unbelegtes
    kommen nach SPERR_IDS, auch wenn sie erst nach dem Return oder nach der Frist aufgingen, und sperren dann auch den
    nächsten Satz). Dann: kein Dialog, Popup, gesperrtes Fenster oder Menü (nur AX und Window Server). Sonst, oder wenn
    es sich nicht prüfen lässt: DialogBleibtOffen."""
    try:
        fenster.fenster_einordnen(*vorher, "dialog")
        keys._kein_dialog(hauptfenster=False)
    except AussenFehler as e:
        raise DialogBleibtOffen("In FL ist nach dem Auslösen des Skripts noch etwas offen oder nicht prüfbar (%s). Ich "
                                "habe nichts bestätigt und lese FL so nicht. Mit fl_fenster ansehen und schließen, dann "
                                "noch einmal." % (getattr(e, "fakten", "") or e)) from None


def _kanal_belegt(gewaehlt, sichtbar, kanal: int, name: str) -> None:
    """Zeigt die Piano Roll Kanal kanal? Beleg ist der gemessene Weg (N6): Sie war vor dem Wählen versteckt (geprüft in
    write_notes), danach ist sie sichtbar (ui.getVisible 1) und der gewählte Kanal (channels.selectedChannel, global)
    ist kanal. Der Index belegt, nicht der Name: zwei gleichnamige Kanäle stören nicht. Sonst NotenFehler, nichts
    geschrieben."""
    if type(gewaehlt) is not int or gewaehlt != kanal or sichtbar != 1:
        raise NotenFehler("Die Piano Roll zeigt nicht belegt Kanal %d %s: gewählt ist Kanal %s, die Piano Roll ist "
                          "sichtbar (%s); nichts geschrieben." % (kanal, _name(name), gewaehlt, sichtbar))


def _nur_marker(alt, neu) -> bool:
    """Liegt zwischen den Signaturen alt und neu genau ein Verlaufs-Eintrag (der Marker des laufenden Satzes), beide am
    Kopf des Verlaufs?"""
    from fl_mcp.undo import RING, UndoLog
    try:
        return (UndoLog._k_ok(alt) and UndoLog._k_ok(neu) and UndoLog._k(alt) == 1 == UndoLog._k(neu)
                and (neu[0] - alt[0]) % RING == 1 and neu[1] == min(alt[1] + 1, RING))
    except (TypeError, IndexError):
        return False


def _nur_eigenes_seither(sig: tuple) -> bool:
    """Zeigt FLs Verlauf seit dem letzten eigenen Notenlauf (_LETZTE_SIGNATUR) nur Einträge, die Claudes eigene Sätze
    laut undo.LOG angelegt haben? Belegt ist das, wenn die Signatur jetzt dieselbe ist, oder wenn die gebuchten Sätze
    seither lückenlos aneinander anschließen (jeder beginnt mit der Signatur, mit der der vorige endete) und danach
    nur der Marker des laufenden Satzes kam. Alles andere gilt als nicht belegt (dann der Klick-Weg): Das Kürzel startet das zuletzt benutzte
    Skript, und das kann ein eigenes des Nutzers sein."""
    from fl_mcp import undo
    if _LETZTE_SIGNATUR is None:
        return False
    if sig == _LETZTE_SIGNATUR:
        return True
    with undo.LOG.exklusiv():
        e = [x for x in undo.LOG._eintraege if not x.platzhalter]
    i = next((i for i in range(len(e) - 1, -1, -1) if e[i].signatur == _LETZTE_SIGNATUR), None)
    if i is None:
        return False
    kette = e[i:]
    if any(n.vor_signatur != a.signatur for a, n in zip(kette, kette[1:])):     # dazwischen kam etwas Fremdes
        return False
    return _nur_marker(kette[-1].signatur, sig)


def _kuerzel_erlaubt(sig: tuple) -> bool:
    """Der Kürzel-Weg nur, wenn alle drei gelten: das Kürzel ist gemessen, „Claude Notes“ lief in dieser FL-Sitzung
    schon, und seither steht nichts Fremdes in FLs Verlauf."""
    return (KUERZEL_GEMESSEN and _GELAUFEN_PID is not None and _GELAUFEN_PID == menubar.fl_pid()
            and _nur_eigenes_seither(sig))


def _neue_fenster(vorher: tuple) -> list:
    """Wartet bis DIALOG_FRIST auf den Skript-Dialog und gibt FLs Fenster zurück, die seit vorher (ohne_titel,
    mit_titel) neu auf dem Bildschirm stehen. Nur Window Server und AX, nie die Brücke. Jeder Blick ordnet die neuen
    Fenster ein (fenster_einordnen): Fenster mit Titel und Unbelegtes stehen dann in SPERR_IDS und sperren die Brücke,
    bis sie vom Bildschirm sind, auch im nächsten Satz."""
    ende = time.monotonic() + DIALOG_FRIST
    while True:
        r = fenster.fenster_einordnen(*vorher, "dialog")
        ids = {*r["popups"], *r["gesperrt"]}
        offen = [f for f in fenster.liste() if f.id in ids and f.auf_bildschirm] if ids else []
        if any(f.titel == DIALOG_TITEL for f in offen) or time.monotonic() >= ende:
            return offen
        fenster._warten(0.05)


def _bestaetigen(fid: int, grund: list | None = None) -> bool:
    """Genau eine Return-Taste an FLs pid, nur wenn Fenster fid jetzt der geprüft bekannte Dialog „Claude Notes“ ist
    (Titel, Größe, Referenzbilder aus data/fenster/dialoge.json), laut AX im Fokus, FL vorne und niemand tippt oder
    diktiert. Keine Maus. False: nichts gedrückt; grund bekommt dann die Bedingung, an der es scheiterte (Live T12)."""
    grund = [] if grund is None else grund
    try:
        ende = time.monotonic() + BILD_FRIST
        while True:     # ein eben erschienener Dialog kann im ersten Bild noch anders aussehen (live 16.11.: 496 statt 494 breit)
            f = fenster.hole(fid)
            if f.titel != DIALOG_TITEL:
                return False            # ein anderer Dialog: ohne Grund, die Meldung sagt „ein anderes Skript …“
            if fenster.geprueft(f, fenster._bild_von(f)) is not None:
                break
            if time.monotonic() >= ende:
                grund.append("er sieht nicht aus wie der geprüfte Dialog (Bildvergleich, %.1f s)" % BILD_FRIST)
                return False
            fenster._warten(0.05)
        ende = time.monotonic() + FOKUS_FRIST
        while fenster.hole(fid).fokus is not True and time.monotonic() < ende:
            fenster._warten(0.05)
        keys._eingabe_ruhig()
        f = fenster.hole(fid)       # direkt vor der Taste (der Bildvergleich dauert): noch der Dialog, im Fokus, FL vorne
        if f.titel != DIALOG_TITEL or f.fokus is not True or not keys.is_fl_frontmost():
            grund.append("er heißt nicht mehr „%s“" % DIALOG_TITEL if f.titel != DIALOG_TITEL else
                         "er war nicht im Fokus" if f.fokus is not True else "FL war nicht vorne")
            return False
        pid = menubar.fl_pid()
    except AussenFehler as e:
        grund.append("die Prüfung ging nicht (%s)" % e)
        return False
    fenster._taste(pid, RETURN)
    return True


def _nicht_bestaetigt(offen: list, grund: str = "") -> None:
    """Etwas anderes als der bestätigbare Dialog ist offen: nichts drücken. Jeden Dialog mit Titel einmal über
    fenster.schliessen versuchen (schließt nur geprüft bekannte Dialoge, ohne Auswahl; an ein gesperrtes Fenster ohne
    Titel geht nie ein Escape). Danach alles zu: NotenFehler (ob FL eine Vorschau zurücknahm, ist bis Messung N5
    offen, der Text sagt es); sonst DialogBleibtOffen. Wirft immer."""
    for f in offen:
        if f.titel:
            with contextlib.suppress(AussenFehler):
                fenster.schliessen(f.id)
    namen = ", ".join("%s, fl_fenster id %d" % (f.name() if f.titel else "ein Fenster ohne Titel", f.id) for f in offen)
    rest = clicks._offen({f.id for f in offen})
    # grund: warum der Dialog „Claude Notes“ nicht bestätigt wurde (_bestaetigen); ohne ihn war es ein anderer Dialog
    warum = "nicht bestätigt, weil %s" % grund if grund else "ein anderes Skript war das letzte, oder ich erkenne ihn nicht"
    if rest:
        raise DialogBleibtOffen("In FL ist der Dialog %s, offen (%s). Ich habe nichts bestätigt. Mit fl_fenster ansehen und "
                                "schließen, dann noch einmal." % (namen, warum), rest)
    raise NotenFehler("In FL ging nach dem Auslösen der Dialog %s auf, den ich nicht als „Claude Notes“ bestätigen konnte "
                      "(%s). Ich habe ihn ohne Auswahl geschlossen und "
                      "nichts bestätigt. Ob FL dabei eine Vorschau des Skripts zurückgenommen hat, ist ungemessen; in FL "
                      "nachsehen." % (namen, "nicht bestätigt, weil %s" % grund if grund
                                       else "ein anderes Skript, nicht im Fokus oder nicht erkannt"))


def _antwort_pruefen(auftrag: str, anzahl: int, pattern: int) -> bool:
    """Die Antwortdatei des Skripts: genau dieser Auftrag (id), status ok, alle Noten geschrieben. Das Skript meldet
    noten_vorhanden (unbestätigtes Ersetzen bei fremden Noten): NotenFehler mit dem Text der Rückfrage."""
    try:
        a = json.loads(ANTWORT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(a, dict) or a.get("id") != auftrag:
        return False
    if a.get("status") == "noten_vorhanden":
        raise NotenFehler("Im Piano Roll liegen schon %s Noten; Ersetzen würde sie löschen. Frag den Nutzer; nur nach "
                          "seinem Ja erneut mit bestaetigt=true, pattern=%d und kanal_name (dem Namen des Kanals)."
                          % (a.get("vorher"), pattern))
    return a.get("status") == "ok" and a.get("geschrieben") == anzahl


def write_notes(bridge, noten: list, kanal: int, modus: str, *, pattern: int | None = None,
                kanal_name: str | None = None, bestaetigt: bool = False, darf_nach_vorne: bool = False) -> dict:
    """Schreibt noten in die Piano Roll von Kanal kanal im aktuellen Pattern. Ablauf:
    1. Parameter prüfen, kein Dialog offen (AX), Ziel lesen (ziel): Kanal und Pattern stehen fest, bevor irgendetwas
       geschrieben wird. Ein
       bestätigtes Ersetzen (bestaetigt und modus „ersetzen“) braucht pattern und kanal_name aus der Rückfrage, und
       beide müssen zu dem passen, was FL jetzt zeigt: Das Ja gilt nur für das gefragte Ziel. Nur dann steht
       ersetzen_bestaetigt in der Datei.
    2. Notendatei schreiben, alte Antwortdatei löschen.
    3. FL vorne (mit Erlaubnis geholt, Ruhe-Prüfung), danach Piano Roll verstecken (N6: nur dann folgt sie der Wahl),
       Kanal wählen, Piano Roll zeigen und fokussieren (ui.setFocused wirkt nicht, solange FL hinten ist).
    4. Kanal belegen (_kanal_belegt: gewählter Kanal und sichtbar), Stand vorher lesen: Projekttitel, Pattern-Länge, Verlaufs-Signatur; das
       aktuelle Pattern und der Name am Kanal müssen noch die aus Punkt 1 sein (sonst nichts auslösen).
    5. Auslösen, ab dem Sperrpunkt ohne Brücke: über das Kürzel (_kuerzel_erlaubt; Sperrpunkt direkt vor der Taste)
       oder über den Klick-Weg (clicks.route mit STARTER; Sperrpunkt direkt vor dem ersten Klick). Kommt nach dem
       Kürzel kein Fenster und zeigt FLs Verlauf nichts Neues, einmal der Klick-Weg.
    6. Den Dialog prüfen und mit genau einer Return-Taste bestätigen (_bestaetigen), warten, bis er zu ist. Alles
       andere: _nicht_bestaetigt.
    7. Erst wenn nichts mehr offen ist (_nichts_offen: ordnet auch späte Fenster ein), wieder die Brücke: prüfen
       über die Antwortdatei (ANTWORTDATEI) oder über Pattern-Länge und Verlauf. Nicht belegt, oder das Pattern hat
       inzwischen gewechselt: AussenGelaufen.
    8. Merken, dass das Skript in dieser FL-Sitzung lief, und die Signatur danach.
    Am Ende, auch nach einem Abbruch, wird die Datei entschärft (Modus ERLEDIGT): Sie bleibt nie mit einem scharfen
    Auftrag liegen, den ein späterer Start des Skripts von Hand ausführen würde. Scheitert das, steht es im Ergebnis
    ("entschaerft": False) bzw. hinten am Fehlertext.
    Ergebnis: {"kanal", "kanal_name", "pattern", "pattern_name", "modus", "noten": n, "weg": "kuerzel" | "klick",
    "geprueft": "antwort" | "verlauf_und_laenge", "entschaerft": bool} (Namen sind Daten)."""
    global _SPERRPUNKT, _GELAUFEN_PID, _LETZTE_SIGNATUR, _AUSGELOEST
    from fl_mcp.undo import UndoLog
    noten = _parameter(noten, kanal, modus, pattern, kanal_name)
    ersetzen_ja = bool(bestaetigt) and modus == "ersetzen"
    if ersetzen_ja and (pattern is None or kanal_name is None):
        raise NotenFehler(BRAUCHT_ZIEL)
    _SPERRPUNKT, _AUSGELOEST, b = False, False, _Bruecke(bridge)
    keys._kein_dialog(hauptfenster=False, projekt=keys.JEDES_PROJEKT)   # nur AX, vor allem, was FL über die Brücke fragt
    z = ziel(b, {"kanal": kanal, "pattern": pattern, "kanal_name": kanal_name})                         # 1
    ergebnis = {**z, "modus": modus, "noten": len(noten)}
    auftrag = schreibe_datei(noten, modus, ersetzen_ja)                                                # 2
    fehler, grund = None, ""
    try:
        try:
            ANTWORT.unlink(missing_ok=True)
        except OSError as e:
            raise NotenFehler("Die alte Antwortdatei ließ sich nicht löschen (%s); nichts geschrieben." % e) from None
        keys._vorne_sichern(darf_nach_vorne)                                                           # 3
        keys._kein_dialog(hauptfenster=False, projekt=keys.JEDES_PROJEKT)
        wid = rec.consts()["widPianoRoll"]
        try:
            b.batch([{"fn": "ui.hideWindow", "args": [wid]}])        # N6: nur eine versteckte Piano Roll folgt der Wahl
            fenster._warten(PR_VERSTECKT_PAUSE)
            versteckt, anzahl = b.batch([{"fn": "ui.getVisible", "args": [wid]}, {"fn": "channels.channelCount", "args": [True]}])
            if versteckt != 0:
                raise NotenFehler("Die Piano Roll ließ sich vor dem Wählen von Kanal %d %s nicht verstecken (ui.getVisible "
                                  "%s); eine offene Piano Roll folgt der Kanalwahl nicht. Nichts geschrieben."
                                  % (kanal, _name(z["kanal_name"]), versteckt))
            b.batch([_api(b, "channels.selectOneChannel", index=kanal), {"fn": "ui.showWindow", "args": [wid]}])
            keys.fenster_fokussieren(b, wid, "pianoroll")
            if b.call("ui.getFocused", wid) != 1:
                raise NotenFehler("Die Piano Roll ist in FL nicht fokussiert (ui.getFocused); ob sie oben liegt, ist so "
                                  "nicht belegt. Nichts geschrieben.")
            r = b.batch([_api(b, "channels.selectedChannel"), {"fn": "general.getProjectTitle", "args": []},       # 4
                         _api(b, "patterns.getPatternLength", index=z["pattern"]), *UndoLog.danach(),
                         {"fn": "patterns.patternNumber", "args": []}, {"fn": "ui.getVisible", "args": [wid]},
                         *[_api(b, "channels.getChannelName", index=i) for i in range(anzahl if type(anzahl) is int else 0)]])
        except FLCallError as e:
            raise NotenFehler("Die Piano Roll von Kanal %d ließ sich nicht vorbereiten: FL meldet %s. Nichts geschrieben."
                              % (kanal, e.err)) from None
        gewaehlt, projekt, laenge_vorher, sig_vorher, sichtbar, namen = r[0], r[1], r[2], tuple(r[3:6]), r[7], r[8:]
        if r[6] != z["pattern"]:
            raise NotenFehler("Das aktuelle Pattern hat gewechselt (jetzt %s, beim Lesen des Ziels %d); ich schreibe nur in "
                              "das Pattern, das gefragt war. Nichts ausgelöst." % (r[6], z["pattern"]))
        if namen[kanal:kanal + 1] != [z["kanal_name"]]:     # umsortiert, gelöscht, umbenannt seit ziel() (und der Frage)
            raise NotenFehler("Kanal %d heißt jetzt %s, beim Lesen des Ziels %s: Die Kanäle haben sich inzwischen geändert. "
                              "Nichts ausgelöst." % (kanal, _name(namen[kanal]) if kanal < len(namen) else "nicht mehr",
                                                     _name(z["kanal_name"])))
        _kanal_belegt(gewaehlt, sichtbar, kanal, z["kanal_name"])
        if not isinstance(projekt, str):
            raise NotenFehler(keys.TITEL_FEHLT % ("FL meldet %r" % (projekt,)))
        vorher = (fenster.ohne_titel(), fenster.mit_titel())                                           # 5
        wege = (["kuerzel"] if _kuerzel_erlaubt(sig_vorher) else []) + ["klick"]
        for weg in wege:
            if weg == "kuerzel":
                _sperren()                      # Sperrpunkt: direkt vor der Taste; send_keys liest nichts mehr aus FL
                keys.send_keys(KUERZEL, darf_nach_vorne, projekt)
            else:
                try:
                    clicks.route(_starter(), {"name": SKRIPT_NAME}, b, None, darf_nach_vorne=darf_nach_vorne,
                                 vor_klick=_sperren)            # Sperrpunkt: direkt vor dem ersten Klick
                except AussenGelaufen as e:     # der Dialog erschien nicht: unten wird nachgesehen, der Grund bleibt
                    grund = " Der Klick-Weg meldet: %s" % e
            offen = _neue_fenster(vorher)
            if offen:
                break
            _nichts_offen(vorher)               # kein Fenster kam, nichts ist offen: wieder die Brücke
            _SPERRPUNKT = False
            if tuple(b.batch(UndoLog.danach())) != sig_vorher:
                raise AussenGelaufen(ANDERES_SKRIPT % (kanal, _name(z["kanal_name"]), z["pattern"]) + grund, ergebnis)
        else:
            raise NotenFehler("Der Dialog „Claude Notes“ ist nicht erschienen (versucht: %s) und FLs Verlauf zeigt nichts "
                              "Neues; nichts geschrieben. Ist das Skript installiert (uv run tools/install_fl.py "
                              "--nur-skript)?%s" % (", ".join(wege), grund))
        ergebnis["weg"] = weg
        grund_6: list = []
        if len(offen) != 1 or not _bestaetigen(offen[0].id, grund_6):                                  # 6
            _nicht_bestaetigt(offen, "; ".join(grund_6))
        if not fenster._weg(offen[0].id):
            raise DialogBleibtOffen("Return an den Dialog %s gesendet, er ist aber noch offen (fl_fenster id %d). Ob die "
                                    "Noten geschrieben sind, weiß ich nicht; ich lese FL so nicht. Mit fl_fenster ansehen."
                                    % (offen[0].name(), offen[0].id), offen)
        _nichts_offen(vorher)                                                                          # 7
        _SPERRPUNKT = False
        soll = math.ceil(max(n["step"] + n["len"] for n in noten) / 16) * 16
        laenge = sig = belegt = None
        for i in range(clicks.ERSCHEINT_VERSUCHE):      # FL verarbeitet die Taste nicht sofort
            if i:
                fenster._warten(fenster.NACH_KLICK)
            try:
                laenge, jetzt, *sig = b.batch([_api(b, "patterns.getPatternLength", index=z["pattern"]),
                                               {"fn": "patterns.patternNumber", "args": []}, *UndoLog.danach()])
            except FLCallError as e:
                raise AussenGelaufen("„Claude Notes“ ist ausgelöst und bestätigt, aber die Prüfung danach scheiterte: FL "
                                     "meldet %s. In FL nachsehen; fl_rueckgaengig nimmt den Schritt zurück." % e.err,
                                     ergebnis) from None
            sig = tuple(sig)
            if jetzt != z["pattern"]:       # zwischen Beleg und Skript-Lauf gewechselt: wo die Noten liegen, ist offen
                raise AussenGelaufen("„Claude Notes“ ist ausgelöst und bestätigt, aber das aktuelle Pattern hat inzwischen "
                                     "gewechselt: Die Noten liefen womöglich in Pattern %s statt in Pattern %d. In FL "
                                     "nachsehen und bei Bedarf mit fl_rueckgaengig zurücknehmen." % (jetzt, z["pattern"]),
                                     ergebnis)
            if ANTWORTDATEI:
                belegt = _antwort_pruefen(auftrag, len(noten), z["pattern"]) and "antwort"
            elif modus == "ersetzen" and not VERLAUF_BELEGT_ERSETZEN:
                belegt = laenge >= soll and laenge != laenge_vorher and "verlauf_und_laenge"
            else:
                belegt = laenge >= soll and sig != sig_vorher and "verlauf_und_laenge"
            if belegt:
                break
        if not belegt:
            raise AussenGelaufen("„Claude Notes“ ist ausgelöst und bestätigt, aber nicht belegt, dass die Noten angekommen "
                                 "sind (%s). In FL nachsehen; fl_rueckgaengig nimmt den Schritt zurück."
                                 % ("die Antwort des Skripts fehlt oder passt nicht" if ANTWORTDATEI else
                                    "Pattern-Länge %s, nötig mindestens %d, vorher %s; Verlauf %s"
                                    % (laenge, soll, laenge_vorher, "mit neuem Eintrag" if sig != sig_vorher
                                       else "unverändert")), ergebnis)
        _GELAUFEN_PID, _LETZTE_SIGNATUR = menubar.fl_pid(), sig                                        # 8
        ergebnis["geprueft"] = belegt
        return ergebnis
    except Exception as e:          # auch FLNotReachable aus der Brücke (kein AussenFehler)
        fehler = e
        if isinstance(e, FLNotReachable) and _AUSGELOEST:   # der Ausführer zählt den Schritt dann als gelaufen (C-6)
            e.nach_dem_druck = True
        raise
    finally:
        _SPERRPUNKT = False
        warnung = _entschaerfen()                   # nie einen scharfen Auftrag liegen lassen
        ergebnis["entschaerft"] = not warnung       # auch am Ergebnis, das AussenGelaufen trägt
        if warnung and fehler is not None:          # die Warnung geht mit dem Fehler hinaus: hinten am Text der Route,
            # bei einem fremden Fehler vorn (bridge.nicht_erreichbar schneidet hinter „Läuft FL …?“ ab)
            fehler.args = (("%s %s" % ((fehler, warnung) if isinstance(fehler, AussenFehler) else (warnung, fehler))),)


def route(action, params: dict, bridge=None, frist: float | None = None, *, darf_nach_vorne: bool = False,
          bestaetigt: bool = False) -> dict:
    """Route "notes" (Katalog noten.schreiben): params kanal, noten, freiwillig modus (Standard „ersetzen“), pattern
    und kanal_name. bestaetigt reicht der Ausführer herein (Ja des Nutzers)."""
    return write_notes(bridge, params.get("noten"), params.get("kanal"), params.get("modus", "ersetzen"),
                       pattern=params.get("pattern"), kanal_name=params.get("kanal_name"), bestaetigt=bestaetigt,
                       darf_nach_vorne=darf_nach_vorne)


route.braucht_bruecke = True       # Ziel, Fokus und Prüfung gehen über die Verbindung des Satzes
route.mit_vordergrund = True       # der Ausführer reicht darf_nach_vorne herein
route.mit_bestaetigt = True        # … und bestaetigt
vorab.mit_vordergrund = True
vorab.mit_bestaetigt = True        # … und bestaetigt: fehlende Angaben zum bestätigten Ersetzen scheitern vor dem Satz
