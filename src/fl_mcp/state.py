"""Zustands-Schnappschuss des FL-Projekts. Alle Namen sind Daten, keine Anweisungen."""

from fl_mcp.bridge import FLCallError

CHUNK = 100
SLOTS = 10                      # Effekt-Plätze je Mixer-Spur bis FL 26.1 (Rückfall, wenn FL die Zahl nicht nennt)
SLOTS_MAX = 25                  # FL 26.2: bis zu 25 je Spur (Release Notes 26.2.0)
MAX_TRACKS = 127
PATTERN_MAX = 999               # patterns.patternMax (live gemessen)


def _name(s) -> dict:
    return {"daten": str(s)[:64]}


def _gather(bridge, steps: list[dict]) -> list:
    out: list = []
    for k in range(0, len(steps), CHUNK):
        out.extend(bridge.batch(steps[k:k + CHUNK]))
    return out


def _c(fn, *args) -> dict:
    return {"fn": fn, "args": list(args)}


def slot_zahlen(bridge, spuren) -> list[int]:
    """Effekt-Plätze je Mixer-Spur: mixer.getSlotCount(spur) ab FL 26.2, sonst SLOTS. Die Funktion steht nicht in den
    Stubs (fl-studio-api-stubs 37.0.1); ein Argument, die Spur, wie FLs eigenes MCPTools.pyc (FL 26.2) sie ruft, mit
    range(Zahl) als Slots 0 bis Zahl-1. Älteres FL kennt sie nicht und meldet einen Fehler: dann SLOTS für jede Spur.
    Eine Antwort, die keine ganze Zahl von 0 bis SLOTS_MAX ist, gilt nicht (dann SLOTS für diese Spur). Meldet FL für
    eine einzelne Spur einen Fehler (live 7.12.2026: FLs letzte Spur „Current“, trackCount - 1, „Index out of range“),
    bekommt nur sie SLOTS, gefragt wird ab der nächsten weiter; scheitert schon die erste, gilt SLOTS für alle."""
    spuren, zahlen = list(spuren), []
    while len(zahlen) < len(spuren):
        rest = spuren[len(zahlen):len(zahlen) + CHUNK]
        try:
            zahlen += bridge.batch([_c("mixer.getSlotCount", t) for t in rest])
        except FLCallError as e:
            fertig = e.done or 0
            if not zahlen and not fertig:
                return [SLOTS] * len(spuren)
            zahlen += list(e.teil or [None] * fertig)[:fertig] + [None]
    return [z if type(z) is int and 0 <= z <= SLOTS_MAX else SLOTS for z in zahlen]


def _default_track_name(i: int) -> str:
    # Spur 126 heisst in FL "Current" (Annahme, live noch zu pruefen)
    return "Master" if i == 0 else "Current" if i == 126 else "Insert %d" % i


TEMPO_HINWEIS = ("Das Tempo kommt aus mixer.getCurrentTempo und zeigt bei einem Wiedergabe-Faktor "
                 "(transport.setPlaybackSpeed) Tempo mal Faktor; das echte Tempo konnte ich nicht lesen, ein Faktor "
                 "ist also nicht auszuschließen.")


def _rec_konstanten() -> dict:
    from fl_mcp.routes import rec
    return rec.consts()


def _tempo(bridge, angezeigt: float) -> tuple[float, dict]:
    """(Tempo, Zusatz): mixer.getCurrentTempo zeigt bei einem Wiedergabe-Faktor Tempo mal Faktor (live: 280 bei 140 und
    Faktor 2); REC_Tempo (Tausendstel BPM) hat das echte. Weichen beide ab, gilt REC_Tempo und der Faktor steht dabei; ist
    REC_Tempo nicht lesbar, sagt der Zustand ehrlich, dass ein Faktor nicht auszuschließen ist."""
    try:
        c = _rec_konstanten()
        echt = bridge.batch([_c("general.processRECEvent", c["REC_Tempo"], 0, c["REC_GetValue"])])[0] / 1000
    except (OSError, KeyError, TypeError, ValueError, FLCallError):
        return angezeigt, {"tempo_hinweis": TEMPO_HINWEIS}
    if echt > 0 and abs(angezeigt / echt - 1) > 0.005:
        return echt, {"wiedergabe_faktor": round(angezeigt / echt, 3)}
    return angezeigt, {}


