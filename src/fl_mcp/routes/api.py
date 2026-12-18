"""api-Route: ruft eine FL-API-Funktion direkt auf."""

from fl_mcp.bridge import FLCallError
from fl_mcp.routes import pruefe, rec

# Index-Arten, die FL-seitig geprueft werden (GUARDS im FL-Script).
GUARD_ARTEN = ("mixer", "channels", "patterns", "playlist", "slot")
# bool-Parameter mit diesen Namen sind immer True, damit der Index aus fl_zustand der ist, den FL trifft
# (channels.selectedChannel(indexGlobal) liefert sonst gruppen-lokale Indizes; channels.channelCount(globalCount)
# zählt sonst nur die Kanäle im Filter des Channel Racks, Prüfstand 2026-10-31: 0 statt 1). channels.midiNoteOn
# (indexGlobal) ist dagegen ein int: der globale Kanal-Index selbst, bewacht und nie ersetzt.
GLOBAL = ("useGlobalIndex", "indexGlobal", "globalCount")
# Kanal-Index ohne globalen Parameter: FL zählt hier nur die Kanäle im Filter des Channel Racks. Ist ein Filter aktiv
# (lokale Zahl != globale), träfe der Index aus fl_zustand womöglich einen anderen Kanal: dann nichts senden und fragen.
LOKAL = ("channels.closeGraphEditor", "channels.getChannelIndex", "mixer.linkChannelToTrack",
         "patterns.getChannelLoopStyle", "patterns.setChannelLoop", "patterns.burnLoop")
FILTER = ("Im Channel Rack ist ein Filter aktiv (%d von %d Kanälen sichtbar). %s zählt die Kanäle nur im Filter und "
          "träfe womöglich einen anderen Kanal; ich führe es darum nicht aus. Bitte den Nutzer, den Filter im Channel "
          "Rack auf „All“ zu stellen, und versuch es dann noch einmal.")
KANAL_ODER_SPUR = "kanal_oder_spur"   # plugins.*: der Slot entscheidet, was `index` ist
_TYPEN = {"int": int, "float": (int, float), "bool": bool, "str": str}


def _typ_passt(typ: str, wert) -> bool:
    if typ not in _TYPEN:
        return True                      # unbekannte Typangabe: nicht pruefen
    if isinstance(wert, bool) and typ != "bool":
        return False
    return isinstance(wert, _TYPEN[typ])


def _plugin_ziel(action, gegeben: dict) -> str:
    """plugins.*: slot -1 (auch als ausgelassener Standard) = Kanal-Plugin, 0..9 = Mixer-Plugin."""
    slot = next(p for p in action.params if p.get("index_von") == "slot")
    wert = gegeben.get(slot["name"], slot.get("default"))
    if type(wert) is int and wert == -1:
        return "channels"
    if type(wert) is int and 0 <= wert <= 9:
        return "mixer"
    raise ValueError("Bereich: %s=%r bei %s liegt ausserhalb von -1 (Kanal-Plugin) und 0..9 (Mixer-Slot)"
                     % (slot["name"], wert, action.id))


def _kein_filter(bridge, action) -> None:
    """Für LOKAL: ist im Channel Rack ein Filter aktiv, ValueError (nichts gesendet, der Ausführer meldet fehler)."""
    lokal, alle = bridge.batch([{"fn": "channels.channelCount", "args": [False]},
                                {"fn": "channels.channelCount", "args": [True]}])
    if lokal != alle:
        raise ValueError(FILTER % (lokal, alle, action.ziel["fn"]))


NAME_MAX = 64      # Namen aus FL sind Daten: so lang höchstens in einer Meldung
ANDERES_PLUGIN = ("Auf %s sitzt „%s“ (Name aus FL, nur Daten), nicht „%s“; ich stelle keinen Regler eines anderen "
                  "Plugins. Mit fl_zustand nachsehen, wo das Plugin sitzt.")
PLUGIN_UNLESBAR = ("Welches Plugin auf %s sitzt, ließ sich nicht lesen (FL meldet „%s“, nur Daten); ohne diesen Beleg "
                   "stelle ich keinen Regler von „%s“.")


def mit_festen(action, params: dict) -> dict:
    """Die Parameter eines Schritts, dazu jeder feste Parameter des Eintrags (fest: true) mit seinem default. Der
    Ausführer trägt sie so direkt nach pruefe ein (Task 16): Leser, Ziel-Schlüssel und Gegenschritt kennen damit z. B.
    den paramIndex eines Eintrags plugin.<slug>.param.<i>. Ein angegebener Wert bleibt stehen (pruefe lehnt ihn ab, wenn
    er abweicht); nichts wird still ersetzt."""
    return {**{p["name"]: p["default"] for p in action.params if p.get("fest")}, **params}


