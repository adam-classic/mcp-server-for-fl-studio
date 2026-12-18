"""Layout-Melder (Phase 7, Anforderung 2 vom 20.11.): erkennt selbst, dass
der Nutzer in FL ein anderes Theme gewählt, die Werkzeugleiste umgebaut oder die Fenster anders angeordnet hat, und fragt,
ob kurz kalibriert werden soll (fl_mcp.kalibrieren). Der Melder bewegt nie die Maus und klickt nie: Er liest nur das Bild
des Projektfensters (Window Server) und seine eigene Referenz im Datenordner. Feste Regel für Claude:
skills/fl-studio/SKILL.md, Abschnitt „Theme oder Layout geändert“.

Fingerabdruck (pruefen):
- Farben: die Palette der häufigsten Farben im Bild des Projektfensters nach grober Stufung (16 Stufen je Kanal, jedes
  RASTER-te Pixel in beiden Richtungen, nur Farben ab ANTEIL_MIN der Fläche). Wechselnder Inhalt (Clips, Pegel,
  Zeitanzeige, ein Plugin mit eigenen Farben, ein breiter Mixer) verschiebt nur Anteile; ein anderes Theme ändert die
  Farben selbst. Verglichen wird, welcher Anteil der jetzigen Palette in einer bekannten liegt (deckung, NAH Stufen je
  Kanal Spiel); ab GLEICH ist es dasselbe Aussehen.
- Fenster: je Karte im Projektfenster (data/clickmaps/*.json der Arten innen, os_plugin, os_kanal), ob ihr Anker jetzt
  genau einmal trifft, erst mit der Originalkarte, dann mit der kalibrierten Fassung (clicks.varianten), und ihr
  Rechteck relativ zum Projektfenster, verglichen mit dem zuletzt bekannten.

Referenz: pfade.daten()/aussehen.json, nie im Repo. Darin die bekannten Aussehen („original“: die Bilder der Karten im
Repo trafen; „kalibriert“: die Überlagerung traf) je mit ihrer Palette, die Größe des Projektfensters, das zuletzt bekannte
Rechteck jedes Unterfensters und das Ergebnis des letzten Kalibrierens. Sie entsteht beim ersten erfolgreichen Abgleich
vor einem Klick (der Anker des Zielfensters trifft: Die Farben gehören dann zu dem Aussehen, dessen Bilder trafen) und
beim Kalibrieren. Wer zum Standard-Theme zurückgeht, trifft wieder das bekannte Aussehen „original“: kein neues Kalibrieren.

Wann er anschlägt (Befund.sperrt): Die Farben passen zu keinem bekannten Aussehen (dann für jedes Fenster im
Projektfenster), oder das Zielfenster ist nicht oder mehrdeutig zu erkennen. Nur Hinweise, ohne Sperre: Alle erkannten
Fenster liegen um denselben Versatz verschoben (wohl die Werkzeugleiste), FLs Fenster ist anders groß, ein einzelnes
Fenster liegt anders (der Nutzer ordnet um; die Anker finden es trotzdem).

Takt in der Klick-Route (vor_dem_klick): vor dem ersten Klick je FL-Prozess (pid) und Projekt (Titel des
Projektfensters: ein anderes Projekt in derselben FL-Sitzung gleicht neu ab) und danach höchstens alle TAKT Sekunden der
volle Abgleich; dazwischen merkt er sich nur die Lage des Zielfensters. Ein Abgleich, der anschlägt, zählt nicht als
erledigt: Der nächste Klick prüft wieder, bis kalibriert ist oder das Aussehen wieder bekannt ist.
"""

import copy
import json
import os
import time
from collections import Counter
from dataclasses import dataclass

from fl_mcp import pfade
from fl_mcp.routes import clicks, fenster, menubar

