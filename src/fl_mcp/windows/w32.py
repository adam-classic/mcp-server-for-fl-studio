"""Dünne ctypes-Schicht zu Win32 (Plan 2026-11-19-windows.md, „Grundregeln der Schicht“).

Jeder echte Windows-Aufruf des Windows-Teils steht nur hier, jede Funktion ist dünn (ein Aufruf, Typen umwandeln).
DLLs werden erst beim Aufruf geladen: Der Import dieser Datei ruft nichts auf, auch nicht auf dem Mac.
tests/windows/conftest.py ersetzt jede öffentliche Funktion hier durch einen lauten Wächter."""

import ctypes


import uuid

FOLDERID_DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"


def _dll(name: str):
    """Lädt eine Windows-DLL beim ersten Gebrauch (use_last_error für ctypes.get_last_error)."""
    return ctypes.WinDLL(name, use_last_error=True)


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    u = uuid.UUID(text)
    return _GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
ERROR_ACCESS_DENIED = 5
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20          # TOKEN_INFORMATION_CLASS.TokenElevation


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ProcessID", ctypes.c_uint32),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_uint32),
                ("cntThreads", ctypes.c_uint32), ("th32ParentProcessID", ctypes.c_uint32),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_wchar * 260)]


def _kernel32():
    k = _dll("kernel32")
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.OpenProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_void_p]
    k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return k


def prozesse() -> list[tuple[int, str]]:
    """(pid, Programmname) aller Prozesse (Toolhelp32, nur lesen)."""
    k = _kernel32()
    snap = k.CreateToolhelp32Snapshot(0x2, 0)                 # TH32CS_SNAPPROCESS
    if snap in (None, ctypes.c_void_p(-1).value):
        raise OSError("CreateToolhelp32Snapshot scheiterte (%d)" % ctypes.get_last_error())
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        liste, ok = [], k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            liste.append((int(e.th32ProcessID), e.szExeFile))
            ok = k.Process32NextW(snap, ctypes.byref(e))
        return liste
    finally:
        k.CloseHandle(snap)


def programm_pfad(pid: int) -> str | None:
    """Voller Programmpfad von pid (QueryFullProcessImageNameW); None, wenn es pid nicht gibt oder kein Zugriff."""
    k = _kernel32()
    h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return None
    try:
        puffer, n = ctypes.create_unicode_buffer(32768), ctypes.c_uint32(32768)
        return puffer.value if k.QueryFullProcessImageNameW(h, 0, puffer, ctypes.byref(n)) else None
    finally:
        k.CloseHandle(h)


def lebt(pid: int) -> bool:
    """Läuft pid noch (GetExitCodeProcess == STILL_ACTIVE)? Nie os.kill: das wäre unter Windows Strg+C oder ein Beenden."""
    k = _kernel32()
    h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED   # es gibt ihn, wir dürfen nur nicht hinein
    try:
        code = ctypes.c_uint32()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def ist_erhoeht(pid: int) -> bool | None:
    """Läuft pid mit Administratorrechten (TokenElevation)? None: nicht lesbar (z. B. Zugriff verweigert)."""
    k, a = _kernel32(), _dll("advapi32")
    a.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    a.GetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return None
    token = ctypes.c_void_p()
    try:
        if not a.OpenProcessToken(h, TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            wert, laenge = ctypes.c_uint32(), ctypes.c_uint32()
            if not a.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(wert), 4, ctypes.byref(laenge)):
                return None
            return bool(wert.value)
        finally:
            k.CloseHandle(token)
    finally:
        k.CloseHandle(h)


# --- Fenster (W4.1) ---

