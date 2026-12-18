"""Der Schlüssel für den Absender-Nachweis auf der MIDI-Leitung (Audit-Funde 03 und 05, gebaut 6.12.2026).

Was: 32 Zufallsbytes je Installation, als 64 Hex-Zeichen in <Datenordner>/midi_schluessel (Mac: ~/Library/Application
Support/fl-studio-mcp, Windows: <Benutzerordner>\\fl-studio-mcp-daten, beides fl_mcp.pfade.daten()). Nie im Repo.
Wer: Der Installer (tools/install_fl.py, unter Windows windows/install_fl.py) legt ihn an, wenn er fehlt, und setzt ihn
ins FL-Skript ein (FL-Skripte dürfen weder os importieren noch Dateien öffnen, siehe tests/unit/test_regeln_task23.py).
Der Server liest ihn beim Öffnen der Brücke (fl_mcp.bridge). Ein vorhandener gültiger Schlüssel wird nie ersetzt; neu
nur, wenn man die Datei löscht und den Installer noch einmal laufen lässt (danach das Skript in FL neu laden).
Warum: Ohne Nachweis führte FL aus, was irgendein Programm in den Port schrieb (docs/bewusst-nicht-eingebaut.md)."""

import os
import re
import secrets
from pathlib import Path

from fl_mcp import pfade

DATEI = "midi_schluessel"
_HEX = re.compile(r"[0-9a-f]{64}")


def pfad() -> Path:
    return pfade.daten() / DATEI


def lesen(datei: Path | None = None) -> bytes | None:
    """Der Schlüssel (32 Bytes) oder None, wenn die Datei fehlt, nicht lesbar oder kaputt ist."""
    try:
        text = (datei or pfad()).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return bytes.fromhex(text) if _HEX.fullmatch(text) else None


def anlegen(datei: Path | None = None) -> bytes:
    """Der vorhandene gültige Schlüssel, sonst ein neuer (nur für den Benutzer lesbar, 0600; unter Windows gilt das
    Zugriffsrecht des Benutzerordners). Geschrieben über eine Zwischendatei, nie halb."""
    datei = datei or pfad()
    alt = lesen(datei)
    if alt is not None:
        return alt
    neu = secrets.token_bytes(32)
    datei.parent.mkdir(parents=True, exist_ok=True)
    zwischen = datei.with_name(datei.name + ".neu")
    try:
        zwischen.unlink()
    except FileNotFoundError:
        pass
    fd = os.open(zwischen, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii", newline="\n") as f:
        f.write(neu.hex() + "\n")
    os.replace(zwischen, datei)
    return neu
