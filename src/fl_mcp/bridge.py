"""Dauerhafte SysEx-Verbindung zum FL-Studio-Controller-Skript (zwei offene MIDI-Ports)."""

import atexit
import itertools
import logging
import random
import re
import secrets
import threading
import time
import weakref
from typing import Any

import mido

from fl_mcp import schluessel as schluessel_datei
from fl_mcp.protocol import Reassembler, encode, pruefen, teile


class FLNotReachable(Exception):
    """FL oder einer der IAC-Busse ist nicht erreichbar."""


class FLNichtGesendet(FLNotReachable):
    """Die Wache der Brücke hielt die Anfrage zurück: Sie ging nicht an FL. Der Text sagt warum und geht so an Claude."""


class FLDialogOffen(FLNichtGesendet):
    """In FL ist ein modales Fenster (oder ein Menü) offen: Solange geht kein Aufruf an FL (Absturz 2026-11-01)."""


class FLWacheBlind(FLNichtGesendet):
    """Ob in FL ein modales Fenster offen ist, ließ sich nicht prüfen (FL antwortet AX nicht, keine Freigabe, gesperrter
    Bildschirm): fail closed, die Anfrage ging nicht an FL."""


class FLAbgelehnt(FLNotReachable):
    """FL meldet, dass es die Anfrage wegen des Absender-Nachweises nicht ausgeführt hat (Schlüssel passt nicht, FL-Skript
    nicht eingerichtet). Die Meldung selbst trägt keinen Nachweis: ein fremdes Programm könnte sie fälschen, darum
    erbt sie von FLNotReachable (ungewiss), nicht von FLNichtGesendet."""


class FLCallError(Exception):
    """FL hat die Anfrage beantwortet, aber mit einem Fehler. Bei batch: `done` = Zahl der erledigten
    Aufrufe, `teil` = deren Ergebnisse (None bei aelteren FL-Skripten, die sie nicht mitschicken)."""

    def __init__(self, err: str, done: int | None = None, teil: list | None = None):
        super().__init__(err)
        self.err, self.done, self.teil = err, done, teil


HINWEIS = "Läuft FL und ist der Controller 'Claude FL' aktiv?"
# Absender-Nachweis (protocol.py, schluessel.py; Audit-Funde 03 und 05, 6.12.2026)
NEU_INSTALLIEREN = ("Bitte das FL-Skript neu installieren (Mac: uv run tools/install_fl.py, Windows: uv run python "
                    "windows/install_fl.py) und in FL neu laden (FL neu starten oder in den MIDI-Einstellungen das Skript "
                    "„Claude FL“ neu wählen).")
KEIN_SCHLUESSEL = ("Der Schlüssel für den Absender-Nachweis fehlt im Datenordner (midi_schluessel); ohne ihn schicke ich "
                   "nichts an FL. " + NEU_INSTALLIEREN)
ABGELEHNT = {
    "nicht_eingerichtet": "FL hat die Anfrage nicht ausgeführt: Das FL-Skript hat keinen Absender-Schlüssel (nicht über "
                          "den Installer eingerichtet). " + NEU_INSTALLIEREN,
    "nachweis_falsch": "FL hat die Anfrage nicht ausgeführt: Der Absender-Nachweis passt nicht (Schlüssel im Datenordner "
                       "und im FL-Skript sind verschieden). " + NEU_INSTALLIEREN,
    "kein_nachweis": "FL hat die Anfrage nicht ausgeführt: Sie kam ohne Absender-Nachweis an. " + NEU_INSTALLIEREN,
    "wiederholt": "FL hat die Anfrage nicht ausgeführt: Dieselbe Einmal-Nummer kam schon einmal (Wiederholung). Bitte "
                  "noch einmal versuchen.",
}
ABGELEHNT_SONST = "FL hat die Anfrage wegen des Absender-Nachweises nicht ausgeführt. " + NEU_INSTALLIEREN
_AUTO = object()        # FLBridge(schluessel=…): echte Ports lesen den Schlüssel aus dem Datenordner, Test-Ports keinen
# Live 2026-11-01: FL verknüpft bei jedem Start den Ausgang des Skripts mit „IAC-Treiber Claude FL RX“ (Port 2); die
# Antworten liegen dann auf RX statt TX. Die Bridge hört darum auch auf RX und sagt es einmal (hinweis_rx, Protokoll). Die
# Meldung nennt die FL-Einstellung, die zu ändern ist (Phase 8, F-MIDI; Soll-Einstellung wie docs/windows-uebergabe.md);
# FLs MIDI-Einstellungen fasst die Brücke nie an.
RX_HINWEIS = ("FL antwortet auf der RX-Leitung statt auf TX: In FLs MIDI-Einstellungen (Optionen › MIDI Einstellungen) ist der Ausgang "
              "„Claude FL RX“ dem Skript zugeordnet. Es funktioniert so, richtig ist aber: unter Ausgang bei „Claude FL RX“ den Port auf „---“ "
              "stellen und bei „Claude FL TX“ denselben Port wie beim Eingang „Claude FL RX“ (Controller „Claude FL“). FLs Einstellungen "
              "ändere ich nicht selbst.")
