"""Dosya formatı dönüştürme motorları ve Türkçe karakter onarım yardımcıları."""

from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Callable
import unicodedata
import pymupdf

from pdf_editor.config.theme import TURKISH_FIX_PAIRS
from pdf_editor.core.pdf_helpers import is_same_path, open_pdf_checked


def fix_turkish_text(text: str) -> str:
    """Bozuk/ayrışmış Türkçe aksanlı karakter çiftlerini tekil Unicode karaktere çevirir."""
    if not text:
        return text
    text = unicodedata.normalize("NFC", text)
    for (c1, c2), replacement in TURKISH_FIX_PAIRS.items():
        pair = c1 + c2
        if pair in text:
            text = text.replace(pair, replacement)
    return text


def _fix_paragraph(paragraph):
    runs = [r for r in paragraph.runs if r.text]
    for r in runs:
        r.text = fix_turkish_text(r.text)
    for i in range(len(runs) - 1):
        t1 = runs[i].text
        t2 = runs[i + 1].text
        if t1 and t2:
            pair = (t1[-1], t2[0])
            if pair in TURKISH_FIX_PAIRS:
                runs[i].text = t1[:-1]
                runs[i + 1].text = TURKISH_FIX_PAIRS[pair] + t2[1:]


def fix_docx_turkish_chars(docx_path: str):
    """DOCX belgesindeki paragraf, tablo ve üst/alt bilgilerdeki bozuk Türkçe karakterleri onarır."""
    import docx

    doc = docx.Document(docx_path)

    def process_container(container):
        for p in container.paragraphs:
            _fix_paragraph(p)
        for table in container.tables:
            for row in table.rows:
                for cell in row.cells:
                    process_container(cell)

    process_container(doc)
    for section in doc.sections:
        for hf in (section.header, section.footer, section.first_page_header, section.first_page_footer):
            if hf is not None:
                process_container(hf)
    doc.save(docx_path)


def find_libreoffice_path() -> str | None:
    """Sistemdeki LibreOffice (soffice) çalıştırılabilir dosya yolunu arar."""
    cmd = shutil.which("soffice")
    if cmd:
        return cmd
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]
    for env_key in ("PROGRAMW6432", "PROGRAMFILES", "LOCALAPPDATA"):
        root = os.environ.get(env_key)
        if root:
            candidates.append(os.path.join(root, "LibreOffice", "program", "soffice.exe"))
            candidates.append(os.path.join(root, "Programs", "LibreOffice", "program", "soffice.exe"))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def convert_office_via_libreoffice(src_path: str, out_path: str):
    """LibreOffice headless komutuyla izole profil kullanarak Office dosyasını PDF'e dönüştürür."""
    soffice = find_libreoffice_path()
    if not soffice:
        raise FileNotFoundError("LibreOffice bulunamadı.")
    no_win_flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_dir = os.path.join(tmp_dir, "out")
        prof_dir = os.path.join(tmp_dir, "lo_profile")
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(prof_dir, exist_ok=True)
        prof_uri = Path(prof_dir).as_uri()
        cmd = [
            soffice,
            f"-env:UserInstallation={prof_uri}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            out_dir,
            os.path.abspath(src_path),
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=no_win_flag,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "LibreOffice dönüşüm hatası.").strip())
        stem = os.path.splitext(os.path.basename(src_path))[0]
        produced = os.path.join(out_dir, f"{stem}.pdf")
        if not os.path.exists(produced):
            pdfs = [os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.lower().endswith(".pdf")]
            if pdfs:
                produced = pdfs[0]
            else:
                raise RuntimeError("LibreOffice PDF çıktısı oluşturamadı (açık başka bir işlem çakışmış olabilir).")
        shutil.move(produced, out_path)


def convert_images_to_pdf(
    src_list: list[str],
    target: str,
    progress_cb: Callable[[float, str], None] | None = None,
) -> str:
    """Seçili görselleri sırayla tek bir PDF dosyasında birleştirir."""
    total = len(src_list)
    with pymupdf.open() as pdf_doc:
        for i, img_path in enumerate(src_list):
            with pymupdf.open(img_path) as img_doc:
                pdf_bytes = img_doc.convert_to_pdf()
            with pymupdf.open("pdf", pdf_bytes) as img_pdf:
                pdf_doc.insert_pdf(img_pdf)
            if progress_cb is not None:
                progress_cb((i + 1) / total, f"İşleniyor: {i + 1} / {total} görsel...")
        pdf_doc.save(target, garbage=4, deflate=True)
    return f"{total} görsel tek PDF dosyasında birleştirildi."


