"""Windows yerel ve ağ yazıcıları için harici bağımlılıksız saf ctypes WinSpool + GDI yazdırma motoru."""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import re
import sys
import threading
from PIL import Image
import pymupdf

from pdf_editor.core.pdf_helpers import open_pdf_checked

# WinSpool & GDI Sabitleri
PRINTER_ENUM_LOCAL = 0x00000002
PRINTER_ENUM_CONNECTIONS = 0x00000004
PRINTER_ENUM_NETWORK = 0x00000040

PRINTER_ATTRIBUTE_NETWORK = 0x00000010
PRINTER_ATTRIBUTE_LOCAL = 0x00000040
PRINTER_ATTRIBUTE_WORK_OFFLINE = 0x00000400

PRINTER_STATUS_PAUSED = 0x00000001
PRINTER_STATUS_ERROR = 0x00000002
PRINTER_STATUS_PAPER_JAM = 0x00000008
PRINTER_STATUS_PAPER_OUT = 0x00000010
PRINTER_STATUS_OFFLINE = 0x00000080

DM_OUT_BUFFER = 0x00000002
DM_IN_PROMPT = 0x00000004
DM_IN_BUFFER = 0x00000008

DM_ORIENTATION = 0x00000001
DM_COPIES = 0x00000100
DM_COLOR = 0x00000800

DMORIENT_PORTRAIT = 1
DMORIENT_LANDSCAPE = 2
DMCOLOR_MONOCHROME = 1
DMCOLOR_COLOR = 2

HORZRES = 8
VERTRES = 10
LOGPIXELSX = 88
LOGPIXELSY = 90
PHYSICALWIDTH = 110
PHYSICALHEIGHT = 111
PHYSICALOFFSETX = 112
PHYSICALOFFSETY = 113

HALFTONE = 4
DIB_RGB_COLORS = 0
SRCCOPY = 0x00CC0020

_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}(?:[:_].*)?$")


@dataclass
class PrinterDeviceInfo:
    """Windows üzerinde algılanan tekil yerel, ağ veya sanal yazıcı bilgisi."""

    name: str
    server_name: str = ""
    port_name: str = ""
    driver_name: str = ""
    location: str = ""
    comment: str = ""
    attributes: int = 0
    status: int = 0
    is_default: bool = False
    is_network: bool = False
    is_virtual: bool = False
    is_offline: bool = False
    needs_connect_hint: bool = False

    @property
    def connection_label(self) -> str:
        if self.is_virtual:
            return "Sanal / PDF"
        if self.is_network or self.needs_connect_hint:
            return "Ağ Yazıcısı"
        return "Kablolu / Yerel"

    @property
    def status_label(self) -> str:
        if self.needs_connect_hint:
            return "Ağda bulundu (Windows ile bağlan)"
        if self.is_offline:
            return "Çevrimdışı"
        if self.status & PRINTER_STATUS_PAPER_OUT:
            return "Kâğıt Bitti"
        if self.status & PRINTER_STATUS_PAPER_JAM:
            return "Kâğıt Sıkıştı"
        if self.status & PRINTER_STATUS_ERROR:
            return "Yazıcı Hatası"
        if self.status & PRINTER_STATUS_PAUSED:
            return "Duraklatılmış"
        return "Hazır"

    @property
    def display_title(self) -> str:
        star = "★ " if self.is_default else ""
        return f"{star}{self.name}  [{self.connection_label}]"


@dataclass
class PrintJobOptions:
    """Kullanıcının yazdırma ayarları."""

    printer_name: str
    page_indices: list[int]
    copies: int = 1
    collate: bool = True
    orientation: str = "auto"  # 'auto' | 'portrait' | 'landscape'
    scale_mode: str = "fit"  # 'fit' | 'actual' | 'shrink'
    grayscale: bool = False
    quality_dpi: int = 300
    output_path: str | None = None
    doc_title: str = "PDF Düzenleyici Pro Belgesi"
    devmode_bytes: bytes | None = None