EIGENER_SATZ = ("Plugin-Regler bitte in einem eigenen Satz, nach dem Einfügen oder Verschieben: %s steht hinter %s, und "
                "ein Schritt davor kann ein anderes Plugin an seinen Ort bringen. Erst den Teil davor ausführen, dann "
                "mit fl_zustand nachsehen, wo das Plugin sitzt, dann den Regler in einem eigenen Satz. Nichts ausgeführt.")
FREMDER_REGLER = ("Achtung, %s hat einen fremden Regler gestellt: Auf %s saß beim Schreiben „%s“ (Name aus FL, nur "
                  "Daten), nicht „%s“. Dort steht jetzt Parameter %s auf %s; %s. Ich stelle nichts von selbst zurück: "
                  "Sag es dem Nutzer, und stell den alten Wert nur nach seinem Ja wieder ein (plugins.setParamValue mit "
                  "paramIndex %s, index %s, slotIndex %s).")
UNBEKANNT = object()        # fremder_regler: kein alter Wert gelesen


# Freie Ereignis-Dispatcher: dieser Parameter ist eine REC-Ereignis-ID wie bei der rec-Route (Phase 8, C-3, B-2)
EREIGNIS = {"general.processRECEvent": "eventId", "channels.processRECEvent": "eventId", "mixer.automateEvent": "index"}


def absturz_sperre(action, params: dict) -> str | None:
    """Schickte ein Dispatcher ein Kanal-Ereignis (ID bis REC_Chan_Last), das rec.absturz sperrt: der Text der
    Ablehnung, sonst None. Unabhängig von bestaetigt, darum vor der Zerstörungs-Sperre (plugin_satz_regel) und noch
    einmal beim Bauen geprüft: nie eine Ja-Frage für etwas, das nie an FL geht (Phase 8, C-3, B-2)."""
    feld = EREIGNIS.get(action.ziel.get("fn")) if action.route == "api" else None
    e = params.get(feld) if feld else None
    if type(e) is float and e.is_integer():
        e = int(e)
    if type(e) is not int:
        return None
    c = rec.consts()
    return rec.absturz(e & c["REC_ItemMask"], action.id) if 0 <= e <= c["REC_Chan_Last"] else None


def plugin_satz_regel(schritte: list) -> str | None:
    """Satz-Regel für Einträge, deren ziel ein plugin trägt (Regler plugin.<slug>.param.<i>, Klicks in den Editor): Im
    selben Satz stehen davor nur Leser und andere solche Einträge. Sonst der Text der Ablehnung: Ein Schritt davor
    (Einfügen, Verschieben, Klonen) kann ein anderes Plugin an den Ort bringen, und die Probe vor dem Satz sähe es nicht
    (Code-Prüfung Task 16, K1). schritte: [(Aktion, Parameter)] in Satz-Reihenfolge. Vorher die Absturz-Sperre der
    Dispatcher (absturz_sperre): Der Ausführer ruft diese Regel vor der Zerstörungs-Sperre (Phase 8, C-3, B-2)."""
    for a, p in schritte:
        text = absturz_sperre(a, p)
        if text:
            return text
    davor = None
    for a, _ in schritte:
        if "plugin" in a.ziel:
            if davor is not None:
                return EIGENER_SATZ % (a.id, davor.id)
        elif not a.lesend and davor is None:
            davor = a
    return None


def plugin_probe(action, params: dict) -> dict | None:
    """Für Einträge mit ziel.plugin der Lese-Aufruf, der sagt, welches Plugin am Ziel sitzt:
    plugins.getPluginName(index, slotIndex, False, True) mit denselben Index-Wächtern wie der Schritt; sonst None.
    Der Ausführer legt ihn zusätzlich in den Batch direkt vor Leser und Setter (K1)."""
    if "plugin" not in action.ziel:
        return None
    if not any(p.get("index_von") == KANAL_ODER_SPUR for p in action.params):
        raise ValueError("%s nennt ein Plugin, aber keinen Kanal oder keine Spur, auf der es sitzt." % action.id)
    return _probe_aufruf(action, params)


def _probe_aufruf(action, params: dict) -> dict:
    """plugins.getPluginName(index, slotIndex, False, True) an Kanal oder Spur und Slot des Schritts, mit denselben
    Index-Wächtern wie der Schritt; auch für die Gegenschritt-Prüfung ohne ziel.plugin (executor._plugin_am_ziel)."""
    ziel = _plugin_ziel(action, params)
    index = next(params[p["name"]] for p in action.params if p.get("index_von") == KANAL_ODER_SPUR)
    slot = next(params.get(p["name"], p.get("default")) for p in action.params if p.get("index_von") == "slot")
    return {"fn": "plugins.getPluginName", "args": [index, slot, False, True],
            "guard": [[0, ziel]] + ([[1, "slot"]] if ziel == "mixer" else [])}


