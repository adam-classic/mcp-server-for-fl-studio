"""Baut den Handbuch-Index: crawlt das englische FL-Studio-Handbuch und schreibt manual.db (FTS5).

Aufruf: uv run tools/build_manual_index.py [--ziel ORDNER]
Nur Standardbibliothek. Höflich: robots.txt wird beachtet, höchstens 2 Anfragen pro Sekunde, ehrlicher User-Agent.
Der Index entsteht in einer Temp-Datei im Zielordner und ersetzt manual.db erst am Ende atomar. Mit --ziel entsteht er
in ORDNER/manual.db (Update-Prüfung, Task U: der Zwischenordner); die manual.db im Datenordner bleibt dann, wie sie ist.
Ohne --ziel bricht der Lauf ab, wenn er weniger als 90 % der Seiten des bisherigen Index liest; der bleibt dann.

Neben der Tabelle seiten (titel, url, text; unverändert) steht die Tabelle links (von, nach): je Seite die Handbuch-Seiten,
auf die sie verlinkt (normalisiert wie die Adressen in seiten). Ein älterer Index ohne links liest sich wie bisher.
"""

import argparse
import contextlib
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit

BASE = "https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/"
# Die Startseite ".../html/" leitet auf eine 404-Seite um; bekannte Kapitelseiten dienen als zusätzliche Einstiege.
SEEDS = [BASE] + [BASE + p for p in ("mixer.htm", "playlist.htm", "channelrack.htm", "browser.htm", "pianoroll.htm")]
UA = "fl-studio-mcp-manual-indexer/0.1 (personal, non-commercial)"
DB_DIR = Path.home() / "Library" / "Application Support" / "fl-studio-mcp"
DB = DB_DIR / "manual.db"
MIN_INTERVAL = 0.5   # Sekunden zwischen Anfragen = höchstens 2 pro Sekunde
TIMEOUT = 20
MAX_BYTES = 5_000_000
DDL = "CREATE VIRTUAL TABLE seiten USING fts5(titel, url UNINDEXED, text)"
# Weniger Seiten als so viel des bisherigen Index heißt vermutlich ein halber Crawl: der bisherige bleibt (wie
# update_pruefung.SEITEN_MIN_ANTEIL; Phase 8, TA3-2)
SEITEN_MIN_ANTEIL = 0.9


