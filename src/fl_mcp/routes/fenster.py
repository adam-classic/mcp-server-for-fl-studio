"""Fenster-Route: FLs Fenster und Dialoge erkennen, ansehen, schließen und darin klicken (Live-Abnahme Block F, aus
Phase 5 vorgezogen). Läuft auf dem Mac, nicht im FL-Batch.

Quellen: der Window Server (CGWindowListCopyWindowInfo über alle Spaces: Fensternummer, Besitzer-pid, Titel, Rahmen,
auf dem aktuellen Space sichtbar) und die Bedienungshilfen (AX, nur Fenster des aktuellen Space: modal, Hauptfenster,
im Fokus). Ein AX-Fenster gehört zu dem sichtbaren Window-Server-Fenster mit gleichem Titel und gleichem Rahmen; ohne
eindeutigen Partner bleiben modal und Hauptfenster unbekannt (None).

Gemessen (Live-Abnahme Block 0 und 2, FL 26.1.3): FL zeichnet seine Dialoge selbst. AX zeigt das Dialogfenster, aber
keine Kinder (keine Knöpfe, kein Text); „Warnung“ (ein Knopf „Ok“) und „Aufnahme“ (Aufnahme-Art wählen) melden AXModal
True, AXMain False, AXSubrole AXUnknown. Die Brücke antwortet weiter, solange ein solcher Dialog offen ist.
Live-Abnahme Block F (2026-10-30, Dialog „Halbtöne“ aus Pattern › Transponieren…, 210 x 52):
- Mausereignisse nur an FLs pid (CGEventPostToPid) nimmt FL nicht an, weder hinten noch vorne, auch nicht nach einer
  Mausbewegung; ein Klick über den HID-Weg mit FL vorne schließt den Dialog (0,99 s, vorige App und Zeiger zurück).
- FL zeichnet einen Dialog aktiv (FL vorne) anders als hinten: Beschriftung heller, kurz nach dem Holen ein farbiger
  Rand links und unten; ein Eingabefeld hat eine blinkende Schreibmarke von 2 x 26 Pixeln (auch hinten). Verglichen wird
  darum nur im selben Zustand (Tabelle: Referenz hinten und aktiv; Ansehen: Zustand gemerkt).
- Über allem liegt ein bildschirmfüllendes Dock-Fenster (Ebene 20): als System-Überlagerung übergangen und gemeldet.

Sicherheit (Reviews Block F):
- Angefasst wird nur ein Fenster, das jetzt FLs geprüfter pid gehört (menubar.fl_pid). Ein Bild entsteht nur von genau
  diesem Fenster (screencapture -l, früher CGWindowListCreateImage, siehe _voll), nie vom ganzen Bildschirm.
- Klicken und Schließen nur bei einem modalen Dialog (AX modal True) oder einem geprüft bekannten Dialog, den die
  Tabelle als nicht modal, aber schließbar führt (nicht_modal: nur Schließen und Tabellen-Knopf, nie x/y, Phase 8 B-3);
  nie ohne Titel, nie das Hauptfenster (AX), nie FLs Projektfenster.
- Bilder werden Pixel für Pixel verglichen (pixel_gleich): ein Pixel ist anders, wenn ein Kanal um mehr als
  PIXEL_SCHWELLE abweicht; mehr als PIXEL_BUDGET andere Pixel je Fläche heißt „anderes Bild“. Eine blinkende
  Schreibmarke (rund 11 Pixel) bleibt darunter, eine andere Beschriftung (Abbrechen/Verwerfen, Ja/Nein, live
  gemessen 97 bis 305 Pixel) nicht.
- Bekannt ist ein Dialog nur, wenn Titel und Größe stimmen UND die Meldungsfläche und die Fläche des betroffenen Knopfs
  Pixel für Pixel zu ihren Referenzbildern passen (data/fenster/*.png, live gemessen); sonst gilt er als unbekannt.
  Einzige Ausnahme „theme_frei“ (nur zusammen mit escape_sicher; das Willkommensfenster, live 21.11.2026): Ein anderes
  Theme färbt die Titelzeile ein, dann reichen Titel und Größe des AX-Fensters und AX modal, aber nur für Escape (genau
  einmal, nur an FLs pid, nur mit FL vorne), nie für einen Klick.
- Schließen ohne Auswahl nur bei bekannten Dialogen: AX-Aktion (nur ax_sicher), Abbrechen/X aus der Tabelle (OK nur
  bei reinen Hinweisen), Escape (nur escape_sicher: live gemessen, dass Escape dort abbricht und nichts auswählt; in
  Delphi kann Escape „Nein“ heißen; vor dem Klick, immer nur die Escape-Taste an FLs pid, nur mit FL vorne: liegt FL
  hinten, wird es kurz geholt und die vorige App kommt erst zurück, wenn der Dialog zu ist, Ruling 16.11. nach Versuch V3;
  mit gelesenem Vordergrund, nie etwas über die Verbindung zu FL, siehe bruecke_frei). Einen unbekannten Dialog schließt
  die Route nicht selbst: Claude sieht ihn an und klickt das X oder „Abbrechen“, das es im Bild sieht.
- Ein Klick an x/y nur in einem Fenster, das Claude angesehen hat, und nur, solange Titel, Größe und das ganze Bild
  (Pixelvergleich) dieselben sind; danach ist das Ansehen verbraucht. Ein Punkt in oder nahe (RAND) einem Knopf, den
  die Tabelle für diesen Titel und diese Größe als destruktiv führt, braucht bestaetigt (auch wenn das Bild nicht passt).
- Vor jedem Holen nach vorne und direkt vor Klick oder Escape: keine Maustaste und keine Modifikatortaste gedrückt,
  Maus seit MAUS_RUHE s und Tastatur (auch Modifikatoren) seit TASTEN_RUHE s ruhig. Nach dem Holen nach vorne, direkt vor
  dem Zeigersprung: Titel, modal, Rahmen und der Pixelvergleich noch einmal; nach dem Zeigersprung erst das Langsame
  (Titel, modal, Rahmen; AX-Treffer-Prüfung: FL bekäme den Klick), dann direkt vor dem Klick nur Schnelles (Zeiger am
  Punkt, Benutzer-Ruhe, kein Fenster darüber; nur Dock und Zeiger des Window Servers zählen nicht, werden aber
  gemeldet; ein unsichtbares Fenster verdeckt). Der Punkt liegt im freien Bildschirmbereich (ohne Dock und Menüleiste).
  Der Zeiger springt kurz an die Stelle, der Klick geht über den HID-Weg (er landet im obersten Fenster an der Stelle,
  darum die Verdeckungsprüfung direkt davor), danach springt der Zeiger zurück; hat ihn jemand dazwischen bewegt (über
  MAUS_TOLERANZ px), bricht der Klick ab, und der Zeiger bleibt, wo der Mensch ihn hingestellt hat. FL kommt nur kurz
  nach vorne (VORNE_NOETIG), danach ist die vorige App wieder vorne, auch wenn das Holen scheitert; ist sie unbekannt,
  wird FL nicht geholt. Die Antwort sagt, wie lange FL vorne war und ob in der Zeit getippt wurde. Nach dem Holen
  vergleicht ein Tabellen-Klick mit der aktiven Referenz; ein x/y-Klick prüft dann Fenster-id, Titel, modal und Rahmen
  (sein Pixelvergleich lief direkt vor dem Holen im Zustand des Ansehens).
- Nach jeder Aktion wird nachgesehen, ob das Fenster weg ist (Schließen) bzw. was danach offen ist (Klick).

Bekannte Dialoge: data/fenster/dialoge.json (Format dort in „quelle“).

Popups (Prüfer Teil B, data/abnahme/pruefer_b.json, Messung h11): FLs nicht modale Fenster ohne Titel, die bis Escape offen bleiben (POPUPS). AX meldet modal False, darum
zählen sie eigens: Solange eins offen ist, geht nichts über die Brücke (Regel seit dem Absturz 2026-11-01: kein Aufruf bei offenem modalem Dialog ODER Popup).
Erkannt wie von der Wache des Prüfers, nur über den Window Server: FL-Fenster ohne Titel, auf dem Bildschirm, gemessene Größe (4146 Aufrufe, 4 Stopps, kein Fehlalarm, mit
Resten und leeren Plugin-Fenstern im Hintergrund). Hinweis-Blasen (87 x 20), Plugin-Editoren (ohne Titel, andere Größen) und Fenster fremder Prozesse (Wispr) zählen nicht.
F3 in Mixer und Piano Roll gemessen (Paket 6, im Channel Rack öffnet F3 nichts). LIVE OFFEN: Größen in weiteren Fenstern und anderer Reglernamen; solange deckt sie
POPUP_OEFFNER im Ausführer (popup_merken) für die eigenen Schritte. Schließen nur als Taste an FLs pid (schliessen); ein Escape kann ein anderes Popup desselben
Schritts schließen (Piano Roll: 494 × 428 vor 313 × 341, zweimal gleich), _popup_schliessen sagt, was zu ist und was offen bleibt.
"""

import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from time import monotonic as _uhr
from functools import lru_cache
from pathlib import Path

from fl_mcp import luecken
from fl_mcp.bridge import FLDialogOffen, FLWacheBlind
from fl_mcp.routes import AussenFehler, menubar

ORDNER = Path(__file__).resolve().parents[3] / "data" / "fenster"
TABELLE = ORDNER / "dialoge.json"
TABELLE_EN = ORDNER / "en" / "dialoge.json"     # im englischen FL gemessen; Bilder als „en/….png“
TITEL_MAX = 64
MAUS_RUHE = 0.3            # s: so lange darf niemand die Maus bewegt haben, bevor geklickt wird
TASTEN_RUHE = 0.5          # s: so lange darf niemand getippt haben, bevor FL nach vorne kommt oder geklickt wird
# s nach dem Loslassen einer Modifikator- oder Fn-Taste (Diktat-Taste von Wispr Flow), in denen der diktierte Text noch
# kommen kann: so lange kommt FL nicht nach vorne und bekommt keine Taste. Startwert; Messung W1 (Termin) setzt ihn.
DIKTAT_NACHLAUF = 3.0
EIGEN_SPIEL = 0.02         # s: so viel jünger als Claudes eigene letzte Taste darf ein Sitzungs-Ereignis sein und noch als sie gelten
# Zeit (time.monotonic) von Claudes letztem eigenem Mausereignis über den HID-Weg (_maus_bewegen, _klick, _ziehen). Die
# Hardware-Quelle zählt solche Ereignisse womöglich mit (Messung K1); ein Maus-Ereignis dort, das nicht jünger ist als
# sie, ist darum keine fremde Unruhe (_unruhen). Gleiche Bedeutung wie t0, gilt aber auch zwischen den Stufen einer
# Klick-Folge und für das Escape beim Aufräumen.
EIGENE_MAUS = float("-inf")
MAUS_TOLERANZ = 3.0        # px: weicht der Zeiger vor dem Klick mehr vom Ziel ab, hat ihn jemand bewegt
ZEIGER_WARTEN = 0.03       # s zwischen Zeiger setzen und Klick
ZURUECK_WARTEN = 0.5       # s: so lange wird nach dem Zurückgeben gewartet, bis die vorige App wirklich vorne ist
GEDRUECKT = 0.03           # s zwischen Maustaste runter und hoch
NACH_KLICK = 0.1           # s: so lange bleibt FL nach dem Klick vorne, bevor die vorige App zurückkommt
VORNE_NOETIG = True        # gemessen 2026-10-30: ja (der Klick geht über den HID-Weg, siehe _klick)
NACHSEHEN = 2.0            # s: so lange wird nach einer Aktion nachgesehen, ob das Fenster weg ist
EINSCHWINGEN = 1.0         # s: so lange darf FL einen Dialog nach dem Holen nach vorne aktiv umzeichnen, bis er zur aktiven
                           # Referenz passt (live: sofort danach passte „Aufnahme“ noch nicht)
ESCAPE = 0x35              # Keycode Escape, nur per CGEventPostToPid an FL
HEBEN_WARTEN = 0.2         # s nach AXRaise, bis FL den Dialog als Key-Fenster führt (LIVE: messen)
RAHMEN_TOLERANZ = 1.0      # Punkte: so genau müssen AX- und Window-Server-Rahmen bzw. Tabellen-Größen passen
RAND = 8.0                 # Punkte um einen destruktiven Knopf, in denen ein x/y-Klick auch bestaetigt braucht
BILD_MAX = 1568            # px: längere Bilder sieht Claude verkleinert; das PNG für Claude ist darum höchstens so lang
PIXEL_SCHWELLE = 40        # ein Pixel ist anders, wenn ein Kanal um mehr als so viel abweicht
PIXEL_BUDGET = 40          # so viele andere Pixel darf eine verglichene Fläche haben (Schreibmarke: rund 11)
# Das ganze Fenster (Ansehen gegen jetzt) enthält auch Eingabefelder: live 2026-10-30 im Dialog „Halbtöne“ eine orange
# Schreibmarke von 2 x 26 Pixeln (52), die auch bei FL hinten blinkt. Eine andere Beschriftung ändert ab 94 Pixel.
FENSTER_BUDGET = 60
# Fenster über dem Ziel, die nicht als Verdeckung zählen (aber gemeldet werden): nur bekannte System-Besitzer auf ihrer
# Ebene (Review Block F, W1): das bildschirmfüllende Dock-Fenster (live 2026-10-30, Ebene 20) und der Zeiger des Window
# Servers. Jedes andere Fenster über dem Punkt verdeckt, auch ein unsichtbares (Alpha 0) und eines auf einer System-Ebene:
# live 2026-10-31 fing Wispr Flows unsichtbares Overlay HID-Klicks ab. Dazu fragt die Route direkt vor dem Klick AX, wer
# an der Stelle den Klick bekäme (_trifft_fl): das sieht auch ein eingeblendetes Dock oder eine Mitteilung (W2).
SYSTEM_FENSTER = {("Dock", 20), ("Window Server", 2147483630)}
# Das Dock-Fenster ist nur außerhalb seines Streifens durchklickbar: ein Klickpunkt muss darum im freien Bereich des
# Bildschirms liegen (_im_freien_bereich: ohne Dock und Menüleiste), mindestens RAND_FREI Punkte vom Rand.
RAND_FREI = 2.0
# Bedeutungen, die einen Dialog schließen, ohne etwas auszuwählen (in dieser Reihenfolge); „ok“ nur bei reinen
# Hinweisen (Tabelle: "art": "hinweis").
ABBRECHEN = ("abbrechen", "x")
PROJEKTFENSTER = re.compile(r".+ - FL Studio( \d{4})?")
# Größe -> Name, siehe Modulkopf. Live 2026-11-05 (Prüfer Teil B): Werkzeug-Auswahl der Playlist, Drehregler, Picker. Live 2026-11-08 (Prüfstand,
# data/abnahme/paket6_nachweis_3.json Punkt E, Ebene 101): F3 im Mixer ein Fenster, F3 in der Piano Roll zwei zugleich.
POPUPS = {(291.0, 523.0): "Werkzeug-Auswahl", (162.0, 206.0): "Drehregler", (1440.0, 900.0): "Picker",
          (603.0, 861.0): "Werkzeug-Auswahl Mixer", (494.0, 428.0): "Werkzeug-Auswahl Piano Roll",
          (313.0, 341.0): "Werkzeug-Auswahl Piano Roll, zweites Fenster",
          # Windows (W9, 21.11.2026, data/windows/fenster/werkzeug_messung.json): dieselbe Werkzeug-Auswahl der Playlist ist dort ein
          # FL-Menü (TQuickPopupMenuWindow) mit 305 × 514, dreimal gleich; am Mac kommt die Größe nicht vor
          (305.0, 514.0): "Werkzeug-Auswahl",
          # FL 26.2 (Mac, live 06.12.2026, 3 von 3 gleich): die Werkzeug-Auswahl der Playlist ist breiter, wegen des
          # längeren Menüpunkts „Change declicking for selected audio clip channels to“ (Release Notes: umbenannt)
          (332.0, 523.0): "Werkzeug-Auswahl",
          # FL 26.2.0.5858 unter Windows (Update-Abnahme 16.12.2026): dasselbe FL-Menü ist aus demselben Grund breiter
          # als 305 (Läufer test_abnahme_paket6_live, taste.open_tool_selector_for_active_window)
          (351.0, 514.0): "Werkzeug-Auswahl"}
# Ab FL 26.1.7 liegen Plugin- und Projekt-Auswahl genau im Rahmen des Projektfensters (Live L2, 20.11.2026: 0, 30, 1440, 789
# wie das Projektfenster, Ebene 3, AXWindow/AXUnknown, nicht modal, dreimal gleich). Darum relativ erkannt: ein FL-Fenster
# ohne Titel im Rahmen eines sichtbaren Projektfensters (Fenster.wie_projekt) ist der Picker. Ein Escape bekommt er, wenn
# er belegt ist (eigener Schritt, _POPUP_IDS) oder AX ihn als nicht modal meldet; sonst keins ins Ungewisse.
PICKER = "Picker"
PICKER_EBENE = 3        # Window-Server-Ebene des Pickers (L2, dreimal gleich; 26.1.3 ebenso, dialoge.json)
PICKER_UNBELEGT = ("%s liegt genau im Rahmen des Projektfensters wie FLs Picker, AX meldet es aber nicht als nicht modales "
                   "Fenster (modal oder nicht lesbar). Ich sende kein Escape; bitte in FL schließen.")