DATEI = "aussehen.json"
TAKT = 600.0            # s: höchstens so oft der volle Abgleich vor einem Klick (je FL-Prozess)
RASTER = 4              # jedes 4. Pixel in x und y zählt (ein Bild 1440 × 875: rund 79 000 Pixel)
STUFEN_BITS = 4         # 16 Stufen je Kanal (Breite 16)
ANTEIL_MIN = 0.005      # eine Farbe gehört zur Palette ab 0,5 % der Fläche (Text, Kanten und Pegel fallen heraus)
PALETTE_MAX = 32
NAH = 1                 # Stufen je Kanal, um die eine Farbe abweichen darf und noch als bekannt gilt (rund 16 bis 31 Werte)
GLEICH = 0.6            # so viel der jetzigen Palette muss in einer bekannten liegen
VERSATZ_MIN = 2.0       # Punkte: weniger zählt nicht als verschoben

FRAGE = "Soll ich kurz kalibrieren und prüfen, ob dadurch eine Funktion eingeschränkt ist?"
FARBEN_ANDERS = "Die Farben von FL sind anders als bisher (wohl ein anderes Theme)."
PROJEKT_ANDERS = "FLs Fenster ist anders groß als zuletzt (%d × %d statt %d × %d Punkte)."
NICHT_ERKANNT = "Das Fenster „%s“ ist nicht zu erkennen (verdeckt, anders angeordnet oder anders gezeichnet)."
MEHRDEUTIG = "Das Fenster „%s“ ist nicht eindeutig zu erkennen (%d Stellen passen)."
ANDERS_GROSS = "Das Fenster „%s“ ist anders groß als zuletzt (%g × %g statt %g × %g Punkte)."
ALLE_VERSCHOBEN = ("Alle erkannten Fenster liegen um %+d, %+d Punkte verschoben (wohl ist die Werkzeugleiste umgebaut "
                   "oder ein- bzw. ausgeblendet).")
VERSCHOBEN = "Das Fenster „%s“ liegt anders als zuletzt (um %+d, %+d Punkte)."
WIE_BEKANNT = "Das Aussehen von FL ist wie bekannt; nichts zu kalibrieren."
OHNE_REFERENZ = ("Ein bekanntes Aussehen gibt es noch nicht; es entsteht beim ersten Klick, dessen Fenster erkannt wird, "
                 "oder beim Kalibrieren.")
ALLE_FENSTER = "in den Fenstern im Projektfenster (Mixer, Channel Rack, Playlist, Piano Roll, Browser, Editoren)"
HINTEN = (" FL liegt gerade hinten und zeichnet seine Fenster dann blasser; sicher ist der Abgleich erst vor einem Klick "
          "(dann ist FL vorne).")
HINWEIS_ARTEN = ("alle_verschoben", "projektfenster_anders_gross")      # Hinweise, die die Klick-Route weitergibt

_STUFE = bytes(v >> (8 - STUFEN_BITS) for v in range(256))
_TAKT: dict = {}        # (Datenordner, pid, Projekttitel) -> Uhr des letzten Abgleichs, der nicht anschlug
_OFFEN: list = []       # Hinweise ohne Sperre aus der Klick-Route; der Server hängt sie an die nächste Antwort
_AUSFALL = {"gemeldet": False}      # ein Ausfall des Melders wird je Prozess einmal gemeldet
AUSGEFALLEN = ("Aussehen: Der Layout-Melder ist ausgefallen (%s); ob Theme oder Layout geändert sind, prüft er gerade "
               "nicht. Geklickt wird weiter nur nach den Prüfungen der Klick-Route (Anker, Hinweistext, Referenzbild). "
               "Diese Meldung kommt einmal je Start des Servers.")


def _uhr() -> float:
    return time.monotonic()


def _jetzt() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _fl_pid():
    """FLs pid (menubar.fl_pid), None wenn nicht lesbar: Dann gilt der Takt für „ohne pid“."""
    try:
        return menubar.fl_pid()
    except Exception:
        return None


# --- Fingerabdruck: Farben ---

