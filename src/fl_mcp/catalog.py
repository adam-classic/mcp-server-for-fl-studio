"""Katalog: eine Aktion pro FL-Funktion (Schema, Laden aus data/catalog, Suche)."""

import json
import os
import re
from dataclasses import dataclass, field, fields
from functools import lru_cache
from pathlib import Path
from typing import Literal, NamedTuple

from fl_mcp import kombo, names

# "wissen": nur nachschlagbar (Kürzel, die ich nicht senden kann oder darf); der Ausführer lehnt solche Schritte ab.
Route = Literal["api", "rec", "menubar", "keys", "clicks", "notes", "wissen"]
ROUTES = ("api", "rec", "menubar", "keys", "clicks", "notes", "wissen")

# Wege, die FL vorne brauchen (Taste, Klick, Noten): als Gegenschritt verboten, fl_rueckgaengig holt FL nicht nach vorne.
BRAUCHT_VORDERGRUND = {"keys": "ein Tastenkürzel", "clicks": "ein Klick", "notes": "ein Noten-Schritt"}
RUECKWEG = ("api", "rec", "menubar")         # Wege, über die ein fester Gegenschritt laufen darf

# Vom Dateipfad des Pakets aus, nie vom aktuellen Verzeichnis.
DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "catalog"

# Bewusst nicht eingebaut (Entscheidung 2026-11-09): Geld, Konto, Internet, FL beenden, MIDI-Hauptschalter. Gründe: docs/bewusst-nicht-eingebaut.md
NICHT_EINGEBAUT = frozenset({
    "menue.hilfe.fl_studio_freischalten", "menue.hilfe.fl_studio_und_upgrades_kaufen", "menue.hilfe.mein_konto",
    "menue.optionen.account_settings", "menue.optionen.konten_verwalten", "menue.tools.my_account",
    "menue.datei.exportieren.hochladen", "menue.datei.save_and_back_up_to_fl_cloud",
    "menue.tools.distribution", "menue.tools.mastering", "menue.datei.exit",
    "menue.optionen.midi_ausgabe_aktivieren", "menue.optionen.midi_fernsteuerung_aktivieren",
})

# Plugin-Parameter (Task 16): je Plugin eine Datei data/catalog/plugins/<slug>.json, ein Eintrag je Parameter
# (plugin.<slug>.param.<i>, erzeugt von tools/import_api_catalog.py --plugins). Bis PLUGIN_GRENZE Parameter insgesamt
# stehen sie im normalen Katalog (load_catalog), darüber bleibt er ohne sie und holt sie erst, wenn ein Plugin genannt
# oder eine solche id nachgeschlagen wird (Katalog). P1_PARAMETER ist die Messung P1 (Teil B, Step 5: Zahl aller
# Parameter aller Plugins, gezählt, nicht hochgerechnet); None = ungemessen, dann gilt das Laden je Plugin.
PLUGIN_ORDNER = "plugins"
PLUGIN_GRENZE = 3000
P1_PARAMETER: int | None = None
PLUGIN_SETZER = "plugins.setParamValue"
# Klicks in den Editor eines Plugins (plugin.<slug>.klick.<element>, erzeugt von tools/build_click_catalog.py aus der
# Karte data/clickmaps/plugins/<slug>.json) liegen daneben in <slug>.klick.json und laden auf demselben Weg.
PLUGIN_KLICK_ENDUNG = ".klick.json"
PLUGIN_SLUG_MAX = 120       # längere Slugs ergäben Dateinamen, die sich nicht schreiben lassen: Abbruch, kein Kürzen
_PARAM_ID = re.compile(r"plugin\.([a-z0-9_]+)\.param\.(0|[1-9][0-9]*)")
_KLICK_ID = re.compile(r"plugin\.([a-z0-9_]+)\.klick\.([a-z0-9_]+)")


def plugins_im_katalog() -> bool:
    """Stehen die Plugin-Parameter im normalen Katalog? Nur nach der Messung P1 und nur bis PLUGIN_GRENZE."""
    return P1_PARAMETER is not None and P1_PARAMETER <= PLUGIN_GRENZE


def plugin_slug(name: str) -> str:
    """Dateiname und id-Teil eines Plugins: Kleinbuchstaben, Umlaute ausgeschrieben, alles außer a-z0-9 wird „_“
    (dieselbe Regel wie tools/import_shortcuts.slug)."""
    s = name.casefold()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def plugin_slug_geprueft(name: str) -> str:
    """plugin_slug(name), aber ValueError, wenn daraus kein Slug entsteht oder er länger als PLUGIN_SLUG_MAX ist."""
    slug = plugin_slug(name)
    if not slug:
        raise ValueError("Aus dem Plugin-Namen „%s“ entsteht kein Slug." % name[:64])
    if len(slug) > PLUGIN_SLUG_MAX:
        raise ValueError("Der Slug des Plugin-Namens „%s…“ ist zu lang (%d Zeichen, höchstens %d); so entsteht keine "
                         "Datei." % (name[:64], len(slug), PLUGIN_SLUG_MAX))
    return slug


def _plugin_id(key) -> re.Match | None:
    """Trifft key eine id aus der Datei eines Plugins (Regler oder Klick)? Die Muster sind die einzige Schranke
    zwischen einer id und einem Dateinamen unter plugins/: nur a-z, 0-9 und „_“ im Slug."""
    return (_PARAM_ID.fullmatch(key) or _KLICK_ID.fullmatch(key)) if isinstance(key, str) else None


def unbekannt_grund(actions, key) -> str:
    """Warum der Katalog eine id eines Plugins nicht kennt, wenn die Datei des Plugins kaputt ist (Text mit führendem
    Leerzeichen für die Antwort „Unbekannte Aktion: …“); sonst ""."""
    grund = actions.plugin_fehler(key) if isinstance(actions, Katalog) else ""
    return " (%s)" % grund if grund else ""


@dataclass
class Action:
    id: str
    name_de: str
    name_en: str
    beschreibung: str
    ort: str                      # wo in FL (Modul/Fenster), deutsch
    route: Route
    ziel: dict                    # api: {"fn"}, rec: {"konst","art"}, keys/menubar/clicks: wegspezifisch
    shortcut_mac: str | None = None
    menue: list[str] | None = None
    # je Parameter: name, typ, min, max, index_von ("mixer"|"channels"|"patterns"|"playlist"|"slot"|None),
    # bei Standardwert zusaetzlich optional=True und default
    params: list[dict] = field(default_factory=list)
    destruktiv: bool = False
    gegenschritt: dict | None = None
    getestet: bool = False
    lesend: bool = False          # liest nur, aendert nichts in FL
    ungeprueft: bool = False      # Name/Beschreibung/Parameter nicht aus den Stubs belegt
    eigenes_undo: bool = False    # bewegt FLs Undo-Verlauf selbst: kein Undo-Punkt davor setzen
    ohne_verlauf: bool = False    # FL fuehrt den Schritt nicht im Verlauf (live gemessen): kein Marker, nicht rueckgaengig
    ohne_verlauf_art: str = ""    # Art für die Antwort („Wiedergabe“); leer = „Auswahl/Anzeige“ (Importer OHNE_VERLAUF_ART)
    hinweis: str = ""             # Grund, „Auch …“, Ähnliches: für Claude (fl_suchen), die Suche liest es nicht
    oeffnet_dialog: bool = False  # öffnet absichtlich einen Dialog in FL (Titel „…“, Tasten-Tabelle): FL hält dann an
    # Ändert Inhalt, steht aber nicht in FLs Verlauf (live gemessen): {"getter": Leser-id, "params": {Leser-Parameter:
    # Setter-Parameter}, "wert": Setter-Parameter für den alten Wert, "standard": optional Format des Standardwerts, für
    # den der Gegenschritt "" setzt}. Der Ausführer liest den alten Wert vor dem Schritt und bucht den Gegenschritt.
    # Menüpunkt mit Häkchen, den FL nicht im Verlauf führt (Task 0b): {"haekchen": true} (Umschalter: derselbe Punkt noch
    # einmal) oder dazu "gruppe": [ids aller Punkte der Auswahlgruppe] (der vorher angehakte Punkt). Gelesen wird das
    # Häkchen über AX, nie über die Brücke.
    gegenschritt_ueber: dict | None = None
    # Weitere Suchwörter, die FL selbst nicht zeigt (der Abschnitt des Menüs, der Name im Handbuch: „Audio“, „Logger“
    # für „Tools › Einstellungen › 5 minutes“); nur per Anreicherung von Hand, die Suche liest sie wie den Menüpfad.
    stichworte: list[str] = field(default_factory=list)


_FIELDS = {f.name for f in fields(Action)}
ANREICHERBAR = ("shortcut_mac", "menue", "hinweis", "stichworte")   # Felder, die eine andere Katalog-Datei einem Eintrag nachtragen darf


def _from_dict(d: dict, quelle: str) -> Action:
    unbekannt = set(d) - _FIELDS
    if unbekannt:
        raise ValueError("%s: Eintrag %s hat unbekannte Felder: %s" % (quelle, d.get("id"), ", ".join(sorted(unbekannt))))
    try:
        a = Action(**d)
    except TypeError as e:
        raise ValueError("%s: Eintrag %s ist unvollständig: %s" % (quelle, d.get("id"), e)) from e
    if a.route not in ROUTES:
        raise ValueError("%s: Eintrag %s hat unbekannte Route '%s'" % (quelle, a.id, a.route))
    return a


