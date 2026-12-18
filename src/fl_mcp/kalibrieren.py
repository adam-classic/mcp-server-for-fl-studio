"""Kalibrieren (Phase 7, Anforderung 2 vom 20.11.; der Melder dazu: fl_mcp.aussehen). Nach einem anderen Theme oder
einer anderen Anordnung findet es jedes Fenster im Projektfenster wieder und legt neue Ankerbilder als Überlagerung im
Datenordner ab (clicks, Abschnitt „kalibrierte Fassung“). Es bewegt den Zeiger, klickt aber NIE. Aufgerufen wird es nur
nach dem Ja des Nutzers (skills/fl-studio/SKILL.md, Abschnitt „Theme oder Layout geändert“; Werkzeug fl_kalibrieren).

Je Karte im Projektfenster (innen; os_plugin nur mit gerade fokussiertem Editor; os_kanal nur sichtbar):
a) Der Anker trifft (Originalkarte oder schon kalibrierte Fassung): nichts zu tun, „ok“.
b) Sonst das zuletzt bekannte Rechteck aus aussehen.json: Der Zeiger fährt über mindestens MIN_ELEMENTE Elemente mit
   verschiedenem Hinweistext und liest ui.getHintMsg (wie die Klick-Route, mit Nachfassen). Passen mindestens
   MIN_ELEMENTE, gilt die Lage (Phase 8, A4-3: manche Elemente wandern mit Inhalt oder Breite).
   Davor wird die Lage am Kantenmuster des alten Ankers fein gesucht (_fein): Ein Theme ändert Farben, nicht Formen.
c) Sonst eine grobe Hinweis-Suche über das Projektfenster (Raster RASTER Punkte, nahe der letzten Lage zuerst, höchstens
   SUCH_FRIST s): Mindestens zwei Elemente mit passendem Hinweis, deren Ursprünge übereinstimmen (KONSENS), geben die
   ungefähre Lage; die Feinsuche am Kantenmuster macht sie genau, und belegt wird sie wie in b) über die Hinweise.
Genau belegt (Prüfung des Zweigs, 21.11.): Zwei passende Hinweistexte allein belegen den Ort nicht auf den Punkt (große
Elemente vertragen viele Punkte Versatz, und Bilder ohne Hinweistext würden mit demselben Versatz geschnitten). Ein Ort
gilt darum nur, wenn ihn die Feinsuche liefert oder ein Referenzbild eines Elements (bezug oben_links) genau dort
pixelgleich steht (genau); sonst „nicht möglich (Ort nicht genau belegt …)“.
Mit belegter Lage werden aus zwei frischen, gleichen Bildern neue Ankerbilder (gleiche Größe und Lage wie die alten) und
neue Referenzflächen der Elemente geschnitten. Regeln wie beim Kartieren: Muster, keine einfarbige Fläche, das Ankerbild
genau einmal im Bild, und die neue Fassung muss im frischen Bild genau die belegte Lage treffen. Was nicht passt, wird
nicht kalibriert, mit Grund. Ersatz-Anker werden nie neu geschnitten (ihr fester Versatz stimmt je nach Layout nicht,
Live-Befund 21.11.); sie behalten ihr altes Bild. Elemente, deren Bild sich nicht neu belegen lässt (einfarbig, Prüfbild nach dem Klick,
Zellbild eines Rasters), werden in der kalibrierten Fassung gesperrt: Dort klickt die Route dann nicht.

Nicht kalibriert, mit ehrlichem Grund: Popups (sie öffnet nur ein Klick, und hier wird nie geklickt; passt im neuen
Aussehen das Bild einer Zeile nicht, klickt die Route darin nicht und schließt das Popup), Einstellungsdialoge, Plugin-
Editoren, die gerade nicht offen sind, Karten mit Ende-Anker (die Größe belegt dieser Weg noch nicht).

Schutz wie in der Klick-Route: Ruhe-Prüfung vor jeder Bewegung (fenster._benutzer_ruhig, seit der letzten eigenen), FL
vorne (keys._vorne_sichern), kein Dialog und kein Popup (keys._kein_dialog; vor jedem Hinweis keys._popup_pruefen), nur
Punkte im freien Bildschirmbereich und ohne fremdes Fenster darüber (clicks._frei). Steht der Zeiger nach einer eigenen
Bewegung woanders, hat ein Mensch die Maus genommen: Abbruch, der Zeiger bleibt dort. Sonst steht er am Ende wieder am
Anfangsort. Danach wird aussehen.json neu geschrieben (aussehen.nach_kalibrieren); bricht es ab, nachdem schon Karten
abgelegt sind, hält aussehen.nach_abbruch die Referenz stimmig.

Ablage (ablegen): je Karte ein Ordner kalibriert/<karte>/ mit kopf.json und allen Bildern. Er entsteht ganz in einem
Nachbarordner, wird dort über denselben Weg wie die Klick-Route geprüft (clicks.fassung, dazu die Probe am Bild) und erst
dann als Ganzes getauscht; der alte Ordner wird danach gelöscht. Scheitert etwas (auch OSError), bleibt die alte
Überlagerung unverändert gültig.
"""

import dataclasses
import json
import os
import shutil
import time
from pathlib import Path

from fl_mcp import aussehen, catalog
from fl_mcp.bridge import FLCallError, FLNichtGesendet
from fl_mcp.routes import AussenFehler, clicks, fenster, keys, rec

RASTER = 24.0           # Punkte zwischen zwei Punkten der groben Suche
SUCH_FRIST = 180.0      # s je Karte für die grobe Suche (T18 21.11.: 60 s reichten nicht bis zur Mixer-Zeile)
GESAMT_FRIST = 300.0    # s für das ganze Kalibrieren (danach keine grobe Suche mehr)
SUCH_LESUNGEN = 2       # Lesungen des Hinweistexts je Suchpunkt …
SUCH_TAKT = 0.04        # … im Abstand von so vielen s (ohne Nachfassen: die Suche ist nur eine Vermutung)
MIN_ELEMENTE = 2
MAX_ELEMENTE = 4
KONSENS = 16.0          # Punkte: so nah müssen die Ursprünge zweier Elemente der groben Suche beieinander liegen
KANTE = 48              # Summe der Kanalabstände, ab der zwei Nachbarpixel eine Kante sind (Feinsuche)
KANTEN_MIN = 20         # so viele Kantenpixel braucht ein altes Ankerbild für die Feinsuche
FEIN_MIN = 0.7          # Anteil gleicher Kanten an der besten Stelle …
FEIN_ABSTAND = 0.1      # … und so viel besser als jede andere (nicht direkt benachbarte) Stelle
FEIN_B = 6              # Punkte Suchradius um die zuletzt bekannte Lage (b)
FEIN_C = 24             # Punkte Suchradius um die Lage der groben Suche (c)
KANDIDATEN = 4          # ohne bekannte Lage: so viele Stellen aus dem Kantenmuster werden über die Hinweise belegt
KANDIDAT_MIN = 0.5      # Mindestgüte (Anteil gleicher Kanten) eines Kandidaten