DPI_PRO_MONITOR_V2 = -4               # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
GW_OWNER = 4
GA_ROOT = 2
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_EX_TOPMOST = 0x8
# Klickdurchlässig ist ein Fenster oberster Ebene nur mit beiden Stilen (Windows: ein geschichtetes Fenster mit
# WS_EX_TRANSPARENT reicht Mausereignisse an das Fenster darunter weiter). Gemessen am E-Termin 4.12.2026: die
# Computer-Use-Ebene der Claude-App (claude.exe, Chrome_WidgetWin_1, topmost, ganzer Bildschirm) trägt genau diese.
WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
# Marke in dwExtraInfo jeder eigenen Eingabe (SendInput): Der Lauscher zählt so markierte Ereignisse nicht als fremd.
# Das Injected-Flag reicht nicht, das tragen auch Diktier-Programme (Wispr Flow) und deren Text zählt als Tippen.
FL_MCP_MARKE = 0x464C4D43             # "FLMC"
_ENUM = None


def _user32():
    u = _dll("user32")
    u.GetWindow.restype = u.GetForegroundWindow.restype = u.WindowFromPoint.restype = ctypes.c_void_p
    u.GetAncestor.restype = u.MonitorFromPoint.restype = ctypes.c_void_p
    u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    for f in (u.IsWindowVisible, u.IsIconic, u.IsWindowEnabled, u.SetForegroundWindow, u.BringWindowToTop):
        f.argtypes = [ctypes.c_void_p]
    u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.GetClassNameW.argtypes = u.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.GetGUIThreadInfo.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    u.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    u.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    u.AttachThreadInput.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int]
    u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return u


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("hwndActive", ctypes.c_void_p),
                ("hwndFocus", ctypes.c_void_p), ("hwndCapture", ctypes.c_void_p), ("hwndMenuOwner", ctypes.c_void_p),
                ("hwndMoveSize", ctypes.c_void_p), ("hwndCaret", ctypes.c_void_p), ("rcCaret", _RECT)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", ctypes.c_uint32)]


def dpi_bewusst() -> int:
    """Macht den Prozess DPI-bewusst je Monitor (V2): Rahmen, Bilder und Klicks sind dann echte Bildschirmpixel. War
    das schon gesetzt (Windows erlaubt es nur einmal), bleibt es; zurück kommt die gültige Stufe (2 = je Monitor)."""
    u = _user32()
    u.SetProcessDpiAwarenessContext(ctypes.c_void_p(DPI_PRO_MONITOR_V2))
    return int(u.GetAwarenessFromDpiAwarenessContext(u.GetThreadDpiAwarenessContext()))


