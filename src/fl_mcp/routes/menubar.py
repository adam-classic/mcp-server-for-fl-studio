"""menubar-Route: FLs Menüleiste über die macOS-Bedienungshilfen (Accessibility, AX) lesen und Menüpunkte auslösen.

Läuft auf dem Mac, AUSSERHALB des FL-Batches (der Ausführer setzt die Schritte in seine Undo-Klammer).
Braucht die Bedienungshilfen-Freigabe für die App, die den Server startet (Datenschutz › Bedienungshilfen).

AX-Baum (live, FL 2026): Menüleiste → AXMenuBarItem → genau ein AXMenu → AXMenuItems; ein Untermenü-Punkt hat
wieder genau ein AXMenu als Kind. Trenner sind AXMenuItems mit Titel "" (und AXEnabled False). FL füllt alle
Untermenüs sofort: der ganze Baum ist lesbar, ohne ein Menü zu öffnen (live: ca. 730 Elemente in 0.5-0.7 s).
Tastenkürzel stehen in AXMenuItemCmdChar (Zeichen; F-Tasten und Pfeile als NS-Funktionstasten U+F700 ff.) und
AXMenuItemCmdModifiers (Bits: 1 Shift, 2 Option, 4 Control, 8 = OHNE Cmd).

Live (FL 26.1.3, Projekt "Claude Test", tests/live/test_menubar_live.py):
- Oben stehen Apple, FL Studio, Bearbeiten (E), Hinzufügen (A), Pattern (P), Ansicht (V), Optionen (O), Tools (T),
  Hilfe, sys_item (die Datei-Befehle stehen im Menü "FL Studio"). "Synth classic" führt Transistor Bass, ohne dass
  ein Menü je offen war. An den Trennern {"titel": ""} erkennt names.plugin_pfade die Plugin-Abschnitte von
  „Hinzufügen (A)“ und „Effekt (E)“ (tests/fixtures/fl_menubar.json, Ansicht „Kategorien“).
- AXPress auf einen Menüpunkt kommt nach ca. 0.1 s zurück, FL führt den Befehl aber erst DANACH aus: Kanal bzw.
  Slot und Verlaufs-Eintrag erscheinen 0.4-0.7 s nach dem Druck; eine Bridge-Anfrage dazwischen wartet ca. 0.4 s
  und liefert noch den alten Stand. Darum wartet der Ausführer nach einem Menü-Schritt (executor._nachlauf).
- Verlauf: jedes Einfügen ist EIN Eintrag (Generator: „Kanal einfügen“, Effekt ebenso Delta 1); general.undoUp
  nimmt ihn zurück. Das Delta zählt ab dem sichtbaren Kopf (Pos - (k - 1)): nach einem Undo ersetzt ein neuer
  Eintrag den Redo-Teil, und Pos bleibt gleich.
- Slot-Reihenfolge: ein Effekt landet in der aktiven Mixer-Spur (mixer.setActiveTrack) im ersten freien Slot, ein
  zweiter im nächsten freien (leere Spur 3: Slot 0, dann Slot 1).
- Offenes Menü (nur per AXPress auf "Hinzufügen (A)" geöffnet und per AXCancel auf sein AXMenu geschlossen, keine
  Tasten): AXPress kehrt sofort zurück; dann AXSelected True am Menütitel, 31 AXVisibleChildren im AXMenu (zu: 0),
  AXSelectedChildren der Menüleiste 1. Solange es offen ist, antwortet FL nicht über die Bridge (2 s Timeout):
  FLs Hauptthread steht. Kontextmenüs (AXMenu direkt unter der App) sind nicht live geprüft.

Sicherheit (Finale Fix-Welle Phase 3): AX nur an FLs geprüfter pid (fl_pid: Programmpfad frisch vom Kernel, dessen
eigenes .app trägt in der Info.plist FLs Kennung und nennt genau dieses Programm; kein Helfer im Bündel, M4/M5). Die
Prüfung „Menü offen?“ ist fail closed: jeder AX-Fehler außer „Attribut fehlt“/„kein Wert“ ist AXUnklar, nichts wird
gedrückt (M6). Lesen geschieht nur vor einem Druck: FLBeschaeftigt beim Lesen trägt vor_dem_druck (M2). Fehlt der
Pfad eines Einfügens per Name, liest vorab die Menüleiste einmal neu (M12).

Einfügen per Name (Task 10b, routes/einfuegen.py): ein Katalog-Eintrag mit ziel {"einfuegen": "generator"|"effekt"}
statt {"pfad"} nimmt den Pfad aus der eingelesenen Menüleiste (names.pfad_fuer), drückt ihn und liest den Namen aus
FL zurück; dafür bekommt route die FL-Verbindung und die Frist (braucht_bruecke). Generatoren ohne Plugin (Sampler,
Layer, Audio- und Automation-Clip) erkennt es am Kanal-Typ (Tabelle in einfuegen.py). Nebenwirkungen, die FLs Undo
NICHT zurücknimmt und die bleiben, wie sie sind: FL wählt den neuen Kanal aus (die vorige Kanal-Auswahl ist weg, auch
nach dem Undo) und kann das Channel Rack in den Vordergrund holen; beim Effekt bleibt die Spur die aktive Mixer-Spur.
"""

