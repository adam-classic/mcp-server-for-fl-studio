"""Die Sprache, in der Claude mit dem Nutzer redet (seit 16.12.2026): Beim Installieren wird gefragt,
Englisch oder Deutsch; ohne Wahl gilt Englisch. Nicht FLs eigene Sprache, die erkennt fl_mcp.sprache selbst.

Aufruf im Repo, Mac und Windows gleich:  uv run python -m fl_mcp.antwortsprache de
Ohne Angabe zeigt der Befehl nur, was gilt. Die Wahl steht in <Datenordner>/antwortsprache (fl_mcp.pfade.daten()), also
außerhalb des Plugins, und übersteht jedes Update.

Wer sie liest: der Server beim Start (server.anweisung, gilt nach einem Neustart von Claude Code) und der
Freigabe-Knopf bei jedem Aufruf (tools/ja_knopf.py). Werkzeugnamen und Meldungen des Servers bleiben deutsch, Claude gibt
sie in der Sprache des Nutzers wieder (skills/fl-studio/SKILL.md, Abschnitt „Sprache“)."""

import argparse
import sys
from pathlib import Path

from fl_mcp import pfade

DATEI = "antwortsprache"
STANDARD = "en"
ANWEISUNG = {
    "en": "Talk to the user in English (chosen at install). If they write in another language, use theirs. These rules and "
          "the tools' messages are in German: never pass German text on to a user who doesn't write German, translate it.",
    "de": "Sprich mit dem Nutzer Deutsch (bei der Installation gewählt). Schreibt er in einer anderen Sprache, nimm seine.",
}


def pfad() -> Path:
    return pfade.daten() / DATEI


def lesen() -> str:
    """„en“ oder „de“; fehlt die Datei oder steht etwas anderes darin: STANDARD."""
    try:
        text = pfad().read_text(encoding="utf-8-sig").strip().lower()
    except (OSError, UnicodeDecodeError):
        return STANDARD
    return text if text in ANWEISUNG else STANDARD


def setzen(sprache: str) -> None:
    pfad().parent.mkdir(parents=True, exist_ok=True)
    pfad().write_text(sprache + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m fl_mcp.antwortsprache", allow_abbrev=False,
                                description="Language Claude uses to talk to you about FL Studio (default: English).")
    p.add_argument("language", nargs="?", choices=sorted(ANWEISUNG), help="leave it out to show the current one")
    wahl = p.parse_args(argv).language
    if wahl:
        setzen(wahl)
    print("Language: " + lesen())
    return 0


if __name__ == "__main__":
    sys.exit(main())
