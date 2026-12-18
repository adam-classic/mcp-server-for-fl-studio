"""Das Kürzel-Format (geteilt von routes.keys, der Katalog-Suche und tools/import_shortcuts.py), ohne Mac-Schicht.

Kanonisch: Kleinbuchstaben-Glieder mit "+", erst die Modifikatoren in der Reihenfolge cmd, ctrl, opt, shift, dann
genau eine Taste: Buchstabe, Ziffer, Satzzeichen als Zeichen selbst, f1–f20, enter, delete, space, tab, left, right,
up, down, home, end, pageup, pagedown; die Plus-Taste heißt "plus" ("cmd+plus"), weil "+" der Trenner ist. Escape
gibt es nicht (eine verirrte Escape-Taste kann Claudes eigenen Lauf in der Desktop-App stoppen; Dialoge: fl_fenster).
Ob ein Zeichen auf dem aktuellen Tastaturlayout liegt, prüft erst routes.keys.parse_combo.
"""

import re

# CGEventFlags (CGEventTypes.h; test_keys prüft sie gegen Quartz)
CMD, CTRL, OPT, SHIFT = 1 << 20, 1 << 18, 1 << 19, 1 << 17
MODIFIKATOREN = {"cmd": CMD, "ctrl": CTRL, "opt": OPT, "shift": SHIFT}    # in der Reihenfolge des Formats
NUMPAD, FN = 1 << 21, 1 << 23        # kCGEventFlagMaskNumericPad, kCGEventFlagMaskSecondaryFn

# Feste Keycodes (Events.h, kVK_*) der benannten Tasten; sie hängen nicht vom Layout ab.
_F = [0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D, 0x67, 0x6F, 0x69, 0x6B, 0x71, 0x6A, 0x40, 0x4F,
      0x50, 0x5A]
TASTEN = {"enter": 0x24, "delete": 0x33, "space": 0x31, "tab": 0x30, "left": 0x7B, "right": 0x7C, "down": 0x7D,
          "up": 0x7E, "home": 0x73, "end": 0x77, "pageup": 0x74, "pagedown": 0x79,
          **{"f%d" % (i + 1): k for i, k in enumerate(_F)}}
# Flags, die echte Hardware zu diesen Tasten setzt (Finale Fix-Welle M16): Pfeile NumericPad und SecondaryFn,
# Home/End/Bild auf/ab SecondaryFn. F-Tasten bleiben ohne Fn-Bit (live: F9 wirkt so, Task 11).
HARDWARE_FLAGS = {**{t: NUMPAD | FN for t in ("left", "right", "up", "down")},
                  **{t: FN for t in ("home", "end", "pageup", "pagedown")}}

ESCAPE_TEXT = "Escape sende ich nicht; einen offenen FL-Dialog schließt fl_fenster (ohne Auswahl)."
_ERLAUBT = ("Buchstaben, Ziffern, Satzzeichen, f1–f20, enter, delete, space, tab, left, right, up, down, home, end, "
            "pageup, pagedown, plus")

# Handbuch-Schreibweise (Seite „Keyboard & Mouse Shortcuts“, Tabelle „Windows vs Mac“) -> Glieder des Formats.
_MOD_TEXT = {"ctrl/cmd": "cmd", "ctrl": "cmd", "cmd": "cmd", "command": "cmd", "strg": "cmd", "windows": "cmd",
             "alt/opt": "opt", "alt": "opt", "opt": "opt", "option": "opt", "shift": "shift"}
# Wörter, die in einer Suche nur Modifikatoren meinen (kein Suchwort für sich)
MODIFIKATOR_WOERTER = frozenset(_MOD_TEXT) - {"ctrl/cmd", "alt/opt", "windows"}
_TASTE_TEXT = {"backspace": "delete",           # Handbuch: Backspace = Mac delete
               "del": "forwarddelete",          # Handbuch: Windows-Delete = Mac fn+delete (Vorwärts-Entfernen)
               "delete": "forwarddelete",
               "insert": "insert", "ins": "insert", "insert key": "insert",   # Mac fn+Return: nicht im Format
               "return": "enter", "esc": "escape", "spacebar": "space",
               "pgup": "pageup", "page up": "pageup", "pgdown": "pagedown", "pgdn": "pagedown", "page down": "pagedown",
               "up-arrow": "up", "down-arrow": "down", "left-arrow": "left", "right-arrow": "right",
               "arrow up": "up", "arrow down": "down", "l-arrow": "left", "r-arrow": "right"}


class KomboFehler(ValueError):
    """Ein Tastenkürzel außerhalb des Formats; die Meldung ist deutsch."""


