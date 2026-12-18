# name=Claude FL
# url=
# receiveFrom=
# supportedDevices=
"""Claude FL: Bruecke zwischen dem MCP-Server und FL Studio.

Anfragen kommen als SysEx (F0 7D 'C' 'S' <32 Hex Nachweis> <ASCII-JSON> F7), Antworten gehen in
Teilen zurueck: {"id", "i", "n", "d", "z"}, ebenso mit Nachweis. Ops: ping, dir, call, batch, rec.
Erreichbar sind nur Funktionen der FL-Module in MODULES; nichts wird eval'd.

Absender-Nachweis (Audit-Funde 03 und 05, 6.12.2026; Server-Seite src/fl_mcp/protocol.py): Ausgefuehrt wird nur eine
Anfrage mit gueltigem HMAC-SHA256 ueber den JSON-Text (Schluessel SCHLUESSEL, setzt tools/install_fl.py beim
Installieren ein) und mit einer Einmal-Nummer "z", die noch nicht vorkam (die letzten GESEHEN_MAX). Alles andere wird
verworfen, im Skript-Protokoll von FL vermerkt (print) und, wenn die Anfrage eine id hat, ohne Nachweis als
{"id", "abgelehnt": Grund} gemeldet. Ohne eingesetzten Schluessel fuehrt das Skript nichts aus.
"""
import json

try:                    # FLs Python bringt hmac mit (Windows: Shared/Python); sonst unten _hmac ohne Import
    import hmac
except ImportError:
    hmac = None

import arrangement
import channels
import device
import general
import midi
import mixer
import patterns
import playlist
import plugins
import transport
import ui

MAGIC = b"\x7dCF"              # ohne Nachweis: wird nie ausgefuehrt
MAGIC_NACHWEIS = b"\x7dCS"     # mit Nachweis (wie fl_mcp.protocol)
NACHWEIS_LAENGE = 32     # HMAC-SHA256 auf 128 Bit gekuerzt, wie fl_mcp.protocol
CHUNK_SIZE = 400
# tools/install_fl.py setzt beim Installieren den Schluessel dieser Installation ein (64 Hex-Zeichen aus dem Datenordner,
# fl_mcp.schluessel); das Skript darf weder os importieren noch Dateien oeffnen
SCHLUESSEL = "@@CLAUDE_FL_SCHLUESSEL@@"
GESEHEN_MAX = 10000     # so viele Einmal-Nummern merkt sich das Skript (seit dem Laden)
ABGELEHNT = {}          # Grund -> Zahl, seit dem Laden
# Positivliste: bewusst ohne device und midi.
MODULES = {m.__name__: m for m in (arrangement, channels, general, mixer,
                                   patterns, playlist, plugins, transport, ui)}
# Waechter: Art -> (kleinster Wert, Funktion fuer den groessten erlaubten Wert)
GUARDS = {
    "mixer": (0, lambda: mixer.trackCount() - 1),
    "channels": (0, lambda: channels.channelCount(True) - 1),   # global: gleicher Index wie useGlobalIndex=True
    "patterns": (1, lambda: patterns.patternMax()),
    "playlist": (1, lambda: playlist.trackCount()),
    "slot": (0, lambda: 9),   # Mixer-Effektplaetze 0..9
}


def split_reply(rid, text, size=CHUNK_SIZE):  # Kopie aus fl_mcp.protocol
    parts = [text[k:k + size] for k in range(0, len(text), size)] or [""]
    return [{"id": rid, "i": i, "n": len(parts), "d": d} for i, d in enumerate(parts)]


# --- Absender-Nachweis: HMAC-SHA256 (RFC 2104). Mit hmac aus FLs Python; fehlt es, dieselbe Rechnung hier (langsamer,
# rund 4 ms je Antwort-Teil; tests/unit/test_absender_nachweis.py prueft beide Wege gegen hashlib).
_K = (
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2)
_H0 = (0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19)
_M = 0xffffffff


