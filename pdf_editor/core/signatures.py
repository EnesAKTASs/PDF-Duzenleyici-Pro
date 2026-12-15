"""El yazısı imza deposu, kâğıt arka planı temizleyici ve 300 DPI pano/snapshot motoru."""

from __future__ import annotations

import ctypes
import io
import os
import re
import time
from PIL import Image
import pymupdf

DEFAULT_SIGNATURES_DIR = os.path.join(os.path.expanduser("~"), ".pdf_reader_pro", "signatures")


def remove_paper_background_rgba(
    pil_img: Image.Image,
    bg_threshold: int = 212,
    contrast_boost: float = 1.32,
) -> Image.Image:
    """
    Beyaz veya açık gri kâğıda atılmış tarama/fotoğraf imzasının arka planını
    şeffaf (RGBA Alpha=0) hale getirirken mürekkebi netleştirir.
    """
    rgba = pil_img.convert("RGBA")
    r_ch, g_ch, b_ch, a_ch = rgba.split()
    gray = rgba.convert("L")
    g_bytes = bytearray(gray.tobytes())
    r_bytes = bytearray(r_ch.tobytes())
    g2_bytes = bytearray(g_ch.tobytes())
    b_bytes = bytearray(b_ch.tobytes())
    a_bytes = bytearray(a_ch.tobytes())

    thresh = max(120, min(250, int(bg_threshold)))
    soft_lo = max(80, thresh - 45)
    span = max(1, thresh - soft_lo)

    for i, lum in enumerate(g_bytes):
        if a_bytes[i] == 0 or lum >= thresh:
            a_bytes[i] = 0
            continue
        # Parlak piksellerde yumuşak geçişli kenar şeffaflığı (jagged kenarları önler)
        if lum > soft_lo:
            alpha_scale = max(0.0, min(1.0, (thresh - lum) / span))
            a_bytes[i] = int(a_bytes[i] * alpha_scale)
        # Mürekkebi okunur hale getirmek için hafif koyulaştırma/kontrast artışı
        if contrast_boost > 1.0:
            r_bytes[i] = max(0, int(r_bytes[i] / contrast_boost))
            g2_bytes[i] = max(0, int(g2_bytes[i] / contrast_boost))
            b_bytes[i] = max(0, int(b_bytes[i] / contrast_boost))

    out = Image.merge(
        "RGBA",
        (
            Image.frombytes("L", rgba.size, bytes(r_bytes)),
            Image.frombytes("L", rgba.size, bytes(g2_bytes)),
            Image.frombytes("L", rgba.size, bytes(b_bytes)),
            Image.frombytes("L", rgba.size, bytes(a_bytes)),
        ),
    )
    bbox = out.getbbox()
    return out.crop(bbox) if bbox else out


def crop_rgba_tight(pil_img: Image.Image, pad_px: int = 8) -> Image.Image:
    """Şeffaf imzanın etrafındaki gereksiz boş alfa kenarlığını kırpar."""
    rgba = pil_img.convert("RGBA")
    bbox = rgba.getbbox()
    if not bbox:
        return rgba
    x0 = max(0, bbox[0] - pad_px)
    y0 = max(0, bbox[1] - pad_px)
    x1 = min(rgba.width, bbox[2] + pad_px)
    y1 = min(rgba.height, bbox[3] + pad_px)
    return rgba.crop((x0, y0, x1, y1))


