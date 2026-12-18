"""Installiert die Claude-FL-Dateien in den FL-Studio-Ordner.

Aufruf: uv run tools/install_fl.py [--nur-skript]
--nur-skript: kopiert nur das Piano-Roll-Skript „Claude Notes“; die Brücke (device_ClaudeFL.py) bleibt unberührt.

Absender-Nachweis (6.12.2026): Beim Installieren der Brücke legt der Installer den Schlüssel dieser Installation im
Datenordner an, wenn er fehlt (fl_mcp.schluessel), und setzt ihn in die installierte Brücke ein (Platzhalter
SCHLUESSEL_PLATZHALTER). Ein vorhandener Schlüssel bleibt. Danach das Skript in FL neu laden.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_BASE = Path.home() / "Documents" / "Image-Line" / "FL Studio"

# (Quelle im Repo, Ziel relativ zur FL-Basis, Erkennung "gehoert uns")
FILES = (
    ("fl/ClaudeFL/device_ClaudeFL.py", "Settings/Hardware/ClaudeFL/device_ClaudeFL.py",
     lambda text: text.split("\n", 1)[0].strip() == "# name=Claude FL"),
    ("fl/pianoroll/Claude Notes.pyscript", "Settings/Piano roll scripts/Claude Notes.pyscript",
     lambda text: "Claude Notes" in text[:300]),  # Modul-Docstring steht am Anfang
)

MANUAL_STEPS = """
Einmalige Handgriffe:
  1. Audio-MIDI-Setup > MIDI-Studio > IAC-Treiber: zwei Busse anlegen,
     „Claude FL RX“ (Mac -> FL) und „Claude FL TX“ (FL -> Mac).
  2. FL Studio > Optionen > MIDI-Einstellungen:
     Eingang „Claude FL RX“: Controller-Typ „Claude FL“, Port 2.
     Ausgang „Claude FL TX“: Port 2.
  3. Den alten Controller „Claude Spike“ deaktivieren.
  Nach jeder Neuinstallation der Brücke: FL neu starten (oder das Skript „Claude FL“ in den MIDI-Einstellungen
  neu wählen), damit FL den Schlüssel des Absender-Nachweises lädt.
"""


SKRIPT = "fl/pianoroll/Claude Notes.pyscript"
# Platzhalter im Skript (samt Anführungszeichen) für den Pfad der Notendatei: Das Skript darf os nicht importieren, und
# der Pfad hängt vom Benutzer ab. Eingesetzt wird er als Zeichenkette mit Maskierung (json.dumps), nie roh.
PLATZHALTER = '"@@CLAUDE_NOTES_JSON@@"'
NOTENDATEI = "Settings/Piano roll scripts/claude_notes.json"
BRUECKE = "fl/ClaudeFL/device_ClaudeFL.py"
# Platzhalter in der Brücke (samt Anführungszeichen) für den Schlüssel des Absender-Nachweises (64 Hex-Zeichen)
SCHLUESSEL_PLATZHALTER = '"@@CLAUDE_FL_SCHLUESSEL@@"'


def einsetzen(rel_src: str, text: str, base: Path, schluessel: bytes | None) -> str:
    """Der Text, wie er installiert wird: im Noten-Skript der Pfad der Notendatei, in der Brücke der Schlüssel (beides
    als Zeichenkette mit Maskierung, json.dumps). Eine Quelle für Mac und Windows (windows/install_fl.py)."""
    if rel_src == SKRIPT:
        return text.replace(PLATZHALTER, json.dumps(str(base / NOTENDATEI), ensure_ascii=False))
    if rel_src == BRUECKE:
        if SCHLUESSEL_PLATZHALTER not in text or schluessel is None:
            raise ValueError("Brücke ohne Platzhalter für den Schlüssel oder kein Schlüssel")
        return text.replace(SCHLUESSEL_PLATZHALTER, json.dumps(schluessel.hex()))
    return text


def install(repo: Path = REPO, base: Path | None = None, nur_skript: bool = False,
            schluessel_datei: Path | None = None) -> int:
    """base None: DEFAULT_BASE, beim Aufruf gelesen (nicht beim Laden gebunden: Unit-Tests stellen es auf einen
    tmp-Ort, tests/unit/conftest.py). schluessel_datei None: <Datenordner>/midi_schluessel (fl_mcp.schluessel)."""
    base = DEFAULT_BASE if base is None else base
    status = 0
    schluessel = None
    for rel_src, rel_dst, is_ours in FILES:
        if nur_skript and rel_src != SKRIPT:
            continue
        src, dst = repo / rel_src, base / rel_dst
        if not src.exists():
            print(f"uebersprungen: {rel_src} (Quelle fehlt noch)")
            continue
        if dst.exists() and not is_ours(dst.read_text(errors="replace")):
            print(f"FEHLER: {dst} existiert und ist nicht von uns. Nichts ueberschrieben; "
                  "bitte verschieben oder loeschen.")
            status = 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel_src == BRUECKE and schluessel is None:
            from fl_mcp import schluessel as schluessel_mod
            schluessel = schluessel_mod.anlegen(schluessel_datei)
            print(f"Schlüssel für den Absender-Nachweis: {schluessel_datei or schluessel_mod.pfad()}")
        if rel_src in (SKRIPT, BRUECKE):
            text = einsetzen(rel_src, src.read_text(encoding="utf-8"), base, schluessel)
            dst.write_text(text, encoding="utf-8")
        else:
            shutil.copyfile(src, dst)
        print(f"installiert: {dst}")
    if not nur_skript:
        print(MANUAL_STEPS)
    return status


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Installiert die Claude-FL-Dateien in den FL-Studio-Ordner.",
                                allow_abbrev=False)
    p.add_argument("--nur-skript", action="store_true",
                   help="nur das Piano-Roll-Skript „Claude Notes“ kopieren; die Brücke bleibt unberührt")
    return install(nur_skript=p.parse_args(argv).nur_skript)


if __name__ == "__main__":
    sys.exit(main())