def _anreichern(out: dict[str, Action], anreicherung, datei: str) -> None:
    """Trägt shortcut_mac/menue/hinweis bei bestehenden Einträgen nach ({"id": {"shortcut_mac": …, "menue": […]}}), z. B. das
    Tastenkürzel eines API-Eintrags aus shortcuts.json. Unbekannte id, anderes Feld oder ein schon anders gesetzter
    Wert ist ein Fehler: nichts wird still überschrieben."""
    if not isinstance(anreicherung, dict):
        raise ValueError('%s: "anreicherung" muss ein Objekt {id: {Feld: Wert}} sein' % datei)
    for aid, felder in anreicherung.items():
        if aid not in out:
            raise ValueError("%s: Anreicherung für unbekannte Aktion „%s“" % (datei, aid))
        if not isinstance(felder, dict):
            raise ValueError("%s: Anreicherung von %s muss ein Objekt {Feld: Wert} sein" % (datei, aid))
        for feld, wert in felder.items():
            if feld not in ANREICHERBAR:
                raise ValueError("%s: Anreicherung von %s: Feld „%s“ ist nicht erlaubt (nur %s)"
                                 % (datei, aid, feld, ", ".join(ANREICHERBAR)))
            if getattr(out[aid], feld) not in (None, "", [], wert):
                raise ValueError("%s: Anreicherung von %s überschreibt %s (%r -> %r)"
                                 % (datei, aid, feld, getattr(out[aid], feld), wert))
            setattr(out[aid], feld, wert)


VERGLEICHE = ("farbe24", "toleranz")


def gegenschritt_form(g: dict) -> list[str]:
    """Probleme der Form eines gegenschritt_ueber (ohne Katalog): genau eins von wert (Setter mit dem alten Wert) und
    umschalter (Umschalter ohne Wert); standard nur mit wert; vergleich leer, farbe24 oder toleranz; toleranz eine Zahl
    größer 0, genau bei vergleich toleranz. Der Katalog und der Importer prüfen beide damit. Form haekchen (Menüpunkt
    mit Häkchen): haekchen true, daneben höchstens gruppe (mindestens zwei verschiedene ids), kein weiterer Schlüssel."""
    probleme = []
    if "haekchen" in g:
        if g["haekchen"] is not True:
            probleme.append("haekchen muss true sein")
        if set(g) - {"haekchen", "gruppe"}:
            probleme.append("neben haekchen ist nur gruppe erlaubt (nicht %s)" % ", ".join(sorted(set(g) - {"haekchen", "gruppe"})))
        gruppe = g.get("gruppe")
        if "gruppe" in g and not (isinstance(gruppe, list) and len(gruppe) >= 2 and len(set(map(str, gruppe))) == len(gruppe)
                                  and all(isinstance(i, str) for i in gruppe)):
            probleme.append("gruppe muss eine Liste aus mindestens zwei verschiedenen ids sein")
        return probleme
    umschalter = g.get("umschalter") is True
    if umschalter == ("wert" in g) or ("umschalter" in g and not umschalter):
        probleme.append("braucht genau eins von wert oder umschalter (true)")
    if umschalter and g.get("standard"):
        probleme.append("standard passt nicht zu einem umschalter")
    vergleich, toleranz = g.get("vergleich", ""), g.get("toleranz")
    if vergleich and vergleich not in VERGLEICHE:
        probleme.append("vergleich „%s“ ist unbekannt (nur %s)" % (vergleich, ", ".join(VERGLEICHE)))
    if (vergleich == "toleranz") != (toleranz is not None):
        probleme.append("toleranz gehört genau zu vergleich toleranz")
    elif toleranz is not None and not (isinstance(toleranz, (int, float)) and not isinstance(toleranz, bool)
                                       and toleranz > 0):
        probleme.append("toleranz muss eine Zahl größer 0 sein")
    return probleme


def _gegenschritt_ueber_pruefen(a: Action, out: dict, datei: str) -> None:
    """Ein Gegenschritt über den Leser nur für einen Schreiber, der Inhalt ändert und gefahrlos zurückgesetzt werden
    kann (nie destruktiv, dialogöffnend, lesend oder ohne Verlauf), mit einem lesenden Leser im Katalog (Review Block 3,
    I3: die Regel des Importers gilt auch für jede andere Katalog-Datei)."""
    g = a.gegenschritt_ueber
    if not g:
        return
    if "haekchen" in g:
        _haekchen_pruefen(a, out, datei)
        return
    falsch = [f for f in ("destruktiv", "oeffnet_dialog", "lesend", "ohne_verlauf") if getattr(a, f)]
    if falsch:
        raise ValueError("%s: %s hat gegenschritt_ueber, ist aber %s" % (datei, a.id, ", ".join(falsch)))
    leser = out.get(g.get("getter"))
    if leser is None or not leser.lesend:
        raise ValueError("%s: %s hat gegenschritt_ueber, aber der Leser %s %s" % (
            datei, a.id, g.get("getter"), "fehlt im Katalog" if leser is None else "ist kein lesender Eintrag"))
    form = gegenschritt_form(g)
    if form:
        raise ValueError("%s: %s hat gegenschritt_ueber, aber %s" % (datei, a.id, "; ".join(form)))
    # nie erst nach dem Batch scheitern (Re-Review Block 3, m4): wert und params nennen echte Parameter
    setter, lp = {p["name"] for p in a.params}, {p["name"] for p in leser.params}
    falsch = ([] if g.get("umschalter") or g.get("wert") in setter else ["wert %s" % g.get("wert")]) + \
             ["Leser-Parameter %s" % n for n in g.get("params", {}) if n not in lp] + \
             ["Setter-Parameter %s" % n for n in g.get("params", {}).values() if n not in setter]
    if falsch:
        raise ValueError("%s: %s hat gegenschritt_ueber mit unbekanntem %s" % (datei, a.id, ", ".join(falsch)))


def _haekchen_pruefen(a: Action, out: dict, datei: str) -> None:
    """Ein Gegenschritt über das Häkchen (Task 0b) nur für einen Menüpunkt mit festem Pfad, den FL nicht im Verlauf führt
    (live gemessen: ohne_verlauf), nie destruktiv, dialogöffnend oder lesend. Jede id einer Gruppe steht im Katalog, ist
    ein Menü-Eintrag und nennt dieselbe Gruppe; der Eintrag selbst gehört dazu."""
    g = a.gegenschritt_ueber
    kopf = "%s: %s hat gegenschritt_ueber (haekchen)" % (datei, a.id)
    form = gegenschritt_form(g)
    if form:
        raise ValueError("%s, aber %s" % (kopf, "; ".join(form)))
    if a.route != "menubar" or "pfad" not in a.ziel:
        raise ValueError("%s, ist aber kein Menü-Eintrag mit festem Pfad" % kopf)
    if not a.ohne_verlauf:
        raise ValueError("%s, ist aber nicht ohne_verlauf (nur für Punkte, die FL nicht im Verlauf führt)" % kopf)
    falsch = [f for f in ("destruktiv", "oeffnet_dialog", "lesend") if getattr(a, f)]
    if falsch:
        raise ValueError("%s, ist aber %s" % (kopf, ", ".join(falsch)))
    gruppe = g.get("gruppe")
    if gruppe is None:
        return
    if a.id not in gruppe:
        raise ValueError("%s, steht aber selbst nicht in seiner Gruppe" % kopf)
    for i in gruppe:
        b = out.get(i)
        if b is None:
            raise ValueError("%s, aber %s aus der Gruppe fehlt im Katalog" % (kopf, i))
        if b.route != "menubar" or "pfad" not in b.ziel:
            raise ValueError("%s, aber %s aus der Gruppe ist kein Menü-Eintrag mit festem Pfad" % (kopf, i))
        if sorted((b.gegenschritt_ueber or {}).get("gruppe") or ()) != sorted(gruppe):
            raise ValueError("%s, aber %s nennt nicht dieselbe Gruppe" % (kopf, i))


def load_catalog(dir: str | Path | None = None) -> dict[str, Action]:
    """Lädt alle *.json ({"eintraege": [...]}, optional "anreicherung" für Einträge anderer Dateien); doppelte id,
    kaputtes JSON oder fehlende Liste ist ein Fehler."""
    base = Path(dir) if dir is not None else DEFAULT_DIR
    out: dict[str, Action] = {}
    herkunft: dict[str, str] = {}
    anreicherungen: list[tuple[str, object]] = []
    mit_plugins = plugins_im_katalog()
    for path in sorted(base.glob("*.json")) + (sorted((base / PLUGIN_ORDNER).glob("*.json")) if mit_plugins else []):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ValueError("%s: ungültiges JSON: %s" % (path.name, e)) from e
        if not isinstance(data, dict) or not isinstance(data.get("eintraege"), list):
            raise ValueError('%s: enthält keine Liste "eintraege"' % path.name)
        if path.parent != base:
            klick = path.name.endswith(PLUGIN_KLICK_ENDUNG)
            _plugin_form(data, path.name[:-len(PLUGIN_KLICK_ENDUNG)] if klick else path.stem, path.name, out, klick)
        for d in data["eintraege"]:
            a = _from_dict(d, path.name)
            if a.id in NICHT_EINGEBAUT:
                continue
            if a.id in out:
                raise ValueError("Doppelte Aktions-id '%s' (%s und %s)" % (a.id, herkunft[a.id], path.name))
            out[a.id] = a
            herkunft[a.id] = path.name
        if "anreicherung" in data:
            anreicherungen.append((path.name, data["anreicherung"]))
    for datei, anreicherung in anreicherungen:     # erst wenn alle Dateien geladen sind
        _anreichern(out, anreicherung, datei)
    for a in out.values():
        _gegenschritt_ueber_pruefen(a, out, herkunft[a.id])
        _gegenschritt_pruefen(a, out, herkunft[a.id])
    return Katalog(out, None if mit_plugins else base / PLUGIN_ORDNER)