def palette(bild: fenster.Bild) -> list[list]:
    """Die Palette des Bilds: [[r, g, b, anteil], …] in Stufen 0 bis 15 je Kanal, häufigste zuerst; nur Farben ab
    ANTEIL_MIN der gezählten Pixel, höchstens PALETTE_MAX. Gezählt wird jedes RASTER-te Pixel in beiden Richtungen."""
    zaehler, n, schritt = Counter(), 0, 4 * RASTER
    for y in range(0, bild.hoehe, RASTER):
        zeile = bild.rgba[y * bild.zeile:y * bild.zeile + 4 * bild.breite]
        r, g, b = (zeile[k::schritt].translate(_STUFE) for k in range(3))
        zaehler.update(zip(r, g, b))
        n += len(r)
    if not n:
        return []
    return [[r, g, b, round(c / n, 4)] for (r, g, b), c in zaehler.most_common(PALETTE_MAX) if c / n >= ANTEIL_MIN]


def _nah(a, b) -> bool:
    return max(abs(a[i] - b[i]) for i in range(3)) <= NAH


def deckung(jetzt: list, bekannt: list) -> float | None:
    """Welcher Anteil der Palette jetzt (gewichtet mit den Anteilen) in der Palette bekannt liegt (NAH Stufen Spiel je
    Kanal); None, wenn eine der beiden leer ist."""
    gesamt = sum(f[3] for f in jetzt)
    if not jetzt or not bekannt or gesamt <= 0:
        return None
    return sum(f[3] for f in jetzt if any(_nah(f, k) for k in bekannt)) / gesamt


def _paletten(ref: dict) -> dict:
    return {n: a["palette"] for n, a in ref["aussehen"].items()
            if isinstance(a, dict) and isinstance(a.get("palette"), list) and a["palette"]}


def farben(bild: fenster.Bild, ref: dict) -> tuple[str, float | None, str | None, list]:
    """(Urteil „gleich“, „anders“ oder „unbekannt“, beste Deckung, das passende bekannte Aussehen, die Palette jetzt)."""
    jetzt = palette(bild)
    werte = {n: w for n, p in _paletten(ref).items() if (w := deckung(jetzt, p)) is not None}
    if not werte:
        return "unbekannt", None, None, jetzt
    beste = max(sorted(werte), key=werte.get)
    if werte[beste] >= GLEICH:
        return "gleich", werte[beste], beste, jetzt
    return "anders", werte[beste], None, jetzt


# --- Referenz im Datenordner ---

def _pfad():
    return pfade.daten() / DATEI


