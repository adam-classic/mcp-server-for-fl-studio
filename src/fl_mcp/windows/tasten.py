"""Tasten unter Windows (Plan docs/superpowers/plans/2026-11-19-windows.md, W5.1).

Was: Der Katalog schreibt Kürzel in Mac-Schreibweise („cmd+shift+s“). Unter Windows gilt die Regel aus FLs Handbuch
(„Keyboard & Mouse Shortcuts“, Tabelle Windows ↔ Mac; gelesen am 19.11.2026): cmd → Strg, opt → Alt,
delete (Mac-Rücktaste) → Rücktaste. Ausnahmen kommen über die Katalog-Ebene (data/windows/catalog/keys.json).

Gesendet wird mit SendInput in einem einzigen Array (Modifikatoren runter, Taste runter, Taste hoch, Modifikatoren hoch;
nichts kommt dazwischen, Strg bleibt nie hängen). SendInput geht an das Vordergrundfenster: Darum prüft _posten direkt
davor und danach, dass FL vorne ist. Nie gesendet: Escape (könnte Claudes eigenen Lauf in der Desktop-App stoppen) und
Entf (Vorwärts-Entfernen).

AltGr: Auf deutscher Tastatur ist Strg+Alt gleich AltGr. Gemessen am 19.11.2026 (FL 26.1.7): FL nimmt Strg+Alt+Z als
Kürzel („Wiederhergestellt: …“ in FLs Hinweis, wie cmd+opt+z am Mac). Auf Tasten, auf denen AltGr ein Zeichen schreibt
(Q → @, E → €, M → µ …), bleibt Strg+Alt gesperrt: dort ist nicht gemessen, ob FL Kürzel oder Zeichen nimmt."""

from dataclasses import dataclass

from fl_mcp import kombo
from fl_mcp.windows import w32

STRG, ALT, UMSCHALT = "strg", "alt", "umschalt"
MOD_VK = {STRG: 0x11, ALT: 0x12, UMSCHALT: 0x10}
MOD_REIHE = (STRG, ALT, UMSCHALT)
MAC_MOD = {kombo.CMD: STRG, kombo.OPT: ALT, kombo.SHIFT: UMSCHALT}
NAME = {STRG: "Strg", ALT: "Alt", UMSCHALT: "Umschalt"}

# Benannte Tasten: (vk, extended). Pfeile, Pos1, Ende, Bild auf/ab sind „erweiterte“ Tasten (eigener Block).
TASTEN = {"enter": (0x0D, False), "delete": (0x08, False), "space": (0x20, False), "tab": (0x09, False),
          "left": (0x25, True), "up": (0x26, True), "right": (0x27, True), "down": (0x28, True),
          "home": (0x24, True), "end": (0x23, True), "pageup": (0x21, True), "pagedown": (0x22, True),
          **{"f%d" % i: (0x6F + i, False) for i in range(1, 21)}}
TASTEN_NAME = {"enter": "Eingabe", "delete": "Rücktaste", "space": "Leertaste", "tab": "Tab", "left": "Pfeil links",
               "up": "Pfeil hoch", "right": "Pfeil rechts", "down": "Pfeil runter", "home": "Pos1", "end": "Ende",
               "pageup": "Bild auf", "pagedown": "Bild ab", "plus": "+"}
GESPERRT = {0x1B: kombo.ESCAPE_TEXT, 0x2E: "Entf (Vorwärts-Entfernen) sende ich nicht."}
# Tasten, die es nur unter Windows gibt (Image-Lines Kürzel-Seite: Ziffernblock und Insert; am Mac fn+return, ohne
# Ziffernblock-Format). Nur die Windows-Ebene des Katalogs (data/windows/catalog/kuerzel.json) nennt sie; kombo kennt sie
# nicht, darum hier vor kombo.zerlege erkannt. Name -> (vk, erweitert, Windows-Schreibweise).
NUR_WINDOWS = {**{"num%d" % i: (0x60 + i, False, "%d (Ziffernblock)" % i) for i in range(10)},
               "numplus": (0x6B, False, "+ (Ziffernblock)"), "numminus": (0x6D, False, "- (Ziffernblock)"),
               "nummal": (0x6A, False, "* (Ziffernblock)"), "numgeteilt": (0x6F, True, "/ (Ziffernblock)"),
               "einfg": (0x2D, True, "Einfg")}
ALTGR_TEXT = ("„%s“ wäre unter Windows Strg+Alt+%s; auf FLs Tastaturlayout schreibt das AltGr-Zeichen „%s“, ob FL es "
              "als Kürzel nimmt, ist nicht gemessen. Ich sende es nicht; bitte den Menüweg oder die API nehmen.")


class TasteFehler(ValueError):
    """Ein Kürzel, das unter Windows nicht geht (deutscher Text); keys macht daraus UngueltigeKombo."""