POPUP_MIN = 100.0          # Punkte: kleiner ist eine Hinweis-Blase (live 87 x 20), nie das Popup eines Schritts
# Ebene im Window Server, auf der FLs Menüs liegen (macOS-Ebene für Popup-Menüs). Messung E1a (14.11.): Kontextmenü, Menü
# der Piano Roll und 12 Untermenüs, 14 von 14 auf 101; dazu paket6_nachweis_3 (08.11.). Losgelöster Editor: 3, Dialog: 0.
# AX führt ein solches Menü als nicht modales AXWindow ohne Titel, genau wie einen losgelösten Editor; die Ebene
# unterscheidet (fenster_einordnen Regel 2). Für diese Ebene gilt POPUP_MIN nicht (Untermenüs: 83 x 354, 205 x 42, 126 x 64).
POPUP_EBENE = 101
# FLs schmale Anzeige auf derselben Ebene ist KEIN Menü (Block K, 15.11.: die Anzeige nach einem Rückgängig, 46 von 46 auf
# Ebene 101, ohne Titel, 20 hoch, 240 bis 271 breit, rund 1,2 s sichtbar; das kleinste gemessene Menü ist 42 hoch). Ein
# Fenster ohne Titel auf POPUP_EBENE mit Höhe unter ANZEIGE_HOEHE_MAX wird nie als Popup gemerkt und bekommt nie ein
# Escape (_anzeige). Beim Einordnen neuer Fenster wird bis ANZEIGE_FRIST s auf sein Verschwinden gewartet; steht es dann
# noch, sperrt es wie jedes unbekannte Fenster. Enger als die Regel für POPUP_EBENE, nie weiter.
ANZEIGE_HOEHE_MAX = 30.0   # Punkte
ANZEIGE_FRIST = 1.5        # s
ANZEIGE_TAKT = 0.05        # s zwischen zwei Blicken beim Warten
# Vor jedem Escape an ein Popup wird das Ziel frisch aus dem Window Server gelesen (_escape_ziel). Ein offenes FL-Menü steht
# dort mit Alpha 0,984 (Messung E1a, M6, S1: jedes gemessene Menü). Nach der Auswahl eines Menüpunkts schrumpft das
# Menüfenster auf 20 Höhe und blendet aus (Block K, 15.11.: Alpha 0,78 bis 0,004, es steht 0,92 bis 0,94 s nach dem Klick
# noch da; S1: 0,239 bis 0,004). Ein Escape ginge dann an FLs Hauptfenster. Darum: Alpha unter ALPHA_OFFEN oder nur noch
# so schmal wie FLs Anzeige (_anzeige) heißt „blendet aus“: kein Escape, bis AUSBLENDEN_FRIST s auf das Verschwinden
# warten. Die Schwelle liegt zwischen den Messwerten (0,984 offen, höchstens 0,78 beim Ausblenden); „unter 1“ träfe
# jedes offene Menü.
ALPHA_OFFEN = 0.9
AUSBLENDEN_FRIST = 1.5     # s
_POPUP_IDS: set = set()    # Fenster ohne Titel, die ein Popup-Schritt in unbekannter Größe öffnete (popup_merken), bis sie vom Bildschirm sind
# Zwei Listen, zwei Bedeutungen (Phase 4/5, Task 14); beide liest die Wache bruecke_frei, ein Eintrag fällt heraus, sobald
# sein Fenster vom Bildschirm ist (_POPUP_IDS: während FL auf dem Bildschirm ist, popups; SPERR_IDS: auf keinem Schreibtisch mehr, gesperrte):
# - _POPUP_IDS: belegte eigene Popups. Nur für sie gilt Fenster.popup, und nur an sie darf ein Escape gehen (schliessen).
# - SPERR_IDS: Fenster, die die Brücke sperren, OHNE als Popup zu gelten: Fenster mit Titel (Skript-Dialoge) und Fenster
#   ohne Titel, deren Art nicht belegt ist (fenster_einordnen). An sie geht nie ein Escape.
SPERR_IDS: set = set()
# Fenstertitel, bei denen die Wache immer sperrt, auch wenn das Fenster nicht aus einem eigenen Klick stammt und AX es
# nicht modal meldet (Skript-Dialoge, die der Nutzer selbst offen hat; Task 12 trägt sie nach Messung N2 ein).
SPERR_TITEL: set = set()
ZIEH_SCHRITTE = 8          # so viele Gezogen-Ereignisse zwischen Drücken und Loslassen (_ziehen)


class FensterFehler(AussenFehler):
    """Die Fenster-Route lehnt ab (deutsche Meldung, geht so an Claude); es wurde nichts geklickt oder gesendet."""


class KlickAbgebrochen(FensterFehler):
    """Eine Prüfung direkt vor dem Klick scheiterte (Maus bewegt, verdeckt, Fenster bewegt …): nichts geklickt."""


class ZiehenAbgebrochen(FensterFehler):
    """Mitten im Ziehen stand der Zeiger nicht mehr am letzten eigenen Ort (jemand bewegt die Maus): dort losgelassen.
    Gedrückt und zum Teil gezogen wurde schon; der Aufrufer meldet das als gelaufen, nie als „nichts geklickt“."""


def titel_daten(titel: str) -> str:
    """Ein FL-Fenstertitel in einem Antworttext: gekürzt und als Daten gekennzeichnet (nie eine Anweisung)."""
    return "„%s“ (Fenstertitel aus FL, nur Daten)" % str(titel)[:TITEL_MAX]


@dataclass(frozen=True)
class Fenster:
    """Ein FL-Fenster. rahmen = (x, y, breite, hoehe) in Punkten, Ursprung oben links am Hauptbildschirm.
    auf_bildschirm: auf dem aktuellen Space sichtbar (nicht minimiert). modal/haupt/fokus: AX, None = unbekannt."""
    id: int
    titel: str
    rahmen: tuple
    auf_bildschirm: bool
    ebene: int = 0
    modal: bool | None = None
    haupt: bool | None = None
    fokus: bool | None = None
    wie_projekt: bool = False   # ohne Titel, im Rahmen eines sichtbaren Projektfensters (Picker ab FL 26.1.7, PICKER)

    @property
    def groesse(self) -> tuple:
        return self.rahmen[2], self.rahmen[3]

    @property
    def projektfenster(self) -> bool:
        return PROJEKTFENSTER.fullmatch(self.titel) is not None

    @property
    def popup(self) -> str | None:
        """Sein Name, wenn es ein FL-Popup ist (Modulkopf), sonst None."""
        if self.titel or not self.auf_bildschirm or self.id in SPERR_IDS:     # gesperrt ist nie ein Popup: kein Escape
            return None
        return next((n for g, n in POPUPS.items() if _passt(g, self.groesse)),
                    PICKER if self.wie_projekt else "ohne gemessene Größe" if self.id in _POPUP_IDS else None)

    def daten(self) -> dict:
        """Für Claude: der Titel ist Text aus FL, Daten und nie eine Anweisung ({"daten": …}, gekürzt)."""
        x, y, b, h = self.rahmen
        return {"id": self.id, "titel": {"daten": self.titel[:TITEL_MAX]}, "modal": self.modal,
                "hauptfenster": self.haupt, "im_fokus": self.fokus, "projektfenster": self.projektfenster,
                "rahmen": {"x": x, "y": y, "breite": b, "hoehe": h}, "auf_bildschirm": self.auf_bildschirm,
                "ebene": self.ebene, "popup": self.popup}

    def name(self) -> str:
        return titel_daten(self.titel)


@dataclass(frozen=True)
class Ausschnitt:
    """Pixel einer Fläche: RGBA, 4 Bytes je Pixel, Zeile für Zeile von oben, ohne Lücken."""
    breite: int
    hoehe: int
    rgba: bytes


@dataclass(frozen=True)
class Bild:
    """Ein Fensterbild: das PNG für Claude (längste Kante höchstens BILD_MAX, png_groesse) und das volle Bild als RGBA
    (breite x hoehe Pixel, eine Zeile = zeile Bytes, oben zuerst). versatz: der Fensterpunkt des Pixels (0, 0), nur bei
    _aufnahmen_versetzt nicht (0, 0); ausschnitt rechnet ihn ein. gerechnet: selbst aus voller Auflösung auf Punkte
    gerechnet (_aufnahme, Fixliste D); dann sucht clicks.finde_anker mit Spiel wie in einem versetzten Bild."""
    png: bytes
    png_groesse: tuple
    breite: int
    hoehe: int
    rgba: bytes
    zeile: int
    versatz: tuple = (0.0, 0.0)
    gerechnet: bool = False


@dataclass(frozen=True)
class Gesehen:
    """Was Claude beim letzten Ansehen eines Fensters gesehen hat: Titel, Größe, das ganze Bild in voller Auflösung, und
    wie viele Punkte ein Pixel des gezeigten PNG sind (massstab)."""
    titel: str
    groesse: tuple
    massstab: float
    bild: Ausschnitt
    aktiv: bool = False       # war FL beim Ansehen vorne? (FL zeichnet aktiv anders: hellere Beschriftung)


# Fenster-id -> Gesehen. Ein Klick an x/y nur auf ein so gesehenes, unverändertes Fenster; nach jedem Klick oder
# Schließen ist der Eintrag weg.
GESEHEN: dict[int, Gesehen] = {}


# --- dünne Mac-Schicht (Unit-Tests ersetzen genau diese Funktionen) ---

def _roh(w) -> dict:
    r = w.get("kCGWindowBounds") or {}
    return {"id": int(w.get("kCGWindowNumber", 0)), "pid": int(w.get("kCGWindowOwnerPID", -1)),
            "titel": str(w.get("kCGWindowName") or ""), "app": str(w.get("kCGWindowOwnerName") or ""),
            "rahmen": (float(r.get("X", 0)), float(r.get("Y", 0)), float(r.get("Width", 0)), float(r.get("Height", 0))),
            "auf_bildschirm": bool(w.get("kCGWindowIsOnscreen", False)), "ebene": int(w.get("kCGWindowLayer", 0)),
            "alpha": float(w.get("kCGWindowAlpha", 1.0))}


def _cg_alle() -> list[dict]:
    """Alle Fenster aller Apps auf allen Spaces (Window Server), vorne zuerst."""
    import Quartz
    return [_roh(w) for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll,
                                                                  Quartz.kCGNullWindowID) or []]


def _cg_sichtbar(pid: int | None = None) -> list[dict]:
    """Nur die Fenster auf dem Bildschirm (Window Server), vorne zuerst; mit pid nur die dieses Prozesses. Prüfstand
    08.11.: die rohe Abfrage kostet 3 ms statt 46 ms für alle Spaces (509 Fenster, 367 davon einer fremden App), das
    Umwandeln aller 389 sichtbaren aber 32 ms: darum erst die pid prüfen, dann umwandeln (12 ms). Ein Popup oder ein
    Dialog, der stören kann, steht hier."""
    import Quartz
    return [_roh(w) for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly,
                                                                  Quartz.kCGNullWindowID) or []
            if pid is None or w.get("kCGWindowOwnerPID") == pid]


def _cg_darueber(fid: int) -> list[dict]:
    """Die sichtbaren Fenster, die über Fenster fid liegen (vorne zuerst)."""
    import Quartz
    return [_roh(w) for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenAboveWindow,
                                                                  fid) or []]


# Fixliste Live-Test 18.12.2026, Punkt D: CGWindowListCreateImage läuft unter macOS 27 über den Dienst replayd. Halten
# zwei Prozesse (etwa die Server zweier Claude-Sitzungen mit dem Plugin) so eine Verbindung, schaukelt sich replayd hoch
# (80 bis 87 % CPU, Zehntausende Verbindungen je Minute), und jedes Bild hängt 25 s und mehr und kommt dann leer
# („kam kein Bild“): alle Klick-Wege tot. Nachgestellt 18.12. gegen 15:10 mit einem zweiten Prozess neben dem Server.
# `screencapture -l` ging dabei weiter (rund 0,2 s je Bild) und hält im Server keine Verbindung offen. Darum kommt jedes
# Fensterbild von dort, in voller Auflösung; die Punkte-Fassung rechnet _verkleinert wie zuvor der Window Server.
AUFNAHME_FRIST = 5.0      # s: länger wartet keine Aufnahme, danach None („kam kein Bild“) statt eines Hängers


def _voll(fid: int):
    """CGImage genau dieses einen Fensters, ohne Schatten, in voller Auflösung (screencapture -l); None ohne Bild."""
    import tempfile
    import Quartz
    with tempfile.TemporaryDirectory(prefix="fl-mcp-bild-") as ordner:
        datei = os.path.join(ordner, "fenster.png")
        try:
            lauf = subprocess.run(["/usr/sbin/screencapture", "-x", "-o", "-l", str(fid), datei],
                                  capture_output=True, timeout=AUFNAHME_FRIST)
        except subprocess.TimeoutExpired:
            return None
        if lauf.returncode != 0 or not os.path.exists(datei):
            return None
        daten = Path(datei).read_bytes()
    quelle = Quartz.CGImageSourceCreateWithData(Quartz.CFDataCreate(None, daten, len(daten)), None)
    bild = Quartz.CGImageSourceCreateImageAtIndex(quelle, 0, None) if quelle is not None else None
    return bild if bild is not None and Quartz.CGImageGetWidth(bild) else None


def _punkte(fid: int) -> tuple[int, int] | None:
    """Breite und Höhe des Fensters fid in Punkten (Window Server), None, wenn es das Fenster nicht gibt."""
    import Quartz
    for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, fid) or []:
        if int(w.get("kCGWindowNumber", 0)) == fid:
            rahmen = _roh(w)["rahmen"]
            return round(rahmen[2]), round(rahmen[3])
    return None


def _aufnahme(fid: int) -> Bild | None:
    """Bild genau dieses einen Fensters, ohne Schatten, in Punkten (1 Pixel = 1 Punkt); None ohne Bild."""
    import Quartz
    voll, groesse = _voll(fid), _punkte(fid)
    if voll is None or not groesse or not all(groesse):
        return None
    if (Quartz.CGImageGetWidth(voll), Quartz.CGImageGetHeight(voll)) == groesse:
        return _als_bild(voll)
    # Selbst verkleinert rundet ein Kanal um bis zu 2 anders als der Window Server (gemessen 18.12. am Playlist-Anker:
    # 93 % gleich, Rest 1 oder 2): Die Anker werden darum mit Spiel gesucht (gerechnet).
    return replace(_als_bild(_verkleinert(voll, *groesse, (0.0, 0.0))), gerechnet=True)


# Auf einem Retina-Bildschirm (2 x 2 Pixel je Punkt) legt FL ein Unterfenster oder einen befestigten Editor je nach Breite
# des Browsers auch auf einen halben Punkt. In _aufnahme mitteln sich dann andere Pixel, und kein Referenzbild passt
# (Update-Prüfung 16.12.2026). Dasselbe Bild um einen halben Punkt versetzt auf Punkte gerechnet passt wieder: gemessen
# 16.12. am Mixer, Anker und Kopf der Slot-Leiste je 1 Treffer, größte Abweichung 2 von 255.
HALBE = ((0.5, 0.0), (0.0, 0.5), (0.5, 0.5))


def _aufnahmen_versetzt(fid: int, groesse: tuple, versaetze=HALBE):
    """Dasselbe Fenster (groesse in Punkten) aus einer Aufnahme in voller Auflösung, je Versatz ein Bild in Punkten (ohne
    PNG), erst gerechnet, wenn es gebraucht wird. Nichts ohne Bild oder ohne Retina: Dort gibt es keinen halben Punkt."""
    import Quartz
    voll = _voll(fid)
    b, h = round(groesse[0]), round(groesse[1])
    if voll is None or not b or not h or (Quartz.CGImageGetWidth(voll), Quartz.CGImageGetHeight(voll)) != (2 * b, 2 * h):
        return
    for versatz in versaetze:
        yield _versetzt(voll, b, h, versatz)


def _versetzt(voll, b: int, h: int, versatz: tuple) -> Bild:
    """Das CGImage voll (2b x 2h) um versatz nach links oben geschoben und auf b x h gerechnet: jedes Pixel das Mittel aus
    2 x 2. Gerechnet wird im Farbraum des Bilds, wie beim Window Server, erst danach umgewandelt (_rgba)."""
    rgba, zeile = _rgba(_verkleinert(voll, b, h, versatz), b, h)
    return Bild(b"", (0, 0), b, h, rgba, zeile, versatz)


def _verkleinert(voll, b: int, h: int, versatz: tuple):
    """Das CGImage voll um versatz nach links oben geschoben auf b x h gerechnet (bei 2b x 2h: jedes Pixel das Mittel
    aus 2 x 2), im Farbraum des Bilds wie beim Window Server; wieder ein CGImage."""
    import Quartz
    ctx = Quartz.CGBitmapContextCreate(None, b, h, 8, 4 * b, Quartz.CGImageGetColorSpace(voll),
                                       Quartz.kCGImageAlphaPremultipliedLast)
    Quartz.CGContextSetInterpolationQuality(ctx, Quartz.kCGInterpolationLow)
    Quartz.CGContextDrawImage(ctx, Quartz.CGRectMake(-versatz[0], versatz[1], b, h), voll)      # y zählt hier nach oben
    return Quartz.CGBitmapContextCreateImage(ctx)


def _rgba(bild, b: int, h: int) -> tuple[bytes, int]:
    """Ein CGImage in b x h Pixeln als RGBA (oberste Zeile zuerst) und die Zeilenlänge in Bytes."""
    import Quartz
    ctx = Quartz.CGBitmapContextCreate(None, b, h, 8, 4 * b, Quartz.CGColorSpaceCreateDeviceRGB(),
                                       Quartz.kCGImageAlphaPremultipliedLast)
    Quartz.CGContextSetInterpolationQuality(ctx, Quartz.kCGInterpolationHigh)
    Quartz.CGContextDrawImage(ctx, Quartz.CGRectMake(0, 0, b, h), bild)
    neu = Quartz.CGBitmapContextCreateImage(ctx)
    return bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(neu))), Quartz.CGImageGetBytesPerRow(neu)


def _als_bild(bild) -> Bild:
    """CGImage -> Bild: RGBA in voller Auflösung und ein PNG, dessen längste Kante höchstens BILD_MAX ist."""
    import Quartz
    b, h = Quartz.CGImageGetWidth(bild), Quartz.CGImageGetHeight(bild)
    rgba, zeile = _rgba(bild, b, h)
    faktor = min(1.0, BILD_MAX / max(b, h))
    if faktor < 1.0:
        pb, ph = max(1, round(b * faktor)), max(1, round(h * faktor))
        klein, kz = _rgba(bild, pb, ph)
        png = _png_aus(Ausschnitt(pb, ph, b"".join(klein[j * kz:j * kz + 4 * pb] for j in range(ph))))
    else:
        pb, ph, png = b, h, _png(bild)
    return Bild(png, (pb, ph), b, h, rgba, zeile)


def _png(bild) -> bytes:
    import Quartz
    daten = Quartz.CFDataCreateMutable(None, 0)
    ziel = Quartz.CGImageDestinationCreateWithData(daten, "public.png", 1, None)
    Quartz.CGImageDestinationAddImage(ziel, bild, None)
    if not Quartz.CGImageDestinationFinalize(ziel):
        raise FensterFehler("Das Fensterbild ließ sich nicht als PNG schreiben.")
    return bytes(daten)


def _png_aus(a: Ausschnitt) -> bytes:
    """PNG aus RGBA-Pixeln (für verkleinerte Bilder und Referenzbilder der Tabelle)."""
    import Quartz
    quelle = Quartz.CGDataProviderCreateWithCFData(Quartz.CFDataCreate(None, a.rgba, len(a.rgba)))
    bild = Quartz.CGImageCreate(a.breite, a.hoehe, 8, 32, 4 * a.breite, Quartz.CGColorSpaceCreateDeviceRGB(),
                                Quartz.kCGImageAlphaPremultipliedLast, quelle, None, False,
                                Quartz.kCGRenderingIntentDefault)
    return _png(bild)


@lru_cache(maxsize=64)
def _referenz(name: str) -> Ausschnitt:
    """Ein Referenzbild der Tabelle (PNG unter data/fenster/) als Pixel."""
    import Quartz
    daten = (ORDNER / name).read_bytes()
    quelle = Quartz.CGImageSourceCreateWithData(Quartz.CFDataCreate(None, daten, len(daten)), None)
    bild = Quartz.CGImageSourceCreateImageAtIndex(quelle, 0, None) if quelle is not None else None
    if bild is None:
        raise ValueError("%s: Referenzbild %s nicht lesbar" % (TABELLE.name, name))
    b, h = Quartz.CGImageGetWidth(bild), Quartz.CGImageGetHeight(bild)
    rgba, zeile = _rgba(bild, b, h)
    return Ausschnitt(b, h, b"".join(rgba[j * zeile:j * zeile + 4 * b] for j in range(h)))


def _ax_rahmen(el) -> tuple | None:
    """(x, y, breite, hoehe) eines AX-Fensters aus AXPosition und AXSize; None, wenn eins fehlt."""
    import ApplicationServices as AS
    pos, groesse = menubar.attribut(el, "AXPosition"), menubar.attribut(el, "AXSize")
    if pos is None or groesse is None:
        return None
    ok1, p = AS.AXValueGetValue(pos, AS.kAXValueCGPointType, None)
    ok2, s = AS.AXValueGetValue(groesse, AS.kAXValueCGSizeType, None)
    if not (ok1 and ok2):
        return None
    return float(p.x), float(p.y), float(s.width), float(s.height)