def laden() -> dict:
    """Die Referenz; fehlt sie oder ist sie unlesbar, eine leere (nie ein Fehler)."""
    try:
        d = json.loads(_pfad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = None
    if not isinstance(d, dict) or d.get("version") != 1:
        d = {"version": 1}
    for n in ("aussehen", "fenster"):
        if not isinstance(d.get(n), dict):
            d[n] = {}
    return d


def schreiben(d: dict) -> None:
    """Über eine Nachbardatei und os.replace (nie eine halbe Datei)."""
    p = _pfad()
    p.parent.mkdir(parents=True, exist_ok=True)
    neu = p.with_name(p.name + ".neu")
    neu.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(neu, p)


# --- Fingerabdruck: Fenster ---

def hauptkarten() -> list:
    """Die Karten der Unterfenster im Projektfenster: data/clickmaps/*.json ohne Unterordner, Arten innen, os_plugin,
    os_kanal (Plugin-Editoren liegen in plugins/ und zählen nur als Zielfenster). Eine ungültige Karte zählt nicht."""
    aus = []
    for p in sorted(clicks.KARTEN.glob("*.json")):
        if p.name.startswith("_"):
            continue
        try:
            k = clicks.load_map(p.stem, None, clicks.KARTEN)
        except clicks.KartenFehler:
            continue
        if k.erkennung["art"] in clicks.IM_PROJEKTFENSTER:
            aus.append(k)
    return aus


def _erkannt(k, variante: str, rect: tuple, projekt: fenster.Fenster) -> dict:
    return {"fenster": k.fenster, "status": "erkannt", "variante": variante,
            "ursprung": [round(rect[0] - projekt.rahmen[0], 1), round(rect[1] - projekt.rahmen[1], 1)],
            "groesse": [round(rect[2], 1), round(rect[3], 1)], "ende": "anker_ende" in k.erkennung}


def lage(k, projekt: fenster.Fenster, *bilder: fenster.Bild) -> dict:
    """Wo das Fenster der Karte k im Bild des Projektfensters steht (bilder: dazu die versetzten, fenster._phasen; das erste,
    in dem es steht, gilt): {"fenster", "status": erkannt | nicht_erkannt |
    mehrdeutig}; bei erkannt dazu "variante" (welche Fassung traf), "ursprung" (relativ zum Projektfenster), "groesse" und
    "ende" (die Größe ist über anker_ende belegt). Erst die Originalkarte, dann die kalibrierte Fassung."""
    mehr = 0
    for kv, bild in ((kv, b) for kv in clicks.varianten(k) for b in bilder):
        try:
            rect = clicks.innen_rect(kv, projekt, bild)
        except clicks.FensterNichtGefunden as e:
            mehr = max(mehr, getattr(e, "treffer", 0) or 0)
            continue
        except clicks.KartenFehler:
            continue
        return _erkannt(k, kv.variante, rect, projekt)
    return {"fenster": k.fenster, "status": "mehrdeutig" if mehr > 1 else "nicht_erkannt", "treffer": mehr}


# --- Befund ---

@dataclass(frozen=True)
class Teil:
    """Ein Teilbefund: art (farben, projektfenster_anders_gross, fenster_nicht_erkannt, fenster_mehrdeutig,
    fenster_anders_gross, alle_verschoben, fenster_verschoben, ohne_referenz), ein kurzer Satz, die Karte (None: alle) und
    ob er dort das Klicken sperrt."""
    art: str
    text: str
    karte: str | None = None
    sperrt: bool = False


@dataclass(frozen=True)
class Befund:
    farben: str                 # gleich, anders, unbekannt
    deckung: float | None
    aussehen: str | None        # das bekannte Aussehen, zu dem die Farben passen (original, kalibriert)
    fenster: dict               # Kartenname -> lage
    teile: tuple = ()
    aktiv: bool = True          # FL war vorne (nur dann zeichnet FL seine Fenster wie beim Messen)
    palette: tuple = ()
    projekt: tuple = ()         # Größe des Projektfensters (Punkte)

    def sperrt(self, karte: str) -> bool:
        """Schlägt der Melder für diese Karte an (dann wird dort nicht geklickt)?"""
        return any(t.sperrt and (t.karte is None or t.karte == karte) for t in self.teile)

    @property
    def anschlag(self) -> bool:
        return any(t.sperrt for t in self.teile)

    @property
    def betroffen(self) -> list[str]:
        if any(t.sperrt and t.karte is None for t in self.teile):
            return sorted(self.fenster)
        return sorted({t.karte for t in self.teile if t.sperrt and t.karte})

    def daten(self) -> dict:
        return {"farben": self.farben, "deckung": None if self.deckung is None else round(self.deckung, 2),
                "aussehen": self.aussehen, "fl_vorne": self.aktiv,
                "fenster": {n: {f: v for f, v in l.items() if f != "ende"} for n, l in self.fenster.items()},
                "teilbefunde": [{"art": t.art, "text": t.text, "karte": t.karte, "sperrt": t.sperrt} for t in self.teile],
                "betroffen": self.betroffen, "anschlag": self.anschlag}


def pruefen(bild: fenster.Bild, projekt: fenster.Fenster, aktiv: bool = True, ziel=None, ziel_rect: tuple | None = None,
            ref: dict | None = None, karten: list | None = None, versetzt: tuple = ()) -> Befund:
    """Der Befund aus dem Bild des Projektfensters (nur lesen, keine Maus, keine Brücke); versetzt: dasselbe Fenster mit
    den übrigen Versätzen (fenster._phasen), für Unterfenster auf einem halben Punkt. ziel: die Karte, in die
    geklickt werden soll (auch eine kalibrierte Fassung oder ein Plugin-Editor), ziel_rect: ihr Rechteck, wenn die
    Klick-Route es schon bestimmt hat. karten: statt der Hauptkarten (Tests). Teilbefunde und Sperren: Modulkopf."""
    ref = laden() if ref is None else ref
    karten = hauptkarten() if karten is None else list(karten)
    if ziel is not None and all(k.name != ziel.name for k in karten):
        karten.append(ziel)
    lagen = {}
    for k in karten:
        if ziel is not None and ziel_rect is not None and k.name == ziel.name:
            lagen[k.name] = _erkannt(k, ziel.variante, ziel_rect, projekt)
        else:
            lagen[k.name] = lage(k, projekt, bild, *versetzt)
    urteil, deck, bekannt, jetzt = farben(bild, ref)
    teile = []
    if urteil == "anders":
        teile.append(Teil("farben", FARBEN_ANDERS, None, True))
    elif urteil == "unbekannt" and not _paletten(ref):
        teile.append(Teil("ohne_referenz", OHNE_REFERENZ))
    groesse = (round(projekt.rahmen[2]), round(projekt.rahmen[3]))
    alt_gr = ref.get("projektfenster")
    if isinstance(alt_gr, list) and len(alt_gr) == 2 and tuple(alt_gr) != groesse:
        teile.append(Teil("projektfenster_anders_gross", PROJEKT_ANDERS % (*groesse, *alt_gr)))
    versaetze = {}
    for name, l in lagen.items():
        alt = ref["fenster"].get(name) if isinstance(ref["fenster"].get(name), dict) else None
        if l["status"] == "mehrdeutig":
            teile.append(Teil("fenster_mehrdeutig", MEHRDEUTIG % (l["fenster"], l["treffer"]), name, True))
        elif l["status"] == "nicht_erkannt" and ziel is not None and name == ziel.name:
            teile.append(Teil("fenster_nicht_erkannt", NICHT_ERKANNT % l["fenster"], name, True))
        elif l["status"] == "erkannt" and alt is not None:
            if l["ende"] and alt.get("ende") and isinstance(alt.get("groesse"), list) and alt["groesse"] != l["groesse"]:
                teile.append(Teil("fenster_anders_gross", ANDERS_GROSS % (l["fenster"], *l["groesse"], *alt["groesse"]), name))
            if isinstance(alt.get("ursprung"), list) and len(alt["ursprung"]) == 2:
                versaetze[name] = (l["ursprung"][0] - alt["ursprung"][0], l["ursprung"][1] - alt["ursprung"][1])
    bewegt = {n: v for n, v in versaetze.items() if max(abs(v[0]), abs(v[1])) >= VERSATZ_MIN}
    if len(versaetze) >= 2 and len(bewegt) == len(versaetze) and len({(round(v[0]), round(v[1])) for v in bewegt.values()}) == 1:
        v = next(iter(bewegt.values()))
        teile.append(Teil("alle_verschoben", ALLE_VERSCHOBEN % (round(v[0]), round(v[1]))))
    else:
        teile += [Teil("fenster_verschoben", VERSCHOBEN % (lagen[n]["fenster"], round(v[0]), round(v[1])), n)
                  for n, v in sorted(bewegt.items())]
    return Befund(urteil, deck, bekannt, lagen, tuple(teile), aktiv, tuple(tuple(f) for f in jetzt), groesse)


def _aufzaehlung(teile: list[str]) -> str:
    return teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]


