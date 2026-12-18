"""FLs Menü unter Windows (Plan docs/superpowers/plans/2026-11-19-windows.md, W6.1).

Gemessen am 19.11.2026 (FL 26.1.7, 100 % Skalierung):
- UI Automation sieht FLs Menü nicht (keine MenuItems), Alt+Buchstabe öffnet es nicht. FL zeichnet sein Menü selbst:
  ein Klick auf den Titel in der Titelleiste öffnet es als Fenster TQuickPopupMenuWindow, ein zweiter Klick schließt es.
- Im Menüfenster: 2 Pixel Rand, Überschriften 16 hoch (Hintergrund am Rand ≈ (82, 82, 77)), Einträge 19 hoch
  (≈ (50, 50, 47)). Wo der Mac-Baum einen Trenner hat, steht unter Windows eine Überschrift. Beispiel Optionen:
  Gruppen 6, 2, 2, 3, 10, 1 – genau wie am Mac.

Darum: Der Menübaum kommt vom Mac (data/windows/menue/baum.json, Kopie des gelesenen Mac-Baums), nur die
Plugin-Kategorien in „Hinzufügen“ nimmt er aus FLs Plugin-Datenbank unter Windows (plugin_kategorien, gemessen
30.11.: dort anders einsortiert, z. B. Transporter unter „New“ statt „Misc“). Bevor geklickt wird,
liest diese Schicht die Zeilen des offenen Menüs aus dem Bild und vergleicht die Gruppen mit dem Baum; die Zeile des
Ziels folgt aus seinem Platz im Baum, und die Texterkennung (Windows.Media.Ocr, ocr.ps1) muss genau dort den Titel
lesen. Menüs, die unter Windows anders aufgebaut sind („Hinzufügen“: zwei Spalten), brauchen einen sicheren Treffer der
Texterkennung; im Datei-Menü (zuletzt geöffnete Projekte) wird ohne passenden Aufbau nie geklickt. Passt etwas nicht,
wird das Menü geschlossen und nichts gedrückt (fail closed)."""

import difflib
import json
import re
import struct
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

from fl_mcp import undo
from fl_mcp.routes import AussenFehler
from fl_mcp.windows import w32

DATEN =Path(__file__).resolve().parents[3] / "data" / "windows" / "menue"
OCR_SKRIPT = Path(__file__).with_name("ocr.ps1")
TITEL_HOEHE = 36           # Pixel: so hoch ist FLs Titelleiste mit den Menütiteln (Menüfenster beginnen bei y = 36)
OEFFNEN_WARTEN = 0.5       # s nach dem Klick, bis das Menüfenster steht
MINDEST_AEHNLICH = 0.8     # so ähnlich muss die erkannte Zeile dem Titel sein (difflib, nach normieren)
ABSTAND = 0.1              # so viel besser als der nächstbeste Titel desselben Menüs
# Dateien in „Letzte Projekte“: nie anklicken. Tolerant gegen Lesefehler der Texterkennung („Song.fIp“, „Song,flp“,
# „Song. flp“; Prüfung W4–W8, Blocker 2). Gilt für die erkannte Zeile und für den Titel aus dem Baum.
NIE_KLICKEN = re.compile(r"(?i)[.,·]\s*(f\s*[l1i|]\s*p|z\s*[i1l|]\s*p|m\s*[i1l|]\s*d|w\s*a\s*v|m\s*p\s*3)\b")
HAKEN_FARBE_MIN = 150      # Rot-Anteil des orangen Häkchens (gemessen: angehakt orange, sonst grau)
HAKEN_SPALTE = (4, 16)     # Pixel x im Menübild: dort steht das Häkchen; der Text beginnt bei 18–19 (100 %, live 20.11.)
HAKEN_NACHLESEN = 0.1      # s zwischen den zwei Lesungen des Häkchens mit streng (Phase 8 unter Windows, Schritt A)
ZEIGER_WARTEN = 0.12       # s zwischen Zeiger hinbewegen und Drücken (FLs Menü braucht den Zeiger erst über dem Eintrag)
GEDRUECKT = 0.04           # s zwischen Taste runter und hoch
_GRUPPE = ("steht unter Windows nicht im Menü Pattern, sondern im Rechtsklick-Menü eines Musters in der Muster-Liste "
           "der Playlist (gemessen 21.11. und 4.12.2026)")
# E-Befund 6 (E-Termin 4.12.2026): Einträge des Mac-Menübaums, die FL unter Windows nur in einem bestimmten Zustand
# oder an anderer Stelle zeigt. Fehlen sie im offenen Menü, sagt der Menüweg das statt „nicht eindeutig zu erkennen“,
# damit kein falsches „fehlt“ entsteht (data/windows/abweichungen.json, Belege dort). Geklickt wird nichts.
NUR_IM_ZUSTAND = {
    "Audio-Zwischenablage im Browser speichern":
        "FL 26.2 zeigt ihn unter Windows nur, wenn die Audio-Zwischenablage etwas enthält (Audio aus einem Audio-Editor)",
    "MIDI-Zwischenablage im Browser speichern":
        "FL 26.2 zeigt ihn unter Windows nur, wenn die MIDI-Zwischenablage etwas enthält; in der Piano Roll kopierte "
        "Noten zählen nicht",
    "Gruppenauswahl... (G)": _GRUPPE,
    "Gruppe umbenennen...": _GRUPPE,
    "Ausgewählte Entgruppieren...": _GRUPPE,
}


class MenueFehler(AussenFehler):
    """Der Menüweg lehnt ab oder scheitert (deutscher Text, geht so an Claude)."""


class HaekchenUnklar(MenueFehler):
    """Windows-Gegenstück zu menubar.AXUnklar beim strengen Häkchen-Lesen (Phase 8, A4-6): zwei Lesungen im selben
    offenen Menü widersprechen sich, also ist der Zustand nicht sicher. Der Aufrufer (keys._klaviatur_an) lehnt ab."""

    def __init__(self, titel: str):
        super().__init__("Das Häkchen an „%s“ lässt sich nicht sicher lesen (zwei Lesungen widersprechen sich); "
                         "ich drücke nichts." % titel)


def normiert(titel: str) -> str:
    """Für den Vergleich mit der Texterkennung: ohne Kürzel-Buchstaben „(X)“, ohne „...“/„…“, ohne Auswahlpunkt am Anfang
    (live 20.11.: der gewählte Punkt einer Gruppe wird als „• 1 minute“ gelesen), klein, Leerzeichen einfach."""
    t = re.sub(r"\s*\([^()]{1,3}\)\s*$", "", titel)
    t = re.sub(r"^\s*[•·●◦✓✔]\s*", "", t)
    t = t.replace("…", "").replace("...", "").replace("„", "").replace("“", "")
    return " ".join(t.casefold().split()).strip(" .»„")