OK, KALIBRIERT = "ok", "kalibriert"
MAUS_BEWEGT = "Die Maus wurde während des Kalibrierens bewegt; ich habe abgebrochen. Nichts geklickt."
NICHT_VORNE = "FL ist während des Kalibrierens nicht mehr vorne; ich habe abgebrochen. Nichts geklickt."
NICHT_POPUP = ("nicht kalibriert (ein Popup öffnet nur ein Klick, und beim Kalibrieren klicke ich nie; im neuen Aussehen "
               "klicke ich darin nicht)")
NICHT_TITEL = "nicht kalibriert (ein eigenes FL-Fenster mit Titel: es braucht kein Ankerbild)"
NICHT_OFFEN = "nicht geprüft (der Editor ist gerade nicht offen; ihn in FL zeigen, dann noch einmal kalibrieren)"
NICHT_ENDE = "nicht möglich (Karte mit Ende-Anker: deren Größe belege ich beim Kalibrieren noch nicht)"
ZU_WENIG = ("nicht möglich (nicht zu erkennen, und nur %d Element(e) mit eigenem Hinweistext; die Lage belege ich nur über "
            "mindestens %d)")
NICHT_BELEGT = "nicht möglich (die Lage ließ sich über die Hinweistexte nicht belegen%s)"
NICHT_GENAU = ("nicht möglich (Ort nicht genau belegt: Weder das Kantenmuster des alten Ankers noch ein Referenzbild eines "
               "Elements bestätigt die Lage auf den Punkt)")
NICHT_FOKUS = "nicht möglich (das Fenster ließ sich nicht nach vorne holen: %s)"
MEHRDEUTIG = "nicht möglich (das Fenster steht mehrdeutig im Bild, %d Treffer; erst das zweite schließen)"


class KalibrierenAbgebrochen(AussenFehler):
    """Abbruch mitten im Kalibrieren (Maus genommen, FL nicht mehr vorne); nichts geklickt, Begonnenes nicht abgelegt."""


# --- Zeiger: nur bewegen, nie klicken ---

class _Zeiger:
    """Bewegt den Zeiger nach den Schutzregeln der Klick-Route und liest FLs Hinweistext. Klickt nie."""

    def __init__(self, bridge, f: fenster.Fenster):
        self.bridge, self.f = bridge, f
        self.anfang = fenster._maus_ort()
        self.eigen = self.t0 = None
        self.ignoriert: list = []
        self.bewegt = 0

    def _hin(self, x: float, y: float) -> bool:
        """Zum Punkt (x, y), wenn er anfahrbar ist (freier Bereich, nichts darüber); False sonst. Unruhe: Abbruch."""
        if not fenster._im_freien_bereich(x, y):
            return False
        try:
            clicks._frei(self.f, x, y, self.ignoriert)
        except fenster.KlickAbgebrochen:
            return False
        fenster._benutzer_ruhig(self.t0)            # seit der letzten eigenen Bewegung
        fenster._maus_bewegen(x, y)
        self.eigen, self.t0 = (x, y), time.monotonic()
        self.bewegt += 1
        return True

    def _noch_da(self) -> None:
        if not fenster._nah(fenster._maus_ort(), self.eigen):
            self.eigen = None                       # der Mensch hat die Maus: sie bleibt, wo er sie hinstellte
            raise KalibrierenAbgebrochen(MAUS_BEWEGT)

    def lesen(self, x: float, y: float, soll: str) -> str | None:
        """Hinweistext an (x, y), bis er mit soll beginnt (clicks._hinweis_warten, einmal nachfassen); None: nicht
        anfahrbar."""
        if not self._hin(x, y):
            return None

        def passt(t) -> bool:
            return clicks._hinweis_passt(t, soll)
        text = clicks._hinweis_warten(self.bridge, passt)
        if not passt(text) and fenster._nah(fenster._maus_ort(), (x, y)):
            text, self.t0 = clicks._nachfassen(self.bridge, (x, y), self.t0, passt)
        self._noch_da()
        return text

    def tasten(self, x: float, y: float, letzter: str) -> str | None:
        """Für die grobe Suche: Hinweistext an (x, y), höchstens SUCH_LESUNGEN mal, bis er sich von letzter
        unterscheidet; None: nicht anfahrbar."""
        if not self._hin(x, y):
            return None
        text = letzter
        for i in range(SUCH_LESUNGEN):
            fenster._warten(SUCH_TAKT)
            keys._popup_pruefen()               # kein Brücken-Aufruf bei offenem Popup oder gesperrtem Fenster
            text = str(self.bridge.call("ui.getHintMsg") or "")
            if text != letzter:
                break
        self._noch_da()
        return text

    def davor(self) -> str:
        return clicks._hinweis_warten(self.bridge, lambda t: True)

    def weg(self, fern: tuple | None = None) -> None:
        """Für die Aufnahme: zurück an den Anfangsort. Liegt er außerhalb des Projektfensters und im freien Bereich, mit
        Bewegt-Ereignis (FL nimmt dann die Hervorhebung des zuletzt berührten Elements zurück), sonst nur gesetzt; dann
        hält FL die Hervorhebung am Ort des letzten Bewegt-Ereignisses, darum zuvor mit Ereignis an fern (ein Element
        fern von Anker und Bildflächen; Phase 8, A4-7)."""
        if self.eigen is None:
            return
        if not fenster._nah(fenster._maus_ort(), self.eigen):
            self.eigen = None
            raise KalibrierenAbgebrochen(MAUS_BEWEGT)
        x, y, b, h = self.f.rahmen
        ax, ay = self.anfang
        if not (x <= ax < x + b and y <= ay < y + h) and fenster._im_freien_bereich(ax, ay):
            fenster._benutzer_ruhig(self.t0)
            fenster._maus_bewegen(ax, ay)
            self.t0 = time.monotonic()
        else:
            if fern is not None and self._hin(*fern):
                self._noch_da()
            fenster._maus_setzen(ax, ay)
        self.eigen = self.anfang
        fenster._warten(clicks.HOVER_NACHLAUF)

    def zurueck(self) -> None:
        """Am Ende: Steht der Zeiger noch am letzten eigenen Ort, zurück an den Anfangsort; sonst bleibt er."""
        if self.eigen is not None and fenster._nah(fenster._maus_ort(), self.eigen):
            fenster._maus_setzen(*self.anfang)


# --- Elemente, Lage, Belegen ---

