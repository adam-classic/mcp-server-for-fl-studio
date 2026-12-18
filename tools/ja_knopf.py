#!/usr/bin/env python3
"""Plugin-Hook PreToolUse (Entscheidung 1b vom 28.11.2026; hooks/hooks.json): Ruft Claude ein FL-Werkzeug mit
seinem Ja-Schalter auf (bestaetigt, beim Rückgängig auch ueberspringen), antwortet der Hook „ask“. Claude Code zeigt
dann seinen eigenen Freigabe-Knopf; den kann das Modell nicht selbst drücken, anders als den Schalter (Audit Fund 06).

Fragt im Zweifel: Der Server liest bool nachgiebig ("true", 1, "yes" …), darum gilt nur ein bekanntes Nein als Nein, und
eine unverständliche Eingabe bekommt auch den Knopf (der Matcher in hooks.json lässt nur die FL-Werkzeuge mit Ja-Schalter
hierher). Die Angaben im Grund stammen von Claude und sind nur Daten; sie werden gekürzt. Der Text ist deutsch oder
englisch, wie der Nutzer beim Installieren gewählt hat (fl_mcp.antwortsprache, Standard Englisch).
Nur Standardbibliothek und fl_mcp.antwortsprache; endet immer mit 0. Grenzen: wirkt nur in Claude Code mit dem Plugin
(nicht in der Chat-App), und ob Claude Code den Knopf auch im Modus bypassPermissions zeigt, ist nicht dokumentiert
(Live-Probe)."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

WERKZEUG = re.compile(r"^mcp__(?:plugin_fl-studio-mcp_)?fl-studio__(fl_(?:ausfuehren|rueckgaengig|rezept|fenster|"
                      r"kalibrieren|noten))$")
NEIN = {"false", "0", "no", "off", "f", "n", ""}
SCHALTER = ("bestaetigt", "ueberspringen")
HOECHSTENS = 120                                # Zeichen je Angabe von Claude im Grund
SCHRITTE_GEZEIGT = 5
TEXTE = {
    "de": {
        "schritte": "Schritte %s%s", "keine": "keine Schritte", "weitere": " und %d weitere", "satz": " (Satz „%s“)",
        "zurueck": "Rückgängig", "ueberspringen": " mit „überspringen“", "ja": " mit deinem Ja",
        "rezept": "Rezept „%s“ mit %s", "fenster": "Fenster %s: %s %s",
        "kalibrieren": "Kalibrieren (bewegt die Maus, klickt nicht)", "noten": "Noten schreiben",
        "geschuetzt": "FL: Claude will etwas Geschütztes ausführen, das löscht, verwirft oder überschreibt. %s (Angaben von "
                      "Claude, nur Daten).",
        "unlesbar": "FL: Claude ruft ein Werkzeug auf, dessen Angaben ich nicht lesen kann.",
        "ungeprueft": "FL: Ich konnte den Aufruf nicht prüfen.",
        "nur_wenn": " Nur erlauben, wenn du im Chat ausdrücklich Ja gesagt hast.",
    },
    "en": {
        "schritte": "Steps: %s%s", "keine": "none", "weitere": " and %d more", "satz": " (request: “%s”)",
        "zurueck": "Undo", "ueberspringen": " with “skip”", "ja": " with your yes",
        "rezept": "Recipe “%s” with %s", "fenster": "Window %s: %s %s",
        "kalibrieren": "Calibrate (moves the pointer, doesn't click)", "noten": "Write notes",
        "geschuetzt": "FL: Claude wants to do something protected that deletes, discards or overwrites. %s (details from "
                      "Claude, only data).",
        "unlesbar": "FL: Claude is calling a tool with details I can't read.",
        "ungeprueft": "FL: I couldn't check this call.",
        "nur_wenn": " Only allow this if you clearly said yes in the chat.",
    },
}


def _sprache() -> str:
    """„de“ oder „en“ (fl_mcp.antwortsprache); bei jedem Fehler Englisch, der Knopf muss in jedem Fall kommen."""
    try:
        from fl_mcp import antwortsprache
        return antwortsprache.lesen()
    except Exception:
        return "en"


def _ja(wert) -> bool:
    """Könnte der Server diesen Wert als True lesen? Nur False, None, 0 und bekannte Nein-Wörter sind sicher Nein."""
    if wert is None or wert is False or (type(wert) is int and wert == 0):
        return False
    if isinstance(wert, str):
        return wert.strip().lower() not in NEIN
    return True


def _kurz(wert) -> str:
    t = wert if isinstance(wert, str) else json.dumps(wert, ensure_ascii=False)
    return t if len(t) <= HOECHSTENS else t[:HOECHSTENS] + " …"


def _was(werkzeug: str, w: dict, t: dict) -> str:
    if werkzeug == "fl_ausfuehren":
        schritte = w.get("schritte") if isinstance(w.get("schritte"), list) else []
        ids = [_kurz(s.get("action")) if isinstance(s, dict) else "?" for s in schritte]
        teil = ", ".join(ids[:SCHRITTE_GEZEIGT]) or t["keine"]
        if len(ids) > SCHRITTE_GEZEIGT:
            teil += t["weitere"] % (len(ids) - SCHRITTE_GEZEIGT)
        satz = t["satz"] % _kurz(w["satz"]) if w.get("satz") else ""
        return t["schritte"] % (teil, satz)
    if werkzeug == "fl_rueckgaengig":
        return t["zurueck"] + (t["ueberspringen"] if _ja(w.get("ueberspringen")) else "") + \
            (t["ja"] if _ja(w.get("bestaetigt")) else "")
    if werkzeug == "fl_rezept":
        return t["rezept"] % (_kurz(w.get("name")), _kurz(w.get("angaben")))
    if werkzeug == "fl_fenster":
        ziel = w.get("knopf") if w.get("knopf") is not None else "x=%s, y=%s" % (_kurz(w.get("x")), _kurz(w.get("y")))
        return t["fenster"] % (_kurz(w.get("id")), _kurz(w.get("aktion")), _kurz(ziel))
    if werkzeug == "fl_kalibrieren":
        return t["kalibrieren"]
    return t["noten"]                           # fl_noten


def entscheiden(eingabe) -> dict | None:
    """„ask“ mit Grund, sonst None (Claude Code fragt dann wie sonst auch)."""
    t = TEXTE[_sprache()]
    if not isinstance(eingabe, dict) or not isinstance(eingabe.get("tool_name"), str) or \
            not isinstance(eingabe.get("tool_input"), dict):
        return _frage(t["unlesbar"], t)
    m = WERKZEUG.match(eingabe["tool_name"])
    werte = eingabe["tool_input"]
    if not m or not any(_ja(werte.get(s)) for s in SCHALTER):
        return None
    return _frage(t["geschuetzt"] % _was(m.group(1), werte, t), t)


def _frage(was: str, t: dict) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                   "permissionDecisionReason": was + t["nur_wenn"]}}


def antwort_auf(text: str) -> dict | None:
    try:
        eingabe = json.loads(text)
    except ValueError:
        eingabe = None
    try:
        return entscheiden(eingabe)
    except Exception:                           # nie werfen; im Zweifel fragen
        t = TEXTE[_sprache()]
        return _frage(t["ungeprueft"], t)


def main() -> int:
    try:
        # Claude Code schickt UTF-8; sys.stdin läse unter Windows in der Codepage, aus „Höhen“ würde „HÃ¶hen“
        text = sys.stdin.buffer.read().decode("utf-8", "replace")
    except Exception:
        text = ""
    a = antwort_auf(text)
    if a is not None:
        # nur ASCII (Umlaute als ü): Unter Windows schreibt stdout in einer Pipe in der Codepage (cp1252); Claude
        # Code liest UTF-8, „ü“ kam als Byte 0xFC an (Schritt C, 3.12.2026). So ist es auf jedem System gültiges JSON.
        sys.stdout.write(json.dumps(a))
    return 0


if __name__ == "__main__":
    sys.exit(main())
