"""Plugins per Name einfügen (Task 10b): den Menüpunkt unter „Hinzufügen (A)“ drücken, warten, bis FL das Plugin
geladen hat, und seinen Namen aus FL zurücklesen (Gegenprüfung).

Teil der menubar-Route (Katalog-Eintrag mit ziel {"einfuegen": "generator"|"effekt"}, data/catalog/hand.json); läuft
auf dem Mac. Die FL-Verbindung des Satzes und die Frist (executor.EINFUEGEN_MAX) reicht der Ausführer herein. Der Name
ist schon exakt aufgelöst; den Menüpfad gibt names.pfad_fuer (aus FLs Menüleiste eingelesen).

- Generator: channels.channelCount(True) = n vor dem Druck. Ist Kanal n da, entscheidet channels.getChannelType(n, True):
  - Plugin-Kanal (CT_GenPlug 2, CT_Hybrid 1): warten, bis plugins.isValid(n, -1, True) gilt, dann
    plugins.getPluginName(n, -1, False, True) mit dem gedrückten Namen vergleichen.
  - sonst (zweimal gleich gelesen): fertig, ohne isValid und ohne Vergleich; FL benennt diese Kanäle selbst, der
    Menüpfad war exakt. Ergebnis-Name = channels.getChannelName(n, True). Live (FL 26.1.3, "Claude Test" mit einem
    Kanal „Sampler“; jeweils eingefügt und per Undo zurück, Verlauf-Delta 1):
      Sampler › Sampler                Typ 0 (CT_Sampler)    isValid 0  Kanalname „Sampler #2“
      Misc › Layer                     Typ 3 (CT_Layer)      isValid 0  Kanalname „Layer“
      Misc › Audio Clip                Typ 4 (CT_AudioClip)  isValid 0  Kanalname „Audio Clip“
      Misc › Automation Clip           Typ 5 (CT_AutoClip)   isValid 0  Kanalname „Automation Clip“
      Synth classic › Transistor Bass  Typ 2 (CT_GenPlug)    isValid 1  schon bei der ersten Antwort mit neuem Kanal
  Live hängt FL einen Generator immer ans Ende an, auch wenn ein früherer Kanal ausgewählt ist (Probe Task 10b).
- Effekt: mixer.trackCount() prüft die Spur; ihre Slots (Zahl aus state.slot_zahlen: ab FL 26.2 mixer.getSlotCount,
  bis zu 25, sonst 10; mixer.isTrackPluginValid, braucht keine aktive Spur) gehen in einem Batch. Ohne freien Slot
  wird nichts gesetzt und nicht gedrückt; sonst mixer.setActiveTrack(spur), Druck,
  warten, bis einer der freien Slots gültig ist (live: der erste), dann plugins.getPluginName(spur, slot).
- Name: passt getPluginName mit userName False ODER True (Fremd-Plugins führen intern oft einen anderen Namen als im
  Menü), ohne Groß- und Kleinschreibung oder über einen Alias mit einem Ziel (FL nennt live „SimSynth“ „SimSynth
  Live“). Sonst AussenGelaufen („Eingefügt wurde „X“ statt „Y“.“, X gekürzt wie Namen aus FL in executor._daten): der
  Schritt zählt als ausgeführt, sein Verlaufs-Eintrag gehört zum Satz, fl_rueckgaengig nimmt ihn mit zurück.
- Frist: nach dem Druck heissen FL-Stille (Hauptthread lädt das Plugin, Bridge-Timeout 2 s) und langsame Antworten
  „noch nicht“; eine verspätete Antwort verwirft die Brücke an ihrer Anfrage-id. Ist nach der Frist nichts fertig:
  AussenUnfertig („… ist noch nicht fertig geladen …“); der Ausführer bucht den Eintrag mit unsicherem Ende.
Signaturen gegen die API-44-Stubs (fl-studio-api-stubs 37.0.1) geprüft: channels.channelCount(globalCount=False),
channels.getChannelType(index, useGlobalIndex=False), channels.getChannelName(index, useGlobalIndex=False),
plugins.isValid(index, slotIndex=-1, useGlobalIndex=False), plugins.getPluginName(index, slotIndex=-1,
userName=False, useGlobalIndex=False), mixer.trackCount(), mixer.setActiveTrack(index),
mixer.isTrackPluginValid(index, plugIndex).
"""

import time

from fl_mcp import flconst, names, state
from fl_mcp.bridge import FLCallError, FLDialogOffen, FLNotReachable
from fl_mcp.routes import AussenFehler, AussenGelaufen, AussenUnfertig, menubar

TAKT = 0.05     # s zwischen zwei Abfragen beim Warten (länger statt mehr Anfragen: bridge.DROSSEL_BYTES_JE_S)
KURZ = 64       # Namen aus FL in Meldungen gekürzt wie in executor._daten / state._name
_LISTE = {"generator": "Generatoren", "effekt": "Effekte"}
_PLUGIN_TYPEN: set | None = None


