"""Windows-Haken für tools/bench.py (Messlauf mit echtem claude, Phase 7 der Mac-Seite).

Die Mac-Fassung findet laufende Server mit `pgrep -lf` und beendet claude als ganze Prozessgruppe (os.killpg). Beides gibt
es unter Windows nicht. Ersatz:
- server_zeilen: die Prozessliste über Get-CimInstance Win32_Process (pid und volle Befehlszeile), gefiltert auf dieses
  Repo (`uv run … --directory <Repo> fl-mcp` und `<Repo>\\.venv\\Scripts\\fl-mcp.exe`). Nicht lesbar zählt als „läuft“.
- beenden: erst sanft (stdin zu, warten), dann `taskkill /T` und zuletzt `taskkill /T /F`, beides nur an claudes eigenen
  Prozessbaum (/PID p.pid). Ein fremder oder verwaister Server wird nie beendet; steht danach noch einer, ist das
  Ergebnis False, wie am Mac „Gruppe nicht weg“. Kein os.kill (Regel des Windows-Ports).

einhaengen(bench) setzt beide in das geladene Modul tools/bench.py; windows/bench.py startet den Messlauf damit.
"""

import subprocess
from pathlib import Path
from typing import Callable

NAMEN = ("_server_laeuft", "_beenden", "WURZEL", "SANFT_WARTEN", "TERM_WARTEN", "GRUPPE_FRIST", "_uhr", "_schlafen")
PROZESSLISTE = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*fl-mcp*' } | "
                "ForEach-Object { '{0} {1}' -f $_.ProcessId, $_.CommandLine }")


def server_zeilen(wurzel: Path, lauf: Callable = subprocess.run) -> list[str]:
    """Die Zeilen „pid Befehlszeile“ der fl-mcp-Server aus diesem Repo; [] heißt keiner."""
    from fl_mcp.windows import pfade
    cmd = [pfade.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", PROZESSLISTE]
    try:
        r = lauf(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return ["Prozessliste nicht lesbar (%s)" % e]
    if r.returncode != 0:
        return ["Prozessliste nicht lesbar (Exit %s)" % r.returncode]
    w = str(wurzel).lower().rstrip("\\")
    unsere = (w + "\\.venv\\scripts\\fl-mcp", "--directory " + w + " fl-mcp", '--directory "' + w + '" fl-mcp')
    return [z.strip() for z in (r.stdout or "").splitlines() if any(u in z.lower() for u in unsere)]


def beenden(p, getoetet: bool, *, sanft: float, term: float, frist: float, server: Callable[[], list[str]],
            uhr: Callable[[], float], schlafen: Callable[[float], None], lauf: Callable = subprocess.run) -> bool:
    """True: claude ist eingesammelt und kein Server aus diesem Repo läuft mehr; sonst False."""
    def weg(f: float) -> bool:
        ende = uhr() + f
        while True:
            if p.poll() is not None and not server():
                return True
            if uhr() >= ende:
                return False
            schlafen(0.05)

    try:
        p.stdin.close()
    except (OSError, ValueError, AttributeError):
        pass
    if not getoetet:
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            pass
        if weg(sanft):
            return True
    for zusatz, f in (([], term), (["/F"], frist)):
        if p.poll() is None:
            try:
                lauf(["taskkill", "/T", *zusatz, "/PID", str(p.pid)], capture_output=True, text=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if weg(f):
            return True
    return False


def einhaengen(bench) -> None:
    """Setzt die Windows-Fassungen in tools/bench.py. Fehlt einer der Namen (die Mac-Seite hat umbenannt), bricht es
    ab, ohne etwas zu setzen (wie die Weiche)."""
    fehlt = [n for n in NAMEN if not hasattr(bench, n)]
    if fehlt:
        raise RuntimeError("Windows-Haken für tools/bench.py: Diese Namen gibt es nicht mehr: %s" % ", ".join(fehlt))
    wurzel = bench.WURZEL

    def _server_laeuft() -> list[str]:
        return server_zeilen(wurzel)

    def _beenden(p, getoetet: bool) -> bool:
        return beenden(p, getoetet, sanft=bench.SANFT_WARTEN, term=bench.TERM_WARTEN, frist=bench.GRUPPE_FRIST,
                       server=bench._server_laeuft, uhr=bench._uhr, schlafen=bench._schlafen)

    bench._server_laeuft = _server_laeuft
    bench._beenden = _beenden