def _sha256(data):
    data = bytes(data)
    lang = len(data) * 8
    data += b"\x80" + b"\x00" * ((55 - len(data)) % 64) + lang.to_bytes(8, "big")
    h = list(_H0)
    for s in range(0, len(data), 64):
        w = [int.from_bytes(data[s + 4 * i:s + 4 * i + 4], "big") for i in range(16)]
        for i in range(16, 64):
            a, b = w[i - 15], w[i - 2]
            s0 = ((a >> 7 | a << 25) ^ (a >> 18 | a << 14) ^ (a >> 3)) & _M
            s1 = ((b >> 17 | b << 15) ^ (b >> 19 | b << 13) ^ (b >> 10)) & _M
            w.append((w[i - 16] + s0 + w[i - 7] + s1) & _M)
        a, b, c, d, e, f, g, hh = h
        for i in range(64):
            t1 = (hh + (((e >> 6 | e << 26) ^ (e >> 11 | e << 21) ^ (e >> 25 | e << 7)) & _M)
                  + ((e & f) ^ (~e & g)) + _K[i] + w[i]) & _M
            t2 = ((((a >> 2 | a << 30) ^ (a >> 13 | a << 19) ^ (a >> 22 | a << 10)) & _M)
                  + ((a & b) ^ (a & c) ^ (b & c))) & _M
            a, b, c, d, e, f, g, hh = (t1 + t2) & _M, a, b, c, (d + t1) & _M, e, f, g
        h = [(x + y) & _M for x, y in zip(h, (a, b, c, d, e, f, g, hh))]
    return b"".join(x.to_bytes(4, "big") for x in h)


def _hmac(schluessel, text):
    """HMAC-SHA256 als 64 Hex-Zeichen."""
    if hmac is not None:
        return hmac.new(schluessel, text, "sha256").hexdigest()
    k = schluessel + b"\x00" * (64 - len(schluessel))
    innen = _sha256(bytes(x ^ 0x36 for x in k) + text)
    return _sha256(bytes(x ^ 0x5c for x in k) + innen).hex()


def _gleich(a, b):
    """Vergleich zweier Bytefolgen in fester Zeit."""
    if hmac is not None:
        return hmac.compare_digest(a, b)
    if len(a) != len(b):
        return False
    r = 0
    for x, y in zip(a, b):
        r |= x ^ y
    return r == 0


def _schluessel(text):
    """Der eingesetzte Schluessel als Bytes; None, solange der Platzhalter steht oder er kaputt ist."""
    if not isinstance(text, str) or len(text) != 64 or any(c not in "0123456789abcdef" for c in text):
        return None
    return bytes.fromhex(text)


_KEY = _schluessel(SCHLUESSEL)
_GESEHEN = {}           # Einmal-Nummer -> True, in Ankunftsreihenfolge (die aelteste faellt zuerst heraus)


def _pruefen(beleg, text, req):
    """None, wenn die Anfrage ausgefuehrt werden darf; sonst der Grund."""
    if _KEY is None:
        return "nicht_eingerichtet"
    if beleg is None:
        return "kein_nachweis"
    if not _gleich(_hmac(_KEY, text)[:NACHWEIS_LAENGE].encode("ascii"), bytes(beleg)):
        return "nachweis_falsch"
    z = req.get("z") if isinstance(req, dict) else None
    if not isinstance(z, str) or not 16 <= len(z) <= 64:
        return "kein_nachweis"
    if z in _GESEHEN:
        return "wiederholt"
    _GESEHEN[z] = True
    if len(_GESEHEN) > GESEHEN_MAX:
        del _GESEHEN[next(iter(_GESEHEN))]
    return None


def _ablehnen(req, grund):
    ABGELEHNT[grund] = ABGELEHNT.get(grund, 0) + 1
    rid = req.get("id") if isinstance(req, dict) else None
    print("[Claude FL] Anfrage verworfen (%s), id %r, bisher %d" % (grund, rid, ABGELEHNT[grund]))
    if type(rid) is int:        # ohne Nachweis: der Schluessel passt ja gerade nicht
        _senden(MAGIC + json.dumps({"id": rid, "i": 0, "n": 1, "d": "", "abgelehnt": grund}).encode("ascii"))


def _senden(body):
    try:
        device.midiOutSysex(b"\xf0" + body + b"\xf7")
    except BaseException as e:
        print("[Claude FL] midiOutSysex failed: %s: %s" % (type(e).__name__, e))


def _send(obj):
    text = json.dumps(obj).encode("ascii")
    _senden(MAGIC_NACHWEIS + _hmac(_KEY, text)[:NACHWEIS_LAENGE].encode("ascii") + text)


class GuardError(Exception):
    """Wertebereich verletzt; die Meldung geht unveraendert als err raus."""


def _err(e):
    return str(e) if isinstance(e, GuardError) else "%s: %s" % (type(e).__name__, e)


