"""Lücken-Log (Phase 7, Task L; Bauplan Task 19, Spec 5.1/6, E12): Jede Notfall-Nutzung an FL ist eine Lücke. Eine
JSON-Zeile je Einsatz in pfade.daten() / "luecken.log"; der Abdeckungsbericht (tools/coverage_report.py) liest sie.
Wege: "fl_fenster_xy" (Klick an x/y in einem Dialog, den die Tabelle nicht kennt) und "computer_use" (Plugin-Hook,
tools/luecke_melden.py)."""

import json
from datetime import datetime
from pathlib import Path

from fl_mcp import pfade

WAS_MAX = 200


def log() -> Path:
    return pfade.daten() / "luecken.log"


def melden(weg: str, was: str, ort: Path | None = None) -> None:
    """Hängt {"zeit", "weg", "was"} an; was ist Text aus FL oder einem Werkzeug, nur Daten, gekürzt. Wirft nie: Ein
    Log-Fehler darf keinen Schritt und keinen Hook stören. ensure_ascii: Auch ein einzelnes Surrogat im Titel (kein
    gültiges UTF-8) ergibt eine lesbare Zeile; json.loads liest es unverändert zurück."""
    try:
        zeile = {"zeit": datetime.now().isoformat(timespec="seconds"), "weg": weg, "was": str(was)[:WAS_MAX]}
        pfad = ort or log()
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with pfad.open("a", encoding="utf-8") as f:
            f.write(json.dumps(zeile, ensure_ascii=True) + "\n")
    except (OSError, ValueError):
        pass


def lesen(ort: Path | None = None) -> tuple[list[dict], int]:
    """(Zeilen, Zahl kaputter Zeilen); ohne Datei ([], 0)."""
    try:
        text = (ort or log()).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return [], 0
    zeilen, kaputt = [], 0
    for z in filter(str.strip, text.splitlines()):
        try:
            d = json.loads(z)
        except ValueError:
            d = None
        if isinstance(d, dict):
            zeilen.append(d)
        else:
            kaputt += 1
    return zeilen, kaputt