class _PRINTER_INFO_1W(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("pDescription", wintypes.LPWSTR),
        ("pName", wintypes.LPWSTR),
        ("pComment", wintypes.LPWSTR),
    ]


class _PRINTER_INFO_2W(ctypes.Structure):
    _fields_ = [
        ("pServerName", wintypes.LPWSTR),
        ("pPrinterName", wintypes.LPWSTR),
        ("pShareName", wintypes.LPWSTR),
        ("pPortName", wintypes.LPWSTR),
        ("pDriverName", wintypes.LPWSTR),
        ("pComment", wintypes.LPWSTR),
        ("pLocation", wintypes.LPWSTR),
        ("pDevMode", ctypes.c_void_p),
        ("pSepFile", wintypes.LPWSTR),
        ("pPrintProcessor", wintypes.LPWSTR),
        ("pDatatype", wintypes.LPWSTR),
        ("pParameters", wintypes.LPWSTR),
        ("pSecurityDescriptor", ctypes.c_void_p),
        ("Attributes", wintypes.DWORD),
        ("Priority", wintypes.DWORD),
        ("DefaultPriority", wintypes.DWORD),
        ("StartTime", wintypes.DWORD),
        ("UntilTime", wintypes.DWORD),
        ("Status", wintypes.DWORD),
        ("cJobs", wintypes.DWORD),
        ("AveragePPM", wintypes.DWORD),
    ]


class _DM_PRINTER_S(ctypes.Structure):
    _fields_ = [
        ("dmOrientation", ctypes.c_short),
        ("dmPaperSize", ctypes.c_short),
        ("dmPaperLength", ctypes.c_short),
        ("dmPaperWidth", ctypes.c_short),
        ("dmScale", ctypes.c_short),
        ("dmCopies", ctypes.c_short),
        ("dmDefaultSource", ctypes.c_short),
        ("dmPrintQuality", ctypes.c_short),
    ]


class _DM_U1(ctypes.Union):
    _fields_ = [("s", _DM_PRINTER_S), ("dmPosition", wintypes.POINT)]


class _DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("u1", _DM_U1),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmNup", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _DOCINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_int),
        ("lpszDocName", wintypes.LPCWSTR),
        ("lpszOutput", wintypes.LPCWSTR),
        ("lpszDatatype", wintypes.LPCWSTR),
        ("fwType", wintypes.DWORD),
    ]


_WIN_LIBS: tuple | None = None