def _rahmen(u, h) -> tuple:
    r = _RECT()
    dwm = _dll("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
    if dwm.DwmGetWindowAttribute(h, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        u.GetWindowRect(h, ctypes.byref(r))
    return float(r.left), float(r.top), float(r.right - r.left), float(r.bottom - r.top)


def _verborgen(h) -> bool:
    """Von DWM verborgen (anderer virtueller Desktop, „cloaked“)?"""
    wert = ctypes.c_int()
    dwm = _dll("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
    return dwm.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(wert), 4) == 0 and wert.value != 0


def _text(f, h) -> str:
    b = ctypes.create_unicode_buffer(512)
    f(h, b, 512)
    return b.value


def durchlaessig(exstil: int) -> bool:
    """Nimmt ein Fenster mit diesem erweiterten Stil keine Klicks an (WS_EX_TRANSPARENT und WS_EX_LAYERED)?"""
    return exstil & (WS_EX_TRANSPARENT | WS_EX_LAYERED) == WS_EX_TRANSPARENT | WS_EX_LAYERED


def fenster_liste(nur_sichtbar: bool = False) -> list[dict]:
    """Alle Fenster oberster Ebene, vorne zuerst (EnumWindows): hwnd, pid, tid, klasse, titel, sichtbar, minimiert,
    verborgen, aktiv (nicht gesperrt), besitzer, oben (WS_EX_TOPMOST), durchlaessig (klickdurchlässig, durchlaessig()),
    rahmen (x, y, breite, hoehe in Pixeln)."""
    u = _user32()
    hwnds = []
    rueckruf = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda h, _: hwnds.append(h) or 1)
    u.EnumWindows(rueckruf, None)
    liste = []
    for h in hwnds:
        sichtbar = bool(u.IsWindowVisible(h))
        if nur_sichtbar and not sichtbar:
            continue
        pid = ctypes.c_uint32()
        tid = u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        exstil = u.GetWindowLongW(h, GWL_EXSTYLE)
        liste.append({"hwnd": int(h), "pid": int(pid.value), "tid": int(tid), "klasse": _text(u.GetClassNameW, h),
                      "titel": _text(u.GetWindowTextW, h), "sichtbar": sichtbar, "minimiert": bool(u.IsIconic(h)),
                      "verborgen": _verborgen(h), "aktiv": bool(u.IsWindowEnabled(h)),
                      "besitzer": int(u.GetWindow(h, GW_OWNER) or 0),
                      "oben": bool(exstil & WS_EX_TOPMOST), "durchlaessig": durchlaessig(exstil),
                      "rahmen": _rahmen(u, h)})
    return liste


def rahmen(hwnd: int) -> tuple:
    return _rahmen(_user32(), hwnd)


def vorne_hwnd() -> int:
    """Das Vordergrundfenster (0: keins, z. B. während des Wechsels)."""
    return int(_user32().GetForegroundWindow() or 0)


def pid_von(hwnd: int) -> int:
    pid = ctypes.c_uint32()
    _user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def aktives_fenster(tid: int) -> int:
    """Das aktive Fenster des Fadens tid (GetGUIThreadInfo); 0, wenn der Faden nicht im Vordergrund ist."""
    g = _GUITHREADINFO()
    g.cbSize = ctypes.sizeof(g)
    return int(g.hwndActive or 0) if _user32().GetGUIThreadInfo(tid, ctypes.byref(g)) else 0


def nach_vorne(hwnd: int) -> bool:
    """Holt hwnd nach vorne (SetForegroundWindow; dafür kurz an die Eingabe des Vordergrund-Fadens gehängt). Ändert keine
    Systemeinstellung. True, wenn es danach vorne ist."""
    u, k = _user32(), _kernel32()
    vorne = u.GetForegroundWindow()
    fremd = u.GetWindowThreadProcessId(vorne, None) if vorne else 0
    ich = k.GetCurrentThreadId()
    angehaengt = bool(fremd and fremd != ich and u.AttachThreadInput(ich, fremd, 1))
    try:
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if angehaengt:
            u.AttachThreadInput(ich, fremd, 0)
    return int(u.GetForegroundWindow() or 0) == int(hwnd)


def fenster_an(x: float, y: float) -> int:
    """Das oberste Fenster (oberste Ebene) an Bildschirmpunkt (x, y); 0, wenn keins."""
    u = _user32()
    u.WindowFromPoint.argtypes = [_POINT]
    h = u.WindowFromPoint(_POINT(int(x), int(y)))
    return int(u.GetAncestor(h, GA_ROOT) or 0) if h else 0


def arbeitsbereich(x: float, y: float) -> tuple | None:
    """(x, y, breite, hoehe) des Arbeitsbereichs (ohne Taskleiste) des Monitors an (x, y); None außerhalb jedes Monitors."""
    u = _user32()
    u.MonitorFromPoint.argtypes = [_POINT, ctypes.c_uint32]
    m = u.MonitorFromPoint(_POINT(int(x), int(y)), 0)          # MONITOR_DEFAULTTONULL
    if not m:
        return None
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    if not u.GetMonitorInfoW(m, ctypes.byref(mi)):
        return None
    w = mi.rcWork
    return float(w.left), float(w.top), float(w.right - w.left), float(w.bottom - w.top)


def taste_unten(vk: int) -> bool:
    """Ist die Taste (virtueller Code, auch Maustasten 1, 2, 4) gerade gedrückt (GetAsyncKeyState)?"""
    return bool(_dll("user32").GetAsyncKeyState(int(vk)) & 0x8000)


def letzte_eingabe_alter() -> float:
    """Sekunden seit der letzten Eingabe in der Sitzung (GetLastInputInfo; zählt auch eigene und eingefügte)."""
    class _LII(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("dwTime", ctypes.c_uint32)]
    lii = _LII()
    lii.cbSize = ctypes.sizeof(lii)
    if not _dll("user32").GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    k = _kernel32()
    k.GetTickCount.restype = ctypes.c_uint32
    return ((k.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0


def eingabe_desktop() -> str:
    """Name des Desktops, der gerade Eingaben bekommt: „Default“ normal, „Winlogon“ bei gesperrtem Bildschirm; „“ wenn
    nicht lesbar (dann gilt er als gesperrt)."""
    u = _dll("user32")
    u.OpenInputDesktop.restype = ctypes.c_void_p
    u.GetUserObjectInformationW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
                                            ctypes.c_void_p]
    u.CloseDesktop.argtypes = [ctypes.c_void_p]
    d = u.OpenInputDesktop(0, False, 0x0001)                  # DESKTOP_READOBJECTS
    if not d:
        return ""
    try:
        b = ctypes.create_unicode_buffer(256)
        return b.value if u.GetUserObjectInformationW(d, 2, b, ctypes.sizeof(b), None) else ""
    finally:
        u.CloseDesktop(d)


def bildschirm(x: int, y: int, b: int, h: int) -> bytes:
    """Pixel eines Bildschirm-Rechtecks (BitBlt vom Bildschirm), BGRA, Zeile für Zeile von oben, ohne Lücken. Sieht, was
    auf dem Bildschirm steht (auch FLs Menüfenster, die ganz oben liegen)."""
    u, g = _dll("user32"), _dll("gdi32")
    u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateCompatibleBitmap.restype = ctypes.c_void_p
    g.SelectObject.restype = ctypes.c_void_p
    u.GetDC.argtypes = [ctypes.c_void_p]
    u.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    g.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    g.BitBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                         ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
    g.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
                            ctypes.c_void_p, ctypes.c_uint]
    g.DeleteObject.argtypes = g.DeleteDC.argtypes = [ctypes.c_void_p]
    quelle = u.GetDC(None)
    ziel = g.CreateCompatibleDC(quelle)
    bmp = g.CreateCompatibleBitmap(quelle, b, h)
    alt = g.SelectObject(ziel, bmp)
    gewaehlt = True
    try:
        if not g.BitBlt(ziel, 0, 0, b, h, quelle, x, y, 0x00CC0020):          # SRCCOPY
            raise OSError("BitBlt scheiterte (%d)" % ctypes.get_last_error())
        kopf = (ctypes.c_uint32 * 10)(40, b, ctypes.c_uint32(-h).value, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
        daten = ctypes.create_string_buffer(b * h * 4)
        g.SelectObject(ziel, alt)
        gewaehlt = False
        if g.GetDIBits(ziel, bmp, 0, h, daten, kopf, 0) != h:
            raise OSError("GetDIBits scheiterte")
        return daten.raw
    finally:
        if gewaehlt:            # Prüfung Schritt B, K4: eine gewählte Bitmap löscht DeleteObject nicht (GDI-Leck)
            g.SelectObject(ziel, alt)
        g.DeleteObject(bmp)
        g.DeleteDC(ziel)
        u.ReleaseDC(None, quelle)


def _gdi():
    u, g = _dll("user32"), _dll("gdi32")
    u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateCompatibleBitmap.restype = ctypes.c_void_p
    g.SelectObject.restype = ctypes.c_void_p
    g.CreateDIBSection.restype = ctypes.c_void_p
    for f, a in ((u.GetDC, [ctypes.c_void_p]), (u.ReleaseDC, [ctypes.c_void_p, ctypes.c_void_p]),
                 (g.CreateCompatibleDC, [ctypes.c_void_p]), (g.SelectObject, [ctypes.c_void_p, ctypes.c_void_p]),
                 (g.CreateCompatibleBitmap, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]),
                 (g.DeleteObject, [ctypes.c_void_p]), (g.DeleteDC, [ctypes.c_void_p]),
                 (u.PrintWindow, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]),
                 (g.SetStretchBltMode, [ctypes.c_void_p, ctypes.c_int]),
                 (g.StretchBlt, [ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_void_p] + [ctypes.c_int] * 4
                  + [ctypes.c_uint32]),
                 (g.CreateDIBSection, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_uint32])):
        f.argtypes = a
    return u, g


