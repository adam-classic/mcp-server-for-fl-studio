#!/usr/bin/env python3
"""Plugin-Hook PreToolUse und PostToolUse auf Computer-Use (Phase 7, Task L, E12; hooks/hooks.json): Jeder Einsatz von
Computer-Use an FL ist eine Lücke und kommt ins Lücken-Log (fl_mcp.luecken, Weg "computer_use"). An FL heißt: Der
Aufruf nennt die Bundle-ID von FL als app (gemeldet nachher), oder er nennt keine App und FL ist vor oder nach dem
Werkzeug vorne (etwa computer_batch, der in FL klickt und mit cmd+tab endet; Phase 8, TA1-7). Vorher meldet nur ein
Aufruf ohne App mit tool_use_id (im Schema von Claude Code 2.1.311 in beiden Ereignissen); die Kennung steht in der
Zeile, nachher kommt dieselbe nicht noch einmal.
request_access, list_apps und list_granted_applications sind keine Lücke. Nur Standardbibliothek und fl_mcp.luecken;
endet immer mit 0 (ein Fehler hier darf Claude nicht stören). Live erst mit der Installation (Phase 8); bis dahin ist
der Hook live ungeprüft.

hooks/hooks.json startet PostToolUse mit "async": true (Schema von Claude Code 2.1.311: läuft im Hintergrund, ohne
Claude aufzuhalten; der Hook gibt nichts zurück), PreToolUse ohne (sonst sähe er die App erst, wenn das Werkzeug schon
läuft), beide mit uv run --no-sync (nie ein Abgleich der Umgebung, also nie eine Installation bei jedem
Computer-Use-Aufruf; das Skript braucht nur die Standardbibliothek und src/)."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fl_mcp import luecken  # noqa: E402

FL_BUNDLE = "com.image-line.flstudio"          # gleich menubar.FL_BUNDLE (Test)
# Keine Lücke: Zugang erfragen, Apps auflisten, Vollbild-Steuerung holen oder abgeben, die Zwischenablage (kein Einsatz
# an FL, auch wenn FL vorne ist)
NICHT_LUECKE = ("request_access", "list_apps", "list_granted_applications", "request_full_control",
                "release_full_control", "read_clipboard", "write_clipboard")
# FL als app: die Bundle-ID oder der Anzeigename („FL Studio“, bei open_application), auch mit Jahr wie der Name der
# App („FL Studio 2026“); ohne Groß- und Kleinschreibung
_FL_NAME = re.compile(r"(?:%s|fl studio(?: \d{4})?)" % re.escape(FL_BUNDLE), re.IGNORECASE)
WERKZEUGE = ("mcp__computer-use__", "mcp__remote-devices__computer")
FRIST = 2                                      # Sekunden je Aufruf von lsappinfo
_BUNDLE = re.compile(r'(?:bundleID|"CFBundleIdentifier")="([^"]+)"')


def vorne_bundle() -> str | None:
    """Die Bundle-ID der App vorne (lsappinfo); bei jedem Fehler None."""
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=FRIST).stdout.strip()
        aus = subprocess.run(["lsappinfo", "info", "-only", "bundleid", asn], capture_output=True, text=True,
                             timeout=FRIST).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = _BUNDLE.search(aus)
    return m.group(1) if m else None


def ist_fl(eingabe: dict, vorne: Callable[[], str | None]) -> bool:
    name = eingabe.get("tool_name")
    if not isinstance(name, str) or not name.startswith(WERKZEUGE) or name.endswith(NICHT_LUECKE):
        return False
    werte = eingabe.get("tool_input")
    app = werte.get("app") if isinstance(werte, dict) else None
    if app is None:
        return vorne() == FL_BUNDLE
    return isinstance(app, str) and _FL_NAME.fullmatch(app.strip()) is not None


def main(stdin=sys.stdin, vorne: Callable[[], str | None] = vorne_bundle) -> int:
    try:
        eingabe = json.loads(stdin.read() or "{}")
        if not isinstance(eingabe, dict):
            return 0
        app = (eingabe.get("tool_input") or {}).get("app")
        kennung = eingabe.get("tool_use_id") if app is None and isinstance(eingabe.get("tool_use_id"), str) else None
        vorher = eingabe.get("hook_event_name") == "PreToolUse"
        if vorher and not kennung:             # vorher nur ohne App und mit Kennung, sonst doppelt (Phase 8, TA1-7)
            return 0
        if not ist_fl(eingabe, vorne):
            return 0
        if kennung and not vorher and any(kennung in str(z.get("was")) for z in luecken.lesen()[0]):
            return 0                           # schon vor dem Werkzeug gemeldet
        luecken.melden("computer_use", "%s %s%s" % (eingabe["tool_name"], app or "(ohne App, FL vorne)",
                                                    " " + kennung if kennung else ""))
    except Exception:          # immer 0: kaputtes Ereignis oder sonst ein Fehler hält Claude nicht an
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