def _gegenschritt_pruefen(a: Action, out: dict, datei: str) -> None:
    """Der feste Gegenschritt eines Eintrags ({"action": id, "params": {…}}), für jede Katalog-Datei: fl_rueckgaengig
    führt ihn ohne Rückfrage aus (undo.py) und holt FL dafür nie nach vorne. Darum: Das Ziel gibt es, es läuft über
    RUECKWEG, ist nicht destruktiv (nie etwas Zerstörendes ohne Ja, z. B. Speichern), kein Leser (nähme nichts zurück)
    und öffnet keinen Dialog; seine Parameter-Namen sind Parameter des Ziels, und jedes „$name“ ist ein Parameter des
    Eintrags (sonst scheiterte executor.gegenschritt_fuer erst vor dem Satz). Sonst ValueError (Code-Prüfung Task 15, K1)."""
    g = a.gegenschritt
    if g is None:
        return
    kopf = "%s: Gegenschritt von %s" % (datei, a.id)
    if not (isinstance(g, dict) and isinstance(g.get("action"), str) and isinstance(g.get("params", {}), dict)
            and not set(g) - {"action", "params"}):
        raise ValueError('%s hat nicht die Form {"action": id, "params": {…}}' % kopf)
    ziel = out.get(g["action"])
    if ziel is None:
        raise ValueError("%s: „%s“ gibt es im Katalog nicht" % (kopf, g["action"]))
    if ziel.route in BRAUCHT_VORDERGRUND:   # Rueckgaengig holt FL nicht nach vorne (darf_nach_vorne)
        raise ValueError("%s ist %s (%s); fl_rueckgaengig holt FL nicht nach "
                         "vorne, also liefe er nie. Gegenschritte nur über api, rec oder menubar."
                         % (kopf, BRAUCHT_VORDERGRUND[ziel.route], ziel.id))
    if ziel.route not in RUECKWEG:
        raise ValueError("%s läuft über %s (%s). Gegenschritte nur über api, rec oder menubar." % (kopf, ziel.route, ziel.id))
    falsch = [f for f in ("destruktiv", "lesend", "oeffnet_dialog") if getattr(ziel, f)]
    if falsch:
        raise ValueError("%s (%s) ist %s; fl_rueckgaengig führte ihn ohne Rückfrage aus" % (kopf, ziel.id, ", ".join(falsch)))
    eigene, fremde = {p["name"] for p in a.params}, {p["name"] for p in ziel.params}
    falsch = (["Parameter %s (den hat %s nicht)" % (n, ziel.id) for n in g.get("params", {}) if n not in fremde]
              + ["Platzhalter %s (kein Parameter von %s)" % (v, a.id) for v in g.get("params", {}).values()
                 if isinstance(v, str) and v.startswith("$") and v[1:] not in eigene])
    if falsch:
        raise ValueError("%s nennt %s" % (kopf, ", ".join(falsch)))


def _plugin_form(data: dict, slug: str, datei: str, basis: dict | None = None, klick: bool = False) -> None:
    """Die Datei eines Plugins trägt nur dessen Einträge: plugin (Name, dessen Slug der Dateiname ist), und je Eintrag
    - Regler (<slug>.json): id plugin.<slug>.param.<i>, Weg api, ziel {"fn": plugins.setParamValue, "plugin": Name},
      ein Gegenschritt über den Leser, genau ein paramIndex mit fest, optional und default i; mit basis (dem übrigen
      Katalog) gleichen die übrigen Parameter und der Gegenschritt denen von plugins.setParamValue;
    - Klick (<slug>.klick.json): id plugin.<slug>.klick.<element>, Weg clicks, ziel mit karte "plugins/<slug>",
      demselben element und plugin: Name; mit basis sind die Parameter genau index und slotIndex des Setters.
    Kein Eintrag trägt das Feld gegenschritt (auch nicht leer). Sonst ValueError: Über so eine Datei kommt kein anderer
    Eintrag in den Katalog, und ein Regler stellt nie einen anderen Parameter als den seiner id (Code-Prüfung Task 16,
    N3)."""
    name = data.get("plugin")
    if not isinstance(name, str) or plugin_slug(name) != slug:
        raise ValueError("%s: plugin %r passt nicht zum Dateinamen (%s)." % (datei, name, slug))
    setzer = basis.get(PLUGIN_SETZER) if basis is not None else None
    for d in data["eintraege"]:
        m = (_KLICK_ID if klick else _PARAM_ID).fullmatch(d.get("id", "")) if isinstance(d, dict) and isinstance(
            d.get("id"), str) else None
        if m is None or m.group(1) != slug:
            raise ValueError("%s: Eintrag %r gehört nicht hierher (nur plugin.%s.%s)."
                             % (datei, d.get("id") if isinstance(d, dict) else d, slug, "klick.<element>" if klick else "param.<i>"))
        # Kein fester Gegenschritt über die Datei eines Plugins, welches Ziel auch immer: fl_rueckgaengig führte ihn ohne
        # Rückfrage aus (Nachprüfung Task 15, R1-W1). Regler haben nur gegenschritt_ueber mit Leser, Klicks keinen.
        if "gegenschritt" in d or (klick and d.get("gegenschritt_ueber") is not None):
            raise ValueError("%s: Eintrag %s trägt das Feld gegenschritt%s; Einträge eines Plugins haben keinen festen "
                             "Gegenschritt." % (datei, d["id"], "" if "gegenschritt" in d else "_ueber"))
        params = d.get("params")
        if not isinstance(params, list) or not all(isinstance(q, dict) and isinstance(q.get("name"), str) for q in params):
            raise ValueError("%s: Eintrag %s hat keine Liste der Parameter." % (datei, d["id"]))
        if klick:
            ziel = d.get("ziel")
            if d.get("route") != "clicks" or not isinstance(ziel, dict) or ziel.get("plugin") != name \
                    or ziel.get("karte") != "%s/%s" % (PLUGIN_ORDNER, slug) or ziel.get("element") != m.group(2):
                raise ValueError("%s: Eintrag %s muss über clicks gehen, mit karte %s/%s, seinem Element und plugin „%s“."
                                 % (datei, d["id"], PLUGIN_ORDNER, slug, name))
            if setzer is not None and params != [q for q in setzer.params if q["name"] in ("index", "slotIndex")]:
                raise ValueError("%s: Eintrag %s: die Parameter sind genau index und slotIndex wie bei %s."
                                 % (datei, d["id"], PLUGIN_SETZER))
            continue
        if d.get("route") != "api" or d.get("ziel") != {"fn": PLUGIN_SETZER, "plugin": name}:
            raise ValueError("%s: Eintrag %s muss über api gehen, mit ziel %s für „%s“."
                             % (datei, d["id"], PLUGIN_SETZER, name))
        fest = {"fest": True, "optional": True, "default": int(m.group(2))}
        index = [q for q in params if q["name"] == "paramIndex"]
        if len(index) != 1 or any(k not in index[0] or type(index[0][k]) is not type(v) or index[0][k] != v
                                  for k, v in fest.items()):
            raise ValueError("%s: Eintrag %s braucht genau einen Parameter paramIndex mit fest: true, optional: true und "
                             "default: %s (die Nummer seiner id)." % (datei, d["id"], m.group(2)))
        if not d.get("gegenschritt_ueber"):
            raise ValueError("%s: Eintrag %s hat kein gegenschritt_ueber (Leser %s)." % (datei, d["id"], PLUGIN_SETZER))
        if setzer is not None:
            ohne = [{k: v for k, v in q.items() if k not in fest} if q["name"] == "paramIndex" else q for q in params]
            soll = [{k: v for k, v in q.items() if k not in fest} if q["name"] == "paramIndex" else q for q in setzer.params]
            if ohne != soll:
                raise ValueError("%s: Eintrag %s: die Parameter weichen von %s ab." % (datei, d["id"], PLUGIN_SETZER))
            if d["gegenschritt_ueber"] != setzer.gegenschritt_ueber:
                raise ValueError("%s: Eintrag %s: gegenschritt_ueber weicht von %s ab." % (datei, d["id"], PLUGIN_SETZER))


