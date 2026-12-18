"""Klangwünsche ohne eindeutigen Plugin-Namen (Task 17b, Entscheidung 2026-11-12): ein Klangwort der Frage wird zu einer
Effektart und den dazu installierten Plugins. Claude schlägt damit vor und fragt; ausgeführt wird hier nichts.
Die Wörter und Listen stehen in data/glossar.json unter „klang“."""

import json
from functools import lru_cache
from pathlib import Path

from fl_mcp import catalog
from fl_mcp.recipes import _woerter

GLOSSAR = Path(__file__).resolve().parents[2] / "data" / "glossar.json"
HINWEIS = ("Klangwunsch ohne eindeutigen Plugin-Namen: nichts einfügen. Erst mit fl_zustand nachsehen, ob auf der Spur "
           "schon ein passender Effekt liegt (dann das zuerst sagen), dann den Nutzer mit einem Vorschlag aus klang "
           "fragen (Effektart und Plugin) und erst nach seiner Antwort ausführen. Werte bleiben beim Standard des Plugins.")
ART_UNKLAR = " Hier ist offen, ob ein Effekt oder eine Bearbeitung gemeint ist (klang.art_unklar): frag, welches."


@lru_cache(maxsize=1)
def glossar() -> dict:
    return json.loads(GLOSSAR.read_text(encoding="utf-8"))["klang"]


def _passt(muster: str, woerter: list[str]) -> bool:
    """Das Muster steht als zusammenhängende Wortfolge in der Frage; ein Wort mit * am Ende ist ein Wortanfang."""
    m = muster.split()

    def trifft(teil: str, wort: str) -> bool:
        return wort.startswith(teil[:-1]) if teil.endswith("*") else wort == teil
    return any(all(trifft(t, w) for t, w in zip(m, woerter[i:i + len(m)])) for i in range(len(woerter) - len(m) + 1))


def _nennt_effekt(woerter: list[str], plugins: dict) -> bool:
    """Steht in der Frage ein Name, der sicher genau ein Effekt ist (exakt oder über einen Alias mit einem Ziel)? Ein
    Instrument zählt nicht: „mach den Synth wärmer“ nennt keinen Effekt."""
    index = catalog._plugin_indizes(plugins)["effekt"]
    for n in (3, 2, 1):
        for i in range(len(woerter) - n + 1):
            text = " ".join(woerter[i:i + n])
            if n == 1 and len(text) < 4:
                continue
            r = index.sicher(text)
            if r is not None and r.exact:
                return True
    return False


def deute(frage: str, plugins: dict | None) -> dict | None:
    """None, wenn die Frage kein Klangwort trägt oder einen Effekt eindeutig nennt. Sonst {"effektarten": [{"art",
    "plugins"}], "art_unklar": [...]}: plugins sind nur installierte (plugins = names.plugin_cache()), art_unklar die
    Möglichkeiten, wenn offen ist, ob ein Effekt oder eine Bearbeitung gemeint ist."""
    g = glossar()
    woerter = _woerter(frage)
    if any(w in g["kein_klang"] for w in woerter):
        return None
    # „den Hall auf dem Lead“: mit bestimmtem Artikel ist ein vorhandener Effekt gemeint, kein Wunsch nach einem neuen
    vorhanden = {w for vor, w in zip(woerter, woerter[1:]) if w in g["effektnamen"] and vor in g["bestimmt"]}
    frei = [w for w in woerter if w not in vorhanden]
    arten = list(dict.fromkeys(a for muster, ziel in g["klangwoerter"].items() if _passt(muster, frei) for a in ziel))
    # „zerhack die Noten“, „Stottereffekt“: die Art ist schon gesagt (auch als Wortende eines zusammengesetzten Worts)
    geklaert = any(w in g["klaert"] or w.endswith(("effekt", "effekte", "effekts")) for w in woerter)
    unklar = [] if geklaert else list(dict.fromkeys(m for muster, moeglich in g["art_unklar"].items()
                                                    if _passt(muster, woerter) for m in moeglich))
    if not arten and not unklar:
        return None
    beliebig = any(_passt(b, woerter) for b in g["beliebig"])       # „einen Limiter oder irgendeinen Effekt, der …“
    if plugins and not beliebig and _nennt_effekt(frage.split(), plugins):
        return None
    da = set((plugins or {}).get("effekt", []))
    aus = {"effektarten": [{"art": g["effektarten"][a]["de"], "plugins": [p for p in g["effektarten"][a]["plugins"] if p in da]}
                           for a in arten]}
    return {**aus, "art_unklar": unklar} if unklar else aus
