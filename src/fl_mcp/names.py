"""Namens-Treue: gesprochene Plugin-, Fenster- und Preset-Namen auf den exakten FL-Namen abbilden. Rät nie.

Die Plugin-Namen kommen aus FLs Menüleiste (menubar.read_tree), eine Liste je Art (Task 10b):
- "generator": der Abschnitt von „Hinzufügen (A)“ mit den Kategorie-Untermenüs (Controller, Drum, … Visual), samt
  der Plugins, die in diesem Abschnitt direkt stehen (z. B. „Dubler Midi Capture“);
- "effekt": derselbe Abschnitt in „Hinzufügen (A) › Effekt (E)“;
- "plugin" (ältere Einträge, Tests): beide zusammen.
Die Regel liest nur den Aufbau: Abschnitte zwischen Trennern ({"titel": ""}); der Plugin-Abschnitt ist der einzige,
der Kategorien enthält (Untermenüs, die nur Blätter haben). Befehle wie „Weitere Plugins...“, „Plugin Picker“,
„Kategorien/Einfach/Baum“ oder „Plugins verwalten (N)“ stehen live in anderen Abschnitten. Passt der Aufbau nicht
(kein oder mehr als ein solcher Abschnitt, ein tieferes Untermenü darin, kein „Effekt (E)“), ist das ein
MenueUnbekannt-Fehler; geraten wird nie.
Grenze: FL zeigt das Menü als „Kategorien“, „Einfach“ oder „Baum“. Live geprüft ist nur „Kategorien“ (FL 26.1.3,
tests/fixtures/fl_menubar.json); die Ansicht wird nie umgeschaltet. „Einfach“ (flache Liste ohne Kategorien) ergibt
MenueUnbekannt, „Baum“ vermutlich auch (Untermenüs in Untermenüs).
Leeres Effekt-Menü (Praxistest 14.12.2026, FL 26.2, neues Projekt): „Effekt (E)“ hatte nur „Weitere Plugins...“,
„Plugin-Datenbank“ und einen Trenner, auch die drei Ansichten fehlten; später im selben FL-Lauf war es voll. Dazwischen
wurde im Mixer das Effekt-Menü eines Slots geöffnet und ein Effekt eingefügt; was FL davon zum Füllen bringt, ist nicht
geprüft. Solange es leer ist, gehen die Generatoren weiter, Effekte sagen EFFEKT_LEER (plugin_pfade: EffektMenueLeer).
"""

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from fl_mcp import pfade, sprache

ALIASES_PFAD = Path(__file__).resolve().parents[2] / "data" / "aliases.json"
# Plugin-Namen für fl_suchen (Live-Abnahme Block 8): einlesen() schreibt sie hierher, die Suche liest nur die Datei.
PLUGIN_CACHE = Path.home() / "Library" / "Application Support" / "fl-studio-mcp" / "plugins.json"
FL_PROGRAMM = pfade.fl_app() / "Contents" / "MacOS"      # ist der Cache älter, ist er veraltet (FL findet pfade selbst)
CUTOFF = 0.82
SICHER = 0.9   # ab dieser Ähnlichkeit gilt ein einzelner unscharfer Treffer als exakt
MENUE_HINZUFUEGEN = "Hinzufügen (A)"
MENUE_EFFEKT = "Effekt (E)"
EFFEKT_BEFEHLE = {"Weitere Plugins...", "Plugin-Datenbank"}    # steht nur das in „Effekt (E)“, ist es noch leer
EFFEKT_LEER = ("FL hat sein Menü „%s › %s“ noch nicht gefüllt, darum sehe ich gerade keine Effekte und rate keinen Namen. "
               "Versuch es so: in FL im Mixer einmal von Hand einen Effekt einfügen und den Auftrag wiederholen."
               % (MENUE_HINZUFUEGEN, MENUE_EFFEKT))
AUS_FL = ("generator", "effekt", "plugin")     # Arten, deren Liste einlesen() aus FLs Menüleiste füllt

