"""Installiert die Claude-FL-Dateien unter Windows (Plan docs/superpowers/plans/2026-11-19-windows.md, Task W2.2).

Aufruf (im Repo):  uv run python windows/install_fl.py

Was: kopiert die FL-Brücke (device_ClaudeFL.py) nach <FL-Benutzerordner>\\Settings\\Hardware\\ClaudeFL\\ und das
Piano-Roll-Skript „Claude Notes“ nach …\\Settings\\Piano roll scripts\\ (mit eingesetztem Pfad der Notendatei), dazu
die Projektkopie „Claude Test.flp“ nach %USERPROFILE%\\fl-studio-mcp-daten\\ (nur wenn sie fehlt und das Repo sie
mitbringt; im öffentlichen Repo fehlt sie, dann entfällt der Schritt). Danach nennt es die Handgriffe in FL.

Schablone: tools/install_fl.py (Mac). Dateiliste, Erkennung „gehört uns“, Platzhalter, Ort der Notendatei und das
Einsetzen des Schlüssels für den Absender-Nachweis (einsetzen) kommen von dort (eine Quelle). Den Schlüssel legt es im
Windows-Datenordner an, wenn er fehlt (pfade.datenordner()\\midi_schluessel, fl_mcp.schluessel). Eigen ist nur: der
echte FL-Ordner (pfade.fl_benutzerordner, folgt OneDrive), Schreiben mit LF statt CRLF, Windows-Handgriffe statt
Audio-MIDI-Setup. Eine fremde Datei am Ziel wird nie überschrieben."""

import argparse
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import install_fl as mac  # noqa: E402  (Schablone: FILES, SKRIPT, PLATZHALTER, NOTENDATEI)

from fl_mcp.windows import pfade  # noqa: E402

PROJEKT = "Claude Test.flp"

SCHRITTE = """
Einmalige Handgriffe unter Windows:
  1. loopMIDI (winget install --id TobiasErichsen.loopMIDI -e): zwei Ports anlegen, genau so benannt:
     „Claude FL RX“ (Server -> FL) und „Claude FL TX“ (FL -> Server).
  2. FL Studio > Optionen > MIDI-Einstellungen (F10):
     Eingang „Claude FL RX“ aktivieren, Controller-Typ „Claude FL“, Port 2. Eingang „Claude FL TX“ aus.
     Ausgang „Claude FL TX“: Port 2. Ausgang „Claude FL RX“ legt FL selbst auf Port 2, der Server hört dort mit.
  3. FL normal starten, nicht „Als Administrator ausführen“.
"""

PROJEKT_SCHRITT = """  4. In FL die Projektkopie öffnen: %USERPROFILE%\\fl-studio-mcp-daten\\Claude Test.flp (nie das Original im Repo).
"""

NEUSTART = """  Nach jeder Neuinstallation der Brücke FL neu starten, damit es den Schlüssel des Absender-Nachweises lädt.
"""


def install(base: Path, repo: Path = REPO, schluessel_datei: Path | None = None) -> int:
    """schluessel_datei None: <Datenordner>\\midi_schluessel (pfade.datenordner, beim Aufruf gelesen)."""
    from fl_mcp import schluessel as schluessel_mod
    status = 0
    schluessel = None
    for rel_src, rel_dst, ist_unser in mac.FILES:
        src, dst = repo / rel_src, base / rel_dst
        if dst.exists() and not ist_unser(dst.read_text(encoding="utf-8", errors="replace")):
            print("FEHLER: %s existiert und ist nicht von uns. Nichts überschrieben; bitte verschieben oder löschen." % dst)
            status = 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel_src == mac.BRUECKE and schluessel is None:
            datei = schluessel_datei or pfade.datenordner() / schluessel_mod.DATEI
            schluessel = schluessel_mod.anlegen(datei)
            print("Schlüssel für den Absender-Nachweis: %s" % datei)
        if rel_src in (mac.SKRIPT, mac.BRUECKE):
            text = mac.einsetzen(rel_src, src.read_text(encoding="utf-8"), base, schluessel)
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        else:
            shutil.copyfile(src, dst)
        print("installiert: %s" % dst)
    return status


def projekt_kopie(ziel_ordner: Path, repo: Path = REPO) -> Path | None:
    """Legt die Kopie von „Claude Test“ an, wenn sie fehlt; eine vorhandene bleibt unberührt. None: Das Repo bringt
    kein Testprojekt mit (öffentliches Repo), der Schritt entfällt."""
    ziel = ziel_ordner / PROJEKT
    quelle = repo / "testdata" / PROJEKT
    if not quelle.exists():
        print("Kein Testprojekt im Repo, Projektkopie übersprungen.")
        return None
    if ziel.exists():
        print("Projektkopie bleibt, wie sie ist: %s" % ziel)
    else:
        ziel_ordner.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(quelle, ziel)
        print("Projektkopie angelegt: %s" % ziel)
    return ziel


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False).parse_args(argv)
    base = pfade.fl_benutzerordner()
    print("FL-Benutzerordner: %s" % base)
    status = install(base)
    kopie = projekt_kopie(pfade.appdata())
    print(SCHRITTE + (PROJEKT_SCHRITT if kopie else "") + NEUSTART)
    return status


if __name__ == "__main__":
    sys.exit(main())