def _plugin_lesen(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


def _plugin_datei(base: Path, slug: str, basis: dict | None) -> tuple[str, dict[str, Action]]:
    """(Plugin-Name, {id: Action}) aus base/<slug>.json (Regler) und base/<slug>.klick.json (Klicks in den Editor);
    ohne beide ("", {}). Geprüft wie in load_catalog (Form, Felder, mit basis auch die Gegenschritte); eine kaputte
    Datei oder zwei Dateien mit verschiedenen Namen sind ein ValueError."""
    name, out = "", {}
    for pfad, klick in ((base / (slug + ".json"), False), (base / (slug + PLUGIN_KLICK_ENDUNG), True)):
        if not pfad.is_file():
            continue
        try:
            data = _plugin_lesen(pfad)
        except ValueError as e:
            raise ValueError("%s: ungültiges JSON: %s" % (pfad.name, e)) from e
        if not isinstance(data, dict) or not isinstance(data.get("eintraege"), list):
            raise ValueError('%s: enthält keine Liste "eintraege"' % pfad.name)
        _plugin_form(data, slug, pfad.name, basis, klick)
        if name and data["plugin"] != name:
            raise ValueError("%s: gehört zu „%s“, die Regler-Datei daneben zu „%s“." % (pfad.name, data["plugin"][:64], name[:64]))
        name = data["plugin"]
        for d in data["eintraege"]:
            a = _from_dict(d, pfad.name)
            if a.id in out:
                raise ValueError("Doppelte Aktions-id '%s' (%s)" % (a.id, pfad.name))
            out[a.id] = a
            if basis is not None:
                _gegenschritt_ueber_pruefen(a, basis, pfad.name)
                _gegenschritt_pruefen(a, basis, pfad.name)
    return name, out


def plugin_eintraege(name: str, dir: str | Path | None = None, basis: dict | None = None) -> dict[str, Action]:
    """Die Einträge des Plugins mit genau diesem Namen aus <dir>/plugins/<slug>.json und <slug>.klick.json ({} ohne
    Datei oder wenn die Datei einem anderen Namen mit gleichem Slug gehört). basis: der übrige Katalog, gegen den
    Parameter und Gegenschritt geprüft werden. Eine kaputte Datei ist ein ValueError. Derselbe Name in anderer
    Groß-/Kleinschreibung gilt als gleich (Baurunde 9, B1: FL schreibt manche Plugins anders als sein Menü; die Datei
    trägt FLs Schreibweise, und nur die stellt ein Regler, ziel.plugin)."""
    base = (Path(dir) if dir is not None else DEFAULT_DIR) / PLUGIN_ORDNER
    plugin, eintraege = _plugin_datei(base, plugin_slug(name), basis)
    return eintraege if plugin.casefold() == name.casefold() and plugin else {}


def _plugin_slugs(base: Path) -> list[str]:
    """Die Slugs aller Plugin-Dateien unter base (Regler und Klicks), sortiert."""
    return sorted({p.name[:-len(PLUGIN_KLICK_ENDUNG)] if p.name.endswith(PLUGIN_KLICK_ENDUNG) else p.stem
                   for p in base.glob("*.json")}) if base.is_dir() else []


def alle_plugin_eintraege(dir: str | Path | None = None, basis: dict | None = None) -> dict[str, Action]:
    """Die Einträge aller Plugins unter <dir>/plugins/ ({id: Action}), geprüft wie beim Nachschlagen. Für Werkzeuge,
    die den ganzen Katalog zählen oder prüfen (der geladene Katalog zeigt sie beim Durchlaufen nicht). Eine kaputte
    Datei ist ein ValueError."""
    base = (Path(dir) if dir is not None else DEFAULT_DIR) / PLUGIN_ORDNER
    out: dict[str, Action] = {}
    for slug in _plugin_slugs(base):
        out.update(_plugin_datei(base, slug, basis)[1])
    return out


class Katalog(dict):
    """Der geladene Katalog (id -> Action). Beim Laden je Plugin (plugins_im_katalog() falsch) stehen die Einträge der
    Plugins (Regler, Klicks in den Editor) nicht darin: Wer ihn durchläuft (die Suche), sieht sie nicht und bleibt so
    schnell wie ohne sie. Eine id plugin.<slug>.param.<i> oder plugin.<slug>.klick.<element> findet er trotzdem ([],
    get, in), aus den Dateien des Plugins; so lösen der Ausführer und fl_rueckgaengig sie auf, ohne die Plugins zu
    kennen. Eine kaputte oder fehlende Datei heißt dort „unbekannt“ (den Grund nennt plugin_fehler); gemerkt wird nur,
    was geladen ist, nie ein Nein. Wer alle Einträge braucht (zählen, prüfen): mit_plugins(). copy() und | behalten das
    Nachschlagen; dict(k) und {**k} sind einfache dicts ohne es."""

    def __init__(self, eintraege: dict | None = None, plugin_dir: Path | None = None):
        super().__init__(eintraege or {})
        self._plugin_dir = plugin_dir
        self._plugins: dict[str, tuple[str, dict[str, Action]]] = {}     # Slug -> (Plugin-Name, Einträge), je Katalog gemerkt
        self._fehler: dict[str, str] = {}                                # Slug -> Fehlertext des letzten Versuchs

    def _plugin(self, slug: str) -> tuple[str, dict[str, Action]]:
        if slug in self._plugins:
            return self._plugins[slug]
        self._fehler.pop(slug, None)
        try:
            geladen = _plugin_datei(self._plugin_dir, slug, self) if self._plugin_dir else ("", {})
        except (OSError, ValueError) as e:
            self._fehler[slug] = str(e)
            return "", {}
        if geladen[0]:
            self._plugins[slug] = geladen
        return geladen

    def plugin_eintraege(self, name: str) -> dict[str, Action]:
        """Die Einträge des Plugins mit diesem Namen, Groß/Klein egal wie in plugin_eintraege ({}: keine Datei, kaputt,
        oder schon im Katalog)."""
        plugin, eintraege = self._plugin(plugin_slug(name))
        return eintraege if plugin and plugin.casefold() == name.casefold() else {}

    def plugin_fehler(self, key) -> str:
        """Ist key die id eines Plugin-Eintrags und die Datei des Plugins kaputt: der Grund, sonst ""."""
        m = _plugin_id(key)
        if m is None or self._plugin(m.group(1))[0] or m.group(1) not in self._fehler:
            return ""
        return ("die Datei des Plugins ist kaputt: %s; neu erzeugen mit tools/import_api_catalog.py --plugins bzw. "
                "tools/build_click_catalog.py" % self._fehler[m.group(1)][:300])

    def mit_plugins(self) -> "Katalog":
        """Ein Katalog, der auch beim Durchlaufen alle Plugin-Einträge zeigt. Eine kaputte Datei ist ein ValueError."""
        if self._plugin_dir is None:
            return Katalog(self)
        return Katalog({**self, **alle_plugin_eintraege(self._plugin_dir.parent, self)})

    def _wie_ich(self, eintraege: dict) -> "Katalog":
        neu = Katalog(eintraege, self._plugin_dir)
        neu._plugins = dict(self._plugins)
        return neu

    def copy(self) -> "Katalog":
        return self._wie_ich(dict(self))

    def __or__(self, anderes):
        return self._wie_ich(dict.__or__(dict(self), anderes)) if isinstance(anderes, dict) else NotImplemented

    def __ror__(self, anderes):
        return self._wie_ich(dict.__or__(dict(anderes), dict(self))) if isinstance(anderes, dict) else NotImplemented

    def __missing__(self, key):
        m = _plugin_id(key)
        a = self._plugin(m.group(1))[1].get(key) if m else None
        if a is None:
            raise KeyError(key)
        return a

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key) -> bool:
        return super().__contains__(key) or self.get(key) is not None


def _norm(s: str) -> str:
    """Kleinschreibung, Umlaute als ae/oe/ue/ss (Diktat tippt oft ohne Umlaut), 'Cmd + Opt' = 'cmd+opt'."""
    s = s.casefold()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"\s*\+\s*", "+", s)


# Blanke Modifikator-Wörter sind keine Suchwörter (sie stecken in Hunderten Kürzeln, und „shift“ träfe „Shift Steps“).
_MODIFIKATOREN = kombo.MODIFIKATOR_WOERTER
GLOSSAR = Path(__file__).resolve().parents[2] / "data" / "glossar.json"
_KOMBO_RANG = 100        # exakter Kürzel-Treffer (bzw. Kürzel-Anfang bei reinen Modifikatoren) steht vor Worttreffern
_NAME_GANZ = 3           # jedes Wort eines Namens getroffen („Piano Roll“ bei „Piano Roll öffnen“): vor längeren Namen
_SELTEN = 8              # Teiltreffer: ein Wort, das höchstens so viele Einträge stark tragen, benennt die Funktion
_SELTEN_RANG = 100       # ... und stellt sie vor alle Einträge, die nur häufige Wörter treffen

# Gewicht je Feld: ein Treffer im Namen zaehlt mehr als einer in der Beschreibung.
_WEIGHTS = (("name_de", 3), ("name_en", 3), ("id", 2), ("shortcut_mac", 3), ("menue", 2), ("stichworte", 2),
            ("ort", 1), ("beschreibung", 1))
_ROUTE_RANG = {"api": 0, "wissen": 2}   # Gleichstand: api vor allen anderen Wegen, Wissen (nicht ausführbar) zuletzt


def _tokens(s: str) -> list[str]:
    """Wortanfänge eines Feldes: an Nicht-Buchstaben und camelCase-Grenzen getrennt (scrollWindow -> scroll, window)."""
    s = re.sub(r"(?<=[a-zäöüß0-9])(?=[A-ZÄÖÜ])", " ", s)
    return re.findall(r"[a-z0-9]+", _norm(s))


_ENDUNG = frozenset("aenrstdm")


def _stamm(a: str, b: str) -> bool:
    """Dasselbe Wort, anders gebeugt: gemeinsamer Anfang ab vier Buchstaben, danach je höchstens zwei Buchstaben einer
    Endung („Spuren“/„Spur“, „öffnet“/„öffnen“, „ausgewählten“/„ausgewählt“; nie „Mixer“/„Mix“, „chan“/„changed“,
    „Aufnahme“/„aufnehmen“, „Reverb“/„Reverse“)."""
    n = len(os.path.commonprefix((a, b)))
    return n >= 4 and len(a) - n <= 2 and len(b) - n <= 2 and _ENDUNG.issuperset(a[n:] + b[n:])


def _passt(t: str, x: str) -> bool:
    """Ein Wort der Frage trifft ein Wort des Feldes als Wortanfang („roll“ -> Roll, „lösch“ -> löschen) oder gebeugt."""
    return x.startswith(t) or _stamm(t, x)


def _gleich(a: str, x: str) -> bool:
    """Ein Ersatzwort aus dem Glossar trifft nur dasselbe Wort, höchstens gebeugt („chan“ nie „changed“)."""
    return a == x or _stamm(a, x)


class _Suchwissen(NamedTuple):
    fuell: frozenset[str]
    schalt: tuple[str, ...]
    aus: tuple[str, ...]
    werte: tuple[str, ...]
    braucht_ziel: tuple[str, ...]
    lese: frozenset[str]
    kuerzelwort: frozenset[str]
    fragewort: frozenset[str]
    einfuegen: tuple[str, ...]
    anleitung: frozenset[str]
    anleitung_wo: frozenset[str]
    wo_fuell: frozenset[str]
    benennung: tuple[str, ...]
    zustand: frozenset[str]
    verben: tuple[str, ...]
    zielwort: dict
    bedingung: frozenset[str]
    ersatz: tuple[tuple[str, tuple[str, ...]], ...]