def _ax_aktionen(el) -> list[str]:
    import ApplicationServices as AS
    err, namen = AS.AXUIElementCopyActionNames(el, None)
    return list(namen or []) if err == menubar.AX_OK else []


def _maus_ruhe() -> float:
    """Sekunden seit dem letzten echten Maus-Ereignis (Bewegen, Ziehen, Drücken, Rad) der Hardware."""
    import Quartz
    arten = (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDragged, Quartz.kCGEventRightMouseDragged,
             Quartz.kCGEventOtherMouseDragged, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventRightMouseDown,
             Quartz.kCGEventOtherMouseDown, Quartz.kCGEventScrollWheel)
    return min(Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateHIDSystemState, a)
               for a in arten)


def _tasten_ruhe() -> float:
    """Sekunden seit dem letzten echten Tastendruck der Hardware, Modifikatortasten (flagsChanged) eingeschlossen."""
    import Quartz
    return min(Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateHIDSystemState, a)
               for a in (Quartz.kCGEventKeyDown, Quartz.kCGEventFlagsChanged))


def _tasten_ruhe_sitzung() -> float:
    """Sekunden seit dem letzten Tastendruck in der Sitzung (kCGEventSourceStateCombinedSessionState), Modifikatortasten
    eingeschlossen: zählt auch Text, den ein Programm einfügt (Wispr Flow), und Claudes eigene Tasten (keys._posten)."""
    import Quartz
    return min(Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateCombinedSessionState, a)
               for a in (Quartz.kCGEventKeyDown, Quartz.kCGEventFlagsChanged))


def _modifikator_ruhe() -> float:
    """Sekunden seit der letzten Änderung an einer Modifikator- oder Fn-Taste der Hardware (flagsChanged). Wird gerade
    keine gehalten (_modifikator_unten), war das ein Loslassen."""
    import Quartz
    return Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateHIDSystemState,
                                                         Quartz.kCGEventFlagsChanged)


def _modifikator_unten() -> bool:
    """Wird gerade Cmd, Ctrl, Option, Shift oder Fn gehalten? Fn ist die Diktat-Taste (Wispr Flow)."""
    import Quartz
    halten = (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskControl | Quartz.kCGEventFlagMaskAlternate
              | Quartz.kCGEventFlagMaskShift | Quartz.kCGEventFlagMaskSecondaryFn)
    return bool(Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateHIDSystemState) & halten)


def _maustaste_unten() -> bool:
    """Ist gerade eine Maustaste gedrückt (links, rechts, andere)?"""
    import Quartz
    return any(Quartz.CGEventSourceButtonState(Quartz.kCGEventSourceStateHIDSystemState, t)
               for t in (Quartz.kCGMouseButtonLeft, Quartz.kCGMouseButtonRight, Quartz.kCGMouseButtonCenter))


# Lauscher (Endrunde Punkt 12, 19.11.): Die Ereignisquellen oben melden Maus und Tasten nur im 0,5-s-Raster und etwa
# 0,5 s zu spät; ein kurzes Ereignis war beim Sichtbarwerden schon älter als MAUS_RUHE und TASTEN_RUHE, der Schutz sah
# 0 von 18 kurzen Mausbewegungen und 0 von 13 Tasten. Ein passiver Event-Tap (nur lesen, ändert und verzögert nichts)
# sieht sie sofort. Ereignisse mit der eigenen pid (Claudes Klicks und Tasten) zählen nicht. Die Quellen bleiben
# daneben, erlaubt macOS den Lauscher nicht (Eingabeüberwachung), zählen nur sie.
_LAUSCHER_ZEIT = {"maus": float("-inf"), "taste": float("-inf"), "modifikator": float("-inf")}   # time.monotonic
_LAUSCHER = None           # None: noch nicht gestartet, False: macOS erlaubt ihn nicht, sonst der Tap
_LAUSCHER_SPERRE = threading.Lock()


@lru_cache(maxsize=1)
def _lauscher_arten() -> dict:
    """Ereignis-Art (CGEventType) → was sie im Lauscher zählt."""
    import Quartz
    maus = (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDragged, Quartz.kCGEventRightMouseDragged,
            Quartz.kCGEventOtherMouseDragged, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventRightMouseDown,
            Quartz.kCGEventOtherMouseDown, Quartz.kCGEventScrollWheel)
    arten = {t: ("maus",) for t in maus}
    arten[Quartz.kCGEventKeyDown] = ("taste",)
    arten[Quartz.kCGEventFlagsChanged] = ("taste", "modifikator")
    return arten


def _lauscher_merken(typ: int, pid: int, jetzt: float) -> None:
    """Ein Ereignis aus dem Tap: fremd (Hardware pid 0 oder ein anderes Programm), dann gilt jetzt als letzte Zeit."""
    if pid == os.getpid():
        return
    for art in _lauscher_arten().get(typ, ()):
        _LAUSCHER_ZEIT[art] = jetzt


def _lauscher_starten() -> bool:
    """Startet einmal den Lauscher in einem eigenen Faden; False, wenn macOS ihn nicht erlaubt."""
    global _LAUSCHER
    with _LAUSCHER_SPERRE:
        if _LAUSCHER is None:
            _LAUSCHER = _lauscher_tap() or False
    return _LAUSCHER is not False


def _lauscher_tap():
    """Der passive Event-Tap der Sitzung (sieht Hardware und eingefügten Text) mit eigener Run Loop, oder None."""
    import Quartz
    maske = 0
    for typ in _lauscher_arten():
        maske |= Quartz.CGEventMaskBit(typ)

    def rueckruf(proxy, typ, ev, ref):
        if typ in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
            Quartz.CGEventTapEnable(tap, True)          # macOS schaltet Taps bei Zeitüberschreitung ab
        else:
            _lauscher_merken(typ, Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGEventSourceUnixProcessID),
                             time.monotonic())
        return ev
    tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                  Quartz.kCGEventTapOptionListenOnly, maske, rueckruf, None)
    if tap is None:
        return None
    quelle = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
    bereit = threading.Event()

    def lauf():
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), quelle, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        bereit.set()
        Quartz.CFRunLoopRun()
    threading.Thread(target=lauf, name="fl-mcp-lauscher", daemon=True).start()
    bereit.wait(1.0)
    return tap


def _lauscher_alter(art: str) -> float:
    """Sekunden seit dem letzten fremden Ereignis dieser Art (maus, taste, modifikator) laut Lauscher; unendlich, solange
    er keins sah oder nicht läuft."""
    _lauscher_starten()
    return time.monotonic() - _LAUSCHER_ZEIT[art]


def _im_freien_bereich(x: float, y: float) -> bool:
    """Liegt (x, y) (Punkte, Ursprung oben links am Hauptbildschirm) im freien Bereich eines Bildschirms
    (NSScreen.visibleFrame: ohne Dock und Menüleiste), mindestens RAND_FREI vom Rand? Live 2026-10-30: das Dock hat ein
    bildschirmfüllendes Fenster; nur außerhalb des Dock-Streifens ist es durchklickbar (SYSTEM_FENSTER)."""
    from AppKit import NSScreen
    bildschirme = NSScreen.screens() or []
    if not bildschirme:
        return False
    hoehe = bildschirme[0].frame().size.height
    for b in bildschirme:
        v = b.visibleFrame()
        x0, y0 = v.origin.x, hoehe - (v.origin.y + v.size.height)
        if x0 + RAND_FREI <= x < x0 + v.size.width - RAND_FREI and y0 + RAND_FREI <= y < y0 + v.size.height - RAND_FREI:
            return True
    return False


def _maus_ort() -> tuple:
    import Quartz
    p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return float(p.x), float(p.y)


def _maus_setzen(x: float, y: float) -> None:
    import Quartz
    Quartz.CGWarpMouseCursorPosition((x, y))


def _maus_bewegen(x: float, y: float) -> None:
    """Setzt den Zeiger und schickt ein Bewegt-Ereignis über den HID-Weg: Das Setzen allein erzeugt kein Ereignis, FL
    führt den Hinweistext (ui.getHintMsg) erst mit einer Bewegung nach (Phase 4/5, Messung K1). Klickt nie."""
    import Quartz
    global EIGENE_MAUS
    Quartz.CGWarpMouseCursorPosition((x, y))
    try:
        Quartz.CGEventPost(Quartz.kCGHIDEventTap,
                           Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x, y), Quartz.kCGMouseButtonLeft))
    finally:
        EIGENE_MAUS = _uhr()


def _klick(x: float, y: float, taste: str = "links", anzahl: int = 1) -> None:
    """Maustaste (taste: "links" oder "rechts") runter und hoch an Bildschirmpunkt (x, y) über den HID-Weg (CGEventPost,
    kCGHIDEventTap), anzahl 2 als Doppelklick: der Klick landet im obersten Fenster an der Stelle. Darum nur mit FL vorne
    und direkt nach der Prüfung, dass dort FLs Fenster zuoberst liegt (_nicht_verdeckt). Live 2026-10-30:
    Mausereignisse nur an FLs pid (CGEventPostToPid) nimmt FL nicht an, weder hinten noch vorne, auch nicht nach einer
    Mausbewegung. Das Hoch kommt immer. Eine andere Taste oder Anzahl: ValueError, nichts gesendet."""
    import Quartz
    if taste not in ("links", "rechts") or type(anzahl) is not int or anzahl not in (1, 2):
        raise ValueError("Klick-Art unbekannt (taste %r, anzahl %r)" % (taste, anzahl))
    knopf, runter, hoch = ((Quartz.kCGMouseButtonRight, Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp)
                           if taste == "rechts" else
                           (Quartz.kCGMouseButtonLeft, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp))

    def ereignis(art, n: int) -> None:
        ev = Quartz.CGEventCreateMouseEvent(None, art, (x, y), knopf)
        Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, n)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
    global EIGENE_MAUS
    try:
        for n in range(1, anzahl + 1):
            ereignis(runter, n)
            try:
                time.sleep(GEDRUECKT)
            finally:
                ereignis(hoch, n)
    finally:
        EIGENE_MAUS = _uhr()


def _ziehen(x0: float, y0: float, x1: float, y1: float) -> None:
    """Linke Maustaste bei (x0, y0) drücken, in ZIEH_SCHRITTE Schritten nach (x1, y1) ziehen, dort loslassen; alles über
    den HID-Weg wie _klick, mit denselben Voraussetzungen. Das Loslassen kommt immer, bei einer Unterbrechung dort, wo
    der Zeiger gerade ist (nie ein Sprung ans Ziel). Vor jedem Zieh-Schritt muss der Zeiger nah am letzten eigenen Ort
    stehen; hat ihn jemand bewegt, wird dort losgelassen und abgebrochen (ZiehenAbgebrochen: gedrückt wurde schon)."""
    import Quartz
    global EIGENE_MAUS
    ort = (x0, y0)

    def ereignis(art) -> None:
        ev = Quartz.CGEventCreateMouseEvent(None, art, ort, Quartz.kCGMouseButtonLeft)
        Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, 1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
    ereignis(Quartz.kCGEventLeftMouseDown)
    try:
        for i in range(1, ZIEH_SCHRITTE + 1):
            time.sleep(GEDRUECKT)
            jetzt = _maus_ort()
            if not _nah(jetzt, ort):
                ort = jetzt
                raise ZiehenAbgebrochen("Die Maus wurde während des Ziehens bewegt; bei (%g, %g) losgelassen, nach %d von %d "
                                        "Zieh-Schritten." % (jetzt[0], jetzt[1], i - 1, ZIEH_SCHRITTE))
            ort = (x0 + (x1 - x0) * i / ZIEH_SCHRITTE, y0 + (y1 - y0) * i / ZIEH_SCHRITTE)
            ereignis(Quartz.kCGEventLeftMouseDragged)
        time.sleep(GEDRUECKT)
    finally:
        ereignis(Quartz.kCGEventLeftMouseUp)
        EIGENE_MAUS = _uhr()


def _treffer_pid(x: float, y: float) -> int | None:
    """pid der App, deren Element an Bildschirmpunkt (x, y) liegt (AX systemweit, AXUIElementCopyElementAtPosition: das
    Fenster an der Stelle bestimmt der Window Server, das Element die App); None, wenn AX nichts liefert."""
    import ApplicationServices as AS
    systemweit = AS.AXUIElementCreateSystemWide()
    AS.AXUIElementSetMessagingTimeout(systemweit, menubar.TIMEOUT)
    err, el = AS.AXUIElementCopyElementAtPosition(systemweit, x, y, None)
    if err != menubar.AX_OK or el is None:
        return None
    err, pid = AS.AXUIElementGetPid(el, None)
    return int(pid) if err == menubar.AX_OK else None


def _vorne_pid() -> int | None:
    """pid der App im Vordergrund, frisch von LaunchServices (NSWorkspace bleibt ohne Run-Loop beim alten Stand)."""
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        info = subprocess.run(["lsappinfo", "info", "-only", "pid", asn], capture_output=True, text=True,
                              timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"pid\D*(\d+)", info)
    return int(m.group(1)) if m else None


def _aktivieren(pid: int) -> bool:
    from fl_mcp.routes import keys
    return keys._aktivieren(pid)


def _fl_vorne() -> bool:
    from fl_mcp.routes import keys
    return keys.is_fl_frontmost()


def _taste(pid: int, keycode: int) -> None:
    from fl_mcp.routes import keys
    keys._posten(pid, keycode, 0)


def _warten(s: float) -> None:
    time.sleep(s)


# --- Pixelvergleich ---

def ausschnitt(bild: Bild, rahmen, skala: float = 1.0) -> Ausschnitt:
    """Die Fläche rahmen (Punkte im Fenster; skala Pixel je Punkt) aus dem vollen Bild, auf das Bild beschnitten."""
    x, y, b, h = (round(v * skala) for v in (rahmen[0] - bild.versatz[0], rahmen[1] - bild.versatz[1], *rahmen[2:]))
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + b, bild.breite), min(y + h, bild.hoehe)
    if x1 <= x0 or y1 <= y0:
        return Ausschnitt(0, 0, b"")
    return Ausschnitt(x1 - x0, y1 - y0, b"".join(bild.rgba[j * bild.zeile + 4 * x0:j * bild.zeile + 4 * x1]
                                                for j in range(y0, y1)))


def pixel_gleich(a: Ausschnitt, b: Ausschnitt, budget: int = PIXEL_BUDGET, schwelle: int = PIXEL_SCHWELLE) -> bool:
    """Gleich groß und höchstens budget Pixel anders (ein Pixel ist anders, wenn ein Kanal um mehr als schwelle
    abweicht). Gleiche Zeilen werden als Ganzes übersprungen; beim ersten Pixel über dem Budget ist Schluss."""
    if (a.breite, a.hoehe) != (b.breite, b.hoehe) or not a.breite or not a.hoehe:
        return False
    z, anders = 4 * a.breite, 0
    for j in range(a.hoehe):
        za, zb = a.rgba[j * z:(j + 1) * z], b.rgba[j * z:(j + 1) * z]
        if za == zb:
            continue
        for i in range(0, z, 4):
            if any(abs(za[i + k] - zb[i + k]) > schwelle for k in range(4)):
                anders += 1
                if anders > budget:
                    return False
    return True


# --- bekannte Dialoge ---

def _im_fenster(rahmen, groesse) -> bool:
    x, y, b, h = rahmen
    return 0 <= x and 0 <= y and b > 0 and h > 0 and x + b <= groesse[0] and y + h <= groesse[1]


def tabelle() -> list[dict]:
    """Die bekannten Dialoge für FLs Sprache. Im englischen FL zuerst die dort gemessenen (data/fenster/en/dialoge.json,
    gleiches Format, dazu titel_de), dann die deutschen, die dort keinen Eintrag haben: Manche Titel sind in beiden
    Sprachen gleich („Claude Notes“), und ob das Bild passt, sagt ohnehin erst der Pixelvergleich."""
    from fl_mcp import sprache
    if not TABELLE_EN.is_file() or not sprache.englisch():
        return _tabelle(TABELLE)
    en = _tabelle(TABELLE_EN)
    gemessen = {d["titel_de"] for d in en}
    return en + [d for d in _tabelle(TABELLE) if d["titel"] not in gemessen]


tabelle.cache_clear = lambda: _tabelle.cache_clear()


@lru_cache(maxsize=2)
def _tabelle(pfad: Path) -> list[dict]:
    """Die Dialoge einer Datei (geprüft: Meldungsfläche und Knöpfe im Fenster, je ein Referenzbild unter data/fenster/,
    destruktiv je Knopf)."""
    dialoge = json.loads(pfad.read_text(encoding="utf-8"))["dialoge"]
    for d in dialoge:
        groesse = d["groesse"]
        if not (d["titel"] or d.get("titel_de")) or not d["knoepfe"]:
            raise ValueError("%s: Dialog ohne Titel oder Knöpfe: %r" % (TABELLE.name, d))
        if not d["titel"] and sum(not x["titel"] and _passt(x["groesse"], groesse) for x in dialoge) > 1:
            raise ValueError("%s: zwei Dialoge ohne Titel in der Größe %r" % (TABELLE.name, groesse))
        flaechen = [("meldung", d.get("meldung") or {})] + list(d["knoepfe"].items())
        for name, k in flaechen:
            if not _im_fenster(k.get("rahmen") or (0, 0, 0, 0), groesse):
                raise ValueError("%s: %s von „%s“ liegt nicht im Fenster" % (TABELLE.name, name, d["titel"]))
            for art in ("bild", "bild_aktiv"):
                if not k.get(art) or not (ORDNER / k[art]).is_file():
                    raise ValueError("%s: %s von „%s“ ohne Referenzbild (%s)" % (TABELLE.name, name, d["titel"], art))
        for name, k in d["knoepfe"].items():
            if not isinstance(k.get("destruktiv"), bool):
                raise ValueError("%s: Knopf %s von „%s“ ohne destruktiv" % (TABELLE.name, name, d["titel"]))
        if d.get("theme_frei") is True and d.get("escape_sicher") is not True:
            raise ValueError("%s: „%s“ ist theme_frei ohne escape_sicher" % (TABELLE.name, d["titel"]))
    return dialoge


def _passt(a: tuple, b: tuple) -> bool:
    return all(abs(x - y) <= RAHMEN_TOLERANZ for x, y in zip(a, b))


def bekannt(titel: str, groesse: tuple) -> dict | None:
    """Der Tabellen-Eintrag mit genau diesem Titel und dieser Größe (± RAHMEN_TOLERANZ), sonst None. Ungeprüft: ob er
    es wirklich ist, sagt erst der Pixelvergleich (geprueft). Im englischen FL 26.2 haben viele Dialoge keinen Fenstertitel
    (live 15.12.: Werkzeuge der Piano Roll, Startfenster); ihr Eintrag hat titel "", und die Größe ist dort eindeutig."""
    return next((d for d in tabelle() if d["titel"] == titel and _passt(d["groesse"], groesse)), None)


def _skala(f: "Fenster", bild: Bild) -> float:
    """Pixel des vollen Bilds je Punkt des Fensters (bei NominalResolution 1)."""
    return bild.breite / f.groesse[0] if f.groesse[0] else 1.0