def _get_win_print_libs():
    global _WIN_LIBS
    if sys.platform != "win32":
        raise RuntimeError("Yazdırma yalnızca Windows sistemlerde desteklenir.")
    if _WIN_LIBS is not None:
        return _WIN_LIBS

    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32.dll", use_last_error=True)

    winspool.EnumPrintersW.argtypes = [
        wintypes.DWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    winspool.EnumPrintersW.restype = wintypes.BOOL
    winspool.GetDefaultPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    winspool.GetDefaultPrinterW.restype = wintypes.BOOL
    winspool.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    winspool.OpenPrinterW.restype = wintypes.BOOL
    winspool.ClosePrinter.argtypes = [wintypes.HANDLE]
    winspool.ClosePrinter.restype = wintypes.BOOL
    winspool.DocumentPropertiesW.argtypes = [
        wintypes.HWND,
        wintypes.HANDLE,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    winspool.DocumentPropertiesW.restype = ctypes.c_long

    gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    gdi32.CreateDCW.restype = wintypes.HDC
    gdi32.ResetDCW.argtypes = [wintypes.HDC, ctypes.c_void_p]
    gdi32.ResetDCW.restype = wintypes.HDC
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.GetDeviceCaps.restype = ctypes.c_int
    gdi32.StartDocW.argtypes = [wintypes.HDC, ctypes.POINTER(_DOCINFOW)]
    gdi32.StartDocW.restype = ctypes.c_int
    gdi32.EndDoc.argtypes = [wintypes.HDC]
    gdi32.EndDoc.restype = ctypes.c_int
    gdi32.AbortDoc.argtypes = [wintypes.HDC]
    gdi32.AbortDoc.restype = ctypes.c_int
    gdi32.StartPage.argtypes = [wintypes.HDC]
    gdi32.StartPage.restype = ctypes.c_int
    gdi32.EndPage.argtypes = [wintypes.HDC]
    gdi32.EndPage.restype = ctypes.c_int
    gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetStretchBltMode.restype = ctypes.c_int
    gdi32.SetBrushOrgEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    gdi32.SetBrushOrgEx.restype = wintypes.BOOL
    gdi32.StretchDIBits.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
        wintypes.DWORD,
    ]
    gdi32.StretchDIBits.restype = ctypes.c_int

    _WIN_LIBS = (winspool, gdi32)
    return _WIN_LIBS


def _looks_like_network_port(port: str, server: str, name: str) -> bool:
    if server.strip():
        return True
    p_lo = (port or "").strip().lower()
    n_lo = (name or "").strip().lower()
    if p_lo.startswith(("\\\\", "ip_", "wsd", "http://", "https://", "ipp")):
        return True
    if _IPV4_RE.match(p_lo):
        return True
    if n_lo.startswith("\\\\"):
        return True
    return False


def _looks_like_virtual_printer(name: str, port: str, driver: str) -> bool:
    n_lo = (name or "").lower()
    d_lo = (driver or "").lower()
    p_lo = (port or "").strip().lower()
    if p_lo in ("portprompt:", "file:", "nul:", "shrfax:"):
        return True
    for marker in ("print to pdf", "xps document", "onenote", "adobe pdf", "foxit", "send to onenote", "fax"):
        if marker in n_lo or marker in d_lo:
            return True
    return False


def is_virtual_file_printer(printer_name: str, port_name: str = "") -> bool:
    """Microsoft Print to PDF / FILE gibi doğrudan çıktı dosyası alan sanal yazıcıları tanır."""
    n_lo = (printer_name or "").lower()
    p_lo = (port_name or "").strip().lower()
    return ("print to pdf" in n_lo or "xps document" in n_lo) or p_lo in ("portprompt:", "file:")


def get_default_printer_name() -> str:
    if sys.platform != "win32":
        return ""
    winspool, _ = _get_win_print_libs()
    cch = wintypes.DWORD(0)
    winspool.GetDefaultPrinterW(None, ctypes.byref(cch))
    if cch.value <= 1:
        return ""
    buf = ctypes.create_unicode_buffer(cch.value)
    if winspool.GetDefaultPrinterW(buf, ctypes.byref(cch)):
        return buf.value.strip()
    return ""


def list_printers(*, include_network_probe: bool = False) -> list[PrinterDeviceInfo]:
    """Windows üzerinde kurulu yerel/USB, ağ ve sanal yazıcıları sıralı listeler."""
    if sys.platform != "win32":
        return []
    winspool, _ = _get_win_print_libs()
    default_name = get_default_printer_name()
    out: list[PrinterDeviceInfo] = []
    seen_names: set[str] = set()

    needed = wintypes.DWORD(0)
    returned = wintypes.DWORD(0)
    flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    winspool.EnumPrintersW(flags, None, 2, None, 0, ctypes.byref(needed), ctypes.byref(returned))
    if needed.value > 0:
        buf = ctypes.create_string_buffer(needed.value)
        if winspool.EnumPrintersW(flags, None, 2, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned)):
            arr = ctypes.cast(buf, ctypes.POINTER(_PRINTER_INFO_2W))
            for i in range(returned.value):
                pi = arr[i]
                name = str(pi.pPrinterName or "").strip()
                if not name or name.casefold() in seen_names:
                    continue
                seen_names.add(name.casefold())
                server = str(pi.pServerName or "").strip()
                port = str(pi.pPortName or "").strip()
                driver = str(pi.pDriverName or "").strip()
                attrs = int(pi.Attributes or 0)
                st = int(pi.Status or 0)
                is_net = bool(attrs & PRINTER_ATTRIBUTE_NETWORK) or _looks_like_network_port(port, server, name)
                is_virt = _looks_like_virtual_printer(name, port, driver)
                is_off = bool(attrs & PRINTER_ATTRIBUTE_WORK_OFFLINE) or bool(st & PRINTER_STATUS_OFFLINE)
                out.append(
                    PrinterDeviceInfo(
                        name=name,
                        server_name=server,
                        port_name=port,
                        driver_name=driver,
                        location=str(pi.pLocation or "").strip(),
                        comment=str(pi.pComment or "").strip(),
                        attributes=attrs,
                        status=st,
                        is_default=bool(default_name and name.casefold() == default_name.casefold()),
                        is_network=is_net and not is_virt,
                        is_virtual=is_virt,
                        is_offline=is_off,
                    )
                )

    if include_network_probe:
        try:
            n_need = wintypes.DWORD(0)
            n_ret = wintypes.DWORD(0)
            winspool.EnumPrintersW(PRINTER_ENUM_NETWORK, None, 1, None, 0, ctypes.byref(n_need), ctypes.byref(n_ret))
            if n_need.value > 0:
                nbuf = ctypes.create_string_buffer(n_need.value)
                if winspool.EnumPrintersW(PRINTER_ENUM_NETWORK, None, 1, nbuf, n_need.value, ctypes.byref(n_need), ctypes.byref(n_ret)):
                    narr = ctypes.cast(nbuf, ctypes.POINTER(_PRINTER_INFO_1W))
                    for j in range(n_ret.value):
                        nm = str(narr[j].pName or "").strip()
                        if not nm or nm.casefold() in seen_names or "\\" not in nm:
                            continue
                        seen_names.add(nm.casefold())
                        out.append(
                            PrinterDeviceInfo(
                                name=nm,
                                comment=str(narr[j].pComment or "").strip(),
                                is_network=True,
                                needs_connect_hint=True,
                            )
                        )
        except Exception:
            pass

    out.sort(
        key=lambda p: (
            0 if p.is_default else 1,
            1 if p.needs_connect_hint else 0,
            1 if p.is_virtual else 0,
            0 if not p.is_offline else 1,
            p.name.casefold(),
        )
    )
    return out


