"""keys-Route: Tastenkürzel als macOS-Tastaturereignis (CGEvent), NUR an FL (CGEventPostToPid mit FLs pid).

Läuft auf dem Mac, AUSSERHALB des FL-Batches, wie die Menüleiste (der Ausführer setzt den Schritt in seine
Undo-Klammer und wartet danach mit executor._nachlauf). Braucht dieselbe Bedienungshilfen-Freigabe wie menubar.

Kürzel-Format (fl_mcp.kombo, geteilt mit Katalog-Suche und Import): Kleinbuchstaben-Glieder mit "+", erst die Modifikatoren in der Reihenfolge cmd,
ctrl, opt, shift, dann genau eine Taste: Buchstabe, Ziffer, Satzzeichen als Zeichen selbst, f1–f20, enter, delete,
space, tab, left, right, up, down, home, end, pageup, pagedown; die Plus-Taste heißt "plus" ("cmd+plus"), weil "+"
der Trenner ist. Escape gibt es nicht (eine verirrte Escape-Taste kann Claudes eigenen Lauf in der Desktop-App
stoppen; einen FL-Dialog schließt fl_fenster). Zeichen-Tasten ordnet UCKeyTranslate dem aktuellen Tastaturlayout zu (US: z = 6,
deutsch: z = 16); braucht das Zeichen auf dem Layout Shift oder Option (deutsch "/" = Shift+7, "@" = Option+L), kommt
der Modifikator dazu. Ziffernblock-Tasten nimmt die Zuordnung nie; Escape und Vorwärts-Entfernen lehnt parse_combo
auch als Keycode ab.

Direkt vor jeder Taste: FL vorne (mit Erlaubnis geholt, 100 ms später nachgeprüft), kein Menü offen und kein Dialog
im Fokus (fokussiertes AX-Fenster modal, oder Rolle/Unterrolle AXDialog, AXSystemDialog, AXSheet, oder ein Sheet als
Kind; sonst ginge die Taste z. B. in „Änderungen speichern?“), und die pid gehört noch FL (menubar.fl_pid prüft
Programmpfad und Info.plist). Fail closed: kein FL-Fenster modal (alle in AXWindows), und die Taste geht ins
Projektfenster: das fokussierte Fenster trägt FLs Projekttitel („<Projekt> - FL Studio[ Jahr]“; der Titel aus FLs
Projekt-Info, F11, nicht der Dateiname; die Route liest ihn direkt vor der Taste über die Brücke, nach der AX-Prüfung
auf Menü und Dialog) und ist AXMain oder gleich dem AXMainWindow der App, oder, wenn macOS gar
kein Hauptfenster kennt, hat die Unterrolle des Projektfensters; FL zeichnet seine Oberfläche selbst, ein eigenes
Dialogfenster muss keine Dialog-Rolle tragen (Regeln 1–6 in _dialog_lesen, aufgerufen über _kein_dialog; Live-Abnahme
Block 0 ersetzt Finale Fix-Welle I4). Ohne fokussiertes Fenster: keine Taste. Jeder AX-Fehler außer „Attribut fehlt“/„kein
Wert“ in dieser Prüfung: keine Taste (menubar.AXUnklar); nur „Element ungültig“ (AX_UNGUELTIG) bekommt vorher genau ein
zweites Lesen nach AX_NOCHMAL s, dessen Urteil gilt (Baurunde 4, B10). Jede Ablehnung nennt, was AX meldete. In vorab
gilt die Hauptfenster-Bedingung nur, wenn FL schon vorne ist: eine inaktive App meldet womöglich kein Hauptfenster
(macOS); geprüft wird dann direkt vor der Taste.
Grenze: AXWindows zeigt nur Fenster des aktuellen Space; ein modaler FL-Dialog auf einem anderen Space bleibt unsichtbar.
Gesperrter Bildschirm oder AX ohne echte Fenster (Rolle nicht AXWindow, kein AXModal): keine Taste (MacGesperrt,
AXFensterUnklar; live 2026-10-29 unter dem Sperrbildschirm: AXWindows nur ein AXApplication-Element „FL Studio“).
Live 2026-10-28: ein modales FL-Fenster „Warnung“ (Audio-Gerät) meldete AXWindow/AXUnknown, AXModal True, AXMain False;
die Brücke antwortete dabei weiter. Liegen FL-Fenster auf einem anderen Space („Welcome to FL Studio“, „Einstellungen -
MIDI-Ein- / Ausgangsgeräte“), meldet das fokussierte Projektfenster „Claude Test - FL Studio 2026“ AXMain False und die
App kein AXMainWindow (Regel 5). „Claude Test“: Datei Project_1.flp, Info-Titel und Fenstertitel „Claude Test“; der
Fenstertitel folgt also dem Info-Titel, wenn einer gesetzt ist.
Live 2026-11-05 (tests/live/test_final_fix_live.py -k dialog_probe, data/abnahme/final_fix_nacht.json): ein FL-Dialog auf dem
aktuellen Space („Pattern 1 Name“, „Remix“) ist ein eigenes AX-Fenster: AXWindow/AXUnknown, AXModal True, AXMain False, nicht
AXMainWindow. Die Prüfung lehnt ab (Regel 1), der Ausführer meldet ok mit dem Dialog-Hinweis und der fl_fenster-id; Escape an
FLs pid schließt beide ohne Auswahl. Mit FL vorne und Projektfenster im Fokus meldete FL in diesem Lauf AXMain False und kein
AXMainWindow (Regel 5; Tasten gehen). Gefragt wurde die Brücke dabei nicht (kein Aufruf bei offenem Dialog, Absturz 2026-11-01).
LIVE OFFEN: Piano Roll f zeigte mit und ohne „Tastatur als Klaviatur“ keine sichtbare Wirkung (keine Ereignisspur offen, 2026-11-05): kein Urteil.
LIVE OFFEN (Block 7): ein modaler FL-Dialog auf einem anderen Space: vermutet, nicht geprüft, dass FL dann das
Projektfenster sperrt und die Taste nie im Dialog ankommt; weicht ein gesetzter Info-Titel vom Fenstertitel ab (etwa wenn FL im Fenster den Dateinamen zeigt oder der
Info-Titel nach dem Öffnen geändert wurde), lehnt die Prüfung jede Taste ab (fail closed): messen, was FL dann zeigt.

ziel = {"combo": str, "fenster": str | None}. fenster ist das Fenster, in dem die Taste wirken soll (mixer,
channelrack, playlist, pianoroll, browser): vor der Taste zeigt und fokussiert der Schritt es über die API und prüft
ui.getFocused. Fenster-Tasten wie F9 (Mixer) haben kein fenster: das Zielfenster vorher zu fokussieren, hieße bei
einer Umschalt-Taste, es wieder zu schließen.

Live (FL 26.1.3, Projekt "Claude Test", tests/live/test_keys_live.py):
- NSWorkspace.frontmostApplication bleibt ohne Run-Loop beim alten Stand (FL vorne, NSWorkspace sagt weiter
  Chrome; der MCP-Server hat keine Run-Loop). Darum fragt is_fl_frontmost FL selbst: AXFrontmost an FLs AX-Element,
  frisch je Aufruf (live True 0.04-0.2 s nach dem Aktivieren, False sofort nach dem Wechsel zur vorigen App).
- NSRunningApplication.activateWithOptions_ holt FL aus einem Hintergrund-Prozess nach vorne (live 0.04-0.2 s).
- Im Hintergrund meldet FL KEIN Fenster als fokussiert (ui.getFocused überall 0, getFocusedFormID -1); beim
  Aktivieren stellt es sein zuletzt fokussiertes Fenster wieder her. Darum prüft der Schritt das Zielfenster erst,
  wenn FL vorne ist. ui.setFocused wirkt sofort: ui.getFocused im selben Batch sieht schon den neuen Fokus.
- F9 per CGEventPostToPid (Flags 0, ohne Fn-Bit) wirkt: Mixer zu oder nicht fokussiert -> Mixer sichtbar und
  fokussiert; Mixer fokussiert -> Mixer zu, Fokus auf das vorige Fenster. Kein Verlaufs-Eintrag.
- FL verarbeitet die gepostete Taste asynchron: das erste Lesen direkt danach sah noch den alten Fokus, der neue
  kam nach 0.06-0.13 s. Darum gilt für einen Tasten-Schritt derselbe Nachlauf wie nach einem Menüpunkt.
- Modifikatoren: die Flags am Tasten-Ereignis (CGEventSetFlags) reichen, ohne eigene Modifikator-Ereignisse.
  Pfeile tragen dazu NumericPad und SecondaryFn, Home/End/Bild auf/ab SecondaryFn, wie echte Hardware (Finale
  Fix-Welle M16; live 2026-11-05: Pfeil ab im Channel Rack wählt Kanal 0 -> 1, sichtbar nach 0,82 s über den Ausführer).
  opt+f8 (Menü „Ansicht (V) › Browser (B)“) blendete den sichtbaren, nicht fokussierten Browser nach 0.02-0.05 s
  aus; der Plugin Picker (blankes F8) blieb zu. Kein Verlaufs-Eintrag.
- FLs Hauptfenster ist das einzige AX-Fenster (Mixer, Channel Rack usw. liegen darin): AXWindow, Unterrolle
  AXUnknown, AXModal False, auch wenn der Mixer fokussiert ist; es besteht die Dialog-Prüfung.
- „Optionen › Tastatur als Klaviatur“ (FLs Standard, Häkchen an): Einzeltasten werden zu Noten, kein Befehl (2026-11-05,
  Hinweisfeld „Note aus: C#4“ bei S im Mixer, Solo bleibt aus). NOTENTASTEN sind gemessen; solange das Häkchen an ist,
  geht keine davon raus, sonst meldete der Schritt ok, ohne dass etwas geschah; ebenso GESCHLUCKT (ohne Note). Modifikatoren
  kommen durch.
"""

