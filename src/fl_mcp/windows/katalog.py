"""Windows-Ebene über dem Mac-Katalog, dazu Ordner für Klick-Karten und Dialog-Bilder (Plan W1.3).

Was: Der Katalog (data/catalog/*.json) bleibt der des Mac. Wo Windows anders ist, steht das in
data/windows/catalog/*.json: {"ersetzen": {id: {"vorher": {feld: wert}, "nachher": {feld: wert}}}, "aus": {id: Grund}}.
„vorher“ hält fest, worauf sich die Änderung bezieht: Hat die Mac-Seite den Eintrag inzwischen geändert, bricht das
Laden laut ab, statt eine veraltete Änderung still anzuwenden. „aus“ nimmt einen Eintrag heraus, der Grund erscheint
in der Antwort „Unbekannte Aktion: …“.

Wie: load_catalog() lädt den Mac-Katalog und legt die Ebene darüber. Plugin-Einträge kommen erst beim Zugriff dazu
(Katalog._plugin, mit_plugins); WindowsKatalog legt die Ebene dort ebenfalls darüber. Das Anwenden ist idempotent:
Ein Feld, das schon den „nachher“-Wert hat, gilt als erledigt. Deshalb braucht es keinen Merker angewendeter ids
(Abweichung vom Plan W1.3, gleiche Wirkung: nichts wird doppelt angewendet, „vorher passt nicht“ schlägt nicht falsch an).

Ordner: Klick-Karten und Dialog-Bilder sind auf Windows andere Bilder (andere Schrift, andere Fensterrahmen). Sie
kommen aus data/windows/clickmaps und data/windows/fenster; die Hüllen unten ersetzen die beim Laden gebundenen
Standardwerte (ordner=KARTEN) der Mac-Funktionen."""

import dataclasses
import json
from pathlib import Path

from fl_mcp import catalog

DATEN = Path(__file__).resolve().parents[3] / "data" / "windows"
EBENE = DATEN / "catalog"
KARTEN = DATEN / "clickmaps"
FENSTER = DATEN / "fenster"
_FELDER = {f.name for f in dataclasses.fields(catalog.Action)} - {"id"}

_mac_load_catalog = catalog.load_catalog            # die Mac-Fassung, auch nach dem Tausch
_mac_unbekannt_grund = catalog.unbekannt_grund


@dataclasses.dataclass(frozen=True)
class Ebene:
    ersetzen: dict      # id -> {"vorher": {…}, "nachher": {…}, "datei": Name}
    aus: dict           # id -> Grund


def _json(pfad: Path):
    def objekt(paare):
        d = dict(paare)
        if len(d) != len(paare):
            raise ValueError("%s: Schlüssel doppelt" % pfad.name)
        return d
    try:
        return json.loads(pfad.read_text(encoding="utf-8"), object_pairs_hook=objekt)
    except ValueError as e:
        raise ValueError("%s: ungültiges JSON: %s" % (pfad.name, e)) from e


def ebene_laden(ordner: Path = EBENE) -> Ebene:
    """Alle *.json unter ordner, geprüft: nur „ersetzen“ und „aus“, jede id nur einmal, vorher und nachher mit denselben
    erlaubten Feldern, ein Grund als Text."""
    ersetzen, aus = {}, {}
    for pfad in sorted(ordner.glob("*.json")) if ordner.is_dir() else []:
        d = _json(pfad)
        if not isinstance(d, dict) or set(d) - {"ersetzen", "aus"}:
            raise ValueError("%s: erlaubt sind nur „ersetzen“ und „aus“" % pfad.name)
        for aid, e in d.get("ersetzen", {}).items():
            if aid in ersetzen or aid in aus:
                raise ValueError("%s: %s steht mehrfach in der Windows-Ebene" % (pfad.name, aid))
            if (not isinstance(e, dict) or set(e) != {"vorher", "nachher"} or not isinstance(e["vorher"], dict)
                    or not isinstance(e["nachher"], dict) or not e["nachher"] or set(e["vorher"]) != set(e["nachher"])):
                raise ValueError("%s: %s braucht „vorher“ und „nachher“ mit denselben Feldern" % (pfad.name, aid))
            falsch = set(e["nachher"]) - _FELDER
            if falsch:
                raise ValueError("%s: %s: Feld %s gibt es nicht" % (pfad.name, aid, ", ".join(sorted(falsch))))
            ersetzen[aid] = {**e, "datei": pfad.name}
        for aid, grund in d.get("aus", {}).items():
            if aid in ersetzen or aid in aus:
                raise ValueError("%s: %s steht mehrfach in der Windows-Ebene" % (pfad.name, aid))
            if not isinstance(grund, str) or not grund.strip():
                raise ValueError("%s: %s ist aus, aber ohne Grund" % (pfad.name, aid))
            aus[aid] = grund
    return Ebene(ersetzen, aus)