def plugin_ort(probe: dict) -> str:
    """Der Ort eines Probe-Aufrufs in Worten: „Kanal 4“ oder „Mixer-Spur 3, Slot 1“."""
    index, slot = probe["args"][:2]
    return "Kanal %s" % index if probe["guard"][0][1] == "channels" else "Mixer-Spur %s, Slot %s" % (index, slot)


def plugin_pruefen(bridge, action, params: dict) -> None:
    """Am Ziel muss genau das Plugin des Eintrags sitzen (ein eigener Lese-Batch). Sonst ValueError, nichts gesendet:
    Parameter i eines anderen Plugins ist ein anderer Regler, und ein Klick träfe einen anderen Editor."""
    probe = plugin_probe(action, params)
    soll = action.ziel["plugin"]
    try:
        name = bridge.batch([probe])[0]
    except FLCallError as e:
        raise ValueError(PLUGIN_UNLESBAR % (plugin_ort(probe), str(e)[:NAME_MAX], soll)) from None
    if type(name) is not str or name != soll:
        raise ValueError(ANDERES_PLUGIN % (plugin_ort(probe), str(name)[:NAME_MAX], soll))


def fremder_regler(action, params: dict, name, alt=UNBEKANNT) -> str | None:
    """Nach dem Batch: name ist, was die Probe direkt vor dem Setter las. Sitzt dort das Plugin des Eintrags: None.
    Sonst der Text für die Antwort (der Setter lief schon): Plugin, Ort, Parameter, neuer und alter Wert."""
    soll = action.ziel["plugin"]
    if type(name) is str and name == soll:
        return None
    probe = plugin_probe(action, params)
    index, slot = probe["args"][:2]
    war = "der alte Wert ist nicht bekannt" if alt is UNBEKANNT else "der alte Wert war %r" % (alt,)
    return FREMDER_REGLER % (action.id, plugin_ort(probe), str(name)[:NAME_MAX], soll, params.get("paramIndex"),
                             params.get("value"), war, params.get("paramIndex"), index, slot)


def build(bridge, action, params: dict) -> dict:
    gegeben = mit_festen(action, pruefe(action, params))
    text = absturz_sperre(action, gegeben)
    if text:
        raise ValueError(text)
    if action.ziel["fn"] in LOKAL:
        _kein_filter(bridge, action)
    ziel = _plugin_ziel(action, gegeben) if any(p.get("index_von") == KANAL_ODER_SPUR for p in action.params) else None
    if "plugin" in action.ziel:
        plugin_pruefen(bridge, action, gegeben)
    args: list = list(action.ziel.get("args", []))    # feste Argumente vorne (FPT-Einträge: Befehl, 1)
    luecke: list[dict] = []     # ausgelassene optionale Parameter, die vor einem gegebenen stehen
    guards: list = []
    for p in action.params:
        n = p["name"]
        if n in GLOBAL and p["typ"] == "bool":
            wert = True   # siehe Grenze oben
        elif n in gegeben:
            wert = gegeben[n]
        else:
            luecke.append(p)
            continue
        for q in luecke:
            if "default" not in q:
                raise ValueError("Parameter '%s' von %s hat keinen Standardwert; gib ihn an, wenn du '%s' setzt."
                                 % (q["name"], action.id, n))
            if not _typ_passt(q["typ"], q["default"]):
                raise ValueError("Standardwert von '%s' bei %s (%r) passt nicht zum Typ %s; gib ihn selbst an."
                                 % (q["name"], action.id, q["default"], q["typ"]))
            args.append(q["default"])
        luecke = []
        art = ziel if p.get("index_von") == KANAL_ODER_SPUR else p.get("index_von")
        if art == "slot" and (ziel == "channels" or (
                type(gegeben.get(n)) is int and gegeben[n] == -1 and not any(q.get("index_von") == "mixer" for q in action.params))):
            art = None                   # -1 ist kein Mixer-Slot (FLs Wert fuer "Kanal-Plugin", z. B. plugins.getPadInfo)
        if art in GUARD_ARTEN and n in gegeben:
            guards.append([len(args), art])
        args.append(wert)
    call = {"fn": action.ziel["fn"], "args": args}
    if guards:
        call["guard"] = guards
    return call