import functools
import re
import time
from time import monotonic as _uhr

from fl_mcp.kombo import (CMD, CTRL, ESCAPE_TEXT, FN, HARDWARE_FLAGS, MODIFIKATOREN, NUMPAD, OPT,  # noqa: F401
                          SHIFT, TASTEN, KomboFehler, ist_kombo, to_mac, zerlege)        # (Format: kombo)
from fl_mcp.routes import AussenBeschaeftigt, AussenFehler, menubar

ZIFFERNBLOCK = {0x41, 0x43, 0x45, 0x47, 0x4B, 0x4C, 0x4E, 0x51, 0x52, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
                0x5B, 0x5C}
GESPERRT = {0x35: ESCAPE_TEXT,                                          # gehen nie raus, egal woher der
            0x75: "Vorwärts-Entfernen sende ich nicht."}                   # Keycode kommt
DIALOG_ROLLEN = {"AXDialog", "AXSystemDialog", "AXSheet"}
# Projektfenster (Regeln 3 und 5): Titel „<FLs Projekttitel> - FL Studio[ Jahr]“. FLs Projekttitel ist der Titel aus der
# Projekt-Info (F11, general.getProjectTitle), nicht der Dateiname. Ist er leer (keiner gesetzt) oder noch nicht da (die
# Vorab-Prüfung vor der Brücke), gilt nur das allgemeine Muster. Unterrolle ohne bekanntes Hauptfenster wie live
# gemessen (FL meldet sein Projektfenster als AXUnknown; AXStandardWindow, falls es das einmal tut).
PROJEKTFENSTER = re.compile(r".+ - FL Studio( \d{4})?")
PROJEKT_UNTERROLLEN = {"AXStandardWindow", "AXUnknown"}
JEDES_PROJEKT = ""         # projekt für _kein_dialog, wenn FLs Titel (noch) nicht da ist: nur das allgemeine Muster
TITEL_FEHLT = ("FLs Projekttitel ist nicht lesbar (%s); ohne ihn erkenne ich das Projektfenster nicht und drücke keine "
               "Taste.")

FENSTER = {"mixer": "widMixer", "channelrack": "widChannelRack", "playlist": "widPlaylist",
           "pianoroll": "widPianoRoll", "browser": "widBrowser"}

# Fokus (Nachtlauf 2026-11-05): Mit FL vorne fokussiert ui.setFocused Channel Rack, Playlist und Mixer sofort, nur vom Browser
# aus kommen Mixer und Playlist nie durch (sechsmal gemessen), über das Channel Rack schon. Mit FL hinten wirkt setFocused
# nicht. Die alte Sperre der Mixer-Tasten (Schritt 0/0b, 2026-10-31/-11-01) beruhte auf genau diesen zwei Dingen: Fokus vom
# Browser aus und S als Note (NOTENTASTEN), der Mixer selbst nimmt Tasten an.
FOKUS_UMWEGE = ("widChannelRack", "widPlaylist")
FOKUS_WARTEN = 0.25        # s nach ui.setFocused, bis ui.getFocused es zeigt (gemessen sicher ab 0,2 s)

