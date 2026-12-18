"""Fuehrt Schritte aus: Aktion nachschlagen, Zerstoerungs-Sperre, ein Batch an FL (Schritte auf dem Mac,
z. B. Menueleiste, laufen zwischen den Batches)."""

import contextlib
import enum
import functools
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

from fl_mcp import catalog, names as names_mod
from fl_mcp.bridge import (ANTWORT, GESPERRT_NACHSEHEN, HAENGT, FLCallError, FLDialogOffen, FLNichtGesendet, FLNotReachable, FLStumm, midi_gesperrt,
                           nicht_erreichbar)
from fl_mcp.catalog import Action
from fl_mcp.routes import (AussenBeschaeftigt, AussenFehler, AussenGelaufen, AussenUnfertig, api, clicks, fenster, keys,
                           menubar, notes, pruefe, rec)

# Je Satz höchstens 97 Schritte (Re-Review Block 3, C4): der Marker, die Schritte und der Eintrag vor dem Satz müssen
# in FLs Verlauf-Ring (100, live gemessen) bleiben; sonst wickelt Pos um, und das Rückgängig hielte den Satz für „schon
# zurückgenommen“ oder „nicht im Verlauf“. Genau wären mit einem Marker 98 die Grenze; 97 lässt einen Eintrag Reserve
# (gerechnet mit höchstens einem Verlaufs-Eintrag je Schritt). Einen Schlussmarker gibt es nicht (Entscheidung zu I3).
MAX_SCHRITTE = 97
OHNE_VERLAUF_TEXT = "%s: FL führt das nicht im Verlauf; mit fl_rueckgaengig nicht zurückzunehmen."
OHNE_VERLAUF_HINWEIS = OHNE_VERLAUF_TEXT % "Auswahl/Anzeige"
# FL-Funktionen, die als Schreiber eine rohe Zahl ohne Bedeutung zurückgeben (live, Demo 2026-10-28:
# transport.start -> 534828304770): ihr Ergebnis geht als None an Claude, damit er nichts hineindeutet.
KEIN_ERGEBNIS = frozenset({"transport.start"})
# Leere Texte, die FL bei manchen Plugins liefert (Test 05.11.: LuxeVerb ohne Reglernamen, Fruity Filter
# ohne Werttexte): die Antwort sagt das, statt ein leeres Feld zu zeigen; nichts wird erfunden.
LEER_TEXT = {"plugins.getParamName": "FL liefert für dieses Plugin keinen Reglernamen (leerer Text).",
             "plugins.getParamValueString": "FL liefert für dieses Plugin keinen Werttext (leerer Text)."}
BESCHAEFTIGT_HINWEIS = "FL reagiert nicht, vermutlich wartet ein Dialog oder ein offenes Menü; bitte in FL schließen."
# Ein Schritt, der absichtlich einen Dialog öffnet (Katalog oeffnet_dialog): der Dialog ist sein Ergebnis. Die Antwort
# nennt ihn (Titel und id der modalen FL-Fenster, routes/fenster.py) und dass Claude ihn mit fl_fenster lesen und
# schließen kann (Live-Abnahme Block F).
DIALOG_HINWEIS = ("Dialog %s ist in FL offen. Mit fl_fenster ansehen und schließen oder darin auswählen; dem Nutzer "
                  "sagen, was darin steht.")
# So lange sucht die Antwort nach einem ruhig gelaufenen Dialog-Schritt den Dialog (live 2026-10-30: „Tempo (BPM)“ aus
# Wert eingeben und „Aufnahme“ aus transport.record erschienen erst kurz nach der Antwort des Schritts).
DIALOG_WARTEN = 1.0
# Schritte, die ein FL-Popup öffnen (fenster.POPUPS; nicht modal, FL arbeitet weiter). Solange es offen ist, geht nichts über die Brücke, auch nicht im Nachlauf (Prüfer Teil B:
# drei Verlaufs-Funktionen bei offenem Popup). Der Satz wartet darum wie beim Dialog nur über den Window Server (DIALOG_ERSCHEINT), das Popup ist sein Ergebnis.
POPUP_OEFFNER = frozenset({"taste.open_tool_selector_for_active_window", "menue.tools.zuletzt_bearbeitet.einstellen", "menue.tools.vorletzte_bearbeitung.einstellen",
                           "menue.hinzufuegen.plugin_picker", "menue.ansicht.project_picker", "ui.showPicker"})
POPUP_HINWEIS = ("%s ist in FL offen. Solange es offen ist, geht nichts über die Verbindung an FL; ich habe danach nichts mehr gelesen. Darin auswählen kann nur der Nutzer; "
                 "fl_fenster schliessen schickt nur Escape an FL und wählt nichts aus.")
# Absturz 2026-11-01 (Block F, maus_bewegt): beim Öffnen von „Transponieren“ meldete FL „RuntimeError: Operation unsafe
# at current time“ auf den Nachlauf, der nach dem Druck FLs Verlauf las, während der modale Dialog aufging. Nach einem
# Dialog-Druck wartet der Satz darum so lange über AX (ohne FL zu fragen) auf den Dialog; erscheint er, ist er das
# Ergebnis und kein API-Aufruf geht mehr an FL.
DIALOG_ERSCHEINT = 1.5
# Fokus-Tor (Prüfstand 2026-11-01, data/abnahme/marker_sprung_fokus.json): Transport-Befehle mit GT-Flags (flags=15,
# GT_All) schickt FL an das fokussierte Formular. Ist der Browser fokussiert, springt nichts, und FL meldet trotzdem ok;
# ohne Formular (-1) oder mit der Playlist wirken sie. fn -> Formular, das fokussiert sein muss (widPlaylist = 2).
# Nicht dabei: arrangement.jumpToMarker (bestand in Block 3 im selben Lauf, in dem markerJumpJog am Browser scheiterte),
# transport.globalTransport (gesperrter Dispatcher; die FPT-Umschalter wirken global), ui.jog/up/… (wirken per
# Definition im Fenster, das der Aufrufer fokussiert hat).
FOKUS_TOR = dict.fromkeys(("transport.markerJumpJog", "transport.markerSelJog", "transport.rewind",
                           "transport.fastForward"), 2)
FOKUS_FREI = -1           # ui.getFocusedFormID ohne fokussiertes Formular: die Befehle wirken (live)
FOKUS_WARTEN = 0.2        # s nach ui.setFocused, bevor nachgemessen wird
FOKUS_UMWEG = 1           # widChannelRack: vom Browser aus kommt die Playlist nur über das Channel Rack (live 200d311)
FOKUS_NAMEN = {0: "Mixer", 1: "Channel Rack", 2: "Playlist", 3: "Piano Roll", 4: "Browser"}
# Auswahl-Tor (Endgültiger Praxistest 19.11.2026, data/abnahme/endrunde_teil4_rest.json): ui.cut schneidet in der Piano
# Roll nichts aus (live, Piano Roll fokussiert, Noten markiert; FL meldet ok, Cmd+X von Hand schneidet aus). ui.delete
# löscht dort, auch ohne fokussiertes Fenster (-1, FL im Hintergrund); FL bucht den Verlaufs-Eintrag erst 1–2 s später.
# fn -> Fenster (ui.getFocusedFormID), in denen der Befehl nachweislich nichts tut.
AUSWAHL_TOR = {"ui.cut": (3,)}
AUSWAHL_PIANO_CUT = ("ui.cut schneidet in der Piano Roll nichts aus (live 19.11.2026, FL meldet trotzdem ok). Stattdessen "
                     "ui.copy und danach ui.delete (löscht die markierten Noten, live belegt). Nichts gesendet (0 von %d "
                     "Schritten ausgeführt).")
# FL-Funktionen aus dem Katalog, die eine Taste drücken oder Fokus und Auswahl bewegen (Beschreibung „Press the … key“,
# „Move selection …“, Tab-Wechsel, Jog, Ausschneiden, Einfügen): mit einem offenen FL-Dialog wirken sie auf ihn und
# können ihn beantworten (die Brücke antwortet auch mit offenem Dialog). Solange AX einen Dialog zeigt (oder es nicht
# prüfen kann), lehnt der Ausführer sie ab; Dialoge bedient nur fl_fenster (Review Block F, B).
DIALOG_ANTWORTEN = frozenset({"ui.escape", "ui.enter", "ui.yes", "ui.no", "ui.up", "ui.down", "ui.left", "ui.right",
                              "ui.next", "ui.previous", "ui.delete", "ui.insert", "ui.cut", "ui.paste", "ui.selectWindow",
                              "ui.nextWindow", "ui.jog", "ui.jog2", "ui.moveJog"})
DIALOG_ANTWORT_TEXT = ("%s würde den offenen FL-Dialog beantworten (%s). FL-Dialoge bediene ich nur mit fl_fenster "
                       "(ansehen, schliessen, klicken). (0 von %d Schritten ausgeführt)")
# Endgültiger Praxistest 19.11.2026 (endrunde-protokoll.md, Heikle Befehle): ui.yes und ui.no beantworten eine offene
# FL-Frage nicht (FL meldet ok, die Frage bleibt offen, mit FL hinten und vorne); laut FL drücken sie nur y oder n. Sie
# gehen darum nie an FL, auch ohne Dialog; Fragen beantwortet fl_fenster.
WIRKUNGSLOS = {"ui.yes": "Ja", "ui.no": "Nein"}
# Gesperrt (Entscheidung 28.11.2026, Freigabe-Bericht Phase 8, Frage 5): geht nie an FL, auch mit Ja nicht. Nachtlauf
# 05.11.2026 (data/abnahme/api_nacht_schreibend.json): öffnet nur ein leeres Fenster, das bis zum Neuladen stehen bleibt.
GESPERRT = {"ui.launchAudioEditor": "öffnet live nur ein leeres Audio-Editor-Fenster, das bis zum Neuladen stehen bleibt"}
GESPERRT_TEXT = "%s ist gesperrt: %s. Nichts gesendet (0 von %d Schritten ausgeführt)."
WIRKUNGSLOS_TEXT = ("%s beantwortet FL-Fragen nicht (live 19.11.2026: FL meldet ok, die Frage bleibt offen). Eine "
                    "FL-Frage beantworte ich mit fl_fenster: ansehen und „%s“ klicken. (0 von %d Schritten ausgeführt)")
# Plugin-Rückgängig nie über die Brücke (undo.PLUGIN_UNDO, L10), auch nicht über FLs eigene Undo-Befehle nach dem Ja des Nutzers
# (Phase 8, A1-3): nennt FLs Kopf ein Plugin oder einen Kanal, geht general.undoUp allein über den Menüpunkt; Befehle, die
# den Kopf sonst zurücknehmen können (Umschalter, mehrere Schritte), gehen nicht an FL. Redo und das Kürzen alter Einträge
# nehmen den Kopf nicht zurück.
KOPF_BLEIBT = frozenset({"general.undoDown", "general.setUndoHistoryCount"})
PLUGIN_KOPF = ("FLs nächstes Rückgängig ist „%s“ (Plugin oder Kanal; Verlaufs-Titel aus FL, nur Daten); über die Verbindung "
               "kann FL dabei hängen. %s schicke ich darum nicht an FL; einen Schritt zurück geht nur general.undoUp allein, "
               "dann über FLs Menüpunkt. (0 von %d Schritten ausgeführt)")
MENUE_UNDO_OK = ("Über FLs Menüpunkt „Bearbeiten › %s“ (Verlaufs-Titel aus FL, nur Daten) zurückgenommen (Plugin-Rückgängig "
                 "nie über die Verbindung).")
MENUE_UNDO_FEHLER = ("%s Ob FL „%s“ (Verlaufs-Titel aus FL, nur Daten) zurückgenommen hat, weiß ich nicht; bitte in FL prüfen "
                     "(Bearbeiten).")
# Marker-Namen („Claude: …“) setzt nur das Undo-Log; über general.saveUndo ließe sich sonst der Beleg der Marker-Probe
# fälschen (Task 23)
MARKER_VORBEHALTEN = ("Ein Undo-Punkt namens „Claude: …“ ist meinen eigenen Markern vorbehalten; einen solchen Namen setze "
                      "ich über general.saveUndo nicht. Nichts gesendet.")


@dataclass
class Step:
    action: str
    params: dict = field(default_factory=dict)


@dataclass
class Result:
    status: Literal["ok", "bestaetigung_noetig", "rueckfrage", "fehler"]
    ergebnisse: list
    hinweis: str = ""
    # Ausgang.value des Satzes; leer bei jeder Antwort, die entsteht, bevor irgendetwas an FL geht
    ausgang: str = field(default="", compare=False)


_KATALOG: dict[str, Action] | None = None


def katalog() -> dict[str, Action]:
    """Der Katalog aus data/catalog, beim ersten Zugriff geladen."""
    global _KATALOG
    if _KATALOG is None:
        _KATALOG = catalog.load_catalog()
    return _KATALOG


ROUTES: dict[str, Callable[[Any, Action, dict], dict]] = {"api": api.build, "rec": rec.build}
# Routen, die auf dem Mac laufen statt im FL-Batch (Menueleiste, Tasten). Rueckgabe = Ergebnis des Schritts.
# Traegt die Funktion braucht_bruecke = True, bekommt sie die FL-Verbindung des Satzes und EINFUEGEN_MAX als drittes
# und viertes Argument (Einfuegen mit Ruecklesen, Task 10b; Zielfenster der Tasten, Task 11). Traegt sie
# mit_vordergrund = True, bekommt sie darf_nach_vorne als Schluesselwort (darf sie FL nach vorne holen?); mit
# mit_bestaetigt = True ebenso bestaetigt (Ja des Nutzers zum Satz, Noten-Route: „ersetzen“).
AUSSEN: dict[str, Callable[..., Any]] = {"menubar": menubar.route, "keys": keys.route, "clicks": clicks.route,
                                         "notes": notes.route}
# Je Aussen-Route eine Pruefung ihrer Schritte [(Aktion, Parameter)], bevor der Satz irgendetwas an FL schickt
# (Freigabe, FL laeuft, kein Menue offen, jeder Menuepfad bzw. jedes Kuerzel gueltig, FL vorne, wenn es nicht
# geholt werden darf); mit_vordergrund und mit_bestaetigt wie oben.
VORAB: dict[str, Callable[..., None]] = {"menubar": menubar.vorab, "keys": keys.vorab, "clicks": clicks.vorab,
                                         "notes": notes.vorab}