def ocr(px: bytes, b: int, h: int, faktor: int = 1) -> list[dict]:
    """Zeilen der Texterkennung (Windows.Media.Ocr über ocr.ps1): [{"text", "x", "y", "b", "h", "woerter"}] in
    Bild-Pixeln; faktor vergrößert vorher (kleine Schrift)."""
    kopf = struct.pack("<2sIHHI", b"BM", 54 + len(px), 0, 0, 54) + struct.pack("<IiiHHIIiiII", 40, b, -h, 1, 32, 0,
                                                                                len(px), 2835, 2835, 0, 0)
    with tempfile.TemporaryDirectory(prefix="fl-menue-") as tmp:
        bild = Path(tmp) / "menue.bmp"
        bild.write_bytes(kopf + px)
        try:
            from fl_mcp.windows import pfade
            # Programm fest „powershell“ (Regel 7 prüft das erste Listenelement), gestartet aber über executable mit dem
            # vollen Pfad aus System32 (Prüfung Schritt B, K3): Windows sucht dann nicht im Suchpfad.
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                                str(OCR_SKRIPT), str(bild), str(int(faktor))], executable=pfade.POWERSHELL,
                               capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            raise MenueFehler("Die Texterkennung antwortet nicht (30 s); ich klicke nichts.") from None
    if r.returncode != 0:
        raise MenueFehler("Texterkennung scheiterte: %s" % r.stderr.decode("utf-8", "replace")[-300:])
    try:
        daten = json.loads(r.stdout.decode("utf-8-sig") or "[]")
    except ValueError:
        raise MenueFehler("Die Texterkennung lieferte keine lesbare Antwort; ich klicke nichts.") from None
    zeilen = daten if isinstance(daten, list) else [daten]
    for z in zeilen:                  # PowerShell macht aus einer Liste mit einem Eintrag ein einzelnes Objekt
        w = z.get("woerter") or []
        z["woerter"] = w if isinstance(w, list) else [w]
    return zeilen


def zuordnen(zeilen_ocr: list[dict], titel: list[str]) -> dict[str, dict]:
    """Ordnet jede erkannte Zeile dem ähnlichsten Titel des Menüs zu (nur eindeutig: ähnlich genug und klar besser als
    der zweitbeste Titel). Ergebnis: Titel → Zeile, nur Titel mit genau einer Zeile."""
    kandidaten = [(t, normiert(t)) for t in titel if t]
    treffer: dict[str, list[dict]] = {}
    for z in zeilen_ocr:
        text = normiert(z["text"])
        if not text or NIE_KLICKEN.search(z["text"]):
            continue
        werte = sorted(((difflib.SequenceMatcher(None, text, n).ratio(), t) for t, n in kandidaten), reverse=True)
        if not werte or werte[0][0] < MINDEST_AEHNLICH:
            continue
        genau = werte[0][0] == 1.0 and (len(werte) == 1 or werte[1][0] < 1.0)      # „Emphasis“ neben „Emphasizer“
        if not genau and len(werte) > 1 and werte[0][0] - werte[1][0] < ABSTAND:
            continue
        treffer.setdefault(werte[0][1], []).append(z)
    return {t: z[0] for t, z in treffer.items() if len(z) == 1}
RAND = 2
KOPF_HOEHE = 16
ZEILE_HOEHE = 19
KOPF_FARBE = (82, 82, 77)
FARB_TOLERANZ = 4


def _farbe(px: bytes, b: int, x: int, y: int) -> tuple:
    i = (y * b + x) * 4
    return px[i + 2], px[i + 1], px[i]


def _ist_kopf(f: tuple) -> bool:
    return all(abs(a - k) <= FARB_TOLERANZ for a, k in zip(f, KOPF_FARBE))


def zeilen(px: bytes, b: int, h: int) -> list[tuple[str, int, int]]:
    """Die Zeilen eines Menübilds (BGRA, b x h): ("kopf" | "punkt", y_oben, y_unten) in Fenster-Pixeln. Überschriften
    erkennt die Farbe am linken Rand (x = 3); jeder Abschnitt dazwischen muss ein Vielfaches von ZEILE_HOEHE sein, sonst
    ValueError (das Bild ist kein bekanntes FL-Menü)."""
    teile, y = [], RAND
    ende = h - RAND
    while y < ende:
        kopf = _ist_kopf(_farbe(px, b, 3, y))
        y2 = y
        while y2 < ende and _ist_kopf(_farbe(px, b, 3, y2)) == kopf:
            y2 += 1
        teile.append((kopf, y, y2))
        y = y2
    out = []
    for kopf, y0, y1 in teile:
        if kopf:
            if abs((y1 - y0) - KOPF_HOEHE) > 1:
                raise ValueError("Überschrift %d Pixel hoch statt %d" % (y1 - y0, KOPF_HOEHE))
            out.append(("kopf", y0, y1))
            continue
        n, rest = divmod(y1 - y0, ZEILE_HOEHE)
        if rest:
            raise ValueError("Abschnitt %d Pixel hoch, kein Vielfaches von %d" % (y1 - y0, ZEILE_HOEHE))
        out += [("punkt", y0 + i * ZEILE_HOEHE, y0 + (i + 1) * ZEILE_HOEHE) for i in range(n)]
    return out


def gruppen(z: list[tuple[str, int, int]]) -> list[int]:
    """Wie viele Einträge zwischen den Überschriften stehen (eine Gruppe vor der ersten Überschrift zählt mit, wenn sie
    Einträge hat)."""
    out = [0]
    for art, _, _ in z:
        if art == "kopf":
            out.append(0)
        else:
            out[-1] += 1
    return out if out[0] else out[1:]


# --- Menüweg: öffnen, finden, klicken ---

DATEI_MENUES = ("Datei (F)", "FL Studio")       # am Mac heißt das Datei-Menü im Baum „FL Studio“


def _knoten(pfad: list[str]) -> list[dict]:
    """Die Kette der Baum-Knoten zu pfad (Mac-Baum); MenueFehler, wenn ein Titel fehlt."""
    ebene, kette = baum(), []
    for i, name in enumerate(pfad):
        namen = DATEI_MENUES if i == 0 and name in DATEI_MENUES else (name,)
        k = next((k for k in ebene if k.get("titel") in namen), None)
        if k is None:
            raise MenueFehler("Menüpunkt „%s“ gibt es im Menübaum nicht." % " › ".join(pfad[:i + 1]))
        kette.append(k)
        ebene = k.get("kinder") or []
    return kette


# --- FLs Sprache (englisches FL, 16.12.2026, windows/sprache.py) ---
# Baum, Pfade und Sperren bleiben deutsch. Nur für den Vergleich mit dem Bild (Titelleiste, offenes Menü) stehen im
# englischen FL die englischen Titel: aus sprache.englisch_paare()["menue"] (unter Windows: Mac-Paare plus die unter
# Windows gemessenen Geschwister, data/sprachen/en_windows.json). Einträge im Plugin-Abschnitt von „Hinzufügen“ und
# „Hinzufügen › Effekt“ (Kategorien aus FLs Plugin-Datenbank, Plugin-Namen) heißen in jeder Sprache gleich.
MESSEN = False      # nur windows/sprache_messen.py: ein Menü darf Einträge ohne Paar haben (sie zählen nicht mit)


def _englisch() -> bool:
    from fl_mcp import sprache
    return sprache.englisch()