# Tastatur als Klaviatur: diese Einzeltasten des Katalogs spielen eine Note (Nachtlauf 2026-11-05, je einmal im
# fokussierten Mixer, Hinweisfeld „Note aus: …“, deutsches Layout, FL ordnet nach Tastenort zu). Gemessen ohne Note, also
# nicht hier: f, k, 8, Modifikator-Kürzel, shift+c/g/i/0/4, benannte Tasten. Andere Einzeltasten gibt der Katalog nicht her.
NOTENTASTEN = frozenset("bcdeghjmopstyz5679")
# Tasten ohne Note, die FL bei diesem Häkchen trotzdem schluckt, je Fenster (Nachtlauf 2026-11-05, data/abnahme/keys_klaviatur_fenster.json):
# Piano Roll k: mit Häkchen keine Note und Kanal 0 bleibt (3 Messungen), ohne Häkchen Kanal 0 -> 1. Nicht hier: Playlist 8 (Befehl kommt an);
# Piano Roll f (keine sichtbare Wirkung in beiden Stellungen, keine Ereignisspur offen: kein Urteil, LIVE OFFEN).
GESCHLUCKT = frozenset({("k", "pianoroll")})
KLAVIATUR = ["Optionen (O)", "Tastatur als Klaviatur"]
KLAVIATUR_AN = ("„Optionen › Tastatur als Klaviatur“ ist an: Die Taste „%s“ spielt dann in FL nur eine Note, der Befehl käme nicht "
                "an. Ich sende nichts. Erst den Menüpunkt menue.optionen.tastatur_als_klaviatur ausschalten und danach wieder "
                "ein, oder den Weg über die API nehmen, wenn es einen gibt.")
KLAVIATUR_GESCHLUCKT = ("„Optionen › Tastatur als Klaviatur“ ist an: Die Taste „%s“ schluckt FL dann in diesem Fenster, der Befehl käme nicht "
                        "an. Ich sende nichts. Erst den Menüpunkt menue.optionen.tastatur_als_klaviatur ausschalten und danach wieder "
                        "ein, oder den Weg über die API nehmen, wenn es einen gibt.")

NACHPRUEFEN = 0.1          # s nach dem Aktivieren: ist FL dann noch vorne?
# AX-Fehler „Element ungültig“: Live 15.11.2026 (Block K, Step9.nach_rueckgaengig) scheiterte genau eine Lesung der
# Dialog-Prüfung damit, in dem Augenblick, in dem FLs Anzeige nach einem Rückgängig verschwand (2 von 3 Läufen). Die
# Prüfung liest dann einmal nach AX_NOCHMAL s neu; scheitert auch das, lehnt sie ab wie bisher (_kein_dialog). Die Pause
# läuft über time.sleep (nicht fenster._warten wie sonst in der Schutz-Schicht); Unit-Tests ersetzen keys.time.sleep.
AX_UNGUELTIG = -25202
AX_NOCHMAL = 0.1           # s
VORNE_FRIST = 2.0          # s: so lange darf das Aktivieren dauern
GEDRUECKT = 0.01           # s zwischen Taste runter und hoch
# Zeit (time.monotonic) von Claudes letzter eigener Taste (_posten). Sie steht auch in der Sitzungs-Quelle, die
# fenster.unruhe als „getippt“ liest; ein Ereignis dort, das nicht jünger ist als sie, zählt nicht als fremdes Tippen.
EIGENE_TASTE = float("-inf")

# Schutz gegen Diktat und Tippen (Phase 4/5, Task 14; gemessen 28.10.: Holt Claude FL für eine Taste nach vorne, während
# der Nutzer diktiert oder tippt, landet sein Text als Tastenkürzel in FL). Vor dem Holen und direkt vor jeder Taste,
# auch wenn FL schon vorne ist, prüft die Route fenster.unruhe (_eingabe_ruhig). Dazu der Satz-Vordergrund: Der
# Ausführer reicht je Satz EIN fenster._Vorne herein (satz_beginn); FL kommt darüber nach vorne (vorige App gemerkt; ist
# sie unbekannt, wird FL nicht geholt), und satz_ende gibt der vorigen App den Vordergrund zurück. Außerhalb eines
# Satzes (send_keys direkt, Abnahme-Geschirr) bleibt FL wie bisher vorne.
NACH_SATZ_ZURUECK = True   # False: FL bleibt nach einem Satz vorne (Frage 1 an den Nutzer)
_SATZ = None               # das fenster._Vorne des laufenden Satzes, sonst None
EINGABE_GRUND = {"modifikator": "eine Modifikator- oder die Diktat-Taste wird gehalten", "tasten": "letzte Taste vor %.2f s",
                 "diktat": "Diktat-Taste vor %.1f s losgelassen"}

NICHT_VORNE = ("FL ist nicht im Vordergrund; Tastenkürzel gehen nur an FL, wenn es vorne ist, und von hier aus "
               "hole ich es nicht nach vorne. Bitte FL nach vorne holen.")


class UngueltigeKombo(AussenFehler, KomboFehler):
    """Ein Tastenkürzel ausserhalb des Formats; deutsche Meldung, geht so an Claude."""


class NotFrontmost(AussenFehler):
    """FL ist nicht vorne (und darf nicht oder ließ sich nicht nach vorne holen): keine Taste gesendet."""


class EingabeLaeuft(AussenFehler):
    """Es wird gerade getippt oder diktiert (fenster.unruhe: modifikator, tasten, diktat): keine Taste gesendet, FL nicht
    geholt. Vor dem Druck: Der Satz stoppt als abgelehnt, was schon lief, ist gebucht. grund: (Art, Sekunden)."""

    def __init__(self, grund: tuple):
        text = EINGABE_GRUND.get(grund[0], str(grund[0]))
        super().__init__("Es wird gerade getippt oder diktiert (%s); solange sende ich keine Taste an FL und hole es "
                         "nicht nach vorne, sonst landet dein Text als Tastenkürzel in FL. Nichts gesendet; gleich noch "
                         "einmal versuchen." % (text % grund[1] if "%" in text else text))
        self.grund = grund


class DialogOffen(AussenBeschaeftigt):
    """In FL ist ein Menü offen oder ein Dialog im Fokus: keine Taste gesendet. FL lebt (Familie „beschäftigt“);
    immer vor der Taste (vor_dem_druck): der Ausführer bucht, was schon lief. fakten: was AX meldete."""

    def __init__(self, fakten: str = ""):
        super().__init__("In FL ist ein Dialog oder Menü offen%s; ich drücke keine Taste hinein. Bitte in FL schließen."
                         % (" (%s)" % fakten if fakten else ""), vor_dem_druck=True)
        self.fakten = fakten


class KeinFensterImFokus(DialogOffen):
    """FL ist vorne, meldet aber kein fokussiertes Fenster (Regel 2 in _kein_dialog): keine Taste gesendet. Kein Dialog
    muss dafür offen sein, darum ein eigener Text (Task 0c); als Unterklasse fängt jedes `except DialogOffen` sie weiter."""

    def __init__(self):
        AussenBeschaeftigt.__init__(self, "FLs Projektfenster ist nicht im Fokus (FL meldet kein fokussiertes Fenster); ich "
                                    "drücke keine Taste. Ein Dialog muss dafür nicht offen sein. Bitte einmal in FLs "
                                    "Projektfenster klicken und noch einmal versuchen.", vor_dem_druck=True)
        self.fakten = "kein Fenster im Fokus"