def geprueft(f: "Fenster", bild: Bild, knoepfe: list | None = None, aktiv: bool | None = None) -> dict | None:
    """Der bekannte Dialog, wenn Titel und Größe stimmen und die Meldungsfläche sowie die Knöpfe knoepfe (None: alle)
    Pixel für Pixel zu ihren Referenzbildern passen; sonst None (der Dialog gilt als unbekannt). Verglichen wird mit
    der Referenz des Zustands, in dem das Bild entstand: aktiv (FL vorne, None: jetzt gelesen) bild_aktiv, sonst bild
    (live 2026-10-30: FL zeichnet Beschriftung und Knöpfe aktiv heller)."""
    d = bekannt(f.titel, f.groesse)
    if d is None:
        return None
    namen = list(d["knoepfe"]) if knoepfe is None else knoepfe
    if any(n not in d["knoepfe"] for n in namen):
        return None
    art = "bild_aktiv" if (_aktiv_gezeichnet(f) if aktiv is None else aktiv) else "bild"
    s = _skala(f, bild)
    for flaeche in [d["meldung"]] + [d["knoepfe"][n] for n in namen]:
        if not pixel_gleich(_referenz(flaeche[art]), ausschnitt(bild, flaeche["rahmen"], s)):
            return None
    return d


def theme_frei(f: "Fenster") -> dict | None:
    """Der Tabellen-Eintrag, wenn er „theme_frei“ und escape_sicher ist und f als modales FL-Fenster mit diesem Titel und
    dieser Größe in AX steht (f.modal kommt vom AX-Partner mit gleichem Titel und Rahmen); sonst None. Ersetzt den
    Pixelvergleich nur für Escape, nie für einen Klick. Live 21.11.2026 (FL 26.1.7, Endtest Theme): „Welcome to FL Studio“
    im anderen Theme hat eine eingefärbte Titelzeile; einmal Escape an FLs pid mit FL vorne schloss es ohne Auswahl, auch
    im bisherigen Theme; AX bietet dort nur AXRaise, keinen Schließknopf."""
    d = bekannt(f.titel, f.groesse)
    if d is None or d.get("theme_frei") is not True or d.get("escape_sicher") is not True or f.modal is not True:
        return None
    return d


def knopf_mitte(knopf: dict) -> tuple:
    x, y, b, h = knopf["rahmen"]
    return x + b / 2, y + h / 2


def knopf_an(dialog: dict, x: float, y: float, rand: float = 0.0) -> tuple | None:
    """(Bedeutung, Knopf) des bekannten Knopfs, in dessen Rahmen (um rand erweitert) (x, y) liegt, sonst None."""
    for name, k in dialog["knoepfe"].items():
        kx, ky, kb, kh = k["rahmen"]
        if kx - rand <= x < kx + kb + rand and ky - rand <= y < ky + kh + rand:
            return name, k
    return None


# --- Fenster lesen ---

def _ax_fenster() -> tuple[list[dict], str]:
    """AX-Fakten der FL-Fenster des aktuellen Space: [{"titel", "rahmen", "modal", "haupt", "fokus", "el"}] und ein
    Fehlertext (leer, wenn AX lesbar war)."""
    try:
        app = menubar.fl_element()
        fokus = menubar.attribut(app, "AXFocusedWindow")
        fakten = []
        for w in menubar.attribut(app, "AXWindows") or []:
            fakten.append({"el": w, "titel": str(menubar.attribut(w, "AXTitle") or ""), "rahmen": _ax_rahmen(w),
                           "modal": bool(menubar.attribut(w, "AXModal")), "haupt": bool(menubar.attribut(w, "AXMain")),
                           "fokus": fokus is not None and w == fokus})
        return fakten, ""
    except AussenFehler as e:
        return [], str(e)


def _partner(roh: dict, ax: list[dict]) -> dict | None:
    """Das AX-Fenster zu einem sichtbaren Window-Server-Fenster: gleicher Titel, gleicher Rahmen, genau eins."""
    if not roh["auf_bildschirm"]:
        return None
    treffer = [a for a in ax if a["titel"] == roh["titel"] and a["rahmen"] is not None
               and _passt(a["rahmen"], roh["rahmen"])]
    return treffer[0] if len(treffer) == 1 else None


def _von_fl(roh: list[dict], pid: int) -> list[dict]:
    """Die Fenster von FLs pid, ohne unsichtbare Hilfsfenster (Alpha 0 oder ohne Fläche)."""
    return [w for w in roh if w["pid"] == pid and w["alpha"] > 0 and w["rahmen"][2] > 1 and w["rahmen"][3] > 1]


def _fl_roh() -> tuple[int, list[dict]]:
    """FLs geprüfte pid und ihre Fenster laut Window Server, alle Spaces."""
    pid = menubar.fl_pid()
    return pid, _von_fl(_cg_alle(), pid)


def _projekt_rahmen(roh: list[dict]) -> list[tuple]:
    """Die Rahmen der sichtbaren FL-Projektfenster in roh (FLs Fenster laut Window Server)."""
    return [w["rahmen"] for w in roh if w["auf_bildschirm"] and PROJEKTFENSTER.fullmatch(w["titel"] or "")]


def _fenster(roh: dict, ax: list[dict], projekt: list | tuple = ()) -> Fenster:
    """projekt: die Rahmen der sichtbaren Projektfenster (_projekt_rahmen) für Fenster.wie_projekt."""
    a = _partner(roh, ax)
    return Fenster(roh["id"], roh["titel"], roh["rahmen"], roh["auf_bildschirm"], roh["ebene"],
                   a["modal"] if a else None, a["haupt"] if a else None, a["fokus"] if a else None,
                   _wie_projekt(roh, projekt))


def _wie_projekt(roh: dict, projekt) -> bool:
    """Ohne Titel, auf dem Bildschirm, auf der Ebene des Pickers und genau im Rahmen eines sichtbaren Projektfensters."""
    return (not roh["titel"] and roh["auf_bildschirm"] and roh.get("ebene") == PICKER_EBENE
            and any(_passt(p, roh["rahmen"]) for p in projekt))


def liste() -> list[Fenster]:
    """FLs Fenster auf allen Spaces (Window Server) mit den AX-Fakten des aktuellen Space."""
    _, roh = _fl_roh()
    ax, _ = _ax_fenster()
    projekt = _projekt_rahmen(roh)
    return [_fenster(w, ax, projekt) for w in roh]


def fl_fenster_liste() -> list[dict]:
    """FLs Fenster für Claude: id, Titel (Daten, gekürzt), modal, Hauptfenster, Fokus, Rahmen, auf dem Bildschirm."""
    return [f.daten() for f in liste()]


def dialoge() -> list[Fenster]:
    """Die modalen FL-Fenster des aktuellen Space (AX); andere Spaces sieht AX nicht."""
    return [f for f in liste() if f.modal]


def ws_rueckfragen() -> list[Fenster]:
    """FLs Rückfragen („Bestätigen“, RUECKFRAGE_TITEL) auf dem Bildschirm, nur aus dem Window Server: auch dann, wenn FL
    anhält und AX nichts sagt (Fixliste G, 18.12.2026)."""
    return [_fenster(w, []) for w in _fl_sichtbar() if (w["titel"] or "").startswith(RUECKFRAGE_TITEL)]


# --- Popups (Modulkopf) ---

def _fl_fenster_roh() -> list[dict]:
    """FLs Fenster laut Window Server, alle Spaces; fragt FL nicht (dünne Schicht, Unit-Tests ersetzen genau diese)."""
    return _fl_roh()[1]


def _fl_sichtbar_roh() -> list[dict]:
    """FLs Fenster auf dem Bildschirm laut Window Server (dünne Schicht, Unit-Tests ersetzen genau diese)."""
    pid = menubar.fl_pid()
    return [w for w in _von_fl(_cg_sichtbar(pid), pid) if w["auf_bildschirm"]]


_GETEILT = threading.local()    # während eines Blicks der Wache: eine Lesung der sichtbaren Fenster für Popups und Blindheit


def _fl_sichtbar() -> list[dict]:
    """_fl_sichtbar_roh, innerhalb eines Blicks von bruecke_frei nur einmal gelesen (Prüfstand 08.11.)."""
    roh = getattr(_GETEILT, "roh", None)
    if roh is None:
        roh = _fl_sichtbar_roh()
        if getattr(_GETEILT, "an", False):
            _GETEILT.roh = roh
    return roh


def _anzeige(w: dict) -> bool:
    """Ist das Window-Server-Fenster w FLs schmale Anzeige auf der Menü-Ebene (ohne Titel, Ebene POPUP_EBENE, Höhe unter
    ANZEIGE_HOEHE_MAX)? Dann ist es kein Menü: nie ein Popup, nie ein Escape."""
    return not w["titel"] and w.get("ebene") == POPUP_EBENE and w["rahmen"][3] < ANZEIGE_HOEHE_MAX


def popups() -> list[Fenster]:
    """FLs offene Popups, nur über den Window Server: geht auch, wenn AX nicht antwortet, und fragt nie die Brücke. Ein
    Popup steht immer auf dem Bildschirm: darum nur die sichtbaren Fenster (3 ms statt 46 ms für alle Spaces)."""
    roh = _fl_sichtbar()
    projekt = _projekt_rahmen(roh)
    if projekt:     # „nicht auf dem Bildschirm“ heißt nur mit FL auf dem Bildschirm „zu“; liegt FL woanders (Schreibtisch, Cmd+H), bleibt die Merkung (Phase 8, A2-4)
        _POPUP_IDS.intersection_update(w["id"] for w in roh if w["auf_bildschirm"] and not w["titel"])
    return [f for f in (_fenster(w, [], projekt) for w in roh) if f.popup]


def ohne_titel() -> frozenset:
    """Ids der FL-Fenster ohne Titel auf dem Bildschirm: Stand vor einem Schritt, der ein Popup öffnet."""
    return frozenset(w["id"] for w in _fl_sichtbar() if w["auf_bildschirm"] and not w["titel"])


def popup_merken(vorher: frozenset) -> None:
    """Was seit vorher neu ohne Titel auf dem Bildschirm steht und größer als eine Hinweis-Blase ist, ist das Popup dieses Schritts, auch in einer ungemessenen Größe.
    Auf der Menü-Ebene (POPUP_EBENE) gilt die Mindestgröße nicht: FLs Untermenüs sind dort schmaler oder flacher (Messung E1a); auf jeder anderen Ebene bleibt sie.
    Nie FLs schmale Anzeige auf der Menü-Ebene (_anzeige: Höhe unter ANZEIGE_HOEHE_MAX, kein Menü): Steht eine solche
    neu da, kommt sie in SPERR_IDS wie nach der Frist in fenster_einordnen (kein Escape, die Wache sperrt; der Eintrag
    fällt heraus, wenn das Fenster weg ist). Prüfung Baurunde 4, M2: vorher stand sie in keiner Liste.
    Nie ein Fenster, das die Klick-Route als gesperrt eingeordnet hat (SPERR_IDS: Art nicht belegt, kein Escape)."""
    neu = [w for w in _fl_sichtbar() if w["auf_bildschirm"] and not w["titel"] and w["id"] not in vorher]
    SPERR_IDS.update(w["id"] for w in neu if _anzeige(w))
    _POPUP_IDS.update(w["id"] for w in neu
                      if (w.get("ebene") == POPUP_EBENE or min(w["rahmen"][2:]) > POPUP_MIN) and not _anzeige(w)
                      and w["id"] not in SPERR_IDS)


def mit_titel() -> frozenset:
    """Ids der FL-Fenster mit Titel auf dem Bildschirm: Stand vor einem Klick (fenster_einordnen)."""
    return frozenset(w["id"] for w in _fl_sichtbar() if w["auf_bildschirm"] and w["titel"])


def gesperrte() -> list[Fenster]:
    """FLs Fenster, die die Brücke sperren, ohne Popup zu sein: die aus SPERR_IDS und jedes auf dem Bildschirm mit einem
    Titel aus SPERR_TITEL. Nur Window Server. Ein Eintrag in SPERR_IDS fällt erst heraus, wenn es sein Fenster im Window
    Server gar nicht mehr gibt (alle Schreibtische): Liegt FL auf einem anderen Schreibtisch oder ist es ausgeblendet,
    steht der Dialog noch offen und gilt weiter als gesperrt (Code-Prüfung Task 14, S-W1). Alle Schreibtische werden nur
    gelesen, wenn ein gemerktes Fenster nicht auf dem Bildschirm steht (rund 46 ms)."""
    roh = [w for w in _fl_sichtbar() if w["auf_bildschirm"]]
    fehlt = SPERR_IDS - {w["id"] for w in roh}
    if fehlt:
        alle = {w["id"]: w for w in _fl_fenster_roh()}
        SPERR_IDS.intersection_update(alle)
        roh = roh + [alle[i] for i in sorted(fehlt) if i in alle]
    return [_fenster(w, []) for w in roh if w["id"] in SPERR_IDS or (w["titel"] and w["titel"] in SPERR_TITEL)]


def gesperrt_im_fokus() -> Fenster | None:
    """Ein gesperrtes Fenster mit Titel (ein Dialog), das in FL den Fokus hat (AXFocusedWindow), sonst None. Ein Escape
    an FLs pid ginge dann womöglich an dieses Fenster statt an ein Popup (Bedenken B1 von Task 14; wer die Taste wirklich
    bekommt, misst Teil B). Ist der Fokus nicht lesbar, gilt das erste gesperrte Fenster mit Titel als im Fokus."""
    mit_titel = [f for f in gesperrte() if f.titel]
    if not mit_titel:
        return None
    try:
        fokus = menubar.attribut(menubar.fl_element(), "AXFocusedWindow", streng=True)
        titel = None if fokus is None else str(menubar.attribut(fokus, "AXTitle", streng=True) or "")
    except Exception:       # nicht lesbar: nicht ausgeschlossen
        return mit_titel[0]
    return next((f for f in mit_titel if f.titel == titel), None)


def sperr_text(f: Fenster) -> str:
    """Für Antworten: welches gesperrte Fenster offen ist (ich schließe es nicht selbst)."""
    return ("Fenster %s (%g × %g, fl_fenster id %d; ich schließe es nicht von mir aus, kein Escape ins Ungewisse)"
            % (f.name() if f.titel else "ohne Titel", f.rahmen[2], f.rahmen[3], f.id))


def _ax_arten() -> list[dict]:
    """Rolle, Titel, Rahmen und AXModal jedes Eintrags von FLs AXWindows, streng gelesen: jeder AX-Fehler wirft (der
    Aufrufer sperrt dann). Dazu fokus: Ist der Eintrag FLs AXFocusedWindow (True oder False)? None, wenn sich das
    fokussierte Fenster nicht lesen ließ: Dann ist nur diese eine Bedingung unbelegt (_ax_art), alles andere gilt weiter."""
    app = menubar.fl_element()
    try:
        fokus, lesbar = menubar.attribut(app, "AXFocusedWindow", streng=True), True
    except Exception:
        fokus, lesbar = None, False
    return [{"rolle": menubar.attribut(w, "AXRole", streng=True), "titel": str(menubar.attribut(w, "AXTitle", streng=True) or ""),
             "rahmen": _ax_rahmen(w), "modal": menubar.attribut(w, "AXModal", streng=True),
             "fokus": (fokus is not None and w == fokus) if lesbar else None}
            for w in menubar.attribut(app, "AXWindows", streng=True) or []]


def _ax_art(roh: dict, ax: list[dict] | None) -> str:
    """Wie AX ein FL-Fenster ohne Titel führt: "blase" (AXHelpTag), "fenster" (nicht modales AXWindow ohne Titel),
    "menue" (ebenso, aber im Window Server auf der Menü-Ebene POPUP_EBENE und belegt NICHT FLs AXFocusedWindow: so
    führt AX FLs Menüs, Messung E1a; ein losgelöster Editor liegt auf Ebene 3 und ist AXFocusedWindow),
    "titel" (ein AXWindow mit Titel: wie ein Fenster mit Titel, gesperrt), "kein_fenster"
    (AX führt es gar nicht oder mit einer anderen Rolle) oder "unklar" (AX nicht lesbar, ein Eintrag ohne lesbaren
    Rahmen, mehrere passende, ein modales Fenster). Zugeordnet nur über den Rahmen (± RAHMEN_TOLERANZ); der Titel in AX
    ist egal: Führt AX dasselbe Fenster mit Titel als normales Fenster, ist es kein Popup (S-N1)."""
    if ax is None:
        return "unklar"
    passt = [a for a in ax if a["rahmen"] is None or _passt(a["rahmen"], roh["rahmen"])]
    if not passt:
        return "kein_fenster"
    if len(passt) > 1 or passt[0]["rahmen"] is None:
        return "unklar"
    if passt[0]["rolle"] == "AXHelpTag":
        return "blase"
    if passt[0]["rolle"] == "AXWindow":
        # Ein Titel in AX gilt wie ein Titel im Window Server (Regel 4 in fenster_einordnen: gesperrt), auch wenn der
        # Window Server für dasselbe Fenster keinen liefert: Ein Dialog sähe genauso aus. Messung E1 (14.11.): Ein
        # losgelöster Editor trägt nach channels.showEditor einen Titel, direkt nach dem Menü „Losgelöst“ keinen; die
        # Regel bleibt (Ruling: kein Editor wird über AX freigegeben).
        if passt[0]["titel"]:
            return "titel"
        if passt[0]["modal"] is not False:
            return "unklar"
        # Menü oder Fenster: Nur wenn Ebene und Fokus lesbar sind und beide für ein Menü sprechen, ist es eins.
        return "menue" if roh.get("ebene") == POPUP_EBENE and passt[0].get("fokus") is False else "fenster"
    return "kein_fenster"


