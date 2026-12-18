"""Handbuch-Wissen: Volltextsuche im lokalen FL-Handbuch-Index (SQLite FTS5), gebaut von tools/build_manual_index.py."""

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

DEFAULT_DB = Path.home() / "Library" / "Application Support" / "fl-studio-mcp" / "manual.db"
GLOSSAR = Path(__file__).resolve().parents[2] / "data" / "glossar.json"
SNIPPET_MAX = 300


def _norm(s: str) -> str:
    s = s.casefold()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


@lru_cache(maxsize=1)
def _de_to_en() -> dict[str, tuple[str, ...]]:
    """Normiertes deutsches Wort -> englische Glossar-Schlüssel (Handbuch ist englisch, Anfragen deutsch)."""
    g = json.loads(GLOSSAR.read_text(encoding="utf-8"))
    pairs = [(de, key) for key, de in {**g.get("verben", {}), **g.get("woerter", {})}.items()]
    pairs += [(m["de"], m["en"].casefold()) for m in g.get("module", {}).values()]
    out: dict[str, list[str]] = {}
    for de, en in pairs:
        for wort in de.split("/"):
            k = _norm(wort.strip())
            if k and en not in out.setdefault(k, []):
                out[k].append(en)
    return {k: tuple(v) for k, v in out.items()}


def expand_terms(query: str) -> list[str]:
    """Wörter der Anfrage (klein) plus englische Glossar-Schlüssel zu deutschen Wörtern, ohne Dubletten."""
    terms: list[str] = []
    for w in re.findall(r"\w+", query):
        for t in (w.casefold(), *_de_to_en().get(_norm(w), ())):
            if t not in terms:
                terms.append(t)
    return terms


def match_expression(terms: list[str]) -> str:
    """FTS5-MATCH aus Wörtern: jedes in Anführungszeichen (Operatoren wie AND, -, * werden so zu Text), mit OR
    verbunden; bm25 reiht Seiten mit mehr Treffern nach oben. Anführungszeichen im Wort fallen weg."""
    quoted = ['"%s"' % t.replace('"', "") for t in terms if t.replace('"', "")]
    return " OR ".join(quoted)


def index_vorhanden(db_path: str | Path | None = None) -> bool:
    return Path(db_path or DEFAULT_DB).is_file()


def seiten(db_path: str | Path | None = None) -> list[dict] | None:
    """Alle Seiten des Index ({titel, url, text}), schreibgeschützt gelesen; None, wenn der Index fehlt (für den
    Abdeckungsbericht: Ist das Handbuch vollständig?)."""
    path = Path(db_path or DEFAULT_DB)
    if not path.is_file():
        return None
    con = sqlite3.connect("file:%s?mode=ro" % path.as_posix().replace("?", "%3f").replace("#", "%23"), uri=True)
    try:
        rows = con.execute("SELECT titel, url, text FROM seiten").fetchall()
    finally:
        con.close()
    return [{"titel": t, "url": u, "text": x} for t, u, x in rows]


def links(db_path: str | Path | None = None) -> list[tuple[str, str]] | None:
    """Die Verweise des Index als (von, nach), schreibgeschützt gelesen (Tabelle links, tools/build_manual_index.py);
    None, wenn der Index oder die Tabelle fehlt (ein Index von vor Task U). Für den Abdeckungsbericht."""
    path = Path(db_path or DEFAULT_DB)
    if not path.is_file():
        return None
    con = sqlite3.connect("file:%s?mode=ro" % path.as_posix().replace("?", "%3f").replace("#", "%23"), uri=True)
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'links'").fetchone() is None:
            return None
        return [(v, n) for v, n in con.execute("SELECT von, nach FROM links ORDER BY von, nach")]
    finally:
        con.close()


def search_manual(query: str, limit: int = 5, *, db_path: str | Path | None = None) -> list[dict]:
    """Treffer {titel, url, ausschnitt (max 300 Zeichen)}; fehlender Index oder leere Anfrage ergibt []."""
    expr = match_expression(expand_terms(query))
    path = Path(db_path or DEFAULT_DB)
    if not expr or not path.is_file():
        return []
    # Schreibgeschützt öffnen: die Suche ändert den Index nie.
    con = sqlite3.connect("file:%s?mode=ro" % path.as_posix().replace("?", "%3f").replace("#", "%23"), uri=True)
    try:
        rows = con.execute(
            "SELECT titel, url, snippet(seiten, 2, '', '', ' … ', 40) FROM seiten WHERE seiten MATCH ? "
            "ORDER BY bm25(seiten, 10.0, 0.0, 1.0) LIMIT ?", (expr, int(limit))).fetchall()
    finally:
        con.close()
    return [{"titel": t, "url": u, "ausschnitt": " ".join(s.split())[:SNIPPET_MAX]} for t, u, s in rows]