def _sprache_pruefen() -> None:
    """FL in einer nicht eingemessenen Sprache: kein Menüklick (wie am Mac, sprache.GRUND)."""
    from fl_mcp import sprache
    if sprache.fremd():
        raise MenueFehler(sprache.GRUND)


def _schluessel(pfad: list[str]) -> str:
    """Der Schlüssel in den Sprachpaaren: deutscher Pfad, das Datei-Menü als „Datei (F)“ (wie sprache.menue_pfad)."""
    from fl_mcp import sprache
    return sprache.WEG.join("Datei (F)" if i == 0 and t in DATEI_MENUES else t for i, t in enumerate(pfad))


def _im_plugin_abschnitt(pfad: list[str]) -> bool:
    """Liegt der Eintrag am Ende von pfad im Plugin-Abschnitt von „Hinzufügen“ oder „Hinzufügen › Effekt“ (oder darunter)?"""
    ebene = baum()
    for i, t in enumerate(pfad):
        stelle = next((j for j, k in enumerate(ebene) if k.get("titel") == t), None)
        if stelle is None:
            return False
        if i >= 1 and tuple(pfad[:i]) in _PLUGIN_MENUES and stelle in plugin_abschnitt(ebene):
            return True
        ebene = ebene[stelle].get("kinder") or []
    return False


def titel_fl(pfad: list[str]) -> str | None:
    """Wie der Eintrag am Ende des deutschen Pfads in FL heißt: im deutschen (oder unbekannten) FL unverändert, im
    englischen aus den Paaren; None, wenn das Paar fehlt (dann wird nicht geklickt)."""
    if not _englisch():
        return pfad[-1]
    return _uebersetzt(pfad)


def _uebersetzt(pfad: list[str]) -> str | None:
    from fl_mcp import sprache
    paare = (sprache.englisch_paare() or {}).get("menue", {})
    en = paare.get(_schluessel(pfad))
    if en is None and _im_plugin_abschnitt(pfad):
        return pfad[-1]
    return en


def namen_fl(eltern: list[str], kinder: list[dict]) -> list[str | None]:
    """Die Titel der kinder (Trenner "") in FLs Sprache, None ohne Paar."""
    namen = [k.get("titel", "") for k in kinder]
    if not _englisch():
        return namen
    return [t and _uebersetzt(list(eltern) + [t]) for t in namen]


def _im_bild_gesucht(eltern: list[str] | None, kinder: list[dict], titel: str) -> tuple[list[str], str]:
    """(Titel aller Einträge, wie die Texterkennung sie vergleicht; das Ziel darunter). Deutsch: die Titel des Baums.
    Englisch: namen_fl; fehlt ein Paar, MenueFehler (außer beim Messen: dann zählt der Eintrag nicht mit)."""
    namen = [k.get("titel", "") for k in kinder]
    if eltern is None or not _englisch():
        return namen, titel
    fl = namen_fl(eltern, kinder)
    ziel = fl[namen.index(titel)]
    if ziel is None:
        raise MenueFehler("Menüpunkt „%s“ ist für englisches FL unter Windows nicht eingemessen; ich klicke nichts."
                          % " › ".join(list(eltern) + [titel]))
    fehlt = [n for n, f in zip(namen, fl) if n and f is None]
    if fehlt and not MESSEN:
        raise MenueFehler("Im Menü „%s“ sind für englisches FL unter Windows nicht alle Einträge eingemessen (%s); ich "
                          "klicke nichts." % (" › ".join(eltern), ", ".join(fehlt[:3])))
    vergleich = [f or "" for f in fl]
    if [t for t in vergleich if t].count(ziel) != 1:
        raise MenueFehler("Menüpunkt „%s“ heißt im englischen FL nicht eindeutig („%s“); ich klicke nichts." % (titel, ziel))
    return vergleich, ziel


def ohne_punkte(text: str) -> str:
    return _ohne_punkte(text)


def _fl():
    from fl_mcp.routes import menubar
    from fl_mcp.windows import fenster
    pid = menubar.fl_pid()
    haupt = [w for w in w32.fenster_liste(nur_sichtbar=True) if w["pid"] == pid and w["klasse"] == fenster.HAUPT_KLASSE]
    if not haupt:
        raise MenueFehler("FLs Projektfenster ist nicht zu sehen.")
    return pid, haupt[0]


def offene_menues() -> list[dict]:
    from fl_mcp.windows import fenster
    return [w for w in w32.fenster_liste(nur_sichtbar=True) if w["klasse"] in fenster.MENUE_KLASSEN]


def _bild(r) -> tuple[bytes, int, int]:
    x, y, b, h = map(int, r)
    return w32.bildschirm(x, y, b, h), b, h


def _klick(pid: int, x: float, y: float) -> None:
    """Ein Klick nur, wenn FL vorne ist, niemand gerade Maus oder Tastatur benutzt und dort ein FL-Fenster liegt."""
    from fl_mcp.routes import fenster
    from fl_mcp.windows import fenster as wf
    if not wf.fl_vorne():
        raise MenueFehler("FL ist nicht vorne; kein Klick.")
    grund = fenster.unruhe()
    if grund is not None:
        raise MenueFehler("Gerade wird Maus oder Tastatur benutzt (%s); kein Klick." % grund[0])
    if wf.treffer_pid(x, y) != pid:
        raise MenueFehler("An der Stelle (%d, %d) liegt kein FL-Fenster; kein Klick." % (x, y))
    from fl_mcp.windows import bild
    fenster.EIGENE_MAUS = t0 = time.monotonic()
    w32.maus(int(x), int(y), w32.MAUS_BEWEGT)
    time.sleep(ZEIGER_WARTEN)
    try:
        bild.vor_dem_druecken(int(x), int(y), pid, t0)         # Zeiger noch dort, FL vorne, niemand an der Maus
    except AussenFehler as e:
        raise MenueFehler(str(e)) from None
    try:
        if w32.maus(int(x), int(y), w32.MAUS_RUNTER) != 1:
            raise MenueFehler("Windows hat den Klick nicht angenommen.")
        time.sleep(GEDRUECKT)
    finally:
        w32.maus(int(x), int(y), w32.MAUS_HOCH)              # das Loslassen kommt immer
    fenster.EIGENE_MAUS = time.monotonic()


# Vergrößerungen der Texterkennung für die Titelleiste, nacheinander. Gemessen: erst dreifach erkennt sie alle deutschen
# Titel (19.11.); im englischen FL liest sie „FILE“ dreifach nicht, vierfach und fünffach schon (16.12., FL 26.2).
TITEL_FAKTOREN = (3, 4, 5)