# Namenslisten des laufenden Servers je Art. einlesen() setzt sie aus der Menüleiste (der Ausführer ruft es, wenn
# eine Liste fehlt oder ein Name darin unbekannt ist); bis dahin leer. get_index() liest nur.
INDEX: dict[str, "NameIndex"] = {}
PFADE: dict[str, dict[str, list[str]]] = {}    # Art -> exakter Name -> Menüpfad zum Einfügen
BAUM: list | None = None                        # die zuletzt eingelesene Menüleiste


class MenueUnbekannt(ValueError):
    """Der Aufbau des Menüs „Hinzufügen (A)“ ist nicht der bekannte; die Meldung ist deutsch."""


class EffektMenueLeer(MenueUnbekannt):
    """FL hat „Hinzufügen (A) › Effekt (E)“ noch nicht gefüllt (EFFEKT_LEER)."""

    def __init__(self):
        super().__init__(EFFEKT_LEER)


@dataclass
class Resolution:
    exact: str | None
    kandidaten: list[str] = field(default_factory=list)


def lade_aliases(pfad: Path = ALIASES_PFAD) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


def normalisiere(s: str) -> str:
    """Klein, ohne Leerzeichen und Bindestriche, ohne führendes "fruity", doppelte Buchstaben (nicht Ziffern) zusammengefasst."""
    s = re.sub(r"[\s\-]+", "", s.casefold())
    s = s.removeprefix("fruity")
    return re.sub(r"([^\W\d_])\1+", r"\1", s)


def _ziffern(norm: str) -> list[str]:
    return re.findall(r"\d+", norm)


def _titel(k) -> str:
    return k if isinstance(k, str) else k.get("titel", "")


def _untermenue(k) -> bool:
    """Knoten: str (Blatt) oder {"titel", "kinder"?}; mit "kinder" ist er ein Untermenü (read_tree setzt es nur dann)."""
    return isinstance(k, dict) and k.get("kinder") is not None


def _trenner(k) -> bool:
    return not _untermenue(k) and not _titel(k).strip()


def _kategorie(k) -> bool:
    """Ein Untermenü, das nur Blätter (und Trenner) hat: eine Plugin-Kategorie wie „Synth classic“."""
    return _untermenue(k) and not any(_untermenue(c) for c in k["kinder"])


def _abschnitte(kinder: list) -> list[list]:
    """Die Einträge eines Menüs, an den Trennern geteilt."""
    teile, akt = [], []
    for k in kinder:
        if _trenner(k):
            if akt:
                teile.append(akt)
            akt = []
        else:
            akt.append(k)
    if akt:
        teile.append(akt)
    return teile


def _plugin_eintraege(menue: dict, pfad: list[str]) -> list[list[str]]:
    """Alle Menüpfade im Plugin-Abschnitt von menue (pfad: Titel bis einschließlich menue), in Menü-Reihenfolge,
    mehrfach geführte Plugins jedes Mal."""
    wo = " › ".join(pfad)
    treffer = [a for a in _abschnitte(menue["kinder"]) if any(_kategorie(k) for k in a)]
    if len(treffer) != 1:
        raise MenueUnbekannt("Menü „%s“: %d Abschnitte mit Plugin-Kategorien statt genau einem (Ansicht nicht "
                             "„Kategorien“?); ich rate keine Plugin-Namen." % (wo, len(treffer)))
    pfade: list[list[str]] = []
    for k in treffer[0]:
        if _kategorie(k):
            pfade += [pfad + [k["titel"], _titel(c)] for c in k["kinder"] if not _trenner(c)]
        elif _untermenue(k):
            raise MenueUnbekannt("Menü „%s“: „%s“ ist weder Kategorie noch Plugin (Untermenüs darin); ich rate "
                                 "keine Plugin-Namen." % (wo, k["titel"]))
        else:
            pfade.append(pfad + [_titel(k)])
    return pfade