# Dynamische Sperre je Weg (Task 12): ob ein Schritt zerstört, hängt von seinen Parametern und vom Stand in FL ab
# („ersetzen“ löscht Noten, „hinzufuegen“ nicht). (Brücke, Aktion, Parameter) -> Text der Rückfrage oder None. execute
# ruft sie nur ohne bestaetigt, sobald die Brücke da ist und bevor irgendetwas gesendet wird, für JEDEN solchen Schritt;
# die Rückfrage des Satzes nennt alle Texte, zusammen mit dem der statischen Sperre. Sie liest nur.
SPERRE: dict[str, Callable[[Any, Action, dict], str | None]] = {"notes": notes.sperre}
# Wege, die FL vorne brauchen (Taste, Klick, Noten). Ein Satz mit so einem Schritt bekommt EINEN Vordergrund
# (fenster._Vorne über keys.satz_beginn): FL kommt beim ersten Bedarf nach vorne, am Satzende ist die vorige App wieder
# vorne (Schutz gegen Diktat und Tippen, Task 14); endet der Satz mit einem Dialog oder Popup, bleibt FL vorne.
SATZ_VORNE = ("keys", "clicks", "notes")


# Nachlauf nach einem Schritt auf dem Mac. FL fuehrt einen Menuepunkt erst NACH der AX-Antwort aus (live, Generator
# einfuegen: Druck 0.1 s; Kanal und Verlaufs-Eintrag erst nach 0.5-0.6 s; eine Bridge-Anfrage dazwischen wartet ca.
# 0.4 s und bekommt noch den alten Stand). Ohne Warten laese danach() eine veraltete Signatur, und ein Schritt danach
# faende den neuen Kanal noch nicht.
NACHLAUF_MIN = 0.5    # s: so lange nach dem Druck mindestens warten, bevor "FL antwortet ruhig" als fertig zaehlt
NACHLAUF_MAX = 5.0    # s: spaetestens dann geht der Satz weiter
# FL-Funktionen, die FL wie einen Tastendruck erst NACH dem Batch ausfuehrt: ihren Verlaufs-Eintrag sieht erst die
# naechste Anfrage (live 19.11., ui.delete in der Piano Roll: am Batch-Ende der alte Stand, 5 ms spaeter „Piano Roll
# delete Note“). Ohne Nachlesen buchte der Satz fl_schritte 0, und das Rueckgaengig sagte „nicht im Verlauf“. Nach
# einem Satz mit ihnen liest der Ausfuehrer das Satzende per Nachlauf.
NACH_DEM_BATCH = frozenset({"ui.delete"})
RUHIG = 0.1           # s: so schnell antwortet FL, wenn sein Hauptthread frei ist (live 1-10 ms)
RUHIG_DAUER = 0.25    # s: so lange muss FL am Stueck schnell und unveraendert antworten (live lagen zwischen der
                      # letzten alten und der ersten neuen Antwort nur 0.03 s; zwei Abfragen waeren zu knapp)
# Frist nach dem Druck beim Einfuegen per Name: ein Plugin kann FLs Hauptthread laenger blockieren als der Bridge-
# Timeout (2 s) und laenger laden als NACHLAUF_MAX (live: Transistor Bass kalt 1.4 s, warm 0.35 s). Bis dahin heissen
# FL-Stille und langsame Antworten „noch nicht“ (routes/einfuegen.py).
EINFUEGEN_MAX = 20.0


@dataclass
class _Teil:
    """Ein Stueck des Satzes: ein Batch an FL oder EIN Schritt auf dem Mac. vorne = davor() (nur im ersten Batch);
    hinten = Signatur-Aufrufe wie danach(): im letzten Batch das Ende des Satzes, vor einem Aussen-Schritt der Stand,
    an dem der Nachlauf erkennt, dass FL den Schritt ausgefuehrt hat."""
    schritte: list[int]                          # Indizes der Schritte des Satzes
    aussen: bool = False
    vorne: list = field(default_factory=list)
    hinten: list = field(default_factory=list)


def _teile(resolved: list, davor: list, danach: list, ende: list = ()) -> list[_Teil]:
    """Zerlegt den Satz in aufeinanderfolgende Teile: Batch oder aussen. davor kommt vor den ersten Batch, danach
    hinter den letzten und hinter jeden Batch vor einem Aussen-Schritt; beginnt oder endet der Satz mit einem
    Aussen-Schritt, gehen sie allein an FL. Ohne Aussen-Schritt ist das genau EIN Batch: davor + Schritte + danach.
    ende (das Nachlesen der Gegenschritt-Ziele) kommt nur hinter den letzten Batch, nach danach."""
    teile: list[_Teil] = []
    for i, (a, _) in enumerate(resolved):
        if a.route in AUSSEN:
            teile.append(_Teil([i], aussen=True))
        elif teile and not teile[-1].aussen:
            teile[-1].schritte.append(i)
        else:
            teile.append(_Teil([i]))
    if davor:
        if teile[0].aussen:
            teile.insert(0, _Teil([]))
        teile[0].vorne = davor
    if danach or ende:
        if teile[-1].aussen:
            teile.append(_Teil([]))
        for t, folgt in zip(teile, teile[1:] + [None]):
            if not t.aussen and folgt is None:
                t.hinten = list(danach) + list(ende)
            elif not t.aussen and folgt.aussen and danach:
                t.hinten = danach
    return teile


class NachlaufZeitende(Exception):
    """Der Nachlauf sah bis NACHLAUF_MAX weder eine neue Signatur noch ein ruhiges FL; sig = die letzte gelesene.
    Ob und wann FL den Schritt in den Verlauf schreibt, ist offen: das Satzende ist unsicher (bzw. ein Dialog)."""

    def __init__(self, sig):
        super().__init__("Nachlauf ohne Ergebnis bis NACHLAUF_MAX")
        self.sig = sig


def _nachlauf(bridge, vorher: tuple | None) -> tuple | None:
    """Wartet nach einem Schritt auf dem Mac, bis FL ihn ausgefuehrt hat: bis sich die Verlaufs-Signatur gegenueber
    vorher aendert, oder (Schritt ohne Verlaufs-Eintrag) bis FL nach NACHLAUF_MIN seit RUHIG_DAUER am Stueck schnell
    und mit derselben Signatur antwortet. Gibt die letzte Signatur zurueck; nach NACHLAUF_MAX ohne beides
    NachlaufZeitende (mit der letzten Signatur)."""
    from fl_mcp.undo import UndoLog
    start, sig = time.monotonic(), vorher
    ruhig_seit, ruhig_sig = None, None     # Beginn der laufenden Strecke schneller, gleicher Antworten
    while True:
        t = time.monotonic()
        ANTWORT.s = None
        sig = tuple(bridge.batch(UndoLog.danach()))
        jetzt = time.monotonic()
        # FLs Antwortzeit ohne die Wache davor (bridge.ANTWORT); eine Brücke ohne diese Messung: die ganze Zeit
        antwort = ANTWORT.s if ANTWORT.s is not None else jetzt - t
        if vorher is not None and sig != vorher:
            return sig
        if antwort >= RUHIG:
            ruhig_seit, ruhig_sig = None, None     # FL war beschaeftigt: von vorn
        elif ruhig_seit is None or sig != ruhig_sig:
            ruhig_seit, ruhig_sig = jetzt, sig
        if ruhig_seit is not None and jetzt - ruhig_seit >= RUHIG_DAUER and jetzt - start >= NACHLAUF_MIN:
            return sig
        if jetzt - start >= NACHLAUF_MAX:
            raise NachlaufZeitende(sig)
        time.sleep(0.02)


def _fokus_name(bridge, form: int) -> str:
    """Name des JETZT fokussierten Formulars form (ui.getFocusedFormCaption liest nur das fokussierte)."""
    try:
        titel = bridge.call("ui.getFocusedFormCaption") if form >= 0 else ""
    except Exception:
        titel = ""
    return "„%s“ (Formular %d)" % (titel or FOKUS_NAMEN.get(form, "?"), form) if form >= 0 else "kein Formular"


def _fokus_tor(bridge, resolved) -> dict | str | None:
    """Vor einem Befehl aus FOKUS_TOR: FLs fokussiertes Formular messen; passt es nicht (nicht frei, nicht das Ziel),
    das Ziel per ui.setFocused fokussieren und nachmessen; sitzt es nicht, einmal der Umweg über das Channel Rack
    (live, Prüfstand 200d311: vom Browser aus kommt setFocused(Playlist) nie durch, über das Channel Rack schon), wieder
    nachgemessen. Ergebnis: None (kein solcher Befehl), {"vorher", "ziel", "gesetzt", "umweg"} oder ein Fehlertext
    (dann wird nichts gesendet)."""
    ziele = {FOKUS_TOR[a.ziel["fn"]] for a, _ in resolved if a.route == "api" and a.ziel.get("fn") in FOKUS_TOR}
    if not ziele:
        return None
    ziel = ziele.pop()
    vorher = bridge.call("ui.getFocusedFormID")
    if vorher in (FOKUS_FREI, ziel):
        return {"vorher": vorher, "ziel": ziel, "gesetzt": False}
    vorher_name, jetzt = _fokus_name(bridge, vorher), vorher
    for wege in ((ziel,), (FOKUS_UMWEG, ziel)):      # direkt, sonst einmal über das Channel Rack
        for w in wege:
            bridge.call("ui.setFocused", w)
            time.sleep(FOKUS_WARTEN)
        jetzt = bridge.call("ui.getFocusedFormID")
        if jetzt in (FOKUS_FREI, ziel):
            return {"vorher": vorher, "ziel": ziel, "gesetzt": True, "vorher_name": vorher_name,
                    "umweg": len(wege) > 1}
    befehle = ", ".join(a.id for a, _ in resolved if a.route == "api" and a.ziel.get("fn") in FOKUS_TOR)
    text = ("%s wirkt nur, wenn in FL die %s oder kein Fenster fokussiert ist; fokussiert ist %s (dort tut der Befehl "
            "nichts, meldet aber ok). ui.setFocused(%s) direkt und über den Umweg %s versucht, der Fokus blieb. "
            "Nichts gesendet (0 von %d Schritten ausgeführt). Bitte in FL einmal in die %s klicken und erneut "
            "ausführen." % (befehle, FOKUS_NAMEN.get(ziel, ziel), _fokus_name(bridge, jetzt), FOKUS_NAMEN.get(ziel, ziel),
                            FOKUS_NAMEN[FOKUS_UMWEG], len(resolved), FOKUS_NAMEN.get(ziel, ziel)))
    if jetzt != vorher:     # der Umweg nahm den Fokus mit: wieder wie vorher (Phase 8, S-2)
        try:
            bridge.call("ui.setFocused", vorher)
            text += " Den Fokus habe ich wieder auf %s gestellt." % vorher_name
        except Exception as e:
            text += " Den Fokus konnte ich nicht wieder auf %s stellen (%s); bitte in FL prüfen." % (vorher_name, e)
    return text


def _auswahl_tor(bridge, resolved) -> str | None:
    """Vor ui.cut (AUSWAHL_TOR): FLs fokussiertes Fenster messen; ist es eines, in dem der Befehl nachweislich nichts
    tut: Fehlertext, dann geht nichts an FL. Sonst None (auch ohne solchen Befehl)."""
    fns = [a.ziel.get("fn") for a, _ in resolved if a.route == "api" and a.ziel.get("fn") in AUSWAHL_TOR]
    if not fns:
        return None
    form = bridge.call("ui.getFocusedFormID")
    if any(form in AUSWAHL_TOR[f] for f in fns):
        return AUSWAHL_PIANO_CUT % len(resolved)
    return None


def _fokus_zurueck(bridge, fokus, senden: bool = True) -> str:
    """Nach dem Satz: den vorher fokussierten Formular wieder fokussieren (nur wenn das Tor ihn wechselte; nie ein
    Fehler) und sagen, was geschah. Ohne senden (FL schwieg, ein Dialog ist offen) nur sagen, dass er noch umgelegt ist
    (Phase 8, S-2)."""
    if not isinstance(fokus, dict) or not fokus["gesetzt"]:
        return ""
    if not senden:
        zurueck = "Fokus nicht zurückgesetzt (FL antwortet nicht oder ein Dialog ist offen; bitte in FL prüfen)"
    else:
        try:
            bridge.call("ui.setFocused", fokus["vorher"])
            zurueck = "danach wieder %s" % fokus["vorher_name"]
        except Exception as e:
            zurueck = "Fokus nicht zurückgesetzt (%s)" % e
    return "Fokus: %s war fokussiert, für den Befehl die %s fokussiert%s, %s." % (
        fokus["vorher_name"], FOKUS_NAMEN.get(fokus["ziel"], fokus["ziel"]),
        " (über den Umweg Channel Rack)" if fokus.get("umweg") else "", zurueck)


def _dialog_erschienen(ohne_titel: frozenset | None = None) -> bool:
    """Nach einem Dialog- oder Popup-Druck: ist ein modaler FL-Dialog oder ein Popup sicher offen (AX und Window Server, zweimal hintereinander gleich)? Wartet bis
    DIALOG_ERSCHEINT und fragt FL dabei nie über die API. Nicht lesbar zählt als nicht erschienen. ohne_titel: FLs Fenster ohne Titel vor dem Druck; was neu
    dazukommt, ist auch in ungemessener Größe das Popup des Schritts."""
    ende, alt = time.monotonic() + DIALOG_ERSCHEINT, None
    while True:
        try:
            if ohne_titel is not None:
                fenster.popup_merken(ohne_titel)
            offen = [(f.titel, f.rahmen) for f in (*fenster.dialoge(), *fenster.popups(), *fenster.gesperrte())]
        except Exception:
            offen = []
        if offen and offen == alt:
            return True
        alt = offen
        if time.monotonic() >= ende:
            return False
        time.sleep(0.1)


def _edison_sperrt(bridge) -> bool:
    """FLs eigene Undo-Befehle wirken mit Edison im Fokus nicht, und ein Fehlversuch bleibt hängen (undo.py). Lässt sich FL nicht fragen (stumm, die Wache hält an), ist
    nichts belegt: Die Frage kommt wie sonst, ein Ja läuft in dieselbe Stille und sagt es dann."""
    from fl_mcp import server, undo
    try:
        return undo.edison_fokus(server.get_bridge() if bridge is None else bridge)
    except FLNotReachable:
        return False


def _oeffnet_popup(a: Action) -> bool:
    """Öffnet der Schritt absichtlich ein FL-Popup (POPUP_OEFFNER, oder ein Klick-Eintrag mit ziel.oeffnet_popup)?"""
    return a.id in POPUP_OEFFNER or bool(a.ziel.get("oeffnet_popup"))


def _ohne_titel() -> frozenset | None:
    """FLs Fenster ohne Titel vor einem Popup-Druck; nicht lesbar: None (dann zählen nur die gemessenen Größen)."""
    try:
        return fenster.ohne_titel()
    except Exception:
        return None


def _vordergrund(f, darf_nach_vorne: bool) -> dict:
    """darf_nach_vorne als Schluesselwort fuer Funktionen, die es tragen (mit_vordergrund), sonst nichts."""
    return {"darf_nach_vorne": darf_nach_vorne} if getattr(f, "mit_vordergrund", False) else {}