def _check_guard(guard, args):
    """guard: ein [Position, Art] oder eine nichtleere Liste davon; jeder Eintrag wird geprueft."""
    if isinstance(guard, (list, tuple)) and guard and all(isinstance(g, (list, tuple)) for g in guard):
        for g in guard:
            _check_one(g, args)
    else:
        _check_one(guard, args)


def _check_one(guard, args):
    if not (isinstance(guard, (list, tuple)) and len(guard) == 2
            and type(guard[0]) is int and isinstance(guard[1], str)):
        raise GuardError("Bereich: ungueltiger Waechter: %r" % (guard,))
    pos, kind = guard
    if kind not in GUARDS:
        raise GuardError("Bereich: unbekannte Waechter-Art: %r" % (kind,))
    lo, hi_fn = GUARDS[kind]
    hi = hi_fn()
    if not isinstance(args, list) or not 0 <= pos < len(args):
        raise GuardError("Bereich: Waechter-Position %r liegt ausserhalb der Argumente" % (pos,))
    value = args[pos]
    if type(value) is not int or not lo <= value <= hi:  # bool ausgeschlossen (Phase 8, D-5)
        raise GuardError("Bereich: %s=%r liegt ausserhalb von %d..%d" % (kind, value, lo, hi))


def _call(step):
    mod, fn = step["fn"].split(".")
    args = step.get("args", [])
    if fn.startswith("_"):
        raise GuardError("Nicht erlaubt: %s.%s (private Namen sind gesperrt)" % (mod, fn))
    if step.get("guard") is not None:
        _check_guard(step["guard"], args)
    target = getattr(MODULES[mod], fn)
    if not callable(target):
        raise GuardError("Nicht erlaubt: %s.%s ist keine Funktion" % (mod, fn))
    return target(*args)


def _rec(req):
    rid, value = req["event"], req.get("value")
    if value is not None:
        general.processRECEvent(rid, value, midi.REC_Controller)
    return general.processRECEvent(rid, 0, midi.REC_GetValue)


def _batch(steps):
    results = []
    for step in steps:
        try:
            results.append(_call(step))
        except BaseException as e:
            return {"ok": False, "err": _err(e), "done": len(results), "r": results}
    return {"ok": True, "r": results}


def _run(req):
    op = req["op"]
    if op == "ping":
        return {"fl": ui.getVersion(), "api": general.getVersion(), "title": general.getProjectTitle()}
    if op == "dir":
        return [n for n in dir(MODULES[req["mod"]]) if not n.startswith("_")]
    if op == "call":
        return _call(req)
    if op == "rec":
        return _rec(req)
    raise ValueError("Unbekannte Op: %r" % (op,))


def _handle(event):
    # FL-Builds unterscheiden sich bei F0/F7; unser Inhalt ist ASCII, strip ist sicher.
    body = bytes(getattr(event, "sysex", None) or b"").strip(b"\xf0\xf7")
    if body.startswith(MAGIC_NACHWEIS):
        beleg = body[len(MAGIC_NACHWEIS):len(MAGIC_NACHWEIS) + NACHWEIS_LAENGE]
        text = body[len(MAGIC_NACHWEIS) + NACHWEIS_LAENGE:]
    elif body.startswith(MAGIC + b"{"):
        beleg, text = None, body[len(MAGIC):]
    else:
        return False
    try:
        req = json.loads(text)
    except BaseException:
        req = None
    if isinstance(req, dict) and "op" not in req:  # Antwort-Chunks (eigene, falls FL sie hoert) und Ablehnungen
        return False
    grund = _pruefen(beleg, text, req)
    if grund is not None:
        _ablehnen(req, grund)
        return True
    try:
        if not isinstance(req, dict):
            raise ValueError("Anfrage ist kein Objekt")
        if req["op"] == "batch":
            reply = _batch(req["steps"])
        else:
            reply = {"ok": True, "r": _run(req)}
    except BaseException as e:
        reply = {"ok": False, "err": _err(e)}
    rid = req.get("id", 0)
    for chunk in split_reply(rid, json.dumps(reply, default=repr)):
        chunk["z"] = req["z"]       # bindet die Antwort an diese Anfrage (der Server prueft es)
        _send(chunk)
    return True


def OnInit():
    print("[Claude FL] geladen" if _KEY is not None else
          "[Claude FL] geladen, aber ohne Absender-Schluessel: fuehrt nichts aus (tools/install_fl.py ausfuehren)")


def OnSysEx(event):
    event.handled = _handle(event)


def OnMidiMsg(event):  # manche FL-Builds liefern SysEx hier statt in OnSysEx
    event.handled = _handle(event)