def fenster_einordnen(vorher_ohne_titel: frozenset, vorher_mit_titel: frozenset, erwartet: str) -> dict:
    """Ordnet nach einem eigenen Klick jedes FL-Fenster ein, das seitdem neu auf dem Bildschirm steht. erwartet sagt, was
    der Klick laut Katalog öffnet: "popup", "fenster" (ein Editor), "dialog" oder "nichts". Liest nur Window Server und
    AX, nie die Brücke. Regeln, in dieser Reihenfolge:
    1. Hinweis-Blase (AX-Rolle AXHelpTag, wie in keys._kein_dialog): wird nicht gemerkt, sperrt nichts.
    2. Popup, belegt: ohne Titel, gemessene Größe (POPUPS) oder erwartet "popup", und AX führt es nicht als normales
       Fenster. Oder AX führt es als nicht modales AXWindow ohne Titel (so führt AX FLs Menüs, Messung E1a), und alle
       gelten: Ebene im Window Server gleich POPUP_EBENE, es ist nicht FLs AXFocusedWindow, AX meldet es nicht modal,
       und (erwartet "popup" oder gemessene Größe). Ist eines davon nicht lesbar: Regel 5. Oder der Picker ab 26.1.7
       (_wie_projekt: Ebene PICKER_EBENE, genau im Rahmen eines sichtbaren Projektfensters; AX führt ihn gar nicht oder
       als nicht modales AXWindow, auch wenn der Katalog anderes erwartet). -> _POPUP_IDS. Keine
       Mindestgröße: FLs Kontextmenüs sind kleiner als 100 Punkte. Ausnahme, enger: FLs schmale Anzeige auf der
       Menü-Ebene (_anzeige) ist nie ein Popup. Auf ihr Verschwinden wird hier bis ANZEIGE_FRIST s gewartet (dann steht
       sie in keiner Liste); steht sie danach noch: Regel 5. Ein zweiter Blick wartet auf eine schon gesperrte nicht mehr.
    3. Editor oder anderes Arbeitsfenster, erklärt: erwartet "fenster", ohne Titel, AX führt es als nicht modales
       AXWindow, und es liegt nicht auf der Menü-Ebene (ein Fenster der Ebene POPUP_EBENE wird nie freigegeben).
       -> freigegeben (keine Liste): Ein losgelöster Plugin-Editor ist kein Popup und sperrt die Brücke nicht.
    4. Fenster mit Titel (ein Dialog, auch ein fremder Skript-Dialog, auch wenn AX ihn nicht modal meldet): -> SPERR_IDS.
    5. Alles andere (ohne Titel und Art nicht belegt, oder AX nicht lesbar): -> SPERR_IDS. Zu viel sperren ist erlaubt,
       durchlassen nie; aber kein Escape ins Ungewisse.
    Jeder Blick ordnet neu ein (ein Fenster steht danach in höchstens einer Liste). Rückgabe: {"popups": [ids],
    "freigegeben": [ids], "gesperrt": [ids]}."""
    def neue() -> list:
        return [w for w in _fl_sichtbar() if w["auf_bildschirm"] and w["id"] not in vorher_ohne_titel
                and w["id"] not in vorher_mit_titel]
    neu, ende = neue(), time.monotonic() + ANZEIGE_FRIST
    while any(_anzeige(w) and w["id"] not in SPERR_IDS for w in neu) and time.monotonic() < ende:
        _warten(ANZEIGE_TAKT)           # FLs Anzeige verschwindet von selbst (rund 1,2 s)
        neu = neue()
    out: dict = {"popups": [], "freigegeben": [], "gesperrt": []}
    if not neu:
        return out
    projekt = _projekt_rahmen(_fl_sichtbar())       # Picker ab 26.1.7 im Projektrahmen (Re-Review 4bded78, 3)
    try:
        ax = _ax_arten()
    except Exception:       # nicht lesbar: nichts ist belegt
        ax = None
    for w in neu:
        if w["titel"]:
            art = "titel"
        elif _wie_projekt(w, projekt):  # der Picker teilt seinen Rahmen mit dem Projektfenster: das zählt nicht als zweites
            art = _ax_art(w, None if ax is None else [a for a in ax if not PROJEKTFENSTER.fullmatch(a["titel"])])
        else:
            art = _ax_art(w, ax)
        if art == "blase":
            continue
        _POPUP_IDS.discard(w["id"])
        SPERR_IDS.discard(w["id"])
        if ((art in ("kein_fenster", "menue") and not _anzeige(w)
                and (erwartet == "popup" or any(_passt(g, w["rahmen"][2:]) for g in POPUPS)))
                or (art in ("kein_fenster", "fenster") and _wie_projekt(w, projekt))):
            _POPUP_IDS.add(w["id"])
            out["popups"].append(w["id"])
        elif art == "fenster" and erwartet == "fenster" and w.get("ebene") != POPUP_EBENE:
            out["freigegeben"].append(w["id"])
        else:
            SPERR_IDS.add(w["id"])
            out["gesperrt"].append(w["id"])
    return out


def popup_text(f: Fenster, wie_zu: bool = True) -> str:
    """Für Antworten: welches Popup und (wie_zu) wie es zugeht."""
    return ("Popup „%s“ (Fenster ohne Titel, %g × %g, fl_fenster id %d%s)"
            % (f.popup, f.rahmen[2], f.rahmen[3], f.id,
               "; zu geht es mit fl_fenster schliessen: nur Escape an FL, ohne Auswahl" if wie_zu else ""))


# --- die Wache der Brücke ---

# Absturz 2026-11-01 (Logbuch 10:35, EAccessViolation im Hauptthread): Ein Aufruf über die Brücke, während ein modaler Dialog aufging.
# Im Produkt geht darum nichts über die Brücke, solange AX ein modales FL-Fenster (oder ein Menü) zeigt. Die Prüfung ist dieselbe wie vor
# jeder Taste (keys._kein_dialog ohne Hauptfenster-Forderung, seit Prüfer Teil B auch für Popups) und steht vor JEDER Anfrage, auch Ping und Nachlauf; live hat der Zeuge der
# Prüfung (tests/abnahme/api_frei.Brueckenzeuge) dieses Lesen vor über 2000 Aufrufen gemacht. Bleibt: (1) ein Dialog, der zwischen Prüfung und
# Senden aufgeht (bekannte Dialog-Schritte wartet der Ausführer darum nur über AX ab, DIALOG_ERSCHEINT); (2) AXWindows zeigt nur den
# aktuellen Space (keys.py, LIVE OFFEN): dafür _blind_neu.
WACHE_OFFEN = ("In FL ist ein Dialog oder Menü offen (%s). Solange es offen ist, geht nichts über die Verbindung an FL (ein Aufruf in "
               "einen offenen Dialog hat FL schon abstürzen lassen); nichts gesendet. Dialoge und Popups mit fl_fenster ansehen und schließen, ein Menü "
               "schließt der Nutzer.")
WACHE_BLIND = ("Ob in FL ein Dialog offen ist, kann ich gerade nicht prüfen (%s). Ungeprüft geht nichts über die Verbindung an FL (ein "
               "Aufruf in einen offenen Dialog hat FL schon abstürzen lassen); nichts gesendet.")
WACHE_NOCHMAL = 0.05    # s bis zum zweiten Lesen, wenn AX kurz scheiterte (ein Fenster ging gerade zu)
# FL lange hinten oder auf einem anderen Space (Prüfer 08:34): AXWindows zeigt nur ein Fenster „FL Studio“ ohne Rahmen, _kein_dialog lässt durch, ein Dialog bliebe unsichtbar.
# Sperren hieße: FL im Hintergrund dauerhaft unbenutzbar. Durchlassen hieße: fail open. Darum entscheidet dort der Window Server, den das nicht stört: Ein Dialog ist immer ein
# neues Fenster mit Titel. Was beim letzten Mal, als AX das Projektfenster zeigte, schon da war (_BEKANNT), ist keiner; alles andere sperrt, bis AX wieder sieht.
WACHE_HINTEN = ("Die Bedienungshilfen zeigen FLs Fenster gerade nicht (FL liegt lange im Hintergrund oder auf einem anderen Schreibtisch), und ich kenne %s nicht. Ob das ein "
                "Dialog ist, kann ich so nicht prüfen; nichts gesendet. Hol FL einmal kurz nach vorne, danach geht es auch wieder mit FL hinten.")
_BEKANNT: frozenset = frozenset()     # (id, Titel) von FLs Fenstern mit Titel (alle Spaces) beim letzten Blick, bei dem AX das Projektfenster zeigte
# Alle Spaces zu lesen kostet rund 46 ms (Prüfstand 08.11.); _BEKANNT wird darum im Normalfall nur neu gelesen, wenn sich FLs sichtbare Fenster mit Titel geändert haben
# oder BEKANNT_FRIST um ist. Ein älterer Stand kann nur zu viel sperren, nie einen Dialog durchlassen: was neu ist, fehlt darin.
BEKANNT_FRIST = 2.0
_BEKANNT_STAND: tuple = (None, 0.0)   # (sichtbare FL-Fenster mit Titel, Zeit) beim letzten Lesen aller Spaces


def _mit_titel(roh: list[dict]) -> frozenset:
    """(id, Titel) der Fenster mit Titel, ohne Projektfenster."""
    return frozenset((w["id"], w["titel"]) for w in roh if w["titel"] and not PROJEKTFENSTER.fullmatch(w["titel"]))


def _ax_zeigt(titel: set) -> bool:
    """Steht eins dieser Fenster in AXWindows? Ein AX-Fehler gilt als nicht lesbar (fail closed beim Aufrufer)."""
    return any(menubar.attribut(w, "AXTitle", streng=True) in titel
               for w in menubar.attribut(menubar.fl_element(), "AXWindows", streng=True) or [])


def blind_pruefen(ax_sagte_frei: bool = True) -> bool:
    """Zeigt AX FLs Projektfenster nicht? True: nein, und seit dem letzten Blick, bei dem es das tat, ist kein Fenster mit Titel neu (FLWacheBlind, wenn doch). False: AX zeigt
    es; hat es auch sonst nichts gemeldet (ax_sagte_frei), gilt der Stand als bekannt. Ohne Projektfenster im Window Server (kein Titel lesbar, kein Projekt) bleibt nur AX:
    False, keine Sperre aus Unwissen. Normalfall (Projektfenster auf dem Bildschirm, AX zeigt es): nur die sichtbaren Fenster; alle Spaces nur, wenn sich FLs sichtbare
    Fenster mit Titel geändert haben oder BEKANNT_FRIST um ist. Sonst (Blindheits-Fall, FL auf einem anderen Space) alle Spaces wie bisher."""
    global _BEKANNT, _BEKANNT_STAND
    sichtbar = _fl_sichtbar()
    projekt = {w["titel"] for w in sichtbar if PROJEKTFENSTER.fullmatch(w["titel"])}
    if projekt and _ax_zeigt(projekt):
        if ax_sagte_frei:
            stand = _mit_titel(sichtbar)
            if stand != _BEKANNT_STAND[0] or time.monotonic() - _BEKANNT_STAND[1] >= BEKANNT_FRIST:
                _BEKANNT, _BEKANNT_STAND = _mit_titel(_fl_fenster_roh()), (stand, time.monotonic())
        return False
    roh = _fl_fenster_roh()
    projekt = {w["titel"] for w in roh if PROJEKTFENSTER.fullmatch(w["titel"])}
    titel = _mit_titel(roh)
    if not projekt or _ax_zeigt(projekt):
        if ax_sagte_frei:
            _BEKANNT, _BEKANNT_STAND = titel, (_mit_titel(sichtbar), time.monotonic())
        return False
    neu = sorted(t for _, t in titel - _BEKANNT)
    if neu:
        raise FLWacheBlind(WACHE_HINTEN % ", ".join(titel_daten(t) for t in neu))
    return True


# Live 28.11.2026 (Phase 8, Lauf 2, A2-4): Kanaloptionen offen (Ebene 101, 564 × 762), dann FL mit Cmd+H ausgeblendet.
# Das Menüfenster blieb, aber nicht auf dem Bildschirm; popups() (nur sichtbare Fenster) sah es nicht, AX zeigt das
# Projektfenster eines ausgeblendeten FL weiter, und die Wache ließ fl_zustand durch. FL antwortete normal, auch nach dem
# Zurückholen und Aktivieren; das Menü kam nicht wieder (ein neues Menü bekam eine neue id, das alte Fenster blieb als
# Rest liegen, ein mit Escape geschlossenes verschwand ganz). FL schließt es beim Ausblenden also wohl selbst; ebenso,
# sobald eine andere App nach vorne kommt (S-1, live: Fenster ganz weg, fl_fenster meldet „gibt es nicht mehr“). Trotzdem
# (fail closed): Ein Menü, das Claude selbst geöffnet hat (_POPUP_IDS), sperrt, solange FLs Projektfenster nicht auf dem
# Bildschirm steht; steht es wieder da, fällt das Menü in popups() aus der Merkung. Den Rest allein nicht zu zählen hält
# FL ausgeblendet benutzbar (sonst sperrte jedes einmal beim Ausblenden offene Menü bis zum Neustart).
WACHE_VERBORGEN = ("FL ist ausgeblendet oder liegt auf einem anderen Schreibtisch, und mein Menü von vorhin (Fenster ohne "
                   "Titel, %g × %g) ist vielleicht noch offen. So geht nichts über die Verbindung an FL; nichts gesendet. Hol "
                   "FL einmal nach vorne, dann prüfe ich es neu.")


def verborgene_menues() -> list[dict]:
    """Menüs, die Claude selbst geöffnet hat (_POPUP_IDS) und die es noch gibt, während FLs Projektfenster nicht auf dem
    Bildschirm steht (ausgeblendet, anderer Schreibtisch). Leer, wenn das Projektfenster auf dem Bildschirm steht (dann
    sieht popups() jedes Menü) oder es gar keins gibt (kein Projekt: keine Sperre aus Unwissen, Phase 8, A2-6). Nur der
    Window Server, nie die Brücke."""
    if _projekt_rahmen(_fl_sichtbar()):
        return []
    alle = _fl_fenster_roh()
    if not any(PROJEKTFENSTER.fullmatch(w["titel"] or "") for w in alle):
        return []
    return [w for w in alle if w["id"] in _POPUP_IDS and not w["titel"] and not w["auf_bildschirm"]]


def _fl_belegt_aus() -> bool:
    """Läuft FL belegt nicht? Auch frisch keine geprüfte FL-pid (menubar.fl_pid), und die Prozessliste war lesbar (sonst wirft
    sie). FL läuft oder es ist nicht prüfbar: False (Phase 8, A2-6)."""
    try:
        menubar.fl_pid()
    except menubar.FLNichtGefunden:
        return True
    except Exception:
        return False
    return False


def bruecke_frei() -> None:
    """Die Wache von server.get_bridge: wirft FLDialogOffen, wenn ein modales FL-Fenster, ein Popup (_POPUP_IDS, gemessene Größen), ein gesperrtes Fenster (SPERR_IDS,
    SPERR_TITEL; beides über keys._kein_dialog) oder ein Menü offen ist, FLWacheBlind, wenn sich das
    nicht prüfen lässt (fail closed; einmal neu gelesen, außer AX hat seine ganze Frist schon gewartet: dann ist FL beschäftigt). FL läuft
    belegt nicht (_fl_belegt_aus): kein Dialog, die Brücke sagt selbst, dass FL nicht erreichbar ist. Liest nur AX und den Window Server, fragt FL nie über die Brücke."""
    from fl_mcp.routes import keys
    for nochmal in (True, False):
        t0 = time.monotonic()
        _GETEILT.an, _GETEILT.roh = True, None      # je Blick eine Lesung der sichtbaren Fenster (Popups, Blindheit)
        try:
            keys._kein_dialog(hauptfenster=False)
            verborgen = verborgene_menues()
            if verborgen:
                raise FLDialogOffen(WACHE_VERBORGEN % tuple(verborgen[0]["rahmen"][2:]))
            blind_pruefen()
            return
        except keys.DialogOffen as e:
            raise FLDialogOffen(WACHE_OFFEN % (e.fakten or "Dialog offen")) from None
        except menubar.FLNichtGefunden:
            if _fl_belegt_aus():
                return
            if not nochmal:     # FL läuft, nur etwas davon ist nicht lesbar (z. B. AXMenuBar ohne Wert): fail closed (Phase 8, A2-6)
                raise FLWacheBlind(WACHE_BLIND % "FL läuft, meldet den Bedienungshilfen aber keine Menüleiste") from None
        except (FLWacheBlind, FLDialogOffen):     # FLDialogOffen: verborgene_menues
            raise
        except keys.AXFensterUnklar as e:       # AXWindows ohne echte Fenster: dieselbe Blindheit, nur in anderer Form (Rolle statt Titel); zeigt AX das Projektfenster doch, unklar
            try:        # sie kam aus der AXWindows-Schleife, vor der Popup-Prüfung: Popups und gesperrte Fenster (Window Server) hier nachholen (Phase 8, E-2)
                keys._popup_pruefen()
            except keys.DialogOffen as d:
                raise FLDialogOffen(WACHE_OFFEN % (d.fakten or "Dialog offen")) from None
            except Exception as f:
                raise FLWacheBlind(WACHE_BLIND % f) from None
            if blind_pruefen(ax_sagte_frei=False):
                return
            raise FLWacheBlind(WACHE_BLIND % e) from None
        except Exception as e:
            if not nochmal or time.monotonic() - t0 >= menubar.TIMEOUT:
                raise FLWacheBlind(WACHE_BLIND % e) from None
        finally:
            _GETEILT.an, _GETEILT.roh = False, None
        _warten(WACHE_NOCHMAL)


def hole(fid: int) -> Fenster:
    """Fenster fid, frisch gelesen; es muss jetzt FLs geprüfter pid gehören (sonst FensterFehler)."""
    pid = menubar.fl_pid()
    alle = _cg_alle()
    roh = next((w for w in alle if w["id"] == fid), None)
    if roh is None:
        raise FensterFehler("Fenster %d gibt es nicht (mehr)." % fid)
    if roh["pid"] != pid:
        raise FensterFehler("Fenster %d gehört nicht zu FL Studio; ich fasse nur FLs Fenster an." % fid)
    ax, _ = _ax_fenster()
    return _fenster(roh, ax, _projekt_rahmen(_von_fl(alle, pid)))


KEIN_BILD = "Von Fenster %s kam kein Bild (liegt es auf einem anderen Space oder ist es minimiert?)."


def _bild_von(f: Fenster) -> Bild:
    bild = _aufnahme(f.id)
    if bild is None or not bild.png:
        raise FensterFehler(KEIN_BILD % f.name())
    return bild


def _bild_wie(f: Fenster, versatz: tuple) -> Bild:
    """Ein frisches Bild mit dem Versatz versatz; (0, 0) ist _bild_von."""
    if versatz == (0.0, 0.0):
        return _bild_von(f)
    bild = next(iter(_aufnahmen_versetzt(f.id, f.groesse, (versatz,))), None)
    if bild is None:
        raise FensterFehler(KEIN_BILD % f.name())
    return bild


def _phasen(f: Fenster, bild: Bild):
    """bild, danach frische Bilder desselben Fensters mit den übrigen Versätzen (HALBE und 0), jedes erst bei Bedarf."""
    yield bild
    if bild.versatz != (0.0, 0.0):
        yield _bild_von(f)
    yield from _aufnahmen_versetzt(f.id, f.groesse, [v for v in HALBE if v != bild.versatz])


def fenster_bild(fid: int) -> bytes:
    """PNG genau von FL-Fenster fid (nie ein anderes Fenster oder der ganze Bildschirm)."""
    return _bild_von(hole(fid)).png


def ansehen(fid: int) -> tuple[Fenster, Bild, dict | None, float]:
    """Bild und Fakten von FL-Fenster fid, der geprüft bekannte Dialog (oder None) und der massstab (Punkte je Pixel
    des PNG). Merkt Titel, Größe und das ganze Bild für einen Klick an x/y (GESEHEN)."""
    f = hole(fid)
    bild = _bild_von(f)
    massstab = f.groesse[0] / bild.png_groesse[0] if bild.png_groesse[0] else 1.0
    aktiv = _aktiv_gezeichnet(f)
    GESEHEN[fid] = Gesehen(f.titel, f.groesse, massstab, ausschnitt(bild, (0, 0) + f.groesse, _skala(f, bild)), aktiv)
    return f, bild, geprueft(f, bild, aktiv=aktiv), massstab


# --- Fokus des Dialogs (Fokus-Fix, live 2026-10-31) ---

def _aktiv_gezeichnet(f: Fenster) -> bool:
    """Zeichnet FL den Dialog aktiv (hellere Beschriftung, Referenz „bild_aktiv“)? Nur als Key-Fenster: FL vorne UND der
    Dialog im AX-Fokus. Live 2026-10-31: nach „vorige App zurück“ lag die Claude-App vorne, der Dialog verlor den Fokus;
    FL wieder vorne machte ihn nicht zum Key-Fenster, er blieb inaktiv gezeichnet."""
    return f.fokus is True and _fl_vorne()