class MacGesperrt(AussenFehler):
    """Der Bildschirm ist gesperrt: AX zeigt FLs Fenster dann nicht, ein Dialog wäre unsichtbar. Keine Taste (fail
    closed)."""

    def __init__(self):
        super().__init__("Der Mac ist gesperrt; FL-Dialoge sind dann nicht erkennbar, darum drücke ich nichts. "
                         "Den Nutzer bitten zu entsperren.")


class AXFensterUnklar(AussenFehler):
    """AX zeigt FLs Fenster nicht als Fenster (Rolle nicht AXWindow, oder ohne AXModal): ob ein Dialog offen ist, ist so
    nicht prüfbar. Keine Taste (fail closed). Live 2026-10-29 unter dem Sperrbildschirm: AXWindows hatte genau ein
    Element mit Rolle AXApplication, Titel „FL Studio“, ohne AXModal und Rahmen."""

    def __init__(self, fakten: str):
        super().__init__("Die Bedienungshilfen zeigen FLs Fenster nicht als Fenster (%s); ob in FL ein Dialog offen ist, "
                         "kann ich so nicht prüfen. Ich drücke nichts." % fakten)


class AnderesFenster(AussenFehler):
    """Vorne ist ein anderes FL-Fenster als das Projektfenster (z. B. die Einstellungen): keine Taste gesendet."""

    def __init__(self, titel, fakten: str):
        from fl_mcp.routes import fenster
        super().__init__("Ein anderes FL-Fenster ist vorne: %s; bitte das Projektfenster nach vorne holen. (AX: %s)"
                         % (fenster.titel_daten(titel or ""), fakten))


# --- dünne Mac-Schicht (Unit-Tests ersetzen genau diese Funktionen) ---

@functools.lru_cache(maxsize=1)
def _carbon():
    """TIS/UCKeyTranslate (HIToolbox) und CoreFoundation über ctypes; pyobjc bindet sie nicht."""
    import ctypes
    hi = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
    cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    hi.TISCopyCurrentKeyboardLayoutInputSource.restype = ctypes.c_void_p
    hi.TISCopyCurrentKeyboardLayoutInputSource.argtypes = []
    hi.TISGetInputSourceProperty.restype = ctypes.c_void_p
    hi.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hi.LMGetKbdType.restype = ctypes.c_uint8
    hi.LMGetKbdType.argtypes = []
    hi.UCKeyTranslate.restype = ctypes.c_int32
    hi.UCKeyTranslate.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32,
                                  ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_ulong,
                                  ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_uint16)]
    cf.CFDataGetBytePtr.restype = ctypes.c_void_p
    cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    eigenschaft = ctypes.c_void_p.in_dll(hi, "kTISPropertyUnicodeKeyLayoutData").value
    return ctypes, hi, cf, eigenschaft


def _layout_tabelle() -> dict[str, tuple[int, int]]:
    """Zeichen -> (Keycode, Flags) im aktuellen Tastaturlayout: ohne, mit Shift, mit Option, mit Option+Shift (die
    erste Ebene gewinnt); ohne Ziffernblock."""
    ctypes, hi, cf, eigenschaft = _carbon()
    quelle = hi.TISCopyCurrentKeyboardLayoutInputSource()
    if not quelle:
        raise AussenFehler("Tastaturlayout nicht lesbar; Zeichen-Tasten sende ich so nicht.")
    try:
        daten = hi.TISGetInputSourceProperty(quelle, eigenschaft)
        if not daten:
            raise AussenFehler("Tastaturlayout nicht lesbar; Zeichen-Tasten sende ich so nicht.")
        layout, art = cf.CFDataGetBytePtr(daten), hi.LMGetKbdType()
        tabelle: dict[str, tuple[int, int]] = {}
        # Modifier-Zustand = (EventModifiers >> 8) & 0xFF: shiftKey 0x0200 -> 2, optionKey 0x0800 -> 8
        for zustand, flags in ((0, 0), (2, SHIFT), (8, OPT), (10, OPT | SHIFT)):
            for code in range(128):
                if code in ZIFFERNBLOCK:
                    continue
                tot, n, puffer = ctypes.c_uint32(0), ctypes.c_ulong(0), (ctypes.c_uint16 * 4)()
                # kUCKeyActionDisplay = 3, kUCKeyTranslateNoDeadKeysMask = 1
                if hi.UCKeyTranslate(layout, code, 3, zustand, art, 1, ctypes.byref(tot), 4, ctypes.byref(n),
                                     puffer) == 0 and n.value == 1:
                    tabelle.setdefault(chr(puffer[0]), (code, flags))
        return tabelle
    finally:
        cf.CFRelease(quelle)


def _klaviatur_an() -> bool:
    """Häkchen an „Optionen › Tastatur als Klaviatur“ (AX, ohne ein Menü zu öffnen). Streng: Ein AX-Fehler am Häkchen ist
    AXUnklar (die Taste wird abgelehnt), nicht „kein Häkchen“ (Phase 8, A4-6)."""
    return menubar.haekchen(KLAVIATUR, streng=True)


def _gesperrt() -> bool:
    """Ist der Bildschirm gesperrt? Ohne Sitzungsdaten (keine Bildschirm-Sitzung) gilt er als gesperrt (fail closed)."""
    import Quartz
    d = Quartz.CGSessionCopyCurrentDictionary()
    return d is None or bool(d.get("CGSSessionScreenIsLocked"))


def _fl_ist_vorne() -> bool:
    """AXFrontmost an FLs AX-Element: frisch von FL (NSWorkspace wäre ohne Run-Loop veraltet)."""
    return bool(menubar.attribut(menubar.fl_element(), "AXFrontmost"))


def _aktivieren(pid: int) -> bool:
    """False: kein App-Objekt zu pid, oder macOS nimmt die Aktivierung nicht an."""
    from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return bool(app is not None and app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps))


def _posten(pid: int, keycode: int, flags: int) -> None:
    """Taste runter und hoch, nur an diesen Prozess (CGEventPostToPid, nie systemweit); das Hoch kommt immer."""
    import Quartz

    def taste(runter: bool) -> None:
        ev = Quartz.CGEventCreateKeyboardEvent(None, keycode, runter)
        Quartz.CGEventSetFlags(ev, flags)
        Quartz.CGEventPostToPid(pid, ev)
    global EIGENE_TASTE
    taste(True)
    try:
        time.sleep(GEDRUECKT)
    finally:
        taste(False)
        EIGENE_TASTE = _uhr()


