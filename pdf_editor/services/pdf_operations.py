"""Sayfa düzenleme, birleştirme, sıkıştırma, filigran ve küçük resim oluşturma servisleri."""

from contextlib import contextmanager
import math
import os
import tempfile
from PIL import Image
import pymupdf

from pdf_editor.config.theme import (
    COMPRESS_PRESETS,
    WATERMARK_COLOR_MAP,
    WATERMARK_FONT_MAP,
)
from pdf_editor.core.pdf_helpers import open_pdf_checked


def render_page_thumbnail_pil(page: pymupdf.Page, dpi: int = 50, max_size: tuple[int, int] = (160, 160)) -> Image.Image:
    """Tek bir PDF sayfasından doğrudan hedef boyuta ölçekli hızlı PIL küçük resmi oluşturur."""
    rect = page.rect
    rw = max(1.0, float(rect.width))
    rh = max(1.0, float(rect.height))
    max_w = max(16.0, float(max_size[0]))
    max_h = max(16.0, float(max_size[1]))
    # Büyük sayfalarda yüksek DPI + PIL.thumbnail yerine doğrudan hedef matrisle render et (~3x hızlı)
    target_scale = min(max_w / rw, max_h / rh)
    dpi_scale = max(12.0, float(dpi)) / 72.0
    eff_scale = max(0.05, min(target_scale, dpi_scale))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(eff_scale, eff_scale), alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    if img.width > max_size[0] or img.height > max_size[1]:
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
    return img


def detect_blank_pages(pdf_path: str, pages_data: list[dict], password: str | None = None) -> list[int]:
    """
    Sayfa listesi içindeki boş/beyaza yakın sayfaların güncel indekslerini döndürür.
    """
    blank_indices: list[int] = []
    white_bytes = bytes(range(248, 256))

    with open_pdf_checked(pdf_path, password=password) as doc:
        for curr_i, p_info in enumerate(pages_data):
            page = doc[p_info["orig_idx"]]
            if page.get_text().strip():
                continue
            pix = page.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
            samples = pix.samples
            if not samples:
                continue
            non_white = len(samples.translate(None, white_bytes))
            if (non_white / len(samples)) < 0.005:
                blank_indices.append(curr_i)

    return blank_indices


@contextmanager
def _atomic_pdf_output(out_path: str, prefix: str = ".pdfop_"):
    """Çıktı PDF dosyasını önce hedef klasörde geçici dosyaya yazıp tamamlandığında atomik olarak taşır."""
    out_dir = os.path.dirname(os.path.abspath(out_path)) or "."
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_out = tempfile.mkstemp(prefix=prefix, suffix=".pdf", dir=out_dir)
    os.close(fd)
    try:
        yield tmp_out
        os.replace(tmp_out, out_path)
    except Exception:
        if os.path.exists(tmp_out):
            try:
                os.remove(tmp_out)
            except Exception:
                pass
        raise


def save_arranged_pdf(src_path: str, out_path: str, pages_data: list[dict], password: str | None = None):
    """Yeniden sıralanmış ve döndürülmüş sayfaları atomik olarak yeni bir PDF dosyasına kaydeder."""
    with _atomic_pdf_output(out_path, prefix=".arr_") as tmp_out:
        with open_pdf_checked(src_path, password=password) as doc:
            doc.select([p["orig_idx"] for p in pages_data])
            for page, p_info in zip(doc, pages_data):
                if p_info["rotation"]:
                    page.set_rotation((page.rotation + p_info["rotation"]) % 360)
            enc_kw = {"encryption": pymupdf.PDF_ENCRYPT_KEEP} if password else {}
            doc.save(tmp_out, garbage=4, deflate=True, use_objstms=True, **enc_kw)


def merge_pdfs(src_paths: list[str], out_path: str):
    """Birden fazla PDF dosyasını sırayla tek bir PDF dosyasında atomik olarak birleştirir."""
    with _atomic_pdf_output(out_path, prefix=".mrg_") as tmp_out:
        with pymupdf.open() as merged:
            for path in src_paths:
                with open_pdf_checked(path) as src:
                    merged.insert_pdf(src)
            merged.save(tmp_out, garbage=4, deflate=True, use_objstms=True)


