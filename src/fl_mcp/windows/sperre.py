"""Sperren der Windows-Weiche (Plan docs/superpowers/plans/2026-11-19-windows.md, Task W1.1).

Jede Mac-eigene Funktion, die unter Windows noch keine eigene Fassung hat, wird durch eine Sperre ersetzt: Sie tut
nichts und meldet laut „unter Windows noch nicht gebaut“ (fail closed). So kann kein Mac-Weg (AX, Quartz, `ps`,
`os.kill`) unter Windows laufen, und Claude bekommt eine klare deutsche Meldung statt eines rätselhaften Fehlers."""

from fl_mcp.routes import AussenFehler

NOCH_NICHT = "unter Windows noch nicht gebaut"


class WindowsNochNichtGebaut(AussenFehler):
    """Ein Schritt brauchte eine Funktion, die es unter Windows noch nicht gibt. Es ging nichts an FL."""


def sperre(modul: str, name: str, grund: str = NOCH_NICHT):
    """Eine Funktion, die bei jedem Aufruf WindowsNochNichtGebaut wirft. Der Text endet auf „<kurzmodul>.<name>“."""
    text = "%s: %s.%s" % (grund, modul.rsplit(".", 1)[-1], name)

    def gesperrt(*_a, **_k):
        raise WindowsNochNichtGebaut(text)

    gesperrt.__name__ = gesperrt.__qualname__ = name
    gesperrt.windows_sperre = text
    return gesperrt