def _dib(g, dc, b: int, h: int):
    """Eine 32-Bit-DIB oben-zuerst; zurück (Bitmap, Zeiger auf die Pixel)."""
    kopf = (ctypes.c_uint32 * 10)(40, b, ctypes.c_uint32(-h).value, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    zeiger = ctypes.c_void_p()
    bmp = g.CreateDIBSection(dc, kopf, 0, ctypes.byref(zeiger), None, 0)
    if not bmp:
        raise OSError("CreateDIBSection scheiterte")
    return bmp, zeiger


def fenster_bild(hwnd: int) -> tuple[int, int, bytes] | None:
    """Bild genau eines Fensters (PrintWindow mit PW_RENDERFULLCONTENT, auch wenn es verdeckt ist), auf seinen sichtbaren
    Rahmen (DWM) zugeschnitten: (breite, hoehe, BGRA). None, wenn Windows kein Bild liefert."""
    u, g = _gdi()
    wr = _RECT()
    u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    if not u.GetWindowRect(hwnd, ctypes.byref(wr)):
        return None
    wb, wh = wr.right - wr.left, wr.bottom - wr.top
    if wb <= 0 or wh <= 0:
        return None
    sx, sy, sb, sh = (int(v) for v in rahmen(hwnd))
    dx, dy = sx - wr.left, sy - wr.top
    quelle = u.GetDC(None)
    dc = g.CreateCompatibleDC(quelle)
    bmp, zeiger = _dib(g, quelle, wb, wh)
    alt = g.SelectObject(dc, bmp)
    try:
        if not u.PrintWindow(hwnd, dc, 0x2):                             # PW_RENDERFULLCONTENT
            return None
        _dll("gdi32").GdiFlush()            # erst alle GDI-Aufträge abschließen, dann den DIB-Speicher lesen
        roh = ctypes.string_at(zeiger, wb * wh * 4)
    finally:
        g.SelectObject(dc, alt)
        g.DeleteObject(bmp)
        g.DeleteDC(dc)
        u.ReleaseDC(None, quelle)
    sb, sh = min(sb, wb - dx), min(sh, wh - dy)
    zeilen = [roh[((dy + j) * wb + dx) * 4:((dy + j) * wb + dx + sb) * 4] for j in range(sh)]
    return sb, sh, b"".join(zeilen)


def skalieren(px: bytes, b: int, h: int, nb: int, nh: int) -> bytes:
    """BGRA b x h auf nb x nh verkleinern (GDI StretchBlt, HALFTONE: gemittelt, nicht nur jedes n-te Pixel)."""
    u, g = _gdi()
    quelle = u.GetDC(None)
    dc_a, dc_b = g.CreateCompatibleDC(quelle), g.CreateCompatibleDC(quelle)
    bmp_a, za = _dib(g, quelle, b, h)
    bmp_b, zb = _dib(g, quelle, nb, nh)
    ctypes.memmove(za, px, b * h * 4)
    alt_a, alt_b = g.SelectObject(dc_a, bmp_a), g.SelectObject(dc_b, bmp_b)
    try:
        g.SetStretchBltMode(dc_b, 4)                                       # HALFTONE
        g.StretchBlt(dc_b, 0, 0, nb, nh, dc_a, 0, 0, b, h, 0x00CC0020)
        _dll("gdi32").GdiFlush()
        return ctypes.string_at(zb, nb * nh * 4)
    finally:
        g.SelectObject(dc_a, alt_a)
        g.SelectObject(dc_b, alt_b)
        for o in (bmp_a, bmp_b):
            g.DeleteObject(o)
        for d in (dc_a, dc_b):
            g.DeleteDC(d)
        u.ReleaseDC(None, quelle)


MAUS_RUNTER, MAUS_HOCH, MAUS_BEWEGT = 0x0002, 0x0004, 0x0001
MAUS_RECHTS_RUNTER, MAUS_RECHTS_HOCH = 0x0008, 0x0010
MAUS_ABSOLUT = 0x8000 | 0x4000                 # ABSOLUTE | VIRTUALDESK


def maus(x: int, y: int, art: int) -> int:
    """Ein Maus-Ereignis an (x, y) (SendInput, absolute Koordinaten auf dem virtuellen Bildschirm, FL_MCP_MARKE): art
    MAUS_BEWEGT, MAUS_RUNTER oder MAUS_HOCH (linke Taste). Gemessen 19.11.: FLs Menü nimmt einen Klick erst an, wenn der
    Zeiger vorher kurz über dem Eintrag stand; darum bewegt, wartet und klickt der Aufrufer in getrennten Schritten."""
    u = _dll("user32")
    vx, vy, vb, vh = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))     # SM_*VIRTUALSCREEN
    feld = (_INPUT * 1)()
    feld[0].type = 0                                                         # INPUT_MOUSE
    if art == MAUS_BEWEGT:
        feld[0].u.mi = _MOUSEINPUT(int(round((x - vx) * 65535 / max(vb - 1, 1))),
                                   int(round((y - vy) * 65535 / max(vh - 1, 1))), 0, MAUS_BEWEGT | MAUS_ABSOLUT, 0,
                                   FL_MCP_MARKE)
    else:       # Drücken und Loslassen ohne Bewegung (gemessen: mit Bewegungs-Anteil nimmt FLs Menü den Klick nicht)
        feld[0].u.mi = _MOUSEINPUT(0, 0, 0, art, 0, FL_MCP_MARKE)
    return int(u.SendInput(1, feld, ctypes.sizeof(_INPUT)))


