"""rec-Route: schreibt ein REC-Event (processRECEvent).

Die Event-ID einer Steuerung ist Basis + Konstante. Die Basis haengt von der Art ab (ziel["art"]):
  global  keine Basis (die Konstante ist die ID)
  kanal   channels.getRecEventId(kanal, True)
  mixer   mixer.getTrackPluginId(spur, 0)
  plugin  mixer.getTrackPluginId(spur, slot)
Die Basis wird vor dem Batch bei FL erfragt. Darum kann ein Kanal oder eine Spur, die im selben Satz
erst angelegt wird, kein REC-Ziel sein: sie gibt es beim Nachschlagen noch nicht (Index-Waechter lehnt ab).
"""

from fl_mcp import flconst
from fl_mcp.routes import pruefe

_CONST: dict[str, int] | None = None

# Endgültiger Praxistest 19.11.2026: REC_Chan_Env_Hole ließ FL zweimal hintereinander abstürzen (EAccessViolation,
# side thread, FLEngine), bevor es einen Verlaufs-Eintrag gab. Geht nie an FL, mit keinem Wert und keinem offset.
ABSTURZ = {"REC_Chan_Env_Hole": "Hold der Hüllkurve"}
ABSTURZ_TEXT = ("%s (%s) wird nicht gesendet: dieser Regler hat FL im Test zweimal abstürzen lassen. Bitte direkt in FL "
                "im Kanal einstellen. Nichts an FL gesendet.")
ABSTURZ_VORSORGE = ("%s (Ereignis %d) wird nicht gesendet: das ist der Platz von Hold der Hüllkurve in einem anderen "
                    "Hüllkurven-Ziel; Hold ließ FL im Test zweimal abstürzen, darum vorsorglich gesperrt. Bitte direkt in "
                    "FL im Kanal einstellen. Nichts an FL gesendet.")


def consts() -> dict[str, int]:
    global _CONST
    if _CONST is None:
        _CONST = flconst.load()
    return _CONST


def absturz(item: int, aid: str) -> str | None:
    """Der Text der Ablehnung, wenn ein Kanal-Ereignis ohne Kanal-Basis (item) REC_Chan_Env_Hole ist oder, vorsorglich
    [UNCERTAIN, ob auch die abstürzen], derselbe Platz eines anderen Hüllkurven-Ziels (Env_First + k * REC_EnvRange +
    13); sonst None. Gilt für jeden Weg zum Ereignis, nicht nur für den Namen des Eintrags: die Familie
    REC_Chan_Env_First mit offset (Phase 8, A3-1) und die freien Dispatcher der api-Route (C-3, B-2)."""
    c = consts()
    erst, hole = c["REC_Chan_Env_First"], c["REC_Chan_Env_Hole"]
    if item == hole:
        return ABSTURZ_TEXT % (ABSTURZ["REC_Chan_Env_Hole"], aid)
    if erst <= item <= c["REC_Chan_Env_Last"] and (item - erst) % c["REC_EnvRange"] == hole - erst:
        return ABSTURZ_VORSORGE % (aid, item)
    return None


def familiengroesse(basis: str) -> int:
    """Plaetze einer Familie ab `basis`. Gibt es `<stamm>_Last` in midi.py (inklusive Ende), gilt
    Last - First + 1 (Arp: 768..1023 -> 256). Sonst der Abstand zur naechsthoeheren REC_*-Konstante
    (nur REC_Chan_Env_LFO_First und REC_Pat_Clip)."""
    c = consts()
    ende = basis[:-len("_First")] + "_Last" if basis.endswith("_First") else None
    if ende in c:
        return c[ende] - c[basis] + 1
    hoeher = [v for k, v in c.items() if k.startswith("REC_") and v > c[basis]]
    return min(hoeher) - c[basis] if hoeher else 1


def build(bridge, action, params: dict) -> dict:
    name = action.ziel["konst"].partition("+")[0]
    if name in ABSTURZ:
        raise ValueError(ABSTURZ_TEXT % (ABSTURZ[name], action.id))
    gegeben = pruefe(action, params)
    if type(gegeben["wert"]) is not int:     # bool ausgeschlossen; FL nimmt sonst Unsinn (Stub: bis zum Absturz)
        raise ValueError("wert bei %s muss eine ganze Zahl sein, nicht %r" % (action.id, gegeben["wert"]))
    name, _, plus = action.ziel["konst"].partition("+")
    c = consts()
    if name not in c:
        raise ValueError("Unbekannte FL-Konstante: %s" % name)
    offset = gegeben.get("offset", 0)
    if type(offset) is not int:
        raise ValueError("offset bei %s muss eine ganze Zahl sein, nicht %r" % (action.id, offset))
    if "offset" in gegeben or plus:
        platz = familiengroesse(name)
        if not 0 <= offset + (int(plus) if plus else 0) < platz:
            raise ValueError("offset bei %s liegt ausserhalb der Familie (erlaubt: 0..%d)"
                             % (action.id, platz - 1 - (int(plus) if plus else 0)))
    art = action.ziel.get("art")
    text = absturz(c[name] + (int(plus) if plus else 0) + offset, action.id) if art == "kanal" else None
    if text:        # vor dem Erfragen der Basis: nichts geht an FL (Phase 8, A3-1)
        raise ValueError(text)
    if art == "global":
        basis = 0
    elif art == "kanal":
        basis = bridge.call("channels.getRecEventId", gegeben["kanal"], True, guard=(0, "channels"))
    elif art == "mixer":
        basis = bridge.call("mixer.getTrackPluginId", gegeben["spur"], 0, guard=(0, "mixer"))
    elif art == "plugin":
        basis = bridge.call("mixer.getTrackPluginId", gegeben["spur"], gegeben["slot"],
                            guard=[(0, "mixer"), (1, "slot")])
    else:
        raise ValueError("Unbekannte REC-Art '%s' bei %s" % (art, action.id))
    event_id = basis + c[name] + (int(plus) if plus else 0) + offset
    return {"fn": "general.processRECEvent", "args": [event_id, gegeben["wert"], c["REC_Controller"]]}