def _build_devmode_buffer(printer_name: str, existing_bytes: bytes | None = None):
    winspool, _ = _get_win_print_libs()
    h = wintypes.HANDLE()
    if not winspool.OpenPrinterW(printer_name, ctypes.byref(h), None):
        err = ctypes.get_last_error()
        raise RuntimeError(f"Yazıcı açılamadı ({printer_name}, WinError {err}).")
    try:
        sz = int(winspool.DocumentPropertiesW(None, h, printer_name, None, None, 0))
        if sz <= 0:
            return None
        buf = ctypes.create_string_buffer(sz)
        if existing_bytes and len(existing_bytes) == sz:
            ctypes.memmove(buf, existing_bytes, sz)
        else:
            rc = int(winspool.DocumentPropertiesW(None, h, printer_name, buf, None, DM_OUT_BUFFER))
            if rc != 1:
                return None
        return buf
    finally:
        winspool.ClosePrinter(h)


def open_printer_preferences(printer_name: str, hwnd: int = 0, current_devmode: bytes | None = None) -> bytes | None:
    """Yazıcının yerel Windows tercih/özellikler (çift taraflı, tepsi, kağıt boyutu) penceresini açar."""
    winspool, _ = _get_win_print_libs()
    h = wintypes.HANDLE()
    if not winspool.OpenPrinterW(printer_name, ctypes.byref(h), None):
        err = ctypes.get_last_error()
        raise RuntimeError(f"Yazıcı tercihleri açılamadı ({printer_name}, WinError {err}).")
    try:
        sz = int(winspool.DocumentPropertiesW(hwnd, h, printer_name, None, None, 0))
        if sz <= 0:
            return None
        buf = ctypes.create_string_buffer(sz)
        if current_devmode and len(current_devmode) == sz:
            ctypes.memmove(buf, current_devmode, sz)
            mode = DM_IN_PROMPT | DM_IN_BUFFER | DM_OUT_BUFFER
        else:
            if int(winspool.DocumentPropertiesW(hwnd, h, printer_name, buf, None, DM_OUT_BUFFER)) == 1:
                mode = DM_IN_PROMPT | DM_IN_BUFFER | DM_OUT_BUFFER
            else:
                mode = DM_IN_PROMPT | DM_OUT_BUFFER
        rc = int(winspool.DocumentPropertiesW(hwnd, h, printer_name, buf, buf, mode))
        if rc == 1:
            return bytes(buf)
        return None
    finally:
        winspool.ClosePrinter(h)


