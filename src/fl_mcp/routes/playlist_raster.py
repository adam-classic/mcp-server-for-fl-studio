"""Zelle der Playlist (Spur, Takt) unabhängig vom Zoom (L10, B13; Messung R1 fand kein festes Zoom-Verfahren).

Statt einer festen Zellgröße misst die Klick-Route direkt vor dem Klick:
- waagrecht über die Abspielmarke: Sie steht nach transport.setSongPos genau am Anfang eines Takts. Das Lineal wird bei
  Takt t und bei Takt t + 1 aufgenommen; die zwei Stellen, an denen sich die Bilder unterscheiden, sind die Marke bei t
  und bei t + 1. Ihr Abstand ist die Taktbreite beim aktuellen Zoom. Danach steht die Abspielmarke wieder wie vorher.
- senkrecht über die Spurköpfe: Jede Spur hat unten im Kopf einen hellen runden Knopf; ihr Abstand ist die Spurhöhe beim
  aktuellen senkrechten Zoom (gemessen 16.11.: 80 Punkte bei der Zoom-Stufe der Datei, 152 nach R1; Knopf bei
  Spuranfang + Höhe − 9, die erste Spur beginnt unter der dunklen Linie am oberen Rand des Gitters).
Geklickt wird in der Mitte der Zelle; mit Fang „Takt“ (die Vorher-Schritte des Eintrags) beginnt der Clip am Taktanfang.
Alle Lagen sind relativ zum Ursprung der Karte playlist (Anker), nie absolut.
Live 17.11. (L10): Im Pattern-Modus zeichnet die Playlist keine Abspielmarke (0 veränderte Stellen). Darum steht FL für
die Messung kurz im Song-Modus (transport.setLoopMode schaltet um; vorher gelesen, danach genau zurück). Das
Zeichnen-Werkzeug wählt punkt erst, wenn die Messung gelungen ist (FL hat keinen Leser für das Werkzeug: scheitert die
Messung, bleibt es unverändert). Die zwei Bilder des Lineals der letzten Messung stehen in LETZTE (Beleg).
"""

from . import fenster

# relativ zum Ursprung der Karte playlist (266, 82 im Fensterbild, gemessen 16.11.)
LINEAL_Y = (46, 64)             # Zeilen des Taktlineals (Fensterbild 128 bis 146)
LINEAL_X0 = 271                 # linker Rand des Gitters (Fensterbild 537)
KOPF_X = (239, 249)             # nur die Spalten der Knöpfe: der Name einer benutzten Spur ist genauso hell (live 15.12.)
GITTER_OBEN = 67                # dunkle Linie über der ersten Spur; die Spur beginnt eine Zeile tiefer (FL 26.2, 15.12.;
KNOPF_AB_ENDE = 10              # 26.1.3: 68 und 9, passt in der Toleranz weiter). Mitte des Knopfs über dem Spurende
HELL_UEBER = 25                 # ein Knopf ist so viel heller als der Median der Spalten
KNOPF_MIN = 3                   # so viele Zeilen hoch ist ein Knopf mindestens (Text im Kopf ist eine Zeile)
MARKE_MIN_ABSTAND = 6           # Punkte: kleinere Taktbreite gilt nicht als gemessen
SONG_MODUS = 1                  # transport.getLoopMode: 0 Pattern, 1 Song
ZEICHNEN = 0                    # playlist.selectTool: das Zeichnen-Werkzeug

LETZTE: dict = {}               # die letzte Messung: Lineal vorher und nachher (Ausschnitte), Modus, Ergebnis oder Fehler


class NichtGemessen(Exception):
    """Die Zelle ließ sich nicht messen; nichts geklickt."""


def _hell(bild, x: int, y: int) -> int:
    i = 4 * (y * bild.breite + x)
    return bild.rgba[i] + bild.rgba[i + 1] + bild.rgba[i + 2]