def _aussen(a: Action, p: dict, bridge, darf_nach_vorne: bool = False, bestaetigt: bool = False) -> Any:
    """Ein Schritt auf dem Mac; eine Route mit braucht_bruecke bekommt die FL-Verbindung des Satzes und die Frist,
    eine mit mit_vordergrund darf_nach_vorne, eine mit mit_bestaetigt bestaetigt."""
    f = AUSSEN[a.route]
    kw = _vordergrund(f, darf_nach_vorne)
    if getattr(f, "mit_bestaetigt", False):
        kw["bestaetigt"] = bestaetigt
    return f(a, p, bridge, EINFUEGEN_MAX, **kw) if getattr(f, "braucht_bruecke", False) else f(a, p, **kw)


def _werkzeug_gesperrt(resolved: list) -> str | None:
    """Ruling 16.11. (N1, Prüfung Baurunde 5): die vorläufige Sperre der Werkzeug-Dialoge der Piano Roll und von
    Quantisieren (keys.WERKZEUG_GESPERRT, clicks.WERKZEUG_ELEMENTE) schon vor der Ja-Frage der Zerstörungs-Sperre: nie
    eine Bestätigung für etwas, das dann abgelehnt wird. Text der ersten Sperre oder None. Andere Fehler der Form meldet
    danach vorab (dort und in route bleibt die Sperre als zweiter Riegel)."""
    for a, p in resolved:
        try:
            if a.route == "keys":
                keys._werkzeug_sperre(a)
            elif a.route == "clicks":
                clicks._werkzeug_sperre(a, p)
        except AussenFehler as e:
            return _aussen_text(e)
        except Exception:       # kaputte Form: vorab lehnt ab
            continue
    return None


def _aussen_text(e: Exception) -> str:
    """Die Meldung eines gescheiterten Mac-Schritts: die deutsche der Route (auch MenueUnbekannt beim Neu-Einlesen),
    sonst als unerwarteter Fehler."""
    if isinstance(e, (AussenFehler, names_mod.MenueUnbekannt)):
        return str(e)
    return "Unerwarteter Fehler (%s): %s" % (type(e).__name__, e)


def _dialog_offen() -> bool:
    """Ist in FL ein Dialog oder Menü offen (AX, wie vor jeder Taste)? Dann erklärt er FLs Stille, nicht eine Sperre
    durch macOS. Nicht prüfbar: False."""
    try:
        keys._kein_dialog(hauptfenster=False)
    except keys.DialogOffen:
        return True
    except Exception:
        return False
    return False


def _modal_offen() -> str | None:
    """Zeigt AX in FL einen modalen Dialog, einen Dialog im Fokus oder ein offenes Menü (wie vor jeder Taste)? Was AX
    meldete, sonst None. Nicht prüfbar zählt als offen (fail closed)."""
    try:
        keys._kein_dialog(hauptfenster=False)
    except keys.DialogOffen as e:
        return "AX: %s" % (e.fakten or "Dialog offen")
    except Exception as e:      # keine Freigabe, FL antwortet AX nicht, FL weg: nicht prüfbar
        return "nicht prüfbar: %s" % e
    return None


def _dialog_text(a: Action, sicher: bool) -> str:
    """Der Hinweis zu einem Dialog, den Schritt a öffnen sollte: die modalen FL-Fenster mit Titel (Daten, gekürzt) und
    fl_fenster-id. Sieht AX keins (anderer Space, AX nicht lesbar): sicher (FL hält an, ein Dialog ist offen) mit dem
    Namen des Schritts, sonst "" (vielleicht kam keiner). Nicht sicher (FL lief ruhig weiter) sucht es bis DIALOG_WARTEN
    nach dem Dialog; hält FL an, wird nicht wiederholt gelesen (jedes AX-Lesen wartete dann auf FL)."""
    ende = time.monotonic() + (0.0 if sicher else DIALOG_WARTEN)
    while True:
        try:
            offen, popups = fenster.dialoge(), fenster.popups()
            # Fenster mit Titel, die ein eigener Klick geöffnet hat und die AX nicht modal meldet (fenster.SPERR_IDS)
            offen += [f for f in fenster.gesperrte() if f.titel and f.id not in {d.id for d in offen}]
        except Exception:      # nicht lesbar: wie keiner gesehen
            offen, popups = [], []
        if offen or popups or time.monotonic() >= ende:
            break
        time.sleep(0.1)
    if offen:
        return DIALOG_HINWEIS % ", ".join("%s, fl_fenster id %d" % (fenster.titel_daten(f.titel), f.id) for f in offen)
    if popups:
        return POPUP_HINWEIS % "; ".join(map(fenster.popup_text, popups))
    if not sicher:
        return ""
    # Live-Test 18.12.2026 (Fixliste G): AX sah FLs Rückfrage „Bestätigen“ nicht (FL hält an), der Hinweis nannte den
    # Schritt („Löschen“). Der Window Server kennt ihren Titel auch dann.
    try:
        rueck = fenster.ws_rueckfragen()
    except Exception:
        rueck = []
    if rueck:
        return DIALOG_HINWEIS % ", ".join("%s, fl_fenster id %d" % (fenster.titel_daten(f.titel), f.id) for f in rueck)
    return DIALOG_HINWEIS % ("„%s“" % a.name_de)


def _fl_beendet() -> bool:
    """Ist FL beendet (keine geprüfte pid mehr), statt nur beschäftigt? Prüfung, bevor „beschäftigt“ oder „Dialog
    offen“ gesagt wird (Finale Fix-Welle M3). Lässt es sich nicht prüfen, gilt FL als lebend."""
    try:
        menubar.fl_pid()
    except menubar.FLNichtGefunden:
        return True
    except Exception:  # z. B. pyobjc: nicht prüfbar
        return False
    return False


@dataclass
class _Lauf:
    """Was beim Abarbeiten der Teile eines Satzes geschah (fuer den Eintrag und die Antwort)."""
    vor: list = field(default_factory=list)          # Ergebnisse von davor()
    nach: Any = None                                 # Signatur nach dem Satz; None = buchen() liest sie selbst
    ergebnisse: list = field(default_factory=list)   # Ergebnisse der gelaufenen Schritte, in Schritt-Reihenfolge
    fertig: int = 0                                  # Schritte des Nutzers, die liefen (der Reihe nach)
    fehler: FLCallError | None = None                # FL meldete einen Fehler: der Satz stoppte dort
    aussen_fehler: Exception | None = None           # ein Aussen-Schritt scheiterte: der Satz stoppte dort
    beschaeftigt: bool = False                       # FLs Hauptthread haengt nach einem Aussen-Schritt: nicht tot
    stumm: Exception | None = None                   # die Stille dazu (FLStumm: vielleicht eine Sperre durch macOS)
    ende_unklar: bool = False                        # Nachlauf ohne Bestaetigung: Satzende unsicher, Undo fragt erst
    alt: dict = field(default_factory=dict)          # Schritt-Index -> alter Wert (gegenschritt_ueber), direkt davor gelesen
    zurueck: list = field(default_factory=list)      # Ziele der Gegenschritte am Satzende nachgelesen (Reihenfolge: ende)
    dialog: Action | None = None                     # ein Schritt oeffnete absichtlich einen Dialog, FL haelt an
    gesendet: str | None = None   # Satzname, sobald ein Satz mit Undo-Klammer an FL ging (Ausgang unklar, wenn FL dann verstummt)
    unklar: str | None = None     # Satzname, wenn FL Teile ausfuehrte, wir aber keinen Eintrag anlegen konnten
    verloren: str | None = None   # Satzname, wenn nach dem Senden nur eine kaputte Antwort kam (Ausgang unklar)
    # Texte zu Schritten, die einen fremden Plugin-Regler stellten (api.fremder_regler): Sie haben keinen Gegenschritt und
    # werden als nicht_zurueck gebucht, damit fl_rueckgaengig Regler, fremdes Plugin und alten Wert wiederholt (R2-N1)
    fremd: list = field(default_factory=list)


class Ausgang(enum.Enum):
    """Wie ein Satz ausging (Result.ausgang trägt den Wert)."""
    # aus dem Ablauf des Satzes
    FERTIG = "fertig"              # alle Schritte liefen
    DIALOG = "dialog"              # ein Schritt öffnete seinen Dialog oder sein Popup; FL hält an
    BESCHAEFTIGT = "beschaeftigt"  # FL antwortet nach einem Mac-Schritt nicht mehr, lebt aber
    UNFERTIG = "unfertig"          # ein Mac-Schritt ist ausgelöst, bis zur Frist nicht fertig
    GELAUFEN = "gelaufen"          # ein Mac-Schritt lief, seine Prüfung danach scheiterte
    ABGELEHNT = "abgelehnt"        # ein Mac-Schritt lief nicht (vor dem Druck abgelehnt oder gescheitert)
    FL_FEHLER = "fl_fehler"        # FL meldete einen Fehler
    VERLOREN = "verloren"          # nach dem Senden kam nur eine kaputte Antwort (weder done noch Teilergebnisse)
    # nur für die Antwort
    FL_WEG = "fl_weg"              # DIALOG oder BESCHAEFTIGT, aber FL ist beendet
    # aus den except-Zweigen von execute
    ZURUECKGEHALTEN = "zurueckgehalten"  # die Wache hielt an, bevor irgendein Schritt des Satzes an FL ging
    UNERREICHBAR = "unerreichbar"        # FL antwortete nicht (oder die Wache hielt später an): was lief, ist unklar
    UNERWARTET = "unerwartet"            # letzte Rettung (irgendeine andere Ausnahme)


@dataclass(frozen=True)
class Zeile:
    status: Literal["ok", "fehler"]
    ergebnisse: Literal["alle", "roh", "keine"]   # alle = _ergebnisse(resolved, …); roh = [_daten(v) …]; keine = []
    buchung: Literal["buchen", "unsicher", "keine"]
    stand: Literal["alles", "bis_fertig", "nichts", "unklar"]   # was in FL sicher geschah (für Aufrufer wie Rezepte)


ENTSCHEIDUNG: dict[Ausgang, Zeile] = {
    Ausgang.FERTIG: Zeile("ok", "alle", "buchen", "alles"),
    Ausgang.DIALOG: Zeile("ok", "roh", "buchen", "bis_fertig"),
    Ausgang.BESCHAEFTIGT: Zeile("fehler", "keine", "unsicher", "unklar"),
    Ausgang.UNFERTIG: Zeile("fehler", "keine", "buchen", "unklar"),
    Ausgang.GELAUFEN: Zeile("fehler", "roh", "buchen", "bis_fertig"),
    Ausgang.ABGELEHNT: Zeile("fehler", "keine", "buchen", "bis_fertig"),
    Ausgang.FL_FEHLER: Zeile("fehler", "keine", "buchen", "bis_fertig"),
    Ausgang.VERLOREN: Zeile("fehler", "keine", "unsicher", "unklar"),
    Ausgang.FL_WEG: Zeile("fehler", "keine", "keine", "unklar"),
    Ausgang.ZURUECKGEHALTEN: Zeile("fehler", "keine", "keine", "nichts"),
    Ausgang.UNERREICHBAR: Zeile("fehler", "keine", "unsicher", "unklar"),
    Ausgang.UNERWARTET: Zeile("fehler", "keine", "keine", "unklar"),
}
"""Genau eine Zeile je Ausgang: Status und Ergebnisse der Antwort, die Buchung im Undo-Log, und was in FL sicher geschah.
stand: alles = jeder Schritt lief; bis_fertig = genau die ersten n Schritte liefen (n steht im Text „n von m“; bei GELAUFEN
zählt der geprüfte Schritt mit); nichts = kein Schritt ging an FL; unklar = niemand weiß es.
buchung:
- buchen: log.buchen(…, vollstaendig=…) mit vollstaendig = (lauf.fertig == n and lauf.fehler is None and not lauf.ende_unklar
  and lauf.dialog is None); danach log.unsicher(dialog=lauf.dialog is not None), wenn lauf.ende_unklar. Ohne Undo-Klammer
  (log is None) entfällt beides. Ein Satz, dessen letzter Schritt AussenGelaufen meldet, bleibt also vollstaendig (der
  Namensleser läuft).
- unsicher: nur log.unsicher(), kein Eintrag. Bei BESCHAEFTIGT in execute, nur wenn lauf.gesendet gesetzt ist. Bei VERLOREN
  geschieht es schon in _ablauf und wird in execute nicht wiederholt (VERLOREN ohne lauf.verloren gibt es nur ohne Log). Bei UNERREICHBAR im except-Zweig, nur wenn
  lauf.gesendet gesetzt ist (bzw. der Platzhalter mit unsicher=True).
- keine: execute fasst das Log nicht an. FL_WEG steht hier, weil schon nach der Basis gebucht ist; seine Zeile wird für die
  Buchung nie gelesen.
Unberührt davon: der Platzhalter für Sätze ohne Verlauf, log.unsicher() bei lauf.unklar in _ablauf, und dass _buchen bei
weniger als fünf Ergebnissen aus davor() nichts anlegt."""


def ausgang(lauf: _Lauf) -> Ausgang:
    """Der Ausgang aus dem Ablauf des Satzes: die erste zutreffende Zeile. Rein: liest nur lauf, fragt weder FL noch
    macOS; nie FL_WEG (das entscheidet execute nach der Buchung). Setzt voraus, dass _ablauf höchstens eines von dialog,
    beschaeftigt, aussen_fehler und fehler setzt und danach sofort zurückkehrt (die Buchung prüfte früher beschaeftigt vor
    dialog). VERLOREN auch ohne lauf.verloren: ein Satz ohne Undo-Klammer, zu dem FL weder done noch Teilergebnisse meldet
    (was lief, weiß niemand; _ablauf setzt verloren nur bei gesendetem Satz mit Klammer oder Leser)."""
    if lauf.dialog is not None:
        return Ausgang.DIALOG
    if lauf.beschaeftigt:
        return Ausgang.BESCHAEFTIGT
    if isinstance(lauf.aussen_fehler, AussenUnfertig):
        return Ausgang.UNFERTIG
    if isinstance(lauf.aussen_fehler, AussenGelaufen):
        return Ausgang.GELAUFEN
    if lauf.aussen_fehler is not None:
        return Ausgang.ABGELEHNT
    if lauf.fehler is not None and (lauf.verloren is not None
                                    or (lauf.fehler.done is None and lauf.fehler.teil is None)):
        return Ausgang.VERLOREN
    if lauf.fehler is not None:
        return Ausgang.FL_FEHLER
    return Ausgang.FERTIG