log = logging.getLogger(__name__)
# So meldet FLs Python eine Funktion, die dieses FL nicht hat (live, FL 26.1.3; z. B. nach einem FL-Update).
_FEHLT_IN_FL = re.compile(r"AttributeError: module '(\w+)' has no attribute '(\w+)'")


def fl_fehler(err: str) -> str:
    """FLs Fehlertext für den Nutzer: eine Funktion, die dieses FL nicht kennt, deutsch und mit Namen; alles andere so,
    wie FL es meldet."""
    m = _FEHLT_IN_FL.fullmatch(err) if isinstance(err, str) else None
    return "Diese FL-Version kennt die Funktion „%s.%s“ nicht." % m.groups() if m else err


# Rückkopplungsschutz von macOS (Live-Abnahme Block 1, 2026-10-28, FL 26.1.3, IAC-Treiber). Kommt zu viel über den
# IAC-Bus zu FL, hält MIDIServer das für eine Rückkopplung („feedback loop from MIDI source“, DeviceTable.cpp) und
# verwirft rund 12,6 s lang alles, was zu FL geht; es kommt auch später nie an. Antworten von FL zählen nicht (40
# Anfragen je s mit je 4 Teilen Antwort: nie gesperrt). Gemessen, gerechnet als Bytes je SysEx + 75 je Nachricht:
#   nie gesperrt: 1500 kleine Anfragen mit 50/100/130 je s (7/15/19 KB/s, 30/15/11,5 s), 900 mit 20 je s (48 s),
#                 Batches à 4,4 KB mit 1,5 und 2,5 je s (7/11 KB/s, 20/16 s), 600 kleine auf einmal (89 KB)
#   gesperrt:     160 kleine je s (24 KB/s), 900 kleine auf einmal (133 KB) und alle 5 ms, 5 Batches à 4,4 KB je s,
#                 3 x 36 KB je s, 10 KB/s über rund 2,5 min (die erste Drossel dieses Fixes),
#                 und ein zweiter Prozess mit eigener Drossel (4 KB/s, 40 KB Vorrat) neben dem ersten
# Alle Messungen passen zu einem Eimer, der mit 7,6 bis 9,9 KB/s leerläuft und ab 55 bis 130 KB überläuft (je nach
# Kosten je Nachricht). Die Drossel bleibt auch mit ZWEI Server-Prozessen darunter (jeder hat seine eigene): je
# Prozess dauerhaft 3 KB/s (zusammen 6) und 20 KB Vorrat (zusammen 40). Sie gilt für jede Anfrage jeder Brücke
# dieses Prozesses (alle Threads, alle Abfrage-Schleifen). Ein Satz (höchstens 108 Aufrufe, ~6 KB) und fl_zustand
# eines kleinen Projekts passen in den Vorrat.
DROSSEL_BYTES_JE_S = 3_000
DROSSEL_VORRAT = 20_000
NACHRICHT_EXTRA = 75
# Was eine Sperre für die Antwort heißt (Review Block 1, I1): nur wenn nichts Schreibendes an FL ging, darf es „noch
# einmal versuchen“ heißen; sonst kann ein Teil schon gelaufen sein (ein Menü-Druck läuft über AX, nicht über MIDI).
GESPERRT = "macOS hat die MIDI-Verbindung zu FL kurz gesperrt (Schutz vor Rückkopplung, ca. 13 s)."
GESPERRT_GELESEN = GESPERRT + " Es wurde nur gelesen; bitte gleich noch einmal versuchen."
GESPERRT_NACHSEHEN = (GESPERRT + " Ein Teil davon kann in FL schon gelaufen sein; bitte erst in FL nachsehen, bevor du "
                      "es noch einmal versuchst.")