class SignatureStore:
    """Kullanıcının kayıtlı şeffaf el yazısı imzalarını PNG olarak yönetir."""

    def __init__(self, sig_dir: str | None = None):
        self.sig_dir = sig_dir or DEFAULT_SIGNATURES_DIR

    def list_signatures(self) -> list[dict]:
        if not os.path.isdir(self.sig_dir):
            return []
        items: list[dict] = []
        for fn in os.listdir(self.sig_dir):
            if not fn.lower().endswith(".png"):
                continue
            fp = os.path.join(self.sig_dir, fn)
            if not os.path.isfile(fp):
                continue
            try:
                mtime = os.path.getmtime(fp)
            except Exception:
                mtime = 0.0
            items.append({
                "name": os.path.splitext(fn)[0],
                "path": fp,
                "mtime": mtime,
            })
        items.sort(key=lambda x: (-x["mtime"], x["name"].lower()))
        return items

    def save_signature(self, rgba_img: Image.Image, name: str = "") -> str:
        os.makedirs(self.sig_dir, exist_ok=True)
        clean = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip())
        if not clean:
            clean = f"imza_{int(time.time())}"
        out_p = os.path.join(self.sig_dir, f"{clean}.png")
        trimmed = crop_rgba_tight(rgba_img, pad_px=10)
        trimmed.save(out_p, format="PNG")
        return out_p

    def delete_signature(self, path: str) -> bool:
        try:
            abs_p = os.path.abspath(path)
            if os.path.normcase(os.path.dirname(abs_p)) != os.path.normcase(os.path.abspath(self.sig_dir)):
                return False
            if os.path.isfile(abs_p):
                os.remove(abs_p)
                return True
        except Exception:
            pass
        return False


def capture_page_snapshot_pil(
    doc: pymupdf.Document,
    page_entry: dict,
    cx0: float,
    cy0: float,
    cx1: float,
    cy1: float,
    dpi: int = 300,
) -> Image.Image:
    """
    Tuval üzerindeki dikdörtgen seçimi doğrudan hedef DPI (varsayılan 300 DPI)
    netliğinde kırpılmış PIL RGB görüntüsü olarak üretir.
    """
    page_idx = int(page_entry["page_idx"])
    page = doc[page_idx]
    inv_mat = page_entry["inv_pix_mat"]
    ox, oy = page_entry["x"], page_entry["y"]

    sx0 = max(float(ox), min(cx0, cx1))
    sy0 = max(float(oy), min(cy0, cy1))
    sx1 = min(float(ox + page_entry["w"]), max(cx0, cx1))
    sy1 = min(float(oy + page_entry["h"]), max(cy0, cy1))

    p_tl = pymupdf.Point(sx0 - ox, sy0 - oy) * inv_mat
    p_br = pymupdf.Point(sx1 - ox, sy1 - oy) * inv_mat
    rx0 = max(0.0, min(p_tl.x, p_br.x))
    ry0 = max(0.0, min(p_tl.y, p_br.y))
    rx1 = min(float(page.rect.width), max(p_tl.x, p_br.x))
    ry1 = min(float(page.rect.height), max(p_tl.y, p_br.y))
    clip_rect = pymupdf.Rect(rx0, ry0, max(rx0 + 2.0, rx1), max(ry0 + 2.0, ry1))

    # Dev çizimlerde bellek patlamasını önlemek için kırpılan alana göre güvenli tavan uygula
    long_pt = max(clip_rect.width, clip_rect.height, 1.0)
    eff_dpi = min(int(dpi), max(96, int(3600.0 * 72.0 / long_pt)))
    pix = page.get_pixmap(dpi=eff_dpi, clip=clip_rect, alpha=False, annots=True)
    del page
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def copy_pil_image_to_clipboard(pil_img: Image.Image) -> bool:
    """PIL görüntüsünü Windows sistem panosuna (CF_DIB) sıfır ek bağımlılıkla kopyalar."""
    if os.name != "nt":
        return False

    rgb = pil_img.convert("RGB")
    buf = io.BytesIO()
    rgb.save(buf, format="BMP")
    dib_data = buf.getvalue()[14:]  # BITMAPFILEHEADER (14 bayt) atlanır -> CF_DIB

    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    u32.SetClipboardData.restype = ctypes.c_void_p

    gmem_moveable = 0x0002
    cf_dib = 8
    h_mem = k32.GlobalAlloc(gmem_moveable, len(dib_data))
    if not h_mem:
        return False
    ptr = k32.GlobalLock(h_mem)
    if not ptr:
        return False
    ctypes.memmove(ptr, dib_data, len(dib_data))
    k32.GlobalUnlock(h_mem)

    opened = False
    for _ in range(5):
        if u32.OpenClipboard(0):
            opened = True
            break
        time.sleep(0.03)
    if not opened:
        return False
    try:
        u32.EmptyClipboard()
        res = u32.SetClipboardData(cf_dib, h_mem)
        return bool(res)
    finally:
        u32.CloseClipboard()