def zerlege(combo: str) -> tuple[int, str]:
    """(Flags der Modifikatoren, Taste) eines Kürzels im kanonischen Format, ohne das Tastaturlayout anzufassen;
    alles andere ist ein KomboFehler mit deutscher Meldung."""
    if not isinstance(combo, str):
        raise KomboFehler("Tastenkürzel muss Text sein, nicht %s." % type(combo).__name__)
    if not combo:
        raise KomboFehler("Leeres Tastenkürzel.")
    glieder = combo.split("+")
    if any(g.strip().lower() in ("esc", "escape") for g in glieder):
        raise KomboFehler(ESCAPE_TEXT)
    if "" in glieder:
        raise KomboFehler("Tastenkürzel „%s“ hat ein leeres Glied; die Plus-Taste heißt „plus“ (z. B. "
                          "„cmd+plus“)." % combo)
    if combo != combo.lower() or any(z.isspace() for z in combo):
        raise KomboFehler("Tastenkürzel „%s“: nur Kleinbuchstaben, ohne Leerzeichen (z. B. „cmd+shift+s“)." % combo)
    *mods, taste = glieder
    if taste in MODIFIKATOREN:
        raise KomboFehler("Tastenkürzel „%s“ hat keine Taste, nur Modifikatoren." % combo)
    for m in mods:
        if m not in MODIFIKATOREN:
            raise KomboFehler("„%s“ in „%s“ ist kein Modifikator; erlaubt sind cmd, ctrl, opt, shift, dann "
                              "genau eine Taste." % (m, combo))
    reihe = list(MODIFIKATOREN)
    if [reihe.index(m) for m in mods] != sorted({reihe.index(m) for m in mods}):
        raise KomboFehler("Modifikatoren in „%s“ bitte in der Reihenfolge cmd, ctrl, opt, shift, jeder "
                          "höchstens einmal." % combo)
    flags = 0
    for m in mods:
        flags |= MODIFIKATOREN[m]
    zeichen = "+" if taste == "plus" else taste
    if taste not in TASTEN and (len(zeichen) != 1 or not zeichen.isprintable()):
        raise KomboFehler("Unbekannte Taste „%s“ in „%s“ (erlaubt: %s)." % (taste, combo, _ERLAUBT))
    return flags, taste


def ist_kombo(combo) -> bool:
    """Steht combo im kanonischen Format? Prüft nur das Format, nicht das Tastaturlayout."""
    try:
        zerlege(combo)
    except KomboFehler:
        return False
    return True


def _mac_einzeln(text: str) -> str:
    glieder = [g.strip() for g in re.split(r"\s*\+\s*", text)]
    plus = len(glieder) > 1 and glieder[-1] == "" and glieder[-2] == ""      # "Ctrl++": die Plus-Taste
    if plus:
        glieder = glieder[:-2]
    mods, tasten = set(), []
    for g in glieder:
        k = re.sub(r"\s*\(zero\)$", "", g.casefold())
        if k in _MOD_TEXT:
            mods.add(_MOD_TEXT[k])
        else:
            tasten.append(_TASTE_TEXT.get(k, k))
    if plus:
        tasten.append("plus")
    return "+".join([m for m in MODIFIKATOREN if m in mods] + tasten)


def to_mac(text: str) -> str:
    """Ein Kürzel in Handbuch-Schreibweise („Ctrl/Cmd+Alt/Opt+Y“, „Shift + 0 (zero)“) im kanonischen Format, laut
    Handbuch: Ctrl→cmd, Alt→opt, Backspace→delete. Windows-Delete (Mac fn+delete) und Insert (Mac fn+Return) gibt es
    im Format nicht und bleiben ungültig, ebenso Escape. Windows/Mac-Paare („Ctrl+Enter/Cmd+Return“) gelten als ein
    Kürzel, wenn beide Seiten dasselbe ergeben. Prüft nicht; dafür ist_kombo bzw. routes.keys.parse_combo."""
    s = " ".join(str(text).split())
    if s == "+":
        return "plus"
    s = re.sub(r"(?i)\b(ctrl/cmd|alt/opt)\b", lambda m: m.group(1).split("/")[0], s)
    if re.fullmatch(r"(?i)enter/return", s):
        return "enter"
    if "/" in s and not re.search(r"(?:^|\+)\s*/", s):
        seiten = {_mac_einzeln(t) for t in s.split("/")}
        return seiten.pop() if len(seiten) == 1 else "/".join(sorted(seiten))
    return _mac_einzeln(s)
