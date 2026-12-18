"""FLs Sprache, erkannt an den Menüs der Menüleiste, und die Übersetzung der deutschen Texte ins englische FL.

Katalog, Klick-Karten und ids sind deutsch. Übersetzt wird erst direkt vor dem Vergleich mit FL: Menüpfade
(menubar._gehe), Hinweistexte (clicks._hinweis_passt), Fenstertitel und die Menütitel beim Einlesen der Plugins
(names). Die Paare stehen in data/sprachen/en.json; sie stammen aus FL selbst (tests/abnahme/sprache_messen.py), von Hand
steht dort nichts. Fehlt ein Paar, bleibt der deutsche Text stehen und passt in FL auf nichts: Es wird nie geraten.

Englisches FL gilt erst als „en“, wenn die Datei da ist. Bis dahin, und in jeder anderen Sprache, ist FL „fremd“: Menü- und
Klickwege, die Dialogtabelle und das Erkennen von Plugin-Schritten im Rückgängig (undo.PLUGIN_UNDO) sperren dann, statt zu
raten; API-Befehle und Tastenkürzel gehen weiter. Die Sprache wechselt nur mit einem FL-Neustart, darum gemerkt je
FL-Prozess (pid)."""
import json
from functools import lru_cache
from pathlib import Path

from fl_mcp import flstand

DATEI = Path(__file__).resolve().parents[2] / "data" / "sprachen" / "en.json"
DEUTSCH = ("Bearbeiten (E)", "Hinzufügen (A)")      # Menüs der Menüleiste im deutschen FL (tests/fixtures/fl_menubar.json)
WEG = " › "                                         # trennt die Ebenen eines Menüpfads in en.json (wie menubar.WEG)
GRUND = ("FLs Menüleiste zeigt weder die deutschen noch die englischen Titel, FL läuft also vermutlich in einer anderen "
         "Sprache. Menü- und Klickwege, FLs Dialoge und das Erkennen von Plugin-Schritten sind nur für deutsches und "
         "englisches FL eingemessen; API-Befehle und Tastenkürzel gehen weiter.")
_gemerkt: dict = {}


@lru_cache(maxsize=1)
def englisch_paare() -> dict | None:
    """data/sprachen/en.json: {"menue": {deutscher Pfad bis zum Titel: englischer Titel}, "hinweise": {deutsch: englisch},
    "titel": {deutscher Titelanfang: englischer}, "karten": {Klick-Karte: {Element oder „anker“: {Feld: Wert im englischen FL}}}};
    None, solange englisches FL nicht eingemessen ist."""
    if not DATEI.is_file():
        return None
    return json.loads(DATEI.read_text(encoding="utf-8"))


def aus_titeln(titel) -> str:
    """„de“ oder „en“, wenn die Menüs der Leiste die deutschen bzw. eingemessenen englischen Titel tragen, sonst „fremd“."""
    if all(t in titel for t in DEUTSCH):
        return "de"
    paare = englisch_paare()
    return "en" if paare and all(paare["menue"].get(t) in titel for t in DEUTSCH) else "fremd"


def aktiv() -> str | None:
    """„de“, „en“ oder „fremd“ für das laufende FL. None: nicht lesbar (keine Bedienungshilfen-Freigabe, FL weg) oder
    Windows (dort liest menubar.list_menu den deutschen Menübaum aus dem Repo, nicht FLs Menü; eine Erkennung fehlt noch)."""
    if flstand.plattform() != "mac":
        return None
    from fl_mcp.routes import menubar
    try:
        pid = menubar.fl_pid()
        if pid not in _gemerkt:
            sprache = aus_titeln(menubar.list_menu([]))
            _gemerkt.clear()
            _gemerkt[pid] = sprache
        return _gemerkt[pid]
    except Exception:       # noqa: BLE001  nicht lesbar heißt unbekannt, nicht „fremd“: die Wege prüfen dann selbst
        return None


def fremd() -> bool:
    """FL läuft erkennbar in einer nicht eingemessenen Sprache (unbekannt zählt nicht: dann bleibt alles wie bisher)."""
    return aktiv() == "fremd"


def englisch() -> bool:
    return aktiv() == "en"


def menue_pfad(pfad: list[str]) -> list[str]:
    """Der deutsche Menüpfad mit den englischen Titeln. Ohne Paar bleibt ein Titel, wie er ist: Titel, die aus FL selbst
    gelesen sind (Plugin-Pfade, der Undo-Titel), stehen schon in FLs Sprache. Die Datei-Befehle stehen je nach Lauf unter
    „FL Studio“ (menubar.DATEI_MENUES); ihre Paare führt en.json unter „Datei (F)“."""
    menue = (englisch_paare() or {"menue": {}})["menue"]
    schluessel = ["Datei (F)" if i == 0 and t == "FL Studio" else t for i, t in enumerate(pfad)]
    return [t if i == 0 and t == "FL Studio" else menue.get(WEG.join(schluessel[:i + 1]), t) for i, t in enumerate(pfad)]


def menue_titel(*pfad: str) -> set[str]:
    """Der letzte Titel des deutschen Menüpfads in jeder eingemessenen Sprache, für Bäume, die aus FL gelesen sind."""
    return {pfad[-1], menue_pfad(list(pfad))[-1]}


def hinweis(text: str) -> str:
    """Der deutsche Hinweistext (Anfang) einer Klick-Karte in FLs Sprache."""
    return englisch_paare()["hinweise"].get(text, text) if englisch() else text


def titel(text: str) -> str:
    """Ein deutscher Fenstertitel (Anfang) in FLs Sprache."""
    return englisch_paare()["titel"].get(text, text) if englisch() else text


def karte(name: str) -> dict:
    """Was an den Elementen der Klick-Karte name im englischen FL anders ist (Element -> Felder), sonst {}."""
    return englisch_paare()["karten"].get(name, {}) if englisch() else {}
