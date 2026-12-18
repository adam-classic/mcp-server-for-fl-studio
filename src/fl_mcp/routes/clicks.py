"""Klick-Route (Phase 5). Teil 1 (Task 13): Kartenformat, Geometrie und Fenster-Erkennung; dort wird nichts bewegt und
nichts geklickt. Teil 2 (Task 14, unten ab „der bewachte Klick“): click, vorab und route.

Eine Karte (data/clickmaps/<name>.json, Format in data/clickmaps/README.md) sagt, wo in einem FL-Fenster ein
Bedienelement liegt und woran sich die Stelle vor dem Klick belegen lässt (Hinweistext oder Referenzbild). Regeln:
- Kein Element ohne Beleg der Stelle: Hinweistext (Anfang von ui.getHintMsg) oder Referenzbild; ein Rasterelement erbt
  den Beleg seines Rasters. Grund: Mixer, Channel Rack, Playlist und Piano Roll liegen im selben macOS-Fenster; liegt
  eines FL-intern über dem anderen, merken das weder der Window Server noch AX.
- nie_klicken: Das Element steht nur zur Vollständigkeit in der Karte (docs/bewusst-nicht-eingebaut.md: MIDI, Konto,
  Kauf, Speichern …). Es braucht keinen Beleg und keine Art; die Route lehnt es ab.
- Ein unbekanntes Feld an einem Element ist ein Fehler: Ein Tippfehler darf keinen Schutz still abschalten.
- Kartennamen und Bildnamen führen nie aus dem Kartenordner heraus.
- Doppelte JSON-Schlüssel und nicht endliche Zahlen sind Fehler: json.loads nähme still den letzten Wert, ein zweites
  Element gleichen Namens könnte so ein nie_klicken aufheben.
- bild.rahmen ist ein Versatz zum Punkt des Elements ([dx, dy, breite, hoehe], beim Raster ab dem Punkt des
  Ursprungs): Die Referenzfläche wandert bei jeder Bezugsart mit (bild_flaeche).
- Ein einfarbiges Referenzbild ist kein Beleg (es passt auf jede gleichfarbige Stelle): Es macht die Karte immer
  ungültig (auch neben einem Hinweistext, auch als pruefung.datei), und beim Klick gilt es nie als Treffer.
- Ein Raster hat eine Obergrenze (spalte_bis, zeile_bis): Ein Platzhalter außerhalb wird abgelehnt, bevor sich etwas
  bewegt.
- suchen (nur in einer Popup-Karte, Task 12): Das Element hat keine feste Lage; geklickt wird dort, wo sein
  Referenzbild genau einmal im frischen Bild des Popups steht (eine Zeile in einer Liste, die sich verschiebt, etwa
  „Claude Notes“ in der Skript-Liste). Punkt = Treffer minus (dx, dy) aus bild.rahmen.

Lage eines Fensters: ein eigenes macOS-Fenster von FL über seinen Titelanfang (window_rect), ein Unterfenster im
Projektfenster über ein Ankerbild seiner linken oberen Ecke (finde_anker, innen_rect); ebenso ein befestigter
Plugin-Editor (Art os_plugin, Messung E1 am 14.11.: Er hat kein eigenes macOS-Fenster). ui.crDisplayRect und
ui.miDisplayRect (Spec 5.1) liefern keine Fensterlage: beide zeichnen ein Rechteck in FL (live 05.11.).

Layout-Melder (Phase 7, Anforderung 2 vom 20.11.): Gesucht wird erst mit der Originalkarte, dann mit ihrer kalibrierten
Fassung (Abschnitt „kalibrierte Fassung“, fl_mcp.kalibrieren); vor dem ersten Klick je FL-Prozess und danach höchstens
alle 10 Minuten prüft fl_mcp.aussehen, ob Theme oder Anordnung anders sind als bekannt, und schlägt er an, wird nicht
geklickt (LayoutGeaendert). Jedes nicht erkannte Fenster bekommt die Diagnose „Theme oder Layout geändert?“ angehängt.

Teil 2, Leitsätze (Review Focus von Task 14); im Zweifel wird abgelehnt statt geklickt:
1. Ein Klick landet nie woanders. Jeder Punkt des Ablaufs in click ist ein Prüfpunkt: FL vorne, kein Dialog, kein
   fremdes Popup, Unterfenster fokussiert, Punkt im freien Bildschirmbereich, Referenzbild, nichts darüber (auch kein
   unsichtbares Fenster, auch nicht Wispr Flow), Hinweistext, und direkt vor dem Klick noch einmal Anker, Treffer,
   Zeigerort, Benutzer-Ruhe und Verdeckung. Scheitert einer, wird nicht geklickt, und der Zeiger steht wieder am
   Anfangsort (außer ein Mensch hat ihn bewegt: dann bleibt er dort).
2. Vor dem Holen nach vorne und direkt vor dem Klick gilt die Ruhe-Prüfung fenster.unruhe (Diktat, Tippen, Maus).
   Nach dem physischen Klick heißt ein Fehler nie „nichts geklickt“ und wird nie als abgelehnt gebucht, wenn offen
   ist, was der Klick bewirkt hat: NachDemKlick (bucht unsicher), AussenGelaufen, PopupBleibtOffen (_nach_fehler).
3. Nichts geht über die Brücke, solange ein Dialog oder Popup offen ist: In einer Folge (Klicks in Popups, die der
   vorige Klick geöffnet hat) benutzt click die Brücke nie; davor nur für Fokus (Punkt 4) und Hinweistext (Punkt 9)
   des ersten Klicks. Neue FL-Fenster ordnet fenster.fenster_einordnen nach jedem Klick ein; Escape geht nur an
   belegte eigene Popups, nie an ein gesperrtes Fenster.

Katalog-Form eines Klick-Eintrags (route "clicks", alles in ziel; README „Klick-Einträge“):
{"karte", "element", "vorher": [...], "folge": [{"karte", "element"}], "nachher": [...], "oeffnet_popup": bool,
 "oeffnet_fenster": bool, "pruefung": {"art": "api" | "hinweis" | "pixel" | "popup" | "fenster", ...},
 "antwort": fester Satz, den die Route im Ergebnis durchreicht (Task 15)}.
"""

import colorsys
import contextlib
import copy
import dataclasses
import itertools
import json
import math
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fl_mcp import sprache
from fl_mcp.bridge import FLCallError, FLNichtGesendet, FLNotReachable
from fl_mcp.routes import AussenBeschaeftigt, AussenFehler, AussenGelaufen, AussenUnfertig, api, fenster, keys, menubar, rec

KARTEN = Path(__file__).resolve().parents[3] / "data" / "clickmaps"
BEZUEGE = ("anteil", "oben_links", "oben_rechts", "unten_links", "unten_rechts")
# zeigen: den Zeiger nur auf das Element bewegen, kein Klick. Nur in einer Popup-Karte, an einer Menüzeile, deren
# Untermenü beim Darüberfahren aufgeht (Messung M6 am 14.11. und Block N am 16.11.: 0,34 s nach der Bewegung, ein Klick
# auf die Zeile ändert danach nichts). Das Untermenü ist dann das Popup der Stufe, die nächste Stufe klickt darin.
ARTEN = ("klick", "doppelklick", "rechtsklick", "ziehen", "zeigen")
ERKENNUNGEN = ("innen", "os_titel", "os_plugin", "os_kanal", "os_popup")
# Diese Arten liegen im Projektfenster und werden dort über ein Ankerbild gefunden: die Unterfenster (innen), die
# befestigten Plugin-Editoren (os_plugin; der Name stammt aus der Zeit vor Messung E1, als ein eigenes Fenster erwartet war)
# und die befestigten Kanal-Einstellungen (os_kanal, Baurunde 9 B2: geöffnet und belegt von kanal_fenster).
IM_PROJEKTFENSTER = ("innen", "os_plugin", "os_kanal")
# Diese Arten brauchen vor dem Klick einen Beleg, dass FL das Fenster gerade zeigt (editor: plugin_fenster bzw. kanal_fenster)
MIT_BELEG = ("os_plugin", "os_kanal")
KARTENNAME = re.compile(r"[a-z0-9_]+(/[a-z0-9_]+)?")
ELEMENTNAME = re.compile(r"[a-z0-9_]+")
BILDNAME = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)*\.png")
ELEMENT_FELDER = frozenset({"x", "y", "bezug", "raster", "hinweis", "art", "nach", "bild", "destruktiv", "oeffnet_popup",
                            "oeffnet_fenster", "oeffnet_dialog", "ohne_verlauf", "pruefung", "vorher", "nachher", "folge",
                            "name_de", "name_en", "beschreibung", "statt", "nie_klicken", "suchen",
                            # L10, B13: die Lage misst die Route vor dem Klick (MESSEN), statt x, y, bezug und raster
                            "messen",
                            # nur für den Katalog-Generator (tools/build_click_catalog.py, Task 15):
                            "aendert_inhalt", "gegenschritt", "nicht_zurueck", "antwort",
                            # nur für die Live-Abnahme (tests/abnahme/karten.py): siehe LIVE
                            "live"})
# live: Das Element läuft in der Live-Abnahme nie („nie“) bzw. nur im gemeinsamen Termin („nur_gemeinsam“):
# Aufnehmen, Scharfschalten, Wiedergabe über 1 s (feste Regel 2). Im Produkt bleibt der Eintrag normal nutzbar.
LIVE = ("nie", "nur_gemeinsam")
_SCHALTER = ("nie_klicken", "destruktiv", "oeffnet_popup", "oeffnet_fenster", "oeffnet_dialog", "ohne_verlauf", "suchen",
             "aendert_inhalt")
PRUEF_ARTEN = ("api", "hinweis", "pixel", "popup", "fenster")
# Elemente, deren Lage die Route direkt vor dem Klick misst (L10, B13): Wert -> Kartenart, in der es das gibt
MESSEN = {"playlist_zelle": "innen", "mixer_slot": "innen"}
# Live 28.11.2026 (Phase 8, Lauf 2, Befund 2): Die Effekt-Slots stehen in der rechten Leiste des Mixers, und die rückt mit
# der Breite des Mixers nach rechts (schmal 17.11.: Pfeil 507 Punkte vom Ursprung, breit 28.11.: 979; mit festem Raster
# traf der Zeiger „Insert 10“, der Hinweistext verhinderte den Klick). Der Kopf der Leiste („Mixer -“ mit dem Symbol
# darunter, der Ersatz-Anker der Karte) steht immer gleich zu den Slots: Pfeil 12 Punkte rechts von seiner Ecke, Slot 0
# beginnt 52,8 tiefer, 20,44 je Slot (Bild 17.11.: Kopf 1083/226, Pfeil 1095, Slot 1 Mitte 289; Bild 28.11.: Kopf
# 1196/263, Slot 1 Mitte 326). Der Hinweistext „FX-Slot“ bleibt der Beleg vor dem Klick. Gesucht wird nur der Teil
# „Mixer -“ links oben im Kopfbild (kopf_teil): Die letzte Spalte zeigt den ersten Buchstaben des Spurnamens („M“ von
# Master, live 28.11. bei „Insert 3“ 4 Pixel anders, 0 Treffer), darunter steht der Eingang der Spur („(nichts)“).
MIXER_SLOT = {"dx": 12.0, "dy": 52.8, "zeile_px": 20.44, "anzahl": 10, "kopf_teil": (0, 0, 40, 22)}
# FL 26.2 hat bis zu 25 Plätze je Spur; eingemessen sind nur die ersten MIXER_SLOT["anzahl"]. Wie die längere Leiste
# aussieht (länger, scrollbar), ist nicht gemessen: dahinter kein Klick, sondern diese Meldung (vor jedem Senden).
SLOT_NICHT_EINGEMESSEN = ("Platz %d (slot %d) der Mixer-Spur ist noch nicht eingemessen: Den Slot-Pfeil kenne ich nur für "
                          "Platz 1 bis %d (slot 0 bis %d). FL 26.2 hat bis zu 25 Plätze je Spur; wo die weiteren in der "
                          "Slot-Leiste liegen, ist noch nicht live gemessen. Nichts geklickt.")
_TEXTE = ("name_de", "name_en", "beschreibung", "statt")


class KartenFehler(AussenFehler):
    """Die Karte fehlt, ist ungültig, oder das Element bzw. der Punkt ist unbekannt; nichts bewegt, nichts geklickt."""


class FensterNichtGefunden(AussenFehler):
    """Kein oder mehr als ein passendes Fenster, oder das Ankerbild wurde nicht genau einmal gefunden."""


class LayoutGeaendert(FensterNichtGefunden):
    """Der Layout-Melder (fl_mcp.aussehen) schlägt für das Zielfenster an: Theme oder Anordnung sind anders als bekannt.
    Nichts bewegt, nichts geklickt; der Text fragt, ob kurz kalibriert werden soll. befund: der Befund des Melders."""

    def __init__(self, text: str, befund=None):
        super().__init__(text)
        self.befund = befund


@dataclass(frozen=True)
class Karte:
    """Eine geprüfte Karte. erkennung trägt immer „art“ (auch bei der Kurzform); ordner: dort liegen ihre Bilder.
    variante: „original“ (die Karte im Repo) oder „kalibriert“ (dieselbe Karte mit den Bildern aus der Überlagerung im
    Datenordner, kalibriert()). gesperrt: Elemente, deren Bilder sich beim Kalibrieren nicht neu belegen ließen; in dieser
    Fassung wird dort nicht geklickt."""
    name: str
    fenster: str
    fl_version: str
    erkennung: dict
    elemente: dict
    raster: dict
    warnung: str = ""
    ordner: Path = KARTEN
    variante: str = "original"
    gesperrt: frozenset = frozenset()


# --- Karte prüfen und laden ---

def karten_pfad(name: str, ordner: Path = KARTEN) -> Path:
    """Die Datei der Karte name unter ordner; ein Name außerhalb des Formats (kein Pfad nach außen) ist ein KartenFehler."""
    if not isinstance(name, str) or not KARTENNAME.fullmatch(name):
        raise KartenFehler("Kartenname %s ist ungültig (erlaubt: a-z, 0-9, _ und höchstens ein Unterordner, z. B. "
                           "playlist oder popups/mixer_slot)." % repr(name)[:fenster.TITEL_MAX])
    return ordner / (name + ".json")


def _zahl(v) -> bool:
    """Eine endliche Zahl? Eine Ganzzahl jenseits von Fließkomma (math.isfinite wirft dort OverflowError) ist keine."""
    try:
        return type(v) in (int, float) and math.isfinite(v)
    except OverflowError:
        return False


def json_lesen(text: str):
    """JSON, in dem kein Objekt einen Schlüssel doppelt nennt (json.loads nähme still den letzten Wert); sonst ValueError."""
    def objekt(paare: list) -> dict:
        d = dict(paare)
        if len(d) != len(paare):
            namen = [k for k, _ in paare]
            raise ValueError("Schlüssel doppelt: %s" % ", ".join(sorted({k for k in namen if namen.count(k) > 1})))
        return d
    return json.loads(text, object_pairs_hook=objekt)


def _art(erkennung) -> str | None:
    """erkennung.art; die Kurzform {"caption_beginnt": …} ohne art gilt als os_titel."""
    if not isinstance(erkennung, dict):
        return None
    return erkennung.get("art", "os_titel" if "caption_beginnt" in erkennung else None)


def pruefe_karte(d: dict, name: str, ordner: Path = KARTEN) -> list[str]:
    """Die Probleme der Karte d (leer = gültig). Referenzbilder müssen neben der Karte liegen."""
    try:
        bilder = karten_pfad(name, ordner).parent
    except KartenFehler as e:
        return [str(e)]
    if not isinstance(d, dict):
        return ["Die Karte ist kein JSON-Objekt."]
    p: list[str] = []
    for feld in ("fenster", "fl_version", "gemessen"):
        if not isinstance(d.get(feld), str) or not d[feld].strip():
            p.append("„%s“ fehlt (Pflicht, Text)." % feld)
    erk, art = d.get("erkennung"), _art(d.get("erkennung"))
    nur_oben_links = art in IM_PROJEKTFENSTER and "anker_ende" not in erk

    def bild_da(datei, wo: str) -> None:
        if not isinstance(datei, str) or not BILDNAME.fullmatch(datei):
            p.append("%s: Bildname %r ist ungültig (nur a-z, 0-9, _ und Punkte, Endung .png, kein Pfad)." % (wo, datei))
        elif not (bilder / datei).is_file():
            p.append("%s: Referenzbild %s fehlt neben der Karte." % (wo, datei))

    def flaeche(b, wo: str) -> bool:
        """Prüft Fläche und Datei eines Referenzbilds; True nur, wenn beides stimmt und das Bild ein Muster hat."""
        r = b.get("rahmen") if isinstance(b, dict) else None
        if not (isinstance(r, list) and len(r) == 4 and all(_zahl(v) for v in r) and min(r[2:]) > 0):
            p.append("%s: bild braucht rahmen [dx, dy, breite, hoehe] (Versatz zum Punkt) und datei." % wo)
            return False
        n = len(p)
        bild_da(b.get("datei"), wo)
        if len(p) > n:
            return False
        try:
            return suchzeile(png_lesen(bilder / b["datei"]))[1] >= 2
        except KartenFehler as e:
            p.append("%s: %s" % (wo, e))
            return False

    def punkt(e, wo: str, anteil: bool = True) -> None:
        if not isinstance(e, dict) or not _zahl(e.get("x")) or not _zahl(e.get("y")):
            p.append("%s: x und y fehlen oder sind keine Zahlen." % wo)
        elif e.get("bezug") not in BEZUEGE or (e["bezug"] == "anteil" and not anteil):
            p.append("%s: bezug %r ist hier nicht erlaubt (%s)." % (wo, e.get("bezug"), ", ".join(BEZUEGE)))
        elif nur_oben_links and e["bezug"] != "oben_links":
            p.append("%s: ohne anker_ende ist nur bezug „oben_links“ erlaubt (die Fenstergröße ist nicht belegt)." % wo)
        elif min(e["x"], e["y"]) < 0 or (e["bezug"] == "anteil" and max(e["x"], e["y"]) > 1):
            p.append("%s: x und y liegen außerhalb des Fensters." % wo)

    mit_muster: set = set()        # Elemente, deren bild ein Muster hat (für die Popup-Regel unten)

    def beleg(e: dict, wo: str) -> bool:
        """Trägt e einen Hinweistext oder ein Referenzbild mit Muster? Beide werden dabei geprüft. Ein einfarbiges
        Bild passt auf jede gleichfarbige Stelle und ist kein Beleg (Nachprüfung Task 13, RW1); es ist immer ein Fehler,
        auch neben einem Hinweistext: Der Klick scheiterte sonst jedes Mal am Bild (Code-Prüfung Task 14, R-N3)."""
        h = e.get("hinweis")
        if h is not None and (not isinstance(h, str) or not h.strip()):
            p.append("%s: hinweis muss ein Text oder null sein." % wo)
        n, bild_ok = len(p), "bild" in e and flaeche(e["bild"], wo)
        if bild_ok:
            mit_muster.add(wo)
        elif "bild" in e and len(p) == n:
            p.append("%s: Referenzbild %s ist einfarbig und belegt keine Stelle; eine Fläche mit Muster wählen."
                     % (wo, e["bild"]["datei"]))
        return bool(h) or bild_ok

    if art not in ERKENNUNGEN:
        p.append("erkennung.art fehlt oder ist unbekannt (%s)." % ", ".join(ERKENNUNGEN))
    elif art in IM_PROJEKTFENSTER:
        if art == "innen" and (not isinstance(erk.get("wid"), str) or not erk["wid"].startswith("wid")
                               or erk["wid"] not in rec.consts()):
            p.append("erkennung.wid %r ist kein Fenstername aus FLs Konstanten (z. B. widPlaylist)." % (erk.get("wid"),))
        for n in ("anker", "anker_ende"):
            a = erk.get(n)
            if a is None and n == "anker_ende":
                continue
            v = a.get("versatz") if isinstance(a, dict) else None
            if not (isinstance(v, list) and len(v) == 2 and all(_zahl(w) for w in v)):
                p.append("erkennung.%s braucht bild und versatz [x, y]." % n)
                continue
            for b in ("bild", "bild_unfokussiert"):
                if b == "bild" or b in a:
                    bild_da(a.get(b), "erkennung.%s" % n)
        ersatz = erk.get("anker_ersatz")        # Baurunde 9, B3: weitere Anker derselben Ecke (z. B. auf dem Fensterkopf)
        if ersatz is not None:
            if not isinstance(ersatz, list) or not ersatz:
                p.append("erkennung.anker_ersatz muss eine nicht leere Liste von Ankern sein (bild, versatz).")
            for i, a in enumerate(ersatz if isinstance(ersatz, list) else []):
                v = a.get("versatz") if isinstance(a, dict) else None
                if not (isinstance(v, list) and len(v) == 2 and all(_zahl(w) for w in v)):
                    p.append("erkennung.anker_ersatz[%d] braucht bild und versatz [x, y]." % i)
                    continue
                for b in ("bild", "bild_unfokussiert"):
                    if b == "bild" or b in a:
                        bild_da(a.get(b), "erkennung.anker_ersatz[%d]" % i)
    if art not in IM_PROJEKTFENSTER and isinstance(erk, dict) and "anker_ersatz" in erk:
        p.append("erkennung.anker_ersatz gibt es nur bei Karten im Projektfenster (%s)." % ", ".join(IM_PROJEKTFENSTER))
    if art == "os_titel" and (not isinstance(erk.get("caption_beginnt"), str) or not erk["caption_beginnt"]):
        p.append("erkennung.caption_beginnt fehlt (Anfang des Fenstertitels).")

    raster = d.get("raster", {})
    if not isinstance(raster, dict):
        p.append("„raster“ ist kein Objekt.")
        raster = {}
    belegt = {}
    for rn, r in raster.items():
        wo = "Raster „%s“" % rn
        if not ELEMENTNAME.fullmatch(rn):
            p.append("%s: der Name darf nur a-z, 0-9 und _ enthalten." % wo)
        if not isinstance(r, dict):
            p.append("%s ist kein Objekt." % wo)
            continue
        punkt(r.get("ursprung"), wo + ", ursprung", anteil=False)
        # L10 (17.11.): ein Raster darf einspaltig sein (nur zeile, z. B. die Effekt-Slots der aktiven Mixer-Spur)
        achsen = [a for a in ("spalte", "zeile") if a == "zeile" or a in r or any(k.startswith("spalte") for k in r)]
        if not all(_zahl(r.get(f + "_px")) and r[f + "_px"] > 0 for f in achsen):
            p.append("%s: %s müssen Zahlen über 0 sein." % (wo, " und ".join(a + "_px" for a in achsen)))
        if not all(isinstance(r.get(f), str) and r[f] for f in achsen) or (len(achsen) == 2 and r["spalte"] == r["zeile"]):
            p.append("%s: %s nennen %s." % (wo, " und ".join(achsen), "zwei verschiedene Platzhalter" if len(achsen) == 2
                                              else "einen Platzhalter"))
        if not all(type(r.get(a + f)) is int for a in achsen for f in ("_ab", "_bis")):
            p.append("%s: %s müssen ganze Zahlen sein (erster und letzter Wert des Platzhalters, einschließlich; ohne "
                     "Obergrenze träfe ein Platzhalter jede Stelle des Fensters)."
                     % (wo, _aufzaehlung([a + f for a in achsen for f in ("_ab", "_bis")])))
        elif any(r[a + "_bis"] < r[a + "_ab"] for a in achsen):
            p.append("%s: %s dürfen nicht kleiner sein als %s." % (wo, " und ".join(a + "_bis" for a in achsen),
                                                                   " und ".join(a + "_ab" for a in achsen)))
        z = r.get("in_zelle")
        if not (isinstance(z, list) and len(z) == 2 and all(_zahl(v) and 0 <= v <= 1 for v in z)):
            p.append("%s: in_zelle braucht zwei Anteile von 0 bis 1." % wo)
        belegt[rn] = beleg(r, wo)
        if not belegt[rn]:
            p.append("%s hat weder Hinweistext noch Referenzbild; ohne Beleg der Stelle wird dort nicht geklickt." % wo)

    elemente = d.get("elemente")
    if not isinstance(elemente, dict):
        p.append("„elemente“ fehlt (Objekt).")
        elemente = {}
    for en, e in elemente.items():
        wo = "Element „%s“" % en
        if not ELEMENTNAME.fullmatch(en):
            p.append("%s: der Name darf nur a-z, 0-9 und _ enthalten." % wo)
        if not isinstance(e, dict):
            p.append("%s ist kein Objekt." % wo)
            continue
        if set(e) - ELEMENT_FELDER:
            p.append("%s: unbekannte Felder %s." % (wo, ", ".join(sorted(set(e) - ELEMENT_FELDER))))
        p.extend("%s: %s muss true oder false sein." % (wo, f) for f in _SCHALTER if f in e and type(e[f]) is not bool)
        p.extend("%s: %s muss ein Text sein." % (wo, f) for f in _TEXTE if f in e and not isinstance(e[f], str))
        if "live" in e and e["live"] not in LIVE:
            p.append("%s: live %r ist unbekannt (%s)." % (wo, e["live"], ", ".join(LIVE)))
        if "nicht_zurueck" in e and (not isinstance(e["nicht_zurueck"], str) or not e["nicht_zurueck"].strip()):
            p.append("%s: nicht_zurueck muss ein Satz sein (was nach dem Klick stehen bleibt)." % wo)
        g = e.get("gegenschritt")
        if "gegenschritt" in e and not (isinstance(g, dict) and isinstance(g.get("action"), str) and g["action"]
                                        and isinstance(g.get("params", {}), dict) and not set(g) - {"action", "params"}):
            p.append('%s: gegenschritt ist {"action": Katalog-id, "params": {…}}.' % wo)
        if e.get("nie_klicken") is True:
            continue
        hat_ort = any(f in e for f in ("x", "y", "bezug"))
        if "messen" in e:
            if e["messen"] not in MESSEN or art != MESSEN[e["messen"]] or hat_ort or "raster" in e or e.get("suchen"):
                p.append("%s: messen ist einer von %s (nur in einer Karte der passenden Art), statt x, y, bezug, raster "
                         "und suchen." % (wo, ", ".join(sorted(MESSEN))))
        elif e.get("suchen") is True:
            if art != "os_popup" or hat_ort or "raster" in e or e.get("art") == "ziehen":
                p.append("%s: suchen gibt es nur in einer Popup-Karte, statt x, y, bezug und raster, und nicht mit ziehen "
                         "(die Lage ergibt sich aus dem Treffer des Referenzbilds)." % wo)
        elif "raster" in e and (hat_ort or not isinstance(e["raster"], str) or e["raster"] not in raster):
            p.append("%s: raster muss ein Raster der Karte nennen und steht statt x, y, bezug." % wo)
        elif "raster" not in e and not hat_ort:
            p.append("%s hat weder eine Position (x, y, bezug) noch ein raster." % wo)
        elif "raster" not in e:
            punkt(e, wo)
        if e.get("art") not in ARTEN:
            p.append("%s: art fehlt oder ist unbekannt (%s)." % (wo, ", ".join(ARTEN)))
        elif e["art"] == "ziehen":
            punkt(e.get("nach"), wo + ", nach")
        elif e["art"] == "zeigen" and (art != "os_popup" or e.get("oeffnet_popup") is not True):
            p.append("%s: zeigen (Zeiger hinbewegen, kein Klick) gibt es nur in einer Popup-Karte an einer Zeile, die ein "
                     "Untermenü öffnet (oeffnet_popup: true)." % wo)
        # ein Rasterelement erbt den Beleg seines Rasters (ein Raster ohne Beleg steht schon oben als Problem)
        if "messen" not in e and not beleg(e, wo) and not (isinstance(e.get("raster"), str) and e["raster"] in belegt):
            p.append("%s hat weder Hinweistext noch Referenzbild; ohne Beleg der Stelle wird nicht geklickt." % wo)
        if art == "os_popup" and wo not in mit_muster:
            p.append("%s: in einem Popup braucht jedes Element ein bild mit Muster (dort ist kein Hinweistext lesbar)." % wo)
        p.extend("%s: %s" % (wo, t) for t in form_probleme(e))
        datei = e["pruefung"].get("datei") if isinstance(e.get("pruefung"), dict) else None
        if datei is not None:
            n = len(p)
            bild_da(datei, wo + ", pruefung")
            if len(p) == n and not _mit_muster(bilder / datei):
                p.append("%s, pruefung: Bild %s ist einfarbig und belegt nichts; eine Fläche mit Muster wählen." % (wo, datei))
    return p