def fenster_schliessen(hwnd: int) -> bool:
    """WM_CLOSE an hwnd (PostMessage, kehrt sofort zurück). Gemessen 20.11.2026 an FLs TNameEditForm (Pattern-Name,
    Halbtöne) und TMIDIForm (Einstellungen): schließt wie Abbrechen, ohne Verlaufs-Eintrag. True: Nachricht abgelegt."""
    u = _dll("user32")
    u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    return bool(u.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0))


def bereit(hwnd: int, frist_ms: int = 10000) -> bool:
    """Wartet, bis der UI-Faden des Fensters wieder Nachrichten verarbeitet (WM_NULL per SendMessageTimeout, bricht bei
    einem hängenden Fenster ab). Live 19.11.: Nach dem Klick auf ein Plugin im Menü lädt FL es und zeichnet so lange
    nichts neu; das Menüfenster steht dann noch da, obwohl es schon zu ist. False: nicht in der Frist."""
    u = _dll("user32")
    u.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    u.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_uint,
                                      ctypes.c_uint, ctypes.POINTER(ctypes.c_size_t)]
    ergebnis = ctypes.c_size_t()
    return bool(u.SendMessageTimeoutW(ctypes.c_void_p(hwnd), 0, 0, 0, 0x0002, frist_ms, ctypes.byref(ergebnis)))


