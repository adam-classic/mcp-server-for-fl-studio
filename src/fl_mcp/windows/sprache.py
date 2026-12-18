"""FLs Sprache unter Windows (englisches FL, Auftrag docs/an-windows-englisch-2026-12-16.md, 16.12.2026).

Am Mac liest fl_mcp.sprache.aktiv() die Menütitel über die Bedienungshilfen. Unter Windows gibt es die nicht: FL zeichnet
seine Menütitel selbst in die Titelleiste des Hauptfensters (menue.titel_stelle findet sie dort schon per Texterkennung).
aktiv() liest dieselbe Stelle, aber aus dem Fensterbild (w32.fenster_bild, PrintWindow), also auch, wenn FL verdeckt ist.

- „de“: mindestens MINDEST Titel aus DEUTSCH und höchstens einer aus ENGLISCH erkannt, „en“ umgekehrt. Beides wird je
  FL-Prozess gemerkt (die Sprache wechselt nur mit einem FL-Neustart).
- „fremd“: Die Texterkennung liest mindestens FREMD_WOERTER Wörter, aber höchstens einen Titel aus jeder Liste (FL läuft
  in einer anderen Sprache). Nicht gemerkt: Ein Lesefehler soll FL nicht dauerhaft sperren.
- None: nicht lesbar (kein Hauptfenster, kein Bild, zu wenig Text). Dann bleibt alles wie bisher (deutsche Wege, die im
  englischen FL nichts finden und darum nichts klicken). None und „fremd“ gelten WIEDERHOLEN s lang, damit nicht jeder
  Aufruf die Texterkennung startet.

englisch_paare() ersetzt sprache.englisch_paare: die Paare vom Mac (data/sprachen/en.json, aus demselben FL), darüber die
unter Windows gemessenen aus data/sprachen/en_windows.json. „karten“ kommt nur aus der Windows-Datei (Falle 4 des
Auftrags: die Bildnamen und Rahmen des Mac gelten nicht für die Windows-Karten). „menue“ enthält unter Windows auch die
Geschwister der Ziele: Die Texterkennung vergleicht ein ganzes offenes Menü (menue._zeile_im_menue)."""
import json
import time
from functools import lru_cache
from pathlib import Path

from fl_mcp import sprache

DATEI = Path(__file__).resolve().parents[3] / "data" / "sprachen" / "en_windows.json"
# Menütitel der Leiste (sprache.WEG-Pfade der ersten Ebene); „Tools“ heißt in beiden Sprachen gleich und zählt nicht
DEUTSCH = ("Datei (F)", "Bearbeiten (E)", "Hinzufügen (A)", "Ansicht (V)", "Optionen (O)", "Hilfe")
MINDEST = 3                 # so viele Titel einer Sprache müssen erkannt sein
FREMD_WOERTER = 5           # so viele Wörter muss die Texterkennung lesen, damit „keins passt“ als fremde Sprache gilt
WIEDERHOLEN = 10.0          # s: so lange gilt ein ungemerktes Ergebnis (None, „fremd“)
_gemerkt: dict = {}         # pid -> „de“/„en“
_kurz: dict = {}            # pid -> (Zeitpunkt, Ergebnis)


@lru_cache(maxsize=1)
def englisch_paare() -> dict | None:
    """Wie sprache.englisch_paare, für Windows: None, solange englisches FL am Mac nicht eingemessen ist (dann gibt es
    keine Paare für die Ziele). Sonst die Mac-Paare, ergänzt und überschrieben durch die Windows-Messung; „karten“ nur
    aus der Windows-Messung."""
    if not sprache.DATEI.is_file():
        return None
    mac = json.loads(sprache.DATEI.read_text(encoding="utf-8"))
    win = json.loads(DATEI.read_text(encoding="utf-8")) if DATEI.is_file() else {}
    paare = {**mac, "karten": win.get("karten", {})}
    for teil in ("menue", "hinweise", "titel"):
        paare[teil] = {**mac.get(teil, {}), **win.get(teil, {})}
    paare["undo_plugin"] = sorted({*mac.get("undo_plugin", []), *win.get("undo_plugin", [])})
    return paare