def _plugins_in(menue: dict, pfad: list[str]) -> dict[str, list[str]]:
    """Name -> Menüpfad für den Plugin-Abschnitt von menue (pfad: Titel bis einschließlich menue)."""
    namen: dict[str, list[str]] = {}
    for p in _plugin_eintraege(menue, pfad):
        namen.setdefault(p[-1].strip(), p)
    return namen


def _finde(knoten_liste, titel: set[str]):
    for k in knoten_liste:
        if isinstance(k, dict):
            if k.get("titel") in titel:
                return k
            tiefer = _finde(k.get("kinder") or [], titel)
            if tiefer is not None:
                return tiefer
    return None


def _ist_effekt(k) -> bool:
    return _titel(k) in sprache.menue_titel(MENUE_HINZUFUEGEN, MENUE_EFFEKT)


def _hinzu_und_effekt(menubar) -> tuple[dict, dict]:
    wurzeln = menubar if isinstance(menubar, list) else [menubar]
    hinzu = _finde(wurzeln, sprache.menue_titel(MENUE_HINZUFUEGEN))
    if hinzu is None or not _untermenue(hinzu):
        raise MenueUnbekannt("Menü „%s“ nicht in der Menüleiste gefunden; ich rate keine Plugin-Namen."
                             % MENUE_HINZUFUEGEN)
    effekt = next((k for k in hinzu["kinder"] if _untermenue(k) and _ist_effekt(k)), None)
    if effekt is None:
        raise MenueUnbekannt("Untermenü „%s › %s“ nicht gefunden; ich rate keine Plugin-Namen."
                             % (MENUE_HINZUFUEGEN, MENUE_EFFEKT))
    return hinzu, effekt


def _generatoren(hinzu: dict) -> dict[str, list[str]]:
    """Die Generatoren aus „Hinzufügen (A)“. „Effekt (E)“ zählt dabei nie mit: ungefüllt sähe es wie eine Kategorie aus."""
    ohne = {**hinzu, "kinder": [k for k in hinzu["kinder"] if not _ist_effekt(k)]}
    return _plugins_in(ohne, [hinzu["titel"]])


def _ungefuellt(effekt: dict) -> bool:
    befehle = {t for b in EFFEKT_BEFEHLE for t in sprache.menue_titel(MENUE_HINZUFUEGEN, MENUE_EFFEKT, b)}
    return all(_trenner(k) or (not _untermenue(k) and _titel(k) in befehle) for k in effekt["kinder"])


def plugin_pfade(menubar) -> dict[str, dict[str, list[str]]]:
    """{"generator": {Name: Menüpfad}, "effekt": {…}} aus der Menüleiste (Liste von Knoten oder ein Knoten, Format von
    menubar.read_tree). Bei mehrfach geführten Plugins (z. B. „Ogun“ in Drum und Synth special) gilt der erste Pfad.
    Unbekannter Aufbau: MenueUnbekannt (siehe Modulkopf); Effekt-Menü noch leer: EffektMenueLeer."""
    hinzu, effekt = _hinzu_und_effekt(menubar)
    if _ungefuellt(effekt):
        raise EffektMenueLeer()
    return {"generator": _generatoren(hinzu),
            "effekt": _plugins_in(effekt, [hinzu["titel"], effekt["titel"]])}


def plugin_blaetter(menubar) -> set[tuple[str, ...]]:
    """Jeder Menüpfad eines Plugins (beider Arten, auch mehrfach geführte) nach derselben Regel wie plugin_pfade;
    für den Katalog-Import (Task 8), der Plugins nicht einzeln aufnimmt. Unbekannter Aufbau: MenueUnbekannt."""
    hinzu, effekt = _hinzu_und_effekt(menubar)
    return {tuple(p) for p in _plugin_eintraege(hinzu, [hinzu["titel"]])
            + _plugin_eintraege(effekt, [hinzu["titel"], effekt["titel"]])}