def spuren(bild, x0: int, x1: int, y_oben: int, y_unten: int) -> tuple[int, int]:
    """(Anfang der ersten Spur, Spurhöhe) im Bild aus den hellen Knöpfen der Spurköpfe zwischen x0 und x1.
    Braucht mindestens zwei Knöpfe; NichtGemessen sonst oder wenn ein dritter nicht in den Abstand passt."""
    profil = [sum(_hell(bild, x, y) for x in range(x0, x1, 3)) // len(range(x0, x1, 3)) for y in range(y_oben, y_unten)]
    if not profil:
        raise NichtGemessen("keine Spurköpfe im Bild")
    median = sorted(profil)[len(profil) // 2]
    knoepfe, lauf = [], []
    for i, v in enumerate(profil + [median]):
        if v - median > HELL_UEBER:
            lauf.append(i)
            continue
        if len(lauf) >= KNOPF_MIN:
            knoepfe.append(y_oben + (lauf[0] + lauf[-1]) / 2)
        lauf = []
    if len(knoepfe) < 2:
        raise NichtGemessen("weniger als zwei Spurknöpfe sichtbar (%d)" % len(knoepfe))
    hoehe = knoepfe[1] - knoepfe[0]
    if len(knoepfe) > 2 and abs((knoepfe[2] - knoepfe[1]) - hoehe) > 2:
        raise NichtGemessen("Spurknöpfe nicht in gleichem Abstand (%r)" % knoepfe[:3])
    anfang = knoepfe[0] + KNOPF_AB_ENDE - hoehe
    return round(anfang), round(hoehe)


def marken(a, b, x0: int, x1: int, y0: int, y1: int) -> tuple[float, float]:
    """Die zwei Stellen (Mitte der Spalten-Gruppen), an denen sich zwei Bilder des Lineals unterscheiden: (links,
    rechts). NichtGemessen, wenn es nicht genau zwei Gruppen sind (die Ansicht hat sich verschoben oder die Marke ist
    nicht zu sehen)."""
    spalten = [x for x in range(x0, x1) if any(_hell(a, x, y) != _hell(b, x, y) for y in range(y0, y1))]
    gruppen: list[list[int]] = []
    for x in spalten:
        if gruppen and x - gruppen[-1][-1] <= 2:
            gruppen[-1].append(x)
        else:
            gruppen.append([x])
    if len(gruppen) != 2:
        raise NichtGemessen("im Lineal %d statt 2 veränderte Stellen (Ansicht verschoben oder Marke nicht sichtbar)"
                            % len(gruppen))
    return tuple((g[0] + g[-1]) / 2 for g in gruppen)


ZELLE_ANTEIL = 0.25         # wo im Takt geklickt wird (Anteil der Taktbreite ab dem Taktanfang)


def punkt(bridge, f, bild, rect: tuple, spur: int, takt: int, aufnehmen=None, ticks_modus: int = 2) -> dict:
    """Der Punkt der Zelle (spur ab 1, takt ab 1) relativ zum Ursprung rect der Karte: senkrecht aus bild (Spurknöpfe),
    waagrecht über die Abspielmarke bei Takt takt und takt + 1 (je ein frisches Bild über aufnehmen), im Song-Modus.
    Abspielmarke und Modus stehen danach wieder wie vorher. Erst nach gelungener Messung wählt es das Zeichnen-Werkzeug.
    NichtGemessen, wenn etwas nicht passt (dann ist das Werkzeug unverändert)."""
    aufnehmen = aufnehmen or (lambda: fenster._bild_wie(f, bild.versatz))
    LETZTE.clear()
    # der Ursprung in Pixeln des Bilds (fenster._aufnahmen_versetzt: Das Fenster liegt auch auf einem halben Punkt)
    ox, oy = round(rect[0] - f.rahmen[0] - bild.versatz[0]), round(rect[1] - f.rahmen[1] - bild.versatz[1])
    lineal = (ox + LINEAL_X0, oy + LINEAL_Y[0])
    anfang, hoehe = spuren(bild, ox + KOPF_X[0], ox + KOPF_X[1], oy + GITTER_OBEN, bild.hoehe)
    # Der erste Knopf muss zu einer Spur gehören, die direkt unter dem Gitterrand beginnt (live: 150 bei 151): sonst ist
    # die Playlist senkrecht um einen Teil einer Spur gescrollt. Um ganze Spuren gescrollt sieht das Knopfbild aus wie
    # ungescrollt; das prüft hier nichts [UNCERTAIN, Live-Prüfung offen] (Phase 8, A3-5).
    if abs(anfang - (oy + GITTER_OBEN + 1)) > 2:
        raise NichtGemessen("die Playlist ist senkrecht gescrollt (erste sichtbare Spur beginnt bei %d statt %d); bitte "
                            "ganz nach oben scrollen" % (anfang - oy, GITTER_OBEN + 1))
    y = anfang + (spur - 1) * hoehe + hoehe / 2
    if y >= bild.hoehe - 2:
        raise NichtGemessen("Spur %d liegt unterhalb des sichtbaren Bereichs" % spur)
    ppq = bridge.call("general.getRecPPQ")
    takt_ticks = 4 * ppq                        # 4/4 wie in „Claude Test“ [UNCERTAIN für andere Taktarten]
    modus = bridge.call("transport.getLoopMode")
    alt = bridge.call("transport.getSongPos", ticks_modus)
    LETZTE.update(modus=modus, songpos=alt, spur=spur, takt=takt)
    umgeschaltet = False
    try:
        if modus != SONG_MODUS:
            bridge.call("transport.setLoopMode")
            umgeschaltet = True
            fenster._warten(0.3)
        bridge.call("transport.setSongPos", (takt - 1) * takt_ticks, ticks_modus)
        fenster._warten(0.3)
        a = aufnehmen()
        bridge.call("transport.setSongPos", takt * takt_ticks, ticks_modus)
        fenster._warten(0.3)
        b = aufnehmen()
    finally:
        bridge.call("transport.setSongPos", alt, ticks_modus)
        if umgeschaltet and bridge.call("transport.getLoopMode") != modus:
            bridge.call("transport.setLoopMode")
    rahmen = (lineal[0], lineal[1], max(0, b.breite - lineal[0]), LINEAL_Y[1] - LINEAL_Y[0])
    im_fenster = (rahmen[0] + bild.versatz[0], rahmen[1] + bild.versatz[1], *rahmen[2:])
    LETZTE.update(lineal_rahmen=list(rahmen), lineal_vorher=fenster.ausschnitt(a, im_fenster),
                  lineal_nachher=fenster.ausschnitt(b, im_fenster))
    try:
        links, rechts = marken(a, b, ox + LINEAL_X0, b.breite, oy + LINEAL_Y[0], oy + LINEAL_Y[1])
        breite = rechts - links
        if breite < MARKE_MIN_ABSTAND:
            raise NichtGemessen("Taktbreite %g Punkte ist zu klein, um sicher in Takt %d zu klicken" % (breite, takt))
    except NichtGemessen as e:
        LETZTE["fehler"] = str(e)
        raise
    bridge.call("playlist.selectTool", ZEICHNEN)
    LETZTE["gemessen"] = {"spur_anfang": anfang, "spurhoehe": hoehe, "marke": [links, rechts], "taktbreite": breite}
    # erstes Viertel des Takts: FL rundet beim Fang „Takt“ zum nächsten Taktstrich; ein Klick in die Mitte von Takt 1
    # landete live in Takt 2 (Endgültiger Praxistest 19.11.2026)
    return {"x": links + breite * ZELLE_ANTEIL - ox, "y": y - oy, "bezug": "oben_links", "gemessen": dict(LETZTE["gemessen"])}


def lineal_belege(ordner) -> list[str]:
    """Die zwei Bilder des Lineals der letzten Messung als PNG nach ordner (für den Beleg); [] ohne Messung."""
    from pathlib import Path
    ordner = Path(ordner)
    pfade = []
    for name in ("lineal_vorher", "lineal_nachher"):
        a = LETZTE.get(name)
        if a is None or not a.breite:
            continue
        ordner.mkdir(parents=True, exist_ok=True)
        p = ordner / ("playlist_%s.png" % name)
        p.write_bytes(fenster._png_aus(a))
        pfade.append(str(p))
    return pfade