def _anwenden(eintraege: dict, ebene: Ebene) -> None:
    """Legt „ersetzen“ auf die Einträge, die dort stehen (idempotent). Passt ein Feld weder zu vorher noch zu nachher,
    hat die Mac-Seite den Eintrag geändert: ValueError mit id und Feld."""
    for aid, e in ebene.ersetzen.items():
        a = dict.get(eintraege, aid)        # dict.get: lädt bei einem Katalog kein Plugin nach
        if a is None:
            continue
        ist = {f: getattr(a, f) for f in e["nachher"]}
        if ist == e["nachher"]:
            continue
        for f, wert in e["vorher"].items():
            if ist[f] != wert:
                raise ValueError("%s: %s.%s ist am Mac jetzt %r statt %r; die Windows-Änderung neu prüfen."
                                 % (e["datei"], aid, f, ist[f], wert))
        catalog._from_dict(dataclasses.asdict(dataclasses.replace(a, **e["nachher"])), e["datei"])   # erst prüfen
        for f, wert in e["nachher"].items():
            setattr(a, f, wert)


def _regeln_pruefen(k: dict, ebene: Ebene) -> None:
    """Die Mac-Prüfungen nach dem Anwenden noch einmal (Gegenschritte, Häkchen-Gruppen): zeigt ein Eintrag auf einen,
    den die Ebene herausnimmt, oder passt ein ersetzter Gegenschritt nicht mehr, bricht das Laden ab."""
    alle = dict(k)          # wie am Mac beim Laden: ein einfaches dict, lädt keine Plugins nach
    for a in alle.values():
        catalog._gegenschritt_ueber_pruefen(a, alle, "Windows-Ebene")
        catalog._gegenschritt_pruefen(a, alle, "Windows-Ebene")


class WindowsKatalog(catalog.Katalog):
    """Der Mac-Katalog mit Windows-Ebene, auch für Plugin-Einträge, die erst beim Zugriff geladen werden."""

    def __init__(self, eintraege=None, plugin_dir=None, ebene: Ebene | None = None):
        super().__init__(eintraege, plugin_dir)
        self.ebene = ebene or Ebene({}, {})

    def _plugin(self, slug):
        name, eintraege = super()._plugin(slug)
        if not eintraege:
            return name, eintraege
        try:
            _anwenden(eintraege, self.ebene)
        except ValueError as e:         # wie eine kaputte Plugin-Datei: „unbekannt“ mit Grund, nie eine halbe Ebene
            self._plugins.pop(slug, None)
            self._fehler[slug] = str(e)
            return "", {}
        return name, {k: v for k, v in eintraege.items() if k not in self.ebene.aus}

    def mit_plugins(self):
        if self._plugin_dir is None:
            return self._wie_ich(dict(self))
        alle = {**self, **catalog.alle_plugin_eintraege(self._plugin_dir.parent, self)}
        _anwenden(alle, self.ebene)
        return WindowsKatalog({k: v for k, v in alle.items() if k not in self.ebene.aus}, None, self.ebene)

    def _wie_ich(self, eintraege):
        neu = WindowsKatalog(eintraege, self._plugin_dir, self.ebene)
        neu._plugins = dict(self._plugins)
        return neu


def load_catalog(dir=None):
    """Ersetzt catalog.load_catalog: ohne dir der Mac-Katalog mit Windows-Ebene, mit dir unverändert (Werkzeuge, Tests)."""
    if dir is not None:
        return _mac_load_catalog(dir)
    mac = _mac_load_catalog()
    ebene = ebene_laden(EBENE)
    k = WindowsKatalog({a: v for a, v in mac.items() if a not in ebene.aus}, mac._plugin_dir, ebene)
    _anwenden(k, ebene)
    for aid in list(ebene.ersetzen) + list(ebene.aus):
        m = catalog._plugin_id(aid)
        bekannt = dict.__contains__(mac, aid)       # auch Plugin-Einträge, wenn sie im Basis-Katalog stehen (P1)
        if m and not bekannt and k._plugin_dir is not None:
            eintraege = catalog.Katalog._plugin(k, m.group(1))[1]       # ohne Ebene geladen, gemerkt
            bekannt = aid in eintraege
            _anwenden(eintraege, ebene)             # „vorher“ der Plugin-Einträge schon beim Laden prüfen (laut)
        if not bekannt:
            raise ValueError("Windows-Ebene: unbekannte Aktion „%s“" % aid)
    _regeln_pruefen(k, ebene)
    return k


def unbekannt_grund(actions, key) -> str:
    """Ersetzt catalog.unbekannt_grund: zuerst der Windows-„aus“-Grund, sonst der des Mac."""
    ebene = getattr(actions, "ebene", None)
    if isinstance(ebene, Ebene) and key in ebene.aus:
        return " (unter Windows aus: %s)" % ebene.aus[key]
    return _mac_unbekannt_grund(actions, key)


# --- Ordner der Karten und Bilder ---

def _clicks():
    from fl_mcp.routes import clicks
    return clicks


def karten_pfad_huelle(mac):
    def karten_pfad(name, ordner=None):
        return mac(name, _clicks().KARTEN if ordner is None else ordner)
    return karten_pfad


def pruefe_karte_huelle(mac):
    def pruefe_karte(d, name, ordner=None):
        return mac(d, name, _clicks().KARTEN if ordner is None else ordner)
    return pruefe_karte


def load_map_huelle(mac):
    def load_map(name, fl_version=None, ordner=None):
        return mac(name, fl_version, _clicks().KARTEN if ordner is None else ordner)
    return load_map


def tabelle_neu(_m, _n) -> Path:
    """fenster.TABELLE unter Windows; leert dabei den Zwischenspeicher von fenster.tabelle()."""
    from fl_mcp.routes import fenster
    fenster.tabelle.cache_clear()
    return FENSTER / "dialoge.json"
