"""Zählweg des Rückgängig unter Windows (Plan W9, Entscheidung 20.11.2026: „was am sichersten funktioniert“).

Am Mac liest undo._titel_aus_ax FLs Undo-Titel unsichtbar über die Bedienungshilfen, im Hintergrund-Leser mehrfach je
Schreibschritt. Unter Windows steht der Titel nur im Bearbeiten-Menü (sichtbar, Texterkennung). Darum tauscht die
Weiche undo._undo_titel gegen titel(): einen künstlichen Titel aus FLs Verlaufs-Signatur (Pos, Count, Hint) und dem
Stand des Eingabe-Lauschers (Hook-Generation, Zahl fremder Ereignisse, die FLs Verlauf ändern können: Taste unten,
Maustaste unten, Mausrad). undo.py vergleicht Titel nur auf Gleichheit: Gleich heißt hier „Verlauf unverändert und
seitdem keine fremde Eingabe“, damit ist die Kollision I3 (Strg+Z vom Nutzer, dann eine eigene Änderung, Signatur
gleich) abgedeckt. Was nichts belegt (Lauscher aus oder still entfernt, Bildschirm gesperrt, FL stumm), ist None: das
Rückgängig fragt.

Grenzen (Skill und Plan): Eingaben über einen MIDI-Controller, die Fernbedienung oder einen anderen Prozess an FLs
Skript-Schnittstelle sieht der Lauscher nicht. Plugin-Rückgängig (undo._schritt_titel) bleibt None, wird einzeln mit
dem Nutzer gemessen. Den echten Titel an Claudes Marker (nach dem Ja des Nutzers) liest menue.undo_titel über den Haken
undo._name_an_marke (Mac-Seite).
"""

from fl_mcp.windows import fenster

VORSATZ = "Rückgängig Windows-Verlauf "
TEXT = "dein letzter Schritt in FLs Verlauf (Windows: Stand %s)"


def _fl_haelt() -> bool:
    """Ist in FL ein Dialog, ein Popup oder ein gesperrtes Fenster offen (nur Fensterliste, nie die Brücke)? Dann fragt
    der Leser FL nicht: Am Mac liest er über AX ohne Brücke, unter Windows ginge die Signatur über die Brücke, und die
    Wache hielte sie an (live 21.11.2026: Picker „PlugList“ offen, acht gesperrte Anfragen des Hintergrund-Lesers)."""
    from fl_mcp.routes import fenster as rf
    return bool(rf.dialoge() or rf.popups() or rf.gesperrte())


def titel(b=None) -> str | None:
    """Der künstliche Undo-Titel; None, wenn er nichts belegen kann. Ohne Brücke: die des Servers."""
    try:
        stand = fenster.verlauf_stand()
        if stand is None or fenster.bildschirm_gesperrt() or _fl_haelt():
            return None
        if b is None:
            from fl_mcp import server
            b = server.get_bridge()
        pos, count, hint = b.batch([{"fn": "general.getUndoHistoryPos", "args": []},
                                    {"fn": "general.getUndoHistoryCount", "args": []},
                                    {"fn": "general.getUndoLevelHint", "args": []}])
    except Exception:
        return None
    if not isinstance(pos, int) or not isinstance(count, int) or not isinstance(hint, str) or not hint:
        return None
    return "%s%s %d/%d · Eingabe %d.%d" % (VORSATZ, hint, pos, count, stand[0], stand[1])


def eintrag_name(titel_: str) -> str:
    """Ersatz für undo._eintrag_name: künstliche Titel als Klartext, echte (aus dem Bearbeiten-Menü) wie am Mac."""
    if titel_.startswith(VORSATZ):
        return TEXT % titel_[len(VORSATZ):].split(" ")[0]
    from fl_mcp import undo, windows
    try:
        mac = windows.mac_fassung("fl_mcp.undo", "_eintrag_name")
    except KeyError:                    # (noch) nicht getauscht: dann ist undo._eintrag_name selbst die Mac-Fassung
        mac = undo._eintrag_name
    return mac(titel_)
