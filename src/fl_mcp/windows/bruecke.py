"""Die Brücke unter Windows: FLBridge, dazu die Reparatur doppelt kodierter Plugin-Texte (W9, live 20.11.2026).

Gemessen in der Abnahme api_lesend (FL 26.1.7, Windows 11): plugins.getParamName liefert „LautstÃ¤rke“ statt
„Lautstärke“. Die Brücke selbst überträgt reines ASCII-JSON mit \\u-Escapes (protocol.py, device_ClaudeFL.py); ein
Kanalname mit Umlauten kommt unverändert zurück, plugins.getName und mixer.getEventIDName liefern „Lautstärke“ richtig.
FLs Python-API gibt also genau diesen Plugin-Text so heraus: die UTF-8-Bytes des Plugins als cp1252 gelesen.

Repariert wird nur, was in REPARIEREN steht, und nur, wenn der Text sich als cp1252 kodieren und als UTF-8 lesen lässt
und sich dabei ändert; sonst bleibt er, wie FL ihn liefert (reines ASCII ändert sich nie). Die Weiche setzt diese Klasse
für server.FLBridge ein.

Dazu FL_TASTEN: Skript-Aufrufe, bei denen FL selbst eine echte Taste drückt (gemessen 20.11.2026: der Hook meldet
„taste“, GetLastInputInfo springt auf 0). Sie werden als Claudes eigene Taste gemeldet (fenster.fl_tasten_eigen,
keys.EIGENE_TASTE); sonst hielte der Schutz vor Maus und Tastatur sie für den Nutzer und blockierte den nächsten Klick
als „diktat“ (live in api_schreibend_frei: ui.down, ui.up, ui.toggleBrowserNode)."""

import time

from fl_mcp.bridge import FLBridge

REPARIEREN = frozenset({"plugins.getParamName"})
FL_TASTEN = frozenset({"ui.up", "ui.down", "ui.left", "ui.right"})


def ansi_reparieren(wert):
    """„LautstÃ¤rke“ -> „Lautstärke“; alles andere unverändert."""
    if not isinstance(wert, str):
        return wert
    try:
        neu = wert.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return wert
    return neu


def _eigene_tasten(von: float) -> None:
    from fl_mcp.routes import keys
    from fl_mcp.windows import fenster
    bis = time.monotonic() + fenster.FL_TASTEN_NACHLAUF
    fenster.fl_tasten_eigen(von, bis)
    keys.EIGENE_TASTE = max(keys.EIGENE_TASTE, bis)


class Bruecke(FLBridge):
    def call(self, fn: str, *args, guard=None):
        von = time.monotonic()
        try:
            r = super().call(fn, *args, guard=guard)
        finally:
            if fn in FL_TASTEN:
                _eigene_tasten(von)
        return ansi_reparieren(r) if fn in REPARIEREN else r

    def batch(self, steps: list[dict]) -> list:
        von = time.monotonic()
        try:
            out = super().batch(steps)
        finally:
            if any(isinstance(s, dict) and s.get("fn") in FL_TASTEN for s in steps):
                _eigene_tasten(von)
        if not isinstance(out, list):
            return out
        return [ansi_reparieren(r) if isinstance(s, dict) and s.get("fn") in REPARIEREN else r
                for s, r in zip(steps, out)] + out[len(steps):]