def _plugin_typen() -> set:
    """Kanal-Typen mit Plugin (CT_GenPlug, CT_Hybrid aus FLs midi.py)."""
    global _PLUGIN_TYPEN
    if _PLUGIN_TYPEN is None:
        c = flconst.load()
        _PLUGIN_TYPEN = {c["CT_GenPlug"], c["CT_Hybrid"]}
    return _PLUGIN_TYPEN


def _spur(params: dict) -> int:
    spur = params.get("spur")
    if type(spur) is not int:
        raise AussenFehler("Der Parameter „spur“ muss eine ganze Zahl sein.")
    return spur


def pfad(action, params: dict) -> list[str]:
    """Der Menüpfad zum Plugin params["plugin"] (exakter Name) aus der eingelesenen Menüleiste."""
    art = action.ziel["einfuegen"]
    p = names.pfad_fuer(art, params.get("plugin"))
    if p is None and art == "effekt" and names.ohne_effekte():
        raise AussenFehler(names.EFFEKT_LEER)
    if p is None:
        raise AussenFehler("„%s“ steht nicht in FLs Liste der %s (Menü „%s“)."
                           % (params.get("plugin"), _LISTE.get(art, art), names.MENUE_HINZUFUEGEN))
    return p


def vorab(action, params: dict) -> list[str]:
    """Für menubar.vorab, bevor der Satz etwas an FL schickt: der Menüpfad und beim Effekt die Spur, soweit das ohne
    FL geht (ganze Zahl ab 0; die Obergrenze prüft der Schritt selbst gegen mixer.trackCount)."""
    if action.ziel["einfuegen"] == "effekt" and _spur(params) < 0:
        raise AussenFehler("Spur %d gibt es in FL nicht." % params["spur"])
    return pfad(action, params)


def _kurz(name) -> str:
    return str(name)[:KURZ]


def _vorher(lesen):
    """Lesen vor dem Druck: ein FL-Fehler beendet den Schritt, bevor etwas eingefügt ist; FL stumm geht als
    FLNotReachable an den Ausführer (noch nichts gedrückt)."""
    try:
        return lesen()
    except FLCallError as e:
        raise AussenFehler("FL meldet einen Fehler: %s" % e.err)


def _unfertig(name: str) -> AussenUnfertig:
    return AussenUnfertig("„%s“ ist noch nicht fertig geladen; es kann noch erscheinen. Bitte in FL nachsehen; "
                          "Rückgängig fragt vorher nach." % _kurz(name))


def _im_dialog(name: str, e: FLDialogOffen) -> AussenUnfertig:
    """Nach dem Druck ging in FL ein Dialog auf (die Wache der Brücke sah ihn): Warten bringt nichts, nachsehen darf ich nicht."""
    return AussenUnfertig("„%s“ ist ausgelöst, aber ob es fertig eingefügt ist, kann ich nicht nachsehen. %s Rückgängig fragt vorher "
                          "nach." % (_kurz(name), e))


def _warte(pruefen, ende: float, name: str):
    """Fragt pruefen() ab, bis es nicht None liefert. FL-Fehler (der neue Index ist noch nicht da) und FL-Stille (FL
    lädt) zählen als „noch nicht“; nach ende: AussenUnfertig. Ein offener Dialog beendet das Warten sofort."""
    while True:
        try:
            wert = pruefen()
        except FLDialogOffen as e:
            raise _im_dialog(name, e) from None
        except (FLCallError, FLNotReachable):
            wert = None
        if wert is not None:
            return wert
        if time.monotonic() >= ende:
            raise _unfertig(name)
        time.sleep(TAKT)


def _nachher(lesen, name: str, ende: float, ergebnis: dict):
    """Lesen, wenn das Eingefügte da ist: FL stumm bis ende heisst „noch nicht fertig“; ein FL-Fehler lässt den
    Schritt als ausgeführt zählen; ein offener Dialog beendet das Warten sofort."""
    while True:
        try:
            return lesen()
        except FLDialogOffen as e:
            raise _im_dialog(name, e) from None
        except FLNotReachable:
            if time.monotonic() >= ende:
                raise _unfertig(name)
            time.sleep(TAKT)
        except FLCallError as e:
            raise AussenGelaufen("„%s“ ist eingefügt, aber FL meldet beim Zurücklesen einen Fehler: %s"
                                 % (_kurz(name), e.err), ergebnis)


def _vor_dem_druck(effekt: bool) -> dict:
    """Was das Zurücklesen aus Dateien braucht, vor dem Druck: die Aliase (data/aliases.json, Schlüssel klein) und beim
    Generator die Kanal-Typen (midi.py). Ein Fehler danach hieße für den Ausführer „nichts ausgeführt“, obwohl das
    Plugin schon eingefügt wäre; hier ist noch nichts gedrückt (Phase 8, A3-6)."""
    try:
        aliase = {k.casefold(): v for k, v in names.lade_aliases().items()}
        if not effekt:
            _plugin_typen()
    except Exception as e:
        raise AussenFehler("Einfügen geht gerade nicht: eine Datei des Servers ist nicht lesbar (%s: %s). Nichts "
                           "eingefügt." % (type(e).__name__, _kurz(e))) from None
    return aliase