def titel_stelle(haupt: dict, name: str) -> tuple[float, float]:
    """Bildschirmpunkt des Menütitels name in FLs Titelleiste (Texterkennung; „Optionen (O)“ ↔ „OPTIONEN (O)“). name ist
    deutsch (Menübaum); im englischen FL wird der englische Titel gesucht (titel_fl)."""
    x, y, b, _ = haupt["rahmen"]
    px, bb, hh = _bild((x + b // 3, y, b - b // 3, TITEL_HOEHE))
    im_fl = titel_fl([name])
    if im_fl is None:
        raise MenueFehler("Den Menütitel „%s“ kenne ich im englischen FL nicht; ich klicke nichts." % name)
    gesucht = normiert(im_fl).split()[0]
    for faktor in TITEL_FAKTOREN:
        for z in ocr(px, bb, hh, faktor=faktor):
            for w in z["woerter"]:
                if difflib.SequenceMatcher(None, normiert(w["text"]), gesucht).ratio() >= MINDEST_AEHNLICH:
                    return x + b // 3 + w["x"] + w["b"] / 2, y + z["y"] + z["h"] / 2
    raise MenueFehler("Den Menütitel „%s“ finde ich in FLs Titelleiste nicht." % name)


TEIL_AEHNLICH = 0.5       # zweite Stufe: so ähnlich muss ein Teiltreffer sein …
OCR_FAKTOREN = (2, 4)     # Vergrößerungen der Texterkennung im Menü, nacheinander, bis der Titel erkannt ist
TEIL_MINDESTLAENGE = 3    # … mindestens so viele Zeichen haben (ein Schnipsel wie „so“ belegt nichts) …
LAGE_TOLERANZ = 4         # … und so genau (Pixel) an der Stelle stehen, die die Nachbarn vorgeben


def nach_lage(zeilen_ocr: list[dict], titel: list[str], ziel: str, sicher: dict[str, dict]) -> dict | None:
    """Zweite Stufe, wenn die Texterkennung ziel nicht sicher liest („3x Osc“ → „osc“): Die Nachbarn direkt darüber
    oder darunter in derselben Gruppe sind sicher erkannt und stehen genau ZEILE_HOEHE auseinander wie im Mac-Baum;
    dann muss an der vorgegebenen Stelle eine sonst nicht zugeordnete Zeile stehen, die ziel ähnlich ist (Teiltreffer)."""
    if ziel not in titel:
        return None
    i = titel.index(ziel)
    soll, spalte = [], []
    for schritt in (-1, 1):
        j = i + schritt
        if 0 <= j < len(titel) and titel[j] and titel[j] in sicher:
            soll.append(sicher[titel[j]]["y"] - schritt * ZEILE_HOEHE)
            spalte.append(sicher[titel[j]]["x"])
    if not soll or max(soll) - min(soll) > LAGE_TOLERANZ:
        return None
    belegt = {id(z) for z in sicher.values()}
    n = normiert(ziel)
    # Live 19.11.: „Hinzufügen“ hat zwei Spalten; in der Nachbarspalte steht auf derselben Höhe eine andere Zeile.
    # Darum muss die Zeile auch in der Spalte der Nachbarn beginnen.
    passend = [z for z in zeilen_ocr if id(z) not in belegt and abs(z["y"] - soll[0]) <= LAGE_TOLERANZ
               and all(abs(z["x"] - x) <= LAGE_TOLERANZ for x in spalte)
               and not _anderer_titel(z["text"], ziel, titel)
               and not NIE_KLICKEN.search(z["text"]) and len(normiert(z["text"])) >= TEIL_MINDESTLAENGE
               and (normiert(z["text"]) in n or difflib.SequenceMatcher(None, normiert(z["text"]), n).ratio() >= TEIL_AEHNLICH)]
    return passend[0] if len(passend) == 1 else None


def _aufbau(px: bytes, b: int, h: int, kinder: list[dict]) -> list | None:
    """Die Zeilen des Menübilds, wenn seine Gruppen genau die des Mac-Baums sind; sonst None."""
    try:
        aufbau = zeilen(px, b, h)
    except ValueError:
        return None
    return aufbau if gruppen(aufbau) == baum_gruppen(kinder) else None


def _anderer_titel(text: str, ziel: str, titel: list[str]) -> bool:
    """Liest sich text wie ein anderer Titel desselben Menüs? Live 19.11.: Unter Windows fehlt „Fruity Slicer 2“ im
    Menü Drum; an seiner Stelle laut Nachbarn stand „Fruity Slicer“, ein Teilstück des Ziels, und die Lage-Stufe nahm
    es (FL fügte das falsche Plugin ein, die Nachprüfung des Ausführers fing es). Ein anderer gültiger Eintrag ist nie
    ein Teiltreffer."""
    t = normiert(text)
    return any(normiert(x) and (normiert(x) == t or difflib.SequenceMatcher(None, t, normiert(x)).ratio() >= MINDEST_AEHNLICH)
               for x in titel if x and x != ziel)


def _zeile_im_menue(menue: dict, kinder: list[dict], titel: str, streng: bool = False,
                    eltern: list[str] | None = None) -> tuple[dict, bytes, int]:
    """Die erkannte Zeile für titel im offenen Menüfenster menue; MenueFehler, wenn sie nicht eindeutig ist (Prüfung
    W4–W8, Blocker 2). Ein Titel oder eine Zeile, die wie eine Datei aussieht (NIE_KLICKEN), wird nie geklickt.
    - Hat das Menübild genau die Gruppen des Mac-Baums (_aufbau), ist die Zeile des Titels durch seinen Platz im Baum
      bestimmt, und die Texterkennung muss ihn genau dort lesen (zuordnen, sonst nach_lage).
    - Sonst (gemessen 19.11.: „Hinzufügen“ steht unter Windows in zwei Spalten mit Trennlinien und hat andere Einträge
      als am Mac; „Synth classic“ hat 13 statt 14 Einträge) zählt der Treffer der Texterkennung allein: sicher
      (zuordnen) oder über die Lage (nach_lage: beide Nachbarn sicher erkannt, genau eine Zeilenhöhe entfernt,
      mindestens TEIL_MINDESTLAENGE Zeichen). Mit streng (Datei-Menü: dort stehen die zuletzt geöffneten Projekte) wird
      ohne passenden Aufbau nie geklickt.
    - Im englischen FL (eltern: der deutsche Pfad bis zu diesem Menü) vergleicht die Texterkennung mit den englischen
      Titeln aller Einträge (namen_fl). Fehlt einer, wird nicht geklickt; Aufbau, Zeile und Sperren bleiben deutsch."""
    if NIE_KLICKEN.search(titel):
        raise MenueFehler("„%s“ sieht aus wie eine Datei; so etwas klicke ich im Menü nie." % titel)
    px, b, h = _bild(menue["rahmen"])
    namen = [k.get("titel", "") for k in kinder]
    aufbau = _aufbau(px, b, h, kinder)
    if aufbau is None and streng:
        raise MenueFehler("Das Datei-Menü ist anders aufgebaut als im Menübaum (dort stehen die zuletzt geöffneten "
                          "Projekte); ich klicke darin nichts.")
    eintraege = [t for t in namen if t]
    if eintraege.count(titel) != 1:
        raise MenueFehler("Menüpunkt „%s“ steht nicht genau einmal im Menübaum; ich klicke nichts." % titel)
    vergleich, ziel = _im_bild_gesucht(eltern, kinder, titel)
    for faktor in OCR_FAKTOREN:         # live 19.11.: „Effekt (E)“ liest sie erst vierfach vergrößert
        erkannt = ocr(px, b, h, faktor=faktor)
        sicher = zuordnen(erkannt, vergleich)
        z = sicher.get(ziel) or nach_lage(erkannt, vergleich, ziel, sicher)
        if z is not None:
            break
    if z is None and titel in NUR_IM_ZUSTAND:
        raise MenueFehler("Menüpunkt „%s“ steht gerade nicht im Menü: %s. Das ist unter Windows so und kein Fehler; "
                          "ich klicke nichts." % (titel, NUR_IM_ZUSTAND[titel]))
    if z is None or NIE_KLICKEN.search(z["text"]):
        raise MenueFehler("Menüpunkt „%s“ ist im offenen Menü nicht eindeutig zu erkennen; ich klicke nichts." % titel)
    if aufbau is not None:
        _, y0, y1 = [r for r in aufbau if r[0] == "punkt"][eintraege.index(titel)]
        if not y0 <= z["y"] + z["h"] / 2 < y1:
            raise MenueFehler("Die Texterkennung liest „%s“ nicht an der Zeile, die der Menübaum vorgibt; ich klicke "
                              "nichts." % titel)
    return z, px, b


SCHLIESS_VERSUCHE = 3
STABIL = 0.6               # s: so lange muss ein Menü nach FLs Neuzeichnen offen bleiben, bevor ein Titel-Klick es schließt
SCHLIESS_FRIST = 5.0       # s: so lange wartet das Schließen, wenn gerade jemand Maus oder Tastatur benutzt


def _schliessen(pid: int, titel_xy) -> None:
    """Schließt offene FL-Menüs mit Klicks auf den Menütitel. Gemessen: Nach einem Eintrag mit Häkchen bleibt FLs Menü
    offen; der erste Titel-Klick öffnet es dann neu, der zweite schließt. Darum bis SCHLIESS_VERSUCHE Klicks, bis keins
    mehr offen ist. Nie Escape."""
    ende = time.monotonic() + SCHLIESS_FRIST
    klicks = 0
    while _stabil_offen() and klicks < SCHLIESS_VERSUCHE:
        try:
            _klick(pid, *titel_xy)
            klicks += 1
        except MenueFehler:             # jemand an Maus oder Tastatur: warten und neu versuchen (Hinweis 6)
            if time.monotonic() >= ende:
                break
        time.sleep(0.4)
    if _stabil_offen():
        raise MenueFehler("Das FL-Menü ließ sich nicht schließen; bitte in FL von Hand schließen.")


def _stabil_offen() -> bool:
    """Steht ein FL-Menü offen, und zwar nach FLs Neuzeichnen noch STABIL s lang? Erst dann schließt ein Titel-Klick es;
    ein Menü, das gerade selbst zugeht, würde der Klick wieder öffnen (live 19.11. beim Laden von Autogun)."""
    from fl_mcp.windows import fenster
    haupt = [w for w in w32.fenster_liste(nur_sichtbar=True) if w["klasse"] == fenster.HAUPT_KLASSE]
    if haupt:
        w32.bereit(haupt[0]["hwnd"])
    ende = time.monotonic() + STABIL
    while time.monotonic() < ende:
        if not offene_menues():
            return False
        time.sleep(0.05)
    return True


def _schliessen_still(pid: int, titel_xy) -> None:
    """Schließen im Fehlerfall: Ein Fehler beim Schließen überdeckt nie den ursprünglichen (Hinweis 6)."""
    try:
        _schliessen(pid, titel_xy)
    except MenueFehler:
        pass


MENUE_FRIST = 2.0          # s: so lange wird auf ein Menüfenster gewartet


def _oberstes(ausser=None) -> dict:
    """Das oberste offene FL-Menü (bis MENUE_FRIST), das nicht ausser (hwnd) ist; sonst MenueFehler (Hinweis 5)."""
    ende = time.monotonic() + MENUE_FRIST
    while True:
        offen = [m for m in offene_menues() if m["hwnd"] != ausser]
        if offen:
            return offen[0]
        if time.monotonic() >= ende:
            raise MenueFehler("Das FL-Menü ging nicht auf; ich klicke nichts weiter.")
        time.sleep(0.05)


def _oeffnen_bis(pfad: list[str]):
    """Öffnet das Menü bis zum Eltern-Eintrag des letzten Titels. Zurück: (pid, Titelpunkt, oberstes Menüfenster,
    Kinder des Eltern-Knotens)."""
    from fl_mcp.routes import keys
    kette = _knoten(pfad)
    pid, haupt = _fl()
    _sprache_pruefen()
    if offene_menues():
        raise MenueFehler("In FL ist schon ein Menü offen; ich klicke nichts.")
    keys._kein_dialog(hauptfenster=True, projekt=keys.JEDES_PROJEKT)
    titel_xy = titel_stelle(haupt, pfad[0])
    _klick(pid, *titel_xy)
    time.sleep(OEFFNEN_WARTEN)
    try:
        menue = _oberstes()
        for i in range(1, len(pfad) - 1):        # Untermenüs: Eintrag anklicken öffnet sie
            z, _, _ = _zeile_im_menue(menue, kette[i - 1].get("kinder") or [], pfad[i], pfad[0] in DATEI_MENUES,
                                      eltern=pfad[:i])
            mx, my = menue["rahmen"][:2]
            _klick(pid, mx + z["x"] + min(z["b"], 60) / 2, my + z["y"] + z["h"] / 2)
            time.sleep(OEFFNEN_WARTEN)
            try:
                menue = _oberstes(ausser=menue["hwnd"])
            except MenueFehler:
                raise MenueFehler("Untermenü „%s“ ging nicht auf." % pfad[i]) from None
        return pid, titel_xy, menue, (kette[-2].get("kinder") or []) if len(kette) > 1 else []
    except Exception:
        _schliessen_still(pid, titel_xy)
        raise


def druecken(pfad: list[str]) -> None:
    """Löst den Menüpunkt am Ende von pfad aus: Menü per Klick öffnen, Eintrag per Texterkennung finden, klicken."""
    if len(pfad) < 2:
        raise MenueFehler("Ein Menüpfad braucht Menü und Eintrag.")
    if (_knoten(pfad)[-1].get("kinder")):
        raise MenueFehler("Menüpunkt „%s“ ist ein Untermenü, kein Befehl." % " › ".join(pfad))
    pid, titel_xy, menue, kinder = _oeffnen_bis(pfad)
    try:
        z, _, _ = _zeile_im_menue(menue, kinder, pfad[-1], pfad[0] in DATEI_MENUES, eltern=pfad[:-1])
    except Exception:
        _schliessen_still(pid, titel_xy)
        raise
    mx, my = menue["rahmen"][:2]
    _klick(pid, mx + z["x"] + min(z["b"], 60) / 2, my + z["y"] + z["h"] / 2)
    time.sleep(0.3)
    _schliessen(pid, titel_xy)          # Einträge mit Häkchen lassen FLs Menü offen (gemessen)


def haekchen(pfad: list[str], streng: bool = False) -> bool:
    """Trägt der Menüpunkt ein Häkchen? Menü öffnen, Zeile finden, links davon nach dem orangen Häkchen sehen, schließen.
    streng (vor einer Sicherheitsentscheidung, am Mac: AX-Fehler am Häkchen ist AXUnklar): nach HAKEN_NACHLESEN s ein
    zweites Bild desselben offenen Menüs; zeigen die zwei Bilder an der Zeile Verschiedenes (Menü noch im Aufbau,
    Zeile hervorgehoben), ist das HaekchenUnklar statt „kein Häkchen“."""
    pid, titel_xy, menue, kinder = _oeffnen_bis(pfad)
    try:
        z, px, b = _zeile_im_menue(menue, kinder, pfad[-1], pfad[0] in DATEI_MENUES, eltern=pfad[:-1])
        mitte = z["y"] + z["h"] // 2
        an = haken_im_bild(px, b, mitte)
        if streng:
            time.sleep(HAKEN_NACHLESEN)
            px2, b2, _ = _bild(menue["rahmen"])
            if b2 != b or haken_im_bild(px2, b2, mitte) != an:
                raise HaekchenUnklar(pfad[-1])
    finally:
        _schliessen(pid, titel_xy)
    return an


def haken_im_bild(px: bytes, breite: int, mitte: int) -> bool:
    """Oranges Häkchen in der festen Häkchen-Spalte (HAKEN_SPALTE) um die Zeilenmitte? Nicht ab dem Zeilenanfang der
    Texterkennung: ist der Punkt an, liest sie das Häkchen als Zeichen mit, der Anfang rückt auf x 6 (live 20.11.,
    Optionen › Metronom; Text sonst ab x 18–19)."""
    return any(px[(yy * breite + xx) * 4 + 2] >= HAKEN_FARBE_MIN and px[(yy * breite + xx) * 4] < 100
               for yy in range(mitte - 4, mitte + 5) for xx in range(*HAKEN_SPALTE))


# --- FLs Undo-Titel (W9, Haken undo._name_an_marke der Mac-Seite) ---

BEARBEITEN = "Bearbeiten (E)"
UNDO_VORSAETZE = ("Undo ", "Rückgängig ")
SPALTEN_LUECKE = 25        # Pixel: ab dieser Lücke zwischen zwei Wörtern beginnt die Kürzel-Spalte („Strg+Z“)
# Das Kürzel selbst als letztes Wort, auch falsch gelesen (live 20.11.: „Claude: Abnahme Inhalt Marker CtH+Z“, die Lücke
# zum langen Namen war kleiner als SPALTEN_LUECKE)
KUERZEL = re.compile(r"\S{2,6}\+\S{1,3}")
NACHLESEN = 0.3            # s zwischen den zwei Lesungen (die Ruhe nach undoUp ist unter Windows nicht gemessen)


def _erste_zeile(px: bytes, b: int, h: int, faktor: int) -> str | None:
    """Text der obersten Menüzeile ohne die Kürzel-Spalte; None ohne Zeile."""
    zeilen = [z for z in ocr(px, b, h, faktor=faktor) if z.get("woerter")]
    if not zeilen:
        return None
    oben = min(zeilen, key=lambda z: z["y"])
    woerter = sorted(oben["woerter"], key=lambda w: w["x"])
    teil = [woerter[0]]
    for w in woerter[1:]:
        if w["x"] - (teil[-1]["x"] + teil[-1]["b"]) > SPALTEN_LUECKE:      # ocr() liefert Bild-Pixel
            break
        teil.append(w)
    if len(teil) > 1 and KUERZEL.fullmatch(teil[-1]["text"]):      # lange Namen rücken ans Kürzel heran (Lücke zu klein)
        teil.pop()
    return " ".join(w["text"] for w in teil).strip() or None


def undo_titel(_b=None) -> str | None:
    """FLs Undo-Titel am aktuellen Kopf aus dem Bearbeiten-Menü (sichtbar: Menü auf, lesen, zu). Nur nach dem Ja des
    Nutzers (undo._marke_pruefen). Zwei Lesungen (Faktor 2, dann nach NACHLESEN neu aufgenommen mit Faktor 4; weichen sie ab,
    eine dritte mit Faktor 3) müssen gleich sein (Umlaut-Punkte ausgenommen, _ohne_punkte) und mit „Undo “ oder „Rückgängig “ beginnen, sonst None (unsicher: der Eintrag bleibt „ungeprüft“, nie
    „zu weit“). Kehrt erst zurück, wenn kein FL-Menü mehr offen ist (Prüfung: sonst gingen Signatur und undoDown in
    FLs Menü-Schleife); lässt es sich nicht schließen, MenueFehler mit dem Hinweis, dass FLs Verlauf zurückgesetzt steht."""
    try:
        pid, haupt = _fl()
        if offene_menues():
            return None
        from fl_mcp.routes import keys
        keys._kein_dialog(hauptfenster=True, projekt=keys.JEDES_PROJEKT)
        titel_xy = titel_stelle(haupt, BEARBEITEN)
    except Exception:
        return None
    lesungen = []
    try:
        _klick(pid, *titel_xy)
        time.sleep(OEFFNEN_WARTEN)
        menue = _oberstes()
        lesungen.append(_erste_zeile(*_bild(menue["rahmen"]), faktor=2))
        time.sleep(NACHLESEN)
        lesungen.append(_erste_zeile(*_bild(menue["rahmen"]), faktor=4))
        if _paar(lesungen) is None:                                             # live 20.11.: Faktor 4 las
            time.sleep(NACHLESEN)                                               # „V/iederholungen“; eine dritte Lesung
            lesungen.append(_erste_zeile(*_bild(menue["rahmen"]), faktor=3))
        if _paar(lesungen) is None and any(_mit_nummer(t) for t in map(_nummer_glaetten, lesungen)):
            time.sleep(NACHLESEN)       # live 3.12.: Faktor 4 und 3 ließen „#1“ weg, Faktor 2 las es 5 von 5: noch einmal 2
            lesungen.append(_erste_zeile(*_bild(menue["rahmen"]), faktor=2))
    except Exception:
        lesungen = []
    finally:
        _zu_sicher(pid, titel_xy)
    paar = _paar(lesungen)
    if paar is None:
        return None
    titel = max(paar, key=lambda t: sum(not c.isascii() for c in t))     # die Lesung, die die Umlaute behielt
    if not titel.startswith(UNDO_VORSAETZE):
        return None
    # Claudes Marker tragen seit Phase 8 immer „ #<Nummer>“ (undo.davor). Live 3.12.2026 (Schritt C) lieferte die Windows-
    # Texterkennung das Wort „#1“ nach einem einzelnen „C“ bei keinem Faktor („Undo Claude: Probe Marker C“), nach „J“
    # schon. Ein Claude-Marker ohne lesbare Nummer ist darum unsicher: None, der Eintrag bleibt „ungeprüft“ (nie „zu weit“).
    if CLAUDE_MARKER.match(titel.split(" ", 1)[-1]) and not _mit_nummer(titel):
        return None
    return titel


CLAUDE_MARKER = re.compile(r"\s*claude\s*:", re.IGNORECASE)


# Satz-Marker tragen seit Phase 8 (Task 23, undo._marke) eine laufende Nummer am Ende: „Claude: <Satz> #12“. Die
# Texterkennung kann sie als eigenes Wort „#“ plus „12“ lesen (dann „# 12“) und Ziffern mit ähnlichen Buchstaben
# verwechseln. Nur dieses Ende wird geglättet; alles andere bleibt, wie es gelesen wurde (Schritt A, 30.11.2026).
MARKER_NUMMER = re.compile(r"(?:^|\s+)#\s*([0-9lI|Oo]{1,6})\s*$")      # „#“ beginnt ein Wort („C#5“ zählt nicht)
NUMMER_ZEICHEN = str.maketrans({"l": "1", "I": "1", "|": "1", "O": "0", "o": "0"})
NUMMER_ENDE = re.compile(r"(^|\s)#\S*$")       # letztes Wort beginnt mit „#“: dort steht die Nummer eines Markers


def _nummer_glaetten(titel: str | None) -> str | None:
    """„Undo Claude: Satz # l2“ -> „Undo Claude: Satz #12“ (genau die Form von undo._marke: ein Leerzeichen, „#“,
    Ziffern). Ohne Nummer am Ende unverändert („C#5“ im Satz zählt nicht, das Wort beginnt nicht mit „#“). Beginnt das
    letzte Wort mit „#“, ist danach aber nicht nur Ziffern lesbar („#1Z“), None: unsicher gelesen. Der Eintrag bleibt
    dann „ungeprüft“, statt als „zu weit“ (fremder Marker) gestrichen zu werden."""
    if not titel:
        return titel
    m = MARKER_NUMMER.search(titel)
    if m is not None:
        return titel[:m.start()] + " #" + m.group(1).translate(NUMMER_ZEICHEN)
    return None if NUMMER_ENDE.search(titel.rstrip()) else titel


def _mit_nummer(titel: str | None) -> bool:
    return bool(titel) and MARKER_NUMMER.search(titel) is not None


def _paar(lesungen: list) -> tuple | None:
    """Das gleiche Paar der geglätteten Lesungen. Trug eine Lesung eine Marker-Nummer am Ende, zählt nur ein Paar MIT
    Nummer: Live 3.12.2026 (Schritt C) ließ die Texterkennung bei Faktor 4 und 3 das Wort „#1“ am Ende weg; zwei Lesungen
    ohne Nummer stimmten dann überein und galten als sicher („Undo Probe C“ statt „Undo Probe C #1“)."""
    geglaettet = [_nummer_glaetten(t) for t in lesungen]
    mit = [t for t in geglaettet if _mit_nummer(t)]
    return _gleiches_paar(mit) if mit else _gleiches_paar(geglaettet)


def _gleiches_paar(lesungen: list) -> tuple | None:
    """Zwei Lesungen, die (ohne Umlaut-Punkte) gleich sind, oder None: nie ein Titel aus nur einer Lesung."""
    for i, a in enumerate(lesungen):
        for b in lesungen[i + 1:]:
            if a is not None and b is not None and _ohne_punkte(a) == _ohne_punkte(b):
                return a, b
    return None


def _ohne_punkte(text: str) -> str:
    """„Rückbau“ -> „Ruckbau“: die Texterkennung liest Umlaute je nach Faktor mal mit, mal ohne Punkte (live 20.11.,
    Bearbeiten-Menü: Faktor 2 „Rückbau“, Faktor 3 und 4 „Ruckbau“). Nur dieser Unterschied gilt als gleich."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


SYSTEM_MENUE = "#32768"     # wie fenster.SYSTEM_MENUE (FLs Menüs sind TQuickPopupMenuWindow, fenster.MENUE_KLASSEN)


def menue_frei(_b=None) -> bool:
    """Ersatz für undo._menue_frei: True nur, wenn kein FL-Menü und kein Windows-Popup-Menü eines FL-Prozesses offen ist
    (dann darf das Wiederherstellen über die Brücke gehen). Unlesbar: die Ausnahme geht weiter, undo._wiederherstellen
    antwortet dann MENUE_UNKLAR und behält die Sperre (Mac-Seite 8ba72b3); ohne FL-pid ebenso (MenueFehler)."""
    from fl_mcp.routes import menubar
    pid = menubar.fl_pid()
    if pid is None:
        raise MenueFehler("FL-Prozess nicht gefunden")
    offen = offene_menues() + [w for w in w32.fenster_liste(nur_sichtbar=True)
                               if w["klasse"] == SYSTEM_MENUE and w["pid"] == pid]
    return not offen


class MenueBleibtOffen(MenueFehler, undo.LeserFehler):
    """Das Bearbeiten-Menü ging nach dem Lesen nicht zu: für undo._marke_pruefen ein Leserfehler (nichts mehr über die
    Brücke, Stand merken, Sperre bis zum Wiederherstellen)."""


def _zu_sicher(pid: int, titel_xy) -> None:
    """Schließt das Menü und kehrt erst zurück, wenn keins mehr offen ist (bis SCHLIESS_VERSUCHE Runden)."""
    for _ in range(SCHLIESS_VERSUCHE):
        _schliessen_still(pid, titel_xy)
        if not offene_menues():
            return
    raise MenueBleibtOffen("FLs Bearbeiten-Menü ließ sich nicht schließen; FLs Verlauf steht gerade zurückgesetzt. Bitte das "
                      "Menü in FL von Hand schließen (Klick auf „Bearbeiten“) und Claude Bescheid sagen; nichts "
                      "weiter über die Brücke.")


# --- Ersatz für routes/menubar (Namen wie dort) ---

# Menüpunkte, die unter Windows FLs Menüs selbst sperren (live 20.11.2026, Abnahme menubar): „Werkzeugleiste ›
# Bearbeiten“ schaltet den Bearbeiten-Modus ein; danach verschiebt ein Klick auf einen Menütitel die Leiste, statt das
# Menü zu öffnen. Zurück ginge es nur über denselben Menüpunkt (am Mac per AX ohne Öffnen) oder das × im Bearbeiten-Feld.
# Darum drückt die Windows-Route ihn nie (vorab, vor jedem Schritt eines Satzes).
SPERRT_MENUES = {("Ansicht (V)", "Werkzeugleiste", "Bearbeiten"):
                 "„Ansicht › Werkzeugleiste › Bearbeiten“ drücke ich unter Windows nicht: im Bearbeiten-Modus öffnen FLs "
                 "Menüs nicht mehr, ich käme nicht zurück. Bitte in FL von Hand (beenden mit dem × im Feld unter der "
                 "Leiste).",
                 # vorsorglich, nicht gemessen: unter Windows stehen FLs Menütitel in der Werkzeugleiste („Menüleiste“
                 # ist ein Feld der Leiste); verborgen gäbe es keinen Titel mehr zum Öffnen, auch nicht zum Zurückschalten
                 ("Ansicht (V)", "Werkzeugleiste", "Verbergen"):
                 "„Ansicht › Werkzeugleiste › Verbergen“ drücke ich unter Windows nicht: FLs Menütitel stehen dort in der "
                 "Werkzeugleiste, verborgen käme ich an kein Menü mehr. Bitte in FL von Hand."}


def _gesperrt(pfad) -> None:
    grund = SPERRT_MENUES.get(tuple(pfad))
    if grund:
        raise MenueFehler(grund)


def press_menu(pfad: list[str]) -> None:
    _gesperrt(pfad)
    druecken(list(pfad))


def haekchen_lesen(pfad: list[str], streng: bool = False) -> bool:
    """menubar.haekchen: unter Windows öffnet das Lesen das Menü kurz (es gibt keinen Weg ohne). streng wird
    weitergereicht (keys._klaviatur_an liest „Tastatur als Klaviatur“ streng, Phase 8 A4-6)."""
    return haekchen(list(pfad), streng=streng)


class KeinAXElement:
    """Platzhalter für FLs AX-Element (Mac: menubar.fl_element). Unter Windows gibt es kein AX: menue_offen(app) braucht
    es nicht, jeder AX-Zugriff damit scheitert weiter laut (menubar._ax_lesen ist gesperrt)."""

    def __repr__(self) -> str:
        return "KeinAXElement()"


def fl_element():
    """Ersatz für menubar.fl_element: prüft wie am Mac, dass FL läuft (FLNichtGefunden), und gibt den Platzhalter."""
    from fl_mcp.routes import menubar
    menubar.fl_pid()
    return KeinAXElement()


def menue_offen(_app=None) -> bool:
    return bool(offene_menues())


def read_tree() -> list[dict]:
    return baum()


def list_menu(pfad: list[str]) -> list[str]:
    ebene = baum() if not pfad else (_knoten(list(pfad))[-1].get("kinder") or [])
    return [k["titel"] for k in ebene if k.get("titel")]


def vorab(schritte: list) -> None:
    """menubar.vorab: kein Menü offen, jeder Pfad steht im Menübaum und endet bei einem Befehl. Beim Einfügen per Name
    kommt der Pfad wie am Mac aus den Plugin-Namen (menubar._pfad → einfuegen.vorab; die Namen liest names.einlesen aus
    dem Menübaum, unter Windows derselbe wie am Mac: Vergleich W3, 100 von 100 Plugins installiert)."""
    from fl_mcp.routes import menubar
    if offene_menues():
        raise menubar.MenuOffen()
    for action, params in schritte:
        pfad = menubar._pfad(action, params)
        _gesperrt(pfad)
        if _knoten(pfad)[-1].get("kinder"):
            raise MenueFehler("Menüpunkt „%s“ ist ein Untermenü, kein Befehl." % " › ".join(pfad))


def baum() -> list[dict]:
    """Der Mac-Baum, die Plugin-Kategorien von „Hinzufügen“ und „Hinzufügen › Effekt“ aber wie unter Windows
    (plugin_kategorien)."""
    b = json.loads((DATEN / "baum.json").read_text(encoding="utf-8"))
    return b if PLUGIN_DATENBANK is None else plugin_kategorien(b, PLUGIN_DATENBANK)


# FLs Plugin-Datenbank (…\Presets\Plugin database); setzt pfade.setzen beim Start (braucht Win32), sonst None
PLUGIN_DATENBANK: Path | None = None
# Ordner in FLs Plugin-Datenbank je Menü: Generatoren stehen in „Hinzufügen“, Effekte in „Hinzufügen › Effekt“
DATENBANK_ORDNER = (("Hinzufügen (A)",), "Generators"), (("Hinzufügen (A)", "Effekt (E)"), "Effects")
_PLUGIN_MENUES = frozenset(p for p, _ in DATENBANK_ORDNER)     # Menüs mit Plugin-Abschnitt (_im_plugin_abschnitt)


def _datenbank(ordner: Path) -> dict[str, list[str]]:
    """Kategorie -> Plugin-Namen (Dateiname der .fst ohne Endung, alphabetisch wie FLs Menü) aus einem Ordner der
    Plugin-Datenbank; {} ohne Ordner."""
    if not ordner.is_dir():
        return {}
    return {k.name: sorted({p.stem for p in k.iterdir() if p.suffix.lower() == ".fst"}, key=str.casefold)
            for k in sorted(ordner.iterdir(), key=lambda p: p.name.casefold()) if k.is_dir()}


def plugin_kategorien(b: list[dict], datenbank: Path) -> list[dict]:
    """Setzt die Plugin-Kategorien im Baum b auf die von FL unter Windows (datenbank: Presets\\Plugin database).
    Gemessen 30.11.2026: FL baut sie aus den Ordnern der Datenbank (Effects\\<Kategorie>\\<Name>.fst), und die sind
    anders sortiert als am Mac. „Hinzufügen › Effekt › Misc“ zeigt genau den Ordner Effects\\Misc in dessen
    Reihenfolge (Fruity LSD statt Transporter und FL Studio Mobile Rack FX; die zwei stehen unter „New“). Mit den
    Kategorien des Mac-Baums fand die Texterkennung sie darum nie, und der Aufbau passte nie zum Bild.
    Der Abschnitt mit den Kategorien bekommt genau die Ordner der Datenbank; Einträge ohne Untermenü darin
    (z. B. „Splice Sounds“) bleiben dahinter stehen. Ohne Datenbank-Ordner bleibt b unverändert."""
    for pfad, ordner in DATENBANK_ORDNER:
        kategorien = _datenbank(datenbank / ordner)
        if not kategorien:
            continue
        ebene, knoten = b, None
        for titel in pfad:
            knoten = next((k for k in ebene if k.get("titel") == titel and k.get("kinder") is not None), None)
            if knoten is None:
                break
            ebene = knoten["kinder"]
        if knoten is None:
            continue
        kinder = knoten["kinder"]
        abschnitt = plugin_abschnitt(kinder)
        if not abschnitt:
            continue
        anfang, ende = abschnitt.start, abschnitt.stop
        blaetter = [k for k in kinder[anfang:ende] if k.get("kinder") is None]
        neu = [{"titel": k, "kinder": [{"titel": n} for n in namen]} for k, namen in kategorien.items() if namen]
        knoten["kinder"] = kinder[:anfang] + neu + blaetter + kinder[ende:]
    return b


def plugin_abschnitt(kinder: list[dict]) -> range:
    """Der Abschnitt mit den Plugin-Kategorien eines Menüs (von der ersten Kategorie, einem Untermenü nur mit Befehlen, bis
    zum nächsten Trenner); range(0), wenn es keinen gibt."""
    stellen = [i for i, k in enumerate(kinder) if k.get("kinder") is not None
               and not any(c.get("kinder") is not None for c in k["kinder"])]
    if not stellen:
        return range(0)
    ende = stellen[0]
    while ende < len(kinder) and kinder[ende].get("titel"):      # bis zum nächsten Trenner
        ende += 1
    return range(stellen[0], ende)


def baum_gruppen(kinder: list[dict]) -> list[int]:
    """Die Gruppen eines Mac-Menüs: Einträge zwischen den Trennern (Titel ""), wie gruppen() fürs Bild."""
    out = [0]
    for k in kinder:
        if k.get("titel"):
            out[-1] += 1
        else:
            out.append(0)
    return out if out[0] else out[1:]