@lru_cache(maxsize=1)
def _suchwissen() -> _Suchwissen:
    """Aus data/glossar.json, Abschnitt „suche“ (Wörter normiert):
    - fuellwoerter: benennen keine Funktion; müssen nicht vorkommen und zählen nicht;
    - schaltwoerter („starten“, „einschalten“ …): müssen neben anderen Wörtern nicht vorkommen, zählen aber;
      ausschaltwoerter („stoppen“, „ausschalten“ …): bei gleichen Punkten geht ein Treffer vor, der sie trägt;
    - wertwoerter (Richtung „nächste“, Farbe „rot“): meist ein Parameter; wie Schaltwörter, verlangen aber nichts;
    - braucht_ziel: Handlungen und Eigenschaften, die ohne Ziel offen sind („kopieren“, „leiser“);
    - lesefrage: Verben, mit denen eine Frage nach einem Zustand beginnt („ist“, „hat“; „wie … ist“ ohne „ich“ und
      ohne Kürzel-Wort wie „Shortcut“, kuerzelwoerter: das fragt nach dem Kürzel);
    - fragewoerter: Wörter, mit denen eine Frage beginnt („was“, „wer“, „welche“);
    - einfuegewoerter: sagen „Plugin einfügen“ („laden“, „rein“); nötig, wenn ein Plugin-Name auch ein Katalog-Wort ist;
    - anleitungsfragewoerter („wo“, „wie“, „womit“): eine solche Frage, die keine Zustandsfrage ist, sucht Fenster,
      Kürzel oder Wissen (Leser hinten); nach ortsfragewoertern („wo“) sind ortsfrage_fuellwoerter („finde“, „ist“)
      Füllwörter, und „wo … ist“ ist keine Zustandsfrage;
    - benennungswoerter („nenn“, „Name“): im selben Satz ist ein Wort, das nichts im Katalog trifft, der neue Name;
    - zustandswoerter („gerade“): „wo … gerade“ ist eine Zustandsfrage; verben: die deutschen Glossar-Verben;
    - zielwoerter je Ziel-Art (index_von): „Spur“ für mixer/playlist, „Kanal“ für channels … (Sicherheitstor);
    - bedingungswoerter („wenn“, „sobald“): ein Bedingungssatz ist kein einzelner Befehl (Rückfrage);
    - Ersatzwörter je deutschem Einzelwort: die englischen Glossar-Schlüssel (API-Namen und ids sind englisch, viele
      Kürzel nur englisch benannt) und synonyme (Diktat-Wort -> Katalog-Wörter). Wortgruppen bleiben außen vor."""
    g = json.loads(GLOSSAR.read_text(encoding="utf-8"))
    s = g["suche"]
    paare = [*((de, en) for en, de in [*g["verben"].items(), *g["woerter"].items()]),
             *((m["de"], m["en"]) for m in g["module"].values()),
             *((de, z) for de, ziele in s["synonyme"].items() for z in ziele)]
    ersatz: dict[str, list[str]] = {}
    for de, ziel in paare:
        z = _tokens(ziel)
        for w in (_tokens(teil) for teil in de.split("/")):
            if len(w) == 1 and len(z) == 1 and z[0] != w[0] and z[0] not in ersatz.setdefault(w[0], []):
                ersatz[w[0]].append(z[0])

    def woerter(n):
        return tuple(t for w in s[n] for t in _tokens(w))
    return _Suchwissen(frozenset(woerter("fuellwoerter")), woerter("schaltwoerter"), woerter("ausschaltwoerter"),
                       woerter("wertwoerter"),
                       woerter("braucht_ziel"), frozenset(woerter("lesefrage")), frozenset(woerter("kuerzelwoerter")),
                       frozenset(woerter("fragewoerter")), woerter("einfuegewoerter"),
                       frozenset(woerter("anleitungsfragewoerter")), frozenset(woerter("ortsfragewoerter")),
                       frozenset(woerter("ortsfrage_fuellwoerter")), woerter("benennungswoerter"),
                       frozenset(woerter("zustandswoerter")),
                       tuple(dict.fromkeys(w[0] for de in g["verben"].values() for teil in de.split("/")
                                           if len(w := _tokens(teil)) == 1)),
                       {art: tuple(t for w in ws for t in _tokens(w)) for art, ws in s["zielwoerter"].items()},
                       frozenset(woerter("bedingungswoerter")),
                       tuple((k, tuple(v)) for k, v in ersatz.items() if v))


def _ersatz(t: str) -> tuple[str, ...]:
    """Die Ersatzwörter zu einem Wort der Frage (siehe _suchwissen); ein Glossar-Wort trifft es wie ein Feld-Wort."""
    return tuple(dict.fromkeys(z for de, ziele in _suchwissen().ersatz
                                 if (len(t) >= 3 and _passt(t, de)) or t == de for z in ziele))


def _zerlegt(t: str, bekannt: set[str], sprachen: tuple = ()) -> list[str]:
    """Ein zusammengesetztes Wort als seine zwei Teile, wenn beide bekannt sind (Wort des Katalogs, des Glossars oder
    einer Wortliste; ein Teil darf eine Endung tragen: „Projekt|infos“) und, wenn sprachen (Mengen je Sprache) gegeben
    sind, beide in derselben stehen; sonst [t] („Mixerspur“ -> mixer, spur)."""
    def kennt(p, menge):
        return len(p) >= 3 and any(v in menge for v in (p, p[:-1], p[:-2], p + "e", p + "n", p + "en")
                                   if len(v) >= 3)
    for i in range(3, len(t) - 2):
        a, b = t[:i], t[i:]
        if kennt(a, bekannt) and kennt(b, bekannt) and (not sprachen or any(kennt(a, m) and kennt(b, m)
                                                                             for m in sprachen)):
            return [a, b]
    return [t]


def _kern(a: Action, name: str) -> str:
    """Der Name ohne vorangestellten Ort („Transport: aufnehmen“ -> „aufnehmen“): den sagt beim Sprechen niemand mit.
    REC-Namen beginnen mit „Ereignis:“, das ist kein Ort und bleibt (sonst ginge REC_Mixer_Vol vor mixer.setTrackVolume)."""
    return name if a.route == "rec" else name.split(": ", 1)[-1]


def _felder(a: Action) -> dict[str, list[str]]:
    # Tastenkürzel nur als Ganzes ("cmd+opt+y"): seine Einzeltasten sind keine Wörter ("opt+y" trifft es nicht).
    # Der Schutzgrund am Ende der Beschreibung („Destruktiv: …“, tools/import_shortcuts.py) sagt, warum ein Eintrag
    # geschützt ist, nicht was er tut, und zählt oft Fälle auf („speichert (Projekt, Vorlage, … ins Pattern)“): nicht
    # durchsucht, wie hinweis (Block 8: sonst fand „neues Pattern“ „Speichern als neue Version“).
    kurz = _norm(a.shortcut_mac or "")
    return {"name_de": _tokens(a.name_de), "name_en": _tokens(a.name_en), "id": _tokens(a.id),
            "shortcut_mac": [kurz] if kurz else [], "menue": _tokens(" ".join(a.menue or [])),
            "stichworte": _tokens(" ".join(a.stichworte)),
            "ort": _tokens(a.ort), "beschreibung": _tokens(re.sub(r"\(Abschnitt „[^“]*“\)", "", a.beschreibung.split(" Destruktiv: ")[0])),
            "kern_de": _tokens(_kern(a, a.name_de)), "kern_en": _tokens(_kern(a, a.name_en))}


def _kombo(query: str) -> str | None:
    """Die Anfrage als Tastenkürzel im kanonischen Format, sonst None. Schon kanonisch mit Mac-Modifikatoren
    ("cmd+opt+y", "cmd+delete") gilt sie so; sonst wird sie wie beim Import umgerechnet ("Ctrl+Alt+Y" -> cmd+opt+y)."""
    direkt = re.sub(r"\s*\+\s*", "+", query.strip().casefold())
    if kombo.ist_kombo(direkt) and "ctrl" not in direkt.split("+"):
        return direkt
    k = kombo.to_mac(query)
    return k if kombo.ist_kombo(k) else None


def search_detail(query: str, actions: dict[str, Action], limit: int = 10) -> tuple[list[Action], bool]:
    """Treffer = Wortanfang (\"roll\" trifft Piano Roll, nicht scroll). Wie search, dazu: True, wenn kein Eintrag alle Wörter enthielt und nur Teiltreffer (ein Wort genügt) zählen.
    Die Anfrage wird wie die Felder zerlegt ("mixer.setTrackVolume" -> mixer, set, track, volume). Blanke
    Modifikator-Wörter (cmd, opt, ctrl, shift, alt, strg, option, command) zählen nicht als Wörter. Ist die Anfrage
    ein Tastenkürzel (auch in Handbuch-Schreibweise), stehen die Einträge mit genau diesem shortcut_mac vorne; mit
    Modifikator oder als Zeichen-Taste ist sie dann kein Suchwort, eine blanke benannte Taste („space“, „enter“)
    trifft daneben nur ganze Wörter. Besteht sie nur aus Modifikatoren ("cmd+opt"), trifft sie die Kürzel, die so
    beginnen. Trifft die Anfrage jedes Wort eines Namens (ohne den Ort davor, _kern), steht der Eintrag vor längeren
    Namen mit denselben Wörtern. Ein Wort trifft auch gebeugt und über seine Ersatzwörter aus dem Glossar (_passt,
    _gleich, _ersatz). Füll-, Schalt- und Wertwörter (_suchwissen) und Zahlen (Werte wie „Tempo 160“) müssen nicht
    vorkommen; Schalt- und Wertwörter zählen, wenn sie treffen. hinweis (Grund, „Auch …“) und der Schutzgrund
    („Destruktiv: …“) werden nie durchsucht."""
    r = search_full(query, actions, limit)
    return r.hits, r.teil