import difflib
import os
import re
import subprocess
import time

from fl_mcp.routes import AussenBeschaeftigt, AussenFehler

FL_BUNDLE = "com.image-line.flstudio"
# FL zeigt seine Datei-Befehle je nach Lauf unter „FL Studio“ (Task 10, Aufzeichnung) oder „Datei (F)“ (Task 8, live);
# der Katalog führt sie unter „Datei (F)“. Fehlt der genaue Pfad, wird nur diese erste Ebene getauscht.
DATEI_MENUES = ("Datei (F)", "FL Studio")
TIMEOUT = 2.0          # Sekunden, die AX auf FL wartet (AXUIElementSetMessagingTimeout)
WEG = " › "            # trennt die Ebenen eines Menüpfads in Meldungen
# Menüpunkte, die FL erst durch einen Schritt davor im selben Satz freigibt (live 19.11.: nach einem frischen FL-Start
# ist „Automation für zuletzt bearbeiteten Parameter“ gesperrt, bis ein Regler gesetzt ist, und FL gibt ihn rund 1 s
# danach frei). Die Vorprüfung prüft bei ihnen nur, dass es sie gibt; der Druck wartet höchstens FREIGABE_FRIST.
FREIGABE_IM_SATZ = {("Hinzufügen (A)", "Automation für zuletzt bearbeiteten Parameter (A)")}
FREIGABE_FRIST = 3.0
# AX-Fehlercodes (AXError.h; test_menubar prüft sie gegen pyobjc)
AX_OK = 0
AX_NICHT_FERTIG = -25204   # kAXErrorCannotComplete: FL hat nicht innerhalb von TIMEOUT geantwortet
AX_AUS = -25211            # kAXErrorAPIDisabled: keine Bedienungshilfen-Freigabe
AX_NICHT_DA = -25205       # kAXErrorAttributeUnsupported: das Element hat dieses Attribut nicht
AX_KEIN_WERT = -25212      # kAXErrorNoValue: das Attribut hat gerade keinen Wert
AX_UNGUELTIG = -25202      # kAXErrorInvalidUIElement: das Element gibt es nicht mehr (ein Menü oder Fenster schloss gerade)
AX_NOCHMAL = 0.1           # s: so lange vor dem einen zweiten Lesen nach AX_UNGUELTIG (wie keys.AX_NOCHMAL)
PS_UNLESBAR = "Die Prozessliste (ps) ließ sich nicht lesen (%s); ob FL Studio läuft, kann ich so nicht prüfen."


class FLNichtGefunden(AussenFehler):
    def __init__(self):
        super().__init__("FL Studio läuft nicht.")


class AXFreigabeFehlt(AussenFehler):
    def __init__(self, prozess: str):
        super().__init__("Bedienungshilfen-Freigabe fehlt für %s" % prozess)


class MenuNotFound(AussenFehler):
    """Ein Titel des Pfads fehlt; die Meldung nennt die Ebene und den nächstliegenden Eintrag dort."""


class MenuMehrdeutig(AussenFehler):
    """Mehrere Menüpunkte passen auf einen Titel mit Wert-Stelle: nichts drücken, nachfragen."""