SPERRE_FENSTER = 15     # s: so weit zurück sucht midi_gesperrt im Systemprotokoll
# Eine geschlossene Brücke sendet nie mehr (Live T14: mido's rtmidi-Ausgang prüft das nicht, close() löscht das RtMidiOut;
# ein Senden danach beendete den Prozess mit SIGSEGV). Wer eine alte Brücke hält, bekommt diesen Text.
GESCHLOSSEN = ("Diese Verbindung zu FL ist schon geschlossen (nach einem Fehler neu aufgebaut); nichts gesendet. Bitte "
               "noch einmal versuchen.")
EIGENE_BUSSE = ("Claude FL",)   # nennt eine Protokollzeile Busse, zählt sie nur, wenn es unsere sind


def _uhr() -> float:
    return time.monotonic()


def _schlafen(s: float) -> None:
    time.sleep(s)


class _Drossel:
    """Eimer mit Vorrat: jede Anfrage kostet ihre Bytes; ist der Vorrat leer, wartet sie, bis er nachgefüllt ist
    (je_s Bytes je Sekunde). Die Kosten werden unter der Sperre vorgemerkt, gewartet wird außerhalb: Threads kommen
    der Reihe nach dran."""

    def __init__(self, je_s: float, vorrat: float):
        self.je_s, self.vorrat = je_s, vorrat
        self._lock = threading.Lock()
        self._stand, self._zeit = float(vorrat), None

    def warten(self, kosten: float) -> float:
        with self._lock:
            jetzt = _uhr()
            if self._zeit is not None:
                self._stand = min(self.vorrat, self._stand + (jetzt - self._zeit) * self.je_s)
            self._zeit = jetzt
            self._stand -= kosten
            warte = -self._stand / self.je_s if self._stand < 0 else 0.0
        if warte > 0:
            _schlafen(warte)
        return warte


DROSSEL = _Drossel(DROSSEL_BYTES_JE_S, DROSSEL_VORRAT)


class FLStumm(FLNotReachable):
    """Die Anfrage ging raus, aber FL antwortete nicht in der Frist (FL beschäftigt, ein Dialog, oder macOS hat den
    IAC-Bus gesperrt: das klärt erst nicht_erreichbar bzw. der Ausführer, einmal je Antwort). haengt: der Prozess von FL
    läuft (dann ist es vermutlich ein Hänger, Baurunde 9 B4)."""
    haengt = False


# Hänger (Baurunde 9, B4; Befund 16.11.: FL lebt, sein Hauptfaden verklemmt, die Brücke bekommt keine Antwort). Nach einem
# FLStumm bei laufendem FL geht keine Anfrage mehr an FL, bis eine einfache Lese-Probe (ping) wieder antwortet; bis dahin
# sagt jede Antwort HAENGT. Der Zustand gilt für FL, nicht für ein Brücken-Objekt (server.reset_bridge legt neue an).
# FL wird nie aus dem Code beendet oder neu gestartet.
HAENGT = ("FL antwortet nicht, vermutlich hängt FL. Nichts weiter gesendet. Bitte FL ansehen, eventuell beenden und neu "
          "starten.")
_HAENGER: dict = {"seit": None}


class FLHaengt(FLNichtGesendet, FLStumm):
    """FL hing beim letzten Mal, und die Lese-Probe davor bekam wieder keine Antwort: Die Anfrage ging nicht an FL."""
    haengt = True

    def __init__(self, text: str = HAENGT):
        super().__init__(text)