_STARKE_FELDER = ("name_de", "name_en", "id", "shortcut_mac", "menue", "stichworte", "kern_de", "kern_en")
_RICHTUNG = frozenset({"up", "down", "left", "right", "in", "out"})     # Richtungen in ids (zoom_in, move_up)
ZIEL_NAMEN = {"mixer": "Mixer-Spur", "channels": "Kanal", "playlist": "Playlist-Spur", "patterns": "Pattern",
              "kanal_oder_spur": "Kanal oder Spur"}


def _ziele(a: Action) -> set[str]:
    return {p.get("index_von") for p in a.params} & set(ZIEL_NAMEN)


class Suchergebnis(NamedTuple):
    hits: list[Action]
    teil: bool                  # nur Teiltreffer
    hinweis: str                # deutscher Text zum Zweifel („Mehrdeutig: …“), sonst ""
    grund: str                  # kurzer Maschinen-Grund des Zweifels, "" ohne Zweifel: dann rueckfrage false
    werte: dict                 # id -> vorgeschlagene Parameter (Plugin-Name, Spur)


GENERATOR, EFFEKT = "plugin.generator_hinzufuegen", "plugin.effekt_hinzufuegen"
_PLUGIN_ID = {"generator": GENERATOR, "effekt": EFFEKT}
_BEDINGUNG = ("Mehrdeutig: das ist eine Bedingung („wenn …“), kein einzelner Befehl; frag nach, was genau passieren "
              "soll.")
_SCHREIBER_AUF_FRAGE = ("Mehrdeutig: die Frage fragt nach einem Zustand, der beste Treffer ändert aber etwas; frag nach "
                        "(oder lies den Zustand mit fl_zustand).")


class _PluginFund(NamedTuple):
    arten: tuple[str, ...]          # "generator" und/oder "effekt"
    name: str | None                # der exakte FL-Name, None bei mehreren
    kandidaten: list[str]
    woerter: frozenset[int]         # Stellen der Frage, die den Namen bilden
    spur: int | None                # Mixer-Spur aus der Frage („Spur 3“, „Master“ = 0)
    text: str                       # wie es gesagt wurde


_INDIZES: dict = {}                 # id(plugins) -> (plugins, {Art: NameIndex})


def _plugin_indizes(plugins: dict) -> dict:
    alt = _INDIZES.get(id(plugins))
    if alt is None or alt[0] is not plugins:
        _INDIZES.clear()
        _INDIZES[id(plugins)] = alt = (plugins, {art: names.NameIndex(plugins[art]) for art in ("generator", "effekt")})
    return alt[1]


def _spur(query: str) -> int | None:
    """Die Mixer-Spur, die die Frage nennt („Spur 3“, „Mixerspur 4“, „Insert 2“; „Master“ = 0), sonst None. Nennt sie
    mehrere verschiedene Spuren, None (Rückfrage statt still die erste); „Soundtrack 2“ ist keine Spur (Phase 8, A3-3)."""
    n = _norm(query)
    spuren = {int(z) for z in re.findall(r"\b(?:mixer)?(?:spur|track|insert)\s*(\d+)", n)}
    if re.search(r"\bmaster\b", n):
        spuren.add(0)
    return spuren.pop() if len(spuren) == 1 else None


def _plugin_fund(q: list[str], query: str, plugins: dict, bekannt: dict, einfuegen: bool) -> _PluginFund | None:
    """Der erste, längste Teil der Frage (bis drei Wörter), der sicher ein Plugin-Name ist (names.NameIndex.sicher:
    exakt, Alias oder gleich nach normalisiere, nie unscharf). Ist jedes seiner Wörter auch ein Katalog-Wort („Send“,
    „Limiter“), zählt er nur mit einem Einfüge-Wort („laden“, „rein“)."""
    indizes = _plugin_indizes(plugins)
    for n in (3, 2, 1):
        for i in range(len(q) - n + 1):
            fenster = q[i:i + n]
            if n == 1 and (len(fenster[0]) < 3 or fenster[0].isdigit()):
                continue
            text = " ".join(fenster)
            gefunden = {art: r for art, ix in indizes.items() if (r := ix.sicher(text)) is not None and r.kandidaten}
            if not gefunden or (all(bekannt.get(t) for t in fenster) and not einfuegen):
                continue
            exakt = {r.exact for r in gefunden.values()}
            return _PluginFund(tuple(gefunden), next(iter(exakt)) if len(exakt) == 1 else None,
                               list(dict.fromkeys(k for r in gefunden.values() for k in r.kandidaten)),
                               frozenset(range(i, i + n)), _spur(query), text)
    return None


def search_full(query: str, actions: dict[str, Action], limit: int = 10, plugins: dict | None = None) -> Suchergebnis:
    """Wie search_detail, dazu ein Zweifel (grund, Block 8): kein_treffer; teiltreffer; nur_fuellwoerter; ohne_ziel
    (jedes Wort braucht ein Ziel, suche.braucht_ziel: „kopier das“); schreiber_auf_frage (eine Frage nach einem Zustand,
    der beste Treffer ändert etwas); leser_auf_befehl (ein Schaltwort verlangt eine Handlung, der beste Treffer liest
    nur); leser_ohne_frage (der beste Treffer liest nur, der Satz ist aber keine Frage); ziel_offen (die besten Treffer
    brauchen gleich gut verschiedene Ziele: „mach das leiser“); richtung_offen (die besten Treffer unterscheiden sich
    nur in der Richtung: hoch/runter, rein/raus); wert_ohne_parameter (die Frage nennt eine Zahl, die der beste Treffer
    weder im Namen trägt noch als Parameter nimmt).
    plugins ({"generator": [Namen], "effekt": [Namen]}, names.plugin_cache()): ein Plugin-Name in der Frage führt zu
    plugin.generator_hinzufuegen bzw. plugin.effekt_hinzufuegen, mit plugin (und spur) in werte; Zweifel dann:
    plugin_name_unklar (Oberbegriff, mehrere Namen), plugin_art_offen (Generator und Effekt), plugin_spur_fehlt."""
    treffer, teil, woerter, schalt, lesefrage, frage, fund, traegt, zahl_genannt = _bewertet(query, actions, plugins)
    hits = [a for a, _ in treffer[:limit]]
    werte = {}
    if fund is not None and fund.name is not None:
        werte = {_PLUGIN_ID[art]: {"plugin": fund.name, **({"spur": fund.spur} if art == "effekt" and fund.spur
                                                          is not None else {})} for art in fund.arten}

    def ergebnis(grund: str, text: str = "") -> Suchergebnis:
        return Suchergebnis(hits, teil, text, grund, werte)
    if not treffer:
        return ergebnis("kein_treffer" if woerter is not None else "")
    if teil:
        return ergebnis("teiltreffer")
    if fund is not None and treffer[0][0].id in (GENERATOR, EFFEKT):
        if fund.name is None:
            return ergebnis("plugin_name_unklar", "Mehrdeutig: „%s“ passt auf mehrere Plugins (%s); frag nach, welches "
                            "gemeint ist." % (fund.text, ", ".join(fund.kandidaten[:6])))
        if len(fund.arten) > 1:
            return ergebnis("plugin_art_offen", "Mehrdeutig: „%s“ gibt es als Generator und als Effekt; frag nach, ob "
                            "als neuer Kanal oder auf eine Mixer-Spur." % fund.name)
        if treffer[0][0].id == EFFEKT and fund.spur is None:
            return ergebnis("plugin_spur_fehlt", "Mehrdeutig: auf welche Mixer-Spur soll „%s“? Frag nach." % fund.name)
        # wie unten: ein Wenn-Satz oder eine Zustandsfrage („Hat Spur 3 einen Limiter?“) fügt nichts ohne Rückfrage
        # ein; „Kannst du … laden?“ beginnt nicht mit einem Lesefrage-Verb und bleibt ein Befehl (Phase 8, A3-2)
        if not _suchwissen().bedingung.isdisjoint(_tokens(query)):
            return ergebnis("bedingung", _BEDINGUNG)
        if lesefrage and _tokens(query)[0] in _suchwissen().lese:
            return ergebnis("schreiber_auf_frage", _SCHREIBER_AUF_FRAGE)
        return ergebnis("")
    if woerter is None:             # Tastenkürzel
        return ergebnis("")
    if not _suchwissen().bedingung.isdisjoint(_tokens(query)):
        return ergebnis("bedingung", _BEDINGUNG)
    if not woerter:
        # „Über FL Studio“ besteht nur aus Füllwörtern, ist aber wörtlich das Stichwort (Wortgruppe) eines Eintrags
        q = " %s " % " ".join(_tokens(query))
        gruppe = [a for a in actions.values() for s in a.stichworte
                  if len(ts := _tokens(s)) > 1 and " %s " % " ".join(ts) in q]
        if len(gruppe) == 1:
            return Suchergebnis(gruppe, False, "", "", werte)
        return ergebnis("nur_fuellwoerter", "Mehrdeutig: die Frage besteht nur aus Füllwörtern und nennt keine Funktion.")
    sw = _suchwissen()
    offen = [t for t in woerter if any(_gleich(t, w) for w in (*sw.braucht_ziel, *sw.verben))]
    if offen == woerter and not set(woerter) <= set(schalt):   # nur Verben/Eigenschaften, kein Ziel („stopp“ zählt nicht)
        return ergebnis("ohne_ziel", "Mehrdeutig: „%s“ nennt kein Ziel (was genau?); frag nach, was gemeint ist."
                        % " ".join(offen))
    oben = treffer[0][0]
    if lesefrage and not oben.lesend:
        return ergebnis("schreiber_auf_frage", _SCHREIBER_AUF_FRAGE)
    if schalt and oben.lesend:
        return ergebnis("leser_auf_befehl", "Mehrdeutig: „%s“ verlangt eine Handlung, der beste Treffer liest nur; "
                        "frag nach, was gemeint ist." % " ".join(schalt))
    if oben.lesend and not frage:
        return ergebnis("leser_ohne_frage", "Mehrdeutig: der beste Treffer liest nur, der Satz ist aber keine Frage; "
                        "frag nach, was gemeint ist.")
    gleich = [a for a, p in treffer if p == treffer[0][1]]
    spitze = set().union(*(_ziele(a) for a in gleich))
    if len(spitze) > 1:
        return ergebnis("ziel_offen", "Mehrdeutig: das Ziel ist offen (%s); frag nach, welches gemeint ist."
                        % ", ".join(sorted(ZIEL_NAMEN[z] for z in spitze)))
    ohne_richtung = [tuple(t for t in _tokens(a.id) if t not in _RICHTUNG) for a in gleich
                     if not _RICHTUNG.isdisjoint(_tokens(a.id))]
    if len(ohne_richtung) != len(set(ohne_richtung)):
        return ergebnis("richtung_offen", "Mehrdeutig: die Frage nennt keine Richtung (%s); frag nach, wohin."
                        % ", ".join(a.id for a in gleich[:4]))
    zahlen = _werte(_tokens(query))
    if zahlen and not oben.params and not zahlen <= {x for ws in _felder(oben).values() for x in ws}:
        return ergebnis("wert_ohne_parameter", "Mehrdeutig: die Frage nennt einen Wert (%s), der beste Treffer nimmt "
                        "keinen; frag nach, was gemeint ist." % ", ".join(sorted(zahlen)))
    # Sicherheitstor (Runde 4): ohne Rückfrage nur, wenn genug Signal den Treffer trägt
    if oben.route == "wissen" and not frage:
        return ergebnis("nur_wissen", "Mehrdeutig: das kann ich nicht selbst auslösen, nur nachschlagen (%s); sag "
                        "dem Nutzer das Kürzel und frag, ob etwas anderes gemeint ist." % oben.id)
    if not zahl_genannt and any(p.get("index_von") in (*ZIEL_NAMEN, "slot") and not p.get("optional")
                                for p in oben.params):
        return ergebnis("index_fehlt", "Mehrdeutig: welche Spur, welcher Kanal oder welches Pattern? Die Frage nennt "
                        "keine Nummer; frag nach (oder lies die Namen mit fl_zustand).")
    if not traegt:
        return ergebnis("schwach", "Mehrdeutig: der beste Treffer passt nur schwach (über die Beschreibung, einen "
                        "kurzen Wortanfang oder ein zerlegtes Wort); frag nach, was gemeint ist.")
    return ergebnis("")