def meldung(b: Befund) -> str:
    """Die kurze Meldung für den Nutzer: was sich geändert hat, die Frage, ob kurz kalibriert werden soll, und (wenn der
    Melder anschlägt) wo bis dahin nicht geklickt wird."""
    sperren = [t for t in b.teile if t.sperrt]
    hinweise = [t for t in b.teile if not t.sperrt and t.art != "ohne_referenz"]
    if not sperren and not hinweise:
        return OHNE_REFERENZ if any(t.art == "ohne_referenz" for t in b.teile) else WIE_BEKANNT
    text = "Hier hat sich etwas geändert: %s %s" % (" ".join(t.text for t in sperren + hinweise), FRAGE)
    if not sperren:
        return text
    if any(t.karte is None for t in sperren):
        wo = ALLE_FENSTER
    else:
        namen = list(dict.fromkeys("„%s“" % b.fenster.get(t.karte, {}).get("fenster", t.karte) for t in sperren))
        wo = ("im Fenster %s" if len(namen) == 1 else "in den Fenstern %s") % _aufzaehlung(namen)
    return "%s Bis dahin klicke ich %s nicht." % (text, wo)


# --- Takt und Lernen (Klick-Route) ---

def faellig(pid, projekt: str = "") -> bool:
    """Ist der volle Abgleich dran: der erste für diesen FL-Prozess und dieses Projekt (Titel des Projektfensters), oder
    der letzte ist TAKT s her?"""
    t = _TAKT.get((str(pfade.daten()), pid, projekt))
    return t is None or _uhr() - t >= TAKT