def _heben(f: Fenster) -> None:
    """Macht den Dialog f zum Key-Fenster, wenn er es nicht ist: AXRaise am AX-Fenster (FL ist schon vorne), dann kurz
    warten. Ob es wirkte, prüft der Aufrufer am frisch gelesenen Fokus."""
    ax, _ = _ax_fenster()
    a = _partner({"titel": f.titel, "rahmen": f.rahmen, "auf_bildschirm": f.auf_bildschirm}, ax)
    if a is not None and not a["fokus"]:
        menubar._ax_aktion(a["el"], "AXRaise")
        _warten(HEBEN_WARTEN)


# --- Wächter ---

def _angreifbar(f: Fenster, d: dict | None) -> None:
    """Nur modale Dialoge (AX) oder geprüft bekannte, als nicht modal schließbar geführte; ohne Titel nur im englischen
    FL und nur, wenn AX ihn modal meldet (FLs Menüs sind nie modal), nie das Hauptfenster, nie das Projektfenster (fail
    closed: unbekanntes modal heißt nein)."""
    from fl_mcp import sprache
    if not f.titel and not (f.modal is True and sprache.englisch()):
        raise FensterFehler("Fenster %d hat keinen Titel; das fasse ich nicht an." % f.id)
    if f.haupt is True or f.projektfenster:
        raise FensterFehler("Fenster %s ist FLs Hauptfenster; das schließe und beklicke ich mit der Fenster-Route nicht."
                            % f.name())
    if f.modal is True or (d is not None and d.get("nicht_modal") is True):
        return
    raise FensterFehler("Fenster %s ist kein modaler Dialog (AX modal: %s); mit der Fenster-Route fasse ich nur Dialoge "
                        "an." % (f.name(), f.modal))


def _klickbar(f: Fenster, x: float, y: float) -> tuple:
    """Prüft, was ohne Senden feststeht; gibt den Bildschirmpunkt zurück."""
    if not f.auf_bildschirm:
        raise FensterFehler("Fenster %s liegt nicht auf dem aktuellen Schreibtisch (anderer Space oder minimiert); so "
                            "klicke ich nicht. Den Nutzer bitten, zu FL zu wechseln." % f.name())
    b, h = f.groesse
    if not (0 <= x < b and 0 <= y < h):
        raise FensterFehler("Punkt (%g, %g) liegt außerhalb von Fenster %s (%g x %g Punkte)." % (x, y, f.name(), b, h))
    px, py = f.rahmen[0] + x, f.rahmen[1] + y
    if not _im_freien_bereich(px, py):
        raise FensterFehler("Punkt (%g, %g) von Fenster %s liegt nicht im freien Bildschirmbereich (Dock, Menüleiste oder "
                            "Rand); so klicke ich nicht." % (x, y, f.name()))
    return px, py


# Die Gründe von unruhe, die für eine Taste an FL zählen (die Maus-Gründe gelten für Tasten nicht).
TASTEN_GRUENDE = ("modifikator", "tasten", "diktat")
UNRUHE_TEXT = {
    "maustaste": "Eine Maustaste ist gerade gedrückt; ich klicke nicht, solange jemand die Maus benutzt. "
                 "Nichts geklickt; gleich noch einmal versuchen.",
    "modifikator": "Gerade wird eine Taste (Cmd, Ctrl, Option oder Shift) gehalten; solange jemand tippt, "
                   "hole ich FL nicht nach vorne und klicke nicht. Nichts geklickt.",
    "maus": "Die Maus wurde gerade bewegt (vor %.2f s); ich klicke nicht, solange jemand die Maus "
            "benutzt. Nichts geklickt; gleich noch einmal versuchen.",
    "tasten": "Es wurde gerade getippt (vor %.2f s); solange jemand tippt, hole ich FL nicht nach vorne "
              "und klicke nicht. Nichts geklickt; gleich noch einmal versuchen.",
    "diktat": "Gerade wurde eine Taste losgelassen, mit der diktiert wird (vor %.1f s); ich warte, bis der Text da ist, "
              "und hole FL so lange nicht nach vorne. Nichts geklickt; gleich noch einmal versuchen.",
}


def _fremde_taste() -> float:
    """Sekunden seit der letzten fremden Taste: der Hardware, oder der Sitzung (Text, den ein Programm wie Wispr Flow
    einfügt), wenn das Ereignis dort jünger ist als Claudes eigene letzte Taste (keys.EIGENE_TASTE). Gemeinsam für die
    Ruhe-Prüfung (_unruhen) und für „getippt, während FL vorne war“ (_Vorne)."""
    tasten, sitzung = _tasten_ruhe(), _tasten_ruhe_sitzung()
    from fl_mcp.routes import keys
    if sitzung < time.monotonic() - keys.EIGENE_TASTE - EIGEN_SPIEL:     # jünger als Claudes eigene letzte Taste: fremd
        tasten = min(tasten, sitzung)
    return min(tasten, _lauscher_alter("taste"))                         # der Lauscher kennt nur fremde Tasten


def _unruhen(t0: float | None):
    """Jeder zutreffende Grund (Art, Sekunden) in fester Reihenfolge; gelesen wird nur bis zum abgefragten."""
    if _maustaste_unten():
        yield "maustaste", 0.0
    if _modifikator_unten():
        yield "modifikator", 0.0
    seit = None if t0 is None else time.monotonic() - t0

    def frisch(s: float, schwelle: float) -> bool:
        return s < (schwelle if seit is None else min(schwelle, seit))
    maus = min(_maus_ruhe(), _lauscher_alter("maus"))
    if maus < time.monotonic() - EIGENE_MAUS - EIGEN_SPIEL and frisch(maus, MAUS_RUHE):     # jünger als das eigene: fremd
        yield "maus", maus
    tasten = _fremde_taste()
    if frisch(tasten, TASTEN_RUHE):
        yield "tasten", tasten
    los = min(_modifikator_ruhe(), _lauscher_alter("modifikator"))
    if frisch(los, DIKTAT_NACHLAUF):
        yield "diktat", los


def unruhe(t0: float | None = None) -> tuple[str, float] | None:
    """Der gemeinsame Kern des Schutzes vor Klick und Taste (Phase 4/5, Task 14): der erste zutreffende Grund, warum
    gerade nichts an FL gehen darf, oder None. In dieser Reihenfolge:
    1. ("maustaste", 0.0): eine Maustaste ist gedrückt;
    2. ("modifikator", 0.0): Cmd, Ctrl, Option, Shift oder Fn (die Diktat-Taste) wird gehalten;
    3. ("maus", s): die Maus wurde vor weniger als MAUS_RUHE bewegt;
    4. ("tasten", s): eine Taste wurde vor weniger als TASTEN_RUHE gedrückt, gezählt über die Hardware und über die
       Sitzung (Text, den ein Programm wie Wispr Flow einfügt); ein Sitzungs-Ereignis, das nicht jünger ist als
       Claudes eigene letzte Taste (keys.EIGENE_TASTE), zählt nicht;
    5. ("diktat", s): eine Modifikator- oder Fn-Taste wurde vor weniger als DIKTAT_NACHLAUF losgelassen; der
       diktierte Text kann noch kommen.
    Mit t0 gelten die Schwellen nur seit t0 (was davor lag, z. B. die eigene Zeigerbewegung, zählt nicht)."""
    return next(_unruhen(t0), None)


def unruhe_tasten() -> tuple[str, float] | None:
    """Wie unruhe, aber nur die Gründe, die für eine Taste zählen (TASTEN_GRUENDE): Ein Maus-Grund steht in unruhe
    weiter vorne und darf kein Tippen verdecken."""
    return next((g for g in _unruhen(None) if g[0] in TASTEN_GRUENDE), None)


def _benutzer_ruhig(t0: float | None = None) -> None:
    """Keine Maus- und keine Modifikatortaste gedrückt; Maus seit MAUS_RUHE s, Tastatur (auch Modifikatoren und
    eingefügter Text) seit TASTEN_RUHE s ruhig, keine Diktat-Taste gerade losgelassen (unruhe; t0: nur seit t0)."""
    grund = unruhe(t0)
    if grund is not None:
        text = UNRUHE_TEXT[grund[0]]
        raise KlickAbgebrochen(text % grund[1] if "%" in text else text)


def _gleich_geblieben(f: Fenster) -> Fenster:
    """Das Fenster gibt es noch, es gehört FL, liegt sichtbar auf diesem Space und hat denselben Titel, dieselbe AX-Art
    (modal) und denselben Rahmen."""
    try:
        jetzt = hole(f.id)
    except FensterFehler as e:
        raise KlickAbgebrochen("%s Nichts geklickt." % e) from None
    if not jetzt.auf_bildschirm:
        raise KlickAbgebrochen("Fenster %s ist nicht mehr auf dem Bildschirm; nichts geklickt." % f.name())
    if jetzt.rahmen != f.rahmen:
        raise KlickAbgebrochen("Fenster %s hat sich bewegt oder seine Größe geändert; nichts geklickt." % f.name())
    if jetzt.titel != f.titel or jetzt.modal != f.modal:
        raise KlickAbgebrochen("Fenster %s hat Titel oder Art geändert (jetzt %s, modal %s); nichts geklickt."
                               % (f.name(), jetzt.name(), jetzt.modal))
    return jetzt


# Live 28.11.2026 (Phase 8, Lauf 1, Befund 1): Steuert Claude den Mac im Vollbild (Computer-Use der Claude-App), liegt ein
# Fenster der App „Claude“ auf Ebene 1000 über dem ganzen Schirm; FLs Klicks lehnen dann zu Recht ab. Die Antwort sagt,
# was hilft (Claude selbst gibt die Vollbild-Steuerung ab); geklickt wird trotzdem nicht.
CLAUDE_VOLLBILD = ("Claude", 1000)
VOLLBILD_HINWEIS = (" Das ist wohl Claudes Bildschirm-Steuerung im Vollbild (Computer-Use): erst die Vollbild-Steuerung "
                    "abgeben (release_full_control), dann FL-Werkzeug erneut.")


def _nicht_verdeckt(f: Fenster, px: float, py: float, ignoriert: list) -> None:
    """Kein anderes Fenster (auch kein anderes FL-Fenster, auch kein unsichtbares) liegt an (px, py) über f. Nur bekannte
    System-Fenster (SYSTEM_FENSTER: Besitzer und Ebene) zählen nicht, kommen aber in ignoriert."""
    for w in _cg_darueber(f.id):
        x, y, b, h = w["rahmen"]
        if w["id"] == f.id or not (x <= px < x + b and y <= py < y + h):
            continue
        if (w["app"], w["ebene"]) in SYSTEM_FENSTER:
            eintrag = {"app": {"daten": w["app"][:TITEL_MAX]}, "ebene": w["ebene"], "alpha": w["alpha"]}
            if eintrag not in ignoriert:
                ignoriert.append(eintrag)
            continue
        vollbild = w["app"] == CLAUDE_VOLLBILD[0] and w["ebene"] >= CLAUDE_VOLLBILD[1]
        e = KlickAbgebrochen("An der Stelle liegt ein anderes Fenster über FLs Fenster %s (App „%s“, nur Daten); "
                             "nichts geklickt.%s" % (f.name(), w["app"][:TITEL_MAX], VOLLBILD_HINWEIS if vollbild else ""))
        e.app = w["app"]        # für die Klick-Route: welche App verdeckt (z. B. Wispr Flow)
        raise e


def _trifft_fl(f: Fenster, px: float, py: float) -> None:
    """Treffer-Prüfung (Review Block F, W1/W2): AX sagt, dass an (px, py) ein Element von FL liegt, also FL den Klick
    bekäme. Sieht, was die Fensterliste nicht zeigt (eingeblendetes Dock, Overlays, Mitteilungen). Unlesbar: kein Klick."""
    pid = _treffer_pid(px, py)
    if pid is None:
        raise KlickAbgebrochen("Wer an der Stelle den Klick bekäme, kann ich nicht lesen (Bedienungshilfen); nichts "
                               "geklickt.")
    if not menubar.ist_fl(pid):
        app = next((w["app"] for w in _cg_alle() if w["pid"] == pid), "?")
        raise KlickAbgebrochen("An der Stelle bekäme eine andere App den Klick (App „%s“, nur Daten), nicht FLs Fenster "
                               "%s; nichts geklickt." % (app[:TITEL_MAX], f.name()))


def _weg(fid: int) -> bool:
    """Ist Fenster fid innerhalb von NACHSEHEN s verschwunden (oder nicht mehr sichtbar)?"""
    ende = time.monotonic() + NACHSEHEN
    while True:
        w = next((w for w in _cg_alle() if w["id"] == fid), None)
        if w is None or not w["auf_bildschirm"]:
            return True
        if time.monotonic() >= ende:
            return False
        _warten(0.05)


def _zu(ids: list) -> list:
    """Welche dieser Fenster gehen innerhalb von NACHSEHEN s zu (oder vom Bildschirm)? Sobald eins zu ist, nach NACH_KLICK s
    noch einmal gelesen (ein Escape kann mehrere schließen, nicht ganz zugleich). []: keins."""
    def weg():
        da = {w["id"] for w in _cg_alle() if w["auf_bildschirm"]}
        return [i for i in ids if i not in da]
    ende = time.monotonic() + NACHSEHEN
    while not weg():
        if time.monotonic() >= ende:
            return []
        _warten(0.05)
    _warten(NACH_KLICK)
    return weg()


class _Vorne:
    """Holt FL nur für die Dauer des with-Blocks nach vorne (wenn nötig) und gibt danach der vorigen App den
    Vordergrund zurück, auch wenn das Holen scheitert. Ist die vorige App unbekannt, wird FL gar nicht geholt (Review
    Block F, W6: sonst bliebe FL vorne). geholt: ob FL geholt wurde; zurueck: ob die vorige App wieder vorne ist (None:
    nichts zurückzugeben); vorne_s: wie lange FL vorne war; getippt: kam in der Zeit ein Tastendruck (der ging an FL, W4)."""

    def __init__(self, noetig: bool):
        self.noetig, self.vorher, self.geholt, self.zurueck = noetig, None, False, None
        self.t0 = self.vorne_s = self.getippt = None

    def __enter__(self) -> "_Vorne":
        """Holen über with: mit der Ruhe-Prüfung des Klicks direkt vor dem Holen, nach dem Lesen der vorigen App (das
        Lesen kann dauern). So gilt sie an jeder Stelle, die FL über with holt (Fenster-Route, Kartier-Werkzeug,
        Abnahme-Geschirr); der Satz-Vordergrund ruft holen selbst, mit der Prüfung der Tasten-Route."""
        return self.holen(davor=_benutzer_ruhig)

    def holen(self, davor=None) -> "_Vorne":
        """Holt FL nach vorne, wenn es das nicht ist. Auch mehrmals je Objekt (Satz-Vordergrund, keys.satz_beginn: vor
        jeder Taste und jedem Klick des Satzes): Ist FL inzwischen wieder hinten, wird es noch einmal geholt, und
        zurück bekommt den Vordergrund am Ende die App, die zuletzt vorne war; gemessen wird ab dem ersten Holen.
        davor: läuft direkt vor dem Holen, nach dem Lesen der vorigen App (die Ruhe-Prüfung der Tasten-Route: das Lesen
        kann dauern, S-N2); wirft es, wird FL nicht geholt. Ein Abbruch trägt in grund den Text ohne „Nichts geklickt.“
        (für Aufrufer, die nicht klicken). Ist die vorige App unbekannt oder schon FL selbst (LaunchServices nennt FL,
        während FL noch „nicht vorne“ sagt), wird FL nicht geholt."""
        if not self.noetig or _fl_vorne():
            return self
        from fl_mcp.routes import keys
        vorher = _vorne_pid()
        if vorher is None or vorher == menubar.fl_pid():
            raise self._abbruch("Welche App gerade vorne ist, kann ich nicht lesen; ohne sie bekäme sie den Vordergrund "
                                "nicht zurück, darum hole ich FL nicht nach vorne.")
        if davor is not None:
            davor()
        self.vorher, self.geholt = vorher, True
        if self.t0 is None:
            self.t0 = time.monotonic()
        try:
            keys.bring_fl_front()
            _warten(keys.NACHPRUEFEN)
        except BaseException as e:
            self._zurueck()
            if isinstance(e, keys.NotFrontmost):
                raise self._abbruch(str(e)) from None
            raise
        return self

    @staticmethod
    def _abbruch(grund: str) -> KlickAbgebrochen:
        e = KlickAbgebrochen("%s Nichts geklickt." % grund)
        e.grund = grund
        return e

    def _zurueck(self) -> None:
        if self.geholt and self.vorher is not None:
            self.zurueck = _aktivieren(self.vorher)
            # die Aktivierung ist asynchron, FL bleibt kurz vorne: gemessen wird, bis die vorige App wirklich vorne ist
            # (höchstens ZURUECK_WARTEN; Re-Review Block F, K7)
            ende = time.monotonic() + ZURUECK_WARTEN
            while self.zurueck and _vorne_pid() != self.vorher and time.monotonic() < ende:
                _warten(0.02)
            self.vorne_s = round(time.monotonic() - self.t0, 3)
            self.getippt = _fremde_taste() <= self.vorne_s      # auch Text über die Sitzungs-Quelle (S-W3)

    def bleibt(self) -> None:
        """FL bleibt vorne (ein Dialog oder Popup ist das Ergebnis des Satzes): nichts zurückgeben, nur messen, wie
        lange FL bis hier vorne war und ob in der Zeit getippt wurde."""
        if self.geholt:
            self.vorne_s = round(time.monotonic() - self.t0, 3)
            self.getippt = _fremde_taste() <= self.vorne_s

    def __exit__(self, *_) -> bool:
        self._zurueck()
        return False

    def fakten(self) -> dict:
        return {"fl_geholt": self.geholt, "vorige_app_zurueck": self.zurueck if self.geholt else None,
                "fl_vorne_s": self.vorne_s, "getippt_waehrend_fl_vorne": self.getippt}


GETIPPT = ("Während FL kurz vorne war, wurde getippt; das kann in FL gelandet sein (z. B. in einem Dialogfeld). "
           "Den Nutzer bitten, in FL nachzusehen.")
# Audit Fund 04: endet ein Satz mit Menü oder Dialog, bleibt FL vorne und Getipptes oder Diktiertes landet darin.
FL_BLEIBT = ("FL ist vorne geblieben (das offene Menü oder der Dialog ist das Ergebnis); was jetzt getippt oder diktiert "
             "wird, landet in FL. Dem Nutzer sagen, dass er erst in die App klickt, in der er schreiben will.")


# --- klicken ---

def _nah(a: tuple, b: tuple) -> bool:
    return abs(a[0] - b[0]) <= MAUS_TOLERANZ and abs(a[1] - b[1]) <= MAUS_TOLERANZ