def maus_ort() -> tuple[int, int]:
    p = _POINT()
    _dll("user32").GetCursorPos(ctypes.byref(p))
    return p.x, p.y


# --- Tasten senden (W5.1) ---

KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_uint32),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT_U(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("pad", ctypes.c_byte * 32)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUT_U)]


def send_input(ereignisse: list[tuple[int, bool, bool]]) -> int:
    """Schickt Tasten als EIN Array (SendInput: nichts anderes kommt dazwischen, Strg bleibt nie hängen). ereignisse:
    (vk, runter, extended). Jede trägt FL_MCP_MARKE. Zurück: wie viele Windows angenommen hat."""
    u = _dll("user32")
    u.MapVirtualKeyW.restype = ctypes.c_uint
    feld = (_INPUT * len(ereignisse))()
    for i, (vk, runter, ext) in enumerate(ereignisse):
        feld[i].type = 1                                           # INPUT_KEYBOARD
        feld[i].u.ki = _KEYBDINPUT(vk, u.MapVirtualKeyW(vk, 0), (KEYEVENTF_EXTENDEDKEY if ext else 0)
                                   | (0 if runter else KEYEVENTF_KEYUP), 0, FL_MCP_MARKE)
    return int(u.SendInput(len(ereignisse), feld, ctypes.sizeof(_INPUT)))