def hinweis_elemente(k: clicks.Karte) -> list[tuple[str, dict]]:
    """Die Elemente, über deren Hinweistext sich die Lage belegen lässt: feste Lage ab der linken oberen Ecke, ein
    eigener Hinweistext, nie nie_klicken, kein Raster; je Hinweistext eins (keiner ist Anfang eines anderen, sonst könnte
    ein Text zwei Elemente belegen). Gestreut: das erste nahe am Ursprung, dann je das am weitesten entfernte."""
    kand, gesehen = [], []
    for n, e in sorted(k.elemente.items()):
        h = e.get("hinweis")
        if (e.get("nie_klicken") or not isinstance(h, str) or not h.strip() or e.get("bezug") != "oben_links"
                or "raster" in e or e.get("suchen") or "messen" in e or not clicks._zahl(e.get("x"))):
            continue
        if any(clicks._beginnt(h, g) or clicks._beginnt(g, h) for g in gesehen):
            continue
        gesehen.append(h)
        kand.append((n, e))
    if not kand:
        return []
    wahl = [min(kand, key=lambda t: (t[1]["x"] + t[1]["y"], t[0]))]
    while len(wahl) < min(MAX_ELEMENTE, len(kand)):
        rest = [t for t in kand if t not in wahl]
        wahl.append(max(rest, key=lambda t: (min(abs(t[1]["x"] - w[1]["x"]) + abs(t[1]["y"] - w[1]["y"]) for w in wahl),
                                             t[0])))
    return wahl


def _fern(k: clicks.Karte, f: fenster.Fenster, o: tuple, elemente: list) -> tuple | None:
    """Der Bildschirmpunkt des Hinweis-Elements, der am weitesten vom Ankerrechteck und von jeder Bildfläche der Elemente
    und Raster liegt (Abstand zum nächsten Rechteck, größter zuerst): Dort darf FLs Hervorhebung während der Aufnahme
    stehen (Phase 8, A4-7). None: keiner bestimmbar."""
    rect = _rect(f, o)
    a = k.erkennung["anker"]
    alt = clicks.referenz(k, a["bild"])
    flaechen = [(o[0] - a["versatz"][0], o[1] - a["versatz"][1], alt.breite, alt.hoehe)]
    for punkt, b in [(e, e["bild"]) for e in k.elemente.values() if "bild" in e and "raster" not in e] + [
            (r["ursprung"], r["bild"]) for r in k.raster.values() if "bild" in r]:
        try:
            flaechen.append(clicks.bild_flaeche(punkt, b, rect))
        except clicks.KartenFehler:
            continue

    def abstand(p) -> float:
        return min(max(fx - p[0], p[0] - fx - fb, fy - p[1], p[1] - fy - fh, 0.0) for fx, fy, fb, fh in flaechen)
    try:
        punkte = [clicks.to_screen(e, rect) for _, e in elemente]
    except clicks.KartenFehler:
        return None
    return max(punkte, key=abstand) if punkte else None


def _rect(f: fenster.Fenster, o: tuple) -> tuple:
    """Das Rechteck ab dem Ursprung o bis zum Rand des Projektfensters (wie innen_rect ohne Ende-Anker)."""
    return (o[0], o[1], f.rahmen[0] + f.rahmen[2] - o[0], f.rahmen[1] + f.rahmen[3] - o[1])


def belegen(z: _Zeiger, f: fenster.Fenster, o: tuple, elemente: list) -> bool:
    """Steht das Fenster mit Ursprung o (Bildschirm) da? Der Zeiger fährt über jedes Element (verschiedene Hinweistexte);
    mindestens MIN_ELEMENTE müssen ihren Text zeigen. Den Ort belegt schon genau() auf den Punkt; die gestreute Wahl
    greift auch Elemente, deren Lage an Inhalt oder Breite hängt (Channel Rack: neuer_kanal an der Kanalzahl, die rechte
    Kopfgruppe an der Breite; Phase 8, A4-3). Stand der Text des ersten schon vor der ersten Bewegung da, wird es zum
    Schluss noch einmal angefahren, und erst das zählt (ein stehen gebliebener Text belegt nichts)."""
    rect = _rect(f, o)
    if rect[2] <= 0 or rect[3] <= 0:
        return False
    try:
        punkte = [(e, clicks.to_screen(e, rect)) for _, e in elemente]
    except clicks.KartenFehler:
        return False
    erster_frisch = not clicks._hinweis_passt(z.davor(), punkte[0][0]["hinweis"])

    def zeigt(e, p) -> bool:
        text = z.lesen(*p, e["hinweis"])
        return text is not None and clicks._hinweis_passt(text, e["hinweis"])
    treffer = []
    for i, (e, p) in enumerate(punkte):
        treffer.append(zeigt(e, p))
        if sum(treffer) + len(punkte) - i - 1 < MIN_ELEMENTE:       # nicht mehr zu erreichen: keine Bewegung mehr
            return False
        if sum(treffer[1:]) + (treffer[0] and erster_frisch) >= MIN_ELEMENTE:    # schon belegt: keine Bewegung mehr
            return True
    if not erster_frisch:
        treffer[0] = zeigt(*punkte[0])
    return sum(treffer) >= MIN_ELEMENTE


def _konsens(schaetzungen: list) -> list[tuple]:
    """Aus (Element, Ursprung)-Schätzungen der groben Suche die Ursprünge, auf die mindestens MIN_ELEMENTE verschiedene
    Elemente innerhalb von KONSENS zeigen; die am besten gestützten zuerst (je Gruppe der Mittelwert), höchstens drei."""
    gruppen = []
    for _, o in schaetzungen:
        g = [(n, q) for n, q in schaetzungen if max(abs(q[0] - o[0]), abs(q[1] - o[1])) <= KONSENS]
        namen = {n for n, _ in g}
        if len(namen) >= MIN_ELEMENTE:
            mitte = (round(sum(q[0] for _, q in g) / len(g)), round(sum(q[1] for _, q in g) / len(g)))
            gruppen.append((len(namen), len(g), mitte))
    aus = []
    for _, _, m in sorted(gruppen, key=lambda t: (-t[0], -t[1], t[2])):
        if all(max(abs(m[0] - a[0]), abs(m[1] - a[1])) > 2 for a in aus):
            aus.append(m)
    return aus[:3]


