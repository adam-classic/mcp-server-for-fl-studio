"""Windows-Kürzel mit Quelle für die Antworten des MCP (Auftrag „Windows-Kürzel validiert“, 22.11.2026).

Was: data/windows/kuerzel_quellen.json (erzeugt von windows/kuerzel_quellen.py aus Image-Lines Seite „Keyboard & Mouse
Shortcuts“) ordnet jeder Handbuch-Zeile ihre Windows-Schreibweise und ihren Katalog-Eintrag zu. Hier wird daraus je
Katalog-id das Windows-Kürzel und seine Fundstelle (URL, gelesen am, Abschnitt, Zeile, Live-Stand unter Windows).

Warum: Der Katalog führt Kürzel in Mac-Schreibweise. Für ausführbare Einträge lässt sich das mechanisch übersetzen
(tasten.windows_schreibweise), für die 96 Wissen-Einträge nicht: dort steht Mac-Text wie „Fn+Delete“ (= Windows Entf) oder
„Opt+Right-Click“. Ohne diese Tabelle nannte der MCP unter Windows den Mac-Text als Windows-Kürzel.

Regel für kuerzel_windows: erst die Zeile, deren Taste der MCP für diesen Eintrag sendet, dann die erste Zeile des
Eintrags (Wissen, Menü- oder API-Eintrag mit Handbuch-Zeile), sonst (Kürzel nur aus FLs Menüleiste, nicht auf der Seite)
die mechanische Übersetzung mit kuerzel_quelle = None und kuerzel_herkunft.

Fragt der Nutzer nach einem Kürzel, um es selbst zu drücken, reicht „windows_live: fehler“ nicht: Wo das Kürzel unter
Windows anders wirkt (deutsche Tastatur, nur gehalten …), steht in data/windows/kuerzel_hinweise.json ein Satz in
Klartext mit dem Ausweg (Image-Lines Menüpfad, live geprüft); quelle() gibt ihn als „windows_hinweis“ mit."""

import json
from functools import lru_cache
from pathlib import Path

DATEI = Path(__file__).resolve().parents[3] / "data" / "windows" / "kuerzel_quellen.json"
HINWEISE = DATEI.with_name("kuerzel_hinweise.json")
NUR_MENUE = ("aus FLs Menüleiste (am Mac aufgezeichnet, Mac-Kürzel mechanisch übersetzt: cmd → Strg, opt → Alt); "
             "steht nicht auf Image-Lines Kürzel-Seite")


@lru_cache(maxsize=1)
def daten(pfad: Path = DATEI) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def hinweise(pfad: Path = HINWEISE) -> dict[str, str]:
    """id -> Klartext-Hinweis zum Windows-Kürzel (leer, wenn die Datei fehlt)."""
    try:
        return {k: v["hinweis"] for k, v in json.loads(pfad.read_text(encoding="utf-8"))["eintraege"].items()}
    except FileNotFoundError:
        return {}


@lru_cache(maxsize=1)
def je_id() -> dict[str, list[tuple[dict, dict]]]:
    """id -> [(Zeile, Ziel)] in Seiten-Reihenfolge, die Zeile mit der gesendeten Taste zuerst."""
    out: dict[str, list] = {}
    for z in daten()["zeilen"]:
        for t in z["ziele"]:
            out.setdefault(t["id"], []).append((z, t))
    for liste in out.values():
        liste.sort(key=lambda zt: not zt[1]["sendet_der_mcp"])
    return out


def quelle(aid: str) -> dict | None:
    """Fundstelle des Windows-Kürzels eines Eintrags, oder None (nicht auf Image-Lines Seite)."""
    treffer = je_id().get(aid)
    if not treffer:
        return None
    q = daten()["quelle"]
    (z, t), rest = treffer[0], treffer[1:]
    out = {"kuerzel_windows": t["kuerzel_windows"], "url": q["url"], "seite": q["titel"], "gelesen_am": q["gelesen_am"],
           "abschnitt": z["abschnitt"], "zeile_handbuch": "%s – %s" % (z["handbuch"], z["aktion"]),
           "windows_live": t["windows_live"], "windows_beleg": t["windows_beleg"]}
    if aid in hinweise():
        out["windows_hinweis"] = hinweise()[aid]
    if rest:
        out["auch"] = ["%s (%s)" % (t2["kuerzel_windows"], z2["aktion"]) for z2, t2 in rest]
    return out


def kuerzel_windows(aid: str, shortcut_mac: str | None) -> tuple[str | None, dict | None, str | None]:
    """(Windows-Kürzel, Fundstelle oder None, Herkunft-Text, wenn nicht von der Seite)."""
    q = quelle(aid)
    if q is not None:
        return q["kuerzel_windows"], q, None
    if not shortcut_mac:
        return None, None, None
    from fl_mcp.windows import tasten
    return tasten.windows_schreibweise(shortcut_mac), None, NUR_MENUE