def _prepare_rgb_for_jpeg(img) -> object:
    """Saydamlıklı (RGBA/LA/P) görselleri JPEG'e kaydederken beyaz arka plana düzleştirir."""
    from PIL import Image

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def convert_image_formats(
    src_list: list[str],
    target: str,
    target_fmt: str = "PNG",
    quality: int = 90,
    progress_cb: Callable[[float, str], None] | None = None,
) -> str:
    """Seçili görselleri PNG, JPG veya JPEG formatına toplu veya tekil olarak dönüştürür."""
    from PIL import Image, ImageOps

    fmt_clean = (target_fmt or "PNG").strip().upper()
    if fmt_clean not in ("PNG", "JPG", "JPEG"):
        raise ValueError(f"Desteklenmeyen görsel hedef formatı: {target_fmt}")

    ext = fmt_clean.lower()
    pil_fmt = "PNG" if fmt_clean == "PNG" else "JPEG"
    q_val = max(30, min(100, int(quality)))
    total = len(src_list)
    if total == 0:
        raise ValueError("Dönüştürülecek görsel seçilmedi.")

    multi_dir_mode = total > 1 or os.path.isdir(target)
    if multi_dir_mode:
        os.makedirs(target, exist_ok=True)
    reserved_paths = {os.path.normcase(os.path.abspath(p)) for p in src_list}

    for i, src_path in enumerate(src_list):
        if multi_dir_mode:
            stem = os.path.splitext(os.path.basename(src_path))[0]
            cand = os.path.join(target, f"{stem}.{ext}")
            norm_cand = os.path.normcase(os.path.abspath(cand))
            if is_same_path(src_path, cand) or norm_cand in reserved_paths or os.path.exists(cand):
                cand = os.path.join(target, f"{stem}_donusturulmus.{ext}")
                norm_cand = os.path.normcase(os.path.abspath(cand))
                idx_c = 2
                while is_same_path(src_path, cand) or norm_cand in reserved_paths or os.path.exists(cand):
                    cand = os.path.join(target, f"{stem}_donusturulmus_{idx_c}.{ext}")
                    norm_cand = os.path.normcase(os.path.abspath(cand))
                    idx_c += 1
            out_file = cand
            reserved_paths.add(os.path.normcase(os.path.abspath(out_file)))
        else:
            out_file = target
            if is_same_path(src_path, out_file):
                root, cur_ext = os.path.splitext(out_file)
                out_file = f"{root}_donusturulmus{cur_ext}"

        with Image.open(src_path) as im:
            im = ImageOps.exif_transpose(im)
            if pil_fmt == "JPEG":
                out_im = _prepare_rgb_for_jpeg(im)
                out_im.save(out_file, format="JPEG", quality=q_val, optimize=True)
            else:
                if im.mode == "P":
                    im = im.convert("RGBA")
                elif im.mode == "CMYK":
                    im = im.convert("RGB")
                im.save(out_file, format="PNG", optimize=True)

        if progress_cb is not None:
            progress_cb((i + 1) / total, f"Dönüştürülüyor: {i + 1} / {total} görsel...")

    return f"Toplam {total} görsel {fmt_clean} formatına dönüştürüldü."


def convert_pdf_to_images(
    src_path: str,
    target_dir: str,
    img_fmt: str,
    dpi: int,
    progress_cb: Callable[[float, str], None] | None = None,
) -> str:
    """PDF sayfalarını seçilen format ve DPI'da görsel dosyaları olarak dışa aktarır."""
    base_name = os.path.splitext(os.path.basename(src_path))[0]
    with open_pdf_checked(src_path) as doc:
        total = doc.page_count
        pad_width = max(2, len(str(total)))
        ext = "png" if img_fmt == "PNG" else "jpg"
        for i in range(total):
            pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
            out_file = os.path.join(target_dir, f"{base_name}_sayfa_{i + 1:0{pad_width}d}.{ext}")
            if ext == "jpg":
                pix.save(out_file, jpg_quality=92)
            else:
                pix.save(out_file)
            if progress_cb is not None:
                progress_cb((i + 1) / total, f"Kaydediliyor: {i + 1} / {total} sayfa...")
    return f"Toplam {total} sayfa {img_fmt} ({dpi} DPI) olarak klasöre kaydedildi."


def convert_docx_to_pdf(
    src_path: str,
    target: str,
    status_cb: Callable[[str], None] | None = None,
) -> str:
    """DOCX belgesini dxpdf veya yedek olarak LibreOffice ile PDF'e çevirir."""
    if status_cb is not None:
        status_cb("Word belgesi PDF'e dönüştürülüyor...")
    dx_err: Exception | None = None
    missing_dxpdf = False
    try:
        import dxpdf
        dxpdf.convert_file(src_path, target)
        return "Word (.docx) belgesi başarıyla PDF'e dönüştürüldü."
    except ImportError:
        missing_dxpdf = True
    except Exception as err:
        dx_err = err

    try:
        convert_office_via_libreoffice(src_path, target)
        return "Word (.docx) belgesi başarıyla PDF'e dönüştürüldü."
    except FileNotFoundError:
        if missing_dxpdf:
            raise RuntimeError("'dxpdf' kütüphanesi kurulu değil (ve LibreOffice bulunamadı). PowerShell'de: pip install dxpdf")
        if dx_err is not None:
            raise dx_err
        raise


