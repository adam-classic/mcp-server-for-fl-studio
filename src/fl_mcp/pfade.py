"""Gemeinsamer Datenordner des Servers je Plattform (E22). Neuer Code nimmt Pfade nur von hier; Unit-Tests legen DATEN
je Test in tmp_path (tests/unit/conftest.py)."""

import os
import plistlib
import re
import sys
from pathlib import Path


def _standard(plattform: str = sys.platform, umgebung=os.environ) -> Path:
    """Mac: ~/Library/Application Support/fl-studio-mcp (wie bisher); Windows: FL_MCP_DATEN, sonst
    <Benutzerordner>\\fl-studio-mcp-daten (seit 4.12.2026, vorher %APPDATA%, das die MSIX-App umleitet; Regel und Grund in
    fl_mcp.windows.pfade.datenordner, die unter Windows ohnehin gilt)."""
    if plattform == "win32":
        if umgebung.get("FL_MCP_DATEN"):
            return Path(umgebung["FL_MCP_DATEN"])
        return Path(umgebung.get("USERPROFILE") or Path.home()) / "fl-studio-mcp-daten"
    return Path.home() / "Library" / "Application Support" / "fl-studio-mcp"


DATEN: Path = _standard()


def daten() -> Path:
    """Der Datenordner, zur Laufzeit gelesen."""
    return DATEN


FL_KENNUNG = "com.image-line.flstudio"
FL_STANDARD_MAC = Path("/Applications/FL Studio 2026.app")
FL_STANDARD_WIN = Path(r"C:\Program Files\Image-Line\FL Studio 2026")


def _version(text) -> tuple:
    return tuple(int(z) for z in text.split(".")) if re.fullmatch(r"\d+(?:\.\d+)*", str(text or ""), re.ASCII) else ()


def fl_app(programme=Path("/Applications"), plattform: str = None) -> Path:
    """FLs App (Plan Auto-Update, Task A4). Mac: unter `programme` die App mit FLs Kennung und der höchsten Version, so
    findet der Server FL auch nach dem Jahreswechsel („FL Studio 2027.app“); ohne App der bisherige Pfad. Windows: der
    bisherige Ordner (Task A5)."""
    if (plattform or sys.platform) == "win32":
        return FL_STANDARD_WIN
    beste = None
    for app in Path(programme).glob("*.app"):
        try:
            with open(app / "Contents" / "Info.plist", "rb") as f:
                info = plistlib.load(f)
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
        if not isinstance(info, dict) or info.get("CFBundleIdentifier") != FL_KENNUNG:
            continue
        v = _version(info.get("CFBundleShortVersionString"))
        if beste is None or v > beste[0]:
            beste = (v, app)
    return beste[1] if beste else FL_STANDARD_MAC
