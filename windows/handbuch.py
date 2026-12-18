"""Handbuch-Index für Windows bauen (Plan docs/superpowers/plans/2026-11-19-windows.md, W8.2).

Aufruf (im Repo):  uv run python windows/handbuch.py

Was: Startet das Mac-Werkzeug tools/build_manual_index.py unverändert (Schablone), aber mit Ziel
%USERPROFILE%\\fl-studio-mcp-daten\\manual.db (dort sucht der Server unter Windows, knowledge.DEFAULT_DB nach der Weiche). Das Werkzeug
liest FLs Online-Handbuch von image-line.com (höchstens 2 Anfragen je Sekunde) und schreibt den Index am Ende atomar."""

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from fl_mcp.windows import pfade  # noqa: E402


def werkzeug():
    spec = importlib.util.spec_from_file_location("build_manual_index", REPO / "tools" / "build_manual_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    mod = werkzeug()
    mod.DB_DIR = pfade.appdata()
    mod.DB = mod.DB_DIR / "manual.db"            # main() liest DB erst beim Aufruf und reicht es write_db ausdrücklich
    # B10 (Prüfung Schritt B): Hier stand `write_db.__defaults__ = (mod.DB,)`. write_db hat zwei Standardwerte (db, links),
    # das Tupel hätte DB an `links` gebunden und `db` zur Pflicht gemacht. Ohne Wirkung nur, weil main beide nennt; entfernt.
    mod.DB_DIR.mkdir(parents=True, exist_ok=True)
    mod.main()


if __name__ == "__main__":
    main()