def _mit_muster(pfad: Path) -> bool:
    """Hat das Bild ein Muster (mindestens eine Zeile mit zwei Farben)? Nicht lesbar: nein."""
    try:
        return suchzeile(png_lesen(pfad))[1] >= 2
    except KartenFehler:
        return False


def form_probleme(d: dict) -> list[str]:
    """Die Formfehler der Felder pruefung, vorher, nachher, folge und antwort in d (einem Element der Karte oder dem
    ziel eines Klick-Eintrags); leer = in Ordnung. Unbekannte Schlüssel sind Fehler. Ob Karten, Elemente und Katalog-Einträge
    existieren, prüft vorab."""
    p: list[str] = []
    pr = d.get("pruefung")
    if pr is not None:
        erlaubt = {"api": {"action", "params", "soll", "aendert"}, "hinweis": {"soll", "nicht"}, "pixel": {"rahmen", "datei", "schwelle", "zustand"},
                   "popup": set(), "fenster": {"titel_beginnt"}}
        art = pr.get("art") if isinstance(pr, dict) else None
        if art not in PRUEF_ARTEN:
            p.append("pruefung.art fehlt oder ist unbekannt (%s)." % ", ".join(PRUEF_ARTEN))
        else:
            if set(pr) - erlaubt[art] - {"art"}:
                p.append("pruefung (%s): unbekannte Felder %s." % (art, ", ".join(sorted(set(pr) - erlaubt[art] - {"art"}))))
            if art == "api" and (not isinstance(pr.get("action"), str) or not isinstance(pr.get("params", {}), dict)
                                 or ("soll" in pr) == (pr.get("aendert") is True) or type(pr.get("aendert", True)) is not bool):
                p.append("pruefung (api) braucht action (Leser), freiwillig params, und genau eines von soll oder aendert: true.")
            if art == "hinweis" and (not isinstance(pr.get("soll"), str) or not pr["soll"].strip()):
                p.append("pruefung (hinweis) braucht soll (Anfang des Hinweistexts danach).")
            if art == "hinweis" and "nicht" in pr and not (isinstance(pr["nicht"], str) and isinstance(pr.get("soll"), str)
                                                           and len(pr["nicht"]) > len(pr["soll"]) and _beginnt(pr["nicht"], pr["soll"])):
                p.append("pruefung (hinweis): nicht ist ein längerer Anfang als soll und beginnt mit ihm.")
            r = pr.get("rahmen")
            if art == "pixel" and not (isinstance(r, list) and len(r) == 4 and all(_zahl(v) for v in r) and min(r[2:]) > 0):
                p.append("pruefung (pixel) braucht rahmen [dx, dy, breite, hoehe] (Versatz zum Punkt des Elements).")
            if art == "pixel" and "datei" in pr and (not isinstance(pr["datei"], str) or not BILDNAME.fullmatch(pr["datei"])):
                p.append("pruefung (pixel): Bildname %r ist ungültig." % (pr["datei"],))
            if art == "pixel" and "schwelle" in pr and not (type(pr["schwelle"]) is int and 1 <= pr["schwelle"] <= 255):
                p.append("pruefung (pixel): schwelle ist eine ganze Zahl von 1 bis 255 (Abweichung je Kanal).")
            if art == "pixel" and "zustand" in pr and ("datei" in pr or not _zustand_form(pr["zustand"])):
                p.append("pruefung (pixel): zustand braucht genau aus (Element der letzten Stufe, das ausschaltet), farbton_an "
                         "und farbton_aus (0 bis unter 360, mehr als %d auseinander), ohne datei." % (2 * FARBTON_NAH))
            if art == "fenster" and (not isinstance(pr.get("titel_beginnt"), str) or not pr["titel_beginnt"]):
                p.append("pruefung (fenster) braucht titel_beginnt.")
    for feld in ("vorher", "nachher"):
        schritte = d.get(feld, [])
        ok = isinstance(schritte, list) and all(
            isinstance(s, dict) and isinstance(s.get("action"), str) and isinstance(s.get("params", {}), dict)
            and not set(s) - {"action", "params"} - ({"merke"} if feld == "vorher" else set())
            and ("merke" not in s or (isinstance(s["merke"], str) and ELEMENTNAME.fullmatch(s["merke"])))
            for s in schritte)
        if not ok:
            p.append("%s ist eine Liste von Schritten {\"action\", \"params\"%s}." % (feld, ', "merke"' if feld == "vorher" else ""))
    if "antwort" in d and (not isinstance(d["antwort"], str) or not d["antwort"].strip()):
        p.append("antwort muss ein Text sein (fester Satz für die Antwort des Schritts).")
    folge = d.get("folge", [])
    if not (isinstance(folge, list) and all(isinstance(s, dict) and set(s) == {"karte", "element"}
                                            and all(isinstance(s[n], str) and s[n] for n in s) for s in folge)):
        p.append('folge ist eine Liste von Stufen {"karte", "element"}.')
    return p


_CACHE: dict = {}       # (Pfad, mit Abweichungen im englischen FL) -> (mtime, Karte)