def erledigt(pid, projekt: str = "") -> None:
    _TAKT[(str(pfade.daten()), pid, projekt)] = _uhr()


def melder_ausgefallen(fehler: Exception) -> None:
    """Der Melder warf vor einem Klick etwas anderes als LayoutGeaendert: einmal je Prozess als Hinweis in die nächste
    Antwort (offene_meldung), nie lautlos. Der Klick geht nur mit den Prüfungen der Route weiter."""
    if not _AUSFALL["gemeldet"]:
        _AUSFALL["gemeldet"] = True
        _OFFEN.append(AUSGEFALLEN % ("%s: %s" % (type(fehler).__name__, str(fehler)[:fenster.TITEL_MAX])))


def vergessen() -> None:
    """Der nächste Klick gleicht wieder voll ab (nach dem Kalibrieren oder Zurücksetzen)."""
    _TAKT.clear()


def _palette_von(ref: dict, variante: str) -> list:
    a = ref["aussehen"].get(variante)
    return a["palette"] if isinstance(a, dict) and isinstance(a.get("palette"), list) else []


def _lage_eintrag(l: dict) -> dict:
    return {"ursprung": l["ursprung"], "groesse": l["groesse"], "ende": l["ende"], "variante": l["variante"],
            "zeit": _jetzt()}


def lernen(b: Befund, variante: str, ref: dict | None = None) -> None:
    """Nach einem Abgleich, der für das Zielfenster nicht anschlug: Größe des Projektfensters und Lage jedes erkannten
    Fensters merken; hat das Aussehen der Fassung, deren Anker traf (variante), noch keine Palette, wird die jetzige
    seine. Schreibt nur, wenn sich etwas geändert hat."""
    ref = laden() if ref is None else ref
    vorher = copy.deepcopy(ref)
    ref["projektfenster"] = list(b.projekt)
    for name, l in b.fenster.items():
        if l["status"] == "erkannt":
            alt = ref["fenster"].get(name)
            if not isinstance(alt, dict) or any(alt.get(f) != l[f] for f in ("ursprung", "groesse", "variante")):
                ref["fenster"][name] = _lage_eintrag(l)
    if b.farben != "gleich" and not _palette_von(ref, variante) and b.palette:
        ref["aussehen"][variante] = {"palette": [list(f) for f in b.palette], "seit": _jetzt()}
    if ref != vorher:
        schreiben(ref)


def _lage_merken(k, f: fenster.Fenster, rect: tuple) -> None:
    """Zwischen zwei Abgleichen: nur die Lage des Zielfensters, geschrieben nur, wenn sie anders ist als bekannt."""
    ref = laden()
    l = _erkannt(k, k.variante, rect, f)
    alt = ref["fenster"].get(k.name)
    if not isinstance(alt, dict) or any(alt.get(n) != l[n] for n in ("ursprung", "groesse", "variante")):
        ref["fenster"][k.name] = _lage_eintrag(l)
        schreiben(ref)


