"""Üstbilgi, altbilgi ve dinamik sayfa numarası ekleme motoru (Türkçe Unicode + 4 rotasyon uyumlu)."""

from __future__ import annotations

from datetime import datetime
import os
import pymupdf

from pdf_editor.core.annotations import _pick_unicode_fontfile, hex_to_rgb01, mutate_page


def parse_page_range_spec(spec: str, total_pages: int) -> list[int]:
    """
    '1-3, 5, 8-10' formatındaki 1-tabanlı sayfa aralığını 0-tabanlı sıralı indeks listesine çevirir.
    Boş bırakılırsa tüm sayfalar ([0, ..., total_pages - 1]) döndürülür.
    """
    raw = (spec or "").strip()
    if not raw:
        return list(range(total_pages))
    chosen: set[int] = set()
    for part in raw.split(","):
        piece = part.strip()
        if not piece:
            continue
        if "-" in piece:
            bounds = piece.split("-", 1)
            try:
                lo = int(bounds[0].strip())
                hi = int(bounds[1].strip())
            except ValueError as exc:
                raise ValueError(f"Geçersiz sayfa aralığı: '{piece}'") from exc
            if lo > hi:
                lo, hi = hi, lo
            for p in range(max(1, lo), min(total_pages, hi) + 1):
                chosen.add(p - 1)
        else:
            try:
                p = int(piece)
            except ValueError as exc:
                raise ValueError(f"Geçersiz sayfa numarası: '{piece}'") from exc
            if 1 <= p <= total_pages:
                chosen.add(p - 1)
    return sorted(chosen)


def _expand_tokens(
    template: str,
    *,
    page_num: int,
    total_pages: int,
    doc_title: str,
    date_str: str,
) -> str:
    if not template:
        return ""
    out = template
    out = out.replace("{page}", str(page_num))
    out = out.replace("{sayfa}", str(page_num))
    out = out.replace("{total}", str(total_pages))
    out = out.replace("{toplam}", str(total_pages))
    out = out.replace("{date}", date_str)
    out = out.replace("{tarih}", date_str)
    out = out.replace("{title}", doc_title)
    out = out.replace("{dosya}", doc_title)
    return out


def apply_header_footer(
    doc: pymupdf.Document,
    *,
    header_left: str = "",
    header_center: str = "",
    header_right: str = "",
    footer_left: str = "",
    footer_center: str = "",
    footer_right: str = "",
    start_number: int = 1,
    font_size: float = 10.0,
    color_hex: str = "#334155",
    margin_pt: float = 24.0,
    skip_first_page: bool = False,
    page_range: str = "",
    doc_path: str = "",
) -> list[int]:
    """
    Seçilen sayfalara Türkçe Unicode font ile sol/orta/sağ üstbilgi ve altbilgi yazar.
    Değiştirilen 0-tabanlı sayfa indekslerini döndürür (Ctrl+Z / Ctrl+Y geçmişiyle tam uyumlu).
    """
    templates = (header_left, header_center, header_right, footer_left, footer_center, footer_right)
    if not any((t or "").strip() for t in templates):
        raise ValueError("En az bir üstbilgi veya altbilgi alanı doldurulmalıdır.")

    total = doc.page_count
    target_indices = parse_page_range_spec(page_range, total)
    if skip_first_page and 0 in target_indices:
        target_indices = [idx for idx in target_indices if idx != 0]
    if not target_indices:
        raise ValueError("Belirtilen aralıkta uygulanacak sayfa bulunamadı.")

    font_path = _pick_unicode_fontfile(bold=False, italic=False)
    font = pymupdf.Font(fontfile=font_path) if font_path else pymupdf.Font("helv")
    rgb = hex_to_rgb01(color_hex)
    f_size = max(6.5, min(28.0, float(font_size)))
    margin = max(10.0, min(110.0, float(margin_pt)))
    base_num = int(start_number)
    date_str = datetime.now().strftime("%d.%m.%Y")
    doc_title = (doc.metadata or {}).get("title") or (os.path.basename(doc_path) if doc_path else "Belge")
    total_display = base_num + total - 1 if base_num != 1 else total

    modified: list[int] = []
    for p_idx in target_indices:
        disp_num = base_num + (p_idx - (1 if skip_first_page and base_num == 1 and p_idx >= 1 else 0))
        if not skip_first_page or base_num != 1:
            disp_num = base_num + p_idx

        slots = [
            _expand_tokens(t, page_num=disp_num, total_pages=total_display, doc_title=doc_title, date_str=date_str)
            for t in templates
        ]
        if not any(slots):
            continue

        with mutate_page(doc, p_idx) as page:
            pw = float(page.rect.width)
            ph = float(page.rect.height)
            derot = page.derotation_matrix
            # TextWriter ham (döndürülmemiş) uzayda çalışır; dik görüntü için page.rect noktasını derot ile çevir
            y_head = min(ph - 12.0, margin + f_size * 0.85)
            y_foot = max(margin + f_size, ph - margin)

            tw = pymupdf.TextWriter(page.mediabox)
            rot_deg = int(page.rotation) % 360

            def _place(text: str, align: str, y_disp: float):
                if not text:
                    return
                txt_w = font.text_length(text, fontsize=f_size)
                if align == "left":
                    x_disp = margin
                elif align == "right":
                    x_disp = max(margin, pw - margin - txt_w)
                else:
                    x_disp = max(margin, (pw - txt_w) * 0.5)
                pt_raw = pymupdf.Point(x_disp, y_disp) * derot
                if rot_deg == 0:
                    tw.append(pt_raw, text, font=font, fontsize=f_size)
                else:
                    # Döndürülmüş sayfalarda insert_text rotate=-rot_deg / morphed açı gerektirir
                    page.insert_text(
                        pymupdf.Point(x_disp, y_disp),
                        text,
                        fontsize=f_size,
                        fontname="f_hf_tr" if font_path else "helv",
                        fontfile=font_path,
                        color=rgb,
                    )

            hl, hc, hr, fl, fc, fr = slots
            for txt, aln, y_pos in (
                (hl, "left", y_head),
                (hc, "center", y_head),
                (hr, "right", y_head),
                (fl, "left", y_foot),
                (fc, "center", y_foot),
                (fr, "right", y_foot),
            ):
                _place(txt, aln, y_pos)

            if rot_deg == 0:
                tw.write_text(page, color=rgb, overlay=True)
        modified.append(p_idx)

    return modified