# --- Logik ---

def parse_combo(combo: str) -> tuple[int, int]:
    """(Keycode, Flags) eines Kürzels im kanonischen Format (fl_mcp.kombo); alles andere ist ein deutscher ValueError
    (UngueltigeKombo, geht so an Claude)."""
    try:
        flags, taste = zerlege(combo)
    except KomboFehler as e:
        raise UngueltigeKombo(str(e)) from None
    if taste in TASTEN:
        return TASTEN[taste], flags | HARDWARE_FLAGS.get(taste, 0)
    zeichen = "+" if taste == "plus" else taste
    treffer = _layout_tabelle().get(zeichen)
    if treffer is None:
        raise UngueltigeKombo("Taste „%s“ gibt es auf dem aktuellen Tastaturlayout nicht." % zeichen)
    code, extra = treffer
    if code in GESPERRT:
        raise UngueltigeKombo(GESPERRT[code])
    return code, flags | extra


def is_fl_frontmost() -> bool:
    """Ist FL die App im Vordergrund? Frisch von FL gelesen; FL läuft nicht oder keine Freigabe: AussenFehler."""
    return _fl_ist_vorne()


def bring_fl_front(timeout: float = VORNE_FRIST) -> None:
    """Holt FL nach vorne und wartet, bis es vorne ist, höchstens timeout s; sonst NotFrontmost. Nimmt macOS die
    Aktivierung gar nicht an, sofort."""
    if not _aktivieren(menubar.fl_pid()):
        raise NotFrontmost("FL ist nicht im Vordergrund; macOS ließ es nicht aktivieren.")
    ende = time.monotonic() + timeout
    while not is_fl_frontmost():
        if time.monotonic() >= ende:
            raise NotFrontmost("FL ist nicht im Vordergrund; es ließ sich nicht nach vorne holen (nach %.1f s)."
                               % timeout)
        time.sleep(0.02)


def _eingabe_ruhig() -> None:
    """Niemand tippt oder diktiert gerade (fenster.unruhe), sonst EingabeLaeuft. Die Maus-Gründe gelten für Tasten
    nicht; meldet unruhe einen (er steht dort weiter vorne), zählt der erste Tasten-Grund dahinter."""
    from fl_mcp.routes import fenster
    grund = fenster.unruhe()
    if grund is not None and grund[0] not in fenster.TASTEN_GRUENDE:
        grund = fenster.unruhe_tasten()
    if grund is not None:
        raise EingabeLaeuft(grund)


def satz_beginn(vorne) -> None:
    """Der Ausführer reicht den Vordergrund des Satzes herein (ein fenster._Vorne für alle Tasten und Klicks des
    Satzes); bis satz_ende holt _vorne_sichern FL nur über ihn."""
    global _SATZ
    if _SATZ is not None:       # ein verschachtelter Satz verlöre still den Vordergrund des äußeren (S-N5)
        raise AussenFehler("Es läuft schon ein Satz mit eigenem Vordergrund; ein zweiter kann nicht darin beginnen. "
                           "Nichts gesendet.")
    _SATZ = vorne


def satz_ende(lassen: bool) -> dict:
    """Ende des Satzes: die vorige App kommt wieder nach vorne (wenn FL geholt wurde), außer lassen (der Satz endet mit
    einem Dialog oder Popup: das ist sein Ergebnis und soll nicht hinter der vorigen App verschwinden) oder
    NACH_SATZ_ZURUECK ist aus. Gibt die Fakten des Vordergrunds zurück (fl_geholt, vorige_app_zurueck, fl_vorne_s,
    getippt_waehrend_fl_vorne); ohne Satz-Vordergrund: nichts geholt, nichts zurückzugeben."""
    global _SATZ
    vorne, _SATZ = _SATZ, None
    if vorne is None:
        return {"fl_geholt": False, "vorige_app_zurueck": None, "fl_vorne_s": None, "getippt_waehrend_fl_vorne": None}
    if lassen or not NACH_SATZ_ZURUECK:
        vorne.bleibt()
    else:
        vorne._zurueck()
    return vorne.fakten()


def _vorne_sichern(darf_nach_vorne: bool) -> None:
    """FL ist vorne, oder es wird geholt (nur mit Erlaubnis, nur wenn gerade niemand tippt oder diktiert) und ist es
    100 ms später immer noch. In einem Satz über dessen Vordergrund (satz_beginn), sonst wie bisher direkt."""
    if is_fl_frontmost():
        return
    if not darf_nach_vorne:
        raise NotFrontmost(NICHT_VORNE)
    if _SATZ is None:
        _eingabe_ruhig()                # direkt vor dem Holen
        bring_fl_front()
        time.sleep(NACHPRUEFEN)
    else:
        from fl_mcp.routes import fenster
        try:                            # merkt die vorige App (unbekannt: FL wird nicht geholt); die Ruhe-Prüfung
            _SATZ.holen(_eingabe_ruhig)     # läuft erst danach, direkt vor dem Holen (das Lesen kann dauern, S-N2)
        except fenster.KlickAbgebrochen as e:
            raise NotFrontmost("%s Nichts gesendet." % getattr(e, "grund", e)) from None
    if not is_fl_frontmost():
        raise NotFrontmost("FL ist nicht im Vordergrund; es kam kurz nach vorne, war 100 ms später aber wieder "
                           "hinten. Keine Taste gesendet.")


def _fakten(fenster) -> dict:
    """Was AX über ein Fenster meldet (streng: jeder AX-Fehler außer „fehlt“/„kein Wert“ ist AXUnklar)."""
    return {n: menubar.attribut(fenster, n, streng=True) for n in ("AXTitle", "AXRole", "AXSubrole", "AXModal", "AXMain")}


def _echtes_fenster(w) -> dict:
    """Die AX-Fakten von w, wenn w ein echtes Fenster ist (Rolle AXWindow, AXModal True oder False). Ein Fenster mit
    Dialog-Rolle (AXDialog, AXSystemDialog, AXSheet) ist ein Dialog: DialogOffen; jede andere Form: AXFensterUnklar."""
    f = _fakten(w)
    if f["AXRole"] in DIALOG_ROLLEN:
        raise DialogOffen("Dialog-Fenster " + _text(f))
    if f["AXRole"] != "AXWindow" or not isinstance(f["AXModal"], bool):
        from fl_mcp.routes import fenster
        raise AXFensterUnklar("Rolle „%s“, Titel %s, AXModal %s" % (f["AXRole"], fenster.titel_daten(f["AXTitle"] or ""),
                                                                    f["AXModal"]))
    return f