def vor_dem_klick(k, f: fenster.Fenster, bild: fenster.Bild, rect: tuple) -> None:
    """Die Klick-Route hat den Anker des Zielfensters k (der Fassung, die traf) im frischen Bild bild des
    Projektfensters f gefunden (rect), FL ist vorne, nichts hat sich bewegt. Ist der volle Abgleich fällig (faellig) und
    schlägt er für k an: clicks.LayoutGeaendert mit der Meldung, kein Klick. Ausnahme: Es sperren nur die Farben, und das
    Aussehen der Fassung, deren Anker traf, kennt noch keine Palette: Dann belegt dieser Treffer das Aussehen, es wird
    gelernt (erster Abgleich). Hinweise ohne Sperre (Werkzeugleiste, Fenstergröße) hält offene_meldung für die Antwort
    bereit."""
    pid, projekt = _fl_pid(), f.titel
    if not faellig(pid, projekt):
        _lage_merken(k, f, rect)
        return
    ref = laden()
    b = pruefen(bild, f, aktiv=True, ziel=k, ziel_rect=rect, ref=ref, versetzt=tuple(fenster._phasen(f, bild))[1:])
    gruende = [t for t in b.teile if t.sperrt and (t.karte is None or t.karte == k.name)]
    if gruende and not (all(t.art == "farben" for t in gruende) and not _palette_von(ref, k.variante)):
        raise clicks.LayoutGeaendert(meldung(b) + " Nichts geklickt.", b)
    lernen(b, k.variante, ref)
    hinweise = [t.text for t in b.teile if t.art in HINWEIS_ARTEN]
    if hinweise:
        _OFFEN.append("Aussehen: %s %s" % (" ".join(hinweise), FRAGE))
    erledigt(pid, projekt)


def offene_meldung() -> str | None:
    """Die Hinweise ohne Sperre seit der letzten Antwort (für die Warnung des Servers), danach leer."""
    if not _OFFEN:
        return None
    text = " ".join(dict.fromkeys(_OFFEN))
    _OFFEN.clear()
    return text


def diagnose(k, f: fenster.Fenster | None = None, bild: fenster.Bild | None = None) -> str:
    """Der Satz zu einem nicht erkannten Fenster (Klick-Route, jedes FensterNichtGefunden): „Mögliche Ursache: Theme oder
    Layout geändert. Kurz kalibrieren?“ und in Klammern, was der Melder dazu weiß (Farben, zuletzt bekannte Lage, letztes
    Kalibrieren). Mit Leerzeichen davor; nie ein Fehler, nie eine neue Aufnahme."""
    try:
        ref, teile = laden(), []
        if bild is not None:
            urteil, _, _, _ = farben(bild, ref)
            if urteil == "anders":
                teile.append("Die Farben sind anders als bisher, wohl ein anderes Theme.")
            elif urteil == "gleich":
                teile.append("Die Farben sind wie bisher; wohl ist das Fenster verdeckt, anders angeordnet oder zu.")
        alt = ref["fenster"].get(k.name)
        if isinstance(alt, dict) and isinstance(alt.get("ursprung"), list):
            teile.append("Zuletzt erkannt bei %g, %g im Projektfenster." % tuple(alt["ursprung"][:2]))
        kal = (ref.get("kalibrieren") or {}).get("ergebnis", {}).get(k.name) if isinstance(ref.get("kalibrieren"), dict) else None
        if isinstance(kal, str) and kal.startswith("nicht"):
            teile.append("Beim letzten Kalibrieren: %s." % kal.rstrip("."))
        return " %s%s" % (clicks.URSACHE, " (%s)" % " ".join(teile) if teile else "")
    except Exception:
        return " " + clicks.URSACHE


# --- Kalibrieren schreibt die Referenz neu ---

def _vereinigt(a: list, b: list) -> list:
    """Zwei Paletten zusammen: je Stufe der größere Anteil, häufigste zuerst, höchstens 2 × PALETTE_MAX."""
    alle: dict = {}
    for f in list(a) + list(b):
        alle[tuple(f[:3])] = max(alle.get(tuple(f[:3]), 0.0), f[3])
    return [[*c, s] for c, s in sorted(alle.items(), key=lambda t: (-t[1], t[0]))][:2 * PALETTE_MAX]