class MenuGesperrt(AussenFehler):
    def __init__(self, pfad: list[str]):
        super().__init__("Menüpunkt „%s“ ist in FL gerade nicht verfügbar." % WEG.join(pfad))


class MenuSprache(AussenFehler):
    """FL läuft weder auf Deutsch noch auf Englisch (sprache.py): Für seine Menütitel gibt es keine Übersetzung."""
    def __init__(self):
        from fl_mcp import sprache
        super().__init__(sprache.GRUND + " Darum drücke ich keinen Menüpunkt.")


class MenuOffen(AussenFehler):
    def __init__(self):
        super().__init__("In FL ist gerade ein Menü offen; bitte erst schließen.")


class FLBeschaeftigt(AussenBeschaeftigt):
    """FL antwortet nicht innerhalb von TIMEOUT: sein Hauptthread hängt (Dialog, offenes Menü), FL lebt aber.
    Ohne Text: der Druck selbst kam nicht zurück (nach dem Druck); beim Lesen davor vor_dem_druck=True."""

    def __init__(self, text: str = "Menüpunkt ausgelöst, aber FL antwortet nicht (vermutlich ein offener Dialog).",
                 vor_dem_druck: bool = False):
        super().__init__(text, vor_dem_druck)


class AXUnklar(AussenFehler):
    """Eine Sicherheitsprüfung (Menü offen? Dialog im Fokus?) bekam einen AX-Fehler außer „Attribut fehlt“ oder
    „kein Wert“: nicht prüfbar, also nichts drücken (Finale Fix-Welle M6)."""

    def __init__(self, err: int, name: str):
        super().__init__("Die Bedienungshilfen melden Fehler %d bei „%s“; ob in FL ein Menü oder Dialog offen ist, "
                         "kann ich so nicht prüfen. Ich drücke nichts." % (err, name))
        self.err, self.name = err, name


# --- dünne AX-Schicht (Unit-Tests ersetzen genau diese Funktionen) ---

def _ax_vertraut() -> bool:
    import ApplicationServices as AS
    return bool(AS.AXIsProcessTrusted())


def _ws_pids() -> list[int]:
    """FL-Prozesse laut NSWorkspace. Achtung: die Liste frischt nur auf, wenn die Haupt-Run-Loop läuft
    (NSRunningApplication.h); im MCP-Server läuft keine, die Liste ist also ein alter Schnappschuss."""
    from AppKit import NSWorkspace
    return [int(a.processIdentifier()) for a in NSWorkspace.sharedWorkspace().runningApplications()
            if a.bundleIdentifier() == FL_BUNDLE and not a.isTerminated()]


