"""Bilder und Maus unter Windows (Plan docs/superpowers/plans/2026-11-19-windows.md, W7.1).

Ersatz für die Quartz-Schicht in routes/fenster.py: Fensterbild (PrintWindow), PNG schreiben und lesen (zlib, ohne
neues Paket), Zeiger setzen und bewegen, Klicken und Ziehen über SendInput. Jede eigene Maus-Eingabe trägt
w32.FL_MCP_MARKE (der Lauscher zählt sie nicht als fremd). Gemessen 19.11.: FL nimmt Klicks erst an, wenn der Zeiger
vorher kurz an der Stelle stand; Drücken und Loslassen gehen ohne Bewegungs-Anteil (w32.maus).

Koordinaten sind echte Bildschirmpixel (Prozess DPI-bewusst, w32.dpi_bewusst); am Mac waren es Punkte. Die Karten
und Referenzbilder unter data/windows/ werden unter Windows neu gemessen."""

import struct
import time
import zlib

from fl_mcp.windows import w32

ZEIGER_WARTEN = 0.12       # s: Zeiger an die Stelle, warten, dann drücken (gemessen am Menü)


def _routes():
    from fl_mcp.routes import fenster
    return fenster


# --- PNG ---

def png_aus_rgba(b: int, h: int, rgba: bytes) -> bytes:
    """RGBA (oben zuerst, ohne Lücken) als PNG (Farbtyp 6, ohne Filter)."""
    roh = b"".join(b"\x00" + rgba[j * 4 * b:(j + 1) * 4 * b] for j in range(h))

    def stueck(art: bytes, daten: bytes) -> bytes:
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + stueck(b"IHDR", struct.pack(">IIBBBBB", b, h, 8, 6, 0, 0, 0))
            + stueck(b"IDAT", zlib.compress(roh, 6)) + stueck(b"IEND", b""))


def rgba_aus_png(daten: bytes) -> tuple[int, int, bytes]:
    """PNG (8 Bit, RGB oder RGBA, ohne Zeilensprung) → (breite, hoehe, RGBA). Andere Formate und beschädigte Dateien:
    ValueError (Prüfung W4–W8, Hinweis 11)."""
    try:
        b, h, rgba = _rgba_aus_png(daten)
    except (struct.error, zlib.error, IndexError, TypeError) as e:
        raise ValueError("PNG beschädigt (%s)" % e) from None
    if len(rgba) != 4 * b * h:
        raise ValueError("PNG beschädigt (%d statt %d Bytes)" % (len(rgba), 4 * b * h))
    return b, h, rgba