def _text(f: dict) -> str:
    """„Titel“ (AXModal …, AXMain …, AXSubrole …); der Titel ist Daten aus FL, gekürzt und als solche vermerkt (Phase 8,
    A4-5)."""
    from fl_mcp.routes import fenster
    return "%s (AXModal %s, AXMain %s, AXSubrole %s)" % (fenster.titel_daten(f["AXTitle"] or ""), f["AXModal"],
                                                       f["AXMain"], f["AXSubrole"])


def ist_projektfenster(titel, projekt: str) -> bool:
    """Ist titel FLs Projektfenster „<projekt> - FL Studio[ Jahr]“? projekt ist FLs Projekt-Info-Titel (F11, Daten, kein
    Muster); leer (kein Info-Titel gesetzt): jedes „… - FL Studio[ Jahr]“ (PROJEKTFENSTER)."""
    if not isinstance(titel, str):
        return False
    if projekt == JEDES_PROJEKT:
        return PROJEKTFENSTER.fullmatch(titel) is not None
    return re.fullmatch(re.escape(projekt) + r" - FL Studio( \d{4})?", titel) is not None


def _projekttitel(bridge) -> str:
    """FLs Projekt-Info-Titel (general.getProjectTitle, F11), direkt vor der Taste gelesen; nicht lesbar oder kein
    Text: keine Taste (nie der Rückfall auf das allgemeine Muster)."""
    from fl_mcp.bridge import FLNotReachable
    if bridge is None:
        raise AussenFehler(TITEL_FEHLT % "keine Verbindung zu FL")
    try:
        titel = bridge.call("general.getProjectTitle")
    except FLNotReachable:
        raise
    except Exception as e:      # FL meldet einen Fehler, kaputte Antwort: fail closed
        raise AussenFehler(TITEL_FEHLT % e) from e
    if not isinstance(titel, str):
        raise AussenFehler(TITEL_FEHLT % ("FL meldet %r" % (titel,)))
    return titel


def _popup_pruefen(erlaubt: frozenset = frozenset()) -> None:
    """Kein FL-Popup offen, außer den Fenster-ids in erlaubt (die eigenen Popups einer Klick-Folge), und kein
    gesperrtes Fenster (fenster.gesperrte: nach einem eigenen Klick neu und nicht als Popup belegt, oder ein Titel aus
    SPERR_TITEL); die gesperrten sind nie erlaubt."""
    from fl_mcp.routes import fenster
    offen = [f for f in fenster.popups() if f.id not in erlaubt]
    gesperrt = fenster.gesperrte()
    if offen or gesperrt:
        raise DialogOffen("; ".join([*map(fenster.popup_text, offen), *map(fenster.sperr_text, gesperrt)]))


def _kein_dialog(hauptfenster: bool = True, projekt: str | None = None, erlaubte_popups: frozenset = frozenset()) -> None:
    """Die Dialog-Prüfung (_dialog_lesen: Regeln und Fehler dort). Schlägt das AX-Lesen dabei mit „Element ungültig“
    fehl (AX_UNGUELTIG: ein FL-Fenster verschwand gerade), wird die ganze Prüfung einmal nach AX_NOCHMAL s wiederholt;
    das Urteil des zweiten Lesens gilt, auch wenn es wieder dieser Fehler ist. Jeder andere Fehler gilt sofort. Das
    zweite Lesen lockert nichts: Es ist dieselbe Prüfung, und es liest auch den Window Server frisch (in der Wache teilt
    sich ein Blick sonst eine Lesung, fenster._GETEILT; die wird vorher verworfen, Prüfung Baurunde 4, M1)."""
    from fl_mcp.routes import fenster
    try:
        return _dialog_lesen(hauptfenster, projekt, erlaubte_popups)
    except menubar.AXUnklar as e:
        if e.err != AX_UNGUELTIG:
            raise
    time.sleep(AX_NOCHMAL)
    fenster._GETEILT.roh = None     # die Fensterliste von vor AX_NOCHMAL s gilt nicht mehr
    _dialog_lesen(hauptfenster, projekt, erlaubte_popups)


def _dialog_lesen(hauptfenster: bool, projekt: str | None, erlaubte_popups: frozenset) -> None:
    """Kein Menü offen, kein modales FL-Fenster, kein Dialog im Fokus; sonst DialogOffen (die Taste ginge dort hinein).
    hauptfenster (FL ist vorne): die Taste muss ins Projektfenster gehen, erkannt an FLs Projekttitel projekt (None:
    unbekannt, keine Taste); sonst AnderesFenster. Jede Ablehnung nennt, was AX meldete. Regeln (Live-Abnahme Block 0,
    ersetzt Finale Fix-Welle I4):
    1. irgendein FL-Fenster in AXWindows modal: DialogOffen mit seinem Titel; ein offenes Popup (fenster.popups, Window Server; AX meldet es nicht modal): ebenso,
       außer es steht in erlaubte_popups (Klick-Route: die Popups, die der vorige Klick derselben Folge geöffnet hat);
    2. kein fokussiertes Fenster (FL vorne): KeinFensterImFokus (eine DialogOffen mit eigenem Text); fokussiertes Fenster mit Dialog-Rolle oder Sheet: DialogOffen;
    3. fokussiertes Fenster AXMain oder gleich AXMainWindow, und es ist das Projektfenster (ist_projektfenster): ok;
    4. AXMainWindow ist ein anderes Fenster: AnderesFenster;
    5. kein Hauptfenster bekannt (live: FL hat Fenster auf einem anderen Space): ok nur für das Projektfenster
       (Unterrolle PROJEKT_UNTERROLLEN, nicht modal, ist_projektfenster), sonst AnderesFenster;
    6. jeder AX-Fehler außer „fehlt“/„kein Wert“: AXUnklar (fail closed, M6);
    0. davor: Bildschirm gesperrt (MacGesperrt), oder ein Eintrag in AXWindows bzw. das fokussierte Fenster ist kein
       AXWindow mit AXModal (AXFensterUnklar): fail closed (live 2026-10-29 unter dem Sperrbildschirm: AXWindows nur ein
       AXApplication-Element ohne Fenster-Fakten; Regeln 1–5 sahen dort nichts und ließen durch).
    Grenze: AXWindows zeigt nur Fenster des aktuellen Space; ein modaler FL-Dialog auf einem anderen Space bleibt
    unsichtbar (was eine Taste dann bewirkt: LIVE OFFEN im Modulkopf)."""
    if _gesperrt():
        raise MacGesperrt()
    app = menubar.fl_element()
    if menubar.menue_offen(app):
        raise DialogOffen("ein Menü ist offen")
    for w in menubar.attribut(app, "AXWindows", streng=True) or []:
        if menubar.attribut(w, "AXRole", streng=True) == "AXHelpTag":
            continue        # Hinweis-Blase (Tooltip): kein Fenster, kein Dialog; sie bleibt live stehen, wenn ihr Fenster weg ist
        _echtes_fenster(w)
        if menubar.attribut(w, "AXModal", streng=True):
            raise DialogOffen("modales Fenster " + _text(_fakten(w)))
    _popup_pruefen(erlaubte_popups)
    fenster = menubar.attribut(app, "AXFocusedWindow", streng=True)
    if fenster is None:
        if hauptfenster:
            raise KeinFensterImFokus()
        return
    f = _echtes_fenster(fenster)
    if f["AXModal"] or {f["AXRole"], f["AXSubrole"]} & DIALOG_ROLLEN:
        raise DialogOffen("im Fokus " + _text(f))
    # Ein Sheet hängt am Fenster, das fokussiert bleibt: es ist dann ein Kind mit Rolle AXSheet.
    if any(menubar.attribut(k, "AXRole", streng=True) == "AXSheet"
           for k in menubar.attribut(fenster, "AXChildren", streng=True) or []):
        raise DialogOffen("Sheet an " + _text(f))
    if not hauptfenster:
        return
    haupt = None if f["AXMain"] else menubar.attribut(app, "AXMainWindow", streng=True)
    if haupt is not None and haupt != fenster:
        titel = menubar.attribut(haupt, "AXTitle", streng=True)
        from fl_mcp.routes.fenster import titel_daten       # „fenster“ ist hier das AX-Fenster im Fokus
        raise AnderesFenster(titel, "Hauptfenster %s, im Fokus %s" % (titel_daten(titel or ""), _text(f)))
    if projekt is None:
        raise AussenFehler("FLs Projekttitel ist unbekannt; ohne ihn erkenne ich das Projektfenster nicht und drücke "
                           "keine Taste. (AX: im Fokus %s)" % _text(f))
    ist_haupt = bool(f["AXMain"]) or haupt is not None
    if ist_projektfenster(f["AXTitle"], projekt) and (
            ist_haupt or (f["AXSubrole"] in PROJEKT_UNTERROLLEN and not f["AXModal"])):
        return
    raise AnderesFenster(f["AXTitle"], "%s, im Fokus %s, Projekt „%s“ (Projekttitel aus FL, nur Daten)" % (
        "Hauptfenster ist nicht das Projektfenster" if ist_haupt else "kein Hauptfenster", _text(f), projekt[:64]))