class _Page(HTMLParser):
    """Sammelt Titel, Text und Links; script/style/nav (und Kopf-/Fußbereiche) werden übersprungen."""
    SKIP = {"script", "style", "nav", "noscript", "header", "footer", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.links, self.parts = "", [], []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def parse(html: str) -> tuple[str, str, list[str]]:
    p = _Page()
    p.feed(html)
    return " ".join(p.title.split()), " ".join(" ".join(p.parts).split()), p.links


def normalize(href: str, current: str) -> str | None:
    """Absolute URL ohne Fragment/Query, nur wenn sie unter BASE liegt und auf .htm/.html endet. Der Pfad ist kanonisch
    kodiert: „ “ und „%20“ ergeben dieselbe, abrufbare Adresse; erlaubte Zeichen wie „!“ bleiben (Phase 8, TA3-3)."""
    url = urldefrag(urljoin(current, href.strip()))[0]
    s = urlsplit(url)
    url = "%s://%s%s" % (s.scheme, s.netloc, quote(unquote(s.path), safe="/:@!$&'()*+,;="))
    pfad = unquote(s.path)
    if not url.startswith(BASE) or not pfad.lower().endswith((".htm", ".html")):
        return None
    if any(seg in (".", "..") for seg in pfad.split("/")):   # auch %2e%2e
        return None
    return url


def fetch(url: str, opener=urllib.request.urlopen) -> tuple[str, str] | None:
    """(Endadresse nach Weiterleitungen, Text) oder None (Fehler/kein 200/zu groß); ein zweiter Versuch bei Fehlern."""
    for versuch in (1, 2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with opener(req, timeout=TIMEOUT) as r:
                if r.status != 200:
                    return None
                raw = r.read(MAX_BYTES)
                return r.geturl(), raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code < 500:   # 404 & Co. ändern sich beim zweiten Versuch nicht
                return None
        except Exception:
            pass
        if versuch == 1:
            time.sleep(2)
    return None


def fetch_page(url: str, rp, opener=urllib.request.urlopen) -> tuple[str | None, str | None, bool]:
    """(Endadresse, Text, Weiterleitung_verweigert). Eine Weiterleitung, die BASE verlässt oder die robots.txt
    verbietet, wird nicht gespeichert."""
    got = fetch(url, opener)
    if got is None:
        return None, None, False
    final, html = got
    if final != url:
        n = normalize(final, final)
        if n is None or not rp.can_fetch(UA, n):
            return None, None, True
        final = n
    return final, html, False


def crawl(max_pages: int = 3000) -> tuple[list[tuple[str, str, str]], int, int, dict[str, list[str]], int]:
    """(Seiten, übersprungen, davon Weiterleitungen verweigert, Links je gespeicherter Seite, Abrufe fehlgeschlagen).
    Übersprungen: robots.txt verbietet die Adresse oder die Weiterleitung. Fehlgeschlagen: der Abruf brachte keine
    Seite (Netz weg, Server-Fehler, kein 200, zu groß, toter Link); viele davon heißen: der Index ist nur halb."""
    rp = urllib.robotparser.RobotFileParser()
    # Selbst laden (mit unserem User-Agent): rp.read() schickt Pythons Standard-UA, den Cloudflare mit 403 abweist,
    # und 403 liest der Parser als "alles verboten".
    robots = fetch(BASE.split("/fl-studio")[0] + "/robots.txt")
    if robots is None:
        sys.exit("robots.txt nicht lesbar. Abbruch, es wird nichts gecrawlt.")
    rp.parse(robots[1].splitlines())
    if not rp.can_fetch(UA, BASE):
        sys.exit("robots.txt verbietet das Crawlen von %s. Abbruch." % BASE)
    queue, seen, pages, skipped, refused, verweise, fehlgeschlagen = list(SEEDS), set(SEEDS), [], 0, 0, {}, 0
    last = 0.0
    while queue and len(seen) <= max_pages:
        url = queue.pop(0)
        if not rp.can_fetch(UA, url):
            skipped += 1
            continue
        time.sleep(max(0.0, last + MIN_INTERVAL - time.monotonic()))
        final, html, weg = fetch_page(url, rp)
        last = time.monotonic()
        if html is None:
            skipped += weg
            refused += weg
            fehlgeschlagen += not weg
            continue
        titel, text, links = parse(html)
        # relative Links gelten ab der Zieladresse einer Weiterleitung (final), wie im Browser
        if text:
            pages.append((titel or final, final, text))
            verweise[final] = sorted({n for n in (normalize(href, final) for href in links) if n})
        for href in links:
            n = normalize(href, final)
            if n and n not in seen:
                seen.add(n)
                queue.append(n)
    return pages, skipped, refused, verweise, fehlgeschlagen


def write_db(pages: list[tuple[str, str, str]], db: Path = DB, links: dict[str, list[str]] | None = None) -> None:
    """Temp-Datei im selben Ordner, danach atomar ersetzen: ein abgebrochener Lauf lässt manual.db heil. links (Seite ->
    verlinkte Seiten) kommt in die Tabelle links (von, nach); ohne links gibt es die Tabelle nicht (wie bisher)."""
    db.parent.mkdir(parents=True, exist_ok=True)
    tmp = db.with_name(db.name + ".tmp-%d" % os.getpid())
    tmp.unlink(missing_ok=True)
    try:
        with contextlib.closing(sqlite3.connect(tmp)) as con:
            con.execute(DDL)
            con.executemany("INSERT INTO seiten (titel, url, text) VALUES (?,?,?)", pages)
            if links is not None:
                con.execute("CREATE TABLE links (von TEXT, nach TEXT)")
                con.executemany("INSERT INTO links (von, nach) VALUES (?,?)",
                                [(von, nach) for von in sorted(links) for nach in links[von]])
            con.commit()
        os.replace(tmp, db)
    finally:
        tmp.unlink(missing_ok=True)
        tmp.with_name(tmp.name + "-journal").unlink(missing_ok=True)


def _seitenzahl(db: Path) -> int:
    """Seiten im vorhandenen Index (schreibgeschützt gelesen); 0 ohne Datei oder unlesbar."""
    if not db.is_file():
        return 0
    try:
        with contextlib.closing(sqlite3.connect("file:%s?mode=ro" % db, uri=True)) as con:
            return con.execute("SELECT count(*) FROM seiten").fetchone()[0]
    except sqlite3.Error:
        return 0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--ziel", type=Path, help="Ordner für manual.db (Standard: der Datenordner)")
    arg = p.parse_args(argv)
    db = arg.ziel / "manual.db" if arg.ziel else DB
    start = time.monotonic()
    pages, skipped, refused, links, fehlgeschlagen = crawl()
    if not pages:
        sys.exit("Keine Seite gespeichert; bestehender Index bleibt unverändert.")
    bisher = 0 if arg.ziel else _seitenzahl(db)       # --ziel: die Update-Prüfung hat ihre eigene Schranke
    if len(pages) < SEITEN_MIN_ANTEIL * bisher:
        sys.exit("Nur %d Seiten gelesen, der bisherige Index hat %d (weniger als %d %%): vermutlich ein halber Crawl "
                 "(Abrufe fehlgeschlagen: %d); bestehender Index bleibt unverändert. Netz prüfen und neu starten."
                 % (len(pages), bisher, 100 * SEITEN_MIN_ANTEIL, fehlgeschlagen))
    write_db(pages, db, links)
    print("Seiten gespeichert: %d, Abrufe fehlgeschlagen: %d, übersprungen: %d (davon Weiterleitungen verweigert: %d), "
          "Dauer: %.0f s, Ziel: %s" % (len(pages), fehlgeschlagen, skipped, refused, time.monotonic() - start, db))
    if fehlgeschlagen:
        print("Achtung: %d Abrufe ohne Seite (Netz, Server oder tote Links). Sind es viele, ist der Index vermutlich "
              "nur halb: Seitenzahl mit dem bisherigen Index vergleichen (die Update-Prüfung übernimmt unter 90 %% "
              "der bisherigen Seiten nicht)." % fehlgeschlagen, file=sys.stderr)


if __name__ == "__main__":
    main()