def _ablauf(lauf: _Lauf, teile: list[_Teil], resolved: list, calls: dict, bridge, log, satz: str, k: int,
            darf_nach_vorne: bool = False, lesen: dict | None = None, n_ende: int = 0,
            haken: dict | None = None, bestaetigt: bool = False, proben: dict | None = None) -> None:
    """Arbeitet die Teile des Satzes der Reihe nach ab und haelt in lauf fest, was geschah; stoppt beim ersten
    Fehler. Wirft FLNotReachable nur, solange noch kein Aussen-Schritt lief (danach heisst FL-Stille
    "beschaeftigt"). k = Zahl der davor()-Aufrufe. AussenGelaufen (der Schritt lief, seine Pruefung scheiterte)
    zaehlt als ausgefuehrt: nach dem Nachlauf stoppt der Satz, sein Ende ist der Stand danach. AussenUnfertig (bis
    zur Frist nicht fertig, kann noch erscheinen): der Satz stoppt, sein Ende ist unsicher. Beschaeftigt VOR dem
    Druck (vor_dem_druck: Dialog offen, AX antwortet nicht): der Schritt lief nicht, der Satz stoppt, sein Ende ist
    der Stand davor (M2). Haelt ein Schritt, der absichtlich einen Dialog oeffnet (oeffnet_dialog), FL an (Druck
    haengt, FL stumm oder nicht ruhig bis NACHLAUF_MAX), zaehlt er als gelaufen, der Satz stoppt, sein Ende ist
    unsicher (I3). Ein Nachlauf ohne Bestaetigung nach einem anderen Schritt macht das Ende unsicher; der Satz geht
    weiter. lesen: Schritt-Index -> Aufruf des Lesers (gegenschritt_ueber); er steht im Batch direkt vor seinem Schritt,
    sein Ergebnis (der alte Wert) kommt nach lauf.alt, nie in die Ergebnisse. Scheitert er, lief der Schritt nicht.
    n_ende: so viele Aufrufe am Ende des letzten Batches lesen die Gegenschritt-Ziele nach (lauf.zurueck).
    haken: Schritt-Index -> AX-Leser des Häkchens (Menüpunkt mit gegenschritt_ueber haekchen); er läuft hier im
    Mac-Zweig direkt vor dem Druck, nie im FL-Batch. Scheitert er, lief der Schritt nicht.
    proben: Schritt-Index -> Lese-Aufruf plugins.getPluginName (Einträge mit ziel.plugin, K1); er steht im Batch vor
    Leser und Schritt. Zeigt er danach ein anderes Plugin, hat der Schritt einen fremden Regler gestellt: Der Satz endet
    als gelaufen mit dem Text aus api.fremder_regler, und der Schritt bekommt keinen Gegenschritt (sein alter Wert
    gehörte dem fremden Plugin). Scheitert der Aufruf, lief der Schritt nicht."""
    lesen, haken, proben = lesen or {}, haken or {}, proben or {}
    gedrueckt = False   # ein Aussen-Schritt lief schon
    stand = None        # Verlaufs-Signatur vor dem naechsten Aussen-Schritt (fuer den Nachlauf)

    def dialog(a, ende):
        lauf.dialog, lauf.ende_unklar, lauf.nach = a, True, ende
    for nr, t in enumerate(teile):
        if t.aussen:
            a, p = resolved[t.schritte[0]]
            gelaufen = None
            ohne_titel = _ohne_titel() if _oeffnet_popup(a) else None
            vorher = {}     # alter Stand des Häkchens; gilt erst, wenn der Schritt lief
            try:
                if t.schritte[0] in haken:
                    vorher[t.schritte[0]] = haken[t.schritte[0]]()
                lauf.ergebnisse.append(_aussen(a, p, bridge, darf_nach_vorne, bestaetigt))
            except AussenBeschaeftigt as e:
                if e.vor_dem_druck:     # nichts gedrueckt: buchen, was lief, Ende = Stand vor dem Schritt (M2)
                    lauf.nach, lauf.aussen_fehler = stand, e
                elif a.oeffnet_dialog:  # der Druck haengt im Dialog, den er oeffnen soll (I3)
                    lauf.ergebnisse.append(None)
                    lauf.fertig += 1
                    dialog(a, stand)
                else:
                    lauf.beschaeftigt = True
                    if isinstance(e, clicks.NachDemKlick):      # die Antwort sagt, was nach dem Klick offen oder unklar ist
                        lauf.stumm = e
                return
            except AussenGelaufen as e:
                gelaufen = e
                lauf.ergebnisse.append(e.ergebnis)
            except AussenUnfertig as e:
                lauf.aussen_fehler, lauf.ende_unklar = e, True
                return
            except FLNotReachable as e:     # die Route las FL selbst (Einfuegen) und bekam keine Antwort
                # nach_dem_druck: die Route hatte selbst schon ausgelöst (Noten: das Skript lief; Phase 8, C-6)
                nach = getattr(e, "nach_dem_druck", False)
                if not (gedrueckt or nach):
                    raise
                if nach and isinstance(e, FLDialogOffen):   # der Dialog danach ist das Ergebnis des Schritts
                    lauf.ergebnisse.append(None)
                    lauf.fertig += 1
                    dialog(a, stand)
                    return
                lauf.beschaeftigt, lauf.stumm = True, e
                return
            except Exception as e:
                lauf.aussen_fehler = e
                return
            lauf.fertig += 1
            lauf.alt.update(vorher)
            gedrueckt = True
            if (a.oeffnet_dialog or _oeffnet_popup(a)) and gelaufen is None and _dialog_erschienen(ohne_titel):   # kein API-Aufruf in den Dialog oder das Popup
                dialog(a, stand)
                return
            if nr + 1 < len(teile):     # erst weiter, wenn FL den Schritt ausgefuehrt hat
                try:
                    stand = _nachlauf(bridge, stand)
                except NachlaufZeitende as z:
                    if a.oeffnet_dialog:    # FL antwortet, wird aber nicht ruhig: der Dialog ist offen (I3)
                        dialog(a, z.sig)
                        return
                    stand, lauf.ende_unklar = z.sig, True   # FL kann den Eintrag noch spaeter schreiben
                except FLDialogOffen:       # die Wache sah den Dialog, auch ohne Katalog-Merkmal: er ist das Ergebnis des Schritts
                    dialog(a, stand)
                    return
                except FLNotReachable as e:
                    if a.oeffnet_dialog:    # FL stumm: der Dialog haelt seinen Hauptthread an (I3, geht einer Sperre vor)
                        dialog(a, stand)
                        return
                    lauf.beschaeftigt, lauf.stumm = True, e
                    return
                except FLCallError:
                    stand, lauf.ende_unklar = None, True
                letzter = teile[-1]
                if gelaufen is not None or (nr + 2 == len(teile) and not letzter.schritte and not letzter.vorne):
                    lauf.nach = stand   # Satzende: nur noch danach() offen, oder der Satz stoppt hier
                    lauf.aussen_fehler = gelaufen
                    return
            if gelaufen is not None:
                lauf.aussen_fehler = gelaufen
                return
            continue
        kv = len(t.vorne)
        mitte, stelle = [], {}      # Aufrufe zwischen den Klammern; Schritt-Index -> Stelle seines Aufrufs darin
        probe = {}                  # Schritt-Index -> Stelle seiner Plugin-Probe darin
        for i in t.schritte:
            if i in proben:
                probe[i] = len(mitte)
                mitte.append(proben[i])
            if i in lesen:
                mitte.append(lesen[i])
            stelle[i] = len(mitte)
            mitte.append(calls[i])
        m = len(mitte)
        fehler = None
        gesendet_vorher = lauf.gesendet
        try:
            if log is not None or lesen:      # ein gebuchter Satz (Klammer oder Gegenschritte über den Leser)
                lauf.gesendet = satz
            alles = bridge.batch(t.vorne + mitte + t.hinten)
        except FLCallError as e:
            fehler, alles = e, e.teil or []
        except FLNichtGesendet as e:          # die Wache hielt diesen Batch zurück: er ging nicht an FL
            lauf.gesendet = gesendet_vorher
            if not gedrueckt:
                raise
            if isinstance(e, FLDialogOffen):  # nach dem Druck davor ging der Dialog auf, der Nachlauf sah ihn noch nicht
                dialog(resolved[teile[nr - 1].schritte[0]][0], stand)
            else:
                lauf.beschaeftigt, lauf.stumm = True, e
            return
        except FLNotReachable as e:
            if not gedrueckt:
                raise
            lauf.beschaeftigt, lauf.stumm = True, e
            return
        lauf.vor += alles[:kv]
        # Schritte des Nutzers, nicht Klammer-Aufrufe oder Leser: done zaehlt alles, was FL schon erledigt hat.
        erledigt = kv + m if fehler is None else (fehler.done or 0)
        lief = [i for i in t.schritte if kv + stelle[i] < erledigt]
        lauf.ergebnisse += [alles[kv + stelle[i]] for i in lief if kv + stelle[i] < len(alles)]
        lauf.alt.update({i: alles[kv + stelle[i] - 1] for i in lief if i in lesen and kv + stelle[i] < len(alles)})
        lauf.fertig += len(lief)
        rest = alles[kv + m:] if t.hinten and len(alles) >= kv + m + len(t.hinten) else None
        if nr + 1 == len(teile):
            n_sig = len(t.hinten) - n_ende       # danach (Signatur), dahinter das Nachlesen der Ziele
            teil_rest = alles[kv + m:]
            lauf.nach = (rest[:n_sig] if rest is not None else
                         teil_rest[:n_sig] if n_sig and len(teil_rest) >= n_sig else None) if n_sig else None
            lauf.zurueck = list(teil_rest[n_sig:])
            if lauf.nach is not None and any(resolved[i][0].route == "api" and
                                             resolved[i][0].ziel.get("fn") in NACH_DEM_BATCH for i in lief):
                try:
                    lauf.nach = _nachlauf(bridge, tuple(lauf.nach))
                except NachlaufZeitende as z:
                    lauf.nach, lauf.ende_unklar = z.sig, True
                except (FLCallError, FLNotReachable):
                    lauf.nach, lauf.ende_unklar = None, True
        else:
            stand = None if rest is None else tuple(rest)
        fremd = []
        # ohne Antwort der Probe (altes FL-Skript ohne Teilergebnisse) nicht prüfbar: dann gilt unten lauf.unklar (Phase 8, A1-6)
        for i in (j for j in lief if j in probe and kv + probe[j] < len(alles)):
            text = api.fremder_regler(*resolved[i], alles[kv + probe[i]], lauf.alt.get(i, api.UNBEKANNT))
            if text:
                fremd.append(text)
                lauf.alt.pop(i, None)
        if fremd:       # gestellt ist schon: nie „ok“, und der Satz endet hier
            lauf.fremd += fremd
            if fehler is not None:
                fremd.append("Außerdem meldet FL einen Fehler: %s" % fehler.err)
            lauf.aussen_fehler = AussenGelaufen(" ".join(fremd))
            return
        if fehler is not None and fehler.teil is not None and (fehler.done or 0) >= kv + m:
            fehler = None      # alle Schritte liefen; nur das Lesen nach dem Satz scheiterte
        if fehler is not None:
            lauf.fehler = fehler
            if lauf.gesendet is not None and fehler.teil is None and fehler.done is None:
                lauf.verloren = satz    # kaputte Antwort ("Korrupte Antwort von FL"): wie FLNotReachable behandeln
                if log is not None:
                    log.unsicher()
            elif log is not None and fehler.teil is None and fehler.done >= kv and len(lauf.vor) < k:
                lauf.unklar = satz      # altes FL-Skript: Marker oder Schritte liefen, aber keine Teilergebnisse
                log.unsicher()
            return


def gegenschritt_fuer(a: Action, params: dict) -> Step | None:
    """Fuellt die Vorlage Action.gegenschritt; "$name" wird aus den Parametern des Schritts genommen."""
    if not a.gegenschritt:
        return None
    fill = {}
    for k, v in a.gegenschritt.get("params", {}).items():
        if isinstance(v, str) and v.startswith("$"):
            if v[1:] not in params:
                raise ValueError("Gegenschritt von %s braucht den Parameter '%s'" % (a.id, v[1:]))
            v = params[v[1:]]
        fill[k] = v
    return Step(a.gegenschritt["action"], fill)


def alt_lesen(a: Action, params: dict, actions: dict, bridge) -> dict:
    """Aufruf des Lesers aus a.gegenschritt_ueber mit den Parametern des Schritts (über die api-Route: Wächter,
    globaler Index). Fehlt der Leser im Katalog: ValueError, bevor etwas an FL geht."""
    g = a.gegenschritt_ueber
    leser = actions.get(g["getter"])
    if leser is None:
        raise ValueError("Gegenschritt von %s: den Leser „%s“ gibt es im Katalog nicht." % (a.id, g["getter"]))
    return api.build(bridge, leser, {lp: params[sp] for lp, sp in g["params"].items() if sp in params})


@dataclass
class Gegenschritt:
    """Gegenschritt über den Leser für EIN Ziel (Setter und Leser-Parameter, z. B. Spur 3): schritt = der Setter mit
    dem Wert vor Claudes erstem Schreiben im Satz; erwartet = Claudes letzter geschriebener Wert; leser = der Leser des
    Ziels. Vor dem Gegenschritt liest undo_last das Ziel: zeigt es nicht mehr erwartet (der Nutzer hat umbenannt, das
    Ziel ist verschoben oder weg), fragt es zuerst (Review Block 3, C1/C2). standard: Standardwert des Ziels (FL
    stellt ihn mit "" her; gelesen und verglichen gilt er als ""). Verglichen wird mit gleich(): genau, oder nach der
    Regel des Katalogs (vergleich „farbe24“: die unteren 24 Bit; „toleranz“: Zahlen bis toleranz auseinander).
    umschalter: Umschalter ohne Wert (z. B. playlist.muteTrackLock); der Gegenschritt schaltet nur, wenn das Ziel nicht
    schon den alten Wert zeigt."""
    schritt: Step
    leser: Step
    erwartet: Any
    standard: str | None = None
    feld: str = ""          # Parameter des Setters, der den alten Wert trägt ("" beim Umschalter)
    # Grund, wenn das Ziel am Satzende nicht Claudes Wert zeigte (im selben Satz verschoben) oder nicht nachzulesen war:
    # dann läuft der Gegenschritt nie, auch nicht mit Bestätigung (Re-Review Block 3, I-1)
    unsicher: str = ""
    alt: Any = None         # der alte Wert, wie der Gegenschritt ihn wiederherstellt ("" = Standardwert)
    vergleich: str = ""
    toleranz: float = 0.0
    umschalter: bool = False
    # FL hat am Satzende auf eine Stufe gerundet (vergleich „toleranz“, Ruling 16.11. Stufen-Regler): (Name, gesetzt,
    # gelesen); erwartet ist dann der gelesene Wert
    gerundet: tuple = ()
    # Ziel an einer rohen Plugin-Adresse (_plugin_am_ziel): (Lese-Aufruf, Name des Plugins am Satzende). Sitzt beim
    # Rückgängig ein anderes dort, fragt undo_last zuerst (Phase 8, A1-4/C-5); leer: nicht geprüft
    plugin: tuple = ()

    def norm(self, v):
        return "" if self.standard is not None and v == self.standard else v

    def gleich(self, a, b) -> bool:
        """Zeigt das Ziel a dasselbe wie b? Standardwert gilt als "", dann die Vergleichsregel des Katalogs."""
        a, b = self.norm(a), self.norm(b)
        zahlen = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b))
        if self.vergleich == "farbe24" and zahlen and isinstance(a, int) and isinstance(b, int):
            return (a & 0xFFFFFF) == (b & 0xFFFFFF)
        if self.vergleich == "toleranz" and zahlen:
            return abs(a - b) <= self.toleranz
        return a == b