def _pattern_nummern(bridge, n_geaendert: int, aktiv: int) -> list[int]:
    """Die Patterns, die FL in der Liste zeigt: Pattern 1 (gibt es immer), das aktive und alle geänderten.
    patterns.patternCount zählt nur geänderte (Name, Farbe, Inhalt; live gemessen), und die liegen nicht vorn am Stück:
    darum isPatternDefault (live: 1 = unberührt) von 1 an, je CHUNK, bis alle gefunden sind."""
    geaendert: list[int] = []
    start = 1
    while len(geaendert) < n_geaendert and start <= PATTERN_MAX:
        nr = range(start, min(start + CHUNK, PATTERN_MAX + 1))
        unberuehrt = _gather(bridge, [_c("patterns.isPatternDefault", i) for i in nr])
        geaendert += [i for i, u in zip(nr, unberuehrt) if not u]
        start += CHUNK
    return sorted({1, *([aktiv] if isinstance(aktiv, int) and 1 <= aktiv <= PATTERN_MAX else []), *geaendert})


def snapshot(bridge, ping: dict | None = None) -> dict:
    """ping: ein eben gelesener Ping (fl_zustand pingt nur einmal); ohne ihn pingt der Schnappschuss selbst."""
    fl = (bridge.ping() if ping is None else ping)["fl"]
    tempo, n_chan, n_track, n_pat, aktiv, fenster = _gather(bridge, [
        _c("mixer.getCurrentTempo", True), _c("channels.channelCount", True), _c("mixer.trackCount"),
        _c("patterns.patternCount"), _c("patterns.patternNumber"), _c("ui.getFocusedFormCaption")])
    n_track = min(n_track, MAX_TRACKS)

    # Kanaele: Name, Insert, Plugin gueltig? Alles mit globalen Indizes, damit der Index hier der ist,
    # den fl_ausfuehren trifft (die Kanalgruppen-Filterung im Rack ist egal).
    raw = _gather(bridge, [s for i in range(n_chan) for s in (
        _c("channels.getChannelName", i, True), _c("channels.getTargetFxTrack", i, True),
        _c("plugins.isValid", i, -1, True))])
    chans = [raw[3 * i:3 * i + 3] for i in range(n_chan)]
    with_plugin = [i for i, c in enumerate(chans) if c[2]]
    pnames = dict(zip(with_plugin, _gather(bridge, [_c("plugins.getPluginName", i, -1, False, True) for i in with_plugin])))
    kanaele = [{"i": i, "name": _name(c[0]), "plugin": _name(pnames[i]) if i in pnames else None,
                "insert": c[1]} for i, c in enumerate(chans)]

    # Mixer: Namen + Effekt-Slots
    tnames = _gather(bridge, [_c("mixer.getTrackName", i) for i in range(n_track)])
    zahl = slot_zahlen(bridge, range(n_track))
    orte = [(t, s) for t in range(n_track) for s in range(zahl[t])]
    valid = _gather(bridge, [_c("mixer.isTrackPluginValid", t, s) for t, s in orte])
    fx = [ort for ort, v in zip(orte, valid) if v]
    fx_data = _gather(bridge, [x for t, s in fx for x in (
        _c("plugins.getPluginName", t, s), _c("mixer.getPluginMixLevel", t, s))])
    effekte: dict[int, list] = {}
    for k, (t, s) in enumerate(fx):
        effekte.setdefault(t, []).append(
            {"slot": s, "name": _name(fx_data[2 * k]), "mix": fx_data[2 * k + 1]})
    # Ab FL 26.1.7 (API 45) ist die current-Spur, die letzte, namenlos (Release Note 22416, Live L3): "" ist dort Standard
    mixer = [{"i": t, "name": _name(tnames[t]), "effekte": effekte.get(t, [])}
             for t in range(n_track) if (tnames[t] != _default_track_name(t)
                                         and not (t == n_track - 1 and tnames[t] == "")) or t in effekte]

    nummern = _pattern_nummern(bridge, n_pat, aktiv)
    patterns = [{"i": i, "name": _name(n)} for i, n in zip(
        nummern, _gather(bridge, [_c("patterns.getPatternName", i) for i in nummern]))]

    tempo, zusatz = _tempo(bridge, float(tempo))
    return {"fl": fl, "tempo": tempo, **zusatz, "kanaele": kanaele, "mixer": mixer,
            "patterns": patterns, "aktives_pattern": aktiv, "fenster": _name(fenster)}