def _apply_devmode_settings(
    printer_name: str,
    buf,
    *,
    landscape: bool | None = None,
    grayscale: bool | None = None,
):
    if buf is None:
        return False
    dm = _DEVMODEW.from_buffer(buf)
    if landscape is not None:
        dm.dmFields |= DM_ORIENTATION
        dm.u1.s.dmOrientation = DMORIENT_LANDSCAPE if landscape else DMORIENT_PORTRAIT
    # Yazılımsal kopya döngüsü sürücülerin çift kopya çarpmasını önlemek için DEVMODE kopyasını 1 tutar
    dm.dmFields |= DM_COPIES
    dm.u1.s.dmCopies = 1
    if grayscale is not None:
        dm.dmFields |= DM_COLOR
        dm.dmColor = DMCOLOR_MONOCHROME if grayscale else DMCOLOR_COLOR

    winspool, _ = _get_win_print_libs()
    h = wintypes.HANDLE()
    if not winspool.OpenPrinterW(printer_name, ctypes.byref(h), None):
        return False
    try:
        rc = int(winspool.DocumentPropertiesW(None, h, printer_name, buf, buf, DM_IN_BUFFER | DM_OUT_BUFFER))
        return rc == 1
    finally:
        winspool.ClosePrinter(h)


def _compute_target_rect(
    page_w_pt: float,
    page_h_pt: float,
    horz_res: int,
    vert_res: int,
    logx: int,
    logy: int,
    phys_w: int,
    phys_h: int,
    off_x: int,
    off_y: int,
    scale_mode: str,
) -> tuple[int, int, int, int]:
    """Yazdırılabilir GDI alanı içinde hedef (dst_x, dst_y, dst_w, dst_h) koordinatlarını hesaplar."""
    pw = max(1.0, float(page_w_pt))
    ph = max(1.0, float(page_h_pt))
    nat_w = (pw / 72.0) * max(72, logx)
    nat_h = (ph / 72.0) * max(72, logy)

    if scale_mode == "fit" or (scale_mode == "shrink" and (nat_w > horz_res or nat_h > vert_res)):
        ratio = min(horz_res / pw, vert_res / ph)
        dst_w = max(1, int(round(pw * ratio)))
        dst_h = max(1, int(round(ph * ratio)))
        dst_x = max(0, (horz_res - dst_w) // 2)
        dst_y = max(0, (vert_res - dst_h) // 2)
        return dst_x, dst_y, dst_w, dst_h

    # Gerçek boyut (%100) veya sığdırılmamış küçük sayfa: fiziksel kağıdın ortasına hizala
    dst_w = max(1, int(round(nat_w)))
    dst_h = max(1, int(round(nat_h)))
    center_x = (phys_w // 2) - off_x
    center_y = (phys_h // 2) - off_y
    dst_x = center_x - (dst_w // 2)
    dst_y = center_y - (dst_h // 2)
    return dst_x, dst_y, dst_w, dst_h


def print_pdf_document(
    pdf_path: str,
    options: PrintJobOptions,
    *,
    password: str | None = None,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> int:
    """
    PDF belgesinin seçili sayfalarını doğrudan Windows GDI yazıcı kuyruğuna gönderir.
    Dönüş: Yazdırılan toplam sayfa (kopyalar dâhil) sayısı.
    """
    if sys.platform != "win32":
        raise RuntimeError("Yazdırma motoru yalnızca Windows üzerinde desteklenir.")
    if not options.printer_name.strip():
        raise ValueError("Lütfen geçerli bir yazıcı seçin.")
    if not options.page_indices:
        raise ValueError("Yazdırılacak en az bir sayfa seçilmelidir.")

    _winspool, gdi32 = _get_win_print_libs()

    with open_pdf_checked(pdf_path, password=password) as doc:
        valid_indices = [p for p in options.page_indices if 0 <= p < doc.page_count]
        if not valid_indices:
            raise ValueError("Belgede seçilen aralıkta geçerli sayfa bulunamadı.")

        copies = max(1, min(999, int(options.copies or 1)))
        if options.collate:
            queue_pages = valid_indices * copies
        else:
            queue_pages = [p_i for p_i in valid_indices for _ in range(copies)]

        total_jobs = len(queue_pages)
        first_pg = doc[queue_pages[0]]
        if options.orientation == "auto":
            cur_land = bool(first_pg.rect.width > first_pg.rect.height)
        else:
            cur_land = options.orientation == "landscape"
        del first_pg

        dm_buf = _build_devmode_buffer(options.printer_name, options.devmode_bytes)
        if dm_buf is not None:
            _apply_devmode_settings(
                options.printer_name,
                dm_buf,
                landscape=cur_land,
                grayscale=True if options.grayscale else None,
            )

        hdc = gdi32.CreateDCW("WINSPOOL", options.printer_name, None, dm_buf)
        if not hdc:
            err = ctypes.get_last_error()
            raise RuntimeError(f"Yazıcı bağlantısı kurulamadı ({options.printer_name}, WinError {err}).")

        doc_started = False
        aborted = False
        printed_count = 0
        try:
            di = _DOCINFOW(
                ctypes.sizeof(_DOCINFOW),
                options.doc_title or os.path.basename(pdf_path),
                options.output_path or None,
                None,
                0,
            )
            job_id = int(gdi32.StartDocW(hdc, ctypes.byref(di)))
            if job_id <= 0:
                err = ctypes.get_last_error()
                raise RuntimeError(f"Yazdırma işi başlatılamadı (StartDocW hatası: {err}).")
            doc_started = True

            for step_i, p_idx in enumerate(queue_pages, start=1):
                if cancel_event is not None and cancel_event.is_set():
                    aborted = True
                    gdi32.AbortDoc(hdc)
                    raise RuntimeError("Yazdırma işlemi kullanıcı tarafından iptal edildi.")

                page = doc[p_idx]
                p_rect = page.rect
                if options.orientation == "auto":
                    want_land = bool(p_rect.width > p_rect.height)
                else:
                    want_land = options.orientation == "landscape"

                if dm_buf is not None and want_land != cur_land:
                    _apply_devmode_settings(options.printer_name, dm_buf, landscape=want_land)
                    if gdi32.ResetDCW(hdc, dm_buf):
                        cur_land = want_land

                horz_res = max(100, int(gdi32.GetDeviceCaps(hdc, HORZRES)))
                vert_res = max(100, int(gdi32.GetDeviceCaps(hdc, VERTRES)))
                logx = max(72, int(gdi32.GetDeviceCaps(hdc, LOGPIXELSX)))
                logy = max(72, int(gdi32.GetDeviceCaps(hdc, LOGPIXELSY)))
                phys_w = max(horz_res, int(gdi32.GetDeviceCaps(hdc, PHYSICALWIDTH)))
                phys_h = max(vert_res, int(gdi32.GetDeviceCaps(hdc, PHYSICALHEIGHT)))
                off_x = max(0, int(gdi32.GetDeviceCaps(hdc, PHYSICALOFFSETX)))
                off_y = max(0, int(gdi32.GetDeviceCaps(hdc, PHYSICALOFFSETY)))

                if progress_cb is not None:
                    progress_cb(step_i, total_jobs, f"Sayfa {p_idx + 1} yazdırılıyor ({step_i} / {total_jobs})...")

                # ResetDCW başarısız olursa ve kağıt yönü uyuşmazsa görüntüyü döndürerek kağıda sığdır
                dc_is_land = horz_res > vert_res
                rotate_fallback = (want_land != dc_is_land) and options.orientation == "auto"

                eff_w_pt = p_rect.height if rotate_fallback else p_rect.width
                eff_h_pt = p_rect.width if rotate_fallback else p_rect.height

                dst_x, dst_y, dst_w, dst_h = _compute_target_rect(
                    eff_w_pt,
                    eff_h_pt,
                    horz_res,
                    vert_res,
                    logx,
                    logy,
                    phys_w,
                    phys_h,
                    off_x,
                    off_y,
                    options.scale_mode,
                )

                # Yazıcı DPI'ına ve maksimum piksel bütçesine (4800px) göre net raster çözünürlüğü
                need_dpi_x = dst_w / max(0.2, eff_w_pt / 72.0)
                need_dpi_y = dst_h / max(0.2, eff_h_pt / 72.0)
                max_side_dpi = 4800.0 / max(1.0, max(p_rect.width, p_rect.height) / 72.0)
                target_dpi = int(max(120, min(float(options.quality_dpi), max(need_dpi_x, need_dpi_y, 150.0), max_side_dpi)))

                cs = pymupdf.csGRAY if options.grayscale else pymupdf.csRGB
                pix = page.get_pixmap(dpi=target_dpi, colorspace=cs, alpha=False, annots=True)
                del page
                if options.grayscale:
                    img = Image.frombytes("L", [pix.width, pix.height], pix.samples).convert("RGB")
                else:
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                del pix

                if rotate_fallback:
                    img = img.rotate(90, expand=True)

                stride = (img.width * 3 + 3) & ~3
                raw_bgr = img.tobytes("raw", "BGR", stride, -1)
                bmi = _BITMAPINFOHEADER(
                    ctypes.sizeof(_BITMAPINFOHEADER),
                    img.width,
                    img.height,
                    1,
                    24,
                    0,
                    len(raw_bgr),
                    0,
                    0,
                    0,
                    0,
                )

                if int(gdi32.StartPage(hdc)) <= 0:
                    raise RuntimeError(f"Sayfa {p_idx + 1} yazıcıya başlatılamadı.")
                gdi32.SetStretchBltMode(hdc, HALFTONE)
                gdi32.SetBrushOrgEx(hdc, 0, 0, None)
                scan_rc = int(
                    gdi32.StretchDIBits(
                        hdc,
                        dst_x,
                        dst_y,
                        dst_w,
                        dst_h,
                        0,
                        0,
                        img.width,
                        img.height,
                        raw_bgr,
                        ctypes.byref(bmi),
                        DIB_RGB_COLORS,
                        SRCCOPY,
                    )
                )
                if scan_rc <= 0:
                    gdi32.EndPage(hdc)
                    raise RuntimeError(f"Sayfa {p_idx + 1} yazıcıya aktarılamadı (StretchDIBits={scan_rc}).")
                if int(gdi32.EndPage(hdc)) <= 0:
                    raise RuntimeError(f"Sayfa {p_idx + 1} kapatılırken hata oluştu.")
                printed_count += 1

            gdi32.EndDoc(hdc)
            doc_started = False
            return printed_count
        except Exception:
            if doc_started and not aborted:
                try:
                    gdi32.AbortDoc(hdc)
                except Exception:
                    pass
            raise
        finally:
            gdi32.DeleteDC(hdc)
