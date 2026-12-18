"""SysEx-Protokoll zwischen MCP-Server und FL-Studio-Skript.

Absender-Nachweis (Audit-Funde 03 und 05, gebaut 6.12.2026): Jedes Programm auf dem Rechner kann in den virtuellen
MIDI-Port „Claude FL RX“ schreiben und mithören. Darum trägt jede Nachricht einen Nachweis: HMAC-SHA256 über den
JSON-Text mit dem Schlüssel dieser Installation (fl_mcp.schluessel, im Datenordner; das FL-Skript bekommt ihn beim
Installieren eingesetzt). Form: MAGIC_NACHWEIS + 32 Hex-Zeichen Nachweis + ASCII-JSON. Anfragen tragen dazu eine
Einmal-Nummer „z“ (das FL-Skript nimmt jede nur einmal an, Schutz gegen Wiederholen mitgehörter Anfragen); jeder
Antwort-Teil trägt dieselbe „z“ zurück (der Server nimmt nur Antworten auf seine eigene Anfrage an).
Ohne Nachweis (MAGIC, die Form bis 6.12.2026) führt das FL-Skript nichts mehr aus."""

import hashlib
import hmac
import json
from collections.abc import Sequence

MAGIC = b"\x7dCF"               # ohne Nachweis
MAGIC_NACHWEIS = b"\x7dCS"      # mit Nachweis (S: signiert)
# Hex-Zeichen des Nachweises: HMAC-SHA256 auf 128 Bit gekürzt (RFC 2104, Abschnitt 5: mindestens die halbe Länge).
# Kürzer, weil die Drossel der MIDI-Leitung in Bytes rechnet (bridge.DROSSEL): je Anfrage 32 Zeichen weniger.
NACHWEIS_LAENGE = 32
CHUNK_SIZE = 400


def nachweis(schluessel: bytes, text: bytes) -> str:
    """HMAC-SHA256 des JSON-Texts, die ersten NACHWEIS_LAENGE Hex-Zeichen."""
    return hmac.new(schluessel, text, hashlib.sha256).hexdigest()[:NACHWEIS_LAENGE]


def pruefen(schluessel: bytes, beleg: str | None, text: bytes) -> bool:
    """True nur, wenn beleg der Nachweis von text mit diesem Schlüssel ist (Vergleich in fester Zeit)."""
    return isinstance(beleg, str) and hmac.compare_digest(nachweis(schluessel, text).encode("ascii"),
                                                          beleg.encode("utf-8"))


def encode(obj: dict, schluessel: bytes | None = None) -> tuple[int, ...]:
    """SysEx-Datenbytes ohne F0/F7 (mido ergaenzt sie): MAGIC + ASCII-JSON, mit Schlüssel MAGIC_NACHWEIS + Nachweis +
    ASCII-JSON."""
    text = json.dumps(obj, ensure_ascii=True).encode("ascii")
    if schluessel is None:
        return tuple(MAGIC + text)
    return tuple(MAGIC_NACHWEIS + nachweis(schluessel, text).encode("ascii") + text)


def teile(data: Sequence[int]) -> tuple[dict | None, str | None, bytes]:
    """(Objekt, Nachweis, JSON-Text) einer Nachricht. Objekt None: nicht unsere oder kein JSON-Objekt; Nachweis None:
    Nachricht ohne Nachweis. Ob der Nachweis stimmt, sagt erst pruefen()."""
    raw = bytes(data)
    if raw.startswith(MAGIC_NACHWEIS):
        beleg = raw[len(MAGIC_NACHWEIS):len(MAGIC_NACHWEIS) + NACHWEIS_LAENGE].decode("ascii", "replace")
        text = raw[len(MAGIC_NACHWEIS) + NACHWEIS_LAENGE:]
    elif raw.startswith(MAGIC):
        beleg, text = None, raw[len(MAGIC):]
    else:
        return None, None, b""
    try:
        obj = json.loads(text.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return None, beleg, text
    return (obj if isinstance(obj, dict) else None), beleg, text


def decode(data: Sequence[int]) -> dict | None:
    """Das Objekt einer Nachricht mit oder ohne Nachweis (ungeprüft); None, wenn sie nicht unsere ist oder kein dict."""
    return teile(data)[0]


def split_reply(rid: int, text: str, size: int = CHUNK_SIZE) -> list[dict]:
    """Teilt Text in Chunks {"id", "i", "n", "d"}; leerer Text ergibt einen Chunk."""
    parts = [text[k:k + size] for k in range(0, len(text), size)] or [""]
    return [{"id": rid, "i": i, "n": len(parts), "d": d} for i, d in enumerate(parts)]


class Reassembler:
    """Sammelt Chunks pro id und liefert die geparste Antwort, sobald alle da sind."""

    def __init__(self) -> None:
        self._pending: dict[int, dict[int, str]] = {}

    def add(self, chunk: dict):
        rid = chunk["id"]
        got = self._pending.setdefault(rid, {})
        got[chunk["i"]] = chunk["d"]
        if len(got) < chunk["n"]:
            return None
        del self._pending[rid]
        return json.loads("".join(got[i] for i in range(chunk["n"])))