def compress_pdf(src_path: str, out_path: str, level: str, to_gray: bool = False) -> int:
    """
    PDF dosyasını seçilen sıkıştırma seviyesine göre atomik olarak küçültüp kaydeder
    ve çıktı dosyasının bayt boyutunu döndürür.
    """
    with _atomic_pdf_output(out_path, prefix=".cmp_") as tmp_out:
        with open_pdf_checked(src_path) as doc:
            if level != "lossless":
                dpi_thresh, dpi_targ, qual = COMPRESS_PRESETS[level]
                doc.rewrite_images(
                    dpi_threshold=dpi_thresh,
                    dpi_target=dpi_targ,
                    quality=qual,
                    set_to_gray=to_gray,
                )
            try:
                doc.subset_fonts()
            except Exception:
                pass
            doc.save(
                tmp_out,
                garbage=4,
                deflate=True,
                deflate_images=True,
                deflate_fonts=True,
                use_objstms=True,
            )
    return os.path.getsize(out_path)


def resolve_watermark_font(sel_font: str, sel_style: str, text: str) -> tuple[str, str | None]:
    """
    Seçilen yazı tipi ve stil için geçerli PyMuPDF Base14 adını ve
    gerektiğinde Unicode/Türkçe karakter destekli sistem TTF dosya yolunu döndürür.
    """
    if "Times" in sel_font:
        family_key = "Times"
    elif "Courier" in sel_font:
        family_key = "Courier"
    else:
        family_key = "Helvetica"

    base14_name, ttf_name = WATERMARK_FONT_MAP.get((family_key, sel_style), ("helv", "arial.ttf"))

    try:
        text.encode("latin-1")
        needs_unicode_ttf = False
    except UnicodeEncodeError:
        needs_unicode_ttf = True

    if needs_unicode_ttf:
        fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        ttf_path = os.path.join(fonts_dir, ttf_name)
        if os.path.exists(ttf_path):
            return base14_name, ttf_path

    return base14_name, None


def apply_watermark(
    src_path: str,
    out_path: str,
    wm_text: str,
    opacity: float,
    color_choice: str,
    sel_font: str,
    sel_style: str,
    sel_size: str,
):
    """PDF belgesinin tüm sayfalarına çapraz filigran metni ekler."""
    chosen_color = WATERMARK_COLOR_MAP.get(color_choice, (0.5, 0.5, 0.5))

    fixed_size = None
    for candidate in (32, 48, 64, 84):
        if str(candidate) in sel_size:
            fixed_size = candidate
            break

    base14_name, ttf_path = resolve_watermark_font(sel_font, sel_style, wm_text)
    ttf_bytes: bytes | None = None
    if ttf_path:
        with open(ttf_path, "rb") as fh:
            ttf_bytes = fh.read()
    font = pymupdf.Font(fontbuffer=ttf_bytes) if ttf_bytes else pymupdf.Font(base14_name)
    fontname_to_use = "wm_unicode_font" if ttf_bytes else base14_name
    matrix = pymupdf.Matrix(45)

    with _atomic_pdf_output(out_path, prefix=".wmk_") as tmp_out:
        with open_pdf_checked(src_path) as doc:
            for page in doc:
                rect = page.rect
                fontsize = fixed_size if fixed_size else max(28, int(min(rect.width, rect.height) / 7))
                text_len = font.text_length(wm_text, fontsize=fontsize)
                if not fixed_size:
                    max_diag_span = math.hypot(rect.width, rect.height) * 0.78
                    if text_len > max_diag_span > 0:
                        fontsize = max(14, int(fontsize * (max_diag_span / text_len)))
                        text_len = font.text_length(wm_text, fontsize=fontsize)

                center = pymupdf.Point(rect.width / 2, rect.height / 2)
                # morph=(center, matrix) metni center etrafında 45° döndürdüğünden,
                # p0 dönüşüm öncesi yatay hizalı (center etrafında ortalanmış) verilmelidir.
                p0 = pymupdf.Point(center.x - text_len / 2, center.y + fontsize / 3)

                if ttf_bytes:
                    page.insert_font(fontname=fontname_to_use, fontbuffer=ttf_bytes)

                page.insert_text(
                    p0,
                    wm_text,
                    fontsize=fontsize,
                    fontname=fontname_to_use,
                    color=chosen_color,
                    fill_opacity=opacity,
                    morph=(center, matrix),
                )

            if ttf_bytes:
                try:
                    doc.subset_fonts()
                except Exception:
                    pass

            doc.save(tmp_out, garbage=4, deflate=True, use_objstms=True)