def grob_suchen(z: _Zeiger, f: fenster.Fenster, elemente: list, nahe: tuple | None, frist: float) -> list[tuple]:
    """Grobe Hinweis-Suche über das Projektfenster: Punkte im Abstand RASTER, ringförmig um die Elemente bei der Stelle
    nahe, ohne sie um die Mitte des Projektfensters (T18 21.11.: Zeile für Zeile von oben erreichte die Mixer-Leiste in
    Rasterzeile 11 nicht vor Ablauf der Frist), bis die Schätzungen übereinstimmen oder frist s um sind. Nur eine
    Vermutung: belegt wird danach."""
    x0, y0, b, h = f.rahmen
    punkte = [(x0 + RASTER / 2 + i * RASTER, y0 + RASTER / 2 + j * RASTER)
              for j in range(int(h // RASTER)) for i in range(int(b // RASTER))]
    if nahe is not None:
        mx = nahe[0] + sum(e["x"] for _, e in elemente) / len(elemente)
        my = nahe[1] + sum(e["y"] for _, e in elemente) / len(elemente)
    else:
        mx, my = x0 + b / 2, y0 + h / 2
    punkte.sort(key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)
    ende, letzter, schaetzungen = time.monotonic() + frist, None, []
    for x, y in punkte:
        if time.monotonic() >= ende:
            break
        text = z.tasten(x, y, letzter)
        if text is None:
            continue
        letzter = text
        neu = [(n, (x - e["x"], y - e["y"])) for n, e in elemente if clicks._hinweis_passt(text, e["hinweis"])]
        if neu:
            schaetzungen += neu
            if _konsens(schaetzungen):
                break
    return _konsens(schaetzungen)


# --- Feinsuche am Kantenmuster des alten Ankers ---

def _abstand(a: bytes, b: bytes) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def kanten(a: fenster.Ausschnitt) -> list[int]:
    """Je Zeile eine Bitmaske: Bit i ist gesetzt, wenn Pixel i sich vom rechten oder vom unteren Nachbarn um mehr als
    KANTE unterscheidet (Summe der Kanalabstände). Ein anderes Theme ändert die Farben, die Kanten bleiben."""
    z, aus = 4 * a.breite, []
    for j in range(a.hoehe):
        r = a.rgba[j * z:(j + 1) * z]
        u = a.rgba[(j + 1) * z:(j + 2) * z] if j + 1 < a.hoehe else b""
        m = 0
        for i in range(a.breite):
            p = r[4 * i:4 * i + 3]
            if (i + 1 < a.breite and _abstand(p, r[4 * i + 4:4 * i + 7]) > KANTE) or (u and _abstand(p, u[4 * i:4 * i + 3]) > KANTE):
                m |= 1 << i
        aus.append(m)
    return aus


def _eindeutig(werte: dict, mitte: tuple) -> tuple | None:
    """Die beste Stelle (bei Gleichstand die nächste zu mitte), wenn sie mindestens FEIN_MIN erreicht und um FEIN_ABSTAND
    besser ist als jede nicht direkt benachbarte Stelle; sonst None."""
    (bx, by), bester = max(werte.items(), key=lambda t: (t[1], -abs(t[0][0] - mitte[0]) - abs(t[0][1] - mitte[1])))
    if bester < FEIN_MIN or any(w > bester - FEIN_ABSTAND for (dx, dy), w in werte.items()
                                if max(abs(dx - bx), abs(dy - by)) > 1):
        return None
    return bx, by


def fein(k: clicks.Karte, bild: fenster.Bild, f: fenster.Fenster, o: tuple, radius: int) -> tuple | None:
    """Der genaue Ursprung (Bildschirm) nahe o: dort, wo das Kantenmuster des alten Ankerbilds im Bild am besten passt,
    mindestens FEIN_MIN und um FEIN_ABSTAND besser als jede andere Stelle im Radius (_eindeutig). Gemessen wird zuerst
    „gleiche Kanten / alle Kanten beider“; ist das nicht eindeutig, der Anteil der alten Kanten, die dort stehen. Ein
    anderes Theme zeichnet oft Kanten dazu (Flächen, Schattierungen), die alten Formen bleiben (Endtest 21.11., Mixer:
    90 % der alten Kanten da, das erste Maß nur 0,25). None: nicht eindeutig."""
    a = k.erkennung["anker"]
    alt = clicks.referenz(k, a["bild"])
    soll = kanten(alt)
    if sum(m.bit_count() for m in soll) < KANTEN_MIN:
        return None
    ax, ay = round(o[0] - f.rahmen[0] - a["versatz"][0]), round(o[1] - f.rahmen[1] - a["versatz"][1])
    x0, y0 = max(0, ax - radius), max(0, ay - radius)
    x1, y1 = min(bild.breite, ax + alt.breite + radius), min(bild.hoehe, ay + alt.hoehe + radius)
    if x1 - x0 < alt.breite or y1 - y0 < alt.hoehe:
        return None
    ist = kanten(fenster.ausschnitt(bild, (x0, y0, x1 - x0, y1 - y0)))
    maske, alle = (1 << alt.breite) - 1, sum(m.bit_count() for m in soll)
    werte, anteil = {}, {}
    for dy in range(y1 - y0 - alt.hoehe + 1):
        for dx in range(x1 - x0 - alt.breite + 1):
            gleich = vereint = 0
            for j, s in enumerate(soll):
                w = (ist[dy + j] >> dx) & maske
                gleich += (s & w).bit_count()
                vereint += (s | w).bit_count()
            werte[(dx, dy)] = gleich / vereint if vereint else 0.0
            anteil[(dx, dy)] = gleich / alle
    stelle = _eindeutig(werte, (ax - x0, ay - y0)) or _eindeutig(anteil, (ax - x0, ay - y0))
    if stelle is None:
        return None
    return (f.rahmen[0] + x0 + stelle[0] + a["versatz"][0], f.rahmen[1] + y0 + stelle[1] + a["versatz"][1])


def kandidaten(k: clicks.Karte, bild: fenster.Bild, f: fenster.Fenster, anzahl: int = KANDIDATEN) -> list[tuple]:
    """Ohne bekannte Lage, vor jeder Bewegung des Zeigers (T18 21.11.: Mixer in Rasterzeile 11, die grobe Suche lief vorher
    in die Frist): wo im ganzen Projektfenster das Kantenmuster des alten Ankers am besten passt. Geprüft werden nur
    Stellen, an denen die kantenreichste Zeile des Ankers mit ihrer ersten Kante auf einer Kante des Bilds liegt (wie
    fein, Pixel = Punkte). Ergebnis: [(Ursprung auf dem Bildschirm, Güte)], beste zuerst, nur ab KANDIDAT_MIN, je
    Nachbarschaft (FEIN_B) nur die beste, höchstens anzahl. Nur eine Vermutung: genau belegt wird danach (genau, belegen)."""
    a = k.erkennung["anker"]
    alt = clicks.referenz(k, a["bild"])
    soll = kanten(alt)
    if sum(m.bit_count() for m in soll) < KANTEN_MIN or bild.breite < alt.breite or bild.hoehe < alt.hoehe:
        return []
    ist = kanten(fenster.ausschnitt(bild, (0, 0, bild.breite, bild.hoehe)))
    j0 = max(range(len(soll)), key=lambda j: soll[j].bit_count())
    i0 = (soll[j0] & -soll[j0]).bit_length() - 1
    maske, werte = (1 << alt.breite) - 1, {}
    for y in range(j0, bild.hoehe - alt.hoehe + j0 + 1):
        zeile = ist[y]
        while zeile:
            bit = zeile & -zeile
            zeile ^= bit
            ox, oy = bit.bit_length() - 1 - i0, y - j0
            if ox < 0 or ox + alt.breite > bild.breite or (ox, oy) in werte:
                continue
            gleich = vereint = 0
            for j, s in enumerate(soll):
                w = (ist[oy + j] >> ox) & maske
                gleich += (s & w).bit_count()
                vereint += (s | w).bit_count()
            werte[(ox, oy)] = gleich / vereint if vereint else 0.0
    aus: list = []
    for (ox, oy), g in sorted(werte.items(), key=lambda t: (-t[1], t[0][1], t[0][0])):
        if g < KANDIDAT_MIN or len(aus) == anzahl:
            break
        if all(max(abs(ox - q[0]), abs(oy - q[1])) > FEIN_B for q, _ in aus):
            aus.append(((ox, oy), round(g, 3)))
    return [((f.rahmen[0] + ox + a["versatz"][0], f.rahmen[1] + oy + a["versatz"][1]), g) for (ox, oy), g in aus]


def genau(k: clicks.Karte, bild: fenster.Bild, f: fenster.Fenster, grob: tuple, radius: int) -> list[tuple]:
    """Die genau belegten Orte nahe der groben Lage grob: der Ort der Feinsuche (fein), und grob selbst nur, wenn dort ein
    Referenzbild eines Elements oder Rasters mit bezug oben_links pixelgleich steht (clicks._ersatz_belegt, über die
    Original- und die kalibrierte Fassung). Leer: nicht genau belegt."""
    aus = []
    x = fein(k, bild, f, grob, radius)
    if x is not None:
        aus.append(x)
    rect = _rect(f, grob)
    if grob not in aus and rect[2] > 0 and rect[3] > 0 and any(
            clicks._ersatz_belegt(kv, f, bild, rect) for kv in clicks.varianten(k)):
        aus.append(grob)
    return aus


# --- Schneiden und Ablegen ---

def bilder_der_karte(k: clicks.Karte) -> list[str]:
    """Alle Bilddateien, die die Karte nennt (Anker, Ersatz-Anker, unfokussierte Fassungen, Elemente, Raster, Prüfbilder)."""
    aus: list = []

    def sammeln(d) -> None:
        if isinstance(d, dict):
            for n, v in d.items():
                if n in ("bild", "bild_unfokussiert", "datei") and isinstance(v, str):
                    aus.append(v)
                else:
                    sammeln(v)
        elif isinstance(d, list):
            for v in d:
                sammeln(v)
    sammeln(k.erkennung)
    sammeln(k.elemente)
    sammeln(k.raster)
    return sorted(set(aus))


def _stueck(b1: fenster.Bild, b2: fenster.Bild, rahmen: tuple) -> tuple[fenster.Ausschnitt | None, str]:
    """Die Fläche rahmen (Pixel im Bild) aus zwei frischen Bildern: ganz im Bild und in beiden gleich; sonst (None, Grund)."""
    x, y, b, h = (round(v) for v in rahmen)
    eins, zwei = fenster.ausschnitt(b1, (x, y, b, h)), fenster.ausschnitt(b2, (x, y, b, h))
    if x < 0 or y < 0 or (eins.breite, eins.hoehe) != (b, h):
        return None, "die Fläche läge nicht ganz im Bild"
    if not fenster.pixel_gleich(eins, zwei, clicks.ANKER_BUDGET):
        return None, "die Fläche änderte sich zwischen zwei Aufnahmen"
    return eins, ""


def schneiden(k: clicks.Karte, f: fenster.Fenster, o: tuple, b1: fenster.Bild, b2: fenster.Bild) -> tuple:
    """Neue Bilder für die Karte k mit Ursprung o (Bildschirm) aus zwei frischen Bildern: (neue {Datei: Ausschnitt},
    gesperrt {Element: Grund}, Fehler oder ""). Neu geschnitten wird nur der Anker (Pflicht: Muster, genau ein Treffer an
    der Stelle). Ersatz-Anker behalten ihr altes Bild: Ihr fester Versatz stimmt je nach Layout nicht (Live-Befund 21.11.,
    Mixer breit: 472 Punkte daneben); an ihrer errechneten Stelle läge sonst womöglich eine ganz andere Fläche. In der
    kalibrierten Fassung zählen sie nicht (clicks._ohne_ersatz), auch wenn ihr Bild im neuen Aussehen noch trifft."""
    if (b1.breite, b1.hoehe) != (round(f.rahmen[2]), round(f.rahmen[3])):
        return {}, {}, "das Bild des Projektfensters hat eine andere Größe als sein Rahmen"
    ox, oy = o[0] - f.rahmen[0], o[1] - f.rahmen[1]
    neue: dict = {}
    a = k.erkennung["anker"]
    alt = clicks.referenz(k, a["bild"])
    lage = (ox - a["versatz"][0], oy - a["versatz"][1], alt.breite, alt.hoehe)
    stueck, grund = _stueck(b1, b2, lage)
    if stueck is not None and clicks.suchzeile(stueck)[1] < 2:
        stueck, grund = None, "das neue Ankerbild wäre einfarbig und belegte keine Stelle"
    if stueck is not None:
        treffer = clicks.finde_anker(b1, stueck, clicks.ANKER_BUDGET)
        if treffer != [(round(lage[0]), round(lage[1]))]:
            stueck, grund = None, "das neue Ankerbild stünde %d-mal im Bild, es muss genau einmal stehen" % len(treffer)
    if stueck is None:
        return {}, {}, grund
    neue[a["bild"]] = stueck
    rect = _rect(f, o)
    gesperrt: dict = {}
    for rn, r in sorted(k.raster.items()):
        if "bild" in r:
            stueck, grund = _flaeche(b1, b2, f, r["ursprung"], r["bild"], rect)
            if stueck is None:
                gesperrt.update({en: "Bild des Rasters: " + grund for en, e in k.elemente.items() if e.get("raster") == rn})
            else:
                neue[r["bild"]["datei"]] = stueck
    for en, e in sorted(k.elemente.items()):
        if e.get("nie_klicken"):
            continue
        if "bild" in e and "raster" in e:
            gesperrt[en] = "Zellbild eines Rasters, seine Lage steht erst mit der Zelle fest"
        elif "bild" in e:
            stueck, grund = _flaeche(b1, b2, f, e, e["bild"], rect)
            if stueck is None:
                gesperrt[en] = grund
            else:
                neue[e["bild"]["datei"]] = stueck
        pr = e.get("pruefung")
        if isinstance(pr, dict) and "datei" in pr:
            gesperrt[en] = "das Prüfbild nach dem Klick lässt sich ohne Klick nicht neu aufnehmen"
    return neue, gesperrt, ""


def _flaeche(b1, b2, f, punkt: dict, bild: dict, rect: tuple) -> tuple:
    try:
        x, y, b, h = clicks.bild_flaeche(punkt, bild, rect)
    except clicks.KartenFehler:
        return None, "die Fläche läge nicht ganz im Fenster"
    stueck, grund = _stueck(b1, b2, (x - f.rahmen[0], y - f.rahmen[1], b, h))
    if stueck is not None and clicks.suchzeile(stueck)[1] < 2:
        return None, "das neue Bild wäre einfarbig und belegte keine Stelle"
    return stueck, grund


def ablegen(k: clicks.Karte, f: fenster.Fenster, o: tuple, bild: fenster.Bild, neue: dict, gesperrt: dict,
            fl_version: str) -> str:
    """Schreibt die Überlagerung der Karte k als Ganzes: alle Bilder (neue und kopierte) und kopf.json in einen
    Nachbarordner, dort die Gegenprobe über den Weg der Klick-Route (clicks.fassung) und die Probe am Bild (die neue
    Fassung trifft im frischen Bild genau den belegten Ursprung), dann der Tausch: alter Ordner beiseite, neuer an seinen
    Platz, alter gelöscht. Scheitert etwas (auch OSError), bleibt die alte Überlagerung, wie sie war. Gibt "" zurück
    oder den Grund, warum nichts abgelegt wurde."""
    ziel = clicks.ueberlagerung(k.name)
    kurz = "%s-%d" % (Path(k.name).name, os.getpid())
    neu_ordner, alt_ordner = ziel.parent / (".neu-" + kurz), ziel.parent / (".alt-" + kurz)
    try:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(neu_ordner, ignore_errors=True)
        neu_ordner.mkdir()
        for datei in bilder_der_karte(k):
            if datei in neue:
                (neu_ordner / datei).write_bytes(fenster._png_aus(neue[datei]))
            else:
                shutil.copyfile(k.ordner / datei, neu_ordner / datei)
        meta = {"karte": k.name, "original": clicks.pruefsumme(k.name, clicks.karten_wurzel(k)),
                "kalibriert": aussehen._jetzt(), "fl_version": fl_version,
                "ursprung": [o[0] - f.rahmen[0], o[1] - f.rahmen[1]], "neu": sorted(neue), "gesperrt": sorted(gesperrt),
                "gesperrt_grund": gesperrt}
        (neu_ordner / clicks.KOPF).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        probe = clicks.fassung(k, neu_ordner)             # Gegenprobe: so lädt die Klick-Route sie
        if probe is None:
            return "die neue Fassung ließ sich nicht laden"
        try:
            rect = clicks.innen_rect(probe, f, bild)
        except (clicks.FensterNichtGefunden, clicks.KartenFehler) as e:
            return "die neue Fassung trifft im Bild nicht: %s" % e
        if abs(rect[0] - o[0]) > 0.5 or abs(rect[1] - o[1]) > 0.5:
            return "die neue Fassung trifft eine andere Stelle (%g, %g statt %g, %g)" % (rect[0], rect[1], o[0], o[1])
        shutil.rmtree(alt_ordner, ignore_errors=True)
        if ziel.exists():
            os.replace(ziel, alt_ordner)
        try:
            os.replace(neu_ordner, ziel)
        except OSError:
            if alt_ordner.exists() and not ziel.exists():
                os.replace(alt_ordner, ziel)            # die alte Überlagerung zurück an ihren Platz
            raise
        shutil.rmtree(alt_ordner, ignore_errors=True)
    except OSError as e:
        return "beim Ablegen: %s" % str(e)[:2 * fenster.TITEL_MAX]
    finally:
        shutil.rmtree(neu_ordner, ignore_errors=True)
        clicks._KAL_CACHE.clear()
    return ""


# --- Ablauf ---

def _plugin_im_fokus(bridge) -> str | None:
    try:
        name, _ = bridge.batch(clicks.FOKUS_LESER)
    except FLCallError:
        return None
    return name if isinstance(name, str) and name.strip() else None


def ziele(bridge, karten: list[str] | None) -> tuple[list, dict]:
    """Die Karten, die kalibriert werden (Hauptkarten, dazu der Editor im Fokus), und das Ergebnis der übrigen genannten."""
    erg: dict = {}
    fokus = _plugin_im_fokus(bridge)
    if karten is None:
        liste = aussehen.hauptkarten()
        if fokus is not None:
            # die Karten heißen nach catalog.plugin_slug („PLUCKED!“ → plucked); fehlt sie, mit Grund (Phase 8, D-3).
            # „nicht geprüft“, nicht „nicht möglich“: Am Aussehen scheiterte nichts (A4-4 zählt nur das)
            name = "plugins/" + catalog.plugin_slug(fokus)
            try:
                liste.append(clicks.load_map(name, None, clicks.KARTEN))
            except clicks.KartenFehler as e:
                erg[name[:fenster.TITEL_MAX]] = "nicht geprüft (%s)" % e
    else:
        liste = []
        for name in karten:
            try:
                k = clicks.load_map(name, None, clicks.KARTEN)
            except clicks.KartenFehler as e:
                erg[str(name)[:fenster.TITEL_MAX]] = "nicht möglich (%s)" % e
                continue
            art = k.erkennung["art"]
            if art == "os_popup":
                erg[name] = NICHT_POPUP
            elif art == "os_titel":
                erg[name] = NICHT_TITEL
            else:
                liste.append(k)
    aus = []
    for k in liste:
        if k.erkennung["art"] == "os_plugin" and fokus != k.fenster:
            erg[k.name] = NICHT_OFFEN
        else:
            aus.append(k)
    # der offene Plugin-Editor zuerst: Holt das Kalibrieren danach die Hauptfenster nach vorne, kann es ihn verdecken
    return sorted(aus, key=lambda k: k.erkennung["art"] != "os_plugin"), erg


def _projektfenster(projekt: str) -> fenster.Fenster:
    roh = [w for w in fenster._fl_sichtbar_roh() if keys.ist_projektfenster(w["titel"], projekt)]
    if len(roh) != 1:
        raise clicks.FensterNichtGefunden("FLs Projektfenster steht nicht genau einmal auf dem Bildschirm (%d Treffer); so "
                                          "kalibriere ich nicht. Nichts geklickt." % len(roh))
    return fenster._fenster(roh[0], [])


def _fokus_vorher(bridge, karten: list) -> tuple | None:
    """Das Hauptfenster, das vor dem Kalibrieren im Fokus war (wid, Name), um es danach wieder nach vorne zu holen."""
    innen = [(rec.consts()[k.erkennung["wid"]], k.fenster) for k in karten if k.erkennung["art"] == "innen"]
    try:
        r = bridge.batch([{"fn": "ui.getFocused", "args": [w]} for w, _ in innen]) if innen else []
    except FLCallError:
        return None
    return next((t for t, v in zip(innen, r) if v == 1), None)


def _eine(bridge, k: clicks.Karte, f: fenster.Fenster, z: _Zeiger, ref: dict, ende: float, fl_version: str,
          lagen: dict) -> tuple[str, bool]:
    """Kalibriert eine Karte: (Ergebnistext, ob neue Bilder abgelegt wurden). lagen bekommt die belegte Lage."""
    art = k.erkennung["art"]
    if art == "os_plugin" and _plugin_im_fokus(bridge) != k.fenster:     # direkt davor noch einmal: Editor im Fokus?
        return NICHT_OFFEN, False
    if art == "innen":
        wid = rec.consts()[k.erkennung["wid"]]
        try:
            keys.fenster_fokussieren(bridge, wid, k.fenster)
        except AussenFehler as e:
            return NICHT_FOKUS % str(e)[:2 * fenster.TITEL_MAX], False
        if bridge.call("ui.getFocused", wid) != 1:
            return NICHT_FOKUS % "FL meldet es nicht als fokussiert", False
    if not keys.is_fl_frontmost():
        raise KalibrierenAbgebrochen(NICHT_VORNE)
    try:                                            # a) der Anker trifft: nichts zu tun
        bild, rect, kv = clicks._anker_rect(k, f, mit_varianten=True)
        lagen[k.name] = aussehen._erkannt(k, kv.variante, rect, f)
        return OK + ("" if kv.variante == "original" else " (kalibrierte Fassung)"), False
    except clicks.FensterNichtGefunden as e:
        if (getattr(e, "treffer", 0) or 0) > 1:
            return MEHRDEUTIG % e.treffer, False
        bild = getattr(e, "bild", None) or fenster._bild_von(f)
    if "anker_ende" in k.erkennung:
        return NICHT_ENDE, False
    elemente = hinweis_elemente(k)
    if len(elemente) < MIN_ELEMENTE:
        return ZU_WENIG % (len(elemente), MIN_ELEMENTE), False
    alt = ref["fenster"].get(k.name)
    zuletzt = ((f.rahmen[0] + alt["ursprung"][0], f.rahmen[1] + alt["ursprung"][1])
               if isinstance(alt, dict) and isinstance(alt.get("ursprung"), list) else None)
    ursprung, versucht, ungenau = None, [], False

    def pruefen(grob: tuple, radius: int) -> tuple | None:
        """Die genau belegten Orte nahe grob (genau), jeder über die Hinweistexte belegt; der erste, der passt."""
        nonlocal ungenau
        orte = genau(k, bild, f, grob, radius)
        ungenau = ungenau or not orte
        for o in orte:
            if o not in versucht:
                versucht.append(o)
                if belegen(z, f, o, elemente):
                    return o
        return None
    if zuletzt is not None:                         # b) die zuletzt bekannte Lage
        ursprung = pruefen(zuletzt, FEIN_B)
    kand = kandidaten(k, bild, f) if ursprung is None else []
    for grob, _ in kand:                            # b2) Stellen aus dem Kantenmuster des alten Ankers (ohne Maus gesucht)
        ursprung = pruefen(grob, FEIN_B)
        if ursprung is not None:
            break
    frist = 0.0
    if ursprung is None:                            # c) grobe Hinweis-Suche, ringförmig um die beste Vermutung
        frist = min(SUCH_FRIST, ende - time.monotonic())
        nahe = zuletzt or (kand[0][0] if kand else None)
        for grob in (grob_suchen(z, f, elemente, nahe, frist) if frist > 0 else []):
            ursprung = pruefen(grob, FEIN_C)
            if ursprung is not None:
                break
    if ursprung is None:
        if ungenau and not versucht:
            return NICHT_GENAU, False
        return NICHT_BELEGT % ("" if frist > 0 or versucht else "; keine Zeit mehr für die grobe Suche"), False
    z.weg(_fern(k, f, ursprung, elemente))          # Zeiger weg vom Fenster, dann zwei frische Bilder
    # FL blendet den Hover-Rahmen des letzten Elements erst aus. Live 16.12.: Sein Rest stand in der ersten Spalte des
    # neuen Ankerbilds (FLEX, Fruity Scratcher), und finde_anker, das eine Zeile genau gleich verlangt, traf nie mehr
    fenster._warten(clicks.BILD_FRIST)
    b1 = fenster._bild_von(f)
    fenster._warten(clicks.ANKER_TAKT)
    b2 = fenster._bild_von(f)
    neue, gesperrt, fehler = schneiden(k, f, ursprung, b1, b2)
    if fehler:
        return "nicht möglich (%s)" % fehler, False
    fehler = ablegen(k, f, ursprung, b1, neue, gesperrt, fl_version)
    if fehler:
        return "nicht möglich (%s)" % fehler, False
    lagen[k.name] = aussehen._erkannt(k, "kalibriert", _rect(f, ursprung), f)
    if gesperrt:
        return KALIBRIERT + " (gesperrt, darin klicke ich nicht: %s)" % "; ".join(
            "%s: %s" % (n, g) for n, g in sorted(gesperrt.items())), True
    return KALIBRIERT, True


def _referenz_nachziehen(bridge, f, fokus, ergebnis: dict, lagen: dict, neu: bool, abbruch: str | None) -> str | None:
    """Nach dem Kalibrieren, auch nach einem Abbruch: aussehen.json stimmig halten. Lief alles durch, das vorher
    fokussierte Fenster wieder nach vorne und die Referenz aus einem frischen Bild (aussehen.nach_kalibrieren). Brach es
    ab, nachdem schon Karten abgelegt waren, aussehen.nach_abbruch. Gibt den (neuen) Grund eines Abbruchs zurück."""
    try:
        if abbruch is not None:
            if neu:
                aussehen.nach_abbruch(ergebnis, lagen)
            return abbruch
        if f is None:
            return abbruch
        if fokus is not None:
            try:
                keys.fenster_fokussieren(bridge, *fokus)
            except Exception:       # nur Ordnung: das vorher fokussierte Fenster wieder vorne
                pass
        bild, *versetzt = fenster._phasen(f, fenster._bild_von(f))
        frisch = aussehen.pruefen(bild, f, aktiv=True, versetzt=tuple(versetzt))
        treffer = [l["variante"] for l in lagen.values() if l.get("status") == "erkannt"]
        variante = max(sorted(set(treffer)), key=treffer.count) if treffer else None
        if any(str(w).startswith("nicht möglich") for w in ergebnis.values()):
            variante = None         # nur teilweise belegt: die neue Palette gehört keinem Aussehen (Phase 8, A4-4)
        aussehen.nach_kalibrieren(dataclasses.replace(frisch, fenster={**frisch.fenster, **lagen}), ergebnis,
                                  "kalibriert" if neu else variante, neu)
        return None
    except Exception as e:          # die Karten sind schon abgelegt; nur die Referenz fehlt dann
        try:
            aussehen.vergessen()
        finally:
            return (abbruch + " " if abbruch else "") + "Die Referenz (aussehen.json) ließ sich nicht nachziehen: %s" % e


def nicht_kalibriert_text() -> str:
    popups = len(list((clicks.KARTEN / "popups").glob("*.json")))
    dialoge = len(list((clicks.KARTEN / "settings").glob("*.json")))
    return ("Popups (%d Karten) und Einstellungsdialoge (%d): nicht kalibriert. Ein Popup öffnet nur ein Klick, und beim "
            "Kalibrieren klicke ich nie. Passt im neuen Aussehen das Bild einer Zeile nicht mehr, klicke ich darin nicht: "
            "Das Popup ist dann nur geöffnet, ich schließe es wieder und sage es. Im Standard-Aussehen gehen sie wie "
            "bisher." % (popups, dialoge))


def kalibrieren(bridge, karten: list[str] | None = None, *, darf_nach_vorne: bool = True) -> dict:
    """Kalibriert die Karten im Projektfenster (karten: nur diese Namen). Bewegt den Zeiger, klickt nie. Ergebnis:
    {"status": ok | teilweise | abgebrochen | fehler, "karten": {Name: „ok“, „kalibriert“, „nicht möglich (Grund)“ oder
    „nicht geprüft (Grund)“}, "nicht_kalibriert": Text zu Popups und Dialogen, "hinweis": kurz für den Nutzer}."""
    ergebnis: dict = {}
    lagen: dict = {}
    neu, z, f, abbruch, fokus, durch = False, None, None, None, None, False
    # Ein Vordergrund wie für einen Satz: FL kommt darüber nach vorne (vorige App gemerkt), am Ende bekommt die vorige
    # App ihn zurück; sonst landete das nächste Diktat in FL (Phase 8, B-6)
    keys.satz_beginn(fenster._Vorne(darf_nach_vorne))
    try:
        k0 = clicks.kontext(bridge)
        liste, ergebnis = ziele(bridge, karten)
        fenster._benutzer_ruhig()
        keys._vorne_sichern(darf_nach_vorne)
        keys._kein_dialog(hauptfenster=True, projekt=k0.projekt)
        f = _projektfenster(k0.projekt)
        fokus = _fokus_vorher(bridge, liste)
        z = _Zeiger(bridge, f)
        ref, ende = aussehen.laden(), time.monotonic() + GESAMT_FRIST
        for k in liste:
            ergebnis[k.name], ist_neu = _eine(bridge, k, f, z, ref, ende, k0.fl_version, lagen)
            neu |= ist_neu
        durch = True
    except (AussenFehler, FLCallError, FLNichtGesendet, OSError) as e:
        abbruch = str(e)
    finally:                # auch bei einem unerwarteten Fehler: Zeiger zurück, Zwischenspeicher leer, Referenz stimmig
        try:
            if z is not None:
                z.zurueck()
        finally:
            clicks._KAL_CACHE.clear()
            try:            # das frische Bild der Referenz braucht FL noch vorne; erst danach zurück an die vorige App
                abbruch = _referenz_nachziehen(bridge, f, fokus, ergebnis, lagen, neu,
                                               abbruch if abbruch is not None or durch else "unerwarteter Fehler")
            finally:
                vorne = keys.satz_ende(lassen=False)
    werte = list(ergebnis.values())
    gut = [w for w in werte if w.startswith((OK, KALIBRIERT))]
    status = ("abgebrochen" if abbruch else "ok" if werte and len(gut) == len(werte) else "teilweise" if gut else "fehler")
    teile = ["%s: %s" % (n, w) for n, w in sorted(ergebnis.items())]
    hinweis = ("Kalibrieren %s. %s" % ({"ok": "fertig", "teilweise": "fertig, nicht alles ging", "fehler": "ohne Ergebnis",
                                        "abgebrochen": "abgebrochen"}[status], "; ".join(teile) + "." if teile else ""))
    if abbruch:
        hinweis += " Grund: %s" % abbruch
    return {"status": status, "karten": ergebnis, "nicht_kalibriert": nicht_kalibriert_text(),
            "hinweis": hinweis.strip() + " Geklickt habe ich nichts.", **vorne}


def ins_repo(karten: list[str], fl_version: str) -> dict[str, str]:
    """Übernimmt die neuen Bilder der Überlagerung fest in die Karte im Repo (nur tools/kalibrieren.py ins-repo, nie der
    Server): nach einem FL-Update, wenn FL im gewohnten Theme anders zeichnet. Dann reicht die eine Überlagerung je Karte
    wieder für ein anderes Theme. Nur eine gültige Überlagerung (clicks.kalibriert), ohne gesperrte Elemente und gemessen
    mit fl_version (Stand der Plattform). Kopiert werden nur die Bilder unter „neu“ (gleiche Namen, Größe und Lage); die
    Kartendatei bleibt, wie sie ist. Danach wird die Überlagerung gelöscht. Fasst FL nicht an. Gibt je Karte
    „übernommen: …“ zurück oder „nicht übernommen: <Grund>“ (dann ist nichts kopiert)."""
    ergebnis = {}
    for name in karten:
        try:
            k = clicks.load_map(name, None, clicks.KARTEN)
        except clicks.KartenFehler as e:
            ergebnis[name] = "nicht übernommen: %s" % e
            continue
        v = clicks.kalibriert(k)
        try:
            meta = clicks.json_lesen((v.ordner / clicks.KOPF).read_text(encoding="utf-8")) if v else None
        except (OSError, ValueError):
            meta = None
        neu = meta.get("neu") if isinstance(meta, dict) else None
        if not isinstance(neu, list) or not neu:
            ergebnis[name] = "nicht übernommen: keine gültige kalibrierte Fassung mit neuen Bildern"
        elif meta.get("gesperrt"):
            ergebnis[name] = "nicht übernommen: gesperrt sind %s" % ", ".join(map(str, meta["gesperrt"]))
        elif meta.get("fl_version") != fl_version:
            ergebnis[name] = "nicht übernommen: kalibriert mit FL %s, der Stand ist FL %s" % (meta.get("fl_version"),
                                                                                                fl_version)
        elif not set(neu) <= set(bilder_der_karte(k)):
            ergebnis[name] = "nicht übernommen: die Überlagerung nennt Bilder, die die Karte nicht kennt"
        else:
            for datei in neu:
                shutil.copyfile(v.ordner / datei, k.ordner / datei)
            ergebnis[name] = "übernommen: %s" % ", ".join(neu)
    zuruecksetzen([n for n, w in ergebnis.items() if w.startswith("übernommen")])
    return ergebnis


def zuruecksetzen(karten: list[str] | None = None) -> list[str]:
    """Löscht die Überlagerung (alle oder nur diese Karten): Danach gelten wieder nur die Bilder im Repo. Fasst FL nicht
    an. Gibt die Namen zurück, deren Überlagerung gelöscht wurde."""
    wurzel = clicks.kalibriert_ordner()
    if karten is None:
        karten = sorted(str(p.parent.relative_to(wurzel)) for p in wurzel.rglob(clicks.KOPF)
                        if not any(teil.startswith(".") for teil in p.relative_to(wurzel).parts)) if wurzel.is_dir() else []
    weg = []
    for name in karten:
        try:
            ordner = clicks.ueberlagerung(name)
        except clicks.KartenFehler:
            continue
        if ordner.is_dir():
            shutil.rmtree(ordner)
            weg.append(name)
    clicks._KAL_CACHE.clear()
    if not (wurzel.is_dir() and any(wurzel.rglob(clicks.KOPF))):
        aussehen.kalibriert_vergessen()
    else:
        aussehen.vergessen()
    return weg