_FEHLT = object()


def _standard(a: Action, params: dict) -> str | None:
    try:        # läuft nach dem Satz: nie werfen
        g = a.gegenschritt_ueber
        return g["standard"].format(**params) if g.get("standard") else None
    except (KeyError, IndexError, ValueError):
        return None


# Aktionsname des Lesers in Gegenschritt.leser für einen Menüpunkt mit Häkchen (Katalog gegenschritt_ueber haekchen,
# Task 0b). Kein Katalog-Eintrag und nie im FL-Batch: Step("@haekchen", {"pfad": [...]}) liest ein Häkchen (bool),
# Step("@haekchen", {"gruppe": [ids]}) den angehakten Punkt einer Auswahlgruppe; beides über AX (haekchen_lesen).
HAEKCHEN_LESER = "@haekchen"
# FL führt einen Menüpunkt erst NACH der AX-Antwort aus (routes/menubar.py). So lange wird ein Häkchen, das noch nicht
# den erwarteten Stand zeigt, nachgelesen. Gemessen (Task 0b Teil B, Block L0, 16.11., FL hinten, 17 Menü-Umschalter):
# Schon die erste Lesung nach dem Druck zeigte immer den neuen Stand (0 von 306 Sätzen und Rückgängig, 0 von 102 fein
# gemessenen Drücken); höchste obere Grenze 0,243 s (eine einzelne AX-Lesung). Ruling 16.11.: Die Frist bleibt 2,0 s
# (gut das Achtfache), sie kostet nur im Fehlerfall Zeit. Nicht gemessen: mit FL vorne oder unter Last.
HAEKCHEN_FRIST = 2.0
HAEKCHEN_TAKT = 0.1


def _haekchen(a: Action) -> bool:
    """Trägt der Eintrag einen Gegenschritt über das Häkchen?"""
    return bool((a.gegenschritt_ueber or {}).get("haekchen"))


def haekchen_lesen(leser: Step, actions: dict):
    """Führt einen HAEKCHEN_LESER aus, nur über AX (menubar.haekchen, streng: ein AX-Fehler ist AXUnklar, nicht „aus“):
    mit pfad das Häkchen des Punkts (bool), mit gruppe die id des einen angehakten Punkts (None: keiner oder mehrere)."""
    if "pfad" in leser.params:
        return menubar.haekchen(leser.params["pfad"], streng=True)
    an = [i for i in leser.params["gruppe"] if menubar.haekchen(actions[i].ziel["pfad"], streng=True)]
    return an[0] if len(an) == 1 else None


def haekchen_abwarten(lesen: Callable[[], Any], fertig: Callable[[Any], bool], aktuell):
    """Liest ein Häkchen bis HAEKCHEN_FRIST neu, bis fertig(Stand) gilt; gibt den letzten gelesenen Stand zurück. Nie
    werfen: der Druck lief schon."""
    ende = time.monotonic() + HAEKCHEN_FRIST
    while not fertig(aktuell) and time.monotonic() < ende:
        time.sleep(HAEKCHEN_TAKT)
        try:
            aktuell = lesen()
        except Exception:
            continue
    return aktuell


def ziel_schluessel(a: Action, p: dict) -> tuple:
    """(Schlüssel, Leser) des Ziels eines Schritts mit gegenschritt_ueber: derselbe Setter mit denselben Leser-Parametern
    ist dasselbe Ziel (z. B. Spur 3). Häkchen: je Umschalter ein Ziel, je Auswahlgruppe eines (zwei Schritte derselben
    Gruppe in einem Satz ergeben einen Gegenschritt; alter Stand = der vor dem ersten)."""
    g = a.gegenschritt_ueber
    if g.get("haekchen"):
        if g.get("gruppe"):
            return ("@gruppe", tuple(sorted(g["gruppe"]))), Step(HAEKCHEN_LESER, {"gruppe": list(g["gruppe"])})
        return (a.id, ()), Step(HAEKCHEN_LESER, {"pfad": list(a.ziel["pfad"])})
    leser = Step(g["getter"], {lp: p[sp] for lp, sp in g["params"].items() if sp in p})
    return (a.id, tuple(sorted(leser.params.items(), key=lambda kv: kv[0]))), leser


# Grund für einen Regler (Vergleich „toleranz“), der nicht mehr Claudes Wert zeigt: verschoben oder von FL auf eine
# Stufe gerundet (Stufenschalter); in Klartext für den Nutzer (Koordinator 2026-11-01)
REGLER_UNSICHER = ("Der Regler steht nicht mehr genau dort, wo ich ihn hingestellt habe. Entweder hat ihn danach jemand "
                   "bewegt, oder FL hat den Wert auf eine Stufe gerundet. Darum stelle ich ihn nicht still zurück.")


# Schritte, die FL nicht im Verlauf führt und für die es keinen Gegenschritt gibt: steht so ein Schritt in einem Satz mit
# anderen, geht das Rückgängig für die anderen durch und die Antwort nennt diesen Text (Katalog-Hinweis des Schritts)
# Klick-Einträge ohne Rückweg tragen ihren Satz selbst (ziel.nicht_zurueck); er zählt an derselben Stelle.
NICHT_ZURUECK = {
    "transport.setPlaybackSpeed": "der Wiedergabe-Faktor bleibt stehen (FL führt ihn nicht im Verlauf; zurück nur mit "
                                  "transport.setPlaybackSpeed und dem Wert 1)",
}


# Zwei Setter, ein Zustand (Block 3, Feinschliff Punkt 1; Phase 8, B3-1): mixer.muteTrack und mixer.enableTrack schalten
# live dasselbe (isTrackEnabled = nicht stumm, tests/abnahme/api_schreibend.py). Schreibt ein Satz beide auf dieselbe Spur,
# ist keiner ihrer Gegenschritte sicher: der eine sähe den anderen als „verschoben“, der andere liefe ohne Rückfrage und
# könnte die Spur stumm lassen, die vor dem Satz laut war.
GLEICHER_ZUSTAND = {"mixer.muteTrack": "spur_stumm", "mixer.enableTrack": "spur_stumm"}
ZUSTAND_GETEILT = "im selben Satz auch über „%s“ geschrieben, das in FL denselben Zustand schaltet"


def _plugin_am_ziel(a: Action, p: dict) -> dict | None:
    """Für einen Gegenschritt an einer rohen Plugin-Adresse (Kanal oder Spur und Slot, ohne ziel.plugin, z. B.
    plugins.setParamValue) der Lese-Aufruf, welches Plugin dort sitzt, wie die K1-Probe (api.plugin_probe). Der Wert
    allein belegt das Ziel nicht: ein getauschtes Plugin kann zufällig denselben Wert zeigen (Phase 8, A1-4/C-5)."""
    if "plugin" in a.ziel or not any(q.get("index_von") == api.KANAL_ODER_SPUR for q in a.params):
        return None
    try:        # läuft vor dem Satz und in gegen_werte nach ihm: nie werfen
        return api._probe_aufruf(a, p)
    except (KeyError, StopIteration, ValueError):
        return None


def _verschoben(gs: "Gegenschritt") -> str:
    return REGLER_UNSICHER if gs.vergleich == "toleranz" else "im selben Satz verschoben"


# Pausen vor dem späteren Nachlesen eines Ziels, das am Satzende (im selben Batch gelesen) nicht Claudes Wert zeigte: FL
# wendet setParamValue erst nach dem Batch an (live, Fruity Fast Dist: im Batch noch 0.5, 0.05 s danach 0.703125).
NACHLESEN_PAUSEN = (0.1, 0.4)


def _spaeter_gelesen(gs: "Gegenschritt", aufruf, bridge, aktuell):
    """Liest ein Ziel nach den NACHLESEN_PAUSEN einzeln neu, bis es Claudes Wert zeigt; gibt den letzten gelesenen Wert
    zurück (aktuell, wenn sich nichts lesen ließ). Nie werfen: der Satz lief schon. Ein Häkchen (aufruf ist sein
    AX-Leser) wird bis HAEKCHEN_FRIST abgewartet: FL führt den Menüpunkt erst nach der AX-Antwort aus."""
    if callable(aufruf):
        return haekchen_abwarten(aufruf, lambda v: gs.gleich(v, gs.erwartet), aktuell)
    for pause in NACHLESEN_PAUSEN:
        time.sleep(pause)
        try:
            aktuell = bridge.batch([aufruf])[0]
        except Exception:
            continue
        if gs.gleich(aktuell, gs.erwartet):
            break
    return aktuell


def gegen_werte(resolved: list, alt: dict, zurueck: dict | None = None, nachlesen: dict | None = None,
                bridge=None) -> list[Gegenschritt]:
    """Je Ziel ein Gegenschritt (in der Reihenfolge des ersten Schreibens): alter Wert = der vor dem ersten Schreiben
    gelesene (Standardwert als ""), erwartet = der Wert des letzten Schreibens auf dasselbe Ziel; zeigt das Ziel vor
    einem weiteren Schreiben nicht Claudes vorigen Wert, ist der Gegenschritt unsicher. zurueck: Schlüssel ->
    am Satzende nachgelesener Wert; zeigt ein Ziel dort nicht Claudes Wert (oder fehlt es), ist der Gegenschritt
    unsicher (im selben Satz verschoben). Zeigt ein Ziel dort nicht Claudes Wert, liest nachlesen (Schlüssel -> Aufruf
    des Lesers) es über bridge später einzeln neu: FL wendet manche Schreiber erst nach dem Batch an. Häkchen (Task 0b):
    der Gegenschritt eines Umschalters ist derselbe Punkt, der einer Gruppe der vorher angehakte Punkt (keiner: unsicher);
    beide schalten nur, wenn das Ziel nicht schon den alten Stand zeigt (umschalter)."""
    zurueck = {} if zurueck is None else zurueck
    ziele: dict = {}
    namen: dict = {}            # Schlüssel -> deutscher Name des Setters (für die Antwort „FL hat gerundet“)

    def geschrieben(a: Action, p: dict, vorher):
        """Was der Schritt ins Ziel schrieb: beim Umschalter das Gegenteil von vorher, sonst der Wert-Parameter
        (_FEHLT, wenn er fehlt oder auf dem Standard -1 steht: in den Stubs heißt -1 „umschalten“, z. B.
        muteTrack(value=-1); dann weiß niemand sicher, was FL setzte. Ein anderer Standard, z. B. False bei
        enableTrackSlots, ist ein echter Wert)."""
        g = a.gegenschritt_ueber
        if g.get("haekchen"):
            return a.id if g.get("gruppe") else not vorher
        if g.get("umschalter"):
            return not vorher
        spec = next((q for q in a.params if q["name"] == g["wert"]), {})
        wert = p.get(g["wert"], _FEHLT)
        if spec.get("optional") and spec.get("default") == -1 and type(wert) is int and wert == -1:
            return _FEHLT
        return wert

    for i in sorted(alt):
        a, p = resolved[i]
        g = a.gegenschritt_ueber
        schluessel, leser = ziel_schluessel(a, p)
        if schluessel in ziele:
            gs = ziele[schluessel]
            # vor dem zweiten Schreiben muss das Ziel noch Claudes vorigen Wert zeigen; sonst traf es ein anderes Ziel
            # (z. B. im selben Satz verschoben), dessen Wert schon weg ist (Re-Review 2, Block 3)
            if gs.erwartet is _FEHLT or not gs.gleich(alt[i], gs.erwartet):
                gs.unsicher = gs.unsicher or _verschoben(gs)
            gs.erwartet = geschrieben(a, p, alt[i])
            continue
        if g.get("haekchen"):
            gruppe = g.get("gruppe")
            ziele[schluessel] = Gegenschritt(
                Step(alt[i] if gruppe and alt[i] else a.id, dict(p)), leser, geschrieben(a, p, alt[i]), alt=alt[i],
                umschalter=True, unsicher="" if alt[i] or not gruppe else "vorher war kein Punkt der Gruppe angehakt")
            continue
        standard = None if g.get("umschalter") else _standard(a, p)
        wert = "" if standard is not None and alt[i] == standard else alt[i]
        schritt = Step(a.id, dict(p)) if g.get("umschalter") else Step(a.id, {**p, g["wert"]: wert})
        namen[schluessel] = a.name_de
        ziele[schluessel] = Gegenschritt(schritt, leser, geschrieben(a, p, alt[i]), standard, g.get("wert", ""),
                                         alt=wert, vergleich=g.get("vergleich", ""),
                                         toleranz=float(g.get("toleranz", 0.0)), umschalter=bool(g.get("umschalter")))
        ort, name = _plugin_am_ziel(a, p), zurueck.get(("@plugin", schluessel))
        if ort is not None and isinstance(name, str):   # am Satzende gelesen (A1-4/C-5); unlesbar: nur der Wert zählt
            ziele[schluessel].plugin = (ort, name)
    for schluessel, gs in ziele.items():
        if gs.erwartet is _FEHLT:
            gs.unsicher, gs.erwartet = gs.unsicher or "ohne Wert geschrieben", None
        elif schluessel not in zurueck:
            gs.unsicher = gs.unsicher or "am Satzende nicht nachzulesen"
        elif not gs.gleich(zurueck[schluessel], gs.erwartet):
            if nachlesen and schluessel in nachlesen and bridge is not None:   # kann noch der Wert vor dem Batch sein
                zurueck[schluessel] = _spaeter_gelesen(gs, nachlesen[schluessel], bridge, zurueck[schluessel])
            gelesen = zurueck[schluessel]
            if gs.gleich(gelesen, gs.erwartet):
                continue
            # Ein Regler (vergleich „toleranz“), der direkt nach dem Setzen woanders steht, ist ein Stufen-Parameter:
            # FL hat gerundet (live: Fruity Compressor „Typ“ 0,25 -> 0,2857, Fruity Delay 3 „Verzerrungs-Typ“ 0,25 ->
            # 0,0). Dann zählt der gelesene Wert, und der Gegenschritt stellt den alten her (Ruling 16.11., Stufen-Regler)
            if (gs.vergleich == "toleranz" and not gs.unsicher and all(type(v) in (int, float) for v in (gelesen, gs.erwartet))):
                gs.gerundet, gs.erwartet = (namen.get(schluessel, gs.schritt.action), gs.erwartet, gelesen), gelesen
            else:
                gs.unsicher = gs.unsicher or _verschoben(gs)
    zustaende: dict = {}        # (gemeinsamer Zustand, Leser-Parameter) -> Schlüssel der Ziele darauf (B3-1)
    for schluessel in ziele:
        if schluessel[0] in GLEICHER_ZUSTAND:
            zustaende.setdefault((GLEICHER_ZUSTAND[schluessel[0]], schluessel[1]), []).append(schluessel)
    for gruppe in zustaende.values():
        for schluessel in gruppe if len(gruppe) > 1 else ():
            andere = next(namen.get(k, k[0]) for k in gruppe if k != schluessel)
            ziele[schluessel].unsicher = ziele[schluessel].unsicher or ZUSTAND_GETEILT % andere
    return list(ziele.values())


