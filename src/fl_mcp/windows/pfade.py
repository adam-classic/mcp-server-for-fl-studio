"""Windows-Pfade (Plan docs/superpowers/plans/2026-11-19-windows.md, Task W1.2).

Mac: ~/Library/Application Support/fl-studio-mcp/ und ~/Documents/Image-Line/FL Studio/.
Windows: <Benutzerordner>\\fl-studio-mcp-daten\\ (bis 4.12.2026 %APPDATA%\\fl-studio-mcp, siehe datenordner()) und FLs
Benutzerordner. Den liefert das bekannte Dokumente-Verzeichnis
(SHGetKnownFolderPath), weil es einer OneDrive-Umleitung folgt; Path.home()/"Documents" täte das nicht.

Ohne Win32 (darf beim Tauschen laufen): appdata(), fl_installordner(), platzhalter_notendatei().
Mit Win32 (erst im Startbefehl bzw. in windows/install_fl.py): fl_benutzerordner(), notendatei(), setzen()."""

import ntpath
import os
from pathlib import Path

from fl_mcp.windows import w32

FL_STANDARD = Path(r"C:\Program Files\Image-Line\FL Studio 2026")   # gemessen 19.11. (Uninstall-Eintrag ohne Ort)
NOTEN_IM_FL_ORDNER = Path("Settings") / "Piano roll scripts" / "claude_notes.json"   # wie tools/install_fl.NOTENDATEI
NICHT_GESETZT = "fl-ordner-nicht-gesetzt"
# Windows PowerShell mit vollem Pfad (Prüfung Schritt B, K3): ein Programm ohne Pfad sucht Windows zuerst im Ordner von
# python.exe und im Arbeitsordner, erst danach in System32; so wie tools/auto_update._system32. Mit ntpath, nicht Path:
# derselbe Windows-Pfad (Backslashes) auch dort, wo die Tests am Mac laufen (rote Mac-Tests vom 5.12.2026, Punkt 5).
POWERSHELL = ntpath.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "WindowsPowerShell", "v1.0",
                         "powershell.exe")


DATEN_VAR = "FL_MCP_DATEN"
DATEN_NAME = "fl-studio-mcp-daten"


def datenordner(umgebung=None) -> Path:
    """Der Datenordner des MCP unter Windows (Schritt E, Entscheidung vom 4.12.2026, docs/e-entscheidung-datenordner.md):
    FL_MCP_DATEN, sonst <Benutzerordner>\\fl-studio-mcp-daten. Nie unter %APPDATA% oder %LOCALAPPDATA%: Die Claude-App
    ist ein MSIX-Paket, und Windows leitet dort neu angelegte Ordner in eine private Kopie des Pakets um, die der
    Zeitplan, ein Claude im Terminal und ein selbst gestartetes FL nicht sehen. Nicht `fl-studio-mcp`: so heißt das Repo.
    Dieselbe Regel steht in src/fl_mcp/pfade._standard, tools/auto_update.datenordner und windows/fl_sperre._ordner
    (laufen ohne diese Schicht); tests/windows/test_win_pfade.py prüft, dass alle gleich sind."""
    umgebung = os.environ if umgebung is None else umgebung
    eigen = umgebung.get(DATEN_VAR)
    if eigen:
        return Path(eigen)
    return Path(umgebung.get("USERPROFILE") or Path.home()) / DATEN_NAME


def appdata() -> Path:
    """Alter Name (bis 4.12.2026 lag der Ordner unter %APPDATA%); heute datenordner()."""
    return datenordner()


def fl_installordner() -> Path:
    return Path(os.environ.get("FL_MCP_FL_PROGRAMM") or FL_STANDARD)


def fl_app(programme=None, plattform: str | None = None) -> Path:
    """Ersatz für fl_mcp.pfade.fl_app (gleiche Unterschrift): FLs Installationsordner. Die Mac-Argumente zählen hier
    nicht; welche FL-Fassung installiert ist, liest das Auto-Update unter Windows selbst (Task A5)."""
    return fl_installordner()


def fl_benutzerordner() -> Path:
    """FL_MCP_FL_ORDNER, sonst <Dokumente>\\Image-Line\\FL Studio. (FLs eigene Einstellung „Benutzerdaten-Ordner“
    kommt dazu, sobald ihr Ort gemessen ist, Plan W2.2.)"""
    eigen = os.environ.get("FL_MCP_FL_ORDNER")
    if eigen:
        return Path(eigen)
    return Path(w32.dokumente_ordner()) / "Image-Line" / "FL Studio"


def notendatei() -> Path:
    return fl_benutzerordner() / NOTEN_IM_FL_ORDNER


def plugin_datenbank() -> Path:
    return fl_benutzerordner() / "Presets" / "Plugin database" / "Installed"


def platzhalter_notendatei() -> Path:
    """Wo notes.NOTENDATEI hinzeigt, solange der FL-Ordner nicht gesetzt ist: ein Ort, den FL nie liest."""
    return appdata() / NICHT_GESETZT / NOTEN_IM_FL_ORDNER


def setzen(setzen=setattr) -> None:
    """Setzt die Pfade, die Win32 brauchen, und gibt die Noten-Route frei (notes.schreibe_datei/_entschaerfen laufen
    unter Windows unverändert, sobald ihr Ziel stimmt). Tests übergeben monkeypatch.setattr."""
    from fl_mcp import names, windows
    from fl_mcp.routes import notes
    from fl_mcp.windows import menue
    setzen(menue, "PLUGIN_DATENBANK", plugin_datenbank().parent)     # Plugin-Kategorien wie unter Windows (30.11.)
    datei = notendatei()
    setzen(notes, "NOTENDATEI", datei)
    setzen(notes, "ANTWORT", datei.with_name("claude_notes_antwort.json"))
    for name in ("schreibe_datei", "_entschaerfen"):
        setzen(notes, name, windows.mac_fassung("fl_mcp.routes.notes", name))
    setzen(names, "FL_PROGRAMM", fl_installordner())