def fl_layout(tid: int) -> int:
    """Das Tastaturlayout (HKL) des Fadens tid (FLs Faden: dorthin gehen die Tasten)."""
    u = _dll("user32")
    u.GetKeyboardLayout.restype = ctypes.c_void_p
    return int(u.GetKeyboardLayout(tid) or 0)


def vk_fuer_zeichen(zeichen: str, layout: int) -> tuple[int, int] | None:
    """(vk, Umschalt-Zustand: 1 Shift, 2 Strg, 4 Alt) für ein Zeichen im Layout (VkKeyScanExW); None, wenn es fehlt."""
    u = _dll("user32")
    u.VkKeyScanExW.restype = ctypes.c_short
    u.VkKeyScanExW.argtypes = [ctypes.c_wchar, ctypes.c_void_p]
    r = u.VkKeyScanExW(zeichen, layout)
    return None if r == -1 else (r & 0xFF, (r >> 8) & 0xFF)


def altgr_zeichen(vk: int, layout: int) -> str:
    """Das Zeichen, das Strg+Alt (= AltGr) auf dieser Taste im Layout schreibt (ToUnicodeEx); „“ wenn keins."""
    u = _dll("user32")
    u.ToUnicodeEx.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int,
                              ctypes.c_uint, ctypes.c_void_p]
    zustand = (ctypes.c_ubyte * 256)()
    zustand[0x11] = zustand[0x12] = zustand[0xA2] = zustand[0xA5] = 0x80        # Strg, Alt, links Strg, rechts Alt
    b = ctypes.create_unicode_buffer(8)
    n = u.ToUnicodeEx(vk, 0, zustand, b, 8, 0x4, layout)                       # 0x4: Tastaturzustand nicht ändern
    return b.value[:n] if n > 0 else ""


# --- Lauscher (Low-Level-Hooks, W4.1) ---

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
MODIFIKATOREN = frozenset((0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5))