def leisten_titel() -> dict[str, tuple[str, ...]]:
    """„de“/„en“ -> die Titel der Leiste, wie die Texterkennung sie vergleicht (normiert, erstes Wort)."""
    from fl_mcp.windows import menue
    paare = (englisch_paare() or {}).get("menue", {})
    en = tuple(paare[t] for t in DEUTSCH if t in paare)
    return {"de": tuple(menue.normiert(t).split()[0] for t in DEUTSCH),
            "en": tuple(menue.normiert(t).split()[0] for t in en)}


def aus_woertern(woerter: list[str]) -> str | None:
    """„de“, „en“, „fremd“ oder None aus den Wörtern der Titelleiste (rein, ohne FL)."""
    from fl_mcp.windows import menue
    gelesen = [menue.ohne_punkte(menue.normiert(w)) for w in woerter]
    gelesen = [w for w in gelesen if w]
    titel = leisten_titel()

    def treffer(liste) -> int:
        return sum(any(w == menue.ohne_punkte(t) for w in gelesen) for t in liste)
    de, en = treffer(titel["de"]), treffer(titel["en"]) if titel["en"] else 0
    if de >= MINDEST and en <= 1:
        return "de"
    if titel["en"] and en >= MINDEST and de <= 1:
        return "en"
    if de <= 1 and en <= 1 and len(gelesen) >= FREMD_WOERTER:
        return "fremd"
    return None


def woerter_der_leiste() -> list[str] | None:
    """Die Wörter in FLs Titelleiste (Fensterbild des Hauptfensters, derselbe Ausschnitt wie menue.titel_stelle);
    None ohne Hauptfenster oder Bild."""
    from fl_mcp.routes import menubar
    from fl_mcp.windows import fenster, menue, w32
    pid = menubar.fl_pid()
    haupt = [w for w in w32.fenster_liste(nur_sichtbar=True) if w["pid"] == pid and w["klasse"] == fenster.HAUPT_KLASSE]
    if not haupt:
        return None
    bild = w32.fenster_bild(haupt[0]["hwnd"])
    if bild is None:
        return None
    b, h, px = bild
    links, hoehe = b // 3, min(menue.TITEL_HOEHE, h)
    if b - links <= 0 or hoehe <= 0:
        return None
    teil = b"".join(px[(j * b + links) * 4:(j * b + b) * 4] for j in range(hoehe))
    return [w["text"] for z in menue.ocr(teil, b - links, hoehe, faktor=3) for w in z["woerter"]]


def aktiv() -> str | None:
    """Ersetzt sprache.aktiv unter Windows (siehe Kopf)."""
    from fl_mcp.routes import menubar
    try:
        pid = menubar.fl_pid()
    except Exception:       # noqa: BLE001  FL nicht da: unbekannt
        return None
    if pid in _gemerkt:
        return _gemerkt[pid]
    alt = _kurz.get(pid)
    if alt is not None and time.monotonic() - alt[0] < WIEDERHOLEN:
        return alt[1]
    try:
        woerter = woerter_der_leiste()
        ergebnis = None if woerter is None else aus_woertern(woerter)
    except Exception:       # noqa: BLE001  nicht lesbar heißt unbekannt, nicht „fremd“
        ergebnis = None
    if ergebnis in ("de", "en"):
        _gemerkt.clear()
        _kurz.clear()
        _gemerkt[pid] = ergebnis
    else:
        _kurz[pid] = (time.monotonic(), ergebnis)
    return ergebnis


def vergessen() -> None:
    """Gemerkte Sprache verwerfen (Messwerkzeug, Tests)."""
    _gemerkt.clear()
    _kurz.clear()