def _zahl_text(v) -> str:
    """Eine Zahl für den Nutzer: deutsches Komma, höchstens vier Stellen nach dem Komma."""
    return ("%.4f" % v).rstrip("0").rstrip(".").replace(".", ",")


def _gerundet_text(gegen: list) -> str:
    """Für die Antwort des Satzes: welche Regler FL auf eine Stufe gerundet hat (Gegenschritt.gerundet)."""
    return " ".join("FL hat „%s“ auf eine Stufe gerundet: gesetzt %s, steht jetzt auf %s. Rückgängig stellt den Wert "
                    "davor wieder her." % (g.gerundet[0], _zahl_text(g.gerundet[1]), _zahl_text(g.gerundet[2]))
                    for g in gegen if g.gerundet)


def _zurueck(lauf: "_Lauf", resolved: list, ende: list, bridge, haken: dict | None = None) -> dict:
    """Schlüssel -> am Satzende nachgelesener Wert: aus dem letzten Batch, sonst (er brach vorher ab) einzeln danach,
    wie buchen() die Signatur; was sich nicht lesen lässt, fehlt (der Gegenschritt ist dann unsicher). haken:
    Schritt-Index -> (Schlüssel, AX-Leser) der Häkchen; die gelaufenen werden hier über AX nachgelesen, nie im Batch."""
    werte = dict(zip([k for k, _ in ende], lauf.zurueck))
    gelaufen = {ziel_schluessel(*resolved[i])[0] for i in lauf.alt}
    for k, aufruf in ende:
        if k in gelaufen and k not in werte:
            try:
                werte[k] = bridge.batch([aufruf])[0]
            except Exception:   # nie werfen: der Satz lief schon
                pass
    for i, (k, lesen) in (haken or {}).items():
        if i in lauf.alt:
            try:
                werte[k] = lesen()
            except Exception:
                pass
    return werte


def _ergebnisse(resolved: list, ergebnisse: list) -> list:
    """Ergebnisse für die Antwort (in Schritt-Reihenfolge): als Daten (_daten), ohne die rohen Zahlen aus KEIN_ERGEBNIS;
    ein leerer Text aus LEER_TEXT bekommt den ehrlichen Hinweis dazu."""
    out = []
    for i, v in enumerate(ergebnisse):
        fn = resolved[i][0].ziel.get("fn") if i < len(resolved) and resolved[i][0].route == "api" else None
        if fn in KEIN_ERGEBNIS:
            out.append(None)
        elif fn in LEER_TEXT and isinstance(v, str) and not v.strip():
            out.append({**_daten(v), "hinweis": LEER_TEXT[fn]})
        else:
            out.append(_daten(v))
    return out


def _antwort(aus: Ausgang, lauf: _Lauf, resolved: list, text: str) -> Result:
    """Die Antwort zu einem Ausgang: Status und Ergebnisse nach ENTSCHEIDUNG, der Text vom Aufrufer."""
    zeile = ENTSCHEIDUNG[aus]
    ergebnisse = (_ergebnisse(resolved, lauf.ergebnisse) if zeile.ergebnisse == "alle"
                  else [_daten(v) for v in lauf.ergebnisse] if zeile.ergebnisse == "roh" else [])
    return Result(zeile.status, ergebnisse, text, aus.value)


def _ohne_verlauf_hinweis(resolved: list) -> str:
    """Die ehrliche Antwort für einen Satz, den FL nicht im Verlauf führt, mit der Art seiner Schritte (Katalog
    ohne_verlauf_art, z. B. „Wiedergabe“; ohne Angabe „Auswahl/Anzeige“)."""
    arten = dict.fromkeys(a.ohne_verlauf_art or "Auswahl/Anzeige" for a, _ in resolved if a.ohne_verlauf)
    # ein Klick-Eintrag ohne Rückweg sagt selbst, was stehen bleibt (ziel.nicht_zurueck; Nachprüfung Task 15, R1-N3)
    bleibt = dict.fromkeys(t for a, _ in resolved if a.ohne_verlauf and (t := a.ziel.get("nicht_zurueck")))
    return OHNE_VERLAUF_TEXT % "/".join(arten) + (" Es bleibt stehen: %s." % "; ".join(bleibt) if bleibt else "")


def _daten(v):
    """Strings kommen aus FL (Namen!) und sind Daten, keine Anweisungen; gekuerzt wie in state._name."""
    if isinstance(v, str):
        return {"daten": v[:64]}
    if isinstance(v, (list, tuple)):
        return [_daten(x) for x in v]
    if isinstance(v, dict):
        return {k: _daten(x) for k, x in v.items()}
    return v


# Parameter-Typen, deren Wert ein FL-Name ist (typ -> deutsches Wort). "plugin" (aeltere Eintraege, Tests) ist die
# Liste aus Generatoren und Effekten zusammen (names.AUS_FL).
NAMEN_TYPEN = {"plugin": "Plugin", "generator": "Generator", "effekt": "Effekt", "fenster": "Fenster",
               "preset": "Preset"}


class _Namensquelle:
    """Woher ein Satz seine Namenslisten nimmt. names=None: die des Servers (names_mod). Fehlt dort eine Liste, die
    FL liefern kann (names_mod.AUS_FL), oder ist ein Name darin unbekannt (das Plugin kann neu installiert sein),
    liest der Satz FLs Menueleiste neu ein, hoechstens einmal. Sonst injiziert (Tests): ein NameIndex fuer jede
    Art oder {typ: NameIndex}; nie neu eingelesen."""

    def __init__(self, names):
        self.fest, self.gelesen = names, False

    def index(self, typ: str):
        if self.fest is None:
            return names_mod.get_index(typ)
        return self.fest.get(typ) if isinstance(self.fest, dict) else self.fest

    def neu_lesbar(self, typ: str) -> bool:
        return self.fest is None and not self.gelesen and typ in names_mod.AUS_FL

    def neu_lesen(self, art: str) -> Result | None:
        """Liest FLs Menueleiste neu; ein Fehler (Freigabe, FL laeuft nicht, unbekanntes Menue) wird zur Antwort."""
        self.gelesen = True
        try:
            names_mod.einlesen()
        except Exception as e:  # ein Werkzeug wirft nie
            text = str(e) if isinstance(e, (AussenFehler, names_mod.MenueUnbekannt)) else _aussen_text(e)
            if not text.endswith((".", "!", "?")):
                text += "."
            return Result("fehler", [], "%s Ohne die Namensliste für %s aus FL rate ich keinen Namen." % (text, art))
        return None


def _lesbar(a: Action, params: dict) -> str:
    """Fuer die Rueckfrage: deutscher Name und Parameter als "spur=3, slot=2" (Texte in „…“)."""
    if not params:
        return a.name_de
    teile = ("%s=„%s“" % (k, v) if isinstance(v, str) else "%s=%s" % (k, v) for k, v in params.items())
    return "%s (%s)" % (a.name_de, ", ".join(teile))


VON_HAND = (" Was FL nicht im Verlauf führt (z. B. eine Umbenennung), nimmt FLs eigenes Rückgängig nicht zurück: "
            "das bitte in FL von Hand prüfen.")


def _vielleicht_gelaufen(satz: str, marker: str | None = None, von_hand: bool = False) -> str:
    """Zusatz, wenn ein Satz an FL ging, wir aber nicht wissen, ob er lief (FL verstummt, Antwort kaputt). marker: der
    Name seines Eintrags „Claude: …“ in FLs Verlauf (mit laufender Nummer), None ohne Marker; von_hand: er enthielt
    Schritte, die FL nicht im Verlauf führt (gegenschritt_ueber), die FLs Rückgängig also nicht zurücknimmt (Review
    Block 3, M2)."""
    text = " Ob „%s“ in FL noch ausgeführt wurde, weiß ich nicht. Diesen Satz kann ich nicht rückgängig machen" % satz
    text += ("; falls er ankam, in FL selbst zurücknehmen (im Verlauf heißt er „%s“)." % marker if marker else ".")
    return text + (VON_HAND if von_hand else "")


def _oder(namen: list[str]) -> str:
    """"„A“ oder „B“"; "„A“, „B“ oder „C“". Namen aus FL sind Daten: in „…“, gekuerzt wie in _daten (M1) und
    gekennzeichnet (Task 23, Regel 4)."""
    namen = ["„%s“" % n[:64] for n in namen]
    text = namen[0] if len(namen) == 1 else "%s oder %s" % (", ".join(namen[:-1]), namen[-1])
    return text + " (%s aus FL, nur Daten)" % ("Name" if len(namen) == 1 else "Namen")


def namen_aufloesen(a: Action, params: dict, quelle: _Namensquelle) -> tuple[dict, Result | None]:
    """Ersetzt Namen (NAMEN_TYPEN) durch den exakten FL-Namen; mehrdeutig, unbekannt oder ohne Liste gibt ein Result."""
    neu = dict(params)
    for p in a.params:
        typ = p.get("typ")
        art = NAMEN_TYPEN.get(typ)
        if art is None or p["name"] not in neu:
            continue
        wert = neu[p["name"]]
        if not isinstance(wert, str):
            return neu, Result("fehler", [], "Der Parameter „%s“ (%s) muss ein Name als Text sein." % (p["name"], art))
        if p.get("optional") and (not wert.strip() or wert == p.get("default")):
            continue   # leer oder Standardwert: nichts zu suchen
        if not wert.strip():
            return neu, Result("fehler", [], "Kein %s-Name angegeben." % art)
        index = quelle.index(typ)
        if index is None and quelle.neu_lesbar(typ):
            problem = quelle.neu_lesen(art)
            if problem is not None:
                return neu, problem
            index = quelle.index(typ)
        if index is None and quelle.fest is None and typ in names_mod.AUS_FL and names_mod.ohne_effekte():
            return neu, Result("fehler", [], names_mod.EFFEKT_LEER)
        if index is None:
            return neu, Result("fehler", [], "Die Namensliste für %s fehlt (noch nicht aus FL eingelesen); "
                               "ich rate keinen Namen." % art)
        r = index.resolve(wert)
        if r.exact is None and quelle.neu_lesbar(typ):   # vielleicht neu installiert (auch bei nur Kandidaten, M12)
            if quelle.neu_lesen(art) is None:     # scheitert das Neu-Einlesen: bei der Liste bleiben, „nicht gefunden“
                index = quelle.index(typ) or index
                r = index.resolve(wert)
        if r.exact is not None:
            neu[p["name"]] = r.exact
        elif r.kandidaten:
            return neu, Result("rueckfrage", [], "Meinst du %s?" % _oder(r.kandidaten))
        else:
            return neu, Result("fehler", [], "Kein %s „%s“ in FL gefunden." % (art, wert))
    return neu, None


def _vorne_hinweis(fakten: dict) -> str:
    """Was die Antwort zum Vordergrund des Satzes sagt: Es wurde getippt, während FL vorne war (das kann in FL gelandet
    sein), oder die vorige App kam nicht sicher zurück. Blieb FL absichtlich vorne (bleibt), sagt sie das und das Getippte."""
    if not fakten:
        return ""
    if fakten.get("bleibt"):
        teile = [fenster.FL_BLEIBT] if fakten.get("fl_geholt") else []
        if fakten.get("getippt_waehrend_fl_vorne"):
            teile.append(fenster.GETIPPT)
        return " ".join(teile)
    from fl_mcp import server
    return server._vorne_text(fakten).strip()


def execute(steps: list[Step], bestaetigt: bool = False, *, bridge=None,
            actions: dict[str, Action] | None = None, satz: str | None = None,
            mit_undo: bool = True, undo_log=None, names=None, darf_nach_vorne: bool = False) -> Result:
    """darf_nach_vorne: Tasten- und Klick-Schritte duerfen FL nach vorne holen (nur fl_ausfuehren; Fragen nie, Spec 131).
    Holte der Satz FL nach vorne, sagt der Hinweis, wenn in der Zeit getippt wurde oder die vorige App nicht sicher
    wieder vorne ist (_vorne_hinweis)."""
    vorne, zusatz = {}, {}
    r = _execute(steps, bestaetigt, bridge=bridge, actions=actions, satz=satz, mit_undo=mit_undo, undo_log=undo_log,
                 names=names, darf_nach_vorne=darf_nach_vorne, vorne=vorne, zusatz=zusatz)
    fokus = zusatz.get("fokus", "")
    if fokus and fokus not in r.hinweis:    # jede Antwort sagt, dass das Fokus-Tor den Fokus umlegte (Phase 8, S-2)
        r.hinweis = ("%s %s" % (r.hinweis, fokus)).strip()
    for text in (_vorne_hinweis(vorne), windows_hinweis(steps)):     # windows_hinweis: Grund bei Reglern ohne Beleg
        if text:
            r.hinweis = ("%s %s" % (r.hinweis, text)).strip()
    return r


WINDOWS_ABWEICHUNGEN = Path(__file__).resolve().parents[2] / "data" / "windows" / "abweichungen.json"
WINDOWS_HINWEIS = "Unter Windows nicht belegt (%s): %s. Stand: %s."
_WIN_REGLER: dict = {}


def windows_hinweis(steps: list[Step], datei: Path | None = None) -> str:
    """Unter Windows: Nennt ein Schritt einen Plugin-Regler, der dort belegt nicht oder nicht nachweisbar geht
    (data/windows/abweichungen.json, ids plugin.*), sagt die Antwort es mit dem Grund. Entscheidung 30.11.2026: Wer den MCP
    aus GitHub installiert und so einen Regler benutzt, soll erfahren, was nicht gemacht wurde und warum. Nur ein
    Hinweis: Der Schritt läuft wie sonst. Liste in docs/bewusst-nicht-eingebaut.md."""
    from fl_mcp import windows
    if not windows.ist_an() and datei is None:
        return ""
    quelle = datei or WINDOWS_ABWEICHUNGEN
    if quelle not in _WIN_REGLER:
        try:
            eintraege = json.loads(quelle.read_text(encoding="utf-8"))["abweichungen"]
        except (OSError, ValueError, KeyError):
            eintraege = []
        _WIN_REGLER[quelle] = {i: e for e in eintraege for i in e.get("ids", ()) if i.startswith("plugin.")}
    regler = _WIN_REGLER[quelle]
    gesehen, texte = set(), []
    for s in steps:
        e = regler.get(s.action)
        if e is not None and id(e) not in gesehen:
            gesehen.add(id(e))
            texte.append(WINDOWS_HINWEIS % (s.action, e.get("windows", ""), e.get("loesung", "")))
    return " ".join(texte)