def _passt(gelesen, name: str, aliase: dict) -> bool:
    """FLs Name passt zum gedrückten: gleich ohne Groß- und Kleinschreibung (live „PLUCKED!“, „Fruit kick“), oder
    ein Alias mit genau einem Ziel (aliase: data/aliases.json, Schlüssel klein) zeigt von ihm auf name (live „SimSynth
    Live“); nie ein Oberbegriff."""
    a, n = str(gelesen).strip().casefold(), name.strip().casefold()
    ziel = aliase.get(a)
    return a == n or (isinstance(ziel, str) and ziel.casefold() == n)


def _plugin_name(lesen, name: str, ende: float, ergebnis: dict, aliase: dict) -> str:
    """Der Plugin-Name aus FL, der zu name passt (userName False, sonst True); sonst AussenGelaufen mit Einzelheiten."""
    gelesen = _nachher(lambda: lesen(False), name, ende, ergebnis)
    if _passt(gelesen, name, aliase):
        return gelesen
    nutzer = _nachher(lambda: lesen(True), name, ende, ergebnis)
    if _passt(nutzer, name, aliase):
        return nutzer
    raise AussenGelaufen("Eingefügt wurde „%s“ statt „%s“." % (_kurz(gelesen), _kurz(name)),
                         {**ergebnis, "name": gelesen})


def _generator(bridge, pfad: list[str], name: str, frist: float, aliase: dict) -> dict:
    n = _vorher(lambda: bridge.call("channels.channelCount", True))
    menubar.press_menu(pfad)
    ende = time.monotonic() + frist
    typen = []          # Kanal-Typ je Abfrage, seit Kanal n da ist

    def fertig():
        if bridge.call("channels.channelCount", True) <= n:
            return None
        typen.append(bridge.call("channels.getChannelType", n, True))
        if typen[-1] not in _plugin_typen():      # kein Plugin: fertig, wenn der Typ zweimal gleich gelesen ist
            return "kanal" if typen[-2:] == [typen[-1]] * 2 else None
        return "plugin" if bridge.call("plugins.isValid", n, -1, True) else None
    if _warte(fertig, ende, name) == "kanal":
        return {"kanal": n, "name": _nachher(lambda: bridge.call("channels.getChannelName", n, True), name, ende,
                                             {"kanal": n})}
    gelesen = _plugin_name(lambda nutzer: bridge.call("plugins.getPluginName", n, -1, nutzer, True), name, ende,
                           {"kanal": n}, aliase)
    return {"kanal": n, "name": gelesen}


def _effekt(bridge, pfad: list[str], name: str, spur: int, frist: float, aliase: dict | None = None) -> dict:
    if aliase is None:      # ohne einfuegen() (Slot ersetzen in routes/clicks): ebenso vor dem Druck
        aliase = _vor_dem_druck(True)
    anzahl = _vorher(lambda: bridge.call("mixer.trackCount"))
    if not 0 <= spur < anzahl:
        raise AussenFehler("Spur %d gibt es in FL nicht (Spuren 0 bis %d)." % (spur, anzahl - 1))
    zahl = _vorher(lambda: state.slot_zahlen(bridge, [spur]))[0]
    slots = [{"fn": "mixer.isTrackPluginValid", "args": [spur, s]} for s in range(zahl)]
    belegt = _vorher(lambda: bridge.batch(slots))
    frei = [s for s in range(zahl) if not belegt[s]]
    if not frei:                     # nichts setzen: die aktive Spur bleibt, wie sie war
        raise AussenFehler("Spur %d hat keinen freien Effekt-Slot." % spur)
    _vorher(lambda: bridge.call("mixer.setActiveTrack", spur))
    menubar.press_menu(pfad)
    ende = time.monotonic() + frist

    def neuer_slot():
        jetzt = bridge.batch([slots[s] for s in frei])
        return next((s for s, an in zip(frei, jetzt) if an), None)
    slot = _warte(neuer_slot, ende, name)
    gelesen = _plugin_name(lambda nutzer: bridge.call("plugins.getPluginName", spur, slot, *([True] if nutzer else [])),
                           name, ende, {"spur": spur, "slot": slot}, aliase)
    return {"spur": spur, "slot": slot, "name": gelesen}


def einfuegen(action, params: dict, bridge, frist: float) -> dict:
    """Fügt das Plugin params["plugin"] (exakter FL-Name) ein; bridge und frist (s nach dem Druck) gibt der Ausführer.
    Ergebnis {"kanal", "name"} bzw. {"spur", "slot", "name"}; name ist der aus FL zurückgelesene."""
    if bridge is None or frist is None:
        raise AussenFehler("Einfügen braucht die FL-Verbindung und die Frist des Satzes (vom Ausführer).")
    weg = pfad(action, params)
    effekt = action.ziel["einfuegen"] == "effekt"
    aliase = _vor_dem_druck(effekt)
    if effekt:
        return _effekt(bridge, weg, params["plugin"], _spur(params), frist, aliase)
    return _generator(bridge, weg, params["plugin"], frist, aliase)