def _namen(pfade: dict, art: str) -> list[str]:
    return list(pfade["generator"]) + list(pfade["effekt"]) if art == "plugin" else list(pfade[art])


class NameIndex:
    def __init__(self, namen: list[str], aliases: dict | None = None):
        self.namen = list(dict.fromkeys(namen))   # stabile Reihenfolge, ohne Doppelte
        self._klein = {n.casefold(): n for n in reversed(self.namen)}
        self._norm: dict[str, list[str]] = {}
        for n in self.namen:
            self._norm.setdefault(normalisiere(n), []).append(n)
        self._aliases = {k.casefold(): v for k, v in (lade_aliases() if aliases is None else aliases).items()}

    @classmethod
    def from_fl(cls, menubar, aliases: dict | None = None, art: str = "plugin") -> "NameIndex":
        """Baut den Index einer Art ("generator", "effekt" oder "plugin" = beide) aus der Menüleiste
        (Format von menubar.read_tree; Regel im Modulkopf)."""
        return cls(_namen(plugin_pfade(menubar), art), aliases)

    def _alias(self, query: str) -> Resolution | None:
        ziel = self._aliases.get(query.casefold())
        if ziel is None:
            return None
        if isinstance(ziel, str):
            return Resolution(ziel, [ziel]) if ziel in self.namen else None
        kand = [z for z in dict.fromkeys(ziel) if z in self.namen]
        return Resolution(None, kand) if kand else None   # ein Oberbegriff ist immer mehrdeutig

    def sicher(self, query: str) -> Resolution | None:
        """Für die Suche: nur exakt, über einen Alias oder gleich nach normalisiere (mehrere Namen: kandidaten), nie
        unscharf; sonst None."""
        q = query.strip()
        if q.casefold() in self._klein or self._alias(q) is not None or normalisiere(q) in self._norm:
            return self.resolve(q)
        return None

    def resolve(self, query: str) -> Resolution:
        q = query.strip()
        if q.casefold() in self._klein:
            n = self._klein[q.casefold()]
            return Resolution(n, [n])
        al = self._alias(q)
        if al is not None:
            return al
        norm = normalisiere(q)
        if norm in self._norm:
            return self._ergebnis(self._norm[norm], norm, 1.0)
        if not norm:
            return Resolution(None, [])
        nahe = difflib.get_close_matches(norm, list(self._norm), n=5, cutoff=CUTOFF)
        if not nahe:
            return Resolution(None, [])
        return self._ergebnis([n for f in nahe for n in self._norm[f]], norm,
                              difflib.SequenceMatcher(None, norm, nahe[0]).ratio())

    @staticmethod
    def _ergebnis(treffer: list[str], norm: str, ratio: float) -> Resolution:
        """Ein einzelner Treffer ist nur exakt, wenn die Versionsnummern gleich sind und die Ähnlichkeit reicht."""
        kand = list(dict.fromkeys(treffer))
        if len(kand) == 1 and ratio >= SICHER and _ziffern(normalisiere(kand[0])) == _ziffern(norm):
            return Resolution(kand[0], kand)
        return Resolution(None, kand)


def setze(menubar, aliases: dict | None = None) -> None:
    """Setzt die Namenslisten aller Arten aus AUS_FL, die Menüpfade und den Baum aus menubar. Erst wenn alles gebaut
    ist, wird umgestellt: ein unbekannter Aufbau lässt die bisherigen Listen stehen. Ist nur das Effekt-Menü noch leer,
    gibt es die Generatoren und für die anderen Arten keine Liste (ohne_effekte)."""
    global INDEX, PFADE, BAUM
    try:
        pfade, arten = plugin_pfade(menubar), AUS_FL
    except EffektMenueLeer:
        pfade, arten = {"generator": _generatoren(_hinzu_und_effekt(menubar)[0])}, ("generator",)
    aliases = lade_aliases() if aliases is None else aliases
    neu = {art: NameIndex(_namen(pfade, art), aliases) for art in arten}
    INDEX, PFADE, BAUM = neu, pfade, menubar