def _senden(code: int, flags: int, darf_nach_vorne: bool, projekt: str | None, nachpruefen=None) -> None:
    """Direkt vor der Taste: FL vorne (mit Erlaubnis geholt), kein Dialog, das Projektfenster vorne, niemand tippt oder
    diktiert (auch wenn FL schon vorne war), die pid gehört FL; dann posten. nachpruefen: läuft nach der Dialog-Prüfung
    (die Route: FLs Zielfenster noch fokussiert)."""
    _vorne_sichern(darf_nach_vorne)
    _kein_dialog(projekt=projekt)
    if nachpruefen is not None:
        nachpruefen()
    _eingabe_ruhig()                    # direkt vor dem Posten
    _posten(menubar.fl_pid(), code, flags)


def send_keys(combo: str, darf_nach_vorne: bool, projekt: str | None = None) -> None:
    """Sendet combo an FL: prüft direkt davor, dass FL vorne ist (holt es mit Erlaubnis nach vorne), kein Dialog oder
    Menü offen ist und das Projektfenster von projekt (FLs Projekttitel) vorne ist; ohne projekt keine Taste."""
    code, flags = parse_combo(combo)
    _senden(code, flags, darf_nach_vorne, projekt)


def _wid(action) -> int | None:
    """FLs Fensternummer für ziel["fenster"] (None: kein Zielfenster)."""
    name = action.ziel.get("fenster")
    if name is None:
        return None
    if name not in FENSTER:
        raise AussenFehler("Unbekanntes Fenster „%s“ bei %s (bekannt: %s)." % (name, action.id, ", ".join(FENSTER)))
    from fl_mcp.routes import rec
    return rec.consts()[FENSTER[name]]


def _notentaste(combo: str) -> bool:
    """Spielt combo bei „Tastatur als Klaviatur“ eine Note (NOTENTASTEN, ohne jeden Modifikator)?"""
    return combo in NOTENTASTEN


def _klaviatur_sperre(action) -> None:
    """Eine Einzeltaste, die FL gerade als Note nähme oder in ihrem Fenster schluckte: ablehnen, bevor die Taste an FL geht."""
    combo = _combo(action)
    note, geschluckt = _notentaste(combo), (combo, action.ziel.get("fenster")) in GESCHLUCKT
    if (note or geschluckt) and _klaviatur_an():
        raise AussenFehler((KLAVIATUR_AN if note else KLAVIATUR_GESCHLUCKT) % combo)


def _fenster_fokussieren(bridge, action) -> None:
    """Das Zielfenster des Tasten-Schritts zeigen und fokussieren (fenster_fokussieren)."""
    fenster_fokussieren(bridge, _wid(action), action.ziel["fenster"])


def fenster_fokussieren(bridge, wid: int, name: str) -> None:
    """Zeigt und fokussiert FLs Fenster wid (name: für die Meldung) über die API und prüft ui.getFocused; sitzt es
    nicht, je ein Umweg über FOKUS_UMWEGE (vom Browser aus kommt FL sonst nicht weg); sonst AussenFehler (keine Taste,
    kein Klick). Auch für die Klick- und die Noten-Route."""
    from fl_mcp.bridge import FLCallError
    from fl_mcp.routes import rec
    try:
        r = bridge.batch([{"fn": "ui.showWindow", "args": [wid]}, {"fn": "ui.setFocused", "args": [wid]},
                          {"fn": "ui.getFocused", "args": [wid]}])
        if r[-1]:
            return
        for umweg in (rec.consts()[u] for u in FOKUS_UMWEGE):
            if umweg == wid:
                continue
            for w in (umweg, wid):
                bridge.call("ui.setFocused", w)
                time.sleep(FOKUS_WARTEN)
            if bridge.call("ui.getFocused", wid):
                return
    except FLCallError as e:
        raise AussenFehler("Fenster %s ließ sich nicht in den Vordergrund holen: FL meldet %s" % (name, e.err))
    raise AussenFehler("Fenster %s ließ sich nicht in den Vordergrund holen." % name)