@dataclass(frozen=True)
class WinTaste:
    """Eine Windows-Taste: virtueller Code, Modifikatoren (strg, alt, umschalt), erweitert. Nur windows_code baut sie
    aus einem Kürzel; feste Tasten (Eingabe, Dialog-Buchstaben) baut der Windows-Teil selbst."""
    vk: int
    mods: frozenset = frozenset()
    extended: bool = False


def _layout() -> int:
    from fl_mcp.routes import menubar
    from fl_mcp.windows import fenster
    haupt = [w for w in w32.fenster_liste(nur_sichtbar=True)
             if w["pid"] == menubar.fl_pid() and w["klasse"] == fenster.HAUPT_KLASSE]
    return w32.fl_layout(haupt[0]["tid"]) if haupt else 0


def _nur_windows(combo) -> tuple[int, str] | None:
    """(Flags, Name) eines Kürzels mit einer Taste aus NUR_WINDOWS („cmd+einfg“, „num0“), sonst None."""
    if not isinstance(combo, str) or combo.rsplit("+", 1)[-1] not in NUR_WINDOWS:
        return None
    *mods, taste = combo.split("+")
    try:
        flags, _ = kombo.zerlege("+".join(mods + ["a"]))
    except kombo.KomboFehler as e:
        raise TasteFehler(str(e)) from None
    return flags, taste


def windows_code(combo: str) -> WinTaste:
    """Die Windows-Taste zu einem Kürzel (Mac-Format oder Handbuch-Schreibweise wie „Ctrl+Shift+S“)."""
    eigen = _nur_windows(combo)
    if eigen is not None:
        flags, taste = eigen
        if flags & kombo.CTRL:
            raise TasteFehler("„%s“: Die Mac-Taste ctrl hat unter Windows kein festes Gegenstück (cmd ist Strg)." % combo)
        vk, ext, _ = NUR_WINDOWS[taste]
        return WinTaste(vk, frozenset(w for m, w in MAC_MOD.items() if flags & m), ext)
    if isinstance(combo, str) and not kombo.ist_kombo(combo):
        combo = kombo.to_mac(combo)
    try:
        flags, taste = kombo.zerlege(combo)
    except kombo.KomboFehler as e:
        raise TasteFehler(str(e)) from None
    if flags & kombo.CTRL:
        raise TasteFehler("„%s“: Die Mac-Taste ctrl hat unter Windows kein festes Gegenstück (cmd ist Strg)." % combo)
    mods = {w for m, w in MAC_MOD.items() if flags & m}
    layout = None
    if taste in TASTEN:
        vk, ext = TASTEN[taste]
    else:
        zeichen = "+" if taste == "plus" else taste
        layout = _layout()
        treffer = w32.vk_fuer_zeichen(zeichen, layout)
        if treffer is None:
            raise TasteFehler("Taste „%s“ gibt es auf FLs Tastaturlayout nicht." % zeichen)
        vk, zustand = treffer
        if zustand & 0x6:            # braucht Strg/Alt (AltGr-Zeichen): kein eindeutiges Kürzel
            raise TasteFehler("„%s“ liegt auf FLs Tastaturlayout nur unter AltGr; so sende ich es nicht." % zeichen)
        if zustand & 0x1:
            mods.add(UMSCHALT)
        ext = False
    if vk in GESPERRT:
        raise TasteFehler(GESPERRT[vk])
    if STRG in mods and ALT in mods:
        altgr = w32.altgr_zeichen(vk, _layout() if layout is None else layout)
        if altgr:
            raise TasteFehler(ALTGR_TEXT % (combo, windows_schreibweise(taste), altgr))
    return WinTaste(vk, frozenset(mods), ext)


def windows_schreibweise(mac: str | None) -> str | None:
    """Ein Katalog-Kürzel so, wie es unter Windows heißt: „cmd+opt+q“ → „Strg+Alt+Q“, „f5“ → „F5“."""
    if not mac:
        return mac
    try:
        eigen = _nur_windows(mac)
        flags, taste = eigen if eigen is not None else kombo.zerlege(mac)
    except (kombo.KomboFehler, TasteFehler):
        return mac
    if taste in NUR_WINDOWS:
        return "+".join([NAME[w] for m, w in MAC_MOD.items() if flags & m] + [NUR_WINDOWS[taste][2]])
    mods = [NAME[w] for m, w in MAC_MOD.items() if flags & m]
    if flags & kombo.CTRL:
        mods.insert(0, "Ctrl (Mac)")
    name = TASTEN_NAME.get(taste) or (taste.upper() if len(taste) <= 3 else taste)
    return "+".join(mods + [name])