def load_map(name: str, fl_version: str | None = None, ordner: Path = KARTEN) -> Karte:
    """Die geprüfte Karte name, je Datei-Stand gemerkt. Meldet FL eine andere Version als die gemessene, wird trotzdem
    geladen; die Abweichung steht in warnung. Jeder Aufruf bekommt eigene Kopien von erkennung, elemente und raster:
    Was ein Aufrufer daran ändert, ändert die gemerkte Karte nicht. Im englischen FL gelten für die Karten aus dem Repo die
    dort gemessenen Bilder (sprache.karte), z. B. das Bild einer Popup-Zeile; „anker“ meint das Ankerbild der Karte."""
    pfad = karten_pfad(name, ordner)
    anders = sprache.karte(name) if ordner == KARTEN else {}
    merk = (pfad, bool(anders))
    try:
        mtime = pfad.stat().st_mtime
    except OSError:
        raise KartenFehler("Für „%s“ gibt es noch keine Karte (%s fehlt)." % (name, pfad.name)) from None
    alt = _CACHE.get(merk)
    if alt is None or alt[0] != mtime:
        try:
            d = json_lesen(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise KartenFehler("Karte „%s“ ist nicht lesbar: %s" % (name, e)) from None
        for e, felder in anders.items():
            (d["erkennung"]["anker"] if e == "anker" else d["elemente"][e]).update(felder)
        probleme = pruefe_karte(d, name, ordner)
        if probleme:
            raise KartenFehler("Karte „%s“ ist ungültig: %s" % (name, " ".join(probleme)))
        _CACHE[merk] = alt = (mtime, Karte(name, d["fenster"], d["fl_version"], {**d["erkennung"], "art": _art(d["erkennung"])},
                                           d["elemente"], d.get("raster", {}), ordner=pfad.parent))
    karte, warnung = alt[1], ""
    if fl_version is not None and fl_version != karte.fl_version:
        warnung = ("Karte „%s“ wurde mit FL-Version %s gemessen, FL meldet %s; Positionen können abweichen."
                   % (name, karte.fl_version, fl_version))
    return dataclasses.replace(karte, warnung=warnung, **{f: copy.deepcopy(getattr(karte, f))
                                                          for f in ("erkennung", "elemente", "raster")})


# --- kalibrierte Fassung (Überlagerung im Datenordner, Phase 7: Layout-Melder) ---
#
# Nach einem Theme-Wechsel passen die Ankerbilder (Pixel genau) nicht mehr. fl_mcp.kalibrieren schneidet dann neue Bilder
# gleicher Größe an derselben Stelle relativ zum Fenster und legt sie als Überlagerung ab: je Karte ein eigener Ordner
# pfade.daten()/kalibriert/<karte>/ mit der Kopfdatei kopf.json (Prüfsumme der Originalkarte, Zeit, gesperrte Elemente)
# und ALLEN Bildern der Karte unter ihren Originalnamen (neu geschnittene und unverändert kopierte). Der Ordner wird als
# Ganzes ersetzt (kalibrieren.ablegen): nie gemischt aus alt und neu. Die kalibrierte Fassung ist die Originalkarte mit
# diesem Bildordner: Lagen, Elemente, nie_klicken und alle Schutzfelder kommen immer aus dem Repo, jedes weitere Feld der
# Kopfdatei wird überlesen; die Überlagerung kann nur Bilder tauschen und Elemente sperren, nie etwas freigeben. Was sich
# ohne Klick nie neu belegen lässt (Prüfbild nach dem Klick, Zellbild eines Rasters), ist darum immer gesperrt
# (immer_gesperrt), auch wenn die Kopfdatei es nicht nennt. Passt die Prüfsumme nicht mehr (die Karte im Repo wurde
# geändert), gilt die Überlagerung nicht, bis neu kalibriert ist. Gesucht wird immer erst mit der Originalkarte, dann mit
# der kalibrierten (_anker_rect): So geht der Weg zurück zum Standard-Theme ohne neues Kalibrieren, und der Treffer
# bestimmt, welche Bilder gelten.

KOPF = "kopf.json"
_KAL_CACHE: dict = {}   # Ordner der Überlagerung -> (Stand von Kopf und Karte, Karte oder None)


def kalibriert_ordner() -> Path:
    """Der Ordner der Überlagerungen im Datenordner (nie im Repo)."""
    from fl_mcp import pfade
    return pfade.daten() / "kalibriert"


def ueberlagerung(name: str) -> Path:
    """Der Ordner der Überlagerung einer Karte (der Name ist geprüft: kein Pfad nach außen)."""
    karten_pfad(name)
    return kalibriert_ordner() / name


def karten_wurzel(k: Karte) -> Path:
    """Der Kartenordner, aus dem k geladen ist (bei „plugins/…“ der Ordner über dem Bildordner)."""
    return k.ordner.parent if "/" in k.name else k.ordner


def pruefsumme(name: str, ordner: Path = KARTEN) -> str:
    """SHA-256 der Kartendatei (Bytes): Daran erkennt die Überlagerung, ob sie zur Karte im Repo gehört."""
    import hashlib
    return hashlib.sha256(karten_pfad(name, ordner).read_bytes()).hexdigest()


def immer_gesperrt(k: Karte) -> frozenset:
    """Elemente, die in einer kalibrierten Fassung immer gesperrt sind: Ihr Prüfbild nach dem Klick (pruefung.datei)
    oder ihr Zellbild in einem Raster lässt sich ohne Klick nicht neu aufnehmen."""
    return frozenset(n for n, e in k.elemente.items()
                     if (isinstance(e.get("pruefung"), dict) and "datei" in e["pruefung"]) or ("bild" in e and "raster" in e))


def fassung(k: Karte, ordner: Path) -> Karte | None:
    """Die kalibrierte Fassung der Originalkarte k mit dem Bildordner ordner, oder None: Kopfdatei fehlt oder ist
    ungültig, nennt eine andere Karte oder eine andere Prüfsumme, oder ein Bild fehlt bzw. ist einfarbig (pruefe_karte
    über diesen Ordner). Aus der Kopfdatei zählt nur die Sperrliste, und sie kommt zu immer_gesperrt dazu."""
    try:
        meta = json_lesen((ordner / KOPF).read_text(encoding="utf-8"))
        wurzel = karten_wurzel(k)
        d = json_lesen(karten_pfad(k.name, wurzel).read_text(encoding="utf-8"))
        gesperrt = meta.get("gesperrt", []) if isinstance(meta, dict) else None
        if not (isinstance(meta, dict) and meta.get("karte") == k.name and meta.get("original") == pruefsumme(k.name, wurzel)
                and isinstance(gesperrt, list) and all(isinstance(g, str) for g in gesperrt)):
            return None
        if pruefe_karte(d, k.name.rsplit("/", 1)[-1], ordner):     # die Bilder dieser Karte liegen direkt in ordner
            return None
    except (OSError, ValueError, KartenFehler):
        return None
    return dataclasses.replace(k, ordner=ordner, variante="kalibriert", erkennung=_ohne_ersatz(k.erkennung),
                               gesperrt=frozenset(gesperrt) | immer_gesperrt(k))


def _ohne_ersatz(erkennung: dict) -> dict:
    """Die Erkennung der kalibrierten Fassung: ohne Ersatz-Anker. Kalibrieren schneidet nur den Hauptanker neu; der feste
    Versatz eines Ersatz-Ankers stammt aus der alten Anordnung. Live T18 (21.11.2026, Mixer in 26.1.7): Der Fensterkopf
    „Mixer -“ sah gleich aus, traf also, zeigte aber auf eine andere Ecke, und die Probe beim Ablegen fand zwei Ecken."""
    return {n: v for n, v in erkennung.items() if n != "anker_ersatz"}


def kalibriert(k: Karte) -> Karte | None:
    """Die kalibrierte Fassung der Originalkarte k aus ihrem Ordner der Überlagerung (fassung), je Stand gemerkt; None,
    wenn es keine gültige gibt. Nie ein Fehler: im Zweifel gibt es keine."""
    if k.variante != "original":
        return None
    try:
        ordner = ueberlagerung(k.name)
        stand = ((ordner / KOPF).stat().st_mtime_ns, karten_pfad(k.name, karten_wurzel(k)).stat().st_mtime_ns,
                 ordner.stat().st_ino)
    except (OSError, KartenFehler):
        return None
    alt = _KAL_CACHE.get(ordner)
    if alt is None or alt[0] != stand:
        f = fassung(k, ordner)
        _KAL_CACHE[ordner] = alt = (stand, None if f is None else (f.gesperrt, f.ordner))
    if alt[1] is None:
        return None
    gesperrt, ordner = alt[1]
    return dataclasses.replace(k, ordner=ordner, variante="kalibriert", erkennung=_ohne_ersatz(k.erkennung),
                               gesperrt=gesperrt)


def varianten(k: Karte) -> list[Karte]:
    """Die Fassungen von k in der Reihenfolge der Suche: erst die Originalkarte, dann die kalibrierte (wenn es eine gibt)."""
    v = kalibriert(k)
    return [k] if v is None else [k, v]


@lru_cache(maxsize=256)
def _png(pfad: Path, mtime: float) -> fenster.Ausschnitt:
    import Quartz
    daten = pfad.read_bytes()
    quelle = Quartz.CGImageSourceCreateWithData(Quartz.CFDataCreate(None, daten, len(daten)), None)
    bild = Quartz.CGImageSourceCreateImageAtIndex(quelle, 0, None) if quelle is not None else None
    if bild is None:
        raise KartenFehler("Referenzbild %s ist kein lesbares PNG." % pfad.name)
    b, h = Quartz.CGImageGetWidth(bild), Quartz.CGImageGetHeight(bild)
    rgba, zeile = fenster._rgba(bild, b, h)
    return fenster.Ausschnitt(b, h, b"".join(rgba[j * zeile:j * zeile + 4 * b] for j in range(h)))


def png_lesen(pfad: Path) -> fenster.Ausschnitt:
    """Ein PNG als Pixel (wie fenster._referenz, aber aus einem beliebigen Ordner und je Datei-Stand gemerkt)."""
    try:
        return _png(pfad, pfad.stat().st_mtime)
    except OSError as e:
        raise KartenFehler("Referenzbild %s ist nicht lesbar: %s" % (pfad.name, e)) from None


def referenz(karte: Karte, datei: str) -> fenster.Ausschnitt:
    """Ein Referenzbild der Karte (liegt neben ihr) als Pixel; datei ist ein reiner Dateiname (BILDNAME)."""
    if not isinstance(datei, str) or not BILDNAME.fullmatch(datei):
        raise KartenFehler("Bildname %r ist ungültig (nur a-z, 0-9, _ und Punkte, Endung .png, kein Pfad)." % (datei,))
    return png_lesen(karte.ordner / datei)


# --- Geometrie ---

def to_screen(element: dict, rect: tuple[float, float, float, float]) -> tuple[float, float]:
    """Der Bildschirmpunkt von element ({"x", "y", "bezug"}) im Fenster rect = (x, y, breite, hoehe). anteil: x und y
    sind Anteile der Fensterfläche; sonst Punkte ab der genannten Ecke nach innen. Außerhalb von rect: KartenFehler."""
    x, y, b, h = rect
    ex, ey, bezug = element["x"], element["y"], element.get("bezug")
    if bezug not in BEZUEGE:
        raise KartenFehler("Bezug %r ist unbekannt (%s)." % (bezug, ", ".join(BEZUEGE)))
    if bezug == "anteil":
        px, py = x + ex * b, y + ey * h
    else:
        px = x + ex if bezug.endswith("links") else x + b - ex
        py = y + ey if bezug.startswith("oben") else y + h - ey
    if not (x <= px < x + b and y <= py < y + h):
        raise KartenFehler("Punkt (%g, %g, %s) liegt außerhalb des Fensters (%g × %g Punkte)." % (ex, ey, bezug, b, h))
    return px, py


def bild_flaeche(punkt: dict, bild: dict, rect: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Die Bildschirmfläche (x, y, breite, hoehe) des Referenzbilds bild im Fenster rect: linke obere Ecke =
    Bildschirmpunkt von punkt + (dx, dy) aus bild["rahmen"] = [dx, dy, breite, hoehe]. punkt ist das Element, der Punkt
    einer Rasterzelle (raster_punkt) oder, für das Bild eines Rasters, sein ursprung. Liegt die Fläche nicht ganz in
    rect: KartenFehler."""
    px, py = to_screen(punkt, rect)
    dx, dy, b, h = bild["rahmen"]
    x, y = px + dx, py + dy
    if not (rect[0] <= x and rect[1] <= y and x + b <= rect[0] + rect[2] and y + h <= rect[1] + rect[3]):
        raise KartenFehler("Die Referenzfläche (Versatz %g, %g, %g × %g) liegt nicht ganz im Fenster (%g × %g Punkte)."
                           % (dx, dy, b, h, rect[2], rect[3]))
    return x, y, b, h


def _aufzaehlung(teile: list[str]) -> str:
    """„a, b, c und d“."""
    return teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]


def raster_punkt(raster: dict, platzhalter: dict) -> dict:
    """Der Punkt einer Rasterzelle als {"x", "y", "bezug"}: Ursprung + (Platzhalter - erster Wert + Anteil in der
    Zelle) * Zellgröße. Fehlt ein Platzhalter, ist er keine ganze Zahl oder liegt er außerhalb des Rasters (erster bis
    letzter Wert, spalte_ab bis spalte_bis bzw. zeile_ab bis zeile_bis, einschließlich): KartenFehler."""
    punkt = {"bezug": raster["ursprung"]["bezug"], "x": raster["ursprung"]["x"]}       # einspaltig: x ist der Ursprung
    for achse, wer, anteil in (("x", "spalte", raster["in_zelle"][0]), ("y", "zeile", raster["in_zelle"][1])):
        if wer not in raster:
            continue
        name, ab, bis = raster[wer], raster[wer + "_ab"], raster[wer + "_bis"]
        wert = platzhalter.get(name)
        if type(wert) is not int or not ab <= wert <= bis:
            raise KartenFehler("„%s“ fehlt oder ist keine ganze Zahl von %d bis %d (angegeben: %s)."
                               % (name, ab, bis, repr(wert)[:fenster.TITEL_MAX]))
        punkt[achse] = raster["ursprung"][achse] + (wert - ab + anteil) * raster[wer + "_px"]
    return punkt


# --- Lage eines Fensters ---

def window_rect(caption_prefix: str) -> tuple[float, float, float, float]:
    """Der Rahmen des einen sichtbaren FL-Fensters, dessen Titel mit caption_prefix beginnt (nur Window Server)."""
    return tuple(_titel_fenster(caption_prefix)["rahmen"])


def _titel_fenster(caption_prefix: str) -> dict:
    """Das eine sichtbare FL-Fenster (roh, Window Server), dessen Titel mit caption_prefix (deutsch) beginnt."""
    caption_prefix = sprache.titel(caption_prefix)
    treffer = [w for w in fenster._fl_sichtbar_roh() if caption_prefix and w["titel"].startswith(caption_prefix)]
    if len(treffer) != 1:
        raise FensterNichtGefunden("Es ist %s sichtbares FL-Fenster offen, dessen Titel mit „%s“ beginnt%s; so klicke ich nicht."
                                   % ("kein" if not treffer else "mehr als ein", caption_prefix,
                                      " (%d: %s)" % (len(treffer), ", ".join(fenster.titel_daten(w["titel"]) for w in treffer))
                                      if treffer else ""))
    return treffer[0]


def suchzeile(anker: fenster.Ausschnitt) -> tuple[int, int]:
    """Die Zeile des Ankers mit den meisten verschiedenen Pixeln: (Zeile, Zahl der verschiedenen Pixel). Über sie
    sucht finde_anker; ist selbst sie einfarbig (1), hat das Bild kein Muster, an dem sich eine Stelle erkennen ließe."""
    z = 4 * anker.breite
    return max(((j, len({anker.rgba[j * z + i:j * z + i + 4] for i in range(0, z, 4)})) for j in range(anker.hoehe)),
               key=lambda t: t[1], default=(0, 0))


# So viele andere Pixel darf die Fläche eines Ankerbilds haben (_anker_ort). Eigenes, enges Budget statt
# fenster.PIXEL_BUDGET (Messung G1a, 14.11.): Im Ruhezustand weichen zwei Aufnahmen desselben Ankers in 0 Pixeln ab, der
# kleinste Unterschied zweier echter Zustände (fokussiert gegen unfokussiert) war 108. 8 lässt einen Schimmer am Rand zu.
ANKER_BUDGET = 8
# So weit darf in einem versetzten Bild (fenster._aufnahmen_versetzt) ein Kanalwert der Suchzeile abweichen: Das Mittel aus
# 2 x 2 Pixeln rundet anders als der Window Server. Gemessen 16.12.2026 am Mixer: höchstens 2.
VERSATZ_TOLERANZ = 3


@lru_cache(maxsize=256)
def _suchmuster(anker: fenster.Ausschnitt) -> tuple[int, int, bytes, bytes] | None:
    """Womit finde_anker in einem versetzten Bild sucht: (Zeile, Kanal, Muster, Tabelle) oder None ohne brauchbares Muster.
    Die Werte einer Zeile und eines Kanals zerfallen in Stufen, zwischen denen mehr als 2 * VERSATZ_TOLERANZ liegt. Die
    Tabelle macht aus jedem Wert die Nummer seiner Stufe (255: keine): Jede Zeile, die nirgends um mehr als
    VERSATZ_TOLERANZ abweicht, ergibt dasselbe Muster. Genommen wird die Zeile mit den meisten Wechseln."""
    bestes = None
    for j in range(anker.hoehe):
        for kanal in range(3):
            werte = anker.rgba[4 * j * anker.breite + kanal:4 * (j + 1) * anker.breite:4]
            stufen: list = []
            for v in sorted(set(werte)):
                if stufen and v - stufen[-1][1] <= 2 * VERSATZ_TOLERANZ:
                    stufen[-1][1] = v
                else:
                    stufen.append([v, v])
            tabelle = bytearray(b"\xff" * 256)
            for n, (von, bis) in enumerate(stufen):
                for v in range(max(0, von - VERSATZ_TOLERANZ), min(255, bis + VERSATZ_TOLERANZ) + 1):
                    tabelle[v] = n
            muster = werte.translate(bytes(tabelle))
            wechsel = sum(a != b for a, b in zip(muster, muster[1:]))
            if wechsel and (bestes is None or wechsel > bestes[0]):
                bestes = (wechsel, j, kanal, muster, bytes(tabelle))
    return None if bestes is None else bestes[1:]


def _finde_versetzt(bild: fenster.Bild, anker: fenster.Ausschnitt, budget: int) -> list[tuple[float, float]]:
    """finde_anker in einem versetzten oder selbst gerechneten Bild (fenster.Bild.gerechnet): Kandidaten über _suchmuster
    statt Byte für Byte, bestätigt wie dort."""
    gesucht, treffer = _suchmuster(anker), []
    if gesucht is None:
        return []
    j, kanal, muster, tabelle = gesucht
    vx, vy = bild.versatz if bild.versatz != (0.0, 0.0) else (0, 0)       # ohne Versatz ganze Pixel wie finde_anker
    for y in range(bild.hoehe - anker.hoehe + 1):
        ab = (y + j) * bild.zeile
        zeile = bild.rgba[ab + kanal:ab + 4 * bild.breite:4].translate(tabelle)
        i = zeile.find(muster)
        while i >= 0:
            if fenster.pixel_gleich(fenster.ausschnitt(bild, (i + vx, y + vy, anker.breite, anker.hoehe)), anker, budget):
                treffer.append((i + vx, y + vy))
            i = zeile.find(muster, i + 1)
    return treffer


def finde_anker(bild: fenster.Bild, anker: fenster.Ausschnitt, budget: int = fenster.PIXEL_BUDGET) -> list[tuple[int, int]]:
    """Alle Stellen (x, y) in Punkten des Fensters, an denen das Ankerbild im Fensterbild steht (in einem versetzten Bild
    halbe, siehe _finde_versetzt). Kandidaten liefert die Zeile des
    Ankers mit den meisten verschiedenen Pixeln (suchzeile; Byte für Byte, nur auf Pixelgrenzen), bestätigt wird mit
    fenster.pixel_gleich (höchstens budget andere Pixel). Nicht fest die erste Zeile: Ist sie einfarbig (Rahmenlinie), passte sie an jeder Stelle einer
    gleichfarbigen Fläche, und die Suche dauerte auf 1440 × 900 über 20 s (Code-Prüfung Task 13, W3)."""
    if not anker.breite or not anker.hoehe:
        return []
    if bild.versatz != (0.0, 0.0) or bild.gerechnet:
        return _finde_versetzt(bild, anker, budget)
    j, z, treffer = suchzeile(anker)[0], 4 * anker.breite, []
    muster = anker.rgba[j * z:(j + 1) * z]
    for y in range(bild.hoehe - anker.hoehe + 1):
        zeile = bild.rgba[(y + j) * bild.zeile:(y + j) * bild.zeile + 4 * bild.breite]
        i = zeile.find(muster)
        while i >= 0:
            if i % 4 == 0 and fenster.pixel_gleich(fenster.ausschnitt(bild, (i // 4, y, anker.breite, anker.hoehe)), anker,
                                                   budget):
                treffer.append((i // 4, y))
            i = zeile.find(muster, i + 1)
    return treffer


def _anker_ort(karte: Karte, welcher: str, bild: fenster.Bild) -> tuple[float, float]:
    """Die Fensterecke, die der Anker welcher belegt (Pixel im Bild): genau ein Treffer, fokussiert oder unfokussiert,
    mit dem engen Budget ANKER_BUDGET. Sonst FensterNichtGefunden; die Zahl der Treffer steht daran (treffer).
    Ersatz-Anker (erkennung.anker_ersatz, nur für anker; Baurunde 9, B3): weitere Ankerbilder derselben Ecke, etwa auf
    einem Teil, der Zoom und Layout übersteht. Jeder Anker, der trifft, muss genau einmal treffen (sonst mehrdeutig),
    und alle treffenden müssen auf dieselbe Ecke zeigen (sonst widersprechen sie sich). Ob nur Ersatz-Anker trafen,
    sagt _anker_ort_mit: Dann bestimmen sie allein keinen Ursprung (_innen)."""
    return _anker_ort_mit(karte, welcher, bild)[0]


def _anker_ort_mit(karte: Karte, welcher: str, bild: fenster.Bild) -> tuple[tuple[float, float], bool]:
    """Wie _anker_ort; dazu, ob die Ecke NUR von Ersatz-Ankern kommt (der Anker selbst traf nicht)."""
    alle = [(welcher, karte.erkennung[welcher])] + (
        [("anker_ersatz", e) for e in karte.erkennung.get("anker_ersatz", [])] if welcher == "anker" else [])
    ecken: set = set()
    haupt = False
    for name, a in alle:
        bilder = [referenz(karte, a[n]) for n in ("bild", "bild_unfokussiert") if n in a]
        if any(suchzeile(b)[1] < 2 for b in bilder):
            raise KartenFehler("Karte „%s“: das Ankerbild für %s ist einfarbig und belegt keine Stelle; eine Fläche mit "
                               "Muster wählen." % (karte.name, name))
        treffer = {t for b in bilder for t in finde_anker(bild, b, ANKER_BUDGET)}
        if len(treffer) > 1 or (len(alle) == 1 and not treffer):
            fehler = FensterNichtGefunden("Fenster „%s“ an der erwarteten Stelle nicht erkannt (%d Treffer für %s); Karte "
                                          "„%s“ neu messen." % (karte.fenster, len(treffer), name, karte.name))
            fehler.treffer = len(treffer)   # 0: das Bild kann noch kommen (_anker_rect wartet); mehr: sofort ein Fehler
            raise fehler
        ecken |= {(x + a["versatz"][0], y + a["versatz"][1]) for x, y in treffer}
        haupt = haupt or (name == welcher and bool(treffer))
    if len(ecken) != 1:
        fehler = FensterNichtGefunden(
            "Fenster „%s“ an der erwarteten Stelle nicht erkannt (%s); Karte „%s“ neu messen."
            % (karte.fenster, "0 Treffer für %s und seine Ersatz-Anker" % welcher if not ecken else
               "die Anker zeigen auf %d verschiedene Ecken" % len(ecken), karte.name))
        fehler.treffer = len(ecken)
        raise fehler
    (x, y), = ecken
    return (x, y), not haupt


# Live 21.11. (Prüf-Sitzung, T18): Beim breit geöffneten Mixer traf der Hauptanker knapp nicht, der Ersatz-Anker im
# Fensterkopf („Mixer -“) mit festem Versatz (-495) aber schon, und ergab einen Ursprung 472 Punkte zu weit rechts. Nur der
# Hinweistext des Elements verhinderte den Klick. Regel seitdem: Ein Ersatz-Anker allein bestimmt keinen Ursprung. Er
# zählt nur, wenn ein zweites, unabhängiges Merkmal denselben Ursprung belegt, und zwar nur eins, dessen Lage am Ursprung
# hängt: der Hauptanker (er traf dann selbst), ein Referenzbild eines Elements oder Rasters am errechneten Ort
# (_ersatz_belegt), oder der Hinweistext des Zielelements (den prüft nur die Klick-Route selbst, an ihrem Element).
# Der Ende-Anker belegt ihn NICHT: Er sitzt unten rechts und hängt nicht an der linken oberen Ecke (Nachprüfung 21.11.:
# beim breiten Mixer stimmt das Ende, der Ursprung liegt 472 Punkte daneben, das Rechteck ist nur schmaler und reicht
# oft noch für alle Elemente). Fehlt ein Beleg, gibt es keinen Ort und keinen Klick.
URSACHE = "Mögliche Ursache: Theme oder Layout geändert. Kurz kalibrieren?"
ERSATZ_OHNE_BELEG = ("Fenster „%s“ an der erwarteten Stelle nicht erkannt: Nur ein Ersatz-Anker trifft, und kein zweites "
                     "Merkmal (Hauptanker, Referenzbild oder Hinweistext eines Elements) belegt denselben "
                     "Ursprung; so bestimme ich keinen Ort. Nichts geklickt. " + URSACHE)


def _ersatz_belegt(karte: Karte, projekt: fenster.Fenster, bild: fenster.Bild, rect: tuple) -> bool:
    """Belegt ein zweites Merkmal den Ursprung, den nur Ersatz-Anker lieferten (nur das Bild, keine Maus)? Nur ein
    Referenzbild der Karte (eines Elements mit fester Lage oder eines Rasters), das genau an seinem errechneten Ort steht,
    und nur mit bezug „oben_links“: Nur dann hängt seine Lage allein am Ursprung. Andere Bezüge hängen bei einer Karte mit
    anker_ende am Ende-Anker, und der zählt nicht (Kommentar über URSACHE; Prüfung des Zweigs, 21.11.)."""
    flaechen = [(e, e["bild"]) for e in karte.elemente.values() if not e.get("nie_klicken") and "bild" in e
                and e.get("bezug") == "oben_links" and "raster" not in e and not e.get("suchen") and "messen" not in e]
    flaechen += [(r["ursprung"], r["bild"]) for r in karte.raster.values()
                 if "bild" in r and r["ursprung"].get("bezug") == "oben_links"]
    for punkt, b in flaechen:
        try:
            x, y, w, h = bild_flaeche(punkt, b, rect)
            soll = referenz(karte, b["datei"])
        except KartenFehler:
            continue
        ist = fenster.ausschnitt(bild, (x - projekt.rahmen[0], y - projekt.rahmen[1], w, h))
        if not _ohne_muster(soll) and fenster.pixel_gleich(ist, soll):
            return True
    return False


def _innen(karte: Karte, projekt: fenster.Fenster, bild: fenster.Bild) -> tuple[tuple, bool]:
    """innen_rect und dazu, ob der Ursprung noch offen ist: Nur Ersatz-Anker trafen, und kein zweites Merkmal im Bild
    belegt ihn (_ersatz_belegt). Offen heißt: Ort nur, wenn die Klick-Route ihn am Hinweistext ihres Elements belegt."""
    if karte.erkennung["art"] not in IM_PROJEKTFENSTER:
        raise KartenFehler("Karte „%s“ beschreibt kein Unterfenster im Projektfenster (erkennung.art: %s)."
                           % (karte.name, karte.erkennung["art"]))
    px, py, pb, ph = projekt.rahmen
    if (bild.breite, bild.hoehe) != (round(pb), round(ph)):
        raise FensterNichtGefunden("Das Bild des Projektfensters hat eine andere Größe (%d × %d) als sein Rahmen (%g × %g); "
                                   "daraus lese ich keine Lage." % (bild.breite, bild.hoehe, pb, ph))
    (x0, y0), nur_ersatz = _anker_ort_mit(karte, "anker", bild)
    x1, y1 = _anker_ort(karte, "anker_ende", bild) if "anker_ende" in karte.erkennung else (pb, ph)
    if not (0 <= x0 < x1 <= pb and 0 <= y0 < y1 <= ph):
        raise FensterNichtGefunden("Fenster „%s“: das Rechteck aus den Ankern (%g, %g bis %g, %g) liegt nicht ganz im "
                                   "Projektfenster (%g × %g) oder ist leer; Karte „%s“ neu messen."
                                   % (karte.fenster, x0, y0, x1, y1, pb, ph, karte.name))
    rect = (float(px + x0), float(py + y0), float(x1 - x0), float(y1 - y0))
    return rect, nur_ersatz and not _ersatz_belegt(karte, projekt, bild, rect)


def _teil(a: fenster.Ausschnitt, rahmen: tuple) -> fenster.Ausschnitt:
    """Die Fläche rahmen (x, y, breite, höhe in Pixeln) eines Referenzbilds."""
    return fenster.ausschnitt(fenster.Bild(b"", (0, 0), a.breite, a.hoehe, a.rgba, 4 * a.breite), rahmen)


def _slot_eingemessen(slot) -> None:
    """Ein Slot hinter den eingemessenen (ab MIXER_SLOT["anzahl"]): KartenFehler SLOT_NICHT_EINGEMESSEN."""
    n = MIXER_SLOT["anzahl"]
    if type(slot) is int and slot >= n:
        raise KartenFehler(SLOT_NICHT_EINGEMESSEN % (slot + 1, slot, n, n - 1))


def mixer_slot_punkt(k: Karte, f: fenster.Fenster, bild: fenster.Bild, rect: tuple, slot) -> dict:
    """Punkt des Slot-Pfeils (slot 0 bis 9) der aktiven Mixer-Spur im Rechteck rect, gemessen am Kopf der rechten Leiste
    (Teil „Mixer -“ des einzigen Ersatz-Ankers der Karte, MIXER_SLOT) im Bild des Projektfensters (1 Pixel = 1 Punkt, wie _innen). Der
    Kopf muss genau einmal treffen, der Punkt im Rechteck liegen; sonst ClickVerifyError (nichts geklickt)."""
    _slot_eingemessen(slot)
    if type(slot) is not int or not 0 <= slot < MIXER_SLOT["anzahl"]:
        raise KartenFehler("Der Slot-Pfeil braucht slot als ganze Zahl von 0 bis %d, nicht %s."
                           % (MIXER_SLOT["anzahl"] - 1, repr(slot)[:fenster.TITEL_MAX]))
    kopf = k.erkennung.get("anker_ersatz") or []
    if len(kopf) != 1:
        raise KartenFehler("Karte „%s“: Die Slot-Messung braucht genau einen Ersatz-Anker (den Kopf der Slot-Leiste), "
                           "nicht %d." % (k.name, len(kopf)))
    bilder = [_teil(referenz(k, kopf[0][n]), MIXER_SLOT["kopf_teil"]) for n in ("bild", "bild_unfokussiert") if n in kopf[0]]
    treffer = {t for b in bilder for t in finde_anker(bild, b, ANKER_BUDGET)}
    if len(treffer) != 1:
        raise ClickVerifyError("Den Kopf der Slot-Leiste im Mixer finde ich nicht genau einmal (%d Treffer); so messe ich "
                               "keinen Slot. Nichts geklickt. %s" % (len(treffer), URSACHE))
    (hx, hy), = treffer
    x = f.rahmen[0] + hx + MIXER_SLOT["dx"] - rect[0]
    y = f.rahmen[1] + hy + MIXER_SLOT["dy"] + (slot + 0.5) * MIXER_SLOT["zeile_px"] - rect[1]
    if not (0 <= x < rect[2] and 0 <= y < rect[3]):
        raise ClickVerifyError("Slot %d läge außerhalb des Mixers (%g, %g im Fenster %g × %g); nichts geklickt. %s"
                               % (slot, x, y, rect[2], rect[3], URSACHE))
    return {"x": x, "y": y, "bezug": "oben_links"}


def _slot_punkt(k: Karte, f: fenster.Fenster, bild: fenster.Bild, rect: tuple, slot) -> dict:
    """mixer_slot_punkt, bis ANKER_FRIST mit frischen Bildern: Nach einem Fensterwechsel blendet FL den Kopf erst nach
    0,6 bis 0,8 s fertig ein (live 15.12.), der Haupt-Anker passt da schon. Nur 0 Treffer wartet. Die Leiste hängt am
    rechten Rand des Mixers und kann darum anders auf dem Punktraster liegen als der Haupt-Anker (fenster._phasen)."""
    ende = time.monotonic() + ANKER_FRIST
    while True:
        for b in fenster._phasen(f, bild):
            try:
                return mixer_slot_punkt(k, f, b, rect, slot)
            except ClickVerifyError as fehler:
                if "(0 Treffer" not in str(fehler):
                    raise
                keiner = fehler
        if time.monotonic() >= ende:
            raise keiner
        fenster._warten(ANKER_TAKT)
        bild = fenster._bild_wie(f, bild.versatz)


def _ersatz_fehler(karte: Karte) -> FensterNichtGefunden:
    fehler = FensterNichtGefunden(ERSATZ_OHNE_BELEG % karte.fenster)
    fehler.treffer = 0      # wie 0 Treffer: Nach dem Fokuswechsel kann der Hauptanker noch kommen (_anker_rect wartet)
    fehler.nur_ersatz = True
    return fehler


def innen_rect(karte: Karte, projekt: fenster.Fenster, bild: fenster.Bild) -> tuple[float, float, float, float]:
    """Das Rechteck eines Unterfensters (Karte der Art innen) oder eines befestigten Plugin-Editors (os_plugin) auf dem
    Bildschirm, aus dem frischen Bild des Projektfensters (1 Pixel = 1 Punkt): Ursprung = Treffer des Ankers + versatz. Mit anker_ende (Treffer + versatz =
    rechte untere Ecke) ergibt sich die Größe, ohne ihn reicht das Rechteck bis zum Rand des Projektfensters. Das
    Rechteck liegt immer ganz im Projektfenster, sonst FensterNichtGefunden (ein versatz könnte es sonst
    hinausschieben, und ein Punkt der Karte landete außerhalb des Zielfensters). Trafen nur Ersatz-Anker und belegt
    kein zweites Merkmal im Bild denselben Ursprung: FensterNichtGefunden (ERSATZ_OHNE_BELEG, Live 21.11.)."""
    rect, offen = _innen(karte, projekt, bild)
    if offen:
        raise _ersatz_fehler(karte)
    return rect


# --- Teil 2 (Task 14): der bewachte Klick ---

# Nach einem Fokuswechsel blendet FL um (Messung G1a, 14.11.): 0 Treffer für das Ankerbild bis 0,32 s, 1 Treffer ab
# 0,5 s, in allen vier Unterfenstern gleich. So lange nimmt _anker_rect das Projektfenster neu auf und sucht erneut.
ANKER_FRIST = 1.0           # s
BILD_FRIST = 1.0            # s: so lange wird ein Referenzbild, das nach dem Fokuswechsel noch nicht passt, neu verglichen
HOVER_NACHLAUF = 0.15       # s nach dem Bewegt-Ereignis, das FLs Hover nachführt, bis zum neuen Bild
ANKER_TAKT = 0.05           # s zwischen zwei Aufnahmen des Projektfensters
# s: so lange wird eine gesuchte Menüzeile mit 0 Treffern neu aufgenommen. Gemessen am Menü des Sidechain-Felds eines
# Effekt-Editors (Phase 6, 17.11., popups/limiter_sidechain, Bildfolge im Takt 0,12 s): Die Zeile „(nichts)“ blendet ihre Hervorhebung ein, ab
# rund 0,85 s steht das Bild still. Die Frist hat Luft darüber.
POPUP_FRIST = 1.5
# s: so lange wird nach einer Zeigerbewegung auf den Hinweistext gewartet. Messung K1 (14.11.): Mit Bewegt-Ereignis stand
# der neue Text in 10 von 10 benannten Elementen nach 0,017 bis 0,074 s da; die Frist ist das Doppelte der größten Zeit.
HINWEIS_FRIST = 0.15
HINWEIS_TAKT = 0.05         # s zwischen zwei Lesungen des Hinweistexts (mit der Frist: drei Lesungen)
NEBEN = 40.0                # Punkte: Abstand des Nachbarpunkts gegen einen stehen gebliebenen Hinweistext
# So lange (ERSCHEINT_VERSUCHE mal fenster.NACH_KLICK) wartet ein Klick, der ein Popup, ein Fenster oder einen Dialog
# öffnen soll, auf das neue Fenster; ebenso lange wartet die Prüfung nach dem Klick und das Aufräumen auf FL.
ERSCHEINT_VERSUCHE = 10
ESCAPE_VERSUCHE = 2         # höchstens so oft geht ein Escape an ein eigenes Popup, das nach einem Abbruch offen steht
ERWARTET = ("popup", "fenster", "dialog", "nichts")
_LISTE = {"popup": "popups", "fenster": "freigegeben", "dialog": "gesperrt"}
ClickAborted = fenster.KlickAbgebrochen            # Name aus dem Bauplan; dieselbe Klasse


class ClickVerifyError(fenster.KlickAbgebrochen):
    """Hinweistext, Referenzbild, Fokus oder Anker passt nicht: nichts geklickt."""


class WisprVerdeckt(fenster.KlickAbgebrochen):
    """Wispr Flows Fenster liegt über der Stelle (es fängt Klicks ab, live 31.10.): nichts geklickt."""

    def __init__(self, f: fenster.Fenster, px: float, py: float):
        super().__init__("Wispr Flow verdeckt FL, bitte kurz pausieren (an der Stelle %g, %g über FLs Fenster %s). Nichts "
                         "geklickt." % (px, py, f.name() if f.titel else "ohne Titel"))


class NachDemKlick(AussenBeschaeftigt):
    """Geklickt ist schon, aber was danach in FL offen ist oder ob der Klick gewirkt hat, ließ sich nicht lesen (ein
    Dialog, Menü oder Popup steht offen, oder FLs Fenster waren nicht lesbar). Nach dem Druck: Der Ausführer bucht nur
    unsicher, liest FL nicht mehr und zeigt diesen Text; nie „abgelehnt“, nie „nichts geklickt“.
    nicht_zurueckgestellt: Aktions-ids der Nachher-Schritte, die darum nicht liefen (z. B. der gemerkte Fang-Wert)."""

    def __init__(self, text: str, nicht_zurueckgestellt: list = ()):
        self.nicht_zurueckgestellt = list(nicht_zurueckgestellt)
        super().__init__(text + (" Nicht zurückgestellt: %s." % ", ".join(self.nicht_zurueckgestellt)
                                 if self.nicht_zurueckgestellt else ""))


class PopupBleibtOffen(NachDemKlick):
    """Nach einem eigenen Klick steht in FL ein Fenster offen, das nicht das Ergebnis des Schritts sein soll und sich
    nicht schließen ließ (ein eigenes Popup) bzw. das ich nicht schließe (gesperrt). Nach dem Druck: Der Ausführer
    bucht nur unsicher und liest FL nicht mehr. fenster: die offenen Fenster als Daten; ursache: der Fehler davor."""

    def __init__(self, offen: list, ursache: Exception | None = None, nicht_zurueckgestellt: list = ()):
        texte = [fenster.popup_text(f, wie_zu=False) if f.popup else fenster.sperr_text(f) for f in offen]
        super().__init__("%s ist in FL noch offen; ich habe es nicht geschlossen. Solange es offen ist, geht nichts über "
                         "die Verbindung an FL. Mit fl_fenster ansehen und schließen.%s"
                         % ("; ".join(texte), " Davor: %s" % ursache if ursache is not None else ""), nicht_zurueckgestellt)
        self.fenster, self.ursache = [f.daten() for f in offen], ursache


@dataclass(frozen=True)
class Kontext:
    """Alles, was ein Klick-Schritt aus der Brücke braucht, einmal vor dem ersten Klick gelesen."""
    fl_version: str
    projekt: str              # FLs Projekttitel
    hinweis_vorher: str       # ui.getHintMsg beim Lesen des Kontexts (nur Auskunft; verglichen wird mit dem Text direkt vor der Bewegung)


@dataclass(frozen=True)
class _Stelle:
    """Was die Prüfung nach dem Klick vom Stand davor braucht: das Fenster; mit_titel: ids der FL-Fenster mit Titel
    direkt vor dem Klick (Prüfung „fenster“ zählt nur neue); flaeche: die Prüf-Fläche (Bildschirm) mit ihrem Bild vor
    dem Klick, wenn eine verlangt war (Prüfung „pixel“)."""
    fenster: fenster.Fenster
    mit_titel: frozenset = frozenset()
    flaeche: tuple | None = None
    bild_vorher: fenster.Ausschnitt | None = None
    karte: Karte | None = None          # die Fassung, deren Anker traf (ihre Bilder gelten auch für pruefung.datei)
    versatz: tuple = (0.0, 0.0)         # der Versatz des Bilds, in dem er traf: Nur so ist das Bild danach vergleichbar


def _hover_nachfuehren(flaeche, warten: bool = True) -> bool:
    """Steht der Zeiger außerhalb von flaeche (x, y, Breite, Höhe auf dem Bildschirm), ein Bewegt-Ereignis an seinem
    Ort, damit FL den Hover nachführt (der Zeiger kam nur gesetzt zurück, L10 Kette 18); mit warten danach
    HOVER_NACHLAUF. Gibt zurück, ob bewegt wurde."""
    mx, my = fenster._maus_ort()
    x, y, b, h = flaeche
    if x <= mx <= x + b and y <= my <= y + h:
        return False
    fenster._maus_bewegen(mx, my)
    if warten:
        fenster._warten(HOVER_NACHLAUF)
    return True


def kontext(bridge) -> Kontext:
    """Ein Batch: FLs Version (Haupt, Neben, Ausgabe: wie fl_version der Karten), Projekttitel, Hinweistext."""
    c = rec.consts()
    r = bridge.batch([{"fn": "ui.getVersion", "args": [c[n]]} for n in ("VER_Major", "VER_Minor", "VER_Release")]
                     + [{"fn": "general.getProjectTitle", "args": []}, {"fn": "ui.getHintMsg", "args": []}])
    if not isinstance(r[3], str):
        raise AussenFehler(keys.TITEL_FEHLT % ("FL meldet %s" % repr(r[3])[:fenster.TITEL_MAX]))
    return Kontext("%s.%s.%s" % tuple(r[:3]), r[3], str(r[4] or ""))


def _ziel_element(k: Karte, element: str, platzhalter: dict) -> tuple[dict, dict, list, str | None]:
    """Element der Karte: (Element, Punkt {"x", "y", "bezug"}, Referenzbilder [(Bezugspunkt, bild)], Hinweistext). Ein
    Rasterelement erbt Hinweistext und Referenzbild seines Rasters; trägt es selbst welche, gelten beide Bilder. Ein
    gesuchtes Element (suchen) hat hier noch keinen Punkt (None): Ihn bestimmt _gesuchter_punkt am frischen Bild."""
    e = k.elemente.get(element) if isinstance(element, str) else None
    if e is None:
        raise KartenFehler("Karte „%s“ hat kein Element %s." % (k.name, repr(element)[:fenster.TITEL_MAX]))
    if e.get("nie_klicken") is True:
        raise KartenFehler("Element „%s“ der Karte „%s“ wird nie geklickt (bewusst ausgeschlossen, "
                           "docs/bewusst-nicht-eingebaut.md)." % (element, k.name))
    r = k.raster[e["raster"]] if "raster" in e else None
    punkt = (raster_punkt(r, platzhalter) if r is not None else None if e.get("suchen") is True or "messen" in e
             else {n: e[n] for n in ("x", "y", "bezug")})
    bilder = [(punkt, e["bild"])] if "bild" in e else []
    if r is not None and "bild" in r:
        bilder.append((r["ursprung"], r["bild"]))
    return e, punkt, bilder, e.get("hinweis") or (r.get("hinweis") if r is not None else None)


def _sichtbar(fid: int) -> dict | None:
    return next((w for w in fenster._fl_sichtbar_roh() if w["id"] == fid and w["auf_bildschirm"]), None)


def _ohne_muster(a: fenster.Ausschnitt) -> bool:
    return suchzeile(a)[1] < 2


def _beginnt(text, soll: str) -> bool:
    """Anfang gleich, ohne Groß- und Kleinschreibung."""
    return isinstance(text, str) and text.casefold().startswith(soll.casefold())


def _hinweis_passt(text, soll: str) -> bool:
    """Beginnt der Hinweistext aus FL (nur Daten) mit soll? soll ist der deutsche Text der Karte (sprache.hinweis)."""
    return _beginnt(text, sprache.hinweis(soll))


def _hinweis_warten(bridge, fertig) -> str:
    """Liest ui.getHintMsg, bis fertig(Text) gilt oder HINWEIS_FRIST um ist; gibt den letzten Text zurück. Davor: kein
    Popup und kein gesperrtes Fenster offen (nur Window Server), sonst DialogOffen statt eines Brücken-Aufrufs."""
    keys._popup_pruefen()
    text = ""
    for i in range(max(1, round(HINWEIS_FRIST / HINWEIS_TAKT))):
        if i:
            fenster._warten(HINWEIS_TAKT)
        text = bridge.call("ui.getHintMsg")
        if fertig(text):
            break
    return str(text or "")


def _nachfassen(bridge, punkt: tuple, t0: float, fertig) -> tuple[str, float]:
    """Einmal nachfassen: FL führt den Hinweistext nicht immer mit dem ersten Bewegt-Ereignis nach (live 15.11.,
    Schritt-Knöpfe des Channel Racks: 21 von 90 Bewegungen ohne Text in 0,2 s, mit dem zweiten Ereignis an denselben
    Punkt 21 von 21 binnen 0,023 s). Erst die Ruhe-Prüfung seit t0, der letzten eigenen Bewegung: Was seitdem getippt
    oder geklickt wurde, bricht hier ab (fenster._benutzer_ruhig wirft; zweite Prüfung, Z1). Dann das zweite
    Bewegt-Ereignis an punkt, t0 neu, und der Hinweistext, bis fertig(Text) gilt. Gibt (Text, neues t0) zurück; ob der
    Text passt, prüft der Aufrufer wie nach der ersten Bewegung."""
    fenster._benutzer_ruhig(t0)
    fenster._maus_bewegen(*punkt)
    t0 = time.monotonic()
    return _hinweis_warten(bridge, fertig), t0


def _nebenpunkt(f: fenster.Fenster, rect: tuple, px: float, py: float) -> tuple | None:
    """Ein Punkt NEBEN Punkte neben (px, py) im selben Fenster, im freien Bereich und unverdeckt; None: keiner."""
    for dx, dy in ((NEBEN, 0), (-NEBEN, 0), (0, NEBEN), (0, -NEBEN)):
        x, y = px + dx, py + dy
        if rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3] and fenster._im_freien_bereich(x, y):
            try:
                fenster._nicht_verdeckt(f, x, y, [])
            except fenster.KlickAbgebrochen:
                continue
            return x, y
    return None


def _frei(f: fenster.Fenster, px: float, py: float, ignoriert: list) -> None:
    """Nichts liegt an (px, py) über f (fenster._nicht_verdeckt); ist es Wispr Flow: WisprVerdeckt."""
    try:
        fenster._nicht_verdeckt(f, px, py, ignoriert)
    except fenster.KlickAbgebrochen as e:
        if str(getattr(e, "app", "")).startswith("Wispr"):
            raise WisprVerdeckt(f, px, py) from None
        raise


def _gesuchter_punkt(k: Karte, element: str, e: dict, f: fenster.Fenster, bild: fenster.Bild) -> dict:
    """Der Punkt eines gesuchten Elements (suchen) im Fenster f: Sein Referenzbild steht genau einmal im frischen
    Fensterbild (1 Pixel = 1 Punkt, wie bei den Ankern); Punkt = Treffer minus (dx, dy) aus bild.rahmen. Kein oder
    mehr als ein Treffer, ein Bild in anderer Größe als das Fenster: nichts geklickt."""
    soll = referenz(k, e["bild"]["datei"])
    if (bild.breite, bild.hoehe) != (round(f.rahmen[2]), round(f.rahmen[3])) or _ohne_muster(soll):
        raise ClickVerifyError("„%s“ lässt sich im Fenster „%s“ nicht suchen (Fensterbild in anderer Größe als das Fenster, "
                               "oder Referenzbild ohne Muster); nichts geklickt." % (element, k.fenster))
    treffer = finde_anker(bild, soll)
    if len(treffer) != 1:
        raise ClickVerifyError("„%s“ steht nicht genau einmal im Fenster „%s“ (%d Treffer für das Referenzbild %s); wo es "
                               "liegt, ist so nicht belegt. Nichts geklickt. %s"
                               % (element, k.fenster, len(treffer), e["bild"]["datei"], URSACHE))
    return {"x": treffer[0][0] - e["bild"]["rahmen"][0], "y": treffer[0][1] - e["bild"]["rahmen"][1], "bezug": "oben_links"}


def _nur_einmal(k: Karte, f: fenster.Fenster, rect: tuple, bilder) -> None:
    """Steht derselbe Editor in einem der übrigen Bilder (anderer Versatz) noch an einer anderen Stelle, ist es ein zweites
    Fenster desselben Plugins: mehrdeutig, wie zwei Treffer in einem Bild."""
    for bild in bilder:
        try:
            x, y = _innen(k, f, bild)[0][:2]
        except FensterNichtGefunden as fehler:
            if getattr(fehler, "treffer", None) != 0:
                raise
            continue
        if max(abs(x - rect[0]), abs(y - rect[1])) >= 1:
            fehler = FensterNichtGefunden("Fenster „%s“ an der erwarteten Stelle nicht erkannt (2 Treffer für anker); Karte "
                                          "„%s“ neu messen." % (k.fenster, k.name))
            fehler.treffer = 2
            raise fehler


def _anker_rect(k: Karte, f: fenster.Fenster, mit_varianten: bool = False, ersatz_offen: bool = False,
                versatz: tuple = (0.0, 0.0)) -> tuple:
    """Ein frisches Bild des Projektfensters f und darin das Rechteck der Karte k (innen_rect). Steht ein Ankerbild
    (noch) gar nicht da (0 Treffer: FL blendet nach einem Fokuswechsel um), wird neu aufgenommen und gesucht, höchstens
    ANKER_FRIST s; danach gilt der Fehler wie bisher. Mehr als ein Treffer und jeder andere Fehler (Bildgröße, Rechteck
    außerhalb) gelten sofort: Warten macht sie nicht richtig. Am Fehler hängt das letzte Bild (bild), für die Diagnose
    des Layout-Melders ohne neue Aufnahme.
    Gesucht wird erst im gewöhnlichen Bild, dann in den um einen halben Punkt versetzten (fenster._phasen); das Bild im
    Ergebnis trägt den Versatz, der traf, und nur Bilder mit diesem Versatz sind mit den Referenzbildern vergleichbar.
    versatz: mit welchem es anfängt. Ein Editor darf über alle Versätze nur einmal dastehen (_nur_einmal).
    mit_varianten (Layout-Melder): erst die Originalkarte, dann ihre kalibrierte Fassung (varianten); im Ergebnis steht
    dann die Fassung, die traf.
    ersatz_offen (nur die Klick-Route): Trafen bis zum Ende der Frist nur Ersatz-Anker und belegt das Bild den Ursprung
    nicht (_innen), kommt das Rechteck trotzdem, mit offen True: Dann belegt ihn nur noch der Hinweistext des Elements,
    und die Klick-Route verlangt ihn streng. Sonst gilt das wie 0 Treffer.
    Ergebnis: (Bild, Rechteck), dahinter die Fassung (mit_varianten) und offen (ersatz_offen)."""
    kandidaten = varianten(k) if mit_varianten else [k]
    ende = time.monotonic() + ANKER_FRIST

    def ergebnis(bild, rect, kv, offen) -> tuple:
        return (bild, rect) + ((kv,) if mit_varianten else ()) + ((offen,) if ersatz_offen else ())
    while True:
        erstes, null, vorlaeufig = fenster._bild_wie(f, versatz), None, None
        folge = fenster._phasen(f, erstes)
        for kv in kandidaten:
            folge, bilder = itertools.tee(folge)        # jedes Bild wird nur einmal aufgenommen
            for bild in bilder:
                try:
                    rect, offen = _innen(kv, f, bild)
                    if not offen:
                        if kv.erkennung["art"] != "innen":
                            _nur_einmal(kv, f, rect, bilder)
                        return ergebnis(bild, rect, kv, False)
                except FensterNichtGefunden as fehler:
                    fehler.bild = erstes
                    if getattr(fehler, "treffer", None) != 0:
                        raise
                    null = null or fehler
                    continue
                vorlaeufig = vorlaeufig or (bild, rect, kv)
                if null is None:
                    null = _ersatz_fehler(kv)
                    null.bild = erstes
        if time.monotonic() >= ende:
            if ersatz_offen and vorlaeufig is not None:
                return ergebnis(*vorlaeufig, True)
            raise null
        fenster._warten(ANKER_TAKT)


def _einordnen(vorher: tuple, erwartet: str) -> dict:
    """fenster.fenster_einordnen nach dem Klick. Soll der Klick etwas öffnen, wird bis ERSCHEINT_VERSUCHE mal neu
    hingesehen, bis es da ist (ein Popup, das erst nach dem ersten Blick erscheint, bliebe sonst ungemerkt)."""
    r = fenster.fenster_einordnen(*vorher, erwartet)
    for _ in range(ERSCHEINT_VERSUCHE if erwartet in _LISTE else 0):
        if r[_LISTE[erwartet]]:
            break
        fenster._warten(fenster.NACH_KLICK)
        r = fenster.fenster_einordnen(*vorher, erwartet)
    return r


# Der Menüpunkt, der alle Plugin-Editoren befestigt (Pfad laut data/catalog/menubar.json, Eintrag
# menue.tools.wechsel_alle_plugin_editoren_zu.befestigt). Die Route nennt ihn nur; sie stellt nie von sich aus um.
BEFESTIGEN = "Tools (T) › Wechsel alle Plugin-Editoren zu › Befestigt"
NUR_BEFESTIGT = ("Geklickt wird nur in befestigte Editoren (im Projektfenster). Umstellen kann der Nutzer in FL über das "
                 "Menü „%s“; ich stelle das nicht von mir aus um." % BEFESTIGEN)
EDITOR_NICHT_GEZEIGT = ("Der Editor von „%s“ (%s) ließ sich nicht zeigen: FL meldet „%s“ (Text aus FL, nur Daten).%s "
                        "Nichts geklickt.")
EDITOR_OHNE_BELEG = ("Beim Zeigen des Editors von „%s“ (%s) meldet FL einen Fehler: „%s“ (Text aus FL, nur Daten). Ob der "
                     "Editor jetzt offen ist und welches Plugin dort sitzt, ist so nicht belegt.%s Nichts geklickt.")
EDITOR_ANDERES_PLUGIN = ("Beim Zeigen des Editors saß auf %s nicht durchgehend „%s“: direkt davor „%s“, direkt danach „%s“ "
                         "(Namen aus FL, nur Daten). FL hat darum womöglich den Editor eines anderen Plugins gezeigt; ich "
                         "klicke nicht hinein. Mit fl_zustand nachsehen, wo das Plugin sitzt.%s Nichts geklickt.")
EDITOR_NEUES_FENSTER = ("Nach dem Zeigen des Editors von „%s“ steht ein neues FL-Fenster da (%s): Der Editor ist losgelöst, "
                        "oder es ist etwas anderes aufgegangen. " + NUR_BEFESTIGT + " Ich gebe das Fenster nicht frei und "
                        "klicke nicht hinein. Solange es offen ist, geht nichts über die Verbindung an FL: bitte in FL "
                        "schließen. Nichts geklickt.")
# L10, B5 (Entscheidung 17.11.): auch in losgelöste Editoren klicken. Losgelöst gilt ein Editor nur, wenn genau EIN
# FL-Fenster seinen Titel trägt („<Plugin> (<Ort>)“, FLs Marken um den Ort zählen nicht; beim Effekt, wenn der Titel
# „(Insert n)“ nennt, mit n gleich der Spur), dieses Fenster nicht modal und FLs AXFocusedWindow ist, sonst kein anderes
# Fenster neu aufging, und FL dasselbe Plugin mit der Kennung des Ziels als fokussiert nennt wie beim befestigten.
# Gemessen (L9, 17.11.): Titel „<Plugin>\ue5a0 (Insert 5)\ue5ff“. Nicht gemessen: der Titel eines losgelösten Generators,
# und ob FL bei losgelöstem Editor das fokussierte Plugin nennt [UNCERTAIN]; nennt es keins, bleibt es bei der Ablehnung.
EDITOR_LOSGELOEST_MEHRDEUTIG = ("Den Editor von „%s“ (%s) zeigt FL losgelöst, aber %d FL-Fenster tragen seinen Titel (%s); "
                                "welches das Ziel ist, ist so nicht belegt. Ich klicke in keins. Nichts geklickt.")
EDITOR_OHNE_TITEL_ANDERS = ("Den Editor von „%s“ (%s) zeigt FL losgelöst in einem Fenster ohne Titel; FL nennt im Fokus aber die "
                            "Kennung %r statt %d (Spur und Slot): Welche Instanz das Fenster zeigt, ist so nicht belegt. Ich "
                            "klicke nicht. Nichts geklickt.")
LOSGELOEST_WEG = ("Der losgelöste Editor von „%s“ (Fenster %d) steht nicht mehr auf dem Bildschirm, oder FL hat ein anderes "
                  "Fenster im Fokus; ich klicke nicht. Nichts geklickt.")
EDITOR_DAZU_OFFEN = (" Dazu steht ein neues FL-Fenster da (%s); solange es offen ist, geht nichts über die Verbindung an "
                     "FL: bitte in FL schließen.")
EDITOR_NICHT_IM_FOKUS = ("Nach dem Zeigen des Editors von „%s“ (%s) nennt FL als fokussiertes Plugin „%s“ "
                         "(ui.getFocusedPluginName, nur Daten), und ein neues Fenster ist nicht entstanden. Dass der Editor "
                         "befestigt gezeigt ist, ist so nicht belegt (er ist losgelöst und war schon offen, oder FL zeigt "
                         "ihn gerade nicht). " + NUR_BEFESTIGT + " Nichts geklickt.")
EDITOR_ANDERE_INSTANZ = ("Nach dem Zeigen des Editors von „%s“ (%s) nennt FL als fokussiertes Formular die Kennung %s "
                         "(ui.getFocusedFormID, nur Daten), erwartet ist %s: FL hat eine andere Instanz desselben Plugins "
                         "oder ein anderes Fenster im Fokus, der Editor des Ziels ist so nicht belegt. Nichts geklickt.")
EDITOR_NICHT_MEHR_IM_FOKUS = ("Der Editor von „%s“ ist in FL nicht mehr im Fokus: FL nennt jetzt das Plugin „%s“ mit der "
                              "Kennung %s (ui.getFocusedPluginName, ui.getFocusedFormID, nur Daten), belegt war „%s“ mit "
                              "%d. Ob sein Editor noch oben liegt, ist so nicht belegt; nichts geklickt.")
# ui.getFocusedFormID nennt die Instanz, deren Editor FL im Fokus hat. Messung K0 (15.11., klick_messung.json): Generator
# auf Kanal 1 bzw. 2 → 1 bzw. 2; Effekt auf Spur 3 bzw. 4, Slot 0 → 12582912 bzw. 16777216 (Spur mal 2 hoch 22); FL hinten
# und nichts gezeigt → -1. Geprüft wird darum: Generator exakt (Kennung gleich Kanal), Effekt nur der Spur-Anteil
# (Kennung ganzzahlig durch FORM_SPUR gleich der Spur).
# NICHT geprüft: der Slot-Anteil. Die Doku der API-Stubs (fl-studio-api-stubs 37.0.1, ui.getFocusedFormID) nennt „track
# number * 4194304 + slot index * 65536“; live gemessen ist nur Slot 0 (K10 steht aus). L10 Kette 16 (b5, ein Effekt
# auf Spur 5): Slot 0 nannte 20971520, Slot 1 21037056, also genau Spur × FORM_SPUR + Slot × FORM_SLOT; den ganzen Wert
# verlangt plugin_fenster nur beim losgelösten Editor ohne Titel (_losgeloest, B5). Zwei Instanzen desselben Effekts
# auf derselben Spur unterscheidet plugin_fenster so nicht; click vergleicht aber die ganze beim Zeigen gelesene Zahl.
# Ein Fenster-wid kann dieselbe Zahl tragen wie ein Kanal: Die Kennung gilt nur zusammen mit dem Namen
# (ui.getFocusedPluginName).
# Master-Spur (Spur 0, Prüfung Baurunde 4, K-a): Dort erfüllt jede Kennung unter FORM_SPUR den Spur-Anteil, also auch
# die jedes Generators (Kennung gleich Kanal). Darum gilt auf Spur 0 nur eine Kennung ohne Rest unter FORM_SLOT (der
# Slot-Anteil laut Doku, sein Wert selbst bleibt ungeprüft). Kennung 0 tragen Master Slot 0 und Kanal 0 zugleich: Sie
# gilt nur, wenn auf Kanal 0 nicht dasselbe Plugin sitzt (eigene Probe, plugins.getPluginName(0, -1); ein Fehler dort
# heißt: kein Plugin auf Kanal 0, meist ein Sampler).
FORM_SPUR = 4194304
FORM_SLOT = 65536
EDITOR_MASTER_KANAL0 = ("Nach dem Zeigen des Editors von „%s“ (%s) nennt FL die Kennung 0 (ui.getFocusedFormID, nur "
                        "Daten). Die tragen Master Slot 0 und Kanal 0 zugleich, und auf Kanal 0 sitzt dasselbe Plugin als "
                        "Generator: Welcher Editor im Fokus ist, ist so nicht belegt. Nichts geklickt.")
FOKUS_LESER = [{"fn": "ui.getFocusedPluginName", "args": []}, {"fn": "ui.getFocusedFormID", "args": []}]
EDITOR_NICHT_ERKANNT = ("Der Editor von „%s“ ist im Projektfenster nicht zu erkennen: %s FL nennt das Plugin als fokussiert, "
                        "sein Ankerbild steht aber nicht genau einmal im Bild des Projektfensters (verdeckt, zweimal offen, "
                        "oder die Karte passt nicht mehr). Nichts geklickt.")
# Live 28.11. (Phase 8, Lauf 3, Nachtrag): Ist Mixer oder Channel Rack losgelöst und sichtbar, ist es ein eigenes
# FL-Fenster ohne Titel und bleibt FLs AXFocusedWindow, auch nach ui.setFocused auf andere Fenster (6 von 6). Klicks in
# befestigte Editoren scheitern dann (Mixer 2 von 2, Channel Rack 2 von 2): FL nennt kein fokussiertes Plugin mehr, oder
# das Ankerbild trifft nicht. Das Fenster ohne Titel kann auch ein losgelöster Editor sein (B5); darum nur ein Zusatz zu
# den Ablehnungen, keine eigene Sperre.
LOSGELOEST_IM_FOKUS = (" Vor einem Kalibrieren oder Neumessen prüfen: FLs Fokus liegt bei einem eigenen FL-Fenster "
                       "ohne Titel (%d × %d), nicht beim Projektfenster. So ist es, wenn Mixer oder Channel Rack "
                       "losgelöst und sichtbar sind; dann gehen Klicks in Plugin-Editoren nicht (gemessen 28.11.). "
                       "Abhilfe: dieses Fenster wieder andocken (sein Menü oben links › „Loslösen“ ausschalten) oder "
                       "verstecken (Mixer F9, Channel Rack F6), dann noch einmal.")


def _losgeloest_dazu() -> str:
    """LOSGELOEST_IM_FOKUS, wenn FLs AXFocusedWindow ein FL-Fenster ohne Titel auf der normalen Ebene ist, sonst "".
    Nur lesen (Window Server, Bedienungshilfen); wirft nie, die Ablehnung gilt so oder so."""
    try:
        if _ax_fokus_titel() != "":
            return ""
        w = _ohne_titel_im_fokus({w["id"]: w for w in fenster._fl_sichtbar_roh() if w["auf_bildschirm"]})
    except Exception:       # nur ein Zusatz zum Text: nie statt der Ablehnung ein anderer Fehler
        return ""
    return "" if w is None else LOSGELOEST_IM_FOKUS % (round(w["rahmen"][2]), round(w["rahmen"][3]))


# Layout-Melder (Phase 7, Anforderung 2 vom 20.11.; feste Regel in skills/fl-studio/SKILL.md, Abschnitt „Theme oder
# Layout geändert“): URSACHE (oben) steht bei jedem nicht erkannten Fenster und bei jedem Referenzbild, das nicht passt.
GESPERRT_KALIBRIERT = ("„%s“ im Fenster „%s“ ließ sich beim Kalibrieren nicht neu belegen (sein Bild war so nicht "
                       "aufzunehmen); im kalibrierten Aussehen klicke ich dort nicht. Nichts geklickt.")


def _diagnose(k: Karte, f: fenster.Fenster | None = None, bild: fenster.Bild | None = None) -> str:
    """Der Satz des Layout-Melders zu einem nicht erkannten Fenster (aussehen.diagnose, mit Leerzeichen davor). Nie ein
    Fehler: Scheitert der Melder, bleibt der feste Satz URSACHE."""
    try:
        from fl_mcp import aussehen
        return aussehen.diagnose(k, f, bild)
    except Exception:
        return " " + URSACHE


def _melder(k: Karte, f: fenster.Fenster, bild: fenster.Bild, rect: tuple) -> None:
    """Der Layout-Melder vor dem Klick (aussehen.vor_dem_klick: je FL-Prozess zuerst, dann höchstens alle 10 Minuten).
    Schlägt er für dieses Fenster an: LayoutGeaendert, nichts bewegt. Jeder andere Fehler des Melders hält den Klick nicht
    auf: Die Prüfungen der Route (Anker, Hinweistext, Referenzbild) gelten davon unberührt weiter. Der Ausfall kommt
    einmal je Prozess als Warnung in die Antwort."""
    from fl_mcp import aussehen
    try:
        aussehen.vor_dem_klick(k, f, bild, rect)
    except LayoutGeaendert:
        raise
    except Exception as fehler:     # einmal je Prozess als Warnung (aussehen.melder_ausgefallen), nie lautlos
        aussehen.melder_ausgefallen(fehler)


MIXER_WID = 0       # FLs widMixer (midi.py)
RACK_WID = 1        # FLs widChannelRack (midi.py)


def _ax_fokus_titel() -> str | None:
    """Titel von FLs AXFocusedWindow (nur Bedienungshilfen), None ohne fokussiertes Fenster oder unlesbar."""
    try:
        f = menubar.attribut(menubar.fl_element(), "AXFocusedWindow")
        return None if f is None else str(menubar.attribut(f, "AXTitle") or "")
    except (menubar.AXUnklar, menubar.FLNichtGefunden, OSError, ValueError):
        return None


def _editor_titel(titel, name: str, index: int, slot: int) -> bool:
    """Trägt ein Fenstertitel den Editor von name am Ziel? „name“ oder „name (Ort)“ (FLs Marken zählen nicht); beim
    Effekt muss ein genannter Ort „Insert n“ die Spur index sein."""
    if not _caption_passt(titel, name):
        return False
    rein = titel.translate({ord(z): None for z in FL_MARKEN})
    ort = rein[len(name):].strip()[1:-1] if rein != name else ""
    if slot != -1 and ort.startswith("Insert "):
        return ort == "Insert %d" % index
    return True


def _ax_fokus_rahmen() -> tuple | None:
    """Rahmen von FLs AXFocusedWindow (nur Bedienungshilfen), None ohne fokussiertes Fenster oder unlesbar."""
    try:
        f = menubar.attribut(menubar.fl_element(), "AXFocusedWindow")
        return None if f is None else fenster._ax_rahmen(f)
    except (menubar.AXUnklar, menubar.FLNichtGefunden, OSError, ValueError):
        return None


def _gleicher_rahmen(a, b) -> bool:
    return a is not None and b is not None and len(a) == len(b) == 4 and all(abs(x - y) <= 1.0 for x, y in zip(a, b))


def _ohne_titel_im_fokus(alle: dict) -> dict | None:
    """L10 Kette 16 (b5): FL zeigt einen losgelösten Editor als Fenster OHNE Titel (Window Server und AX „“, AXSubrole
    AXUnknown, nicht Haupt-, nicht modal). Kandidat ist das eine FL-Fenster ohne Titel auf der normalen Ebene (kein
    Popup, keine Anzeige), dessen Rahmen der von FLs AXFocusedWindow ist (AX-Titel leer). Sonst None."""
    if _ax_fokus_titel() != "":
        return None
    fokus = _ax_fokus_rahmen()
    kand = [w for w in alle.values() if not w["titel"] and w.get("ebene", 0) != fenster.POPUP_EBENE
            and _gleicher_rahmen(tuple(w["rahmen"]), fokus)]
    return kand[0] if len(kand) == 1 else None


def _losgeloest(roh: dict, fremd: list, popups: list, name: str, index: int, slot: int) -> dict | None:
    """Der losgelöste Editor des Ziels nach dem Zeigen (B5): genau ein FL-Fenster mit seinem Titel (neu oder schon offen),
    nicht modal, kein Popup, FLs AXFocusedWindow, und kein anderes neues Fenster. Mehrere mit seinem Titel:
    AussenFehler. Trägt kein Fenster seinen Titel: das FL-Fenster ohne Titel, das FLs AX-Fokus hat (_ohne_titel_im_fokus);
    es gilt erst, wenn plugin_fenster danach Name UND ganze Kennung (Spur und Slot) des fokussierten Plugins belegt
    ("ohne_titel" im Ergebnis). Sonst None (dann gelten die Regeln des befestigten Editors)."""
    alle = {w["id"]: w for w in fenster._fl_sichtbar_roh() if w["auf_bildschirm"]}
    alle.update(roh)
    kand = [w for w in alle.values() if w["titel"] and _editor_titel(w["titel"], name, index, slot)]
    if not kand:
        w = _ohne_titel_im_fokus(alle)
        if w is None or set(fremd) - {w["id"]} or w["id"] in popups:
            return None
        try:
            if fenster.hole(w["id"]).modal:
                return None
        except fenster.FensterFehler:
            return None
        return {"id": w["id"], "titel": {"daten": ""}, "rahmen": list(w["rahmen"]), "roh_titel": "", "ohne_titel": True}
    if len(kand) > 1:
        raise AussenFehler(EDITOR_LOSGELOEST_MEHRDEUTIG % (name[:fenster.TITEL_MAX], "Kanal %d" % index if slot == -1 else
                                                           "Mixer-Spur %d, Slot %d" % (index, slot), len(kand),
                                                           ", ".join("Fenster %d" % w["id"] for w in kand)))
    if len(kand) != 1 or set(fremd) - {kand[0]["id"]} or kand[0]["id"] in popups:
        return None
    w = kand[0]
    try:
        f = fenster.hole(w["id"])
    except fenster.FensterFehler:
        return None
    if f.modal or _ax_fokus_titel() != w["titel"]:
        return None
    return {"id": w["id"], "titel": {"daten": w["titel"][:fenster.TITEL_MAX]}, "rahmen": list(w["rahmen"]),
            "roh_titel": w["titel"]}


UMWEG_FRIST = 0.3   # s: so lange wartet plugin_fenster nach dem Fokus-Umweg auf das Fenster, das ui.showWindow zeigt
UMWEG_TAKT = 0.01


def _stand_nach_umweg(vor_umweg: frozenset | None) -> tuple:
    """(ohne_titel, mit_titel) nach dem Fokus-Umweg von plugin_fenster. vor_umweg: die sichtbaren FL-Fenster davor, nur
    wenn FL das Fenster des Umwegs versteckt meldete (ui.getVisible). Dann wird bis UMWEG_FRIST gewartet, bis ein vorher
    nicht sichtbares FL-Fenster dasteht. Live 28.11. (A2-7): Einen losgelösten, versteckten Mixer zeigt FL erst rund 30 ms
    nach seiner Antwort auf den Batch (3 von 3); ohne Warten fehlte er im Stand und galt danach als neues Fenster, das die
    Brücke sperrt. Befestigt kommt kein Fenster dazu: dann nach der Frist weiter."""
    ende = time.monotonic() + UMWEG_FRIST
    while True:
        stand = (fenster.ohne_titel(), fenster.mit_titel())
        if vor_umweg is None or (stand[0] | stand[1]) - vor_umweg or time.monotonic() >= ende:
            return stand
        fenster._warten(UMWEG_TAKT)


def plugin_fenster(bridge, ziel: dict) -> dict:
    """Zeigt den Editor des Plugins am Ziel und belegt, dass er befestigt (im Projektfenster) gezeigt ist; gibt den Beleg
    zurück: {"plugin": Name, "ort": Text, "form_id": die gelesene Kennung (ui.getFocusedFormID), "caption": {"daten":
    ui.getFocusedFormCaption}}. ziel: {"index": Kanal oder
    Mixer-Spur, "slotIndex": -1 (Kanal-Plugin) oder 0 bis 9 (Mixer-Slot), "plugin": exakter Plugin-Name}; kein
    Plugin-Name steht im Code. Messung E1 (14.11.): Ein befestigter Editor hat kein eigenes macOS-Fenster; sein
    Rechteck bestimmt danach click über das Ankerbild der Karte im Bild des Projektfensters (Art os_plugin).
    1. Probe wie in api.build, als eigener Batch: Am Ziel sitzt genau dieses Plugin (plugins.getPluginName), sonst
       AussenFehler, nichts gezeigt.
    2. Stand der FL-Fenster davor, dann EIN Batch: Name am Ziel, Editor zeigen (channels.showEditor(index, 1) bzw.
       mixer.focusEditor(index, slot)), Name am Ziel noch einmal, ui.getFocusedPluginName, ui.getFocusedFormID,
       ui.getFocusedFormCaption.
       Weicht der Name davor oder danach ab (jemand hat das Plugin getauscht) oder meldet FL im Batch einen Fehler:
       AussenFehler vor jedem Klick, nie „ok“ (Nachprüfung Task 16, R2-N2 und P14).
    3. Der Einordner (fenster.fenster_einordnen, erwartet „nichts“) sieht nach neuen FL-Fenstern, auch nach einem Fehler
       im Batch ab dem Zeigen. Jedes neue Fenster (losgelöster Editor mit oder ohne Titel, Dialog, Popup) ist ein Fehler:
       Es bleibt gesperrt bzw. als Popup gemerkt, hier wird nichts freigegeben und keine Sperre umgangen. Der Text sagt,
       dass nur befestigte Editoren geklickt werden und wo man umstellt; die Route stellt nie selbst um.
    4. Befestigt gezeigt gilt der Editor nur, wenn kein neues Fenster entstand UND FLs fokussiertes Plugin dieses
       Plugin ist (ui.getFocusedPluginName gleich dem Namen) UND die Kennung zum Ziel passt (ui.getFocusedFormID:
       beim Generator gleich dem Kanal, beim Effekt Spur-Anteil gleich der Spur; Nachprüfung Baurunde 2, W1; auf der
       Master-Spur nur die Kennung eines Effekts, nie die eines Generators, siehe FORM_SLOT; Prüfung Baurunde 4, K-a). Die
       Caption ist nur Beleg im Ergebnis, kein Kriterium (ein umbenannter Kanal ändert sie).
    click liest Name und Kennung direkt vor der Lage noch einmal und vergleicht sie mit diesem Beleg.
    Nicht geprüft: der Slot-Anteil der Kennung (ungemessen, siehe FORM_SPUR). Nicht belegt: was FL nennt, wenn der
    Editor des Ziels losgelöst und schon offen ist."""
    if not (isinstance(ziel, dict) and set(ziel) == {"index", "slotIndex", "plugin"} and isinstance(ziel["plugin"], str)
            and ziel["plugin"].strip() and type(ziel["index"]) is int and ziel["index"] >= 0
            and type(ziel["slotIndex"]) is int and -1 <= ziel["slotIndex"] <= 9):
        raise KartenFehler('plugin_fenster braucht {"index": ab 0, "slotIndex": -1 oder 0 bis 9, "plugin": Name}, nicht %r.'
                           % (ziel,))
    index, slot, name = ziel["index"], ziel["slotIndex"], ziel["plugin"]
    katalog, ort = _katalog(), {"index": index, "slotIndex": slot}
    ort_text = "Kanal %d" % index if slot == -1 else "Mixer-Spur %d, Slot %d" % (index, slot)
    kurz = name[:fenster.TITEL_MAX]
    probe = _bauen(bridge, katalog["plugins.getPluginName"], ort)
    try:
        sitzt = bridge.batch([probe])[0]
    except FLCallError as e:
        raise AussenFehler(api.PLUGIN_UNLESBAR % (ort_text, str(e)[:fenster.TITEL_MAX], name) + " Nichts geklickt.") from None
    if type(sitzt) is not str or sitzt != name:
        raise AussenFehler(api.ANDERES_PLUGIN % (ort_text, str(sitzt)[:fenster.TITEL_MAX], name) + " Nichts geklickt.")
    zeigen = (_bauen(bridge, katalog["channels.showEditor"], {"index": index, "value": 1}) if slot == -1
              else _bauen(bridge, katalog["mixer.focusEditor"], {"index": index, "plugIndex": slot}))
    fehler, gelaufen = None, 6
    # Live 16.11. (Task 16): Hat ein anderes Fenster (Browser) FLs Fokus, holt mixer.focusEditor den Editor nicht in
    # den Fokus (ui.getFocusedPluginName leer). Mit dem Mixer vorher gezeigt und fokussiert nennt FL das Plugin.
    # Live 17.11. (L9): Beim Generator ebenso mit dem Channel Rack; war FL einmal vorne und wieder hinten, blieb der Name
    # nach channels.showEditor sonst leer (6 von 6). Beides ändert nur Fenster und Fokus (ui.showWindow ohne Verlauf, V1).
    # Live 19.11. (Praxistest Phase 6, A1): Hat der Browser FLs Fokus, bleibt er nach ui.setFocused(Mixer) beim Browser;
    # über das Channel Rack kommt der Mixer an (derselbe Umweg wie executor.FOKUS_UMWEG für die Playlist).
    wid = MIXER_WID if slot != -1 else RACK_WID
    umweg = [{"fn": "ui.setFocused", "args": [RACK_WID]}] if wid != RACK_WID else []
    vor_umweg = fenster.ohne_titel() | fenster.mit_titel()
    try:
        sichtbar = bridge.batch([{"fn": "ui.getVisible", "args": [wid]}, {"fn": "ui.showWindow", "args": [wid]}, *umweg,
                                 {"fn": "ui.setFocused", "args": [wid]}])[0]
    except FLCallError as e:
        raise AussenFehler(EDITOR_NICHT_GEZEIGT % (kurz, ort_text, str(e)[:fenster.TITEL_MAX], "")) from None
    # Stand erst nach dem Fokus-Umweg: Ein losgelöster, versteckter Mixer oder Channel Rack, den ui.showWindow zeigt, ist
    # FLs eigenes Fenster und nicht neu aus dem Zeigen des Editors (Phase 8, A2-7)
    vorher = _stand_nach_umweg(None if sichtbar == 1 else vor_umweg)
    # Kam dabei ein eigenes Fenster (losgelöst und versteckt), stünde es vor dem Projektfenster, und die Klick-Route lehnte
    # ab („anderes FL-Fenster vorne“). Live 28.11.: Nach dem Zeigen des Editors wieder versteckt, bleibt FLs Fokus beim
    # Editor (Name und Kennung gleich) und das Projektfenster vorne; der Fenster-Stand des Nutzers ist wie vorher.
    zurueck = ([{"fn": "ui.hideWindow", "args": [wid]}]
               if sichtbar != 1 and (vorher[0] | vorher[1]) - vor_umweg else [])
    try:
        antwort = bridge.batch([probe, zeigen, probe, *FOKUS_LESER, {"fn": "ui.getFocusedFormCaption", "args": []},
                                *zurueck])
    except FLCallError as e:
        fehler, gelaufen = e, e.done if e.done is not None else len(e.teil or [])
        if gelaufen == 0:               # schon der Name am Ziel war nicht lesbar: gezeigt wurde nichts
            raise AussenFehler(api.PLUGIN_UNLESBAR % (ort_text, str(e)[:fenster.TITEL_MAX], name) + " Nichts geklickt.") from None
    # Ab hier kann der Editor gezeigt sein: erst einordnen, was dabei aufging (es sperrt), dann urteilen.
    fenster._warten(fenster.NACH_KLICK)
    neu = fenster.fenster_einordnen(*vorher, "nichts")
    fremd = neu["gesperrt"] + neu["popups"] + neu["freigegeben"]
    roh = {w["id"]: w for w in fenster._fl_sichtbar_roh()} if fremd else {}
    was = "; ".join(fenster.sperr_text(fenster._fenster(roh[i], [])) if i in roh else "Fenster %d" % i for i in fremd)
    dazu = EDITOR_DAZU_OFFEN % was if fremd else ""
    if fehler is not None:
        raise AussenFehler((EDITOR_NICHT_GEZEIGT if gelaufen == 1 else EDITOR_OHNE_BELEG)
                           % (kurz, ort_text, str(fehler)[:fenster.TITEL_MAX], dazu)) from None
    davor, _, danach, fokus, form, caption = antwort[:6]
    if not all(type(n) is str and n == name for n in (davor, danach)):
        raise AussenFehler(EDITOR_ANDERES_PLUGIN % (ort_text, kurz, str(davor)[:fenster.TITEL_MAX],
                                                    str(danach)[:fenster.TITEL_MAX], dazu))
    los = _losgeloest(roh, fremd, neu["popups"], name, index, slot)       # B5: ohne Brücke (Window Server, AX)
    if fremd and los is None:
        raise AussenFehler(EDITOR_NEUES_FENSTER % (kurz, was))
    if type(fokus) is not str or fokus != name:
        raise AussenFehler(EDITOR_NICHT_IM_FOKUS % (kurz, ort_text, str(fokus)[:fenster.TITEL_MAX]))
    # Kennung der Instanz: Generator exakt der Kanal; Effekt nur der Spur-Anteil (der Slot-Anteil ist ungemessen); auf
    # der Master-Spur nur eine Kennung eines Effekts (ohne Rest unter FORM_SLOT), nie die eines Generators (K-a)
    master = slot != -1 and index == 0
    if type(form) is not int or (form != index if slot == -1 else form // FORM_SPUR != index) or (
            master and form % FORM_SLOT != 0):
        soll = ("%d" % index if slot == -1 else
                "eine Kennung eines Effekts der Master-Spur (ein Vielfaches von %d unter %d; ein Generator nennt seinen "
                "Kanal)" % (FORM_SLOT, FORM_SPUR) if master else
                "eine Kennung der Spur %d (%d bis unter %d)" % (index, index * FORM_SPUR, (index + 1) * FORM_SPUR))
        raise AussenFehler(EDITOR_ANDERE_INSTANZ % (kurz, ort_text, repr(form)[:fenster.TITEL_MAX], soll))
    if master and form == 0:            # Master Slot 0 oder Kanal 0: sitzt dort derselbe Generator, ist nichts belegt
        try:
            kanal0 = bridge.batch([_bauen(bridge, katalog["plugins.getPluginName"], {"index": 0, "slotIndex": -1})])[0]
        except FLCallError:             # kein Plugin auf Kanal 0 (Sampler) oder kein Kanal 0: kein Generator dieses Plugins
            kanal0 = None
        if type(kanal0) is str and kanal0 == name:
            raise AussenFehler(EDITOR_MASTER_KANAL0 % (kurz, ort_text))
    if los is not None and los.get("ohne_titel"):
        # B5 ohne Titel: welches Fenster der Editor ist, belegt nur FLs Fokus; darum die ganze Kennung (Spur und Slot)
        genau = index if slot == -1 else index * FORM_SPUR + slot * FORM_SLOT
        if form != genau:
            raise AussenFehler(EDITOR_OHNE_TITEL_ANDERS % (kurz, ort_text, form, genau))
    beleg = {"plugin": name, "ort": ort_text, "form_id": form, "caption": {"daten": str(caption or "")[:fenster.TITEL_MAX]}}
    if los is not None:                 # erst jetzt, alles belegt: das Fenster ist unser Editor, die Sperre fällt
        fenster.SPERR_IDS.discard(los["id"])
        beleg["losgeloest"] = los
    return beleg


# Kanal-Einstellungen (Art os_kanal, Baurunde 9 B2; Beleg Task15.kanal_einstellungen, 16.11.): Sie gehen über
# channels.showCSForm befestigt im Projektfenster auf (kein eigenes macOS-Fenster); FL nennt sie als fokussiertes Formular
# „<Kanalname> (<Mixer-Ziel>)“ (gemessen: „<Name> (Master)“). Der Kanalname kommt aus FL (channels.getChannelName), nie
# aus dem Code. Gemessen ist nur der Kanal Sampler auf dem Master; die Form der Caption für andere Ziele ist abgeleitet.
KANAL_NICHT_GEZEIGT = ("Die Kanal-Einstellungen von Kanal %d ließen sich nicht zeigen oder belegen: FL meldet „%s“ (Text aus "
                       "FL, nur Daten).%s Nichts geklickt.")
KANAL_ANDERER = ("Kanal %d hieß vor dem Zeigen der Kanal-Einstellungen „%s“ und danach „%s“ (Namen aus FL, nur Daten): "
                 "Welcher Kanal gezeigt ist, ist so nicht belegt. Nichts geklickt.")
KANAL_NEUES_FENSTER = ("Beim Zeigen der Kanal-Einstellungen von Kanal %d ging ein neues FL-Fenster auf (%s): gemessen ist nur "
                       "die befestigte Lage im Projektfenster. Es bleibt gesperrt; bitte in FL schließen. Nichts geklickt.")
KANAL_NICHT_BELEGT = ("Nach dem Zeigen der Kanal-Einstellungen von Kanal %d („%s“) nennt FL als fokussiertes Formular %s "
                      "(ui.getFocusedFormCaption, nur Daten), erwartet ist „%s“ oder „%s (…)“: Dass die Kanal-Einstellungen "
                      "dieses Kanals gezeigt sind, ist so nicht belegt. Nichts geklickt.")
KANAL_NICHT_MEHR_IM_FOKUS = ("Die Kanal-Einstellungen von Kanal %d sind in FL nicht mehr im Fokus: FL nennt jetzt %s "
                             "(ui.getFocusedFormCaption, nur Daten), belegt war „%s“. Ob sie noch oben liegen, ist so nicht "
                             "belegt; nichts geklickt.")
KANAL_NICHT_ERKANNT = ("Die Kanal-Einstellungen von Kanal %d sind im Projektfenster nicht zu erkennen: %s FL nennt sie als "
                       "fokussiert, ihr Ankerbild steht aber nicht genau einmal im Bild des Projektfensters (verdeckt, "
                       "zweimal offen, oder die Karte passt nicht mehr). Nichts geklickt.")


FL_MARKEN = "\ue5a0\ue5ff"     # live 16.11.: FL fasst das Ziel in Captions und Titeln so ein („Sampler\ue5a0 (Master)\ue5ff“)


def _caption_passt(caption, name) -> bool:
    """Ist caption FLs Formular-Titel der Kanal-Einstellungen des Kanals name („name“ oder „name (Ziel)“)? FLs Marken
    um das Ziel (FL_MARKEN) zählen nicht."""
    if type(caption) is str:
        caption = caption.translate({ord(z): None for z in FL_MARKEN})
    return (type(caption) is str and type(name) is str and bool(name.strip())
            and (caption == name or (caption.startswith(name + " (") and caption.endswith(")"))))


def kanal_fenster(bridge, index) -> dict:
    """Zeigt die Kanal-Einstellungen des Kanals index befestigt im Projektfenster und belegt es; gibt den Beleg zurück:
    {"kanal": index, "name": {"daten": Kanalname aus FL}, "caption": ui.getFocusedFormCaption}. EIN Batch: Kanalname,
    channels.showCSForm(index, 1), Kanalname noch einmal, ui.getFocusedFormCaption. Danach ordnet fenster_einordnen
    (erwartet „nichts“) jedes neue FL-Fenster ein: Es bleibt gesperrt, und es ist ein Fehler. Belegt ist es nur, wenn
    der Name davor und danach gleich ist und die Caption „Name“ oder „Name (Ziel)“ lautet; jede Abweichung ist ein
    AussenFehler vor jedem Klick. click liest die Caption direkt vor der Lage noch einmal und vergleicht."""
    if type(index) is not int or index < 0:
        raise KartenFehler("Die Kanal-Einstellungen brauchen einen Kanal (index ab 0), nicht %r." % (index,))
    katalog = _katalog()
    name_ruf = _bauen(bridge, katalog["channels.getChannelName"], {"index": index})
    zeigen = _bauen(bridge, katalog["channels.showCSForm"], {"index": index, "state": 1})
    vorher = (fenster.ohne_titel(), fenster.mit_titel())
    fehler, antwort = None, None
    try:
        antwort = bridge.batch([name_ruf, zeigen, name_ruf, {"fn": "ui.getFocusedFormCaption", "args": []}])
    except FLCallError as e:
        fehler = e
    fenster._warten(fenster.NACH_KLICK)
    neu = fenster.fenster_einordnen(*vorher, "nichts")
    fremd = neu["gesperrt"] + neu["popups"] + neu["freigegeben"]
    roh = {w["id"]: w for w in fenster._fl_sichtbar_roh()} if fremd else {}
    was = "; ".join(fenster.sperr_text(fenster._fenster(roh[i], [])) if i in roh else "Fenster %d" % i for i in fremd)
    if fehler is not None:
        raise AussenFehler(KANAL_NICHT_GEZEIGT % (index, str(fehler)[:fenster.TITEL_MAX],
                                                  (EDITOR_DAZU_OFFEN % was) if fremd else "")) from None
    davor, _, danach, caption = antwort
    if fremd:
        raise AussenFehler(KANAL_NEUES_FENSTER % (index, was))
    if not (type(davor) is str and davor == danach):
        raise AussenFehler(KANAL_ANDERER % (index, str(davor)[:fenster.TITEL_MAX], str(danach)[:fenster.TITEL_MAX]))
    if not _caption_passt(caption, davor):
        kurz = davor[:fenster.TITEL_MAX]
        raise AussenFehler(KANAL_NICHT_BELEGT % (index, kurz, ("„%s“" % caption[:fenster.TITEL_MAX]) if type(caption) is str
                                                 else repr(caption)[:fenster.TITEL_MAX], kurz, kurz))
    return {"kanal": index, "name": {"daten": davor[:fenster.TITEL_MAX]}, "caption": caption}


def _kanal_ort(action, params: dict) -> int:
    """Der Kanal für kanal_fenster aus einem Klick-Eintrag einer Karte der Art os_kanal: sein Parameter index (Kanal)."""
    if not any(q.get("name") == "index" and q.get("index_von") == "channels" for q in action.params):
        raise KartenFehler("Katalog-Eintrag %s: ein Klick in die Kanal-Einstellungen braucht den Parameter index (Kanal, "
                           "index_von channels)." % action.id)
    index = params.get("index")
    if type(index) is not int or index < 0:
        raise KartenFehler("Katalog-Eintrag %s: index (Kanal) fehlt oder ist kein Kanal (%r)." % (action.id, index))
    return index


def _plugin_ort(action, params: dict) -> dict:
    """Das Ziel für plugin_fenster aus einem Klick-Eintrag mit ziel.plugin und seinen Parametern (index, slotIndex wie
    bei den API-Einträgen der Plugins); KartenFehler, wenn der Eintrag keinen Ort nennt oder der Slot außerhalb liegt."""
    try:
        probe = api.plugin_probe(action, params)
    except (ValueError, KeyError) as e:
        raise KartenFehler("Katalog-Eintrag %s: %s" % (action.id, e)) from None
    return {"index": probe["args"][0], "slotIndex": probe["args"][1], "plugin": action.ziel["plugin"]}


def click(bridge, karte: str, element: str, darf_nach_vorne: bool, *, kontext: Kontext, editor: dict | None = None,
          zuvor_popup: frozenset | None = None, eigene_popups: frozenset | None = None, erwartet: str = "nichts",
          bestaetigt: bool = False, **platzhalter) -> dict:
    """Der bewachte Klick auf element der Karte karte (Ablauf: _click). Ergebnis: {"karte", "element", "punkt",
    "bildschirm", "hinweis", "ignoriert_darueber", "warnung", "popups", "freigegeben", "gesperrt"}.
    editor: der Beleg aus plugin_fenster für Karten der Art os_plugin (Pflicht dort, sonst verboten): Erst er sagt, dass
    der Editor dieses Plugins befestigt gezeigt ist; wo er liegt, sagt das Ankerbild der Karte im Projektfenster. Er
    muss zur Karte passen (plugin gleich dem Plugin der Karte) und die Kennung der Instanz tragen (form_id); click liest
    Name und Kennung des fokussierten Plugins vor der Lage noch einmal und vergleicht.
    zuvor_popup: ids der eigenen Popups, die der vorige Klick derselben Folge geöffnet hat (Pflicht bei os_popup: in
    genau einem davon liegt das Element). eigene_popups: frühere eigene Popups derselben Folge, die noch offen sein
    dürfen (ein Menü hinter seinem Untermenü). erwartet: was der Klick laut Katalog öffnet (fenster_einordnen).
    bestaetigt: das Ja des Nutzers. Ein Element, das die Karte als destruktiv führt, wird ohne es abgelehnt (KartenFehler):
    Die Zerstörungs-Sperre des Ausführers greift nur über route, und nur route setzt bestaetigt nach ihr.
    Brücken-Regel: Ist zuvor_popup gesetzt oder die Karte von der Art os_popup, benutzt click bridge nie (None geht)."""
    return _click(bridge, karte, element, darf_nach_vorne, kontext=kontext, editor=editor, zuvor_popup=zuvor_popup,
                  eigene_popups=eigene_popups, erwartet=erwartet, platzhalter=platzhalter, bestaetigt=bestaetigt)[0]


def _click(bridge, karte: str, element: str, darf_nach_vorne: bool, *, kontext: Kontext, editor: dict | None = None,
           zuvor_popup: frozenset | None = None, eigene_popups: frozenset | None = None, erwartet: str = "nichts",
           platzhalter: dict | None = None, pruef_rahmen: list | None = None, vor_klick=None,
           merker: dict | None = None, bestaetigt: bool = False) -> tuple[dict, _Stelle]:
    """Der Ablauf des bewachten Klicks; jede Nummer ist ein Prüfpunkt, scheitert einer, wird nicht geklickt.
    pruef_rahmen: Fläche (Versatz zum Punkt), deren Bild vor dem Klick gemerkt wird (Pixel-Prüfung der Route).
    vor_klick: läuft direkt vor dem Klick, nach allen Prüfungen (der Sperrpunkt der Noten-Route).
    merker: hält für die Route fest, was auch bei einem Fehler danach gilt: "geklickt" (der physische Klick ist getan,
    gesetzt direkt vor dem Ereignis) und "neu" (das Ergebnis des Einordnens, sobald es gelesen ist).
    bestaetigt: das Ja des Nutzers; ohne es wird ein Element mit destruktiv in der Karte abgelehnt.
    Fehler NACH dem physischen Klick heißen nie „nichts geklickt“: NachDemKlick (FLs Fenster danach nicht lesbar, oder
    der Klick-Aufruf selbst warf: „Beim Senden …, ob er ankam, ist offen“) oder AussenGelaufen (ein Ziehen, das
    abbrach, weil jemand die Maus bewegte)."""
    # 1. Karte, Element, Punkt
    k = load_map(karte, kontext.fl_version, KARTEN)
    art = k.erkennung["art"]
    e, punkt, bilder, hinweis = _ziel_element(k, element, platzhalter or {})
    if e.get("destruktiv") is True and not bestaetigt:
        raise KartenFehler("Element „%s“ der Karte „%s“ ist in der Karte als zerstörend markiert; geklickt wird es nur nach "
                           "dem Ja des Nutzers (bestaetigt), über einen destruktiven Katalog-Eintrag." % (element, k.name))
    if erwartet not in ERWARTET:
        raise KartenFehler("erwartet %r gibt es nicht (%s)." % (erwartet, ", ".join(ERWARTET)))
    if (art in MIT_BELEG) != (editor is not None):
        raise KartenFehler("Karte „%s“ (%s): der Beleg des Editors (editor, aus plugin_fenster; bei os_kanal aus kanal_fenster) "
                           "ist bei os_plugin Pflicht, ebenso bei os_kanal, und sonst verboten." % (k.name, art))
    if art == "os_kanal" and not (isinstance(editor, dict) and type(editor.get("kanal")) is int
                                  and type(editor.get("caption")) is str):
        raise KartenFehler("Karte „%s“: der Beleg der Kanal-Einstellungen passt nicht. Erwartet ist der Beleg aus "
                           "kanal_fenster mit kanal (ganze Zahl) und caption, nicht %s."
                           % (k.name, repr(editor)[:2 * fenster.TITEL_MAX]))
    if art == "os_plugin" and not (isinstance(editor, dict) and type(editor.get("plugin")) is str
                                   and editor["plugin"] == k.fenster and type(editor.get("form_id")) is int):
        raise KartenFehler("Karte „%s“: der Beleg des Editors passt nicht zur Karte. Erwartet ist der Beleg aus "
                           "plugin_fenster für „%s“ mit plugin und form_id (ganze Zahl), nicht %s."
                           % (k.name, k.fenster[:fenster.TITEL_MAX], repr(editor)[:2 * fenster.TITEL_MAX]))
    if art == "os_popup" and not zuvor_popup:
        raise KartenFehler("Karte „%s“ beschreibt ein Popup: geklickt wird dort nur in einem Popup, das der vorige Klick "
                           "derselben Folge geöffnet hat (zuvor_popup fehlt)." % k.name)
    ohne_bruecke = zuvor_popup is not None or art == "os_popup"
    if art in IM_PROJEKTFENSTER and ohne_bruecke:
        raise KartenFehler("Karte „%s“ (Unterfenster): solange ein eigenes Popup offen ist, lässt sich sein Fokus nicht "
                           "belegen (kein Brücken-Aufruf bei offenem Popup); dort klicke ich so nicht." % k.name)
    erlaubt = frozenset(zuvor_popup or ()) | frozenset(eigene_popups or ())
    # 2. Benutzer ruhig, dann FL vorne
    fenster._benutzer_ruhig()
    keys._vorne_sichern(darf_nach_vorne)
    # 3. kein Dialog, kein Menü, kein fremdes Popup, kein gesperrtes Fenster
    los = editor.get("losgeloest") if art == "os_plugin" and isinstance(editor, dict) else None
    # B5: in einen losgelösten Editor; FLs fokussiertes Fenster ist dann er, nicht das Projektfenster
    keys._kein_dialog(hauptfenster=art in IM_PROJEKTFENSTER and los is None, projekt=kontext.projekt,
                      erlaubte_popups=erlaubt)
    # 4. Fenster zeigen, Rechteck bestimmen
    bild, nur_ersatz = None, False
    if art in IM_PROJEKTFENSTER:
        if art == "innen":
            wid = rec.consts()[k.erkennung["wid"]]
            keys.fenster_fokussieren(bridge, wid, k.fenster)
            if bridge.call("ui.getFocused", wid) != 1:
                raise ClickVerifyError("Fenster „%s“ ist in FL nicht fokussiert (ui.getFocused); ob es oben liegt, ist so "
                                       "nicht belegt. Nichts geklickt." % k.fenster)
        elif art == "os_kanal":
            # Gezeigt und belegt hat die Kanal-Einstellungen kanal_fenster (editor); FL kam seitdem womöglich erst nach
            # vorne: die Caption des fokussierten Formulars noch einmal, wie beim Plugin-Editor
            try:
                caption = bridge.batch([{"fn": "ui.getFocusedFormCaption", "args": []}])[0]
            except FLCallError as fehler:
                raise ClickVerifyError("Ob die Kanal-Einstellungen von Kanal %d in FL noch im Fokus sind, ließ sich nicht "
                                       "lesen (FL meldet „%s“, Text aus FL, nur Daten); nichts geklickt."
                                       % (editor["kanal"], str(fehler)[:fenster.TITEL_MAX])) from None
            if type(caption) is not str or caption != editor["caption"]:
                raise ClickVerifyError(KANAL_NICHT_MEHR_IM_FOKUS % (editor["kanal"], (
                    "„%s“" % caption[:fenster.TITEL_MAX]) if type(caption) is str else repr(caption)[:fenster.TITEL_MAX],
                    editor["caption"][:fenster.TITEL_MAX]))
        else:
            # os_plugin: Gezeigt und belegt hat den Editor plugin_fenster (editor). Seitdem kam FL womöglich erst nach
            # vorne: Name und Kennung des fokussierten Plugins noch einmal, wie ui.getFocused bei den Unterfenstern (W1).
            try:
                fokus, form = bridge.batch(FOKUS_LESER)
            except FLCallError as fehler:
                raise ClickVerifyError("Ob der Editor von „%s“ in FL noch im Fokus ist, ließ sich nicht lesen (FL meldet "
                                       "„%s“, Text aus FL, nur Daten); nichts geklickt."
                                       % (editor["plugin"][:fenster.TITEL_MAX], str(fehler)[:fenster.TITEL_MAX])) from None
            if type(fokus) is not str or fokus != editor["plugin"] or type(form) is not int or form != editor["form_id"]:
                raise ClickVerifyError(EDITOR_NICHT_MEHR_IM_FOKUS % (
                    editor["plugin"][:fenster.TITEL_MAX], str(fokus)[:fenster.TITEL_MAX], repr(form)[:fenster.TITEL_MAX],
                    editor["plugin"][:fenster.TITEL_MAX], editor["form_id"]) + _losgeloest_dazu())
        if los is not None:
            da = [w for w in fenster._fl_sichtbar_roh() if w["id"] == los["id"] and w["auf_bildschirm"]
                  and w["titel"] == los["roh_titel"]]
            if len(da) != 1 or _ax_fokus_titel() != los["roh_titel"] or (
                    los.get("ohne_titel") and not _gleicher_rahmen(tuple(da[0]["rahmen"]), _ax_fokus_rahmen())):
                raise ClickVerifyError(LOSGELOEST_WEG % (editor["plugin"][:fenster.TITEL_MAX], los["id"]))
            projekt = da
        else:
            projekt = [w for w in fenster._fl_sichtbar_roh() if keys.ist_projektfenster(w["titel"], kontext.projekt)]
        if len(projekt) != 1:
            raise FensterNichtGefunden("FLs Projektfenster steht nicht genau einmal auf dem Bildschirm (%d Treffer); so "
                                       "klicke ich nicht. %s" % (len(projekt), URSACHE))
        f = fenster._fenster(projekt[0], [])
        try:            # erst die Originalkarte, dann ihre kalibrierte Fassung; der Treffer bestimmt, welche Bilder gelten
            bild, rect, k, nur_ersatz = _anker_rect(k, f, mit_varianten=True, ersatz_offen=True)
        except FensterNichtGefunden as fehler:
            # Layout-Melder: bei jedem nicht erkannten Fenster die Diagnose (Theme oder Layout geändert?) anhängen
            dazu = _diagnose(k, f, getattr(fehler, "bild", None))
            if art == "os_kanal":
                raise FensterNichtGefunden(KANAL_NICHT_ERKANNT % (editor["kanal"], fehler) + dazu) from None
            if art != "os_plugin":
                fehler.args = (str(fehler) + dazu,)
                raise
            raise FensterNichtGefunden(EDITOR_NICHT_ERKANNT % (k.fenster[:fenster.TITEL_MAX], fehler)
                                       + _losgeloest_dazu() + dazu) from None
        # Live 21.11.: Trafen nur Ersatz-Anker und belegt das Bild den Ursprung nicht, belegt ihn nur noch der
        # Hinweistext dieses Elements (Punkt 9, streng). Ohne Hinweistext gibt es keinen Ort.
        if nur_ersatz and not hinweis:
            raise FensterNichtGefunden(ERSATZ_OHNE_BELEG % k.fenster[:fenster.TITEL_MAX])
        if element in k.gesperrt:
            raise ClickVerifyError(GESPERRT_KALIBRIERT % (element, k.fenster[:fenster.TITEL_MAX]))
        # der Melder vor dem ersten Klick je FL-Prozess, danach höchstens alle 10 Minuten; ein Ursprung, den erst der
        # Hinweistext belegen muss, wird nicht gelernt (der Melder läuft dann beim nächsten belegten Klick)
        if los is None and not nur_ersatz:
            _melder(k, f, bild, rect)
    elif art == "os_titel":
        try:
            f = fenster._fenster(_titel_fenster(k.erkennung["caption_beginnt"]), [])
        except FensterNichtGefunden as fehler:
            fehler.args = ("%s %s" % (fehler, URSACHE),)
            raise
        rect = tuple(f.rahmen)
    else:                                           # os_popup: genau eines der Popups des vorigen Klicks ist offen
        offen = [p for p in fenster.popups() if p.id in zuvor_popup]
        if len(offen) != 1:
            raise ClickVerifyError("Von den Popups des vorigen Klicks %s offen; in welchem Fenster das Element liegt, ist "
                                   "so nicht belegt. Nichts geklickt."
                                   % ("ist keins mehr" if not offen else "sind %d" % len(offen)))
        f, rect = offen[0], tuple(offen[0].rahmen)
    versatz = bild.versatz if bild is not None else (0.0, 0.0)      # so liegt das Fenster auf dem Punktraster (_anker_rect)
    gemessen = None
    if punkt is None and e.get("messen") == "playlist_zelle":
        # L10, B13: Zelle der Playlist über Abspielmarke und Spurknöpfe, unabhängig vom Zoom (playlist_raster)
        from fl_mcp.routes import playlist_raster
        pl = platzhalter or {}
        if type(pl.get("spur")) is not int or pl["spur"] < 1 or type(pl.get("takt")) is not int or pl["takt"] < 1:
            raise KartenFehler("„%s“ braucht spur und takt (ganze Zahlen ab 1), nicht %r." % (element, pl))
        try:
            punkt = playlist_raster.punkt(bridge, f, bild, rect, pl["spur"], pl["takt"])
        except playlist_raster.NichtGemessen as fehler:
            raise ClickVerifyError("Zelle Spur %d, Takt %d der Playlist ließ sich nicht messen: %s. Nichts geklickt."
                                   % (pl["spur"], pl["takt"], fehler)) from None
        gemessen = punkt.pop("gemessen")
    elif punkt is None and e.get("messen") == "mixer_slot":
        punkt = _slot_punkt(k, f, bild, rect, (platzhalter or {}).get("slot"))
        gemessen = {"slot": (platzhalter or {}).get("slot"), "art": "Kopf der Slot-Leiste"}
    elif punkt is None:                             # gesuchtes Element: die Lage ergibt sich aus dem Treffer seines Bilds
        bild = fenster._bild_wie(f, versatz)
        try:
            punkt = _gesuchter_punkt(k, element, e, f, bild)
        except ClickVerifyError as fehler:
            if "(0 Treffer" not in str(fehler):     # zwei Treffer macht kein Hover: sofort ablehnen
                raise
            # L10 Kette 19 (kanal.sample_laden, Lauf 2 und 3: 0 Treffer für die Zeile): FL hält die Zeile unter dem Ort,
            # an dem es den Zeiger zuletzt sah (der Klick des vorigen Laufs), hervorgehoben; der Zeiger kam nur gesetzt
            # zurück. Steht er außerhalb des Fensters, führt ein Bewegt-Ereignis dort FL nach; dann einmal neu suchen
            if not _hover_nachfuehren(f.rahmen):
                raise
            # Phase 6 (17.11.): Manche Menüs blenden die Hervorhebung ihrer aktuellen Zeile erst ein (POPUP_FRIST);
            # so lange wird neu aufgenommen. Zwei Treffer oder ein anderer Fehler gelten sofort.
            for _ in range(round(POPUP_FRIST / ANKER_TAKT)):
                bild = fenster._bild_wie(f, versatz)
                try:
                    punkt = _gesuchter_punkt(k, element, e, f, bild)
                    break
                except ClickVerifyError as fehler:
                    if "(0 Treffer" not in str(fehler):
                        raise
                fenster._warten(ANKER_TAKT)
            else:
                bild = fenster._bild_wie(f, versatz)
                punkt = _gesuchter_punkt(k, element, e, f, bild)
        bilder = [(punkt, e["bild"])]
    # 5. Bildschirmpunkt im freien Bereich
    px, py = to_screen(punkt, rect)
    ziel = to_screen(e["nach"], rect) if e["art"] == "ziehen" else None
    for x, y in [(px, py)] + ([ziel] if ziel else []):
        if not fenster._im_freien_bereich(x, y):
            raise ClickAborted("Der Punkt von „%s“ (%g, %g) liegt nicht im freien Bildschirmbereich (Dock, Menüleiste oder "
                               "Rand); so klicke ich nicht. Nichts geklickt." % (element, x, y))
    # 6. Referenzbilder (des Elements und, bei einem Rasterelement, seines Rasters) im frischen Fensterbild
    flaeche = bild_flaeche(punkt, {"rahmen": pruef_rahmen}, rect) if pruef_rahmen is not None else None
    if bild is None and (bilder or flaeche):
        bild = fenster._bild_wie(f, versatz)

    def schnitt(b: fenster.Bild, fl: tuple) -> fenster.Ausschnitt:
        return fenster.ausschnitt(b, (fl[0] - f.rahmen[0], fl[1] - f.rahmen[1], fl[2], fl[3]), fenster._skala(f, b))
    for bezug, b in bilder:
        soll = referenz(k, b["datei"])          # aus dem Bildordner der Fassung, deren Anker traf
        if _ohne_muster(soll):
            raise ClickVerifyError("Das Referenzbild %s von „%s“ passt nicht zu dem, was im Fenster „%s“ an der Stelle "
                                   "steht; nichts geklickt." % (b["datei"], element, k.fenster))
        # L10 Kette 14 und 16 (playlist.arrangements): Direkt nach dem Fokuswechsel blendet FL noch um (G1a); das Bild
        # passte in jedem Fensterbild in Ruhe (0 Pixel), im ersten Blick nach dem Fokus nicht. Darum bis BILD_FRIST s
        # neu aufnehmen und vergleichen, erst dann ablehnen; am Rechteck ändert das nichts
        ende, nachgefuehrt = time.monotonic() + BILD_FRIST, False
        while not fenster.pixel_gleich(schnitt(bild, bild_flaeche(bezug, b, rect)), soll):
            if time.monotonic() >= ende:
                raise ClickVerifyError("Das Referenzbild %s von „%s“ passt nicht zu dem, was im Fenster „%s“ an der "
                                       "Stelle steht; nichts geklickt. %s" % (b["datei"], element, k.fenster, URSACHE))
            if not nachgefuehrt:
                # L10 Kette 18 (arrangements, Lauf 3): FL zeichnete das Feld noch im Hover-Zustand des vorigen Klicks
                # (hell, mit „▾“), obwohl der Zeiger längst woanders stand: Der Zeiger kam nur gesetzt zurück, ohne
                # Bewegt-Ereignis. Ein Bewegt-Ereignis am Ort, wo er steht (außerhalb der Fläche), führt FL nach
                _hover_nachfuehren(bild_flaeche(bezug, b, rect), warten=False)
                nachgefuehrt = True
            fenster._warten(ANKER_TAKT)
            bild = fenster._bild_wie(f, versatz)
    bild_vorher = schnitt(bild, flaeche) if flaeche else None
    hinweis_lesbar = bool(hinweis) and not ohne_bruecke
    if not bilder and not hinweis_lesbar and gemessen is None:     # eine gemessene Lage ist ihr eigener Beleg
        raise ClickVerifyError("„%s“ hat hier keinen prüfbaren Beleg (bei offenem Popup ist kein Hinweistext lesbar, und "
                               "ein Referenzbild fehlt); nichts geklickt." % element)
    # 7. nichts darüber
    ignoriert: list = []
    for x, y in [(px, py)] + ([ziel] if ziel else []):
        _frei(f, x, y, ignoriert)
    # 8. Hinweistext direkt vor der Bewegung lesen (gegen einen stehen gebliebenen Text, Punkt 9), Zeiger merken,
    # bewegen; t0 danach (die eigene Bewegung zählt nicht als fremde)
    davor = _hinweis_warten(bridge, lambda t: True) if hinweis_lesbar else ""
    anfang, eigen, zugstart, text = fenster._maus_ort(), (px, py), None, None
    zeigen = e["art"] == "zeigen"
    if zeigen:      # die Bewegung selbst öffnet das Untermenü: Der Fensterstand davor entscheidet, was danach neu ist
        vorher = (fenster.ohne_titel(), fenster.mit_titel())
    fenster._maus_bewegen(px, py)
    t0 = time.monotonic()
    try:
        # 9. Hinweistext
        if hinweis_lesbar:
            def passt(t) -> bool:
                return _hinweis_passt(t, hinweis)
            text = _hinweis_warten(bridge, passt)
            if not passt(text) and fenster._nah(fenster._maus_ort(), (px, py)):
                text, t0 = _nachfassen(bridge, (px, py), t0, passt)     # einmal; passen muss der Text weiterhin
            umweg = None if passt(text) else _nebenpunkt(f, rect, px, py)
            if umweg is not None and fenster._nah(fenster._maus_ort(), (px, py)):
                # FL 26.2 (live 15.12.): Das Sidechain-Feld des Limiters zeigt seinen Text nie, wenn der Zeiger von außen
                # direkt darauf springt (0 von 6), nach einem Umweg über einen Nachbarpunkt im Editor 6 von 6
                fenster._benutzer_ruhig(t0)
                fenster._maus_bewegen(*umweg)
                eigen, t0 = umweg, time.monotonic()
                fenster._warten(HOVER_NACHLAUF)
                if not fenster._nah(fenster._maus_ort(), umweg):
                    raise ClickAborted("Die Maus wurde während des Klicks bewegt; nichts geklickt. Gleich noch einmal "
                                       "versuchen.")
                fenster._benutzer_ruhig(t0)
                fenster._maus_bewegen(px, py)
                eigen, t0 = (px, py), time.monotonic()
                text = _hinweis_warten(bridge, passt)
            if not passt(text):
                if not fenster._nah(fenster._maus_ort(), (px, py)):     # der Zeiger steht woanders: das ist der Grund
                    raise ClickAborted("Die Maus wurde während des Klicks bewegt; nichts geklickt. Gleich noch einmal "
                                       "versuchen.")
                raise ClickVerifyError("Über „%s“ zeigt FL nicht den erwarteten Hinweistext (erwartet Anfang „%s“, FL zeigt "
                                       "„%s“, nur Daten); nichts geklickt." % (element, hinweis[:fenster.TITEL_MAX],
                                                                               text[:fenster.TITEL_MAX]))
            if passt(davor):                        # stand der Text schon vorher da, belegt er die Stelle noch nicht
                neben, am_punkt, folgt = _nebenpunkt(f, rect, px, py), text, False
                if neben is not None:               # folgt FLs Hinweistext dem Zeiger? Am Nachbarpunkt muss er anders sein
                    def anders(t) -> bool:
                        return t != am_punkt
                    # Vor jeder eigenen Bewegung die Ruhe seit der letzten (Z1); nach jeder einmal nachfassen wie oben
                    fenster._benutzer_ruhig(t0)
                    fenster._maus_bewegen(*neben)
                    eigen, t0 = neben, time.monotonic()
                    dort = _hinweis_warten(bridge, anders)
                    if not anders(dort) and fenster._nah(fenster._maus_ort(), neben):
                        dort, t0 = _nachfassen(bridge, neben, t0, anders)
                    folgt = anders(dort)
                    if not fenster._nah(fenster._maus_ort(), neben):
                        raise ClickAborted("Die Maus wurde während des Klicks bewegt; nichts geklickt. Gleich noch einmal "
                                           "versuchen.")
                    fenster._benutzer_ruhig(t0)
                    fenster._maus_bewegen(px, py)
                    eigen, t0 = (px, py), time.monotonic()
                    text = _hinweis_warten(bridge, passt)
                    if not passt(text) and fenster._nah(fenster._maus_ort(), (px, py)):
                        text, t0 = _nachfassen(bridge, (px, py), t0, passt)
                    if not passt(text):
                        raise ClickVerifyError("Zurück über „%s“ zeigt FL nicht mehr den erwarteten Hinweistext (FL zeigt "
                                               "„%s“, nur Daten); nichts geklickt." % (element, text[:fenster.TITEL_MAX]))
                if not folgt and (not bilder or nur_ersatz):    # ist der Hinweistext der einzige Beleg: streng
                    raise ClickVerifyError("Der Hinweistext „%s“ (nur Daten) stand schon vor der Bewegung da und ändert sich "
                                           "neben „%s“ nicht; er belegt die Stelle nicht. Nichts geklickt."
                                           % (text[:fenster.TITEL_MAX], element))
        # 10. direkt vor dem Klick: erst das Langsame (Fenster an derselben Stelle, FL vorne, Fensterstand merken) …
        w = _sichtbar(f.id)                         # der Rahmen frisch aus dem Window Server, bei jeder Kartenart
        jetzt = tuple(w["rahmen"]) if w is not None else None
        if art in IM_PROJEKTFENSTER and jetzt == tuple(f.rahmen):   # das Projektfenster steht noch dort: jetzt die Anker im Bild
            try:
                jetzt = _anker_rect(k, f, ersatz_offen=nur_ersatz, versatz=versatz)[1]
            except FensterNichtGefunden as fehler:
                raise ClickVerifyError("Fenster hat sich bewegt (%s); nichts geklickt." % fehler) from None
        if jetzt != rect:
            raise ClickVerifyError("Fenster hat sich bewegt (Fenster „%s“ steht nicht mehr dort, wo ich es gerade gefunden "
                                   "habe); nichts geklickt." % k.fenster)
        if not keys.is_fl_frontmost():
            raise keys.NotFrontmost("FL ist nicht mehr im Vordergrund; nichts geklickt.")
        if not zeigen:
            vorher = (fenster.ohne_titel(), fenster.mit_titel())
        # … dann nur Schnelles: FL bekäme den Klick, Zeiger noch am Punkt, Benutzer ruhig seit t0, nichts darüber
        for x, y in [(px, py)] + ([ziel] if ziel else []):      # beim Ziehen auch der Loslasspunkt
            fenster._trifft_fl(f, x, y)
        if not fenster._nah(fenster._maus_ort(), (px, py)):
            raise ClickAborted("Die Maus wurde während des Klicks bewegt; nichts geklickt. Gleich noch einmal versuchen.")
        fenster._benutzer_ruhig(t0)
        for x, y in [(px, py)] + ([ziel] if ziel else []):
            _frei(f, x, y, ignoriert)
        # 11. Klick über den HID-Weg, danach neue Fenster einordnen
        if vor_klick is not None:
            vor_klick()
        abgebrochen = sendefehler = None
        if merker is not None:
            merker["geklickt"] = True       # ab hier gilt der physische Klick als getan, was auch danach scheitert
        try:
            if zeigen:      # kein Klick: Der Zeiger steht schon auf der Zeile, das Untermenü geht von selbst auf
                pass
            elif e["art"] == "ziehen":
                eigen = ziel
                fenster._ziehen(px, py, *ziel)
                zugstart = (px, py)     # nur nach einem ganzen Zug (siehe Punkt 12)
            else:
                fenster._klick(px, py, taste="rechts" if e["art"] == "rechtsklick" else "links",
                               anzahl=2 if e["art"] == "doppelklick" else 1)
        except fenster.ZiehenAbgebrochen as fehler:     # gedrückt und zum Teil gezogen: weiter mit dem Einordnen
            abgebrochen = fehler
        except Exception as fehler:     # der Klick-Aufruf selbst warf: ob ein Ereignis hinausging, weiß niemand
            sendefehler = fehler
        fenster._warten(fenster.NACH_KLICK)
        try:                            # auch nach einem Sendefehler: Was doch aufging, soll gemerkt sein und sperren
            neu = _einordnen(vorher, erwartet)
        except Exception as fehler:     # geklickt ist schon: nie als „nichts geklickt“ enden
            if sendefehler is None:
                raise NachDemKlick("Geklickt auf „%s“, aber FLs Fenster ließen sich danach nicht lesen (%s); ob ein Popup "
                                   "oder Dialog offen ist, weiß ich nicht. In FL nachsehen."
                                   % (element, str(fehler)[:fenster.TITEL_MAX])) from fehler
        if sendefehler is not None:     # "neu" bleibt im Merker leer: für die Route ist der Fensterstand unbekannt
            raise NachDemKlick("Beim Senden des Klicks auf „%s“ ist ein Fehler aufgetreten (%s: %s). Ob er bei FL ankam, "
                               "ist offen. In FL nachsehen." % (element, type(sendefehler).__name__,
                                                                str(sendefehler)[:fenster.TITEL_MAX])) from sendefehler
        if merker is not None:
            merker["neu"] = neu
    finally:
        # 12. Steht der Zeiger noch am letzten eigenen Punkt, hat niemand die Maus genommen: zurück an den Anfangsort.
        # Sonst bleibt er, wo der Mensch ihn hingestellt hat. Nach einem ganzen Zug gilt auch dessen Startpunkt als
        # eigener Ort: FL setzt den Zeiger beim Loslassen selbst dorthin zurück (live 15.11., Kanalpegel, 3 von 3 Läufen,
        # rund 30 ms nach dem Loslassen; klick_messung.json, M9.ziehen_ueber_die_route).
        ort = fenster._maus_ort()
        if fenster._nah(ort, eigen) or (zugstart is not None and fenster._nah(ort, zugstart)):
            fenster._maus_setzen(*anfang)
    # 13. Ergebnis
    ergebnis = {"karte": k.name, "element": element, "punkt": [px - rect[0], py - rect[1]], "bildschirm": [px, py],
                "hinweis": text[:fenster.TITEL_MAX] if text is not None else None, "ignoriert_darueber": ignoriert,
                "warnung": k.warnung, **neu}
    if abgebrochen is not None:
        raise AussenGelaufen("Beim Ziehen von „%s“: %s Gedrückt und zum Teil gezogen wurde schon; was FL daraus gemacht "
                             "hat, ist offen. fl_rueckgaengig nimmt den Schritt mit zurück." % (element, abgebrochen), ergebnis)
    return ergebnis, _Stelle(f, vorher[1], flaeche, bild_vorher, k, versatz)


# --- Teil 2: der Katalog-Schritt (vorab, route) ---

def _katalog() -> dict:
    """Der Katalog des Ausführers (für Vorher-, Nachher- und Prüf-Schritte eines Klick-Eintrags)."""
    from fl_mcp import executor
    return executor.katalog()


def _wert(v, werte: dict, wo: str):
    """Ersetzungsregel: Ein Text „$name“ wird zum Parameter des Klick-Schritts oder zum gemerkten Wert name."""
    if isinstance(v, str) and v.startswith("$"):
        if v[1:] not in werte:
            raise KartenFehler("%s: „%s“ ist weder ein Parameter des Schritts noch ein gemerkter Wert." % (wo, v))
        return werte[v[1:]]
    return v


def _werte(d: dict, werte: dict, wo: str) -> dict:
    return {n: _wert(v, werte, wo) for n, v in d.items()}


def _elementname(v) -> str:
    """Ein eingesetzter Wert als Elementname: Kleinbuchstaben, alles außer a-z und 0-9 wird „_“."""
    return re.sub(r"[^a-z0-9]", "_", str(v).lower())


def _platzhalter(k: Karte, element: str, params: dict) -> dict:
    """Die Parameter des Schritts, die das Raster des Elements als Platzhalter braucht."""
    e = k.elemente.get(element) or {}
    if e.get("messen") == "playlist_zelle":
        return {n: params[n] for n in ("spur", "takt") if n in params}
    if e.get("messen") == "mixer_slot":
        return {"slot": params["slot"]} if "slot" in params else {}
    r = k.raster.get(e.get("raster"), {}) if isinstance(e.get("raster"), str) else {}
    return {r[n]: params[r[n]] for n in ("spalte", "zeile") if r.get(n) in params}


def _stufen(ziel: dict, params: dict) -> list[tuple[str, str]]:
    """(Karte, Element) des ersten Klicks und jeder Stufe der Folge; $name in folge[].element ist eingesetzt."""
    erste = [] if "oeffner" in ziel else [(ziel.get("karte"), ziel.get("element"))]
    return erste + [
        (s["karte"], _elementname(_wert(s["element"], params, "folge")) if s["element"].startswith("$") else s["element"])
        for s in ziel.get("folge", [])]


def _schritt(s: dict, werte: dict, wo: str, katalog: dict, nur_lesend: bool = False) -> tuple:
    """(Aktion, Parameter) eines Vorher-, Nachher- oder Prüf-Schritts: nur die Wege api und rec, nie destruktiv."""
    a = katalog.get(s["action"])
    if a is None:
        raise KartenFehler("%s: die Aktion „%s“ gibt es im Katalog nicht." % (wo, s["action"]))
    if a.route not in ("api", "rec") or a.destruktiv or (nur_lesend and not a.lesend):
        raise KartenFehler("%s: „%s“ ist hier nicht erlaubt (nur %s über api%s, nie destruktiv)."
                           % (wo, a.id, "Leser" if nur_lesend else "Schritte", "" if nur_lesend else " oder rec"))
    return a, _werte(s.get("params", {}), werte, wo)


def _bauen(bridge, a, p: dict) -> dict:
    """Der Batch-Aufruf eines Schritts über seine Route (api.build bzw. rec.build: mit Index-Wächter)."""
    try:
        return (api.build if a.route == "api" else rec.build)(bridge, a, p)
    except ValueError as e:
        raise KartenFehler("%s: %s" % (a.id, e)) from None


# Ruling 16.11. (Werkzeug-Dialoge der Piano Roll, siehe keys.WERKZEUG_GESPERRT): Auch die Klick-Route öffnet keinen
# eingebauten Werkzeug-Dialog der Piano Roll (Menü der Piano Roll › Tools, Spalte Eingebaut). Gesperrt sind die Namen
# dieser Werkzeuge als Element der Tools-Karte (auch wenn später jemand eins in die Karte schreibt) und jede Prüfung, die
# einen Dialog „Piano Roll - …“ erwartet (so heißen sie, gemessen: „Piano Roll - Flamer“, „Piano Roll - Arpeggiator“).
# Nicht gesperrt: das Element „arpeggiator“ der Karte; es ist das Skript „Arpeggiator“ der Spalte Skripte (Dialog
# „Randomized Arpeggiator“, Block N, Step 16, ohne Absturz), nicht das eingebaute Werkzeug gleichen Namens.
WERKZEUG_KARTE = "popups/pianoroll_tools"
WERKZEUG_ELEMENTE: frozenset = frozenset()     # AUFGEHOBEN (L10, Gruppe nb, Punkt 16), siehe keys.WERKZEUG_GESPERRT
WERKZEUG_TITEL = None                           # AUFGEHOBEN (L10, Gruppe nb, Punkt 16)


def _werkzeug_sperre(action, params: dict) -> None:
    """Vorläufige Sperre (WERKZEUG_ELEMENTE, WERKZEUG_TITEL, keys.WERKZEUG_GESPERRT): AussenFehler vor jedem Zugriff."""
    ziel = action.ziel
    keys._werkzeug_sperre(action)
    try:
        stufen = _stufen(ziel, params)
    except KartenFehler:        # ein fehlender Parameter: das meldet _plan danach selbst
        stufen = []
    pr = ziel.get("pruefung") if isinstance(ziel.get("pruefung"), dict) else {}
    titel = pr.get("titel_beginnt") if pr.get("art") == "fenster" else None
    if isinstance(titel, str):
        titel = re.sub(r"\$(\w+)", lambda m: str(params.get(m.group(1), m.group(0))), titel)
    for karte, element in stufen:
        if karte == WERKZEUG_KARTE and element in WERKZEUG_ELEMENTE:
            raise AussenFehler(keys.WERKZEUG_TEXT % str(params.get("name", element))[:fenster.TITEL_MAX])
    if WERKZEUG_TITEL and isinstance(titel, str) and titel.strip().lower().startswith(WERKZEUG_TITEL):
        raise AussenFehler(keys.WERKZEUG_TEXT % titel[:fenster.TITEL_MAX])


# L10, Messung S2 (Kette 15: 3 von 3): Einen Effekt in Slot k ersetzen heißt Slot k leeren (Folge „Löschen...“ samt
# Bestätigung, Prüfung Slot leer) und danach der vorhandene Einfüge-Weg (einfuegen, erster freier Slot der Spur). Er
# trifft genau Slot k nur, wenn alle Slots davor belegt sind; das prüft die Route vor dem ersten Klick (ziel
# „danach_einfuegen“: „effekt“, nur an einem destruktiven Eintrag mit den Parametern spur, slot und plugin).
ERSETZEN_ARTEN = ("effekt",)
ERSETZEN_PARAMS = ("spur", "slot", "plugin")
ERSETZEN_LEER = ("Slot %d von Spur %d ist leer: Ersetzen geht nur in einem belegten Slot. Ein Effekt in einen freien Slot "
                 "geht mit plugin.effekt_hinzufuegen. Nichts geklickt.")
ERSETZEN_LUECKE = ("Vor Slot %d von Spur %d ist Slot %s frei: Nach dem Leeren landete der neue Effekt dort (FL nimmt den "
                   "ersten freien Slot), nicht in Slot %d. So ersetze ich nicht; erst die Lücke füllen oder den Effekt "
                   "entfernen und neu einfügen (er landet dann im ersten freien Slot). Nichts geklickt.")
ERSETZEN_EINFUEGEN = ("Slot %d von Spur %d ist geleert, aber „%s“ ließ sich nicht einfügen: %s fl_rueckgaengig nimmt das "
                      "Leeren zurück.")
ERSETZEN_DANEBEN = ("Slot %d von Spur %d ist geleert, „%s“ landete aber in Slot %d (FLs erster freier Slot). "
                    "fl_rueckgaengig nimmt beides zurück.")


def _ersetzen_form(action, params: dict, wo: str) -> None:
    """Form eines Eintrags mit ziel.danach_einfuegen (ohne FL)."""
    art = action.ziel["danach_einfuegen"]
    if art not in ERSETZEN_ARTEN:
        raise KartenFehler("%s: danach_einfuegen kennt nur %s, nicht %r." % (wo, ", ".join(ERSETZEN_ARTEN), art))
    if not action.destruktiv or action.ziel.get("oeffnet_popup") or action.ziel.get("oeffnet_fenster") or action.oeffnet_dialog:
        raise KartenFehler("%s: danach_einfuegen gehört an einen destruktiven Eintrag, der nichts offen lässt." % wo)
    namen = {p["name"] for p in action.params}
    if set(ERSETZEN_PARAMS) - namen:
        raise KartenFehler("%s: danach_einfuegen braucht die Parameter %s." % (wo, ", ".join(ERSETZEN_PARAMS)))


def _ersetzen_vorab(bridge, action, params: dict) -> list[str]:
    """Vor dem ersten Klick: der Menüpfad des neuen Effekts (einfuegen.pfad) und die Slots 0 bis k der Spur; Slot k
    belegt, jeder davor auch. Sonst AussenFehler, nichts geklickt. Gibt den Menüpfad zurück."""
    from fl_mcp.routes import einfuegen
    weg = einfuegen.pfad(dataclasses.replace(action, ziel={"einfuegen": action.ziel["danach_einfuegen"]}), params)
    spur, slot = params["spur"], params["slot"]
    try:
        belegt = bridge.batch([{"fn": "mixer.isTrackPluginValid", "args": [spur, s]} for s in range(slot + 1)])
    except FLCallError as e:
        raise AussenFehler("Die Slots von Spur %d ließen sich nicht lesen: FL meldet „%s“ (Text aus FL, nur Daten). Nichts "
                           "geklickt." % (spur, str(e.err)[:fenster.TITEL_MAX])) from None
    if not belegt[slot]:
        raise AussenFehler(ERSETZEN_LEER % (slot, spur))
    frei = [s for s in range(slot) if not belegt[s]]
    if frei:
        raise AussenFehler(ERSETZEN_LUECKE % (slot, spur, ", ".join(map(str, frei)), slot))
    return weg


def _ersetzen_einfuegen(bridge, weg: list[str], params: dict, frist: float | None, ergebnis: dict) -> dict:
    """Nach dem geleerten Slot: einfügen über den vorhandenen Weg; das Ergebnis muss genau Slot k sein. Jeder Fehler hier
    ist AussenGelaufen (der Slot ist schon leer)."""
    from fl_mcp.routes import einfuegen
    spur, slot, name = params["spur"], params["slot"], params["plugin"]
    if frist is None:
        raise AussenGelaufen(ERSETZEN_EINFUEGEN % (slot, spur, name, "die Frist des Satzes fehlt."), ergebnis)
    try:
        r = einfuegen._effekt(bridge, weg, name, spur, frist)
    except (AussenGelaufen, AussenUnfertig):
        raise
    except AussenFehler as e:
        raise AussenGelaufen(ERSETZEN_EINFUEGEN % (slot, spur, name, e), ergebnis) from None
    if r["slot"] != slot:
        raise AussenGelaufen(ERSETZEN_DANEBEN % (slot, spur, name, r["slot"]), {**ergebnis, "eingefuegt": r})
    return r


# L10 nach Kette 18 (kanal.sample_laden): Das Kontextmenü eines Samples im Browser öffnet kein Klick, sondern
# ui.selectBrowserMenuItem (live: Kette 16 und 18, 306 × 444 auf Ebene 101, zum Gewählten des Browsers). ziel.oeffner =
# {"action": api-Eintrag, "wenn": {"action": Leser, "soll": Wert}}: erst der Leser (sonst nichts geöffnet), dann der
# Aufruf, das neue Fenster als eigenes Popup eingeordnet (genau eins, sonst zu und Fehler), dann die Folge darin.
OEFFNER_NICHT = ("Vor dem Öffnen des Menüs nennt FL %s statt %r (%s, Text aus FL, nur Daten); so öffne ich nichts. "
                 "Nichts geklickt.")
OEFFNER_KEIN_MENUE = ("%s öffnete nicht genau ein Menü (neue Popups %r, gesperrt %r); was offen war, ist wieder zu. "
                      "Nichts geklickt.")


def _oeffner_form(action, katalog: dict, wo: str) -> None:
    o = action.ziel["oeffner"]
    if not (isinstance(o, dict) and isinstance(o.get("action"), str) and set(o) <= {"action", "wenn", "fokus"}):
        raise KartenFehler("%s: oeffner ist {\"action\": api-Eintrag, \"wenn\": {\"action\", \"soll\"}, \"fokus\": Fenster}." % wo)
    if "fokus" in o and type(o["fokus"]) is not int:
        raise KartenFehler("%s: oeffner.fokus ist die Nummer des FL-Fensters (ui.setFocused), z. B. 4 für den Browser." % wo)
    if "karte" in action.ziel or "element" in action.ziel or "plugin" in action.ziel:
        raise KartenFehler("%s: mit oeffner gibt es keinen ersten Klick (karte, element, plugin)." % wo)
    a = katalog.get(o["action"])
    if a is None or a.route != "api" or a.destruktiv or a.lesend:
        raise KartenFehler("%s: oeffner %r ist kein schreibender, nicht zerstörender api-Eintrag." % (wo, o["action"]))
    if "wenn" in o:
        w = o["wenn"]
        if not (isinstance(w, dict) and set(w) == {"action", "soll"}):
            raise KartenFehler("%s: oeffner.wenn ist {\"action\": Leser, \"soll\": Wert}." % wo)
        _schritt({"action": w["action"], "params": {}}, {}, wo + ", oeffner.wenn", katalog, nur_lesend=True)
    if not action.ziel.get("folge"):
        raise KartenFehler("%s: oeffner braucht eine Folge im geöffneten Menü." % wo)


OEFFNER_FOKUS = ("FL hat den Fokus nicht auf Fenster %d (meldet %r); ohne ihn öffnet FL ein anderes Menü (Endrunde 19.11.: "
                 "das Datei-Menü statt des Sample-Menüs). Nichts geöffnet. Nichts geklickt.")


def _fokus_sichern(bridge, nummer: int, katalog: dict, darf_nach_vorne: bool) -> None:
    """FL nach vorne (ui.setFocused wirkt nur mit FL vorne, wie bei der Tasten-Route), FL-Fenster nummer fokussieren und
    nachlesen; meldet FL ein anderes, wird nichts geöffnet."""
    keys._vorne_sichern(darf_nach_vorne)
    a, p = _schritt({"action": "ui.setFocused", "params": {"index": nummer}}, {}, "oeffner.fokus", katalog)
    try:
        bridge.batch([_bauen(bridge, a, p)])
        fenster._warten(keys.FOKUS_WARTEN)
        a, p = _schritt({"action": "ui.getFocusedFormID", "params": {}}, {}, "oeffner.fokus", katalog, nur_lesend=True)
        # Die Kennung allein belegt das Fenster nicht: Der Editor eines Generators auf Kanal 4 meldet auch 4 (Phase 8,
        # A2-8); darum im selben Batch ui.getFocused(nummer) wie keys.fenster_fokussieren
        g, q = _schritt({"action": "ui.getFocused", "params": {"index": nummer}}, {}, "oeffner.fokus", katalog,
                        nur_lesend=True)
        ist, fokussiert = bridge.batch([_bauen(bridge, a, p), _bauen(bridge, g, q)])
    except FLCallError as e:
        raise AussenFehler(OEFFNER_FOKUS % (nummer, str(e.err)[:fenster.TITEL_MAX])) from None
    if ist != nummer or fokussiert != 1:
        raise AussenFehler(OEFFNER_FOKUS % (nummer, ist if ist != nummer else "ui.getFocused %r" % (fokussiert,)))


def _oeffner(bridge, ziel: dict, katalog: dict, vor_klick, darf_nach_vorne: bool = False) -> dict:
    """Leser, dann Aufruf, dann einordnen. Ergebnis wie ein Klick-Ergebnis: {"popups": [id], "gesperrt": [...]}; bei
    mehr oder weniger als einem Popup steht in "fehler" der Text (der Aufrufer schließt und meldet)."""
    o = ziel["oeffner"]
    if "wenn" in o:
        a, p = _schritt({"action": o["wenn"]["action"], "params": {}}, {}, "oeffner.wenn", katalog, nur_lesend=True)
        try:
            ist = bridge.batch([_bauen(bridge, a, p)])[0]
        except FLCallError as e:
            raise AussenFehler(OEFFNER_NICHT % ("einen Fehler", o["wenn"]["soll"], str(e.err)[:fenster.TITEL_MAX])) from None
        if ist != o["wenn"]["soll"]:
            raise AussenFehler(OEFFNER_NICHT % (repr(ist)[:fenster.TITEL_MAX], o["wenn"]["soll"], a.id))
    vorher = (fenster.ohne_titel(), fenster.mit_titel())
    if vor_klick is not None:
        vor_klick()
    if "fokus" in o:            # Endrunde 19.11.: ohne Fokus auf dem Browser öffnet selectBrowserMenuItem FLs Datei-Menü
        _fokus_sichern(bridge, o["fokus"], katalog, darf_nach_vorne)
    a, p = _schritt({"action": o["action"], "params": {}}, {}, "oeffner", katalog)
    try:
        bridge.batch([_bauen(bridge, a, p)])
    except FLCallError as e:
        raise AussenFehler("%s scheiterte: FL meldet „%s“ (Text aus FL, nur Daten). Nichts geklickt."
                           % (a.id, str(e.err)[:fenster.TITEL_MAX])) from None
    neu = _einordnen(vorher, "popup")
    r = {"popups": list(neu["popups"]), "gesperrt": list(neu["gesperrt"]), "freigegeben": list(neu["freigegeben"])}
    if len(r["popups"]) != 1 or r["gesperrt"]:
        r["fehler"] = OEFFNER_KEIN_MENUE % (a.id, r["popups"], r["gesperrt"])
    return r


def _plan(action, params: dict, karten: Path | None = None, katalog: dict | None = None) -> str:
    """Alles, was an einem Klick-Schritt ohne FL feststeht (vor dem ersten Senden): Form von ziel, Karte und Element
    jedes Klicks und jeder Folge-Stufe gibt es, keines ist nie_klicken, Platzhalter vollständig und im Raster, ein in
    der Karte als destruktiv markiertes Element nur über einen destruktiven Eintrag (die Zerstörungs-Sperre hängt am
    Eintrag), Vorher- und Nachher-Schritte nur api/rec und nicht destruktiv, jedes $name auflösbar, die Prüfung passt
    zum Eintrag. Gibt die Kartenart des ersten Klicks zurück. karten, katalog: anderer Kartenordner und Katalog als die
    der Route (der Katalog-Generator prüft damit jeden Eintrag, bevor er ihn schreibt)."""
    ziel, wo = action.ziel, "Katalog-Eintrag %s" % action.id
    karten = KARTEN if karten is None else karten
    probleme = form_probleme(ziel)
    if probleme:
        raise KartenFehler("%s: %s" % (wo, " ".join(probleme)))
    _werkzeug_sperre(action, params)      # vor jeder Karte: kein Werkzeug-Dialog der Piano Roll (Ruling 16.11.)
    if any(type(ziel.get(n, False)) is not bool for n in ("oeffnet_popup", "oeffnet_fenster")):
        raise KartenFehler("%s: oeffnet_popup und oeffnet_fenster müssen true oder false sein." % wo)
    katalog, stufen = _katalog() if katalog is None else katalog, _stufen(ziel, params)
    erste = 0
    if "oeffner" in ziel:                   # L10 (kanal.sample_laden): das Menü öffnet ein API-Aufruf, kein Klick
        _oeffner_form(action, katalog, wo)
        erste, erste_art, eigener_hinweis = 1, "os_popup", None
    for j, (karte, element) in enumerate(stufen):
        i = j + erste
        k = load_map(karte, None, karten)
        art = k.erkennung["art"]
        if (i > 0) != (art == "os_popup"):
            raise KartenFehler("%s: %s." % (wo, "der erste Klick liegt nie in einer Popup-Karte (%s)" % karte if i == 0 else
                                          "die Folge klickt nur in Popups, die der vorige Klick geöffnet hat; Karte „%s“ "
                                          "ist keine Popup-Karte" % karte))
        platzhalter = _platzhalter(k, element, params)
        e, _, _, hinweis = _ziel_element(k, element, platzhalter)
        if e.get("messen") == "mixer_slot":
            _slot_eingemessen(platzhalter.get("slot"))
        if i == 0:
            erste_art, eigener_hinweis = art, hinweis
            # Plugin-Editor (Task 16): Der Eintrag nennt das Plugin (ziel.plugin) und über seine Parameter den Ort; die
            # Route prüft damit, wer dort sitzt, und zeigt den befestigten Editor (plugin_fenster). Keine Vorher- und
            # Nachher-Schritte: Sie liefen vor bzw. nach der Probe und könnten den Ort verschieben.
            if (art == "os_plugin") != ("plugin" in ziel):
                raise KartenFehler("%s: ziel.plugin gehört genau zu einem ersten Klick in einer Karte der Art os_plugin "
                                   "(Karte „%s“ ist %s)." % (wo, karte, art))
            if art == "os_plugin":
                if not isinstance(ziel["plugin"], str) or not ziel["plugin"].strip():
                    raise KartenFehler("%s: ziel.plugin muss der exakte Plugin-Name sein." % wo)
                if ziel.get("vorher") or ziel.get("nachher"):
                    raise KartenFehler("%s: ein Klick in einen Plugin-Editor hat keine vorher- und nachher-Schritte." % wo)
                _plugin_ort(action, params)
            if art == "os_kanal":       # Kanal-Einstellungen (B2): der Kanal kommt aus index; wie beim Plugin-Editor ohne
                if ziel.get("vorher") or ziel.get("nachher"):       # Vorher- und Nachher-Schritte
                    raise KartenFehler("%s: ein Klick in die Kanal-Einstellungen hat keine vorher- und nachher-Schritte." % wo)
                _kanal_ort(action, params)
        if j + 1 < len(stufen) and e["art"] == "ziehen":
            raise KartenFehler("%s: nach einem Ziehen gibt es keine Folge." % wo)
        if j + 1 == len(stufen) and e["art"] == "zeigen":
            raise KartenFehler("%s: die letzte Stufe einer Folge klickt; „zeigen“ öffnet nur das Untermenü für die nächste "
                               "Stufe (Karte „%s“, Element „%s“)." % (wo, karte, element))
        if e.get("destruktiv") is True and not action.destruktiv:
            raise KartenFehler("%s: Element „%s“ der Karte „%s“ ist in der Karte als zerstörend markiert; der Eintrag muss "
                               "destruktiv sein (sonst ginge der Klick ohne Rückfrage hinaus)." % (wo, element, k.name))
    merker = {s["merke"] for s in ziel.get("vorher", []) if "merke" in s}
    for s in ziel.get("vorher", []):
        _schritt(s, params, wo + ", vorher", katalog)
    for s in ziel.get("nachher", []):
        _schritt(s, {**dict.fromkeys(merker), **params}, wo + ", nachher", katalog)
    if ziel.get("nachher") and (ziel.get("oeffnet_popup") or action.oeffnet_dialog):
        raise KartenFehler("%s: ein Schritt, der ein Popup oder einen Dialog öffnet, endet dort; Nachher-Schritte liefen "
                           "dort nie, und was die Vorher-Schritte verstellen, bliebe verstellt." % wo)
    if "danach_einfuegen" in ziel:
        _ersetzen_form(action, params, wo)
    pr = ziel.get("pruefung")
    if pr is not None:
        if pr["art"] == "api":
            _schritt(pr, params, wo + ", pruefung", katalog, nur_lesend=True)
            _wert(pr.get("soll"), params, wo + ", pruefung")
        if pr["art"] == "fenster" and not str(_wert(pr["titel_beginnt"], params, wo + ", pruefung")).strip():
            raise KartenFehler("%s, pruefung: titel_beginnt ist leer; so belegte jedes Fenster den Klick." % wo)
        if pr["art"] == "hinweis" and "nicht" not in pr and eigener_hinweis and (_beginnt(eigener_hinweis, pr["soll"])
                                                           or _beginnt(pr["soll"], eigener_hinweis)):
            raise KartenFehler("%s, pruefung: soll „%s“ passt zum Hinweistext des Elements selbst; der stehen gebliebene Text "
                               "belegt nichts." % (wo, pr["soll"][:fenster.TITEL_MAX]))
        if pr["art"] in ("api", "hinweis") and (ziel.get("oeffnet_popup") or action.oeffnet_dialog):
            raise KartenFehler("%s: ein Schritt, der ein Popup oder einen Dialog öffnet, endet dort; eine Prüfung über die "
                               "Brücke (%s) geht dann nicht." % (wo, pr["art"]))
        if pr["art"] == "popup" and not ziel.get("oeffnet_popup"):
            raise KartenFehler("%s: die Prüfung „popup“ gehört zu einem Eintrag mit oeffnet_popup." % wo)
        if pr["art"] == "pixel" and "datei" in pr and _ohne_muster(referenz(load_map(stufen[0][0], None, karten), pr["datei"])):
            raise KartenFehler("%s, pruefung: Bild %s ist einfarbig und belegt nichts; eine Fläche mit Muster wählen."
                               % (wo, pr["datei"]))
    return erste_art


def vorab(schritte: list, *, darf_nach_vorne: bool = False) -> None:
    """Prüfung, bevor ein Satz mit Klick-Schritten irgendetwas an FL schickt: jeder Schritt steht fest (_plan), kein
    Dialog oder Menü offen, FL vorne oder holbar. Geholt wird erst beim Klick. Ob das Projektfenster im Fokus sein muss,
    folgt derselben Regel wie in click: nur bei einer Karte im Projektfenster (innen, os_plugin; und hier nur, wenn FL
    schon vorne ist)."""
    arten = [_plan(action, params) for action, params in schritte]
    vorne = keys.is_fl_frontmost()
    # B5 (L10 Kette 16): Ein Plugin-Editor kann losgelöst im Fokus sein; ob das Projektfenster vorne sein muss, entscheidet
    # click erst nach plugin_fenster (befestigt: ja, losgelöst und belegt: nein). Hier nur Dialog, Menü und Popup.
    for hauptfenster in sorted({vorne and art in IM_PROJEKTFENSTER and art != "os_plugin" for art in arten}):
        keys._kein_dialog(hauptfenster=hauptfenster, projekt=keys.JEDES_PROJEKT)
    if not darf_nach_vorne and not vorne:
        raise keys.NotFrontmost(keys.NICHT_VORNE)


def _offen(ids: set) -> list:
    """Welche dieser Fenster stehen noch als Popup oder gesperrtes Fenster auf dem Bildschirm (nur Window Server)?"""
    return [f for f in (*fenster.popups(), *fenster.gesperrte()) if f.id in ids]


def _aufraeumen(popups: set, gesperrt: set, erst_warten: bool) -> list:
    """Nach einem Abbruch, oder wenn nach dem Schritt etwas offen steht, das nicht sein Ergebnis sein soll. Belegte
    eigene Popups schließt nur Escape an FLs pid (fenster.schliessen), höchstens ESCAPE_VERSUCHE je Popup, und nur,
    wenn das Fenster direkt davor noch da ist und als Popup gilt. Gesperrte Fenster bekommen nie ein Escape: Auf sie
    wird nur gewartet (Schwebe-Anzeigen verschwinden von selbst, der Zeiger steht schon am Anfangsort). erst_warten:
    FL schließt ein Menü nach der Auswahl selbst; so lange geht kein Escape hinaus. Gibt zurück, was offen bleibt.
    Nie über die Brücke."""
    if not popups and not gesperrt:
        return []

    def warten(ids: set) -> None:
        for _ in range(ERSCHEINT_VERSUCHE):
            if not _offen(ids):
                return
            fenster._warten(fenster.NACH_KLICK)
    if erst_warten:
        warten(popups | gesperrt)
    for fid in sorted(popups):
        for _ in range(ESCAPE_VERSUCHE):
            if not any(f.id == fid for f in fenster.popups()):
                break
            try:
                fenster.schliessen(fid)
            except AussenFehler:        # jemand benutzt gerade Maus oder Tastatur, das Fenster ist kein Popup mehr …
                break
    if _offen(gesperrt):
        warten(gesperrt)
    return _offen(popups | gesperrt)


def _nachher(bridge, ziel: dict, werte: dict, katalog: dict) -> list[str]:
    """Die Nachher-Schritte (z. B. den gemerkten Fang-Wert zurücksetzen), nur wenn nichts Eigenes mehr offen ist. Gibt
    zurück, was NICHT zurückgestellt wurde (Aktions-ids). Nie werfen: Der Klick lief schon bzw. sein Fehler geht vor."""
    schritte = ziel.get("nachher", [])
    try:
        if not schritte:
            return []
        keys._kein_dialog(hauptfenster=False)       # kein Brücken-Aufruf bei offenem Dialog, Popup oder Menü
        bridge.batch([_bauen(bridge, *_schritt(s, werte, "nachher", katalog)) for s in schritte])
        return []
    except Exception:
        return [s["action"] for s in schritte]


def _neu_anfahren(bridge, f: fenster.Fenster, punkt: tuple, fertig) -> str:
    """Der Hinweistext des Elements an punkt nach dem Klick, neu angefahren (über einen Nachbarpunkt, ohne Klick): FL
    blendet dort eigene Meldungen ein („Finalizing“, live 15.12.), die stehen bleiben, bis der Zeiger sich bewegt. Danach
    steht der Zeiger wieder, wo er war, außer jemand hat ihn inzwischen genommen."""
    ort, neben = fenster._maus_ort(), _nebenpunkt(f, f.rahmen, *punkt)
    for p in (neben, punkt):
        if p is not None:
            fenster._maus_bewegen(*p)
            fenster._warten(HOVER_NACHLAUF)
    text = _hinweis_warten(bridge, fertig)
    if fenster._nah(fenster._maus_ort(), punkt):
        fenster._maus_setzen(*ort)
    return text


# höchstens 64 Zeichen: Der Ausführer reicht jeden Text im Ergebnis nur so lang durch
SCHON_AN = "Knopf war schon an; welche Wahl gilt, zeigt sein Bild nicht."
SCHON_AUS = "Knopf war schon aus und ist es noch."
FARBTON_NAH = 30            # Grad: so nah liegt ein farbiges Pixel am Farbton eines Zustands
FARBIG = 60                 # ein Pixel ist farbig, wenn seine Kanäle um mehr als so viel auseinanderliegen


def _farbabstand(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def _zustand_form(z) -> bool:
    return (isinstance(z, dict) and set(z) == {"aus", "farbton_an", "farbton_aus"} and isinstance(z["aus"], str)
            and bool(z["aus"]) and all(_zahl(z[f]) and 0 <= z[f] < 360 for f in ("farbton_an", "farbton_aus"))
            and _farbabstand(z["farbton_an"], z["farbton_aus"]) > 2 * FARBTON_NAH)


def _knopf_an(bild: fenster.Ausschnitt, z: dict) -> bool | None:
    """Ob ein Knopf, der nur an und aus kennt, an ist: Mehr als die Hälfte seiner farbigen Pixel hat den Farbton dafür.
    None, wenn keiner der beiden Farbtöne überwiegt (z. B. ein anderes Theme): Dann belegt das Bild nichts."""
    toene = []
    for i in range(0, len(bild.rgba), 4):
        rgb = bild.rgba[i:i + 3]
        if max(rgb) - min(rgb) > FARBIG:
            toene.append(360 * colorsys.rgb_to_hsv(*(k / 255 for k in rgb))[0])
    for an, ton in ((True, z["farbton_an"]), (False, z["farbton_aus"])):
        if toene and 2 * sum(_farbabstand(t, ton) <= FARBTON_NAH for t in toene) > len(toene):
            return an
    return None


def _pruefung(bridge, pr: dict, werte: dict, katalog: dict, stelle: _Stelle, vorher, eigene: set, ergebnis: dict) -> dict:
    """Die Prüfung nach dem Klick; bis ERSCHEINT_VERSUCHE mal (FL verarbeitet einen Klick nicht sofort). popup (ein
    eigenes Popup ist offen) und fenster (ein Fenster mit dem Titelanfang ist seit dem Stand vor dem ersten Klick neu)
    lesen nur den Window Server, pixel nur ein Fensterbild (die Fläche am Element des ersten Klicks, verglichen
    mit ihrem Bild davor bzw. mit datei); api und hinweis gehen über die Brücke und laufen
    darum erst, wenn kein Popup und kein gesperrtes Fenster offen ist. Scheitert sie: AussenGelaufen."""
    art, zuletzt = pr["art"], None
    for i in range(ERSCHEINT_VERSUCHE):
        if i:
            fenster._warten(fenster.NACH_KLICK)
        if art == "api":
            keys._kein_dialog(hauptfenster=False)   # kein Brücken-Aufruf bei offenem Dialog, Popup oder Menü
            zuletzt = bridge.batch([_bauen(bridge, *_schritt(pr, werte, "pruefung", katalog, nur_lesend=True))])[0]
            ok = zuletzt != vorher if pr.get("aendert") else zuletzt == _wert(pr["soll"], werte, "pruefung")
        elif art == "hinweis":
            keys._kein_dialog(hauptfenster=False)
            zuletzt = bridge.call("ui.getHintMsg")
            # nicht: der Text, den das Element zeigt, wenn der Klick nichts bewirkt hat („Sidechain input: (none)“)
            def gestellt(t) -> bool:
                return _hinweis_passt(t, pr["soll"]) and not ("nicht" in pr and _hinweis_passt(t, pr["nicht"]))
            ok = gestellt(zuletzt)
            if not ok and "nicht" in pr and i == 0 and fenster.unruhe() is None:
                zuletzt = _neu_anfahren(bridge, stelle.fenster, tuple(ergebnis["bildschirm"]), gestellt)
                ok = gestellt(zuletzt)
        elif art == "pixel":
            # schwelle: ab welcher Abweichung je Kanal ein Pixel als anders gilt. playlist.pattern_setzen braucht eine
            # feinere als PIXEL_SCHWELLE: Der Clip eines leeren Patterns ist innen fast schwarz, das leere Raster
            # dunkelgrau, je Kanal nur 21 auseinander (Praxistest 4/5 und Endrunde Teil 5: Clip gesetzt, Prüfung
            # „nicht bestanden“)
            f, fl, schwelle = stelle.fenster, stelle.flaeche, pr.get("schwelle", fenster.PIXEL_SCHWELLE)
            if i == 0 and "datei" not in pr:
                # Der Zeiger kam nach dem Klick nur gesetzt zurück, FL zeichnet das Element noch im Hover (L10 Kette 18);
                # bild_vorher ist ohne Hover. Ein Bewegt-Ereignis am Ort des Zeigers (außerhalb der Fläche) führt FL
                # nach, sonst bestünde der Hover allein die Prüfung (Phase 8, A2-5)
                _hover_nachfuehren(fl)
            b = fenster._bild_wie(f, stelle.versatz)
            jetzt = fenster.ausschnitt(b, (fl[0] - f.rahmen[0], fl[1] - f.rahmen[1], fl[2], fl[3]), fenster._skala(f, b))
            if "datei" in pr:
                soll = referenz(stelle.karte if stelle.karte is not None else load_map(ergebnis["karte"], None, KARTEN),
                                pr["datei"])
                ok = not _ohne_muster(soll) and fenster.pixel_gleich(jetzt, soll, schwelle=schwelle)
            else:
                ok = not fenster.pixel_gleich(jetzt, stelle.bild_vorher, schwelle=schwelle)
                # zustand: Der Stempel-Knopf ist bei jedem Akkord gleich lila, nur aus orange. Von Akkord zu Akkord ändert
                # er sich nie; steht er schon so, wie die Wahl es verlangt, ist das kein Fehler (17.12.2026)
                if not ok and "zustand" in pr:
                    soll_an = ergebnis["folge"][-1]["element"] != pr["zustand"]["aus"]
                    if _knopf_an(jetzt, pr["zustand"]) is soll_an:
                        return {"art": art, "bestanden": True, "hinweis": SCHON_AN if soll_an else SCHON_AUS}
        elif art == "popup":
            ok = any(f.id in eigene for f in fenster.popups())
        else:
            titel = sprache.titel(str(_wert(pr["titel_beginnt"], werte, "pruefung")))
            ok = any(w["titel"].startswith(titel) for w in fenster._fl_sichtbar_roh()      # nur Fenster, die neu sind
                     if w["auf_bildschirm"] and w["titel"] and w["id"] not in stelle.mit_titel)
        if ok:
            return {"art": art, "bestanden": True}
    schon_offen = art == "fenster" and any(w["titel"].startswith(titel) for w in fenster._fl_sichtbar_roh()
                                           if w["titel"] and w["id"] in stelle.mit_titel)
    raise AussenGelaufen("Geklickt, aber die Prüfung danach (%s) ist nicht bestanden%s. Ob der Klick gewirkt hat, ist so "
                         "nicht belegt; fl_rueckgaengig nimmt den Schritt mit zurück.%s"
                         % (art, "" if zuletzt is None else ": FL zeigt %s (nur Daten)" % repr(zuletzt)[:fenster.TITEL_MAX],
                            " Ein Fenster mit diesem Titelanfang stand schon vor dem Klick offen; es belegt nichts."
                            if schon_offen else ""),
                         {**ergebnis, "pruefung": {"art": art, "bestanden": False}})


# L10 (17.11., Kette 14): Nach „Löschen... (E)“ im Slot-Menü fragt FL im modalen Fenster „Bestätigen|“ (310 × 208, ohne
# AX-Knöpfe, „Ok (O)“ und „Abbrechen (C)“, dazu ein Haken „Remember my choice“, der NIE angehakt wird). Ein Klick-Eintrag
# mit ziel.dialog_taste {"titel_beginnt", "taste"} beantwortet ihn nach der Folge mit dieser einen Taste (FLs Kürzel im
# Knopf), nur bei einem destruktiven Eintrag mit dem Ja des Nutzers, nur mit FL vorne und dem Dialog im Fokus; sonst nichts.
DIALOG_TASTEN = {"o": 0x1F, "c": 0x08, "n": 0x2D, "j": 0x26, "y": 0x10}
DIALOG_FRIST = 3.0


def _dialog_taste(spec: dict, erlaubt: bool) -> dict:
    """Wartet (Window Server) auf das eine FL-Fenster, dessen Titel mit spec["titel_beginnt"] beginnt, und drückt dort
    spec["taste"]: Benutzer ruhig, FL vorne, Dialog gehoben und im Fokus. Danach muss er weg sein. Ohne Ja (erlaubt
    False), ohne Dialog oder wenn er bleibt: AussenGelaufen (geklickt ist schon; fl_rueckgaengig nimmt den Schritt mit
    zurück), der Dialog bleibt dann offen und sperrt die Verbindung."""
    titel, taste = spec.get("titel_beginnt"), spec.get("taste")
    if not isinstance(titel, str) or not titel or taste not in DIALOG_TASTEN:
        raise KartenFehler("dialog_taste braucht titel_beginnt (Text) und taste (%s), nicht %r."
                           % (", ".join(sorted(DIALOG_TASTEN)), spec))
    titel = sprache.titel(titel)
    ende, w = time.monotonic() + DIALOG_FRIST, None
    while w is None and time.monotonic() < ende:
        treffer = [x for x in fenster._fl_sichtbar_roh() if x["titel"].startswith(titel) and x["auf_bildschirm"]]
        w = treffer[0] if len(treffer) == 1 else None
        if w is None:
            fenster._warten(0.1)
    if w is None:
        raise AussenGelaufen("Geklickt, aber FLs Dialog „%s“ ist nicht (genau einmal) erschienen; ob der Schritt gewirkt "
                             "hat, ist offen. fl_rueckgaengig nimmt ihn mit zurück." % titel[:fenster.TITEL_MAX], {})
    if not erlaubt:
        raise AussenGelaufen("FL fragt im Dialog „%s“ nach; ohne das Ja des Nutzers bestätige ich nicht. Der Dialog ist offen "
                             "(mit fl_fenster ansehen und abbrechen)." % w["titel"][:fenster.TITEL_MAX], {})
    gedrueckt = False
    try:
        fenster._benutzer_ruhig()
        with fenster._Vorne(True):
            f = fenster.hole(w["id"])
            fenster._heben(f)
            f = fenster.hole(w["id"])
            beleg = fenster._vordergrund_beleg()
            if not (f.fokus and beleg is not None and beleg["fl_vorne"]):
                raise AussenGelaufen("FLs Dialog „%s“ ist offen, aber nicht im Fokus bzw. FL nicht vorne; die Taste ging "
                                     "nicht hinaus. Mit fl_fenster ansehen." % w["titel"][:fenster.TITEL_MAX], {})
            fenster._benutzer_ruhig()
            gedrueckt = True
            fenster._taste(menubar.fl_pid(), DIALOG_TASTEN[taste])
            weg = fenster._weg(w["id"])
    except fenster.FensterFehler as e:
        # Geklickt ist schon, FLs Dialog steht offen: ein Abbruch vor der Taste ist gelaufen, nie „nichts geklickt“
        # (Phase 8, A2-3)
        if gedrueckt:
            raise
        raise AussenGelaufen("Geklickt, FLs Dialog „%s“ ist offen; die Taste ging nicht hinaus: %s Mit fl_fenster ansehen."
                             % (w["titel"][:fenster.TITEL_MAX], _ohne_nichts_geklickt(str(e))), {}) from None
    if not weg:
        raise AussenGelaufen("Die Taste „%s“ ging an FLs Dialog „%s“, er ist aber noch offen. Mit fl_fenster ansehen."
                             % (taste, w["titel"][:fenster.TITEL_MAX]), {})
    fenster.SPERR_IDS.discard(w["id"])
    return {"id": w["id"], "titel": {"daten": w["titel"][:fenster.TITEL_MAX]}, "taste": taste}


def route(action, params: dict, bridge=None, frist: float | None = None, *, darf_nach_vorne: bool = False,
          vor_klick=None, bestaetigt: bool = False) -> dict:
    """Route "clicks": ein Katalog-Schritt aus einem bewachten Klick, freiwillig mit Vorher-Schritten, einer Folge von
    Klicks in den Popups, die der vorige Klick geöffnet hat, einer Prüfung und Nachher-Schritten. vor_klick: läuft
    direkt vor dem ersten Klick (ab dort ruft die Route die Brücke nicht mehr, bis alles Eigene wieder zu ist).
    1. kontext (ein Batch); bei einem Klick in einen Plugin-Editor (ziel.plugin, Karte der Art os_plugin) danach
       plugin_fenster: Probe am Ziel, Editor zeigen und belegen, dass er befestigt gezeigt ist (der Beleg steht im
       Ergebnis unter "editor"). Dann Vorher-Schritte und der Stand
       für die Prüfung (ein Batch, mit Index-Wächter). Ab hier bis zum Ende der Folge geht nichts mehr über die Brücke,
       außer Fokus und Hinweistext des ersten Klicks.
    2. click für das Element, dann je Stufe der Folge ein click ohne Brücke.
    3. Was danach offen steht und nicht das Ergebnis sein soll, wird aufgeräumt (_aufraeumen); bleibt etwas offen:
       PopupBleibtOffen. Dann die Prüfung und die Nachher-Schritte.
    4. Öffnet der Schritt absichtlich ein Popup (oeffnet_popup), endet er dort: keine Nachher-Schritte, kein
       Brücken-Aufruf; der Ausführer behandelt ihn wie die Einträge in POPUP_OEFFNER.
    Scheitert etwas nach dem ersten Klick, gilt dasselbe Aufräumen; wie der Fehler dann gemeldet wird (nie als
    „nichts geklickt“), steht in _nach_fehler."""
    erste_art = _plan(action, params)
    ziel, katalog = action.ziel, _katalog()
    k = kontext(bridge)
    # Plugin-Editor: erst die Probe (sitzt am Ziel das Plugin der Karte?), dann der befestigte Editor; vor allem anderen.
    # Kanal-Einstellungen (os_kanal, B2): zeigen und belegen über kanal_fenster
    editor = (plugin_fenster(bridge, _plugin_ort(action, params)) if "plugin" in ziel
              else kanal_fenster(bridge, _kanal_ort(action, params)) if erste_art == "os_kanal" else None)
    weg = _ersetzen_vorab(bridge, action, params) if "danach_einfuegen" in ziel else None
    pr, werte = ziel.get("pruefung"), dict(params)
    vorher = [_schritt(s, params, "vorher", katalog) for s in ziel.get("vorher", [])]
    rufe = [_bauen(bridge, a, p) for a, p in vorher]
    if pr is not None and pr["art"] == "api" and pr.get("aendert"):
        rufe.append(_bauen(bridge, *_schritt(pr, params, "pruefung", katalog, nur_lesend=True)))
    try:
        antwort = bridge.batch(rufe) if rufe else []
    except FLCallError as e:            # ein Teil der Vorbereitung lief: zurückstellen, was sich zurückstellen lässt
        werte.update({s["merke"]: v for s, v in zip(ziel.get("vorher", []), e.teil or []) if "merke" in s})
        nicht = _nachher(bridge, ziel, werte, katalog)
        raise AussenFehler("Die Vorbereitung des Klicks scheiterte: FL meldet „%s“ (Text aus FL, nur Daten). Nichts "
                           "geklickt.%s" % (str(e.err)[:fenster.TITEL_MAX],
                                            " Nicht zurückgestellt: %s." % ", ".join(nicht) if nicht else "")) from None
    werte.update({s["merke"]: v for s, v in zip(ziel.get("vorher", []), antwort) if "merke" in s})
    stand = antwort[len(vorher)] if len(antwort) > len(vorher) else None
    stufen = _stufen(ziel, params)
    letzte = ("popup" if ziel.get("oeffnet_popup") else "fenster" if ziel.get("oeffnet_fenster")
              else "dialog" if action.oeffnet_dialog else "nichts")
    nachher_offen = [s["action"] for s in ziel.get("nachher", [])] if vorher else []    # was ohne Nachher verstellt bliebe
    popups, gesperrt, freigegeben, ergebnis, stelle = set(), set(), [], None, None
    merker: list[dict] = []     # je Stufe, was _click festhielt: "geklickt" (der physische Klick ist getan), "neu"
    in_pruefung = False
    erste = 1 if "oeffner" in ziel else 0
    try:
        if erste:
            ergebnis_stufe = _oeffner(bridge, ziel, katalog, vor_klick, darf_nach_vorne)
            popups |= set(ergebnis_stufe["popups"])
            gesperrt |= set(ergebnis_stufe["gesperrt"])
            if "fehler" in ergebnis_stufe:
                raise AussenFehler(ergebnis_stufe["fehler"])
        for j, (karte, element) in enumerate(stufen):
            i = j + erste
            kl = load_map(karte, None, KARTEN)
            merker.append({})
            r, st = _click(bridge if i == 0 else None, karte, element, darf_nach_vorne, kontext=k,
                           editor=editor if i == 0 else None,
                           zuvor_popup=frozenset(ergebnis_stufe["popups"]) if i else None,
                           eigene_popups=frozenset(popups) if i else None,
                           erwartet="popup" if j + 1 < len(stufen) else letzte,
                           platzhalter=_platzhalter(kl, element, params),
                           pruef_rahmen=pr["rahmen"] if pr is not None and pr["art"] == "pixel" and i == 0 else None,
                           vor_klick=vor_klick if i == 0 else None, merker=merker[-1],
                           bestaetigt=bestaetigt and action.destruktiv)
            ergebnis_stufe, stelle = r, stelle or st
            popups |= set(r["popups"])
            gesperrt |= set(r["gesperrt"])
            freigegeben += r["freigegeben"]
            if ergebnis is None:        # antwort: der feste Satz des Eintrags (was die Vorher-Schritte verstellt lassen)
                ergebnis = {**r, "folge": [], **({"antwort": ziel["antwort"]} if "antwort" in ziel else {}),
                            **({"kanal" if erste_art == "os_kanal" else "editor": editor} if editor is not None else {})}
            else:
                ergebnis["folge"].append(r)
        if ziel.get("dialog_taste"):        # L10: FLs Bestätigungsdialog nach der Folge (z. B. „Löschen...“), nur mit Ja
            d = _dialog_taste(ziel["dialog_taste"], bestaetigt and action.destruktiv)
            ergebnis["dialog"] = d
            gesperrt.discard(d["id"])
        # was darf als Ergebnis offen bleiben: die Popups eines Popup-Öffners, der Dialog (Fenster mit Titel) eines
        # Dialog-Öffners; ein freigegebener Editor immer
        with _fensterstand(nachher_offen):
            bleibt = set(popups) if letzte == "popup" else set()
            if letzte == "dialog":
                bleibt |= {f.id for f in fenster.gesperrte() if f.id in gesperrt and f.titel}
            rest = _aufraeumen(popups - bleibt, gesperrt - bleibt, erst_warten=True)
            if rest:
                raise PopupBleibtOffen(rest, None, nachher_offen)
            ergebnis.update(popups=sorted(f.id for f in _offen(popups)), gesperrt=sorted(f.id for f in _offen(gesperrt)),
                            freigegeben=freigegeben)
        in_pruefung = True
        if pr is not None:
            ergebnis["pruefung"] = _pruefung(bridge, pr, werte, katalog, stelle, stand, popups, ergebnis)
        with _fensterstand(nachher_offen):
            bleibt_offen = _offen(popups | gesperrt)
    except (PopupBleibtOffen, _FensterstandUnbekannt):
        raise
    except Exception as e:
        if erste and not any(m_.get("geklickt") for m_ in merker):     # nur das Menü des Öffners steht offen: zu
            with _fensterstand(nachher_offen):
                rest = _aufraeumen(popups, gesperrt, erst_warten=False)
                if rest:
                    raise PopupBleibtOffen(rest, e, nachher_offen) from e
        _nach_fehler(e, bridge, ziel, werte, katalog, merker, popups, gesperrt, nachher_offen, in_pruefung, pr, ergebnis,
                     len(stufen))
        raise
    if bleibt_offen:                    # das offene Popup oder der Dialog ist das Ergebnis: hier endet der Schritt
        return ergebnis                 # (Nachher-Schritte gibt es bei so einem Eintrag nicht, _plan)
    nicht = _nachher(bridge, ziel, werte, katalog)
    if nicht:
        ergebnis["nicht_zurueckgestellt"] = nicht
    if weg is not None:                 # S2: der Slot ist leer (Prüfung bestanden); jetzt der Einfüge-Weg
        ergebnis["eingefuegt"] = _ersetzen_einfuegen(bridge, weg, params, frist, ergebnis)
    return ergebnis


class _FensterstandUnbekannt(NachDemKlick):
    """Nach einem gelaufenen Klick scheiterte das Nachsehen oder Aufräumen selbst (Window Server nicht lesbar): Was in
    FL offen ist, weiß niemand. Wie ein gescheitertes Einordnen: nach dem Druck, nichts mehr über die Brücke."""


@contextlib.contextmanager
def _fensterstand(nachher_offen: list):
    """Für das Nachsehen und Aufräumen NACH einem gelaufenen Klick (_aufraeumen, _offen, gesperrte): Jeder Fehler darin
    wird zu NachDemKlick „Fensterstand nach dem Klick ist unbekannt“ (Nachprüfung Task 14, RN6-neu), nie zu einem
    Fehler, den der Ausführer als „abgelehnt, 0 von 1“ buchte."""
    try:
        yield
    except NachDemKlick:
        raise
    except Exception as fehler:
        raise _FensterstandUnbekannt("Geklickt, aber der Fensterstand nach dem Klick ist unbekannt: Das Nachsehen in FLs "
                                     "Fenstern scheiterte (%s: %s). Ob ein Popup oder Dialog offen ist, weiß ich nicht. In "
                                     "FL nachsehen." % (type(fehler).__name__, str(fehler)[:fenster.TITEL_MAX]),
                                     nachher_offen) from fehler


def _ohne_nichts_geklickt(text: str) -> str:
    """Der Text eines Abbruchs ohne den Satz „nichts geklickt“: Nach dem ersten Klick eines Schritts stimmt er nicht."""
    text = re.sub(r";\s*nichts geklickt\.?", ".", text)
    return re.sub(r"\s*Nichts geklickt(; gleich noch einmal versuchen)?\.?", "", text).strip()


def _nach_fehler(e: Exception, bridge, ziel: dict, werte: dict, katalog: dict, merker: list, popups: set, gesperrt: set,
                 nachher_offen: list, in_pruefung: bool, pr: dict | None, ergebnis: dict | None, stufen: int) -> None:
    """Ein Fehler in der Route: aufräumen, zurückstellen, was sich zurückstellen lässt, und ihn so melden, wie es zum
    Stand passt. Kehrt zurück, wenn e selbst weitergehen soll (der Aufrufer wirft es dann), oder wirft den passenden
    Fehler. Regeln (Code-Prüfung Task 14, R-W2, R-N7, R-W3):
    - Vor dem ersten physischen Klick: e geht weiter, wie es ist („nichts geklickt“ stimmt); Nachher-Schritte laufen.
    - Fensterstand nach einem Klick unbekannt (das Einordnen scheiterte, der Klick-Aufruf warf, oder das Aufräumen
      und Nachsehen selbst scheiterte): nichts mehr über die Brücke, NachDemKlick.
    - Nach einem Klick steht Eigenes offen und geht nicht zu: PopupBleibtOffen.
    - Fehler der Prüfung nach dem Klick: AussenGelaufen; steht dabei ein Dialog, Menü oder Popup offen (die Prüfung las
      darum nicht): NachDemKlick (bucht unsicher, liest FL nicht nach).
    - Fehler einer späteren Folge-Stufe, alles Eigene wieder zu: bleibt ein Abbruch (abgelehnt), der Text sagt aber,
      dass die Klicks davor liefen und ihre Popups wieder zu sind, und nie „nichts geklickt“; ist dabei ein Dialog oder
      fremdes Popup offen (DialogOffen): NachDemKlick.
    - Hat der Eintrag Vorher-Schritte und einen festen Antworttext (ziel.antwort: was sie verstellt lassen), steht der
      Satz auch im Text des Fehlers (Code-Prüfung Task 15, N10); nicht bei unbekanntem Fensterstand oder offenem Popup."""
    for m in merker:
        popups |= set(m.get("neu", {}).get("popups", ()))
        gesperrt |= set(m.get("neu", {}).get("gesperrt", ()))
    geklickt = sum(1 for m in merker if m.get("geklickt"))
    if any(m.get("geklickt") and "neu" not in m for m in merker):       # Fensterstand unbekannt: keine Brücke mehr
        if isinstance(e, NachDemKlick):
            raise type(e)(str(e), nachher_offen) from e.__cause__
        raise NachDemKlick("Geklickt, aber danach scheiterte das Lesen von FLs Fenstern (%s). In FL nachsehen."
                           % str(e)[:fenster.TITEL_MAX], nachher_offen) from e
    noch_offen = False
    if geklickt:                        # scheitert das Nachsehen selbst, ist der Fensterstand unbekannt (_fensterstand)
        with _fensterstand(nachher_offen):
            if not in_pruefung:         # eigene Popups schließen, auf gesperrte warten; nie über die Brücke
                rest = _aufraeumen(popups, gesperrt, erst_warten=False)
                if rest:
                    raise PopupBleibtOffen(rest, e, nachher_offen) from e
            noch_offen = bool(_offen(popups | gesperrt))
    nicht = nachher_offen if noch_offen else _nachher(bridge, ziel, werte, katalog) if nachher_offen else []
    zusatz = " Nicht zurückgestellt: %s." % ", ".join(nicht) if nicht else ""
    # der feste Satz des Eintrags (Katalogtext): die Vorher-Schritte liefen schon, was sie verstellt haben, bleibt (N10)
    verstellt = " " + ziel["antwort"] if ziel.get("antwort") and ziel.get("vorher") else ""
    zusatz += verstellt

    def mit_zusatz(text: str = "") -> None:
        if isinstance(e, AussenFehler) and (text or zusatz):
            e.args = ((text or str(e)) + zusatz,)
    if not geklickt or isinstance(e, AussenGelaufen):       # vor dem ersten Klick, oder schon als gelaufen gemeldet
        return mit_zusatz()
    offen = isinstance(e, (AussenBeschaeftigt, FLNichtGesendet))        # ein Dialog, Menü oder fremdes Popup ist offen
    if isinstance(e, FLNotReachable) and not offen:                     # FL antwortet nicht: das meldet der Ausführer
        return None
    grund = (str(e.err)[:fenster.TITEL_MAX] + " (Text aus FL, nur Daten)" if isinstance(e, FLCallError)
             else str(e) if isinstance(e, (AussenFehler, FLNotReachable)) else "%s: %s" % (type(e).__name__, str(e)[:fenster.TITEL_MAX]))
    if in_pruefung:
        if offen:
            raise NachDemKlick("Geklickt, aber danach ist in FL etwas offen, und die Prüfung (%s) habe ich darum nicht "
                               "gelesen: %s Ob der Klick gewirkt hat, ist so nicht belegt.%s" % (pr["art"], grund, verstellt),
                               nicht) from e
        raise AussenGelaufen("Geklickt, aber die Prüfung danach (%s) scheiterte: %s. Ob der Klick gewirkt hat, ist so nicht "
                             "belegt; fl_rueckgaengig nimmt den Schritt mit zurück.%s" % (pr["art"], grund.rstrip("."), zusatz),
                             {**ergebnis, "pruefung": {"art": pr["art"], "bestanden": False}}) from e
    if offen:
        raise NachDemKlick("Nach %d von %d Klicks dieses Schritts ist in FL etwas offen, das nicht von mir stammt; der "
                           "nächste Klick blieb aus, die eigenen Popups sind wieder zu: %s" % (geklickt, stufen, grund),
                           nicht) from e
    text = ("Nach %d von %d Klicks dieses Schritts abgebrochen; die Klicks davor liefen, ihre Popups sind wieder zu. Der "
            "nächste Klick blieb aus: %s" % (geklickt, stufen, _ohne_nichts_geklickt(grund)))
    if isinstance(e, AussenFehler):
        return mit_zusatz(text)
    raise ClickAborted(text + zusatz) from e


route.braucht_bruecke = True       # Kontext, Vorher-Schritte, Fokus und Hinweistext gehen über die Verbindung des Satzes
route.mit_vordergrund = True       # der Ausführer reicht darf_nach_vorne herein
# … und bestaetigt (Ja des Nutzers zum Satz, nach der Zerstörungs-Sperre): Nur damit klickt click ein Element, das die
# Karte als destruktiv führt, und nur über einen destruktiven Eintrag (_plan).
route.mit_bestaetigt = True
vorab.mit_vordergrund = True