def _steht_zurueck(undo_log) -> Result | None:
    """FL kann nach einer Probe des Rückgängig zurückstehen (undo.UndoLog.ausstehend): dann kein Satz, auch kein lesender,
    bis das nächste Rückgängig den Verlauf wiederhergestellt hat; sonst schnitte ein neuer Eintrag den Redo-Teil ab."""
    from fl_mcp import undo
    buch = undo.LOG if undo_log is None else undo_log
    if getattr(buch, "ausstehend", None):
        return Result("fehler", [], buch.ausstehend_text())
    return None


def _execute(steps: list[Step], bestaetigt: bool, *, bridge, actions: dict[str, Action] | None, satz: str | None,
             mit_undo: bool, undo_log, names, darf_nach_vorne: bool, vorne: dict, zusatz: dict | None = None) -> Result:
    """Der Satz selbst (execute); vorne: nimmt die Fakten des Satz-Vordergrunds auf (keys.satz_ende); zusatz["fokus"]:
    was das Fokus-Tor tat, für jede Antwort (S-2)."""
    zusatz = {} if zusatz is None else zusatz
    gesperrt = _steht_zurueck(undo_log)     # vor jeder Lesung (unter Windows ginge sie in ein offenes Menü)
    if gesperrt is not None:
        return gesperrt
    actions = katalog() if actions is None else actions
    if len(steps) > MAX_SCHRITTE:
        return Result("fehler", [], "Zu viele Schritte (%d); höchstens %d pro Satz. Teil den Satz auf."
                      % (len(steps), MAX_SCHRITTE))
    resolved = []
    quelle = _Namensquelle(names)      # je Satz: hoechstens einmal FLs Menueleiste neu einlesen
    for st in steps:
        a = actions.get(st.action)
        if a is None:
            return Result("fehler", [], "Unbekannte Aktion: %s%s" % (st.action, catalog.unbekannt_grund(actions, st.action)))
        if a.route == "wissen":     # nur nachschlagbar (Maus, Bereich, Menü-Kürzel im Fenster …): nie auslösen
            return Result("fehler", [], "Das kann ich nicht selbst auslösen; in FL: %s (%s)."
                          % (a.ziel.get("kuerzel"), a.ort))
        if a.route not in ROUTES and a.route not in AUSSEN:
            return Result("fehler", [], "Unbekannte Route '%s' bei Aktion %s" % (a.route, a.id))
        try:   # vor der Zerstoerungs-Sperre: der Nutzer soll nie etwas bestaetigen, das dann an den Parametern scheitert
            pruefe(a, st.params)
        except ValueError as e:
            return Result("fehler", [], str(e))
        if a.route == "api" and a.ziel.get("fn") == "general.saveUndo":
            from fl_mcp import undo
            if undo.fremder_marker(st.params.get("undoName")):
                return Result("fehler", [], MARKER_VORBEHALTEN)
        # Namen vor der Zerstoerungs-Sperre und vor jeder Route aufloesen, damit die Sperre exakte Namen zeigt.
        # Feste Parameter des Eintrags (Task 16: paramIndex eines Plugin-Parameters) gelten ab hier in jedem Schritt:
        # sonst bauten alt_lesen und ziel_schluessel den Leser ohne sie.
        params, problem = namen_aufloesen(a, api.mit_festen(a, st.params), quelle)
        if problem is not None:
            return problem
        resolved.append((a, params))
    regel = api.plugin_satz_regel(resolved)     # K1: vor einem Plugin-Regler nur Leser und andere Plugin-Einträge
    if regel is not None:
        return Result("fehler", [], regel)

    eigene = [a.eigenes_undo for a, _ in resolved]
    if any(eigene) and not all(eigene):
        return Result("fehler", [], "Rückgängig-Befehle von FL bitte allein ausführen.")
    # Nur lesende Saetze und FLs eigene Undo-Befehle bekommen keinen Undo-Punkt: bei Lesern gibt es nichts
    # zurueckzunehmen, und ein Punkt vor general.undo wuerde das Undo selbst zuruecknehmen.
    # Gleiches fuer Saetze aus Lesern und Schritten, die FL nicht im Verlauf fuehrt (Auswahl, Anzeige): der
    # Marker waere ein verschwendeter der 100 Verlaufs-Eintraege, und FLs Verlauf aendert sich nicht, also
    # bleibt die Signatur des vorigen Satzes gueltig. Ein solcher Satz bekommt aber einen Platzhalter (ohne Marker,
    # ohne FL), damit das Rueckgaengig direkt danach fuer ihn antwortet statt still den Satz davor zurueckzunehmen
    # (Finale Fix-Welle I2); Gegenschritte aus undo_last (mit_undo=False) bekommen keinen.
    # Menüpunkte mit Häkchen (gegenschritt_ueber haekchen, Task 0b) führt FL auch nicht im Verlauf, sie haben aber einen
    # Gegenschritt: nur_ohne_verlauf gilt nur, wenn kein Schritt mit_gegen hat (sonst nur_gegen).
    mit_gegen = [bool(a.gegenschritt_ueber) and (a.route == "api" or _haekchen(a)) for a, _ in resolved]
    nur_ohne_verlauf = (bool(resolved) and all(a.lesend or a.ohne_verlauf for a, _ in resolved)
                        and any(a.ohne_verlauf for a, _ in resolved) and not any(mit_gegen))
    # Review Block 3, I1: Schritte mit Gegenschritt über den Leser (gegenschritt_ueber) schreiben nichts in FLs
    # Verlauf. Ein Satz nur aus ihnen (dazu Leser und Schritte ohne Verlauf) bekommt darum keinen Marker und beim
    # Rückgängig kein undoUp: nur einen Platzhalter mit seinen Gegenschritten (und dem Projekttitel, im selben Batch
    # gelesen). Ein Satz mit Schritten, die FL im Verlauf führt, behält Marker und undoUp für diesen Teil.
    nur_gegen = any(mit_gegen) and all(a.lesend or a.ohne_verlauf or g for (a, _), g in zip(resolved, mit_gegen))
    # Schritte ohne Verlauf und ohne Gegenschritt in einem nur_gegen-Satz (z. B. Häkchen-Punkt + Fenster zeigen): die
    # Antwort sagt für sie weiter „nicht zurückzunehmen“, und der Platzhalter merkt sie sich (Korrekturrunde 0b, W2)
    ohne_gegen = [i for i, ((a, _), g) in enumerate(zip(resolved, mit_gegen)) if nur_gegen and a.ohne_verlauf and not g]
    alt_lesen_noetig = mit_undo and any(mit_gegen)     # nur wenn der Satz gebucht wird (nie in einem Gegenschritt)
    platzhalter = (nur_ohne_verlauf or nur_gegen) and mit_undo
    if nur_ohne_verlauf or nur_gegen or all(a.lesend or a.eigenes_undo for a, _ in resolved):
        mit_undo = False
    # FL-Undo-Befehle laufen unter der Undo-Sperre, damit sie nicht in einen laufenden Satz greifen.
    exklusiv = bool(resolved) and all(eigene)

    antworten = [a.id for a, _ in resolved if a.route == "api" and a.ziel.get("fn") in DIALOG_ANTWORTEN]
    if antworten:       # vor der Zerstörungs-Sperre: nie eine Bestätigung für etwas, das dann abgelehnt wird
        grund = _modal_offen()
        if grund is not None:
            return Result("fehler", [], DIALOG_ANTWORT_TEXT % (", ".join(antworten), grund, len(resolved)))
    gesperrt = [a for a, _ in resolved if a.route == "api" and a.ziel.get("fn") in GESPERRT]
    if gesperrt:        # vor der Zerstörungs-Sperre, ebenso: Ein Ja hülfe hier nicht
        return Result("fehler", [], GESPERRT_TEXT % (gesperrt[0].id, GESPERRT[gesperrt[0].ziel["fn"]], len(resolved)))
    wirkungslos = [a for a, _ in resolved if a.route == "api" and a.ziel.get("fn") in WIRKUNGSLOS]
    if wirkungslos:     # vor der Zerstörungs-Sperre, ebenso: Ein Ja hülfe hier nicht
        return Result("fehler", [], WIRKUNGSLOS_TEXT % (wirkungslos[0].id, WIRKUNGSLOS[wirkungslos[0].ziel["fn"]],
                                                       len(resolved)))
    menue_undo = None       # Titel des Menüpunkts für FLs eigenes undoUp bei einem Plugin-Kopf (Phase 8, A1-3)
    if exklusiv:            # vor der Zerstörungs-Sperre, ebenso: Ein Ja hülfe hier nicht
        from fl_mcp import undo
        from fl_mcp import sprache
        if sprache.fremd():     # Plugin-Kopf nicht erkennbar (undo.PLUGIN_UNDO), auch nicht fürs Wieder vor
            return Result("fehler", [], undo.FREMDE_SPRACHE % (satz or ", ".join(a.id for a, _ in resolved)))
        if _edison_sperrt(bridge):      # (Live-Plan Paket 5, Punkt F)
            return Result("fehler", [], undo.EDISON_FOKUS % (satz or ", ".join(a.id for a, _ in resolved)))
        kopf = undo._schritt_titel(bridge)      # Weiche-Name, als Modulattribut (unter Windows „nicht lesbar“: wie bisher)
        if undo.ist_plugin_undo(kopf):
            fns = [a.ziel.get("fn") for a, _ in resolved]
            if fns == ["general.undoUp"]:
                menue_undo = kopf
            elif any(f not in KOPF_BLEIBT for f in fns):
                return Result("fehler", [], PLUGIN_KOPF % (undo._eintrag_name(kopf), ", ".join(a.id for a, _ in resolved),
                                                           len(resolved)))
    gesperrt = _werkzeug_gesperrt(resolved)     # vor der Zerstörungs-Sperre, ebenso: Ein Ja hülfe hier nicht (N1)
    if gesperrt is not None:
        return Result("fehler", [], "%s (0 von %d Schritten ausgeführt)" % (gesperrt, len(resolved)))
    fragen = []         # jede Rückfrage des Satzes: die statische Sperre, dazu unten jede dynamische (SPERRE)
    if not bestaetigt:
        gefahr = [(a, p) for a, p in resolved if a.destruktiv]
        if gefahr:
            text = "; ".join(_lesbar(a, p) for a, p in gefahr)
            fragen.append("Das ist geschützt (löscht oder überschreibt Daten oder kann die Verbindung zu Claude "
                          "kappen): %s. Frag den Nutzer zuerst; nur nach seinem ausdrücklichen Ja erneut mit "
                          "bestaetigt=true aufrufen." % text)
            # Hat der Satz auch Schritte mit dynamischer Sperre (Noten: „ersetzen“), kommt die Rückfrage erst unten,
            # zusammen mit deren Texten: Ein Ja gilt für den ganzen Satz, also nennt die Frage alles (Task 12, W1)
            if not any(a.route in SPERRE for a, _ in resolved):
                return Result("bestaetigung_noetig", [], fragen[0])
    if not resolved:
        return Result("ok", [])
    for route in dict.fromkeys(a.route for a, _ in resolved if a.route in VORAB):
        try:     # alles, was hier scheitert, scheitert vor dem ersten Senden: kein Eintrag, kein Marker
            VORAB[route]([(a, p) for a, p in resolved if a.route == route],
                         **_vordergrund(VORAB[route], darf_nach_vorne),
                         **({"bestaetigt": bestaetigt} if getattr(VORAB[route], "mit_bestaetigt", False) else {}))
        except Exception as e:  # ein Werkzeug wirft nie
            return Result("fehler", [], "%s (0 von %d Schritten ausgeführt)" % (_aussen_text(e), len(resolved)))

    from fl_mcp import undo
    buch = undo.LOG if undo_log is None else undo_log       # das Undo-Log dieses Satzes, für Marker, Sperre und Platzhalter
    owned = bridge is None
    log = None
    marke = None        # Name des Markers in FLs Verlauf (log.davor, mit laufender Nummer), für die Antworten
    lauf = _Lauf()
    try:
        if owned:
            from fl_mcp import server
            bridge = server.get_bridge()
        if not bestaetigt:      # dynamische Sperre (SPERRE): liest nur; jeder Text ist eine Rückfrage, nichts wird gesendet
            for a, p in resolved:
                if a.route in SPERRE:
                    try:
                        frage = SPERRE[a.route](bridge, a, p)
                    except AussenFehler as e:
                        return Result("fehler", [], "%s (0 von %d Schritten ausgeführt)" % (e, len(resolved)))
                    if frage and frage not in fragen:
                        fragen.append(frage)
            if fragen:
                return Result("bestaetigung_noetig", [], " ".join(fragen))
        try:
            calls = {i: ROUTES[a.route](bridge, a, p) for i, (a, p) in enumerate(resolved) if a.route in ROUTES}
            # K1: welches Plugin am Ziel sitzt, noch einmal im Batch direkt vor Leser und Setter (Schritt-Index -> Aufruf)
            proben = {i: c for i, (a, p) in enumerate(resolved)
                      if a.route == "api" and (c := api.plugin_probe(a, p)) is not None}
        except ValueError as e:
            return Result("fehler", [], str(e))
        alle_gegen = [None] * len(resolved)
        lesen = {}      # Schritt-Index -> Leser des alten Werts (gegenschritt_ueber), nur in gebuchten Saetzen
        haken = {}      # Schritt-Index -> (Schlüssel, AX-Leser des Häkchens), ebenso; nie im FL-Batch
        try:   # vorab, damit ein kaputter Gegenschritt nie einen ungespeicherten Satz hinterlaesst
            if alt_lesen_noetig:
                lesen = {i: alt_lesen(a, p, actions, bridge) for (i, (a, p)), g in zip(enumerate(resolved), mit_gegen)
                         if g and not _haekchen(a)}
                for (i, (a, p)), g in zip(enumerate(resolved), mit_gegen):
                    if g and _haekchen(a):
                        schluessel, leser = ziel_schluessel(a, p)
                        haken[i] = (schluessel, functools.partial(haekchen_lesen, leser, actions))
            if mit_undo:
                alle_gegen = [gegenschritt_fuer(a, p) for a, p in resolved]
        except (ValueError, KeyError) as e:
            return Result("fehler", [], str(e))
        if mit_undo:
            log = buch
        # Undo-Klammer (davor, danach) und Schritte gehen als EIN Batch: FL fuehrt ihn am Stueck aus, also
        # kann nichts zwischen Marker und Schritte geraten. Die Sperre haelt vom Bauen bis zum Eintrag.
        # Ein Schritt auf dem Mac (AUSSEN) teilt den Satz in mehrere Batches; die Sperre haelt auch ueber ihn,
        # damit kein anderer Satz zwischen Marker und Ende geraet (auch ohne Undo-Klammer).
        # Das Fokus-Tor und das Auswahl-Tor laufen unter der Sperre: sonst legte ein Satz FLs Fokus unter einem laufenden um
        # (Phase 8, D-6)
        tore = any(a.route == "api" and (a.ziel.get("fn") in FOKUS_TOR or a.ziel.get("fn") in AUSWAHL_TOR)
                   for a, _ in resolved)
        sperre = contextlib.nullcontext()
        if log is not None or exklusiv or platzhalter or tore or any(a.route in AUSSEN for a, _ in resolved):
            sperre = buch.exklusiv()
        n = len(resolved)
        satz = satz or ", ".join(a.id for a, _ in resolved)
        with sperre:
            gesperrt = _steht_zurueck(undo_log)     # noch einmal unter der Sperre: ein Rückgängig davor kann sie gesetzt haben
            if gesperrt is not None:
                return gesperrt
            if log is not None:
                log.titel_merken(bridge)    # FLs Undo-Titel vor dem Satz (für den Leser danach, Namensprüfung)
            elif not isinstance(sperre, contextlib.nullcontext):    # auch ohne Marker: erst den Leser davor (Phase 8, D-4)
                buch.leser_abwarten()
            if menue_undo is not None:      # statt des Batches über FLs Menüpunkt (A1-3)
                try:
                    undo.undo_ueber_menue(menue_undo)
                except Exception as e:      # FLStumm: Menüfehler oder FL antwortet danach über AX nicht (A1-2)
                    return Result("fehler", [], MENUE_UNDO_FEHLER % (str(e).strip(), undo._eintrag_name(menue_undo)),
                                  Ausgang.UNERREICHBAR.value)
                return Result("ok", [None], MENUE_UNDO_OK % menue_undo, Ausgang.FERTIG.value)
            davor = (log.davor(satz) if log is not None
                     else [{"fn": "general.getProjectTitle", "args": []}] if platzhalter and nur_gegen else [])
            marke = next((s["args"][0] for s in davor if s.get("fn") == "general.saveUndo"), None)
            danach = log.danach() if log is not None else []
            # Nachlesen jedes Gegenschritt-Ziels am Satzende, im selben Batch (Re-Review Block 3, I-1)
            ende = list({ziel_schluessel(*resolved[i])[0]: lesen[i] for i in sorted(lesen)}.items())
            # dahinter (zuletzt, damit ein Fehler die Werte nicht kostet): welches Plugin an einer rohen Plugin-Adresse
            # sitzt (Phase 8, A1-4/C-5)
            ende += list({("@plugin", ziel_schluessel(*resolved[i])[0]): c for i in sorted(lesen)
                          if (c := _plugin_am_ziel(*resolved[i])) is not None}.items())
            # direkt vor dem ersten Senden, nach allem, was noch ablehnen kann (Phase 8, D-6 und S-2): sitzt der Fokus
            # nicht, geht nichts an FL
            fokus = _fokus_tor(bridge, resolved)
            if isinstance(fokus, str):
                return Result("fehler", [], fokus)
            auswahl = _auswahl_tor(bridge, resolved)      # ebenso: ui.cut in der Piano Roll tut nichts
            if auswahl:
                return Result("fehler", [], " ".join(t for t in (auswahl, _fokus_zurueck(bridge, fokus)) if t))
            mit_vorne = any(a.route in SATZ_VORNE for a, _ in resolved)
            if mit_vorne:       # ein Vordergrund für den ganzen Satz; zurück an die vorige App im finally
                keys.satz_beginn(fenster._Vorne(True))
            still = False       # FL schwieg: den Fokus nicht mehr über die Brücke zurückstellen (S-2)
            try:
                _ablauf(lauf, _teile(resolved, davor, danach, [c for _, c in ende]), resolved, calls, bridge, log, satz,
                        len(davor), darf_nach_vorne, lesen, len(ende), {i: f for i, (_, f) in haken.items()}, bestaetigt,
                        proben)
            except FLNotReachable:
                still = True
                raise
            finally:
                if mit_vorne:   # endet der Satz mit einem Dialog oder Popup, bleibt FL vorne (das ist sein Ergebnis)
                    bleibt = lauf.dialog is not None
                    vorne.update(keys.satz_ende(lassen=bleibt), bleibt=bleibt or not keys.NACH_SATZ_ZURUECK)
                # jede Antwort danach nennt, was das Tor tat (S-2); in die Stille oder einen Dialog nichts mehr
                zusatz["fokus"] = _fokus_zurueck(bridge, fokus, senden=not (still or lauf.beschaeftigt
                                                                            or lauf.dialog is not None))
            nachlesen = {**dict(ende), **dict(haken.values())}
            gw = []             # die Gegenschritte über den Leser, wenn der Satz gebucht wird (für „FL hat gerundet“)
            fokus_text = zusatz["fokus"]
            verloren = lauf.beschaeftigt or lauf.verloren is not None
            if platzhalter:
                if nur_gegen and verloren:   # Ende unbekannt: ohne Gegenschritte, das Rückgängig fragt (Re-Review m1)
                    buch.platzhalter(satz, unsicher=True)
                elif nur_gegen:     # mit Projekttitel und Gegenschritten (Review Block 3, I1)
                    gw = gegen_werte(resolved, lauf.alt, _zurueck(lauf, resolved, ende, bridge, haken), nachlesen, bridge)
                    buch.platzhalter(satz, titel=lauf.vor[0] if lauf.vor else None, gegen_wert=gw,
                                     nicht_zurueck=["%s (FL führt das nicht im Verlauf)" % _lesbar(*resolved[i])
                                                    for i in ohne_gegen if i < lauf.fertig] + lauf.fremd)
                else:
                    buch.platzhalter(satz)
            basis = ausgang(lauf)       # gebucht wird nach der Basis, bevor geprüft wird, ob FL noch läuft
            buchung = ENTSCHEIDUNG[basis].buchung
            if buchung == "unsicher":   # VERLOREN: schon in _ablauf, hier nicht noch einmal
                if basis is Ausgang.BESCHAEFTIGT and lauf.gesendet is not None and log is not None:
                    log.unsicher()      # wie bei FLNotReachable: kein Eintrag, das naechste Rueckgaengig fragt
            elif buchung == "buchen" and log is not None:   # weniger als k Ergebnisse davor: buchen legt nichts an
                gegen = [g for g in alle_gegen[:lauf.fertig] if g]
                gegen_von = [_lesbar(a, p) for (a, p), g in zip(resolved, alle_gegen[:lauf.fertig]) if g]
                # dazu der Satz eines Klick-Eintrags ohne Rückweg (ziel.nicht_zurueck, aus der Karte; Task 15)
                nicht = list(dict.fromkeys([t for a, _ in resolved[:lauf.fertig]
                                            if (t := NICHT_ZURUECK.get(a.id) or a.ziel.get("nicht_zurueck"))] + lauf.fremd))
                gw = gegen_werte(resolved, lauf.alt, _zurueck(lauf, resolved, ende, bridge, haken), nachlesen, bridge)
                log.buchen(satz, lauf.vor, lauf.nach, gegen, bridge=bridge, **({"nicht_zurueck": nicht} if nicht else {}),
                           gegen_wert=gw,
                           gegen_von=gegen_von, vollstaendig=(lauf.fertig == n and lauf.fehler is None
                                                              and not lauf.ende_unklar and lauf.dialog is None),
                           gelaufen=lauf.fertig)
                if lauf.ende_unklar:    # Satzende unsicher (Nachlauf scheiterte, sein Dialog): das naechste Rueckgaengig fragt
                    log.unsicher(dialog=lauf.dialog is not None)
        aus = Ausgang.FL_WEG if basis in (Ausgang.DIALOG, Ausgang.BESCHAEFTIGT) and _fl_beendet() else basis
        if aus is Ausgang.FL_WEG:   # FL weg, nicht beschaeftigt (M3)
            if owned:
                from fl_mcp import server
                server.reset_bridge(bridge)
            return _antwort(aus, lauf, resolved, str(menubar.FLNichtGefunden()))
        if aus is Ausgang.DIALOG:   # der Dialog ist das Ergebnis des Schritts; der Nutzer macht dort weiter (I3)
            rest = (" Die übrigen Schritte des Satzes habe ich nicht ausgeführt (%d von %d Schritten ausgeführt)."
                    % (lauf.fertig, n) if lauf.fertig < n else "")
            return _antwort(aus, lauf, resolved, _dialog_text(lauf.dialog, True) + rest)
        if aus is Ausgang.BESCHAEFTIGT:     # FL lebt, sein Hauptthread wartet: die MIDI-Verbindung bleibt (kein reset_bridge)
            # Erst AX (ein Dialog erklärt die Stille, I3), dann einmal das Systemprotokoll: nach einem Druck kann der
            # Satz gelaufen sein, also nie „noch einmal versuchen“ ohne „erst nachsehen“ (Review Block 1, I1).
            ohne_dialog = isinstance(lauf.stumm, FLStumm) and not _dialog_offen()
            gesperrt = ohne_dialog and midi_gesperrt()
            # Baurunde 9, B4: FL läuft und schweigt, kein Dialog, keine Sperre: vermutlich ein Hänger (bridge.HAENGT)
            grund = ("%s (%d von %d Schritten ausgeführt)" % (lauf.stumm, lauf.fertig, n)
                     if isinstance(lauf.stumm, FLNichtGesendet) else str(lauf.stumm) if isinstance(lauf.stumm, clicks.NachDemKlick)
                     else GESPERRT_NACHSEHEN if gesperrt else HAENGT if ohne_dialog and lauf.stumm.haengt
                     else BESCHAEFTIGT_HINWEIS)
            return _antwort(aus, lauf, resolved, grund + (_vielleicht_gelaufen(lauf.gesendet, marke, any(mit_gegen))
                                                          if lauf.gesendet else ""))
        if aus is Ausgang.UNFERTIG:   # ob der Schritt lief, weiss niemand: keine Zahl
            rest = " Die übrigen Schritte des Satzes habe ich nicht ausgeführt." if lauf.fertig + 1 < n else ""
            return _antwort(aus, lauf, resolved, str(lauf.aussen_fehler) + rest)
        if aus in (Ausgang.GELAUFEN, Ausgang.ABGELEHNT):   # lief der Schritt (AussenGelaufen), kommen seine Einzelheiten mit
            return _antwort(aus, lauf, resolved,
                            "%s (%d von %d Schritten ausgeführt)" % (_aussen_text(lauf.aussen_fehler), lauf.fertig, n))
        if aus in (Ausgang.FL_FEHLER, Ausgang.VERLOREN):   # die Antwort baut der except-Zweig unten
            raise FLCallError(lauf.fehler.err, None if lauf.fehler.done is None else lauf.fertig)
        ohne = resolved if nur_ohne_verlauf else [resolved[i] for i in ohne_gegen]
        hinweis = " ".join(t for t in (_ohne_verlauf_hinweis(ohne) if ohne else "", fokus_text, _gerundet_text(gw)) if t)
        dialog = next((a for a, _ in resolved[:lauf.fertig] if a.oeffnet_dialog or _oeffnet_popup(a)), None)
        if dialog is not None:   # FL blieb ruhig (api, oder ein Dialog, der FL nicht anhält): offen ist, was AX zeigt
            hinweis = " ".join(t for t in (hinweis, _dialog_text(dialog, False)) if t)
        return _antwort(aus, lauf, resolved, hinweis)
    except FLNotReachable as e:
        if owned and bridge is not None and not isinstance(e, FLNichtGesendet):     # die Wache hielt an: Verbindung in Ordnung
            from fl_mcp import server
            server.reset_bridge(bridge)
        # Läuft FL und schweigt schon auf den Schritt selbst, erklärt es zuerst ein offener Dialog (live 15.12.2026: „Warnung“ von
        # general.dumpScoreLog), dann erst die Sperre durch macOS oder ein Hänger
        if isinstance(e, FLStumm) and e.haengt and not isinstance(e, FLNichtGesendet) and _dialog_offen():
            hinweis = _dialog_text(resolved[-1][0], False) or BESCHAEFTIGT_HINWEIS
        else:
            # „noch einmal versuchen“ nur bei einem Satz, der nur liest (nichts Schreibendes kann gelaufen sein)
            hinweis = nicht_erreichbar(e, nur_gelesen=all(a.lesend for a, _ in resolved))
        if isinstance(e, FLNichtGesendet):
            hinweis += " (%d von %d Schritten ausgeführt)" % (lauf.fertig, len(resolved))
        if lauf.gesendet is not None:
            if log is not None:
                log.unsicher()      # der naechste Rueckgaengig-Befehl fragt dann immer erst nach
            elif platzhalter and nur_gegen:     # Satz ohne Marker: sein Platzhalter fragt (Re-Review m1)
                buch.platzhalter(satz, unsicher=True)
            hinweis += _vielleicht_gelaufen(lauf.gesendet, marke, any(mit_gegen))
        elif platzhalter and isinstance(e, FLStumm) and not isinstance(e, FLNichtGesendet):
            # ein Satz nur ohne Verlauf ging an FL, FL schwieg: sein Platzhalter fragt, sonst nähme das nächste
            # Rückgängig still den Satz davor (Phase 8, C-4)
            buch.platzhalter(satz or ", ".join(a.id for a, _ in resolved), unsicher=True)
        zurueckgehalten = isinstance(e, FLNichtGesendet) and lauf.fertig == 0 and lauf.gesendet is None and not lauf.vor
        return Result("fehler", [], hinweis, (Ausgang.ZURUECKGEHALTEN if zurueckgehalten else Ausgang.UNERREICHBAR).value)
    except FLCallError as e:
        ran = "" if e.done is None else " (%d von %d Schritten ausgeführt)" % (e.done, len(resolved))
        hinweis = "FL meldet einen Fehler: %s%s" % (e.err, ran)
        if lauf.unklar is not None:
            hinweis += (" Ein Teil von „%s“ lief in FL, ich habe ihn nicht aufgezeichnet und kann ihn nicht "
                        "rückgängig machen; in FL selbst zurücknehmen (im Verlauf heißt er „%s“)."
                        % (lauf.unklar, marke)) + (VON_HAND if any(mit_gegen) else "")
        if lauf.verloren is not None:
            hinweis += _vielleicht_gelaufen(lauf.verloren, marke, any(mit_gegen))
        # nach dem Lauf, nicht nach e: ein FLCallError vor dem ersten Senden (z. B. das Fokus-Tor) ist nie VERLOREN
        verloren = lauf.fehler is not None and ausgang(lauf) is Ausgang.VERLOREN
        return Result("fehler", [], hinweis, (Ausgang.VERLOREN if verloren else Ausgang.FL_FEHLER).value)
    except Exception as e:  # letzte Rettung: ein Werkzeug wirft nie
        return Result("fehler", [], "Unerwarteter Fehler (%s): %s" % (type(e).__name__, e), Ausgang.UNERWARTET.value)