def convert_pdf_to_docx(
    src_path: str,
    target: str,
    fix_tr: bool = True,
    status_cb: Callable[[str], None] | None = None,
) -> str:
    """PDF belgesini pdf2docx ile düzenlenebilir DOCX dosyasına dönüştürür."""
    if status_cb is not None:
        status_cb("PDF düzenlenebilir Word (.docx) belgesine çevriliyor...")
    try:
        from pdf2docx import Converter
    except ImportError:
        raise RuntimeError("'pdf2docx' kütüphanesi kurulu değil. PowerShell'de: pip install pdf2docx")

    cv = Converter(src_path)
    try:
        cv.convert(target, start=0, end=None)
    finally:
        cv.close()

    if fix_tr:
        if status_cb is not None:
            status_cb("Türkçe karakterler onarılıyor...")
        fix_docx_turkish_chars(target)
    return "PDF başarıyla Word (.docx) belgesine dönüştürüldü."


def convert_pdf_to_pptx(
    src_path: str,
    target: str,
    dpi: int,
    progress_cb: Callable[[float, str], None] | None = None,
) -> str:
    """PDF sayfalarını PowerPoint (.pptx) slaytlarına dönüştürür."""
    try:
        from pptx import Presentation
        from pptx.util import Inches
    except ImportError:
        raise RuntimeError("'python-pptx' kütüphanesi kurulu değil. PowerShell'de: pip install python-pptx")

    with open_pdf_checked(src_path) as doc:
        total = doc.page_count
        if total == 0:
            raise ValueError("PDF belgesi boş (0 sayfa).")

        prs = Presentation()
        first_rect = doc[0].rect
        w_in = first_rect.width / 72.0
        h_in = first_rect.height / 72.0
        scale = min(1.0, 50.0 / max(w_in, h_in, 1.0))
        prs.slide_width = Inches(w_in * scale)
        prs.slide_height = Inches(h_in * scale)
        blank_layout = prs.slide_layouts[6]

        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            img_stream = BytesIO(pix.tobytes("jpeg", jpg_quality=85))
            slide = prs.slides.add_slide(blank_layout)
            slide_w = prs.slide_width
            slide_h = prs.slide_height
            page_ratio = page.rect.width / max(1.0, page.rect.height)
            slide_ratio = slide_w / max(1.0, slide_h)

            if abs(page_ratio - slide_ratio) < 0.01:
                slide.shapes.add_picture(img_stream, 0, 0, width=slide_w, height=slide_h)
            elif page_ratio > slide_ratio:
                pic_w = slide_w
                pic_h = int(slide_w / page_ratio)
                top = int((slide_h - pic_h) / 2)
                slide.shapes.add_picture(img_stream, 0, top, width=pic_w, height=pic_h)
            else:
                pic_h = slide_h
                pic_w = int(slide_h * page_ratio)
                left = int((slide_w - pic_w) / 2)
                slide.shapes.add_picture(img_stream, left, 0, width=pic_w, height=pic_h)

            if progress_cb is not None:
                progress_cb((i + 1) / total, f"Slayt hazırlanıyor: {i + 1} / {total}...")

    prs.save(target)
    return f"Toplam {total} sayfa PowerPoint (.pptx) sunumuna dönüştürüldü."


def convert_pptx_to_pdf(
    src_path: str,
    target: str,
    status_cb: Callable[[str], None] | None = None,
) -> str:
    """PowerPoint sunumunu COM arayüzü veya LibreOffice kullanarak PDF'e çevirir."""
    if status_cb is not None:
        status_cb("PowerPoint sunumu PDF'e dönüştürülüyor...")

    converted = False
    com_err = None
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        presentation = None
        powerpoint = None
        should_quit = False
        try:
            powerpoint = comtypes.client.CreateObject("PowerPoint.Application")
            existing_count = powerpoint.Presentations.Count
            should_quit = existing_count == 0
            presentation = powerpoint.Presentations.Open(os.path.abspath(src_path), True, False, False)
            presentation.SaveAs(os.path.abspath(target), 32)
            presentation.Close()
            presentation = None
            converted = True
        finally:
            if presentation is not None:
                try:
                    presentation.Close()
                except Exception:
                    pass
            if should_quit and powerpoint is not None:
                try:
                    powerpoint.Quit()
                except Exception:
                    pass
            comtypes.CoUninitialize()
    except Exception as err:
        com_err = err

    if not converted:
        try:
            convert_office_via_libreoffice(src_path, target)
        except FileNotFoundError:
            raise RuntimeError(
                f"PPTX → PDF dönüşümü için Microsoft PowerPoint veya LibreOffice kurulu olmalıdır.\n\n({com_err})"
            )

    return "PowerPoint sunumu başarıyla PDF'e dönüştürüldü."
