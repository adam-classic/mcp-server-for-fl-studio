"""Startbefehl des Servers unter Windows (Plan docs/superpowers/plans/2026-11-19-windows.md, W4.1).

Aufruf:  uv run --directory <repo> python -m fl_mcp.windows.start

Reihenfolge (fest, test_start prüft sie):
1. Weiche einschalten (Mac-Teile gegen Windows-Fassungen oder Sperren tauschen)
2. DPI-bewusst je Monitor, vor dem ersten Fensteraufruf (sonst sind Rahmen und Klicks skaliert)
3. Pfade setzen (FL-Benutzerordner, Notendatei)
4. Rechte prüfen, falls FL läuft (FL als Administrator: Eingaben kämen nicht an)
5. der Server selbst (fl_mcp.server.main; startet auch den Lauscher)

Nie den Mac-Befehl `fl-mcp` unter Windows benutzen: Er schaltet die Weiche nicht ein."""

import sys


def main() -> None:
    from fl_mcp import windows
    windows.einschalten()
    from fl_mcp.windows import pfade, prozess, w32
    stufe = w32.dpi_bewusst()
    if stufe != 2:          # sonst wären Rahmen, Bilder und Klicks skaliert (Prüfung W4–W8, Hinweis 7)
        sys.exit("Windows hat den Server nicht DPI-bewusst je Monitor gemacht (Stufe %s statt 2); ohne das stimmen "
                 "Klickstellen nicht. Abbruch." % stufe)
    pfade.setzen()
    pid = prozess.fl_pid_windows()
    if pid is not None:
        prozess.pruefe_rechte(pid)
    from fl_mcp import server
    server.main()


if __name__ == "__main__":
    sys.exit(main())
