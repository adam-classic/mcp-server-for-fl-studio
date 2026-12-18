"""Geprüfter Stand von FL je Plattform (data/fl_stand.json) und die Warnung bei ungeprüfter Version (Task 21, E8).

Geprüft heißt: Version, Build und API gleich dem Eintrag der eigenen Plattform. Builds zählen je Plattform getrennt (Mac
26.1.7 = 5419, Windows 26.1.7 = 5653) und werden nie über Plattformen verglichen. Alles andere (kein Eintrag, kaputte
Datei, unlesbarer Versionstext) gilt als ungeprüft, nie als geprüft."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
STAND = WURZEL / "data" / "fl_stand.json"
KATALOG = WURZEL / "data" / "catalog"

WARNUNG_NEU = ("FL ist neu (%s), damit habe ich noch nicht getestet."
               " Das meiste geht trotzdem; was nicht passt, lehne ich ab.")
WARNUNG_API = "FL meldet API-Version %s; getestet ist %d. Einzelne Funktionen können abweichen."
# „Producer Edition v26.1.3 [build 5336]“ (Ping); FL 26.2 meldet nur „v26.2 [build 5708]“, das gilt als 26.2.0
_MUSTER = re.compile(r"\bv(\d+\.\d+)(\.\d+)? \[build (\d+)\]")


def version_aus_ping(text) -> tuple[str, int] | None:
    m = _MUSTER.search(text) if isinstance(text, str) else None
    return (m.group(1) + (m.group(2) or ".0"), int(m.group(3))) if m else None


def plattform() -> str:
    """FL_MCP_PLATTFORM, wenn gesetzt; sonst die des Rechners (der Server läuft auf dem Rechner von FL)."""
    return os.environ.get("FL_MCP_PLATTFORM") or {"darwin": "mac", "win32": "windows"}.get(sys.platform, sys.platform)


_plattform = plattform      # warnung() hat einen Parameter gleichen Namens


def lesen(pfad: Path | None = None) -> dict:
    """Der Stand; fehlt die Datei oder ist sie kaputt: {} (gilt dann als ungeprüft)."""
    try:
        stand = json.loads(Path(pfad or STAND).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return stand if isinstance(stand, dict) else {}


def eintrag(stand: dict, plattform: str) -> dict | None:
    alle = stand.get("plattformen") if isinstance(stand, dict) else None
    e = alle.get(plattform) if isinstance(alle, dict) else None
    return e if isinstance(e, dict) else None


def warnung(ping: dict, stand: dict | None = None, plattform: str | None = None) -> str | None:
    """None nur, wenn Version, Build und API zum Eintrag der Plattform passen; wirft nie."""
    e = eintrag(lesen() if stand is None else stand, plattform or _plattform())
    text, api = (ping.get("fl"), ping.get("api")) if isinstance(ping, dict) else (None, None)
    teile = []
    if e is None or version_aus_ping(text) != (e.get("fl"), e.get("build")):
        teile.append(WARNUNG_NEU % (str(text)[:64] if text else "Version unlesbar"))
    if e is not None and isinstance(e.get("api"), int) and api != e["api"]:
        teile.append(WARNUNG_API % (api, e["api"]))
    return " ".join(teile) or None


def katalog_hashes(ordner: Path = KATALOG) -> dict[str, str]:
    """sha256 je *.json des Katalogs, dazu „plugins/“ über alle Plugin-Dateien in Namensfolge."""
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ordner.glob("*.json"))}
    h = hashlib.sha256()
    for p in sorted((ordner / "plugins").glob("*")):
        if p.is_file():
            h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return {**hashes, "plugins/": h.hexdigest()}