def _zeiger_klick(f: Fenster, px: float, py: float, bild_pruefen, ignoriert: list) -> None:
    """FL ist schon vorne (falls nötig). Erst Benutzer-Ruhe, Titel, Art, Rahmen und der Pixelvergleich (bild_pruefen:
    frisches Bild -> Grund oder None) auf dem jetzt vorderen Fenster; dann Zeiger an den Punkt (danach kein
    Pixelvergleich mehr: FL zeichnet einen Knopf unter dem Zeiger womöglich anders), Prüfungen direkt davor (FLs Fenster
    zuoberst an der Stelle), Klick über den HID-Weg, Zeiger zurück. Ist der Dialog nicht Key-Fenster (z. B. lag die
    Claude-App über ihm), wird er zuerst gehoben (_heben); liegt danach noch ein fremdes Fenster über dem Punkt, kein
    Klick (_nicht_verdeckt)."""
    _benutzer_ruhig()
    _heben(f)
    f = _gleich_geblieben(f)
    ende = time.monotonic() + EINSCHWINGEN
    while True:
        grund = bild_pruefen(f, _bild_von(f))
        if not grund:
            break
        if time.monotonic() >= ende:
            raise KlickAbgebrochen("%s; nichts geklickt." % grund)
        _warten(0.1)
    _nicht_verdeckt(f, px, py, ignoriert)
    alt = _maus_ort()
    _maus_setzen(px, py)
    t0 = time.monotonic()      # nach dem Setzen: zählt macOS das Setzen als Maus-Ereignis, liegt es davor
    try:
        _warten(ZEIGER_WARTEN)
        # erst das Langsame (ps, AX an FL und systemweit), dann direkt vor dem Klick nur noch Schnelles (Review W3)
        _gleich_geblieben(f)
        _trifft_fl(f, px, py)
        if not _nah(_maus_ort(), (px, py)):
            raise KlickAbgebrochen("Die Maus wurde während des Klicks bewegt; nichts geklickt. Gleich noch einmal "
                                   "versuchen.")
        _benutzer_ruhig(t0)
        _nicht_verdeckt(f, px, py, ignoriert)
        _klick(px, py)
        _warten(NACH_KLICK)
    finally:
        # Steht der Zeiger noch am Klickpunkt, hat niemand die Maus genommen: zurück. Sonst bleibt er, wo der Mensch
        # ihn hingestellt hat (ein Zurückspringen ginge in seine Bewegung).
        if _nah(_maus_ort(), (px, py)):
            _maus_setzen(*alt)


def _klicken(f: Fenster, x: float, y: float, bild_pruefen, schliesst: bool = False) -> dict:
    """Der bewachte Klick an (x, y) Punkten in f; danach: ist das Fenster weg, welche FL-Fenster sind neu? Das Ansehen
    von f ist danach verbraucht, auch wenn der Klick abbrach."""
    try:
        px, py = _klickbar(f, x, y)
        _benutzer_ruhig()                         # vor dem Holen nach vorne
        vorher = {w.id for w in liste()}
        ignoriert: list = []
        vorne = _Vorne(VORNE_NOETIG)
        try:
            with vorne:
                _zeiger_klick(f, px, py, bild_pruefen, ignoriert)
                # Soll der Klick schließen: erst nachsehen, ob der Dialog zu ist, dann die vorige App zurück (kommt sie,
                # solange er offen ist, verliert er den Fokus). Ein Klick in ein Feld wartet nicht: FL bliebe sonst bis
                # NACHSEHEN vorne, und Getipptes landete im Dialog (Kurzreview Fokus-Fix, K2).
                weg = _weg(f.id) if schliesst else None
            if weg is None:
                weg = _weg(f.id)
        except FensterFehler as e:          # jeder Abbruch nach dem Holen, Art bleibt (Re-Review Block F, K8)
            if vorne.getippt:
                e.args = ("%s %s" % (e, GETIPPT),)
            raise
    finally:
        GESEHEN.pop(f.id, None)
    return {"punkt": [x, y], "bildschirm": [px, py], "fenster_weg": weg,
            "neue_fenster": [w.daten() for w in liste() if w.id not in vorher], "ignoriert_darueber": ignoriert,
            **vorne.fakten()}


# Titel von FLs Bestätigungsfragen (gemessen: „Bestätigen|“, L10). „Warning“: die deutsche „Warnung“ steht mit ihrem
# löschenden Knopf in der Tabelle, die englische erst, wenn sie gemessen ist.
RUECKFRAGE_TITEL = ("Bestätigen", "Confirm", "Warning")


class Bestaetigung(FensterFehler):
    """Ein Knopf, der löscht, verwirft oder überschreibt: nur nach dem ausdrücklichen Ja des Nutzers (bestaetigt)."""

    def __init__(self, f: Fenster, knopf: str):
        super().__init__("Der Knopf „%s“ in %s löscht, verwirft oder überschreibt etwas. Frag den Nutzer; nur nach "
                         "seinem ausdrücklichen Ja erneut mit bestaetigt=true." % (knopf[:TITEL_MAX], f.name()))


class RueckfrageBestaetigung(Bestaetigung):
    """Eine Rückfrage von FL („Bestätigen“), die die Tabelle nicht kennt: Welcher Knopf bestätigt, ist nicht geprüft."""

    def __init__(self, f: Fenster):
        FensterFehler.__init__(self, _rueckfrage_unbekannt(f))


class FremdeSpracheBestaetigung(Bestaetigung):
    """FL läuft weder auf Deutsch noch auf Englisch: welcher Knopf eines unbekannten Dialogs etwas löscht, ist nicht bekannt."""

    def __init__(self, f: Fenster):
        from fl_mcp import sprache
        FensterFehler.__init__(self, "%s Welche Knöpfe in %s etwas löschen, verwerfen oder überschreiben, weiß ich dann nicht. "
                               "Frag den Nutzer; nur nach seinem ausdrücklichen Ja erneut mit bestaetigt=true."
                               % (sprache.GRUND, f.name()))


def _gesehen_passt(f: Fenster, bild: Bild, aktiv: bool | None = None) -> bool:
    """Titel, Größe und das ganze Bild (Pixelvergleich, FENSTER_BUDGET) wie beim letzten Ansehen, im selben Zustand (FL
    vorne oder hinten; aktiv None: jetzt gelesen). Ein Bild aus dem anderen Zustand passt nie (FL zeichnet aktiv
    anders)."""
    g = GESEHEN.get(f.id)
    return (g is not None and g.titel == f.titel and _passt(g.groesse, f.groesse)
            and g.aktiv == (_aktiv_gezeichnet(f) if aktiv is None else aktiv)
            and pixel_gleich(g.bild, ausschnitt(bild, (0, 0) + f.groesse, _skala(f, bild)), FENSTER_BUDGET))


def klicken(fid: int, x: float, y: float, *, bestaetigt: bool = False) -> dict:
    """Klick an (x, y) in Pixeln des PNG aus ansehen (Punkte = Pixel x massstab). Nur auf ein angesehenes Fenster,
    dessen Titel, Größe und ganzes Bild (Pixelvergleich) sich seitdem nicht geändert haben, auch direkt vor dem Klick.
    Ein Punkt in oder nahe (RAND) einem Knopf, den die Tabelle für Titel und Größe als destruktiv führt, nur mit
    bestaetigt. Ein Punkt auf einem schließenden Knopf der Tabelle: FL bleibt vorne, bis der Dialog weg ist (K3). Nur in einen
    modalen Dialog (AX): nicht_modal der Tabelle (Einstellungsseiten) gilt nur für schliessen und klicken_knopf (Phase 8, B-3)."""
    f = hole(fid)
    bild = _bild_von(f)
    _angreifbar(f, None)
    g = GESEHEN.get(fid)
    if g is None:
        raise FensterFehler("Erst ansehen: an x/y klicke ich nur in einem Fenster, dessen Bild du gerade gesehen hast.")
    if not _gesehen_passt(f, bild):
        GESEHEN.pop(fid, None)
        raise FensterFehler("Fenster %s hat sich seit dem Ansehen geändert (Titel, Größe oder Inhalt); bitte neu "
                            "ansehen." % f.name())
    x, y = x * g.massstab, y * g.massstab
    d = bekannt(f.titel, f.groesse)               # nur Titel und Größe: fail closed, auch wenn das Bild nicht passt
    treffer = knopf_an(d, x, y, RAND) if d is not None else None
    if treffer is not None and treffer[1]["destruktiv"] and not bestaetigt:
        raise Bestaetigung(f, treffer[0])
    # Audit Fund 07: FLs Rückfrage „Bestätigen“ (Speichern, Löschen, Verwerfen) auch dann nur mit Ja, wenn die Tabelle sie
    # (noch) nicht kennt: jeder Knopf darin kann bestätigen.
    # Ohne Titel (englisches FL) sagt nichts, ob es so eine Rückfrage ist: dann gilt er als eine.
    if d is None and (not f.titel or f.titel.startswith(RUECKFRAGE_TITEL)) and not bestaetigt:
        raise RueckfrageBestaetigung(f)
    # Die Tabelle kennt FLs Dialoge unter deutschen und englischen Titeln: in anderer Sprache ist jeder unbekannte Dialog wie eine Rückfrage
    if d is None and not bestaetigt:
        from fl_mcp import sprache
        if sprache.fremd():
            raise FremdeSpracheBestaetigung(f)

    def pruefen(jetzt, neu):
        # Nach dem Holen nach vorne zeichnet FL den Dialog aktiv (heller, kurz ein Rand): ein Vergleich mit dem Bild
        # von hinten ginge immer schief. Dann zählen hier Fenster-id, Titel, modal und Rahmen (_gleich_geblieben, eben
        # geprüft); der Pixelvergleich lief direkt vor dem Holen im selben Zustand wie das Ansehen.
        if _aktiv_gezeichnet(jetzt) != g.aktiv:
            return None
        return None if _gesehen_passt(jetzt, neu) else "Fenster %s hat sich seit dem Ansehen geändert" % f.name()
    # Trifft der Klick einen Knopf der Tabelle, der schließt (Abbrechen, X, ...): die vorige App erst zurück, wenn der
    # Dialog im Window Server weg ist (Frist NACHSEHEN), wie in klicken_knopf (Ruling 16.11., K3; Ursache V3). Ein Klick in
    # ein Feld oder daneben wartet nicht (Kurzreview Fokus-Fix, K2).
    schliesst = treffer is not None and treffer[1].get("schliesst", True) is not False
    ergebnis = _klicken(f, x, y, pruefen, schliesst=schliesst)
    if d is None:          # Dialog, den die Tabelle nicht kennt: der Klick an x/y ist eine Lücke (Task 19, E12)
        luecken.melden("fl_fenster_xy", "%s %gx%g" % (titel_daten(f.titel), *f.groesse))
    return ergebnis


def _knopf_pruefen(knopf: str):
    def pruefen(jetzt, neu):
        return (None if geprueft(jetzt, neu, [knopf]) is not None
                else "Dialog %s passt nicht mehr zur Tabelle (Meldung oder Knopf „%s“)" % (jetzt.name(), knopf))
    return pruefen


def klicken_knopf(fid: int, knopf: str, bestaetigt: bool = False) -> dict:
    """Klickt den bekannten Knopf knopf (Bedeutung, z. B. "abbrechen") eines geprüft bekannten Dialogs (Meldung und
    dieser Knopf passen Pixel für Pixel). Ein destruktiver Knopf nur mit bestaetigt. Soll: der Dialog schließt
    (schliesst, Standard)."""
    f = hole(fid)
    d = geprueft(f, _bild_von(f), [knopf])
    if d is None:
        raise FensterFehler("Dialog %s (%g x %g) ist kein geprüft bekannter Dialog mit Knopf „%s“ (Tabelle und Bild "
                            "passen nicht); erst ansehen und dann mit x und y klicken."
                            % (f.name(), f.groesse[0], f.groesse[1], knopf[:TITEL_MAX]))
    _angreifbar(f, d)
    k = d["knoepfe"][knopf]
    if k["destruktiv"] and not bestaetigt:
        raise Bestaetigung(f, knopf)
    ergebnis = _klicken(f, *knopf_mitte(k), _knopf_pruefen(knopf), schliesst=k.get("schliesst", True))
    ergebnis.update(knopf=knopf, soll_schliessen=k.get("schliesst", True))
    return ergebnis


# --- tippen (Fixliste A, Live-Test 18.12.2026: den Gruppennamen musste der Nutzer selbst eintippen) ---

EINGABE_MAX = 64          # so viele Zeichen tippt tippen höchstens (FLs Namensfelder)
ZEICHEN_PAUSE = 0.02      # s zwischen zwei Zeichen


def _kombo_fuer(z: str) -> str:
    """Das Kürzel (kombo-Format), das das Zeichen z tippt: Leerzeichen space, „+“ plus, Großbuchstaben mit shift; jedes
    andere Zeichen wie es ist (das Tastaturlayout sagt, ob es dafür Shift oder Option braucht)."""
    if z == " ":
        return "space"
    if z == "+":
        return "plus"
    return "shift+" + z.lower() if z != z.lower() else z


def tippen(fid: int, text: str) -> dict:
    """Tippt text in das Eingabefeld eines geprüft bekannten FL-Dialogs, den die Tabelle als Eingabe-Dialog führt (eingabe
    true; Meldung Pixel für Pixel), und übernimmt ihn mit Return. Nur druckbare Zeichen ohne Zeilenumbruch, höchstens
    EINGABE_MAX. Wie _escape_gehoben: Benutzer ruhig, FL holen, den Dialog heben; nur wenn er danach der geprüfte Dialog im
    Fokus ist und FL wirklich vorne ist, gehen die Tasten an FLs pid (keys._posten, nie systemweit). Eine Rückfrage
    („Bestätigen“) ist nie ein Eingabe-Dialog: Dort kann ein Buchstabe einen Knopf auslösen. Die vorige App kommt erst
    zurück, wenn der Dialog zu ist."""
    from fl_mcp.routes import keys
    if not isinstance(text, str) or not text or len(text) > EINGABE_MAX or not text.isprintable():
        raise FensterFehler("tippen braucht einen Text aus 1 bis %d druckbaren Zeichen, ohne Zeilenumbruch." % EINGABE_MAX)
    f = hole(fid)
    d = geprueft(f, _bild_von(f))
    if d is None or d.get("eingabe") is not True or not f.titel or f.titel.startswith(RUECKFRAGE_TITEL):
        raise FensterFehler("Dialog %s ist kein geprüft bekannter Eingabe-Dialog; tippen geht nur in FLs Namensfelder, die "
                            "die Tabelle kennt. Bitte den Nutzer, den Text selbst einzugeben." % f.name())
    _angreifbar(f, d)
    try:
        tasten = [keys.parse_combo(_kombo_fuer(z)) for z in text] + [keys.parse_combo("enter")]
    except AussenFehler as e:
        raise FensterFehler("Den Text kann ich so nicht tippen: %s Nichts getippt." % e) from None
    gesendet, zu, beleg = 0, False, None
    _benutzer_ruhig()
    with _Vorne(True) as vorne:
        _heben(f)
        ende = time.monotonic() + EINSCHWINGEN      # FL zeichnet nach dem Holen noch um (wie vor dem Klick)
        while (bereit := _noch_der_dialog(f)) is None and time.monotonic() < ende:
            _warten(0.1)
        if bereit is not None:
            _benutzer_ruhig()
            beleg = _vordergrund_beleg()
            if beleg is not None and beleg["fl_vorne"]:
                pid = menubar.fl_pid()
                for code, flags in tasten:
                    keys._posten(pid, code, flags)
                    gesendet += 1
                    _warten(ZEICHEN_PAUSE)
                zu = _weg(f.id)             # warten, bis er zu ist, damit die vorige App erst danach zurückkommt
    if not gesendet:
        raise KlickAbgebrochen("Dialog %s war nach dem Holen nicht der geprüfte Dialog im Fokus, oder FL war nicht vorne. "
                               "Nichts getippt." % f.name())
    return {"getippt": len(text), "uebernommen_mit": "enter", "fenster_weg": zu, **vorne.fakten(), "vordergrund": beleg}


# --- schließen ---

UNBEKANNT_ANSEHEN = ("Dialog %s ist kein geprüft bekannter Dialog; ich schließe ihn nicht von mir aus (Escape kann dort "
                     "eine Auswahl sein). Erst ansehen.")
UNBEKANNT_KLICKEN = ("Dialog %s ist kein geprüft bekannter Dialog; ich schließe ihn nicht von mir aus (Escape kann dort "
                     "eine Auswahl sein). Klick im Bild das X oder „Abbrechen“ mit klicken x/y; ist keins zu sehen, "
                     "den Nutzer fragen.")
# Live-Test 18.12.2026 (Fixliste G): Bei einer unbekannten Rückfrage schickte schliessen zu „Abbrechen“ mit klicken x/y,
# klicken sperrte genau das (Audit Fund 07). Jetzt sagen beide dasselbe.
RUECKFRAGE_UNBEKANNT = ("Dialog %s ist %s, die ich nicht geprüft kenne: Jeder Knopf darin kann etwas bestätigen, auch "
                        "einer, der wie „Abbrechen“ aussieht. Darum schließe ich ihn nicht von mir aus und klicke darin nur "
                        "nach dem ausdrücklichen Ja des Nutzers (klicken x/y mit bestaetigt=true). Sag ihm, was darin "
                        "steht, und frag ihn.")


def _rueckfrage_unbekannt(f: Fenster) -> str:
    return RUECKFRAGE_UNBEKANNT % (f.name(), "eine Rückfrage von FL" if f.titel else
                                   "ohne Titel und kann eine Rückfrage von FL sein")


def _ax_schliessen(f: Fenster) -> str | None:
    """AX-Aktion am Fenster (AXCancel, AXClose) oder der Schließen-Knopf (AXCloseButton, AXPress). Gibt zurück, was
    ausgelöst wurde; None, wenn AX dafür nichts anbietet."""
    ax, _ = _ax_fenster()
    a = _partner({"titel": f.titel, "rahmen": f.rahmen, "auf_bildschirm": f.auf_bildschirm}, ax)
    if a is None:
        return None
    aktionen = _ax_aktionen(a["el"])
    for name in ("AXCancel", "AXClose"):
        if name in aktionen:
            return name if menubar._ax_aktion(a["el"], name) == menubar.AX_OK else None
    knopf = menubar.attribut(a["el"], "AXCloseButton")
    if knopf is not None and "AXPress" in _ax_aktionen(knopf):
        return "AXCloseButton" if menubar._ax_aktion(knopf, "AXPress") == menubar.AX_OK else None
    return None


def _ax_vorne(f: Fenster) -> tuple[str | None, dict]:
    """_ax_schliessen nur mit FL vorne (Ruling 16.11., K2; dieselbe Regel wie beim Escape, Ursache V3): FL vorne, dann
    Benutzer ruhig und die AX-Aktion; FL hinten, dann FL kurz holen (_Vorne), die Aktion nur, wenn FL danach belegt vorne
    ist, und die vorige App erst zurück, wenn der Dialog zu ist. Heute unerreichbar (kein Eintrag der Tabelle ist
    ax_sicher), aber nie ein AX-Schließen mit FL im Hintergrund. (Weg oder None, Fakten zum Vordergrund)."""
    beleg = _vordergrund_beleg()
    if beleg is not None and beleg["fl_vorne"]:
        _benutzer_ruhig()
        return _ax_schliessen(f), {"fl_geholt": False, "vorige_app_zurueck": None, "vordergrund": beleg}
    weg, beleg = None, None
    with _Vorne(True) as vorne:
        beleg = _vordergrund_beleg()
        if beleg is not None and beleg["fl_vorne"]:
            weg = _ax_schliessen(f)
            if weg is not None:
                _weg(f.id)              # warten, bis er zu ist, damit die vorige App erst danach zurückkommt
    return weg, {**vorne.fakten(), "vordergrund": beleg}