class _Bewertung(NamedTuple):
    treffer: list[tuple[Action, int]]     # sortiert wie search_detail
    teil: bool                            # nur Teiltreffer
    woerter: list[str] | None             # benennen eine Funktion (ohne Füll-, Schalt-, Wertwörter neben anderen);
                                          # None bei einem Tastenkürzel
    schalt: list[str]                     # Schaltwörter der Frage
    lesefrage: bool                       # fragt nach einem Zustand: passende Leser stehen vorne
    frage: bool                           # irgendeine Frage (Zustandsfrage, Fragewort oder „?“ am Ende)
    plugin: _PluginFund | None            # ein Plugin-Name in der Frage (nur mit plugins)
    traegt: bool                          # jedes Inhaltswort trifft den besten Treffer stark (Sicherheitstor)
    zahl_genannt: bool                    # die Frage nennt eine Nummer (Ziffer, Zahlwort) oder „Master“


_ZAHLWORT = re.compile(r"(?:ein|eins|zwei|drei|vier|fuenf|sechs|sech|sieben|sieb|acht|neun|zehn|elf|zwoelf|zwanzig"
                       r"|dreissig|vierzig|fuenfzig|sechzig|siebzig|achtzig|neunzig|hundert|tausend|und)+")


def _ist_zahl(t: str) -> bool:
    """Ein Wert, kein Suchwort: Ziffern oder ein Zahlwort („fünfzig“, „einhundertzwanzig“)."""
    return t.isdigit() or _ZAHLWORT.fullmatch(t) is not None


def _werte(ts) -> set[str]:
    """Die Werte der Frage für das Sicherheitstor: Ziffern und Zahlwörter wie Ziffern („sieben“ wie „7“; Block 8,
    Prüfung von Hold-out 4, Regel A), ohne „ein“ und „und“ (meist Artikel und Bindewort)."""
    return {t for t in ts if t.isdigit() or (_ist_zahl(t) and t not in ("ein", "und"))}


def _normalisiert(t: str, vokabular: set[str], bekannt: set[str], sprachen: tuple = ()) -> list[str]:
    """Ein Wort, das selbst nichts trifft: ohne doppelte Buchstaben („Temmpo“), sonst als zwei bekannte Teile
    („Mixerspur“), sonst wie es ist."""
    if t in bekannt or _ist_zahl(t) or any(_passt(t, x) for x in vokabular) or _ersatz(t):
        return [t]
    einfach = re.sub(r"(.)\1+", r"\1", t)
    if einfach != t and einfach in bekannt:          # nur ein bekanntes ganzes Wort („Bass“ wird nie „Bas…“)
        return [einfach]
    return _zerlegt(t, bekannt, sprachen)