def _rgba_aus_png(daten: bytes) -> tuple[int, int, bytes]:
    if daten[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("kein PNG")
    i, idat, kopf = 8, b"", None
    while i < len(daten):
        n, art = struct.unpack(">I4s", daten[i:i + 8])
        inhalt = daten[i + 8:i + 8 + n]
        if art == b"IHDR":
            kopf = struct.unpack(">IIBBBBB", inhalt)
        elif art == b"IDAT":
            idat += inhalt
        i += 12 + n
    b, h, tiefe, farbe, _, _, sprung = kopf
    if tiefe != 8 or farbe not in (2, 6) or sprung:
        raise ValueError("PNG-Format nicht unterstützt (Tiefe %d, Farbtyp %d)" % (tiefe, farbe))
    bpp = 4 if farbe == 6 else 3
    roh, zeile, vorher, out = zlib.decompress(idat), b * bpp, bytearray(b * bpp), bytearray()
    for j in range(h):
        f, z = roh[j * (zeile + 1)], bytearray(roh[j * (zeile + 1) + 1:(j + 1) * (zeile + 1)])
        for x in range(zeile):
            a = z[x - bpp] if x >= bpp else 0
            c = vorher[x - bpp] if x >= bpp else 0
            if f == 1:
                z[x] = (z[x] + a) & 0xFF
            elif f == 2:
                z[x] = (z[x] + vorher[x]) & 0xFF
            elif f == 3:
                z[x] = (z[x] + (a + vorher[x]) // 2) & 0xFF
            elif f == 4:
                p = a + vorher[x] - c
                pa, pb, pc = abs(p - a), abs(p - vorher[x]), abs(p - c)
                z[x] = (z[x] + (a if pa <= pb and pa <= pc else vorher[x] if pb <= pc else c)) & 0xFF
        out += z if bpp == 4 else b"".join(bytes(z[k:k + 3]) + b"\xff" for k in range(0, zeile, 3))
        vorher = z
    return b, h, bytes(out)


def _bgra_zu_rgba(px: bytes) -> bytes:
    a = bytearray(px)
    a[0::4], a[2::4] = px[2::4], px[0::4]
    a[3::4] = b"\xff" * (len(px) // 4)
    return bytes(a)


# --- Ersatz für fenster._aufnahme, _png, _png_aus, _referenz ---

def aufnahme(fid: int):
    """fenster._aufnahme: Bild genau dieses Fensters; None ohne Bild oder bei ganz schwarzem Bild (PrintWindow liefert
    bei manchen Fenstern nur Schwarz: das gilt als nicht gesehen, nie als „gleich“)."""
    r = w32.fenster_bild(fid)
    if r is None:
        return None
    b, h, px = r
    if b <= 0 or h <= 0 or not (any(px[0::4]) or any(px[1::4]) or any(px[2::4])):
        return None
    rgba = _bgra_zu_rgba(px)
    f = _routes()
    faktor = min(1.0, f.BILD_MAX / max(b, h))
    if faktor < 1.0:
        pb, ph = max(1, round(b * faktor)), max(1, round(h * faktor))
        png = png_aus_rgba(pb, ph, _bgra_zu_rgba(w32.skalieren(px, b, h, pb, ph)))
    else:
        pb, ph, png = b, h, png_aus_rgba(b, h, rgba)
    return f.Bild(png, (pb, ph), b, h, rgba, 4 * b)


def aufnahmen_versetzt(fid: int, groesse: tuple, versaetze=()) -> tuple:
    """fenster._aufnahmen_versetzt: Unter Windows ist ein Punkt ein Pixel, einen halben gibt es nicht."""
    return ()


def png(bild) -> bytes:
    """fenster._png / clicks._png: das PNG eines Bilds (unter Windows trägt jedes Bild seins schon)."""
    return bild.png if hasattr(bild, "png") else png_aus_rgba(bild.breite, bild.hoehe, bild.rgba)


def png_aus(a) -> bytes:
    return png_aus_rgba(a.breite, a.hoehe, a.rgba)


def referenz(name: str):
    """fenster._referenz: ein Referenzbild der Windows-Tabelle (data/windows/fenster/) als Pixel."""
    f = _routes()
    try:
        b, h, rgba = rgba_aus_png((f.ORDNER / name).read_bytes())
    except (OSError, ValueError) as e:
        raise f.FensterFehler("Referenzbild %s ist nicht lesbar (%s)." % (name, e)) from None
    return f.Ausschnitt(b, h, rgba)


# --- Maus ---

def maus_ort() -> tuple:
    x, y = w32.maus_ort()
    return float(x), float(y)


def maus_setzen(x: float, y: float) -> None:
    """fenster._maus_setzen. Am Mac erzeugt das Setzen kein Ereignis; unter Windows ist es eine eigene Eingabe (mit
    Marke) und zählt darum als Claudes eigene Maus (sonst hielte die Gegenprobe des Lauschers sie für fremd)."""
    f = _routes()
    try:
        w32.maus(int(round(x)), int(round(y)), w32.MAUS_BEWEGT)
    finally:
        f.EIGENE_MAUS = time.monotonic()


def maus_bewegen(x: float, y: float) -> None:
    f = _routes()
    try:
        w32.maus(int(round(x)), int(round(y)), w32.MAUS_BEWEGT)
    finally:
        f.EIGENE_MAUS = time.monotonic()


ZEIGER_TOLERANZ = 1.0       # Pixel: so weit darf der Zeiger vor dem Drücken von der Zielstelle abweichen


def vor_dem_druecken(px: int, py: int, pid: int | None = None, t0: float | None = None) -> None:
    """Direkt vor dem Drücken (nach Bewegen und Warten): Der Zeiger steht noch an (px, py), dort liegt ein Fenster von
    FL (pid), FL ist vorne und seit t0 hat niemand Maus oder Tastatur benutzt. Sonst KlickAbgebrochen, nichts gedrückt.
    Grund (Prüfung W4–W8, Blocker 1): Drücken und Loslassen gehen unter Windows dorthin, wo der Zeiger gerade steht."""
    from fl_mcp.windows import fenster as wf
    f = _routes()
    ort = maus_ort()
    if abs(ort[0] - px) > ZEIGER_TOLERANZ or abs(ort[1] - py) > ZEIGER_TOLERANZ:
        raise f.KlickAbgebrochen("Der Zeiger steht nicht mehr an der Zielstelle (%g, %g statt %d, %d); nichts geklickt."
                                 % (ort[0], ort[1], px, py))
    if not wf.fl_vorne():
        raise f.KlickAbgebrochen("FL ist nicht mehr vorne; nichts geklickt.")
    grund = f.unruhe(t0)
    if grund is not None:
        raise f.KlickAbgebrochen("Gerade wird Maus oder Tastatur benutzt (%s); nichts geklickt." % grund[0])
    fl = wf._fl_pid() if pid is None else pid
    if wf.treffer_pid(px, py) != fl:
        raise f.KlickAbgebrochen("An der Stelle (%d, %d) liegt kein FL-Fenster mehr; nichts geklickt." % (px, py))
    from fl_mcp.windows import prozess
    prozess.rechte_fuer(fl)             # FL als Administrator: Windows verwürfe den Klick still


def _senden(px: int, py: int, art: int) -> None:
    if w32.maus(px, py, art) != 1:
        raise _routes().KlickAbgebrochen("Windows hat das Maus-Ereignis nicht angenommen; FL hat den Klick womöglich "
                                         "nicht bekommen.")


def klick(x: float, y: float, taste: str = "links", anzahl: int = 1) -> None:
    """fenster._klick: Zeiger hin, kurz warten, prüfen (vor_dem_druecken), dann taste (links/rechts) anzahl-mal (1 oder
    2) drücken und loslassen. Das Loslassen kommt immer. Andere Taste oder Anzahl: ValueError, nichts gesendet."""
    if taste not in ("links", "rechts") or type(anzahl) is not int or anzahl not in (1, 2):
        raise ValueError("Klick-Art unbekannt (taste %r, anzahl %r)" % (taste, anzahl))
    runter, hoch = ((w32.MAUS_RECHTS_RUNTER, w32.MAUS_RECHTS_HOCH) if taste == "rechts"
                    else (w32.MAUS_RUNTER, w32.MAUS_HOCH))
    f = _routes()
    px, py = int(round(x)), int(round(y))
    try:
        f.EIGENE_MAUS = time.monotonic()
        t0 = time.monotonic()
        _senden(px, py, w32.MAUS_BEWEGT)
        time.sleep(ZEIGER_WARTEN)
        vor_dem_druecken(px, py, t0=t0)
        for _ in range(anzahl):
            try:
                _senden(px, py, runter)
                time.sleep(f.GEDRUECKT)
            finally:
                w32.maus(px, py, hoch)          # das Loslassen kommt immer, auch wenn Windows das Drücken ablehnte
    finally:
        f.EIGENE_MAUS = time.monotonic()


def ziehen(x0: float, y0: float, x1: float, y1: float) -> None:
    """fenster._ziehen: bei (x0, y0) drücken, in ZIEH_SCHRITTE Schritten nach (x1, y1), loslassen. Hat jemand den Zeiger
    bewegt, wird dort losgelassen und abgebrochen (ZiehenAbgebrochen). Das Loslassen kommt immer."""
    f = _routes()
    ort = (float(round(x0)), float(round(y0)))
    f.EIGENE_MAUS = t0 = time.monotonic()
    _senden(int(ort[0]), int(ort[1]), w32.MAUS_BEWEGT)
    time.sleep(ZEIGER_WARTEN)
    vor_dem_druecken(int(ort[0]), int(ort[1]), t0=t0)
    _senden(int(ort[0]), int(ort[1]), w32.MAUS_RUNTER)
    try:
        for i in range(1, f.ZIEH_SCHRITTE + 1):
            time.sleep(f.GEDRUECKT)
            jetzt = maus_ort()
            if not f._nah(jetzt, ort):
                ort = jetzt
                raise f.ZiehenAbgebrochen("Die Maus wurde während des Ziehens bewegt; bei (%g, %g) losgelassen, nach %d "
                                          "von %d Zieh-Schritten." % (jetzt[0], jetzt[1], i - 1, f.ZIEH_SCHRITTE))
            ort = (float(round(x0 + (x1 - x0) * i / f.ZIEH_SCHRITTE)), float(round(y0 + (y1 - y0) * i / f.ZIEH_SCHRITTE)))
            w32.maus(int(ort[0]), int(ort[1]), w32.MAUS_BEWEGT)
        time.sleep(f.GEDRUECKT)
    finally:
        w32.maus(int(ort[0]), int(ort[1]), w32.MAUS_HOCH)
        f.EIGENE_MAUS = time.monotonic()


def karten_png(pfad, mtime: float):
    """clicks._png: ein Referenzbild einer Karte als Pixel (Ausschnitt)."""
    from fl_mcp.routes import clicks
    try:
        b, h, rgba = rgba_aus_png(pfad.read_bytes())
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise clicks.KartenFehler("Referenzbild %s ist kein lesbares PNG (%s)." % (pfad.name, e)) from None
    return _routes().Ausschnitt(b, h, rgba)


def _fokus():
    from fl_mcp.windows import fenster as wf
    try:
        return next((f for f in wf._fakten(wf._fl_fenster()) if f["fokus"]), None)
    except Exception:           # wie am Mac: unlesbar heißt None
        return None


def fokus_titel() -> str | None:
    """clicks._ax_fokus_titel: Titel von FLs aktivem Fenster, None ohne oder unlesbar."""
    f = _fokus()
    return None if f is None else f["titel"]


def fokus_rahmen() -> tuple | None:
    f = _fokus()
    return None if f is None else f["rahmen"]


def ax_aktionen(_el) -> list[str]:
    """fenster._ax_aktionen: Windows kennt keine AX-Aktionen (AXRaise usw.); leer heißt „geht nicht“."""
    return []