def _abbrechen_knopf(d: dict) -> str | None:
    """Der Knopf, der ohne Auswahl schließt (abbrechen, x; bei reinen Hinweisen ok), nie ein destruktiver."""
    namen = ABBRECHEN + (("ok",) if d.get("art") == "hinweis" else ())
    return next((n for n in namen if n in d["knoepfe"] and not d["knoepfe"][n]["destruktiv"]), None)


def _noch_der_dialog(f: Fenster, fokus: bool = True, ohne_bild: bool = False) -> Fenster | None:
    """Direkt vor Escape: f ist noch derselbe, geprüft bekannte (ganzer Pixelvergleich), modale FL-Dialog im Fokus
    (fokus False: Fokus egal, zum Heben); sonst None (nichts senden). ohne_bild: statt des Pixelvergleichs theme_frei."""
    jetzt = hole(f.id)
    if not (jetzt.modal and (jetzt.fokus or not fokus) and jetzt.rahmen == f.rahmen and jetzt.titel == f.titel):
        return None
    if ohne_bild:
        return jetzt if theme_frei(jetzt) is not None else None
    return jetzt if geprueft(jetzt, _bild_von(jetzt)) is not None else None


def _vordergrund_beleg() -> dict | None:
    """Wer ist direkt vor der Escape-Taste vorne? {"fl_vorne": True}, oder {"fl_vorne": False, "vorne_pid": pid der anderen
    App}. None: nicht belegt (LaunchServices sagt nichts, oder es nennt FL, während FL sagt, es sei nicht vorne): keine Taste."""
    if _fl_vorne():
        return {"fl_vorne": True}
    vorne = _vorne_pid()
    if vorne is None or vorne == menubar.fl_pid():
        return None
    return {"fl_vorne": False, "vorne_pid": vorne}


def _escape(f: Fenster, ohne_bild: bool = False) -> tuple[str | None, dict] | None:
    """Schließen per Escape ohne Auswahl (nur escape_sicher), ohne Zeiger, nur solange f der geprüfte modale Dialog im
    Fokus ist (Pixelvergleich direkt davor) und der Vordergrund gelesen ist. Immer nur die Escape-Taste an FLs pid, nie
    über die Verbindung zu FL (bruecke_frei). Nur mit FL vorne: FL vorne, dann keine Maus- oder Tastenbenutzung, sonst
    nichts senden. FL hinten oder der Dialog ohne Fokus (live 2026-10-31: die Claude-App vorne, der Dialog inaktiv): FL
    holen, den Dialog heben, Fokus und Bild neu prüfen, die Taste nur mit FL vorne; die vorige App kommt erst zurück, wenn
    der Dialog zu ist (_escape_gehoben, wie die Tasten-Route mit Holen und Zurückgeben).
    Grund (Ruling 16.11., Behebung Baurunde 5; Protokoll 16.11. 11:23 Versuch V3): Ein modaler FL-Dialog, der mit Escape
    geschlossen wird, während FL nicht die aktive App ist, lässt FL beim nächsten AX-Lesen der Menüleiste abstürzen
    (belegt: Flamer, Arpeggiator; mit FL vorne in V1/V2 kein Absturz). Früher ging das Escape absichtlich ohne Holen
    hinaus (live 2026-10-30 nimmt FL es auch hinten an).
    (Weg oder None, Fakten zum Vordergrund) oder None: nichts gesendet und FL nicht geholt."""
    jetzt = _noch_der_dialog(f, fokus=False, ohne_bild=ohne_bild)
    if jetzt is None:
        return None
    if not jetzt.fokus:
        return _escape_gehoben(f, ohne_bild)
    beleg = _vordergrund_beleg()
    if beleg is None:
        return None
    if not beleg["fl_vorne"]:
        return _escape_gehoben(f, ohne_bild)    # nie ein Escape an einen modalen Dialog mit FL im Hintergrund (V3)
    _benutzer_ruhig()                # FL vorne: tippt oder klickt dort gerade jemand, nichts senden
    _taste(menubar.fl_pid(), ESCAPE)
    _warten(NACH_KLICK)
    return "escape", {"fl_geholt": False, "vorige_app_zurueck": None, "vordergrund": beleg}


def _escape_gehoben(f: Fenster, ohne_bild: bool = False) -> tuple[str | None, dict]:
    """Escape an einen Dialog ohne Fokus: Benutzer ruhig, FL holen (vorige App bekannt, W6), den Dialog heben; nur wenn er
    danach im Fokus ist, Meldung und Knöpfe im aktiven Bild passen und FL wirklich vorne ist, die Taste an FLs pid. Erst wenn
    er zu ist (oder NACHSEHEN um), kommt die vorige App zurück."""
    _benutzer_ruhig()
    weg, beleg = None, None             # kein Fokus oder Bild passt nicht: nichts gesendet, FL war aber vorne (K1)
    with _Vorne(True) as vorne:
        _heben(f)
        ende = time.monotonic() + EINSCHWINGEN      # FL zeichnet nach dem Holen noch um (wie vor dem Klick)
        while (bereit := _noch_der_dialog(f, ohne_bild=ohne_bild)) is None and time.monotonic() < ende:
            _warten(0.1)
        if bereit is not None:
            _benutzer_ruhig()
            beleg = _vordergrund_beleg()
            if beleg is not None and beleg["fl_vorne"]:
                _taste(menubar.fl_pid(), ESCAPE)
                weg = "escape"
                _weg(f.id)              # warten, bis er zu ist, damit die vorige App erst danach zurückkommt
    return weg, {**vorne.fakten(), "vordergrund": beleg}


def _fakten_dazu(ergebnis: dict, neu: dict) -> None:
    """Vordergrund-Fakten eines weiteren Wegs dazu: geholt und getippt, wenn es einmal so war; zurück und Dauer vom
    letzten Holen; wer vor der Escape-Taste vorne war."""
    if neu.get("vordergrund") is not None:
        ergebnis["vordergrund"] = neu["vordergrund"]
    if neu.get("fl_geholt"):
        ergebnis.update(fl_geholt=True, vorige_app_zurueck=neu.get("vorige_app_zurueck"),
                        fl_vorne_s=neu.get("fl_vorne_s"),
                        getippt_waehrend_fl_vorne=bool(ergebnis.get("getippt_waehrend_fl_vorne")
                                                       or neu.get("getippt_waehrend_fl_vorne")))


def _escape_ziel(fid: int) -> str:
    """Das Ziel eines Escapes, direkt davor frisch aus dem Window Server gelesen: "offen" (auf dem Bildschirm und voll
    sichtbar), "weg" (nicht mehr auf dem Bildschirm) oder "blendet_aus" (Alpha unter ALPHA_OFFEN, oder nur noch ein
    schmaler Rest auf der Menü-Ebene: _anzeige). Nur bei "offen" darf ein Escape hinaus.
    „Alpha nicht lesbar“ gibt es im Produkt nicht: _roh setzt ein fehlendes kCGWindowAlpha auf 1,0, ein Fenster ohne
    Alpha gilt also als offen und bekommt sein Escape (FL liefert Alpha immer). Der Zweig für ein Alpha, das keine Zahl
    ist („blendet_aus“), greift nur, wenn die Rohdaten es so liefern (Unit-Tests). Prüfung Baurunde 4, K-c."""
    w = next((w for w in _fl_sichtbar_roh() if w["id"] == fid and w["auf_bildschirm"]), None)
    if w is None:
        return "weg"
    alpha = w.get("alpha")
    return "offen" if type(alpha) in (int, float) and alpha >= ALPHA_OFFEN and not _anzeige(w) else "blendet_aus"


def _modal_lage() -> tuple[bool, bool]:
    """(ein modaler FL-Dialog gemeldet, einer davon im Fokus), fail closed (Phase 8, S-1): AX streng über _ax_arten (ein Fehler
    wirft; dialoge schluckt ihn), AXModal ohne Wert zählt als modal, ein nicht lesbarer Fokus als im Fokus, Hinweis-Blasen nicht.
    Zeigt AX FLs sichtbares Projektfenster nicht (blind wie in blind_pruefen, etwa FL lange hinten), gilt beides."""
    arten = [a for a in _ax_arten() if a["rolle"] != "AXHelpTag"]
    projekt = {w["titel"] for w in _fl_sichtbar() if PROJEKTFENSTER.fullmatch(w["titel"] or "")}
    if projekt and not projekt & {a["titel"] for a in arten}:
        return True, True
    modal = [a for a in arten if a["modal"] is not False]
    return bool(modal), any(a["fokus"] is not False for a in modal)


def _modal_gemeldet() -> bool:
    """Meldet AX einen modalen FL-Dialog (_modal_lage)? Nicht lesbar zählt als ja: dann geht ein Escape nur mit FL vorne."""
    try:
        return _modal_lage()[0]
    except Exception:
        return True


def _modal_im_fokus() -> bool:
    """Hat ein modaler FL-Dialog laut AX den Fokus (_modal_lage)? Ein Escape an FL träfe ihn. Nicht lesbar zählt als ja."""
    try:
        return _modal_lage()[1]
    except Exception:
        return True


def _popup_schliessen(f: Fenster) -> dict:
    """Ein Popup schließt nur Escape als Taste an FLs pid, ohne Auswahl (gemessen mit FL vorne: Picker, Werkzeug-Auswahl, Drehregler), mit gelesenem Vordergrund; nie etwas
    über die Verbindung zu FL. Öffnet ein Schritt zwei Popups (F3 in der Piano Roll, Prüfstand 08.11.), schließt ein Escape womöglich das andere: Darum nach jedem Escape
    nachsehen, welche Popups von vorher zu sind, und solange f offen ist und das Escape eins geschlossen hat, noch eins (höchstens eins je Popup von vorher). Die Antwort
    nennt die anderen, die zu sind (auch_zu), und die noch offen sind (noch_offen). Geht mit FL hinten nichts zu (LIVE OFFEN), wie bei einem Dialog ohne Fokus: FL kurz
    holen, die vorige App kommt danach zurück. Meldet AX einen modalen FL-Dialog (dialoge), geht mit FL hinten kein Escape
    hinaus, sondern nur nach dem Holen und nur, wenn kein modaler Dialog den Fokus hat (Ruling 16.11., K1; Ursache V3).
    Vor JEDEM Escape wird das Ziel neu gelesen (_escape_ziel, Block K): Ist es schon weg, geht kein Escape hinaus (Erfolg, weg „schon zu, kein Escape“). Blendet es aus,
    auch nicht: Dann wird bis AUSBLENDEN_FRIST s auf sein Verschwinden gewartet (weg „ausgeblendet, kein Escape“, oder „ausgeblendet nach dem Escape“, wenn in
    diesem Aufruf schon ein Escape hinausging, K-f); steht es danach noch, sagt versucht das ehrlich."""
    dialog = gesperrt_im_fokus()
    if dialog is not None:      # das Escape träfe womöglich den Dialog statt des Popups: kein Escape ins Ungewisse (B1)
        raise FensterFehler("In FL ist %s im Fokus (ein Fenster mit Titel, das ich nicht schließe); ein Escape an FL "
                            "träfe womöglich dieses Fenster statt des Popups. Ich sende kein Escape. Erst das Fenster in "
                            "FL schließen, dann das Popup." % dialog.name())
    versucht: list = []
    ergebnis = {"geschlossen": False, "weg": None, "versucht": versucht, "fl_geholt": False, "vorige_app_zurueck": None}
    vorher = {p.id: p for p in popups()}
    vorher[f.id] = f
    texte = {i: (popup_text(p, wie_zu=False), popup_text(p)) for i, p in vorher.items()}
    zu: list = []
    ziel = "offen"              # was das Ziel direkt vor dem letzten (auch ausgebliebenen) Escape war
    modal, nur_vorne = _modal_gemeldet(), False
    for _ in vorher:
        beleg = _vordergrund_beleg()
        if beleg is None:
            break
        ergebnis["vordergrund"] = beleg
        if not beleg["fl_vorne"] and modal:     # V3: mit einem modalen Dialog nie ein Escape an FL im Hintergrund (K1)
            nur_vorne = True
            break
        if beleg["fl_vorne"]:
            _benutzer_ruhig()
        if versucht and gesperrt_im_fokus() is not None:    # vor JEDEM Escape: hat inzwischen ein Dialog den Fokus, keins mehr
            break
        if _modal_im_fokus():   # auch einer, den nur AX meldet (nicht gesperrt, z. B. ein eigener des Nutzers): das Escape träfe ihn (Phase 8, A2-1)
            break
        ziel = _escape_ziel(f.id)
        if ziel != "offen":     # schon weg oder blendet aus: Ein Escape ginge jetzt an FLs Hauptfenster
            break
        _taste(menubar.fl_pid(), ESCAPE)
        versucht.append("escape")
        neu = _zu([i for i in vorher if i not in zu])
        zu += neu
        if not neu or f.id in zu:
            break
    if nur_vorne or (ziel == "offen" and versucht and not zu and not ergebnis["vordergrund"]["fl_vorne"]):
        _benutzer_ruhig()
        with _Vorne(True) as vorne:
            # auch hier direkt vor dem Escape: kein Dialog im Fokus (auch keiner, den nur AX meldet: das Escape träfe ihn)
            if gesperrt_im_fokus() is None and not _modal_im_fokus():
                ziel = _escape_ziel(f.id)
                beleg = _vordergrund_beleg()
                if ziel == "offen" and beleg is not None and beleg["fl_vorne"]:
                    _taste(menubar.fl_pid(), ESCAPE)
                    versucht.append("escape_vorne")
                    zu = _zu(list(vorher))
        _fakten_dazu(ergebnis, vorne.fakten())
    if f.id not in zu and ziel != "offen":                  # kein Escape an das Ziel: schon weg, oder es blendet aus
        war_weg = ziel == "weg"
        ende = time.monotonic() + AUSBLENDEN_FRIST
        while ziel != "weg" and time.monotonic() < ende:
            _warten(ANZEIGE_TAKT)
            ziel = _escape_ziel(f.id)
        if ziel != "weg":
            versucht.append("kein Escape: das Fenster blendet aus und steht noch")
        return {**ergebnis, "geschlossen": ziel == "weg",
                "weg": (None if ziel != "weg"
                        else ("ausgeblendet nach dem Escape" if versucht else "ausgeblendet, kein Escape") if not war_weg
                        else versucht[-1] if versucht else "schon zu, kein Escape"),
                "auch_zu": [texte[i][0] for i in zu if i != f.id],
                "noch_offen": [texte[i][1] for i in vorher if i not in zu and i != f.id]}
    return {**ergebnis, "geschlossen": f.id in zu, "weg": versucht[-1] if f.id in zu else None,
            "auch_zu": [texte[i][0] for i in zu if i != f.id],
            "noch_offen": [texte[i][1] for i in vorher if i not in zu and i != f.id]}


def _schliessen_theme_frei(f: Fenster) -> dict:
    """Ein theme_frei-Dialog, dessen Bild nicht passt (anderes Theme): nur Escape, genau einmal, nur an FLs pid und nur mit
    FL vorne (_escape mit ohne_bild); kein Klick, auch wenn er danach offen bleibt."""
    ergebnis = {"geschlossen": False, "weg": None, "versucht": [], "fl_geholt": False, "vorige_app_zurueck": None,
                "erkannt": "theme_frei (AX-Titel, Größe, modal)"}
    try:
        esc = _escape(f, ohne_bild=True)
        if esc is not None:
            _fakten_dazu(ergebnis, esc[1])
            if esc[0] is not None:
                ergebnis["versucht"].append(esc[0])
                if _weg(f.id):
                    return {**ergebnis, "geschlossen": True, "weg": esc[0]}
        return ergebnis
    finally:
        GESEHEN.pop(f.id, None)


def schliessen(fid: int) -> dict:
    """Schließt FL-Dialog fid, ohne etwas auszuwählen, nur wenn er geprüft bekannt ist: AX-Aktion (ax_sicher), sonst
    Escape (escape_sicher, _escape: nur mit FL vorne, FL hinten wird kurz geholt; Ruling 16.11. nach Versuch V3; ebenso
    die AX-Aktion über _ax_vorne), sonst Abbrechen/X aus der Tabelle (OK bei
    Hinweisen; Meldung und Knopf Pixel für Pixel, nach dem Holen noch einmal). Escape vor dem Klick, weil es keine Stelle
    braucht: live 2026-10-30 lag Wispr Flows unsichtbares Fenster über dem × von „Aufnahme“ (der Klick brach richtig ab).
    Nach jedem Weg wird nachgesehen, ob das Fenster weg ist. Einen unbekannten Dialog lehnt es ab (FensterFehler): Claude
    klickt dann das X oder „Abbrechen“, das es im Bild sieht. Ausnahme theme_frei (anderes Theme, Bild passt nicht):
    nur Escape, genau einmal (_schliessen_theme_frei). Ein Popup: _popup_schliessen."""
    f = hole(fid)
    if f.popup:
        if f.popup == PICKER and f.wie_projekt and f.id not in _POPUP_IDS and f.modal is not False:
            raise FensterFehler(PICKER_UNBELEGT % f.name())     # relativ erkannt, AX belegt es nicht: kein Escape
        return _popup_schliessen(f)
    bild = _bild_von(f)
    roh = bekannt(f.titel, f.groesse)
    knopf = _abbrechen_knopf(roh) if roh is not None else None
    d = geprueft(f, bild, [knopf] if knopf else None)
    _angreifbar(f, d)
    if d is None and theme_frei(f) is not None:
        return _schliessen_theme_frei(f)
    if d is None:     # abgelehnt, bevor etwas gesendet wird: das Ansehen bleibt für den Klick an x/y
        if not f.titel or f.titel.startswith(RUECKFRAGE_TITEL):
            raise FensterFehler(_rueckfrage_unbekannt(f))
        raise FensterFehler((UNBEKANNT_KLICKEN if _gesehen_passt(f, bild) else UNBEKANNT_ANSEHEN) % f.name())
    versucht: list = []
    ergebnis = {"geschlossen": False, "weg": None, "versucht": versucht, "fl_geholt": False, "vorige_app_zurueck": None}
    try:
        if d.get("ax_sicher") is True and geprueft(f, bild) is not None:
            weg, fakten = _ax_vorne(f)
            _fakten_dazu(ergebnis, fakten)
            if weg is not None:
                versucht.append("ax:" + weg)
                if _weg(f.id):
                    return {**ergebnis, "geschlossen": True, "weg": "ax:" + weg}
        if d.get("escape_sicher") is True:
            esc = _escape(f)
            if esc is not None:
                _fakten_dazu(ergebnis, esc[1])
                if esc[0] is not None:
                    versucht.append(esc[0])
                    if _weg(f.id):
                        return {**ergebnis, "geschlossen": True, "weg": esc[0]}
        if knopf is not None:     # ein Abbruch vor dem Klick (Maus bewegt, verdeckt) geht so an Claude: nichts geklickt
            versucht.append("klick:" + knopf)
            r = _klicken(f, *knopf_mitte(d["knoepfe"][knopf]), _knopf_pruefen(knopf), schliesst=True)
            _fakten_dazu(ergebnis, r)                                                    # Re-Review Block F, N1
            if r["fenster_weg"]:
                return {**ergebnis, "geschlossen": True, "weg": "klick:" + knopf}
        return ergebnis
    finally:
        GESEHEN.pop(fid, None)