def _bewertet(query: str, actions: dict[str, Action], plugins: dict | None = None) -> _Bewertung:
    alle = _tokens(query)
    sw = _suchwissen()
    felder = [(a, _felder(a)) for a in actions.values()]
    vokabular = {x for _, f in felder for ws in f.values() for x in ws}
    listen = {*sw.fuell, *sw.schalt, *sw.werte, *sw.braucht_ziel, *sw.einfuegen, *(de for de, _ in sw.ersatz)}
    deutsch = listen | {x for a, f in felder for n in ("name_de", "menue", "ort") for x in f[n]}
    englisch = {x for a, f in felder for n in ("name_en", "id") for x in f[n]} | {z for _, zs in sw.ersatz for z in zs}
    q, kompositum = [], set()
    for t in alle:
        if t in _MODIFIKATOREN:
            continue
        teile = _normalisiert(t, vokabular, vokabular | listen, (deutsch, englisch))
        if len(teile) > 1:
            kompositum |= set(range(len(q), len(q) + len(teile)))
        q += teile
    k = _kombo(query)
    if k:
        q = []
    einfuegen = any(_gleich(t, w) for t in q for w in sw.einfuegen)
    # Ein Wort des Katalogs, genau so (nicht nur gebeugt ähnlich: „Maximus“ ist nicht „Maximum“)
    bekannt = {t: t in vokabular for t in q}
    fund = _plugin_fund(q, query, plugins, bekannt, einfuegen) if plugins and q else None
    # Laden je Plugin (Task 16): Nennt die Frage ein Plugin sicher, kommen seine Parameter-Einträge für diese eine
    # Suche dazu; der Katalog selbst bleibt ohne sie.
    eigene = actions.plugin_eintraege(fund.name) if fund is not None and fund.name is not None and isinstance(
        actions, Katalog) else {}
    if eigene:
        dazu = [(a, _felder(a)) for a in eigene.values()]
        felder += dazu
        vokabular |= {x for _, f in dazu for ws in f.values() for x in ws}
    # alle Einträge des genannten Plugins (Regler plugin.<slug>.param.<i>, Klicks plugin.<slug>.klick.<element>)
    regler = "plugin.%s." % plugin_slug(fund.name) if fund is not None and fund.name is not None else None
    # Je Wort der Frage einmal alle Feld-Wörter, die es trifft (sonst je Eintrag und Feld neu verglichen: zu langsam):
    # getroffen als Wortanfang, gebeugt oder über das Glossar; genau nur gleich oder über das Glossar (für ids und die
    # daraus gebildeten englischen API-Namen: „finde“ ist nicht „remoteFindEventValue“).
    getroffen, genau = {}, {}
    for t in q:
        ersatz = _ersatz(t)
        genau[t] = {x for x in vokabular if x == t or any(_gleich(z, x) for z in ersatz)}
        getroffen[t] = genau[t] | {x for x in vokabular if _passt(t, x)}
    fragezeichen = query.rstrip().endswith("?")
    erstes = alle[0] if alle else ""
    lesefrage = bool(alle) and sw.kuerzelwort.isdisjoint(alle) and (
        erstes in sw.lese or (erstes in sw.anleitung_wo and not sw.zustand.isdisjoint(alle)) or ("ich" not in alle and (
            (erstes in sw.fragewort and erstes not in sw.anleitung_wo and any(t in sw.lese for t in alle[1:]))
            or (fragezeichen and erstes not in sw.fragewort))))
    frage = lesefrage or fragezeichen or erstes in sw.fragewort
    anleitung = erstes in sw.anleitung and not lesefrage          # „Wo/Wie …?“: Fenster, Kürzel, Wissen gesucht
    fuell = sw.fuell | sw.wo_fuell if erstes in sw.anleitung_wo else sw.fuell
    benennung = any(_gleich(t, w) for t in q for w in sw.benennung)
    # In einem Satz mit „nenn“, „Name“ … ist ein Wort, das im Katalog nichts trifft, der neue Name (ein Wert)
    fuellt = [t in fuell or _ist_zahl(t) or (benennung and not getroffen[t]) for t in q]
    schaltet = [not f and any(_gleich(t, w) for w in sw.schalt) for t, f in zip(q, fuellt)]
    wert = [not f and not s and any(_gleich(t, w) for w in sw.werte) for t, f, s in zip(q, fuellt, schaltet)]
    pflicht = [not (f or s or w) for f, s, w in zip(fuellt, schaltet, wert)]
    if not any(pflicht):          # nur Schalt- oder Wertwörter („stopp“) oder nur Füllwörter („an“): dann gelten sie
        pflicht = [s or w for s, w in zip(schaltet, wert)] if any(schaltet + wert) else [True] * len(q)
    woerter = None if k else [t for t, muss, f in zip(q, pflicht, fuellt) if muss and not f]
    zaehlt = [m or s or w for m, s, w in zip(pflicht, schaltet, wert)]
    schalt = [t for t, s in zip(q, schaltet) if s]
    ganzwort = None
    if k:
        taste = k.rsplit("+", 1)[-1]
        ganzwort = taste if "+" not in k and len(taste) > 1 else None
    praefix = kombo.to_mac("+".join(alle)) + "+" if alle and not q and not k else None   # "Ctrl Alt" -> cmd+opt+
    gedeckt = set().union(*(getroffen[t] for t, z in zip(q, zaehlt) if z))
    gedeckt_genau = set().union(*(genau[t] for t, z in zip(q, zaehlt) if z))
    # Die Wörter des Plugin-Namens (und „Master“ als Spur) treffen die Einfüge-Einträge seiner Art wie ein Name
    virtuell = {} if fund is None else {
        _PLUGIN_ID[art]: fund.woerter | ({i for i, t in enumerate(q) if t == "master"} if art == "effekt" else set())
        for art in fund.arten}

    def idartig(a, name):        # aus der id gebildet: die id selbst, bei api/rec auch der englische Name
        return name == "id" or (a.route in ("api", "rec") and name in ("name_en", "kern_en"))

    def punkte(a, t, f):
        return max((w for name, w in _WEIGHTS
                    if not (genau if idartig(a, name) else getroffen)[t].isdisjoint(f[name])), default=0)

    def ganz(a, f):      # Füllwörter im Namen („zu Marker springen“) brauchen keinen Treffer, wie in der Frage
        return any(any(x not in fuell for x in f[n]) and all(
            x in (gedeckt_genau if idartig(a, n) else gedeckt) for x in f[n] if x not in fuell)
            for n in ("kern_de", "kern_en"))

    def kuerzel(a, f):
        sc = a.shortcut_mac or ""
        if (k and sc == k) or (praefix and sc.startswith(praefix)):
            return _KOMBO_RANG
        return max((w for name, w in _WEIGHTS if ganzwort in f[name]), default=0) if ganzwort else 0
    def alle_pflicht(p):
        return bool(q) and all(w for w, muss in zip(p, pflicht) if muss)
    def namensstellen(a):     # Stellen der Frage, die den Eintrag wie sein Name treffen: der Plugin-Name
        return fund.woerter if regler and a.id.startswith(regler) else virtuell.get(a.id, ())
    scored = []         # (Eintrag, Punkte je Wort, Kürzel-Rang, ganzer Name getroffen)
    for a, f in felder:
        name = namensstellen(a)
        p = [3 if i in name else punkte(a, t, f) if z else 0 for i, (t, z) in enumerate(zip(q, zaehlt))]
        # Der Plugin-Name allein ist kein Regler: Ein Parameter-Eintrag zählt erst, wenn ein Wort daneben seinen
        # Reglernamen trifft (sonst verdrängten die Regler eines Plugins sein Einfügen: „Limiter auf Spur 3“)
        if regler and a.id.startswith(regler) and not any(
                z and i not in name and not getroffen[t].isdisjoint(f["kern_de"]) for i, (t, z) in enumerate(zip(q, zaehlt))):
            continue
        scored.append((a, p, kuerzel(a, f), ganz(a, f)))
    treffer = [(a, sum(p) + x + (_NAME_GANZ if alle_pflicht(p) and g else 0)) for a, p, x, g in scored
               if x or alle_pflicht(p)]
    # Ein Ausschaltwort verlangt das Gegenteil des bloßen Auslösens (das öffnet oder startet meist): bei gleichen Punkten
    # geht ein Treffer vor, der es trägt (Prüfstand 08.11.: „Sound stoppen“ fand zuerst „Sounds“, gleich gut wie
    # „Sound-Ausgabe stoppen“ über den Bonus für den ganzen Namen)
    aus = [i for i, (t, s) in enumerate(zip(q, schaltet)) if s and any(_gleich(t, w) for w in sw.aus)]
    ohne_aus = {a.id for a, p, x, g in scored if aus and not any(p[i] for i in aus)}
    teil = not treffer and bool(q)
    if teil:
        # Kein Eintrag trägt alle Wörter. Ein Pflichtwort, das nur wenige Einträge stark tragen (Name, Menü, id, Kürzel:
        # „Gopher“, „Panic“, „Theme“), benennt die Funktion; Allerweltswörter („Plugin“, „öffnen“, „alle“) tun das
        # nicht. Einträge mit einem solchen Wort stehen vorne, danach zählt wie sonst ein ganz getroffener Name
        # („unbenutzte Kanäle auswählen“ neben englischen Wörtern derselben Frage). Prüfrunde Alltagssprache, Runde 1.
        # Je weniger Einträge das Wort tragen, desto mehr zählt es („Panic“ in einem Eintrag vor „off“ in vieren).
        haeufig = [sum(1 for _, p, _, _ in scored if p[i] >= 2) if muss else 0 for i, muss in enumerate(pflicht)]
        selten = {i: _SELTEN + 1 - n for i, n in enumerate(haeufig) if 0 < n <= _SELTEN}
        treffer = [(a, sum(p) + _SELTEN_RANG * sum(w for i, w in selten.items() if p[i] >= 2)
                    + (_NAME_GANZ if g else 0))
                   for a, p, x, g in scored if any(w for w, muss in zip(p, pflicht) if muss)]
    if teil and not treffer:      # kein Pflichtwort trifft: Schalt- und Wertwörter tragen einen Teiltreffer („stopp …“)
        treffer = [(a, sum(p)) for a, p, x, g in scored if any(p)]
    # Nennt die Frage Zahlen (Werte), rücken Treffer, die sie sicher nicht nehmen (keine Parameter, Zahl nicht im
    # Namen), nach hinten
    zahlen = _werte(alle)

    # API ohne Stub (ungeprüft) ohne Parameter: Parameter unbekannt, nicht keine. FPT-Befehle behalten ihren Rang auch, wenn sie gemessen sind
    # (fpt.f9): Eine Frage mit Zahl bekommt die Rückfrage wert_ohne_parameter, statt zu einem schwächeren Treffer mit Parametern zu rutschen.
    def nimmt_keine(a):
        return (bool(zahlen) and not a.params and not (a.route == "api" and (a.ungeprueft or a.id.startswith("fpt.")))
                and not zahlen <= {x for ws in _felder(a).values() for x in ws})
    # Klick-Einträge sind die letzte Wahl (Ruling 16.11., Suchrangfolge): Trägt ein API-, Menü- oder Tasten-Eintrag
    # (auch rec) den ganzen Namen, den die Frage sagt, oder ihr Kürzel, steht jeder Klick-Eintrag hinter allen Treffern
    # dieser Wege. Passt kein solcher Eintrag ganz, zählen die Punkte wie bisher („Pattern in die Playlist legen“).
    passend = any(((alle_pflicht(p) and g) or x >= _KOMBO_RANG) and a.route in ("api", "menubar", "keys", "rec")
                  for a, p, x, g in scored if x or alle_pflicht(p))
    # Zustandsfrage: passende Leser vorne; Wo/Wie-Frage: Leser hinten; Befehl: ausführbare Treffer vor Wissen
    # Wie-Frage: bei gleichen Punkten Wissen (das Kürzel) vor Schreibern
    treffer.sort(key=lambda x: (lesefrage and not x[0].lesend, anleitung and x[0].lesend,
                                not frage and x[0].route == "wissen", nimmt_keine(x[0]),
                                passend and x[0].route == "clicks", -x[1], x[0].id in ohne_aus,
                                anleitung and x[0].route != "wissen", x[0].lesend,
                                _ROUTE_RANG.get(x[0].route, 1), len(x[0].id), x[0].id))
    # Sicherheitstor: jedes Inhaltswort muss den besten Treffer stark treffen (Name, Menü, id, Kürzel, Glossar; nicht
    # nur Beschreibung oder Ort, nicht nur ein kurzer Wortanfang, kein Teil eines zerlegten Worts)
    stark = {t: genau[t] | {x for x in getroffen[t] if _stamm(t, x) or (x.startswith(t) and len(t) >= 4
                                                                        and len(x) - len(t) <= 4)} for t in q}
    traegt = True
    if treffer and woerter:
        oben = treffer[0][0]
        f = _felder(oben)
        arten = {p.get("index_von") for p in oben.params}
        for i, (t, muss, fu) in enumerate(zip(q, pflicht, fuellt)):
            if not muss or fu or i in namensstellen(oben):
                continue
            if any(_gleich(t, w) for art in arten for w in sw.zielwort.get(art, ())):   # nennt das Ziel des Treffers
                continue
            if i in kompositum or not any(not (genau if idartig(oben, n) else stark)[t].isdisjoint(f[n])
                                          for n in _STARKE_FELDER):
                traegt = False
    # Ziel-Nummer nur direkt hinter einem Zielwort („Kanal 3“, „Spur vier“); ein Wert („auf 50 Prozent“) oder ein Teil
    # des neuen Namens („Strophe 2“) nennt kein Ziel (Phase 8, A3-4)
    ziel = {w for ws in sw.zielwort.values() for w in ws}
    zahl_genannt = "master" in alle or any(
        i > 0 and (t.isdigit() or (_ist_zahl(t) and t not in ("ein", "und"))) and any(_gleich(alle[i - 1], w) for w in ziel)
        for i, t in enumerate(alle))
    return _Bewertung(treffer, teil and bool(treffer), woerter, schalt, lesefrage and woerter is not None, frage, fund,
                      traegt, zahl_genannt)


def search(query: str, actions: dict[str, Action], limit: int = 10) -> list[Action]:
    """Alle Wörter der Anfrage (ohne kurze Füllwörter) müssen irgendwo vorkommen (sonst: mindestens eines).
    Rang: Trefferpunkte, dann Schreiber vor Lesern, api vor anderen Wegen, kürzere id, id."""
    return search_detail(query, actions, limit)[0]