def _fl_laeuft() -> bool:
    """Läuft FLs Prozess (menubar.fl_pid, nur die Prozessliste)? Nicht prüfbar: False (dann bleibt der alte Text)."""
    try:
        from fl_mcp.routes import menubar
        menubar.fl_pid()
        return True
    except Exception:
        return False


def midi_gesperrt() -> bool:
    """Hat MIDIServer in den letzten SPERRE_FENSTER s eine Rückkopplung gemeldet (nur gelesen, ~1 s)? Nennt eine Zeile
    Busse („IAC…“), zählt sie nur mit unseren (EIGENE_BUSSE); live nennt sie nur eine Adresse. Nicht lesbar: False.
    Nie in einer Abfrage-Schleife aufrufen: höchstens einmal je Antwort an den Nutzer."""
    import subprocess
    try:
        out = subprocess.run(["/usr/bin/log", "show", "--last", "%ds" % SPERRE_FENSTER, "--style", "compact",
                              "--predicate", 'process == "MIDIServer" AND eventMessage CONTAINS "feedback loop"'],
                             capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout
    except Exception:
        return False
    return any("feedback loop" in z and ("IAC" not in z or any(n in z for n in EIGENE_BUSSE))
               for z in out.splitlines())


def gesperrt(e: Exception) -> bool:
    """War die Stille e eine Sperre durch macOS? Liest das Systemprotokoll nur bei FLStumm (einmal je Aufruf)."""
    return isinstance(e, FLStumm) and midi_gesperrt()


def nicht_erreichbar(e: Exception, nur_gelesen: bool = False) -> str:
    """Die eine Meldung für alle Werkzeuge: 'FL ist nicht erreichbar: <Grund>. Läuft FL …?'; bei einer Sperre durch
    macOS deren Text (FL und der Controller sind dann in Ordnung): „noch einmal versuchen“ nur, wenn nur gelesen
    wurde (nur_gelesen), sonst „erst in FL nachsehen“. Hielt die Wache die Anfrage zurück (FLNichtGesendet), ist FL nicht
    das Problem: nur ihr Text. Läuft FL und antwortet nicht (FLStumm.haengt), ist es vermutlich ein Hänger: HAENGT (B4).
    Wird einmal je Antwort aufgerufen."""
    if gesperrt(e):         # auch für FLHaengt: eine Sperre durch macOS ist kein Hänger
        return GESPERRT_GELESEN if nur_gelesen else GESPERRT_NACHSEHEN
    if isinstance(e, FLNichtGesendet):
        return str(e)
    if isinstance(e, FLStumm) and e.haengt:
        return HAENGT
    grund = str(e).strip()
    grund = grund.split(". Läuft FL")[0].rstrip(" ?!")   # die Frage steht genau einmal am Ende
    if not grund.endswith("."):
        grund += "."
    return "FL ist nicht erreichbar: %s %s" % (grund, HINWEIS)


# Saubere Abschaltung (Prüfstand 2026-11-01, RX-Zuordnung: 2 von 8 Prozessen hingen beim Python-Beenden in
# MidiIn.close_port → MIDIPortDispose, weil CoreMIDI noch an den Python-Callback zustellen wollte, während der
# Interpreter sich abbaute; danach 1 SIGSEGV in 96 Prozessen, Py_FinalizeEx → maybe_freelist_clear, 2-Tupel). Eine
# Zustellung wartet am GIL, bevor sie rtmidis Tupel (func, data) liest, und cancel_callback gibt genau dieses Tupel frei:
# abgemeldet vor dem Warten liest sie es nach der Freigabe und legt es ein zweites Mal in Pythons Freiliste (nachgestellt
# mit einer virtuellen Quelle: alte Reihenfolge jeder Lauf, derselbe Stapel; Fehler in python-rtmidi 1.5.8, cancel_callback
# ist nicht mit der Zustellung abgestimmt). Darum: auf beiden Eingängen sysex an der Quelle ignorieren, LEEREN_S ohne GIL
# warten (eine laufende Zustellung endet, das Tupel lebt noch), dann den rtmidi-Callback abmelden (direkt am rtmidi-Objekt:
# mido setzt bei callback=None seinen eigenen wieder ein) und schließen; atexit schließt jede offene Brücke vor dem Abbau
# des Interpreters. Bleibt: andere Nachrichten als sysex filtert ignore_types nicht; auf unseren Bussen läuft nur sysex.
LEEREN_S = 0.05
_OFFEN: "weakref.WeakSet[FLBridge]" = weakref.WeakSet()


def _leeren(s: float) -> None:
    time.sleep(s)


def _stumm(port, an: bool = True) -> None:
    """sysex an der Quelle ignorieren (an=False: hören wie nach midos Öffnen)."""
    rt = getattr(port, "_rt", None)
    if rt is not None:              # ohne rtmidi darunter (Ports der Tests) gibt es keine Quelle zum Filtern
        rt.ignore_types(an, an, True)


def _abmelden(port) -> None:
    rt = getattr(port, "_rt", None)
    if rt is None:                  # ohne rtmidi darunter (Ports der Tests): nur den Callback
        port.callback = None
        return
    rt.cancel_callback()


def _eingang_schliessen(port) -> None:
    rt = getattr(port, "_rt", None)
    if rt is None:
        port.close()
        return
    try:
        rt.close_port()
        rt.delete()
    finally:
        port.closed = True          # sonst schlösse mido beim Aufräumen noch einmal und setzte dabei seinen Callback neu


def _alle_schliessen() -> None:
    """atexit: jede offene Brücke schließen, solange der Interpreter noch ganz da ist."""
    for b in list(_OFFEN):
        b.close()


atexit.register(_alle_schliessen)


def _find(names: list[str], part: str) -> str:
    for n in names:
        if part in n:
            return n
    raise FLNotReachable("IAC-Bus '%s' fehlt (vorhanden: %s). Bus im Audio-MIDI-Setup anlegen."
                         % (part, ", ".join(names) or "keine"))


def _valid_chunk(c: dict) -> bool:
    i, n, d = c.get("i"), c.get("n"), c.get("d")
    return (type(i) is int and type(n) is int and isinstance(d, str)
            and n >= 1 and 0 <= i < n)


class _Antwort(threading.local):
    s: float | None = None


# Je Thread: Sekunden vom Senden bis zur Antwort der letzten Anfrage, ohne Wache und Drossel davor; None, wenn sie keine
# Antwort bekam. Der Nachlauf des Ausführers misst damit, ob FL ruhig ist (Prüfstand 08.11.: mit der Wache in der
# Messung war jede Runde über RUHIG, der Nachlauf endete nach 5 s statt 0,5 s).
ANTWORT = _Antwort()


class FLBridge:
    wache = None        # auch für Brücken, die ohne __init__ entstehen (Tests)

    def __init__(self, rx: str = "Claude FL RX", tx: str = "Claude FL TX",
                 timeout: float = 2.0, *, ports=None, wache=None, schluessel=_AUTO):
        """ports=(eingang, ausgang[, eingang_rx]) ersetzt die echten MIDI-Ports (Tests). Neben TX hört die Bridge auch
        auf RX (eingang_rx): dort liegen die eigenen Anfragen (mit „op“, nie eine Antwort), Anfragen anderer
        Server-Prozesse und, wenn FL seinen Ausgang auf RX gelegt hat, FLs Antworten. wache: wird vor jeder Anfrage
        gerufen und wirft FLNichtGesendet, wenn sie nicht an FL darf (der Server setzt sie: routes/fenster.bruecke_frei).
        schluessel: Absender-Nachweis. Mit echten Ports immer an, der Schlüssel kommt aus dem Datenordner (fehlt er,
        geht nichts hinaus: KEIN_SCHLUESSEL). Mit Test-Ports nur, wenn ein Test ihn übergibt; None schaltet ihn ab."""
        self.timeout = timeout
        self.wache = wache
        self.unmatched_replies = 0
        self.verworfen = 0      # Antworten ohne gültigen Nachweis (Absender-Nachweis), verworfen und protokolliert
        if schluessel is _AUTO:
            self._nachweis = ports is None
            self._schluessel = schluessel_datei.lesen() if self._nachweis else None
        else:
            self._nachweis = schluessel is not None
            self._schluessel = schluessel
        # Zufaelliger Start: zwei Server-Prozesse teilen sich den TX-Bus und duerfen keine ids teilen.
        self._ids = itertools.count(random.randrange(1, 2**30))
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._waiters: dict[int, tuple[threading.Event, list, str | None]] = {}     # id -> (Ereignis, Antwort, z)
        self._reasm = Reassembler()
        self._reasm_rx = Reassembler()      # eigener Sammler je Bus: Chunks zweier Wege mischen sich nie
        self._in_rx = None
        self.hinweis_rx: str | None = None
        # Wo FLs Antworten ankamen (Bus -> Zahl, letzte): ehrlicher Nachweis der Leitung. hinweis_rx fällt nie zurück, und ping() liefert es nicht (Live-Plan Paket 5).
        self.leitung = {"tx": 0, "rx": 0, "letzte": None}
        self._closed = False
        if ports is not None:
            self._in, self._out = ports[0], ports[1]
            self._in.callback = self._on_msg
            if len(ports) > 2:
                self._in_rx = ports[2]
                self._in_rx.callback = self._on_msg_rx
        else:
            try:
                out_name = _find(mido.get_output_names(), rx)
                in_name = _find(mido.get_input_names(), tx)
                self._out = mido.open_output(out_name)
                try:
                    self._in = mido.open_input(in_name, callback=self._on_msg)
                except BaseException:
                    self._out.close()
                    raise
            except FLNotReachable:
                raise
            except Exception as e:  # mido/rtmidi: OSError, ValueError, SystemError ...
                raise FLNotReachable("MIDI-Fehler beim Öffnen der IAC-Busse: %s" % e) from e
            # Das Öffnen hält den GIL und wartet auf CoreMIDIs Zustell-Thread; wartet der gerade am GIL (eine TX-Antwort an
            # einen anderen Prozess), hängt der Prozess für immer. Darum ist TX bis dahin stumm und leer; Anfragen dieser
            # Brücke gibt es noch keine, es geht nichts verloren.
            try:        # RX zusätzlich hören; geht das nicht, bleibt TX wie bisher
                _stumm(self._in)
                if getattr(self._in, "_rt", None) is not None:
                    _leeren(LEEREN_S)
                self._in_rx = mido.open_input(_find(mido.get_input_names(), rx), callback=self._on_msg_rx)
            except Exception as e:
                log.info("RX-Bus nicht zum Hören geöffnet: %s", e)
            finally:
                _stumm(self._in, False)
        _OFFEN.add(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        """Erst beide Eingänge stumm schalten (sysex ignorieren), kurz ohne GIL warten, dann die rtmidi-Callbacks abmelden,
        die Eingänge und zuletzt den Ausgang schließen; jeder Schritt auch nach einer Ausnahme eines anderen (nie werfen:
        läuft auch beim Beenden)."""
        if self._closed:
            return
        self._closed = True
        _OFFEN.discard(self)
        ein = [p for p in (self._in, self._in_rx) if p is not None]
        schritte = [lambda p=p: _stumm(p) for p in ein]
        if any(getattr(p, "_rt", None) is not None for p in ein):
            schritte.append(lambda: _leeren(LEEREN_S))
        schritte += [lambda p=p: _abmelden(p) for p in ein]
        schritte += [lambda p=p: _eingang_schliessen(p) for p in ein] + [self._ausgang_schliessen]
        for schritt in schritte:
            try:
                schritt()
            except Exception as e:
                log.warning("Brücke schließen: %s", e)

    def _ausgang_schliessen(self) -> None:
        with self._send_lock:       # nie während eines Sendens: mido löscht dabei das RtMidiOut (Live T14, SIGSEGV)
            self._out.close()

    def _on_msg(self, msg) -> None:
        """TX-Bus; laeuft im MIDI-Thread; darf nie eine Ausnahme nach aussen lassen."""
        self._annehmen(msg, self._reasm, False)

    def _on_msg_rx(self, msg) -> None:
        """RX-Bus (FL antwortet dort, wenn es seinen Ausgang auf RX gelegt hat); wie _on_msg."""
        self._annehmen(msg, self._reasm_rx, True)

    def _verwerfen(self, grund: str, chunk: dict) -> None:
        self.verworfen += 1
        log.warning("Antwort auf der MIDI-Leitung verworfen (%s): id %r", grund, chunk.get("id"))

    def _annehmen(self, msg, reasm: Reassembler, ueber_rx: bool) -> None:
        try:
            if msg.type != "sysex":
                return
            chunk, beleg, text = teile(msg.data)
            if chunk is None or "op" in chunk:      # eine Anfrage (die eigene oder eines anderen), nie eine Antwort
                return
            rid = chunk.get("id")
            abgelehnt = None
            if self._nachweis:
                if beleg is None:
                    # Ohne Nachweis gilt nur FLs Meldung „abgelehnt“ (sie kann keinen tragen, wenn der Schlüssel nicht
                    # passt), und nur für eine wartende Anfrage; der Text kommt nie von dort, nur der Code.
                    if "abgelehnt" not in chunk:
                        self._verwerfen("ohne Absender-Nachweis", chunk)
                        return
                    abgelehnt = str(chunk["abgelehnt"])
                elif not pruefen(self._schluessel, beleg, text):
                    self._verwerfen("Absender-Nachweis passt nicht", chunk)
                    return
            with self._lock:
                waiter = self._waiters.get(rid)
                if waiter is None:
                    self.unmatched_replies += 1
                    return
                if abgelehnt is not None:
                    log.warning("FL hat Anfrage %r abgelehnt (%s)", rid, abgelehnt)
                    waiter[1].append({"ok": False, "abgelehnt": abgelehnt})
                    waiter[0].set()
                    return
                if self._nachweis and chunk.get("z") != waiter[2]:
                    self.verworfen += 1         # mit Nachweis, aber für eine andere (ältere) Anfrage: wiederholt
                    log.warning("Antwort auf der MIDI-Leitung verworfen (gehört nicht zu dieser Anfrage): id %r", rid)
                    return
                try:
                    if not _valid_chunk(chunk):
                        raise ValueError("Chunk")
                    reply = reasm.add(chunk)
                except Exception:  # kaputter Chunk/Nutzlast: Wartenden sofort abbrechen
                    reasm._pending.pop(rid, None)
                    reply = {"ok": False, "err": "Korrupte Antwort von FL"}
                if reply is not None:
                    bus = "rx" if ueber_rx else "tx"
                    self.leitung[bus] += 1
                    self.leitung["letzte"] = bus
                if reply is not None and ueber_rx and self.hinweis_rx is None:
                    self.hinweis_rx = RX_HINWEIS
                    log.warning(RX_HINWEIS)
            if reply is not None:
                waiter[1].append(reply)
                waiter[0].set()
        except Exception:
            return

    def _wache_pruefen(self) -> None:
        """Die Wache (wirft FLNichtGesendet, dann geht nichts hinaus); FLWacheBlind nach einem Hänger wird FLHaengt."""
        try:
            self.wache()
        except FLWacheBlind:
            # FL hing zuletzt, und jetzt antwortet auch die Bedienungshilfe nicht: Der Hänger erklärt es (Prüfung
            # Baurunde 9). Kein ping, ungeprüft wäre er ein Risiko für einen Dialog. Ein sichtbar offener Dialog
            # (FLDialogOffen) behält Vorrang und geht unverändert hinaus.
            if _HAENGER["seit"] is not None:
                raise FLHaengt(HAENGT + " Auch die Bedienungshilfe bekommt von FL keine Antwort.") from None
            raise

    def _request(self, req: dict, probe: bool = False) -> Any:
        ANTWORT.s = None
        if self.wache is not None and not probe:    # die eine Stelle, durch die call, batch, rec, ping und dir gehen; vor dem Senden, nie danach
            self._wache_pruefen()
        nach_probe = False
        if _HAENGER["seit"] is not None and not probe:      # B4: erst eine Lese-Probe, sonst geht nichts hinaus
            try:
                self._request({"op": "ping"}, probe=True)
            except FLStumm:
                raise FLHaengt() from None
            _HAENGER["seit"] = None
            nach_probe = True
        if self._nachweis and self._schluessel is None:
            self._schluessel = schluessel_datei.lesen()     # inzwischen installiert?
            if self._schluessel is None:
                raise FLNichtGesendet(KEIN_SCHLUESSEL)
        rid = next(self._ids)
        z = secrets.token_hex(8) if self._nachweis else None      # 64 Bit Zufall: Einmal-Nummer
        req = dict(req, id=rid, z=z) if z else dict(req, id=rid)
        ev: threading.Event = threading.Event()
        box: list = []
        with self._lock:
            self._waiters[rid] = (ev, box, z)
        try:
            daten = encode(req, self._schluessel if self._nachweis else None)
            gewartet = DROSSEL.warten(len(daten) + 2 + NACHRICHT_EXTRA)     # F0/F7 dazu; vor dem Senden, nie danach
            if self.wache is not None and (gewartet or nach_probe):
                # Drossel oder Hänger-Probe hielten die Anfrage Sekunden nach dem „frei“ der Wache auf; ein Dialog, der
                # in der Zeit aufging, bekäme sie (Phase 8, E-1). Ohne Warten bleibt es bei einer Prüfung je Anfrage.
                self._wache_pruefen()
            with self._send_lock:       # close() schließt den Ausgang nur unter derselben Sperre
                if self._closed:
                    raise FLNichtGesendet(GESCHLOSSEN)
                try:
                    gesendet = time.monotonic()
                    self._out.send(mido.Message("sysex", data=daten))
                except Exception as e:
                    raise FLNotReachable("Senden an FL fehlgeschlagen: %s" % e) from e
            if not ev.wait(self.timeout):
                stumm = FLStumm("FL antwortet nicht (nach %.1f s). Läuft FL und ist der Controller "
                                "'Claude FL' aktiv?%s" % (self.timeout, " Nach einem Update des FL-Skripts: neu "
                                "installiert und in FL neu geladen? (Ein altes Skript ohne Absender-Nachweis "
                                "antwortet nicht.)" if self._nachweis else ""))
                if _fl_laeuft():        # FL lebt und schweigt: vermutlich ein Hänger; bis zur Probe geht nichts mehr hinaus
                    stumm.haengt = True
                    _HAENGER["seit"] = _HAENGER["seit"] or time.monotonic()
                raise stumm
            ANTWORT.s = time.monotonic() - gesendet
        finally:
            with self._lock:
                self._waiters.pop(rid, None)
                self._reasm._pending.pop(rid, None)
                self._reasm_rx._pending.pop(rid, None)
        reply = box[0]
        if isinstance(reply, dict) and "abgelehnt" in reply and not reply.get("ok"):
            raise FLAbgelehnt(ABGELEHNT.get(reply["abgelehnt"], ABGELEHNT_SONST))
        if not isinstance(reply, dict) or not reply.get("ok"):
            err = reply.get("err", "unbekannter Fehler") if isinstance(reply, dict) else repr(reply)
            if not isinstance(reply, dict):
                raise FLCallError(err)
            teil = reply.get("r")
            raise FLCallError(fl_fehler(err), reply.get("done"), teil if isinstance(teil, list) else None)
        return reply.get("r")

    def call(self, fn: str, *args, guard: tuple[int, str] | list | None = None) -> Any:
        """guard: ein (argPos, art) oder eine Liste davon."""
        req: dict = {"op": "call", "fn": fn, "args": list(args)}
        if guard is not None:
            req["guard"] = [list(g) for g in guard] if guard and isinstance(guard[0], (list, tuple)) else list(guard)
        return self._request(req)

    def batch(self, steps: list[dict]) -> list[Any]:
        return self._request({"op": "batch", "steps": steps})

    def rec(self, event_id: int, value: int | None = None) -> int:
        return self._request({"op": "rec", "event": event_id, "value": value})

    def ping(self) -> dict:
        return self._request({"op": "ping"})

    def dir(self, mod: str) -> list[str]:
        return self._request({"op": "dir", "mod": mod})