def ohne_effekte() -> bool:
    """Wurde die Menüleiste eingelesen, als FLs Effekt-Menü noch leer war?"""
    return bool(PFADE) and "effekt" not in PFADE


def einlesen() -> None:
    """Liest FLs Menüleiste neu (Bedienungshilfen, nur lesen), setzt daraus alle Listen und schreibt die Plugin-Namen
    in den Cache für fl_suchen (PLUGIN_CACHE); ohne Effekte bleibt der alte Cache stehen. Fehler der Menüleiste
    (Freigabe fehlt, FL läuft nicht, FL hängt) und MenueUnbekannt gehen an den Aufrufer."""
    from fl_mcp.routes import menubar
    setze(menubar.read_tree())
    if not ohne_effekte():
        _cache_schreiben()


def _cache_schreiben() -> None:
    """Die Plugin-Namen je Art (Menü-Reihenfolge) nach PLUGIN_CACHE; erst in eine Nachbardatei, dann umbenannt."""
    PLUGIN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    neu = PLUGIN_CACHE.with_suffix(".neu")
    neu.write_text(json.dumps({"quelle": "FLs Menüleiste „Hinzufügen (A)“ (names.einlesen, nur gelesen)",
                               **{art: list(PFADE[art]) for art in ("generator", "effekt")}},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    neu.replace(PLUGIN_CACHE)


def plugin_cache_veraltet() -> bool:
    """Fehlt der Cache, oder ist FLs Programm (FL_PROGRAMM) neuer als er (FL-Update)?"""
    if not PLUGIN_CACHE.is_file():
        return True
    try:
        fl = max((p.stat().st_mtime for p in FL_PROGRAMM.iterdir()), default=0)
    except OSError:
        fl = 0
    return PLUGIN_CACHE.stat().st_mtime < fl


def plugin_cache_auffrischen(erzwingen: bool = False) -> bool:
    """Liest FLs Menüleiste (einlesen) nur, wenn der Cache fehlt oder veraltet ist (oder erzwingen); True, wenn gelesen.
    Ausdrücklich aufrufen (nie aus der Suche):
        uv run python -c "from fl_mcp import names; names.plugin_cache_auffrischen()" """
    if not (erzwingen or plugin_cache_veraltet()):
        return False
    einlesen()
    return True


_CACHE: dict = {}       # Pfad -> (mtime, Inhalt)


def plugin_cache() -> dict | None:
    """{"generator": [Namen], "effekt": [Namen]} aus PLUGIN_CACHE, je Datei-Stand gemerkt; liest nie FL. Ohne Datei
    oder kaputt: None (dann kennt die Suche keine Plugin-Namen)."""
    try:
        mtime = PLUGIN_CACHE.stat().st_mtime
        alt = _CACHE.get(PLUGIN_CACHE)
        if alt is None or alt[0] != mtime:
            d = json.loads(PLUGIN_CACHE.read_text(encoding="utf-8"))
            if not all(isinstance(d.get(art), list) for art in ("generator", "effekt")):
                return None
            _CACHE[PLUGIN_CACHE] = alt = (mtime, {art: d[art] for art in ("generator", "effekt")})
        return alt[1]
    except (OSError, ValueError):
        return None


def get_index(art: str) -> "NameIndex | None":
    """Die Namensliste einer Art (NAMEN_TYPEN im Ausführer) oder None, solange sie nicht eingelesen ist. Liest nur."""
    return INDEX.get(art) if INDEX else None


def pfad_fuer(art: str, name: str) -> list[str] | None:
    """Der ganze Menüpfad zum Einfügen des exakten Namens ("generator"/"effekt"), oder None (nicht in der Liste)."""
    pfad = PFADE.get(art, {}).get(name)
    return list(pfad) if pfad else None