def _lebt(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _info_plist(app: str) -> dict | None:
    """Die Info.plist eines .app-Bündels, frisch von der Platte; None, wenn sie fehlt oder unlesbar ist."""
    import plistlib
    try:
        with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f:
            info = plistlib.load(f)
    except Exception:          # fehlt, kein Zugriff, kaputt (plistlib wirft je nach Format verschiedene Fehler)
        return None
    return info if isinstance(info, dict) else None


def _ps_liste() -> list[tuple[int, str]]:
    """(pid, Programmpfad) aller Prozesse, frisch von ps. Nicht lesbar (Fehler, Frist, leer): AussenFehler statt [], denn
    leer hieße „FL läuft nicht“, und dann gäbe die Wache frei (Phase 8, A2-6, B-7, E-3). Lesbar nennt sie immer diesen Prozess."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,comm="], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError) as e:
        raise AussenFehler(PS_UNLESBAR % e) from e
    liste = []
    for zeile in out.splitlines():
        pid, _, pfad = zeile.strip().partition(" ")
        if pid.isdigit():
            liste.append((int(pid), pfad.strip()))
    if not liste:
        raise AussenFehler(PS_UNLESBAR % "keine Prozesse gelesen")
    return liste


def _programm_pfad(pid: int) -> str | None:
    """Programmpfad von pid, frisch vom Kernel (libproc proc_pidpath); None, wenn es pid nicht gibt."""
    import ctypes
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    lib.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    puffer = ctypes.create_string_buffer(4096)           # PROC_PIDPATHINFO_MAXSIZE
    n = lib.proc_pidpath(int(pid), puffer, 4096)
    return puffer.value.decode("utf-8", "replace") if n > 0 else None


def _ax_element(pid: int):
    import ApplicationServices as AS
    # Ein Timeout gilt nur für das Element, an dem er gesetzt ist; der am systemweiten Element ist der Standard
    # dieses Prozesses für alle anderen (sonst 6 s je Lesen, wenn FL hängt).
    AS.AXUIElementSetMessagingTimeout(AS.AXUIElementCreateSystemWide(), TIMEOUT)
    app = AS.AXUIElementCreateApplication(pid)
    AS.AXUIElementSetMessagingTimeout(app, TIMEOUT)
    return app


def _ax_lesen(el, name: str):
    """(Fehlercode, Wert) eines Attributs."""
    import ApplicationServices as AS
    return AS.AXUIElementCopyAttributeValue(el, name, None)


def _ax_aktion(el, name: str) -> int:
    import ApplicationServices as AS
    AS.AXUIElementSetMessagingTimeout(el, TIMEOUT)
    return AS.AXUIElementPerformAction(el, name)


def _eltern_pfade() -> list[str]:
    """Programmpfade dieses Prozesses und seiner Eltern, von innen nach aussen."""
    pfade, pid = [], os.getpid()
    for _ in range(40):
        if pid <= 1:
            break
        zeile = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True,
                               timeout=2).stdout.strip()
        if not zeile:
            break
        ppid, _, pfad = zeile.partition(" ")
        pfade.append(pfad.strip())
        pid = int(ppid)
    return pfade


# --- Logik ---

def _fl_pid() -> int | None:
    """Die pid von FL: erst aus NSWorkspace; findet die (vielleicht veraltete) Liste kein lebendes FL, frisch über
    ps, z. B. nachdem FL neu gestartet wurde (live: .../Contents/MacOS/OsxFL). Ungeprüft: fl_pid prüft die pid."""
    for pid in _ws_pids():
        if _lebt(pid):
            return pid
    return _fl_pid_aus_ps()


def _ist_fl_programm(pfad: str | None, plists: dict | None = None) -> bool:
    """Ist pfad FLs Hauptprogramm? Sein eigenes .app-Bündel (…/X.app/Contents/MacOS/programm) trägt in der Info.plist
    FLs Kennung (CFBundleIdentifier) und nennt genau dieses Programm (CFBundleExecutable); ein Helfer im selben
    Bündel oder ein anderes Bündel zählt nicht, gleich wo FL liegt (Finale Fix-Welle M4). plists: Zwischenspeicher
    je Bündel für einen Durchlauf."""
    m = re.fullmatch(r"(.+\.app)/Contents/MacOS/([^/]+)", pfad or "")
    if m is None:
        return False
    app, programm = m.groups()
    if plists is None or app not in plists:
        info = _info_plist(app)
        if plists is not None:
            plists[app] = info
    else:
        info = plists[app]
    return bool(info) and info.get("CFBundleIdentifier") == FL_BUNDLE and info.get("CFBundleExecutable") == programm


def _fl_pid_aus_ps() -> int | None:
    """Die pid des lebenden FL-Hauptprogramms, frisch über ps und die Info.plist seines Bündels."""
    plists: dict = {}
    for pid, pfad in _ps_liste():
        if _ist_fl_programm(pfad, plists) and _lebt(pid):
            return pid
    return None


def _prozess_name(pfade: list[str]) -> str:
    """Was macOS unter Datenschutz › Bedienungshilfen führt: das innerste .app-Bündel in der Elternkette
    (heute die claude.app von Claude Code); ohne .app der Programmname dieses Prozesses."""
    for p in pfade:
        apps = [t for t in p.split("/") if t.endswith(".app")]
        if apps:
            return apps[-1]
    return os.path.basename(pfade[0]) if pfade else "diesen Prozess"


def _attr(el, name: str, streng: bool = False):
    """Ein AX-Attribut; kein Wert oder nicht unterstützt: None. Gelesen wird nur VOR einem Druck (vor_dem_druck).
    streng (Sicherheitsprüfungen: Menü offen, Dialog im Fokus): jeder andere AX-Fehler ist AXUnklar, nicht None."""
    err, wert = _ax_lesen(el, name)
    if err == AX_OK:
        return wert
    if err == AX_AUS:
        raise AXFreigabeFehlt(_prozess_name(_eltern_pfade()))
    if err == AX_NICHT_FERTIG:
        raise FLBeschaeftigt("FL antwortet nicht auf die Bedienungshilfen (vermutlich ein offener Dialog).",
                             vor_dem_druck=True)
    if streng and err not in (AX_NICHT_DA, AX_KEIN_WERT):
        raise AXUnklar(err, name)
    return None                    # kein Wert / nicht unterstützt


def _kinder(el, streng: bool = False) -> list:
    return list(_attr(el, "AXChildren", streng) or [])


def _titel(el) -> str:
    return str(_attr(el, "AXTitle") or "")


def _untermenue(el, streng: bool = False):
    """Das AXMenu unter einem Menüpunkt (oder None)."""
    return next((k for k in _kinder(el, streng) if _attr(k, "AXRole", streng) == "AXMenu"), None)


def _punkte(el) -> list:
    """Die Einträge unter el: bei der Menüleiste ihre Menüs, sonst die Punkte in seinem AXMenu."""
    if _attr(el, "AXRole") == "AXMenuBar":
        return _kinder(el)
    menue = _untermenue(el)
    return _kinder(menue) if menue is not None else []


def _app():
    """FLs AX-Element über die geprüfte pid (fl_pid, Finale Fix-Welle M5)."""
    if not _ax_vertraut():
        raise AXFreigabeFehlt(_prozess_name(_eltern_pfade()))
    return _ax_element(fl_pid())


# --- öffentlich für die anderen Routen auf dem Mac (Tasten) ---

def ist_fl(pid: int) -> bool:
    """Gehört pid gerade FL? Frisch vom Kernel (Programmpfad) und von der Platte (Info.plist seines eigenen .app):
    FLs Kennung und dessen Hauptprogramm. Eine pid aus der veralteten NSWorkspace-Liste kann nach FLs Ende an einen
    anderen Prozess vergeben sein."""
    return _ist_fl_programm(_programm_pfad(pid))


def fl_pid() -> int:
    """FLs pid, geprüft (ist_fl); nennt die Liste eine neu vergebene pid, frisch über ps. Sonst FLNichtGefunden."""
    pid = _fl_pid()
    if pid is not None and not ist_fl(pid):
        pid = _fl_pid_aus_ps()
    if pid is None:
        raise FLNichtGefunden()
    return pid


def fl_element():
    """FLs AX-Element über die geprüfte pid; keine Freigabe: AXFreigabeFehlt, FL läuft nicht: FLNichtGefunden."""
    if not _ax_vertraut():
        raise AXFreigabeFehlt(_prozess_name(_eltern_pfade()))
    return _ax_element(fl_pid())


def attribut(el, name: str, streng: bool = False):
    """Ein AX-Attribut (None ohne Wert); keine Freigabe: AXFreigabeFehlt, FL antwortet nicht: FLBeschaeftigt.
    streng (für Sicherheitsprüfungen): jeder andere AX-Fehler außer „fehlt“/„kein Wert“ ist AXUnklar."""
    return _attr(el, name, streng)


def menue_offen(app) -> bool:
    """Ist in FL ein Menü oder Kontextmenü offen? (app: fl_element())"""
    return _offenes_menue(app, _menueleiste(app))


def _menueleiste(app):
    # streng: ein AX-Fehler an AXMenuBar bei laufendem FL ist AXUnklar, nicht „FL läuft nicht“ (Phase 8, A4-2)
    leiste = _attr(app, "AXMenuBar", streng=True)
    if leiste is None:
        raise FLNichtGefunden()
    return leiste


# NS-Funktionstasten (NSEvent.h) und Steuerzeichen -> Tasten des kanonischen Formats.
_FUNKTION = {0xF700: "up", 0xF701: "down", 0xF702: "left", 0xF703: "right", 0xF729: "home", 0xF72B: "end",
             0xF72C: "pageup", 0xF72D: "pagedown", **{0xF704 + i: "f%d" % (i + 1) for i in range(20)}}
_STEUER = {"\r": "enter", "\x03": "enter", "\t": "tab", " ": "space", "\x7f": "delete", "\x08": "delete",
           "+": "plus"}      # "+" ist der Trenner im Kombi-Format: die Plus-Taste heisst "plus" (wie parse_combo)


def _taste_von(zeichen) -> str | None:
    """Ein Kürzel-Zeichen als Taste; None für Tasten ausserhalb des Formats (z. B. Escape, Vorwärts-Entfernen)."""
    if not zeichen or len(zeichen) != 1:
        return None
    if ord(zeichen) in _FUNKTION:
        return _FUNKTION[ord(zeichen)]
    if zeichen in _STEUER:
        return _STEUER[zeichen]
    if zeichen.isprintable() and not zeichen.isspace() and zeichen != "⎋":
        return zeichen.lower()
    return None


def _taste(el) -> str | None:
    """Das eigene Kürzel eines Menüpunkts als "cmd+ctrl+opt+shift+taste" (Kleinbuchstaben, diese Reihenfolge)."""
    taste = _taste_von(_attr(el, "AXMenuItemCmdChar"))
    if taste is None:
        return None
    bits = int(_attr(el, "AXMenuItemCmdModifiers") or 0)
    mods = [m for m, an in (("cmd", not bits & 8), ("ctrl", bits & 4), ("opt", bits & 2), ("shift", bits & 1)) if an]
    return "+".join(mods + [taste])


def _knoten(el) -> dict:
    menue = _untermenue(el)
    if menue is not None:
        return {"titel": _titel(el), "kinder": [_knoten(k) for k in _kinder(menue)]}
    k = {"titel": _titel(el)}
    taste = _taste(el)
    if taste:
        k["taste"] = taste
    return k


def read_tree() -> list[dict]:
    """Die ganze Menüleiste. Knoten: {"titel", "kinder"}; Blatt: {"titel"} plus "taste", falls es ein eigenes
    Kürzel hat. Trenner bleiben als {"titel": ""}. Das Format liest names.NameIndex.from_fl."""
    return [_knoten(k) for k in _punkte(_menueleiste(_app()))]


# Titel mit Wert (Block 5, Prüfstand f3795ce): FL schreibt den aktuellen Wert in manche Menütitel („Tools › Zuletzt
# bearbeitet › Wert  (50%) einfügen (V)“). Der Katalog führt sie ohne ihn; das doppelte Leerzeichen ist die Wert-Stelle
# („Wert  einfügen (V)“). Gesucht wird dann mit einem festen Muster: die Teile davor und danach genau, dazwischen genau
# eine Klammer mit einer Zahl darin („(50%)“, „(-3,5 dB)“), Leerzeichen beliebig viele, aber mindestens eines.
WERT_STELLE = "  "
WERT_KLAMMER = r"\s+\([^()]*\d[^()]*\)\s+"


def _wert_muster(name: str):
    """Das Muster für einen Katalog-Titel mit Wert-Stelle, sonst None (dann zählt nur der genaue Titel)."""
    if WERT_STELLE not in name:
        return None
    links, rechts = name.split(WERT_STELLE, 1)
    return re.compile(re.escape(links) + WERT_KLAMMER + re.escape(rechts.lstrip()))


def _sprache(leiste) -> str:
    from fl_mcp import sprache
    return sprache.aus_titeln([_titel(k) for k in _punkte(leiste)])


def _gehe(leiste, pfad: list[str]):
    """Läuft über exakte Titel bis zum Element am Ende von pfad (Trenner sind nicht ansprechbar). Ein Titel mit
    Wert-Stelle trifft auch FLs Titel mit dem aktuellen Wert darin (_wert_muster); mehrere solche: MenuMehrdeutig.
    pfad ist deutsch (Katalog) oder aus FL gelesen; im englischen FL wird er hier übersetzt (sprache.menue_pfad)."""
    if pfad and _sprache(leiste) == "en":
        from fl_mcp import sprache
        pfad = sprache.menue_pfad(pfad)
    el = leiste
    for i, name in enumerate(pfad):
        punkte = _punkte(el)
        titel = [_titel(k) for k in punkte]
        treffer = next((k for k, t in zip(punkte, titel) if t and t == name), None)
        muster = _wert_muster(name) if treffer is None else None
        if muster is not None:
            passend = [(k, t) for k, t in zip(punkte, titel) if t and muster.fullmatch(t)]
            if len(passend) > 1:
                raise MenuMehrdeutig("Mehrere Menüpunkte passen zu „%s“ unter „%s“: %s; ich drücke keinen. Frag "
                                     "den Nutzer, welcher gemeint ist." % (name, WEG.join(pfad[:i]) or "Menüleiste",
                                                                          ", ".join("„%s“" % t for _, t in passend)))
            treffer = passend[0][0] if passend else None
        if treffer is None:
            ebene = WEG.join(pfad[:i]) or "Menüleiste"
            nah = difflib.get_close_matches(name, [t for t in titel if t], n=1, cutoff=0)
            raise MenuNotFound("Menüpunkt „%s“ nicht gefunden unter „%s“%s" % (
                name, ebene, "; meintest du „%s“?" % nah[0] if nah else "."))
        an = _attr(treffer, "AXEnabled")
        if an is not None and not an:
            raise MenuGesperrt(pfad[:i + 1])
        el = treffer
    return el


def list_menu(pfad: list[str]) -> list[str]:
    """Die Titel unter pfad ([] = die Menüs der Menüleiste), ohne Trenner."""
    return [t for t in (_titel(k) for k in _punkte(_gehe(_menueleiste(_app()), pfad))) if t]


def _offenes_menue(app, leiste) -> bool:
    """Ist in FL ein Menü offen (der Nutzer ist gerade in einem Menü oder Kontextmenü)? Sicherheitsprüfung: jeder
    AX-Fehler außer „fehlt“/„kein Wert“ ist AXUnklar (nicht prüfbar heißt nicht „zu“). Nur bei „Element ungültig“
    (AX_UNGUELTIG: ein Menü schloss gerade; Live T14, das Zurückdrücken von „Optionen › Metronom“ kurz nach dem ersten
    Druck) wird die ganze Prüfung einmal nach AX_NOCHMAL s mit frisch gelesener Leiste wiederholt; deren Urteil gilt,
    auch wenn es wieder dieser Fehler ist (wie keys._kein_dialog)."""
    try:
        return _menue_offen_lesen(app, leiste)
    except AXUnklar as e:
        if e.err != AX_UNGUELTIG:
            raise
    time.sleep(AX_NOCHMAL)
    return _menue_offen_lesen(app, _menueleiste(app))


def _menue_offen_lesen(app, leiste) -> bool:
    """Ein Lesen der Prüfung „Menü offen?“ (_offenes_menue)."""
    if _attr(leiste, "AXSelectedChildren", True):
        return True
    for oben in _kinder(leiste, True):
        if _attr(oben, "AXSelected", True):
            return True
        menue = _untermenue(oben, True)
        if menue is not None and _attr(menue, "AXVisibleChildren", True):
            return True
    return any(_attr(k, "AXRole", True) == "AXMenu" for k in _kinder(app, True))     # Kontextmenü


def _gehe_datei(leiste, pfad: list[str]):
    """Wie _gehe; fehlt der Pfad unter einem der beiden Datei-Menüs, dann derselbe Pfad unter dem anderen (nur die
    erste Ebene tauscht, darunter bleibt jeder Titel exakt). Fehlt er auch dort, gilt der Fehler des ersten Pfads."""
    try:
        return _gehe(leiste, pfad)
    except MenuNotFound as fehler:
        if pfad[0] not in DATEI_MENUES:
            raise
        anders = [t for t in DATEI_MENUES if t != pfad[0]] + list(pfad[1:])
        try:
            return _gehe(leiste, anders)
        except MenuNotFound:
            raise fehler from None


def _befehl(leiste, pfad: list[str]):
    """Das Element des Befehls am Ende von pfad: vorhanden, freigegeben und kein Untermenü."""
    if not pfad:
        raise ValueError("Leerer Menüpfad")
    el = _gehe_datei(leiste, pfad)
    if _untermenue(el) is not None:     # ein Untermenü zu "drücken" öffnete es sichtbar und hielte FL an
        raise AussenFehler("Menüpunkt „%s“ ist ein Untermenü, kein Befehl; gib den Pfad bis zum Befehl an."
                           % WEG.join(pfad))
    return el


def _pfad(action, params: dict) -> list[str]:
    """Der Menüpfad eines Schritts: fest im Eintrag (ziel "pfad") oder beim Einfügen per Name aus der Menüleiste."""
    if "einfuegen" in action.ziel:
        from fl_mcp.routes import einfuegen
        return einfuegen.vorab(action, params)
    return action.ziel["pfad"]


def vorab(schritte: list) -> None:
    """Prüfung, bevor ein Satz mit Menü-Schritten irgendetwas an FL schickt: Freigabe da, FL läuft, kein Menü offen,
    und jeder Pfad (schritte: [(Aktion, Parameter)]) führt zu einem freigegebenen Befehl. Ein offenes Menü hält FLs
    Hauptthread an (live: die Bridge antwortet dann nicht, 2 s Timeout); ohne diese Prüfung käme statt „Menü offen“
    ein „FL nicht erreichbar“, und ein falscher Pfad fiele erst auf, wenn der Satz schon angelaufen ist."""
    app = _app()
    leiste = _menueleiste(app)
    if _offenes_menue(app, leiste):
        raise MenuOffen()
    if _sprache(leiste) == "fremd":
        raise MenuSprache()
    neu_gelesen = False
    for action, params in schritte:
        try:
            _befehl(leiste, _pfad(action, params))
        except MenuGesperrt:
            if tuple(_pfad(action, params)) not in FREIGABE_IM_SATZ:
                raise
        except MenuNotFound:
            # Einfügen per Name: der Pfad stammt aus der eingelesenen Menüleiste; fehlt er (Plugin umsortiert, neu
            # installiert), einmal neu einlesen und den neuen Pfad prüfen (M12). Ist der Aufbau dann unbekannt,
            # kommt MenueUnbekannt (geraten wird nie).
            if "einfuegen" not in action.ziel or neu_gelesen:
                raise
            from fl_mcp import names
            names.einlesen()
            neu_gelesen = True
            _befehl(leiste, _pfad(action, params))


def press_menu(pfad: list[str]) -> None:
    """Löst den Menüpunkt am Ende von pfad aus (AXPress, ohne ein Menü sichtbar zu öffnen)."""
    if not pfad:
        raise ValueError("Leerer Menüpfad")
    app = _app()
    leiste = _menueleiste(app)
    if _offenes_menue(app, leiste):
        raise MenuOffen()
    ende = time.monotonic() + FREIGABE_FRIST
    while True:
        try:
            el = _befehl(leiste, pfad)
            break
        except MenuGesperrt:
            if tuple(pfad) not in FREIGABE_IM_SATZ or time.monotonic() >= ende:
                raise
            time.sleep(0.2)
    err = _ax_aktion(el, "AXPress")
    if err == AX_NICHT_FERTIG:
        raise FLBeschaeftigt()
    if err == AX_AUS:
        raise AXFreigabeFehlt(_prozess_name(_eltern_pfade()))
    if err != AX_OK:
        raise AussenFehler("Menüpunkt „%s“ ließ sich nicht auslösen (AX-Fehler %d)." % (WEG.join(pfad), err))


def haekchen(pfad: list[str], streng: bool = False) -> bool:
    """Trägt der Menüpunkt am Ende von pfad ein Häkchen (AXMenuItemMarkChar)? Nur gelesen, öffnet kein Menü. streng (vor
    einem Gegenschritt über das Häkchen): ein AX-Fehler am Häkchen ist AXUnklar statt „kein Häkchen“; „Attribut fehlt“
    und „kein Wert“ heißen weiter „aus“."""
    return bool(attribut(_gehe(_menueleiste(_app()), pfad), "AXMenuItemMarkChar", streng))


def route(action, params: dict, bridge=None, frist: float | None = None):
    """Route "menubar": drückt action.ziel["pfad"]; ein Einfüge-Eintrag (ziel "einfuegen") fügt das Plugin per Name ein
    und liest es mit bridge zurück, höchstens frist s nach dem Druck (Ergebnis: Kanal bzw. Spur und Slot, Name).
    Läuft auf dem Mac, nicht im FL-Batch."""
    if "einfuegen" in action.ziel:
        from fl_mcp.routes import einfuegen
        return einfuegen.einfuegen(action, params, bridge, frist)
    press_menu(action.ziel["pfad"])


route.braucht_bruecke = True     # der Ausführer reicht die FL-Verbindung und die Einfüge-Frist des Satzes herein