class _KBDLL(ctypes.Structure):
    _fields_ = [("vkCode", ctypes.c_uint32), ("scanCode", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _MSLL(ctypes.Structure):
    _fields_ = [("pt", _POINT), ("mouseData", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("time", ctypes.c_uint32),
                ("dwExtraInfo", ctypes.c_size_t)]


# Maus-Nachrichten, die FLs Verlauf ändern können (Taste unten, Mausrad); reine Bewegung und Loslassen nicht
MAUS_VERLAUF = frozenset((0x201, 0x204, 0x207, 0x20B, 0x20A, 0x20E))   # L/R/M/X-Taste unten, Rad, Rad waagrecht


def _tasten_arten(vk: int, wparam: int):
    """Arten eines fremden Tastenereignisses. „verlauf“: kann FLs Verlauf ändern (jedes Drücken, auch Strg/Alt/Shift)."""
    unten = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
    if vk in MODIFIKATOREN:
        return ("taste", "modifikator", "verlauf") if unten else ("taste", "modifikator")
    return ("taste", "verlauf") if unten else None


def _maus_arten(wparam: int):
    return ("maus", "verlauf") if wparam in MAUS_VERLAUF else ("maus",)


def ereignis_alter(jetzt_ms: int, ereignis_ms: int) -> float:
    """Sekunden seit einem Hook-Ereignis aus seiner eigenen Zeit (Feld time, Takt von GetTickCount, läuft alle 49,7
    Tage über). Liegt es minimal „in der Zukunft“ (Takt), gilt es als frisch (0), nie als uralt."""
    d = (jetzt_ms - ereignis_ms) & 0xFFFFFFFF
    return d / 1000.0 if d < 0x80000000 else 0.0


def lauscher_starten(melden) -> bool:
    """Startet einen Faden mit Tastatur- und Maus-Hook (nur lesen, gibt jedes Ereignis weiter). melden(arten, alter)
    bekommt ("taste",) oder ("taste", "modifikator") oder ("maus",) für jedes fremde Ereignis (ohne FL_MCP_MARKE) und
    sein Alter in Sekunden aus der Zeit im Ereignis selbst (ereignis_alter): Hält der Prozess den GIL, ruft Windows den
    Hook erst danach auf, die Zeit des Rückrufs machte ein altes Ereignis frisch (E-Termin 4.12.2026, Befund 2, Beleg
    data/windows/abnahme/e_befund2_hook_spaet.json). melden muss sofort zurückkehren, Windows entfernt langsame Hooks
    still. False, wenn Windows die Hooks nicht setzt."""
    import threading
    global _ENUM
    u, k = _dll("user32"), _kernel32()
    proc_typ = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)
    u.SetWindowsHookExW.restype = ctypes.c_void_p
    u.SetWindowsHookExW.argtypes = [ctypes.c_int, proc_typ, ctypes.c_void_p, ctypes.c_uint32]
    u.CallNextHookEx.restype = ctypes.c_ssize_t
    u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
    k.GetModuleHandleW.restype = ctypes.c_void_p
    k.GetTickCount.restype = ctypes.c_uint32

    def taste(code, wparam, lparam):
        if code == 0:
            e = _KBDLL.from_address(lparam)
            arten = _tasten_arten(e.vkCode, wparam) if e.dwExtraInfo != FL_MCP_MARKE else None
            if arten:
                melden(arten, ereignis_alter(k.GetTickCount(), e.time))
        return u.CallNextHookEx(None, code, wparam, lparam)

    def maus(code, wparam, lparam):
        if code == 0:
            e = _MSLL.from_address(lparam)
            if e.dwExtraInfo != FL_MCP_MARKE:
                melden(_maus_arten(wparam), ereignis_alter(k.GetTickCount(), e.time))
        return u.CallNextHookEx(None, code, wparam, lparam)

    procs = (proc_typ(taste), proc_typ(maus))
    _ENUM = procs                                        # am Leben halten, solange der Prozess läuft
    ergebnis, bereit = [], threading.Event()

    def lauf():
        modul = k.GetModuleHandleW(None)
        hooks = [u.SetWindowsHookExW(WH_KEYBOARD_LL, procs[0], modul, 0),
                 u.SetWindowsHookExW(WH_MOUSE_LL, procs[1], modul, 0)]
        if not all(hooks):              # nur eine Hälfte gesetzt: wieder entfernen, keine Hälfte ohne Nachrichtenschleife
            for h in hooks:
                if h:
                    u.UnhookWindowsHookEx(ctypes.c_void_p(h))
        ergebnis.append(all(hooks))
        bereit.set()
        if all(hooks):
            msg = ctypes.create_string_buffer(64)
            while u.GetMessageW(msg, None, 0, 0) > 0:
                pass
    threading.Thread(target=lauf, name="fl-mcp-lauscher", daemon=True).start()
    bereit.wait(10.0)                   # SetWindowsHookEx antwortet sofort; 10 s nur gegen einen hängenden Start
    return bool(ergebnis and ergebnis[0])


def dokumente_ordner() -> str:
    """Der echte Dokumente-Ordner (SHGetKnownFolderPath, folgt einer OneDrive-Umleitung)."""
    pfad = ctypes.c_wchar_p()
    hr = _dll("shell32").SHGetKnownFolderPath(ctypes.byref(_guid(FOLDERID_DOCUMENTS)), 0, None, ctypes.byref(pfad))
    try:
        if hr != 0:
            raise OSError("SHGetKnownFolderPath meldet 0x%08X" % (hr & 0xFFFFFFFF))
        return pfad.value
    finally:
        _dll("ole32").CoTaskMemFree(pfad)
