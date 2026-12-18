"""FL-Prozess unter Windows finden (Plan docs/superpowers/plans/2026-11-19-windows.md, Task W2.1).

Schablone ist die Mac-Logik in routes/menubar.py (fl_pid → _fl_pid → _fl_pid_aus_ps → _ist_fl_programm): Sie bleibt
unverändert. Getauscht wird nur die unterste Schicht. Die Prozessliste kommt aus Toolhelp32 statt `ps`, der Programmpfad
aus QueryFullProcessImageNameW statt libproc, „lebt“ aus GetExitCodeProcess statt os.kill (unter Windows wäre os.kill
Strg+C oder ein hartes Beenden). FL ist das Programm FL64.exe im Installordner von FL Studio 2026, FL Studio 21 zählt nicht.

Admin-Schutz: Läuft FL als Administrator, kämen unsere Tasten und Klicks still nicht an (UIPI). pruefe_rechte meldet
das; ist es nicht lesbar (Zugriff verweigert), gilt FL vorsichtshalber als erhöht (fail closed)."""

import ntpath
import os

from fl_mcp.routes import AussenFehler
from fl_mcp.windows import pfade, w32

FL_PROGRAMM_NAME = "FL64.exe"
ADMIN_TEXT = ("FL läuft als Administrator; Tasten und Klicks kämen dann nicht an. Bitte FL normal starten "
              "(nicht „Als Administrator ausführen“).")


class FLAlsAdmin(AussenFehler):
    pass


def _norm(pfad: str) -> str:
    # ntpath statt os.path: Windows-Pfade auch auf dem Mac (Testsuite dort) wie unter Windows vergleichen
    return ntpath.normcase(ntpath.normpath(pfad))


def ps_liste() -> list[tuple[int, str]]:
    """(pid, Programm) wie menubar._ps_liste: für FL64.exe der volle Pfad (nur dort wird nachgefragt), sonst der Name."""
    return [(pid, (w32.programm_pfad(pid) or name) if name.lower() == FL_PROGRAMM_NAME.lower() else name)
            for pid, name in w32.prozesse()]


def ist_fl_programm(pfad: str | None, plists: dict | None = None) -> bool:
    """Ist pfad FL Studio 2026 (FL64.exe im Installordner)? plists: nur der Form halber (Mac-Signatur)."""
    return bool(pfad) and _norm(pfad) == _norm(str(pfade.fl_installordner() / FL_PROGRAMM_NAME))


def programm_pfad(pid: int) -> str | None:
    return w32.programm_pfad(pid)


def lebt(pid: int) -> bool:
    return w32.lebt(pid)


def keine_ws_pids() -> list[int]:
    """menubar._ws_pids (NSWorkspace) gibt es unter Windows nicht: leer, die Mac-Logik nimmt dann die Prozessliste."""
    return []


def kein_info_plist(_app: str) -> None:
    return None


def fl_pid_windows() -> int | None:
    return next((pid for pid, p in ps_liste() if ist_fl_programm(p) and lebt(pid)), None)


_GEPRUEFT: set = set()


def rechte_fuer(pid: int) -> None:
    """pruefe_rechte einmal je FL-Prozess (Prüfung W4–W8, Hinweis 16): Wird FL nach dem Serverstart neu gestartet, etwa
    als Administrator, prüft die erste Eingabe an den neuen Prozess die Rechte noch einmal."""
    if pid not in _GEPRUEFT:
        pruefe_rechte(pid)
        _GEPRUEFT.add(pid)


def pruefe_rechte(pid: int) -> None:
    """Stoppt nur, wenn FL höher steht als dieser Prozess. Läuft der Server selbst erhöht (gemessen 19.11.: auf
    dem PC des Nutzers ist die Benutzerkontensteuerung aus, EnableLUA=0, alles läuft erhöht), kommen Eingaben an."""
    if w32.ist_erhoeht(os.getpid()) is True:
        return
    if w32.ist_erhoeht(pid) is not False:
        raise FLAlsAdmin(ADMIN_TEXT)