def ereignisse(t: WinTaste) -> list[tuple[int, bool, bool]]:
    """Das eine Array für SendInput: Modifikatoren runter, Taste runter, Taste hoch, Modifikatoren hoch (umgekehrt)."""
    mods = [MOD_VK[m] for m in MOD_REIHE if m in t.mods]
    return ([(vk, True, False) for vk in mods] + [(t.vk, True, t.extended), (t.vk, False, t.extended)]
            + [(vk, False, False) for vk in reversed(mods)])


# --- Hüllen für routes.keys ---

def parse_combo(combo: str):
    """Ersetzt keys.parse_combo: (WinTaste, 0). Das Paar bleibt, weil die Aufrufer `code, flags = …` schreiben."""
    from fl_mcp.routes import keys
    try:
        return windows_code(combo), 0
    except TasteFehler as e:
        raise keys.UngueltigeKombo(str(e)) from None


class _Gesperrt:
    """Platzhalter für Mac-Keycodes, die unter Windows nie rausgehen (fenster.ESCAPE)."""

    def __repr__(self):
        return "Escape (gesperrt)"


ESCAPE = _Gesperrt()


def posten(pid: int, taste, flags: int) -> None:
    """Ersetzt keys._posten: nur eine WinTaste ohne Mac-Flags, nur wenn ein Fenster von FL (pid) vorne ist und der
    Bildschirm nicht gesperrt; danach wird nachgesehen, ob FL noch vorne war."""
    import time
    from fl_mcp.routes import AussenFehler, keys
    from fl_mcp.windows import fenster
    if isinstance(taste, _Gesperrt):        # Prüfung W4–W8, Hinweis 13: verständlich statt TypeError
        from fl_mcp.routes import fenster as rf
        raise rf.FensterFehler("Unter Windows schließe ich FL-Fenster nie mit Escape. Bitte das Fenster in FL von Hand "
                               "schließen; nichts gesendet.")
    if not isinstance(taste, WinTaste) or flags:
        raise TypeError("Mac-Tastencode %r an die Windows-Tasten: nichts gesendet." % (taste,))
    if taste.vk in GESPERRT:
        raise keys.UngueltigeKombo(GESPERRT[taste.vk])
    if fenster.bildschirm_gesperrt():
        raise keys.MacGesperrt()
    from fl_mcp.windows import prozess
    prozess.rechte_fuer(pid)            # FL als Administrator: Windows verwürfe die Taste still
    if fenster.vorne_pid() != pid:
        raise keys.NotFrontmost("FL ist nicht im Vordergrund; keine Taste gesendet.")
    angenommen = w32.send_input(ereignisse(taste))
    if angenommen != len(ereignisse(taste)):    # nur ein Teil kam an: nie Strg/Alt/Shift gedrückt lassen (Hinweis 9),
        # auch die Taste selbst nicht (Prüfung Schritt B, K1: angenommen bis „Taste runter“, „Taste hoch“ fehlte)
        w32.send_input([(taste.vk, False, taste.extended)]
                       + [(vk, False, False) for vk, runter, _ in reversed(ereignisse(taste))
                          if runter and vk in MOD_VK.values()])
    keys.EIGENE_TASTE = time.monotonic()
    if fenster.vorne_pid() != pid or angenommen != len(ereignisse(taste)):
        raise AussenFehler("Die Taste ging raus, aber FL war danach nicht mehr vorne (oder Windows nahm nur %d von %d "
                           "Ereignissen an); sie könnte in einem anderen Fenster gelandet sein. Bitte nachsehen."
                           % (angenommen, len(ereignisse(taste))))


def taste_an_fl(pid: int, taste) -> None:
    """Ersetzt fenster._taste (Dialog-Buchstaben, Eingabe im Noten-Skript): wie keys._posten."""
    from fl_mcp.routes import keys
    keys._posten(pid, taste, 0)


RETURN = WinTaste(0x0D)
DIALOG_TASTEN = {b: WinTaste(ord(b.upper())) for b in "ocnjy"}


def kurz_mit_windows(mac_kurz):
    """Hülle um server._kurz: dazu „kuerzel_windows“ (wie das Kürzel unter Windows heißt) und „kuerzel_quelle“ (Image-Lines
    Seite, Zeile, gelesen am, Live-Stand unter Windows; fl_mcp.windows.kuerzel); shortcut_mac bleibt. Steht das Kürzel
    nicht auf Image-Lines Seite, ist kuerzel_quelle None und kuerzel_herkunft sagt, woher es kommt."""
    from fl_mcp.windows import kuerzel

    def _kurz(a, werte=None):
        d = mac_kurz(a, werte)
        win, quelle, herkunft = kuerzel.kuerzel_windows(a.id, a.shortcut_mac)
        d = {**d, "kuerzel_windows": win}
        if win is not None:
            d["kuerzel_quelle"] = quelle
        if herkunft:
            d["kuerzel_herkunft"] = herkunft
        return d
    return _kurz