def _noch_fokussiert(bridge, action) -> None:
    """Direkt vor der Taste: FLs Zielfenster hat noch den Fokus (ui.getFocused). Ein Klick in ein anderes FL-Unterfenster
    seit fenster_fokussieren lenkte die Taste sonst dorthin; die Ruhe-Prüfung zählt die Maus für Tasten nicht (Phase 8,
    A4-1). Sonst AussenFehler, nichts gesendet."""
    from fl_mcp.bridge import FLCallError
    name = action.ziel["fenster"]
    try:
        fokussiert = bridge.call("ui.getFocused", _wid(action))
    except FLCallError as e:
        raise AussenFehler("Fenster %s ließ sich direkt vor der Taste nicht nachprüfen: FL meldet %s. Nichts gesendet."
                           % (name, e.err)) from None
    if not fokussiert:
        raise AussenFehler("Fenster %s ist direkt vor der Taste nicht mehr fokussiert (in FL wurde wohl ein anderes "
                           "Fenster angeklickt); die Taste ginge dorthin. Nichts gesendet." % name)


def _combo(action) -> str:
    combo = action.ziel.get("combo")
    if not isinstance(combo, str):
        raise AussenFehler("Katalog-Eintrag %s hat kein Tastenkürzel (ziel „combo“)." % action.id)
    return combo


# Ruling 16.11. (Werkzeug-Dialoge der Piano Roll): FL stürzte am 16.11. zweimal ab (10:55 Flamer, Opt+F; 11:07
# Arpeggiator, Opt+A), jeweils wenige Sekunden nachdem ein eingebauter Werkzeug-Dialog der Piano Roll mit Escape über die
# Fenster-Route geschlossen war (data/abnahme/messung_phase45.json „N-b.absturz“, „N-b.absturz2“). Ursache seit Versuch
# V3 benannt (Protokoll 16.11. 11:23): Escape an den modalen Dialog mit FL hinten, danach AX-Lesen der Menüleiste. Bis die
# Behebung (fenster._escape nur mit FL vorne) live belegt ist, öffnet das Produkt keinen dieser Dialoge: die Gruppe N-b (data/abnahme/keys_noten.json, nur gemeinsam mit dem Nutzer),
# hier für die Tasten-Route, in clicks.WERKZEUG_ELEMENTE für die Klick-Route. Vorläufige Sperre
# (docs/bewusst-nicht-eingebaut.md); im Praxistest einmal vom Nutzer von Hand nachstellen, ohne die Brücke.
# AUFGEHOBEN (L10, Gruppe nb, Punkt 16): Flamer und Arpeggiator je 3-mal über die Route geöffnet und mit Escape nur bei
# FL vorne geschlossen, danach die Menüleiste gelesen, kein Absturz (data/abnahme/l10_nb.json); N-b danach live. Die Prüfung
# (_werkzeug_sperre) bleibt als Riegel stehen; leer heißt: nichts gesperrt.
WERKZEUG_GESPERRT: frozenset = frozenset()
WERKZEUG_TEXT = ("„%s“ öffnet einen Werkzeug-Dialog der Piano Roll. Den öffne ich vorläufig nicht: FL ist am 16.11. zweimal "
                 "abgestürzt, nachdem ein solcher Dialog (Flamer, Arpeggiator) mit Escape geschlossen war, während FL "
                 "nicht vorne lag; beim nächsten Lesen der Menüleiste stürzte FL ab. Das Schließen ist inzwischen "
                 "geändert (Escape nur mit FL vorne), aber live noch nicht belegt. "
                 "Bis dahin bitte in FL von Hand öffnen. Nichts an FL geschickt.")
QUANTISIEREN_TEXT = (" Bei Quantisieren ist kein Absturz gemessen; gesperrt ist es vorsorglich, weil es ebenfalls einen "
                     "Dialog der Piano Roll öffnet.")
VORSORGLICH = frozenset({"taste.piano_roll_quantize"})


def _werkzeug_sperre(action) -> None:
    """Vorläufige Sperre der Werkzeug-Dialoge der Piano Roll (WERKZEUG_GESPERRT): AussenFehler vor jedem Zugriff auf FL."""
    if action.id in WERKZEUG_GESPERRT:
        raise AussenFehler(WERKZEUG_TEXT % action.name_de + (QUANTISIEREN_TEXT if action.id in VORSORGLICH else ""))


def vorab(schritte: list, *, darf_nach_vorne: bool = False) -> None:
    """Prüfung, bevor ein Satz mit Tasten-Schritten irgendetwas an FL schickt: jedes Kürzel und Zielfenster gültig,
    Freigabe da, FL läuft, kein Menü offen und kein Dialog im Fokus (eine Taste ginge dort hinein), und FL vorne,
    wenn es nicht geholt werden darf. Geholt wird erst beim Senden. Zuerst die Sperre der Werkzeug-Dialoge."""
    for action, _ in schritte:
        _werkzeug_sperre(action)
    for action, _ in schritte:
        parse_combo(_combo(action))
        _wid(action)
    vorne = is_fl_frontmost()
    # Im Hintergrund: Hauptfenster erst direkt vor der Taste (FL dann vorne). FLs Projekttitel gibt es hier noch nicht
    # (vor der Brücke): das allgemeine Muster; genau mit FLs Titel prüft die Route direkt vor der Taste.
    _kein_dialog(hauptfenster=vorne, projekt=JEDES_PROJEKT)
    if not darf_nach_vorne and not vorne:
        raise NotFrontmost(NICHT_VORNE)
    for action, _ in schritte:
        _klaviatur_sperre(action)


def route(action, params: dict, bridge=None, frist: float | None = None, *, darf_nach_vorne: bool = False):
    """Route "keys": FL vorne (mit Erlaubnis geholt), kein Menü und kein Dialog (nur AX), Zielfenster gezeigt und
    fokussiert, FLs Projekttitel gelesen (für die Projektfenster-Prüfung), dann die Taste an FL. Die AX-Prüfung kommt vor
    allem, was FL über die Brücke fragt: bei offenem Menü schweigt die Brücke, das gäbe sonst einen Timeout
    (FLNotReachable) statt DialogOffen. Vor allem: die Sperre der Werkzeug-Dialoge der Piano Roll."""
    _werkzeug_sperre(action)
    code, flags = parse_combo(_combo(action))
    _vorne_sichern(darf_nach_vorne)
    _kein_dialog(hauptfenster=False, projekt=JEDES_PROJEKT)
    _klaviatur_sperre(action)
    nachpruefen = None
    if action.ziel.get("fenster") is not None:
        _fenster_fokussieren(bridge, action)
        nachpruefen = functools.partial(_noch_fokussiert, bridge, action)       # (Phase 8, A4-1)
    _senden(code, flags, darf_nach_vorne, _projekttitel(bridge), nachpruefen)


route.braucht_bruecke = True       # das Zielfenster wird über die FL-Verbindung des Satzes gezeigt
route.mit_vordergrund = True       # der Ausführer reicht darf_nach_vorne herein
vorab.mit_vordergrund = True
