"""Ortak PDF açma, dosya yolu doğrulama, içerik analizi ve biçimlendirme yardımcıları."""

from contextlib import contextmanager
import html
import os
import re
import pymupdf

from pdf_editor.config.theme import STICKY_THEMES


class EncryptedPDFError(ValueError):
    """Şifre korumalı bir PDF açılmaya çalışıldığında fırlatılır."""

    def __init__(self, message: str = "ENCRYPTED"):
        super().__init__(message)


@contextmanager
def open_pdf_checked(path: str, password: str | None = None):
    """PDF dosyasını şifre kontrolü yaparak açar ve çıkışta güvenle kapatır."""
    doc = pymupdf.open(path)
    try:
        if doc.needs_pass:
            if password is not None and doc.authenticate(password):
                pass
            else:
                raise EncryptedPDFError("WRONG_PASSWORD" if password is not None else "ENCRYPTED")
        yield doc
    finally:
        doc.close()


def get_pdf_page_count(path: str, password: str | None = None) -> int:
    """PDF dosyasının sayfa sayısını döndürür."""
    with open_pdf_checked(path, password=password) as doc:
        return doc.page_count


def is_same_path(path_a: str, path_b: str) -> bool:
    """İki dosya yolunun (Windows büyük/küçük harf duyarsızlığı dahil) aynı dosyayı gösterip göstermediğini kontrol eder."""
    return os.path.normcase(os.path.abspath(path_a)) == os.path.normcase(os.path.abspath(path_b))


def format_file_size(size_bytes: int) -> str:
    """Bayt cinsinden boyutu okunabilir metne çevirir."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def analyze_pdf_content(path: str) -> dict:
    """PDF sayfa sayısı, dosya boyutu ve gömülü görsel oranını hızlıca analiz eder."""
    with open_pdf_checked(path) as doc:
        pages = doc.page_count
        file_size = os.path.getsize(path)
        img_bytes = 0
        img_count = 0
        xref_len = doc.xref_length()
        for xref in range(1, xref_len):
            try:
                if doc.xref_is_image(xref):
                    img_count += 1
                    len_kind, len_val = doc.xref_get_key(xref, "Length")
                    if len_kind == "int":
                        img_bytes += max(0, int(len_val))
                    else:
                        raw = doc.xref_stream_raw(xref)
                        if raw:
                            img_bytes += len(raw)
            except Exception:
                continue
    return {
        "pages": pages,
        "file_size": file_size,
        "img_count": img_count,
        "img_bytes": img_bytes,
    }


def find_closest_sticky_theme(rgb_tuple) -> str:
    """Verilen RGB rengine Öklid mesafesiyle en yakın yapışkan not temasını bulur."""
    if not rgb_tuple or len(rgb_tuple) < 3:
        return "yellow"
    r, g, b = rgb_tuple[:3]
    best_key = "yellow"
    best_dist = float("inf")
    for key, info in STICKY_THEMES.items():
        tr, tg, tb = info["rgb"]
        dist = (r - tr) ** 2 + (g - tg) ** 2 + (b - tb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_key = key
    return best_key


def strip_html_tags(raw: str) -> str:
    """Basit HTML etiketlerini düz metne dönüştürür."""
    if not raw:
        return ""
    txt = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
    txt = re.sub(r"</p\s*>", "\n", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", "", txt)
    return html.unescape(txt).strip()