def nach_kalibrieren(b: Befund, ergebnis: dict, variante: str | None, neu: bool) -> None:
    """Die Referenz nach dem Kalibrieren: Lagen aus dem frischen Befund, Größe des Projektfensters, und die Palette:
    neu (eine Karte bekam neue Bilder) wird sie die des Aussehens „kalibriert“; sonst kommt sie zur Palette des Aussehens,
    dessen Bilder trafen (variante), dazu (so verschwindet ein Fehlalarm der Farben). Das Ergebnis je Karte wird gemerkt;
    der nächste Klick gleicht wieder voll ab."""
    ref = laden()
    ref["projektfenster"] = list(b.projekt)
    for name, l in b.fenster.items():
        if l["status"] == "erkannt":
            ref["fenster"][name] = _lage_eintrag(l)
    if b.palette:
        if neu:
            ref["aussehen"]["kalibriert"] = {"palette": [list(f) for f in b.palette], "seit": _jetzt()}
        elif variante is not None:
            ref["aussehen"][variante] = {"palette": _vereinigt(_palette_von(ref, variante), b.palette), "seit": _jetzt()}
    ref["kalibrieren"] = {"zeit": _jetzt(), "ergebnis": dict(ergebnis)}
    schreiben(ref)
    vergessen()


def nach_abbruch(ergebnis: dict, lagen: dict) -> None:
    """Das Kalibrieren brach ab, nachdem schon Karten neue Bilder bekamen: Die Palette des Aussehens „kalibriert“ gilt
    nicht mehr (sie stammt womöglich von einem früheren Theme) und wird vergessen; der nächste Klick, dessen kalibrierte
    Fassung trifft, lernt sie neu. Die belegten Lagen und das Ergebnis werden gemerkt, der Takt beginnt neu."""
    ref = laden()
    ref["aussehen"].pop("kalibriert", None)
    for name, l in lagen.items():
        if l.get("status") == "erkannt":
            ref["fenster"][name] = _lage_eintrag(l)
    ref["kalibrieren"] = {"zeit": _jetzt(), "ergebnis": dict(ergebnis), "abgebrochen": True}
    schreiben(ref)
    vergessen()


def kalibriert_vergessen() -> None:
    """Nach dem Zurücksetzen der Überlagerung: das Aussehen „kalibriert“ gibt es nicht mehr."""
    ref = laden()
    if ref["aussehen"].pop("kalibriert", None) is not None:
        schreiben(ref)
    vergessen()


# --- nur lesen, für das Werkzeug fl_aussehen_pruefen ---

def pruefen_live() -> dict:
    """Befund aus einem frischen Bild des Projektfensters: nur Window Server und Fensterbild, keine Maus, keine Brücke,
    nichts geschrieben. Ein nicht erkanntes Fenster heißt hier nur „nicht zu sehen“ (zu oder verdeckt); anschlagen
    können die Farben und ein mehrdeutiges Fenster."""
    from fl_mcp.routes import keys
    roh = [w for w in fenster._fl_sichtbar_roh() if fenster.PROJEKTFENSTER.fullmatch(w["titel"])]
    if len(roh) != 1:
        return {"status": "fehler", "hinweis": "FLs Projektfenster steht nicht genau einmal auf dem Bildschirm (%d); so "
                                               "prüfe ich nichts." % len(roh)}
    f = fenster._fenster(roh[0], [])
    bild = fenster._bild_von(f)
    try:
        aktiv = bool(keys.is_fl_frontmost())
    except Exception:
        aktiv = False
    b = pruefen(bild, f, aktiv=aktiv, versetzt=tuple(fenster._phasen(f, bild))[1:])
    text = meldung(b)
    nicht = [l["fenster"] for l in b.fenster.values() if l["status"] == "nicht_erkannt"]
    if nicht:
        text += " Nicht zu sehen (zu, verdeckt oder anders gezeichnet): %s." % ", ".join(nicht)
    if not aktiv:
        text += HINTEN
    return {"status": "ok", "anschlag": b.anschlag, "befund": b.daten(), "hinweis": text}
