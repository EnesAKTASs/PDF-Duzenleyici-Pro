"""PDF tablolarını otomatik algılama ve tek tıkla Excel (.xlsx), CSV (.csv) ve Pano (TSV) dışa aktarma motoru."""

from __future__ import annotations

import base64
import bisect
import csv
import io
import json
import os
import re
import statistics
import tempfile
import urllib.error
import urllib.request
import zipfile
from xml.sax.saxutils import escape as _xml_escape
import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from pdf_editor.core.text_selection import extract_raw_page_text, project_page_text


def _clean_cell_text(val) -> str:
    if val is None:
        return ""
    s = str(val).replace("\xa0", " ").replace("\r", "\n")
    s = re.sub(r"[ \t]*\n+[ \t]*", " ", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def _extract_rows_accurate(
    page: pymupdf.Page,
    table_obj,
    clip_r: pymupdf.Rect | None = None,
    disp_words: list[tuple[float, float, float, float, str]] | None = None,
) -> list[list[str]]:
    """
    t.extract() dönem dönem noktalama (ör. 1250.50 -> '1250 50 .') ve Türkçe büyük harfleri böldüğü için,
    her hücrenin kesin koordinat kutusundan okuma yapar. Döndürülmüş sayfalarda ve kısmi kırpma
    kutusunda display-uzayı kelimelerinden ve satır/sütun kesişimlerinden doğru kırpım üretir.
    """
    t_rows = getattr(table_obj, "rows", None)
    if not t_rows:
        return table_obj.extract()

    is_rot = int(getattr(page, "rotation", 0) or 0) % 360 != 0
    q_clip = (pymupdf.Rect(clip_r) + (-4.0, -4.0, 4.0, 4.0)) if clip_r is not None else None
    if is_rot and disp_words is None:
        disp_words = _extract_display_words(page, clip_r)

    # Eğer kısmi seçim varsa hangi satır ve sütunların kırpma alanı içinde kaldığını belirle
    row_keep: list[int] = []
    col_hits: set[int] = set()
    for r_i, row_obj in enumerate(t_rows):
        cells = getattr(row_obj, "cells", None) or ()
        if q_clip is None:
            row_keep.append(r_i)
            for c_i in range(len(cells)):
                col_hits.add(c_i)
            continue
        row_in = False
        for c_i, c_rect in enumerate(cells):
            if c_rect is None:
                continue
            cr = pymupdf.Rect(c_rect)
            cx = (cr.x0 + cr.x1) * 0.5
            cy = (cr.y0 + cr.y1) * 0.5
            if q_clip.contains(pymupdf.Point(cx, cy)) or (cr & q_clip).get_area() >= cr.get_area() * 0.30:
                row_in = True
                col_hits.add(c_i)
        if row_in:
            row_keep.append(r_i)

    if not row_keep or not col_hits:
        return []
    keep_cols = sorted(col_hits)

    out_rows: list[list[str]] = []
    for r_i in row_keep:
        row_obj = t_rows[r_i]
        cells = getattr(row_obj, "cells", None) or ()
        r_vals: list[str] = []
        prev_rect = None
        for c_i in keep_cols:
            c_rect = cells[c_i] if c_i < len(cells) else None
            if c_rect is None:
                r_vals.append("")
                prev_rect = None
                continue
            if prev_rect is not None and tuple(c_rect) == tuple(prev_rect):
                r_vals.append("")
                continue
            prev_rect = c_rect
            cr = pymupdf.Rect(c_rect)
            if is_rot and disp_words is not None:
                hit_w = [
                    w for w in disp_words
                    if cr.contains(pymupdf.Point((w[0] + w[2]) * 0.5, (w[1] + w[3]) * 0.5))
                ]
                hit_w.sort(key=lambda w: (round((w[1] + w[3]) * 0.5, 1), w[0]))
                txt = " ".join(w[4] for w in hit_w)
            else:
                try:
                    txt = page.get_text("text", clip=cr)
                except Exception:
                    txt = ""
            r_vals.append(txt)
        out_rows.append(r_vals)
    return out_rows or table_obj.extract()


def _normalize_table_rows(raw_rows: list[list]) -> list[list[str]]:
    """Tamamen boş satırları ve hayalet boş sütunları temizleyerek düzenli tablo matrisi üretir."""
    if not raw_rows:
        return []
    cleaned = [[_clean_cell_text(c) for c in row] for row in raw_rows if row is not None]
    cleaned = [r for r in cleaned if any(cell != "" for cell in r)]
    if not cleaned:
        return []
    max_cols = max(len(r) for r in cleaned)
    if max_cols == 0:
        return []
    padded = [r + [""] * (max_cols - len(r)) for r in cleaned]
    keep_cols = [c_idx for c_idx in range(max_cols) if any(row[c_idx] != "" for row in padded)]
    if not keep_cols:
        return []
    return [[row[c_idx] for c_idx in keep_cols] for row in padded]


def _extract_display_words(
    page: pymupdf.Page,
    clip_r: pymupdf.Rect | None = None,
) -> list[tuple[float, float, float, float, str]]:
    """
    Sayfanın tüm kelimelerini (x0, y0, x1, y1, text) her zaman GÖRÜNÜM (display / page.rect)
    koordinat uzayında döndürür (0°/90°/180°/270° döndürme ve CropBox farklarından bağımsızdır).
    """
    keep_box = (pymupdf.Rect(clip_r) + (-2.5, -2.5, 2.5, 2.5)) if clip_r is not None else None
    is_rot = int(getattr(page, "rotation", 0) or 0) % 360 != 0
    if not is_rot:
        try:
            q_r = (pymupdf.Rect(clip_r) + (-3.0, -3.0, 3.0, 3.0)).intersect(page.rect) if clip_r is not None else None
            raw_words = page.get_text("words", clip=q_r) if q_r is not None else page.get_text("words")
        except Exception:
            raw_words = []
        out: list[tuple[float, float, float, float, str]] = []
        for w in raw_words or ():
            txt = str(w[4] or "").strip()
            if not txt:
                continue
            if keep_box is not None and not keep_box.contains(pymupdf.Point((w[0] + w[2]) * 0.5, (w[1] + w[3]) * 0.5)):
                continue
            out.append((float(w[0]), float(w[1]), float(w[2]), float(w[3]), txt))
        if out or page.rect.x0 == 0 and page.rect.y0 == 0:
            return out

    # Döndürülmüş sayfalar veya sıra dışı CropBox: rawdict -> display (rot_mat) karakterlerinden kelimeleri kur
    try:
        raw_text_data = extract_raw_page_text(page)
        chars, _lines = project_page_text(raw_text_data, page.rotation_matrix, 0, 0)
    except Exception:
        return []
    if not chars:
        return []

    filtered = []
    for cx0, cy0, cx1, cy1, ch, _ln in chars:
        if not ch or ch.isspace():
            continue
        if keep_box is not None and not keep_box.contains(pymupdf.Point((cx0 + cx1) * 0.5, (cy0 + cy1) * 0.5)):
            continue
        filtered.append((float(cx0), float(cy0), float(cx1), float(cy1), ch))
    if not filtered:
        return []

    heights = [max(3.0, c[3] - c[1]) for c in filtered]
    med_h = statistics.median(heights) if heights else 10.0
    row_tol = max(2.0, med_h * 0.48)

    # Görsel okuma satırlarına (y orta noktası) göre grupla ve soldan sağa kelimeleştir
    filtered.sort(key=lambda c: ((c[1] + c[3]) * 0.5, c[0]))
    line_groups: list[list[tuple[float, float, float, float, str]]] = []
    cur_grp: list[tuple[float, float, float, float, str]] = []
    cur_ym: float | None = None
    for c in filtered:
        ym = (c[1] + c[3]) * 0.5
        if cur_ym is None or abs(ym - cur_ym) <= row_tol:
            cur_grp.append(c)
            cur_ym = ym if cur_ym is None else (cur_ym * 0.7 + ym * 0.3)
        else:
            line_groups.append(sorted(cur_grp, key=lambda item: item[0]))
            cur_grp = [c]
            cur_ym = ym
    if cur_grp:
        line_groups.append(sorted(cur_grp, key=lambda item: item[0]))

    words_out: list[tuple[float, float, float, float, str]] = []
    for grp in line_groups:
        wx0, wy0, wx1, wy1, buf = grp[0][0], grp[0][1], grp[0][2], grp[0][3], [grp[0][4]]
        for c in grp[1:]:
            char_h = max(3.0, c[3] - c[1], wy1 - wy0)
            space_gap = max(1.4, char_h * 0.22)
            if c[0] - wx1 > space_gap:
                words_out.append((wx0, wy0, wx1, wy1, "".join(buf)))
                wx0, wy0, wx1, wy1, buf = c[0], c[1], c[2], c[3], [c[4]]
            else:
                wx0 = min(wx0, c[0])
                wy0 = min(wy0, c[1])
                wx1 = max(wx1, c[2])
                wy1 = max(wy1, c[3])
                buf.append(c[4])
        words_out.append((wx0, wy0, wx1, wy1, "".join(buf)))
    return words_out


def _cluster_coords_1d(vals: list[float], tol: float = 2.0) -> list[float]:
    if not vals:
        return []
    s = sorted(vals)
    clusters = [[s[0]]]
    for v in s[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [sum(cl) / len(cl) for cl in clusters]


def _extract_display_drawings_grid(
    page: pymupdf.Page,
    clip_r: pymupdf.Rect | None = None,
) -> tuple[bool, list[float], list[float]]:
    """
    Sayfa vektör çizimlerini display uzayına (rotation_matrix) çevirerek tablo çizgisi
    varlığını ve (varsa) dikey sütun / yatay satır kenar koordinatlarını çıkarır.
    """
    q_r = (pymupdf.Rect(clip_r) + (-5.0, -5.0, 5.0, 5.0)).intersect(page.rect) if clip_r is not None else page.rect
    rot_mat = page.rotation_matrix
    try:
        drawings = page.get_drawings()
    except Exception:
        return False, [], []

    line_hits = 0
    x_cands: list[float] = []
    y_cands: list[float] = []
    for dr in drawings:
        r = dr.get("rect")
        if r is None:
            continue
        dr_disp = pymupdf.Rect(r) * rot_mat
        if not dr_disp.intersects(q_r):
            continue
        # Tüm sayfayı kaplayan dev çerçeveleri kenarlık adayı olarak alma
        if clip_r is not None and dr_disp.width > max(clip_r.width * 1.45, page.rect.width * 0.88) and dr_disp.height > max(clip_r.height * 1.45, page.rect.height * 0.88):
            continue
        w, h = dr_disp.width, dr_disp.height
        if w >= 10.0 or h >= 10.0:
            line_hits += 1
        # Dikey kenarlar (ince uzun dikey çizgiler veya hücre dikdörtgenleri)
        if h >= 12.0:
            if w <= 3.5:
                x_cands.append((dr_disp.x0 + dr_disp.x1) * 0.5)
            elif w >= 14.0 and w <= (q_r.width * 1.08):
                x_cands.extend([dr_disp.x0, dr_disp.x1])
        # Yatay kenarlar (ince uzun yatay çizgiler veya hücre/satır dikdörtgenleri)
        if w >= 14.0:
            if h <= 3.5:
                y_cands.append((dr_disp.y0 + dr_disp.y1) * 0.5)
            elif h >= 10.0 and h <= (q_r.height * 1.08):
                y_cands.extend([dr_disp.y0, dr_disp.y1])

    x_edges = _cluster_coords_1d([x for x in x_cands if q_r.x0 - 2.0 <= x <= q_r.x1 + 2.0], tol=2.2)
    y_edges = _cluster_coords_1d([y for y in y_cands if q_r.y0 - 2.0 <= y <= q_r.y1 + 2.0], tol=2.2)
    return (line_hits >= 2), x_edges, y_edges


def _vector_grid_cluster(
    words: list[tuple[float, float, float, float, str]],
    x_edges: list[float],
    y_edges: list[float],
) -> list[list[str]]:
    """Vektör çizgileri veya dolgulu dikdörtgenlerden çıkan kesin ızgaraya kelimeleri oturtur."""
    if not words or len(x_edges) < 3 or len(y_edges) < 3:
        return []
    n_cols = len(x_edges) - 1
    n_rows = len(y_edges) - 1
    if n_cols < 2 and n_rows < 2:
        return []
    mat = [["" for _ in range(n_cols)] for _ in range(n_rows)]
    placed = 0
    for x0, y0, x1, y1, txt in sorted(words, key=lambda item: ((item[1] + item[3]) * 0.5, item[0])):
        cx = (x0 + x1) * 0.5
        cy = (y0 + y1) * 0.5
        if cx < x_edges[0] - 4.0 or cx > x_edges[-1] + 4.0 or cy < y_edges[0] - 4.0 or cy > y_edges[-1] + 4.0:
            continue
        ci = bisect.bisect_right(x_edges, cx) - 1
        ci = max(0, min(n_cols - 1, ci))
        ri = bisect.bisect_right(y_edges, cy) - 1
        ri = max(0, min(n_rows - 1, ri))
        mat[ri][ci] = f"{mat[ri][ci]} {txt}".strip() if mat[ri][ci] else txt
        placed += 1
    if placed < max(2, int(len(words) * 0.5)):
        return []
    norm = _normalize_table_rows(mat)
    if not norm or max(len(r) for r in norm) < 2 or len(norm) < 2:
        return []
    return norm


def _clip_has_raster_image(page: pymupdf.Page, clip_r: pymupdf.Rect | None) -> bool:
    """Seçilen alanın içinde gömülü raster görsel (ekran görüntüsü / tarama) bulunup bulunmadığını kontrol eder."""
    if clip_r is None:
        return False
    try:
        infos = page.get_image_info(xrefs=False)
    except Exception:
        return False
    if not infos:
        return False
    rot_mat = page.rotation_matrix
    q_r = pymupdf.Rect(clip_r) + (-2.0, -2.0, 2.0, 2.0)
    for info in infos:
        bb = info.get("bbox")
        if not bb:
            continue
        im_r = pymupdf.Rect(bb)
        if int(getattr(page, "rotation", 0) or 0) % 360 != 0:
            im_r = im_r * rot_mat
        inter = im_r & q_r
        if not inter.is_empty and inter.get_area() >= min(q_r.get_area(), im_r.get_area()) * 0.20:
            return True
    return False


def _fallback_cluster_words_to_table(
    page: pymupdf.Page,
    clip_rect: pymupdf.Rect | None,
    *,
    pre_words: list[tuple[float, float, float, float, str]] | None = None,
    x_edges: list[float] | None = None,
    y_edges: list[float] | None = None,
) -> list[list[str]]:
    """Çizgisiz veya döndürülmüş sayfalardaki kelimelerin (x, y) hizalamasından ve varsa vektör ızgarasından sütun/satır çıkarır."""
    words = pre_words if pre_words is not None else _extract_display_words(page, clip_rect)
    if not words:
        return []

    if x_edges and y_edges and len(x_edges) >= 3 and len(y_edges) >= 3:
        grid_rows = _vector_grid_cluster(words, x_edges, y_edges)
        if grid_rows:
            return grid_rows

    # (x0, y0, x1, y1, word) display uzayında sırala
    sorted_w = sorted(words, key=lambda w: ((w[1] + w[3]) * 0.5, w[0]))
    rows_words: list[list[tuple]] = []
    cur_row: list[tuple] = []
    cur_y: float | None = None
    heights = [max(3.0, float(w[3] - w[1])) for w in sorted_w]
    med_h = statistics.median(heights) if heights else 10.0
    row_tol = max(2.2, med_h * 0.48)

    for w in sorted_w:
        ym = (w[1] + w[3]) * 0.5
        if cur_y is None:
            cur_row.append(w)
            cur_y = ym
        else:
            prev_y0 = min(item[1] for item in cur_row)
            prev_y1 = max(item[3] for item in cur_row)
            y_over = max(0.0, min(prev_y1, w[3]) - max(prev_y0, w[1]))
            min_h = max(1.0, min(prev_y1 - prev_y0, w[3] - w[1]))
            if abs(ym - cur_y) <= row_tol or (y_over / min_h) >= 0.42:
                cur_row.append(w)
                cur_y = cur_y * 0.7 + ym * 0.3
            else:
                rows_words.append(sorted(cur_row, key=lambda item: item[0]))
                cur_row = [w]
                cur_y = ym
    if cur_row:
        rows_words.append(sorted(cur_row, key=lambda item: item[0]))

    if not rows_words:
        return []
    if len(rows_words) < 2 and clip_rect is None:
        return []

    # Hücre kümelerini aynı satırdaki büyük yatay boşluklara göre böl (ölçekli eşik: sıkışık tablolarda da sütunlar ayrışsın)
    gap_thresh = max(2.8, med_h * 0.68)
    band_pad = max(1.5, min(3.5, med_h * 0.28))
    row_cells: list[list[tuple[float, float, str]]] = []
    all_spans: list[tuple[float, float]] = []
    multi_spans: list[tuple[float, float]] = []

    for rwords in rows_words:
        cells: list[tuple[float, float, str]] = []
        cx0, cx1, parts = rwords[0][0], rwords[0][2], [rwords[0][4]]
        for item in rwords[1:]:
            if item[0] - cx1 > gap_thresh:
                cells.append((cx0, cx1, " ".join(parts)))
                cx0, cx1, parts = item[0], item[2], [item[4]]
            else:
                cx1 = max(cx1, item[2])
                parts.append(item[4])
        cells.append((cx0, cx1, " ".join(parts)))
        row_cells.append(cells)
        all_spans.extend((c[0], c[1]) for c in cells)
        if len(cells) >= 2:
            multi_spans.extend((c[0], c[1]) for c in cells)

    span_source = multi_spans if multi_spans else all_spans
    if not span_source:
        return []

    # Çoklu hücreli satırların X aralıklarından sütun bantlarını çıkar
    span_source.sort(key=lambda sp: sp[0])
    col_bands: list[list[float]] = []
    for sp0, sp1 in span_source:
        if not col_bands or sp0 > col_bands[-1][1] + band_pad:
            col_bands.append([sp0, sp1])
        else:
            col_bands[-1][1] = max(col_bands[-1][1], sp1)

    if len(col_bands) < 2:
        if len(rows_words) < 2:
            return []
        return _normalize_table_rows([[" ".join(c[2] for c in r)] for r in row_cells])

    matrix: list[list[str]] = []
    for rcells in row_cells:
        row_out = [""] * len(col_bands)
        for cx0, cx1, txt in rcells:
            mid = (cx0 + cx1) * 0.5
            best_c = min(
                range(len(col_bands)),
                key=lambda ci: 0.0 if (col_bands[ci][0] - 2.0 <= mid <= col_bands[ci][1] + 2.0)
                else min(abs(mid - col_bands[ci][0]), abs(mid - col_bands[ci][1])),
            )
            row_out[best_c] = f"{row_out[best_c]} {txt}".strip() if row_out[best_c] else txt
        matrix.append(row_out)

    return _normalize_table_rows(matrix)


def _clip_has_table_lines(page: pymupdf.Page, clip_r: pymupdf.Rect) -> bool:
    """Seçilen kırpma alanı içinde gerçek kenarlık çizgisi/kutusu olup olmadığını kontrol eder (rotasyon destekli)."""
    has_lines, _xe, _ye = _extract_display_drawings_grid(page, clip_r)
    return has_lines


def _cluster_true_indices(vals: bytes, thresh_dark_frac: float) -> list[tuple[int, int]]:
    """PIL 1px projeksiyonundan koyu çizgi bantlarının (baş, bitiş) piksel aralıklarını çıkarır."""
    cutoff = int(round(255.0 * (1.0 - thresh_dark_frac)))
    hits = [idx for idx, b_val in enumerate(vals) if b_val <= cutoff]
    if not hits:
        return []
    groups = [[hits[0]]]
    for i in hits[1:]:
        if i <= groups[-1][-1] + 2:
            groups[-1].append(i)
        else:
            groups.append([i])
    return [(g[0], g[-1]) for g in groups]


def render_region_for_table_ocr(page: pymupdf.Page, clip_r: pymupdf.Rect) -> Image.Image:
    """Seçilen PDF bölgesini tablo okuma için kenarlıkları koruyarak keskin RGB PIL görüntüsüne çevirir."""
    safe_r = pymupdf.Rect(clip_r).intersect(page.rect)
    if safe_r.is_empty or safe_r.width < 2 or safe_r.height < 2:
        safe_r = pymupdf.Rect(clip_r)
    max_side = max(1.0, safe_r.width, safe_r.height)
    scale = min(4.2, max(2.2, 1600.0 / max_side))
    pix = page.get_pixmap(clip=safe_r, matrix=pymupdf.Matrix(scale, scale), alpha=False)
    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    # Kırpım kenarına yapışık dış çizgiler kaybolmasın diye ince temiz beyaz çerçeve ekle
    return ImageOps.expand(im, border=14, fill=(255, 255, 255))


_render_region_for_table_ocr = render_region_for_table_ocr


def _extract_table_rows_via_ai_vision(
    pil_img: Image.Image,
    diagnostics: dict | None = None,
) -> list[list[str]]:
    """Yapılandırılmış multimodal AI (Gemini / OpenAI / Anthropic / Ollama Vision) ile görsel tablo okur."""
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    try:
        from pdf_editor.services.translator import TranslationConfigManager
        cfg = TranslationConfigManager()
    except Exception as exc:
        diag["ai_error"] = f"AI yapılandırması yüklenemedi: {exc}"
        return []

    active = str(cfg.data.get("active_provider") or "gemini")
    order = [active] + [p for p in ("gemini", "openai", "anthropic", "openai_compat") if p != active]

    work_im = pil_img.copy()
    if max(work_im.size) > 1800:
        work_im.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    work_im.save(buf, format="PNG")
    b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

    prompt = (
        "Extract the table shown in this image accurately as JSON. "
        "Preserve every row, column header, symbol (e.g. 'x | y', '0', '1'), Turkish characters, and numbers exactly. "
        "Return ONLY valid JSON matching {\"rows\": [[\"col1\", \"col2\"], ...]} with no explanation."
    )

    def _parse_json_rows(raw_txt: str) -> list[list[str]]:
        txt = (raw_txt or "").strip()
        if "```" in txt:
            m_fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, flags=re.IGNORECASE)
            if m_fence:
                txt = m_fence.group(1).strip()
        data = json.loads(txt)
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            rows_raw = data["rows"]
        elif isinstance(data, list):
            if data and all(isinstance(item, dict) for item in data):
                headers: list[str] = []
                for item in data:
                    for k in item.keys():
                        ks = str(k)
                        if ks not in headers:
                            headers.append(ks)
                rows_raw = [headers] + [[item.get(h, "") for h in headers] for item in data]
            else:
                rows_raw = data
        else:
            return []
        return _normalize_table_rows(rows_raw)

    errors: list[str] = []
    any_key = False
    for pid in order:
        p_cfg = cfg.get_provider_config(pid)
        key = str(p_cfg.get("api_key") or "").strip()
        if pid != "ollama" and not key:
            continue
        any_key = True

        if pid == "gemini":
            cand_models = []
            for m in (str(p_cfg.get("model") or "").strip(), "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
                if m and m not in cand_models:
                    cand_models.append(m)
            for mdl in cand_models:
                use_thinking_zero = True
                for _attempt in range(2):
                    try:
                        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
                        gen_cfg: dict = {"temperature": 0.0, "responseMimeType": "application/json"}
                        if use_thinking_zero:
                            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
                        body = {
                            "contents": [{"parts": [{"inlineData": {"mimeType": "image/png", "data": b64_png}}, {"text": prompt}]}],
                            "generationConfig": gen_cfg,
                        }
                        req = urllib.request.Request(
                            url,
                            data=json.dumps(body).encode("utf-8"),
                            headers={"Content-Type": "application/json", "x-goog-api-key": key},
                            method="POST",
                        )
                        with urllib.request.urlopen(req, timeout=24) as resp:
                            res = json.loads(resp.read().decode("utf-8"))
                        for c in res.get("candidates") or ():
                            parts = (c.get("content") or {}).get("parts") or ()
                            txt = "".join(str(p.get("text") or "") for p in parts)
                            rows = _parse_json_rows(txt)
                            if rows:
                                diag["ai_provider"] = f"gemini/{mdl}"
                                return rows
                        errors.append(f"gemini/{mdl}: boş JSON yanıtı")
                        break
                    except urllib.error.HTTPError as err:
                        err_txt = ""
                        try:
                            err_txt = err.read().decode("utf-8", errors="replace")[:180]
                        except Exception:
                            pass
                        if err.code == 400 and use_thinking_zero:
                            use_thinking_zero = False
                            continue
                        errors.append(f"gemini/{mdl}: HTTP {err.code}" + (f" ({err_txt[:80]})" if err_txt else ""))
                        break
                    except Exception as exc:
                        errors.append(f"gemini/{mdl}: {type(exc).__name__}")
                        break

        elif pid in ("openai", "openai_compat"):
            base_url = str(p_cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")
            mdl = str(p_cfg.get("model") or "gpt-4.1-mini").strip()
            try:
                body = {
                    "model": mdl,
                    "temperature": 0.0,
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_png}"}},
                        ],
                    }],
                }
                req = urllib.request.Request(
                    f"{base_url}/chat/completions",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=24) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                txt = (((res.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
                rows = _parse_json_rows(txt)
                if rows:
                    diag["ai_provider"] = f"{pid}/{mdl}"
                    return rows
                errors.append(f"{pid}/{mdl}: boş yanıt")
            except urllib.error.HTTPError as err:
                errors.append(f"{pid}/{mdl}: HTTP {err.code}")
            except Exception as exc:
                errors.append(f"{pid}/{mdl}: {type(exc).__name__}")

        elif pid == "anthropic":
            mdl = str(p_cfg.get("model") or "claude-sonnet-4-0").strip()
            try:
                body = {
                    "model": mdl,
                    "max_tokens": 2048,
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64_png}},
                            {"type": "text", "text": prompt},
                        ],
                    }],
                }
                req = urllib.request.Request(
                    "https://api.anthropic.com/v1/messages",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=24) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                txt = "".join(str(b.get("text") or "") for b in (res.get("content") or ()) if b.get("type") == "text")
                rows = _parse_json_rows(txt)
                if rows:
                    diag["ai_provider"] = f"anthropic/{mdl}"
                    return rows
                errors.append(f"anthropic/{mdl}: boş yanıt")
            except urllib.error.HTTPError as err:
                errors.append(f"anthropic/{mdl}: HTTP {err.code}")
            except Exception as exc:
                errors.append(f"anthropic/{mdl}: {type(exc).__name__}")

        elif pid == "ollama" and active == "ollama":
            base_url = str(p_cfg.get("base_url") or "http://localhost:11434").rstrip("/")
            mdl = str(p_cfg.get("model") or "").strip()
            if mdl:
                try:
                    body = {
                        "model": mdl,
                        "stream": False,
                        "messages": [{"role": "user", "content": prompt, "images": [b64_png]}],
                    }
                    req = urllib.request.Request(
                        f"{base_url}/api/chat",
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=24) as resp:
                        res = json.loads(resp.read().decode("utf-8"))
                    txt = str((res.get("message") or {}).get("content") or "")
                    rows = _parse_json_rows(txt)
                    if rows:
                        diag["ai_provider"] = f"ollama/{mdl}"
                        return rows
                except Exception as exc:
                    errors.append(f"ollama/{mdl}: {type(exc).__name__}")

    if not any_key and not errors:
        diag["ai_error"] = "Yapılandırılmış bir AI Vision API anahtarı bulunamadı."
    elif errors:
        diag["ai_error"] = " | ".join(errors[:2])
    return []


def _extract_table_rows_via_pixel_ocr(pil_img: Image.Image) -> list[list[str]]:
    """Çevrimdışı yedek: C hızlı PIL piksel ızgara tespiti + koyu/açık başlık uyumlu WinRT OCR."""
    try:
        from pdf_editor.core.ocr_engine import ocr_image_files
    except Exception:
        return []

    gray = ImageOps.grayscale(pil_img)
    w, h = gray.size
    if w < 12 or h < 12:
        return []

    bw_lines = gray.point(lambda v: 0 if v < 145 else 255)
    row_proj = bw_lines.resize((1, h), Image.Resampling.BOX).tobytes()
    col_proj = bw_lines.resize((w, 1), Image.Resampling.BOX).tobytes()
    raw_y_bands = _cluster_true_indices(row_proj, 0.50)
    raw_x_bands = _cluster_true_indices(col_proj, 0.50)

    # Kalın koyu dolgulu satır/sütun blokları kenarlık sanılıp silinmesin: yalnızca ince çizgi bantlarını kenarlık say,
    # kalın (>9 px) koyu bantların ise yalnızca alt/üst kenarını sınır olarak al.
    max_line_th = max(8, int(min(w, h) * 0.035))
    y_bands: list[tuple[int, int]] = []
    for ya, yb in raw_y_bands:
        if (yb - ya + 1) <= max_line_th:
            y_bands.append((ya, yb))
        else:
            y_bands.append((ya, min(yb, ya + 2)))
            y_bands.append((max(ya, yb - 2), yb))
    x_bands: list[tuple[int, int]] = []
    for xa, xb in raw_x_bands:
        if (xb - xa + 1) <= max_line_th:
            x_bands.append((xa, xb))
        else:
            x_bands.append((xa, min(xb, xa + 2)))
            x_bands.append((max(xa, xb - 2), xb))

    # Kenarlık çizgilerini sil, renkli dolguları beyazlaştır ve koyu zemindeki açık renk metni (ters kontrast) düzelt
    ink_clean = gray.point(lambda v: 0 if v < 108 else 255)
    has_grid = len(y_bands) >= 2 and len(x_bands) >= 2
    row_ranges: list[tuple[int, int]] = []
    col_ranges: list[tuple[int, int]] = []
    if has_grid:
        row_ranges = [(y_bands[i][1] + 1, y_bands[i + 1][0]) for i in range(len(y_bands) - 1) if y_bands[i + 1][0] - y_bands[i][1] >= 6]
        col_ranges = [(x_bands[j][1] + 1, x_bands[j + 1][0]) for j in range(len(x_bands) - 1) if x_bands[j + 1][0] - x_bands[j][1] >= 6]
        for ya, yb in row_ranges:
            for xa, xb in col_ranges:
                cx0, cy0, cx1, cy1 = xa + 2, ya + 2, max(xa + 3, xb - 2), max(ya + 3, yb - 2)
                if cx1 <= cx0 or cy1 <= cy0:
                    continue
                cell_gray = gray.crop((cx0, cy0, cx1, cy1))
                hist = cell_gray.histogram()
                tot = max(1, sum(hist))
                dark_frac = sum(hist[:115]) / tot
                if dark_frac > 0.58:
                    # Koyu zemin üzerinde beyaz/açık yazı -> tersine çevir
                    fixed_cell = cell_gray.point(lambda v: 0 if v > 175 else 255)
                    ink_clean.paste(fixed_cell, (cx0, cy0))

    drw = ImageDraw.Draw(ink_clean)
    for xa, xb in x_bands:
        drw.rectangle([max(0, xa - 2), 0, min(w - 1, xb + 2), h - 1], fill=255)
    for ya, yb in y_bands:
        drw.rectangle([0, max(0, ya - 2), w - 1, min(h - 1, yb + 2)], fill=255)

    pad = 36
    scale = 2 if max(w, h) >= 500 else 3
    up_img = ImageOps.expand(
        ink_clean.resize((w * scale, h * scale), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(0.5)),
        border=pad,
        fill=255,
    )

    def _run_ocr_words(img_obj: Image.Image, lang_tag: str = "tr") -> list[tuple[float, float, float, float, str]]:
        with tempfile.TemporaryDirectory() as td:
            tmp_png = os.path.join(td, "tbl_ocr.png")
            img_obj.save(tmp_png)
            ocr_res = ocr_image_files([tmp_png], lang_tag=lang_tag, auto_rotate=False)
            lines = (ocr_res[0].get("lines") or ()) if ocr_res else ()
        out_w: list[tuple[float, float, float, float, str]] = []
        for ln in lines:
            for w_item in ln.get("words") or ():
                txt = str(w_item.get("text") or "").strip()
                if not txt:
                    continue
                ox0 = (float(w_item["x"]) - pad) / scale
                oy0 = (float(w_item["y"]) - pad) / scale
                ox1 = ox0 + float(w_item["w"]) / scale
                oy1 = oy0 + float(w_item["h"]) / scale
                out_w.append((ox0, oy0, ox1, oy1, txt))
        return out_w

    ocr_words = _run_ocr_words(up_img, "tr")
    if not ocr_words:
        ocr_words = _run_ocr_words(up_img, "en-US")

    if row_ranges and col_ranges:
        mat = [["" for _ in col_ranges] for _ in row_ranges]
        y_mids = [(a + b) * 0.5 for a, b in row_ranges]
        x_mids = [(a + b) * 0.5 for a, b in col_ranges]
        for ox0, oy0, ox1, oy1, txt in sorted(ocr_words, key=lambda item: (item[1], item[0])):
            cx = (ox0 + ox1) * 0.5
            cy = (oy0 + oy1) * 0.5
            ri = min(range(len(y_mids)), key=lambda idx: abs(cy - y_mids[idx]))
            ci = min(range(len(x_mids)), key=lambda idx: abs(cx - x_mids[idx]))
            mat[ri][ci] = f"{mat[ri][ci]} {txt}".strip() if mat[ri][ci] else txt

        # Seyrek/küçük tek karakterli hücrelerde bütünleşik OCR boş döndüyse hücreleri sıkı satır sayfasına alıp yeniden tara
        non_empty_slots: list[tuple[int, int, Image.Image]] = []
        for ri, (ya, yb) in enumerate(row_ranges):
            for ci, (xa, xb) in enumerate(col_ranges):
                if xb - xa < 6 or yb - ya < 6:
                    continue
                cell = ink_clean.crop((xa + 2, ya + 2, xb - 2, yb - 2))
                bb = ImageOps.invert(cell).getbbox()
                if bb is not None and not mat[ri][ci]:
                    non_empty_slots.append((ri, ci, cell.crop(bb)))

        total_ink_cells = len(non_empty_slots) + sum(1 for row in mat for c in row if c)
        filled_cells = sum(1 for row in mat for c in row if c)
        if total_ink_cells >= 2 and filled_cells < max(2, int(total_ink_cells * 0.50)) and non_empty_slots:
            sheet_h = max(120, 48 + len(row_ranges) * 64)
            sheet_w = max(480, 80 + len(col_ranges) * 140)
            sheet = Image.new("L", (sheet_w, sheet_h), 255)
            slot_boxes: list[tuple[int, int, int, int, int, int]] = []
            by_row: dict[int, list[tuple[int, Image.Image]]] = {}
            for ri, ci, gl in non_empty_slots:
                by_row.setdefault(ri, []).append((ci, gl))
            for ri, items in by_row.items():
                y_base = 24 + ri * 64
                x_cur = 36
                for ci, gl in items:
                    gh = max(1, gl.height)
                    s_g = max(1.5, 26.0 / gh)
                    gw = max(6, int(round(gl.width * s_g)))
                    nh = max(8, int(round(gh * s_g)))
                    gl2 = gl.resize((gw, nh), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(0.55))
                    px, py = x_cur, y_base + max(0, (32 - nh) // 2)
                    if px + gw + 24 < sheet_w and py + nh + 12 < sheet_h:
                        sheet.paste(gl2, (px, py))
                        slot_boxes.append((ri, ci, px - 10, py - 10, px + gw + 10, py + nh + 10))
                        x_cur += max(56, gw + 42)
            if slot_boxes:
                with tempfile.TemporaryDirectory() as td:
                    sh_p = os.path.join(td, "tbl_sheet.png")
                    sheet.save(sh_p)
                    res_sh = ocr_image_files([sh_p], lang_tag="en-US", auto_rotate=False)
                    sh_lines = (res_sh[0].get("lines") or ()) if res_sh else ()
                for ln in sh_lines:
                    for w_item in ln.get("words") or ():
                        txt = str(w_item.get("text") or "").strip()
                        if not txt:
                            continue
                        wx = float(w_item["x"]) + float(w_item["w"]) * 0.5
                        wy = float(w_item["y"]) + float(w_item["h"]) * 0.5
                        best = min(
                            slot_boxes,
                            key=lambda b: 0.0 if (b[2] <= wx <= b[4] and b[3] <= wy <= b[5])
                            else abs(wx - (b[2] + b[4]) * 0.5) + abs(wy - (b[3] + b[5]) * 0.5) * 2.0,
                        )
                        if (best[2] - 18 <= wx <= best[4] + 18) and (best[3] - 18 <= wy <= best[5] + 18):
                            ri, ci = best[0], best[1]
                            mat[ri][ci] = f"{mat[ri][ci]} {txt}".strip() if mat[ri][ci] else txt

        res_norm = _normalize_table_rows(mat)
        if res_norm:
            return res_norm

    if not ocr_words:
        return []

    # Kenarlıksız görsel tablo -> OCR kelimelerini (x, y) satır/sütunlarına kümele
    sorted_w = sorted(ocr_words, key=lambda item: ((item[1] + item[3]) * 0.5, item[0]))
    heights = [max(6.0, item[3] - item[1]) for item in sorted_w]
    med_h = statistics.median(heights) if heights else 12.0
    row_tol = max(4.0, med_h * 0.55)
    rows_w: list[list[tuple]] = []
    cur_r: list[tuple] = []
    cur_y: float | None = None
    for item in sorted_w:
        ym = (item[1] + item[3]) * 0.5
        if cur_y is None or abs(ym - cur_y) <= row_tol:
            cur_r.append(item)
            cur_y = ym if cur_y is None else (cur_y * 0.7 + ym * 0.3)
        else:
            rows_w.append(sorted(cur_r, key=lambda t: t[0]))
            cur_r = [item]
            cur_y = ym
    if cur_r:
        rows_w.append(sorted(cur_r, key=lambda t: t[0]))
    gap_t = max(8.0, med_h * 0.9)
    rcells = []
    spans = []
    for rw in rows_w:
        cells = []
        cx0, cx1, pts = rw[0][0], rw[0][2], [rw[0][4]]
        for it in rw[1:]:
            if it[0] - cx1 > gap_t:
                cells.append((cx0, cx1, " ".join(pts)))
                cx0, cx1, pts = it[0], it[2], [it[4]]
            else:
                cx1 = max(cx1, it[2])
                pts.append(it[4])
        cells.append((cx0, cx1, " ".join(pts)))
        rcells.append(cells)
        if len(cells) >= 2:
            spans.extend((c[0], c[1]) for c in cells)
    if not spans:
        spans = [(c[0], c[1]) for r in rcells for c in r]
    spans.sort(key=lambda sp: sp[0])
    bands: list[list[float]] = []
    for s0, s1 in spans:
        if not bands or s0 > bands[-1][1] + 4.0:
            bands.append([s0, s1])
        else:
            bands[-1][1] = max(bands[-1][1], s1)
    if len(bands) < 2:
        return _normalize_table_rows([[" ".join(c[2] for c in r)] for r in rcells])
    mat = []
    for r in rcells:
        out_r = [""] * len(bands)
        for cx0, cx1, txt in r:
            mid = (cx0 + cx1) * 0.5
            bi = min(range(len(bands)), key=lambda i: 0.0 if bands[i][0] <= mid <= bands[i][1] else min(abs(mid - bands[i][0]), abs(mid - bands[i][1])))
            out_r[bi] = f"{out_r[bi]} {txt}".strip() if out_r[bi] else txt
        mat.append(out_r)
    return _normalize_table_rows(mat)


def extract_tables_from_region_image(
    pil_img: Image.Image,
    page_idx: int = 0,
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    diagnostics: dict | None = None,
) -> list[dict]:
    """Ekran görüntüsü veya taranmış resim halindeki tablo görselinden önce AI Vision, yoksa Piksel-OCR ile tablo çıkarır."""
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    rows = _extract_table_rows_via_ai_vision(pil_img, diagnostics=diag)
    strategy = "ai_vision"
    if not rows:
        rows = _extract_table_rows_via_pixel_ocr(pil_img)
        strategy = "pixel_ocr"
    if not rows:
        return []
    return [{
        "page_idx": int(page_idx),
        "table_idx": 1,
        "title": f"Sayfa {page_idx + 1} - Görsel Tablo",
        "rows": rows,
        "row_count": len(rows),
        "col_count": max(len(r) for r in rows),
        "bbox": tuple(float(v) for v in bbox),
        "strategy": strategy,
        "ai_provider": diag.get("ai_provider", ""),
    }]


def extract_tables_from_page(
    page: pymupdf.Page,
    page_idx: int = 0,
    clip_disp_rect: pymupdf.Rect | tuple[float, float, float, float] | None = None,
    *,
    allow_raster_fallback: bool = True,
    diagnostics: dict | None = None,
) -> list[dict]:
    """
    Sayfadaki (veya belirtilen kırpma kutusundaki) PDF tablolarını bulur.
    Önce çizgili tabloları (lines_strict -> lines), ardından vektör ızgara/çizgisiz metin
    kümelemesini, görsel/taranmış tablolarda ise AI Vision + Piksel-OCR katmanını çalıştırır.
    """
    clip_r = pymupdf.Rect(clip_disp_rect).intersect(page.rect) if clip_disp_rect is not None else None
    if clip_r is not None and (clip_r.is_empty or clip_r.width < 2.0 or clip_r.height < 2.0):
        clip_r = pymupdf.Rect(clip_disp_rect)

    extracted: list[dict] = []
    is_rot = int(getattr(page, "rotation", 0) or 0) % 360 != 0
    disp_words = _extract_display_words(page, clip_r) if (clip_r is not None or is_rot) else []
    clip_word_count = len(disp_words)
    use_lines, x_edges, y_edges = _extract_display_drawings_grid(page, clip_r)

    if clip_r is not None:
        strategies = ("lines_strict", "lines") if use_lines else ()
    else:
        strategies = ("lines_strict", "lines", "text")

    for strat in strategies:
        try:
            q_clip = (clip_r + (-2.0, -2.0, 2.0, 2.0)).intersect(page.rect) if clip_r is not None else None
            finder = page.find_tables(clip=q_clip, strategy=strat)
            tbls = list(getattr(finder, "tables", None) or ())
        except Exception:
            tbls = []
        if not tbls:
            continue
        cand_list: list[dict] = []
        total_cells_words = 0
        for idx, t in enumerate(tbls):
            bbox_t = pymupdf.Rect(getattr(t, "bbox", None) or (0, 0, 0, 0))
            if clip_r is not None and not bbox_t.is_empty:
                inter = bbox_t & (clip_r + (-8.0, -8.0, 8.0, 8.0))
                if inter.is_empty:
                    continue
            try:
                raw_mat = _extract_rows_accurate(page, t, clip_r=clip_r, disp_words=disp_words if is_rot else None)
                rows = _normalize_table_rows(raw_mat)
            except Exception:
                rows = []
            if not rows:
                continue
            col_cnt = max(len(r) for r in rows)
            if strat == "text" and col_cnt < 2 and len(rows) < 2:
                continue
            # Kırpma modunda tek bir çerçeve kutusu içine gömülmüş 1 sütunlu bozuk yakalamayı reddet (gerçek sütun ayrımı yedek katmanda yapılır)
            if clip_r is not None and (col_cnt < 2 or len(rows) < 2) and clip_word_count >= 4:
                continue
            total_cells_words += sum(len(c.split()) for r in rows for c in r if c)
            bbox = tuple(float(v) for v in (bbox_t & clip_r if (clip_r is not None and not bbox_t.is_empty) else bbox_t))
            cand_list.append({
                "page_idx": int(page_idx),
                "table_idx": idx + 1,
                "title": f"Sayfa {page_idx + 1} - Seçilen Tablo {len(cand_list) + 1}" if clip_r is not None else f"Sayfa {page_idx + 1} - Tablo {len(cand_list) + 1}",
                "rows": rows,
                "row_count": len(rows),
                "col_count": col_cnt,
                "bbox": bbox,
                "strategy": strat,
            })
        if cand_list:
            if clip_r is not None and clip_word_count >= 4 and total_cells_words < clip_word_count * 0.55:
                continue
            extracted = cand_list
            break

    # Kullanıcı dikdörtgen bölge seçtiyse ve çizgili yakalanmadıysa vektör ızgarası + sıkı koordinat kümelemesiyle çıkar
    if not extracted and clip_r is not None:
        fb_rows = _fallback_cluster_words_to_table(
            page, clip_r, pre_words=disp_words, x_edges=x_edges, y_edges=y_edges
        )
        if fb_rows:
            fb_cols = max(len(r) for r in fb_rows)
            has_img = _clip_has_raster_image(page, clip_r)
            # Kırpılan alanda raster görsel varsa ve metin katmanı yalnızca 1 satır / 1 sütun bozuk OCR ise görsel analizi engelleme
            if not (has_img and (len(fb_rows) < 2 or fb_cols < 2)):
                extracted.append({
                    "page_idx": int(page_idx),
                    "table_idx": 1,
                    "title": f"Sayfa {page_idx + 1} - Seçilen Tablo",
                    "rows": fb_rows,
                    "row_count": len(fb_rows),
                    "col_count": fb_cols,
                    "bbox": tuple(float(v) for v in clip_r),
                    "strategy": "vector_grid" if (len(x_edges) >= 3 and len(y_edges) >= 3) else "word_cluster",
                })

    # PDF üzerinde metin katmanı olmayan (veya bozuk kısmi OCR'lı) ekran görüntüsü/taranmış resim tablo ise görsel analiz çalıştır
    if not extracted and clip_r is not None and allow_raster_fallback:
        try:
            reg_img = _render_region_for_table_ocr(page, clip_r)
            extracted = extract_tables_from_region_image(
                reg_img, page_idx=page_idx, bbox=tuple(clip_r), diagnostics=diagnostics
            )
        except Exception as exc:
            if isinstance(diagnostics, dict):
                diagnostics["ai_error"] = str(exc)

    return extracted


def extract_tables_from_document(
    doc: pymupdf.Document,
    page_indices: list[int] | None = None,
) -> list[dict]:
    """Belgedeki tüm sayfalardan (veya verilen sayfa listesinden) tabloları toplar."""
    total = doc.page_count
    targets = list(range(total)) if page_indices is None else [p for p in page_indices if 0 <= p < total]
    all_tables: list[dict] = []
    for p_idx in targets:
        pg = doc[p_idx]
        try:
            all_tables.extend(extract_tables_from_page(pg, page_idx=p_idx))
        finally:
            del pg
    for i, tbl in enumerate(all_tables, start=1):
        tbl["global_idx"] = i
        tbl["title"] = f"Sayfa {tbl['page_idx'] + 1} - Tablo {i}"
    return all_tables


def tables_to_tsv(tables: list[dict]) -> str:
    """Seçilen tabloları doğrudan Excel'e Ctrl+V ile yapıştırılabilir TSV biçimine çevirir."""
    blocks: list[str] = []
    for tbl in tables:
        lines = []
        for row in tbl.get("rows") or []:
            lines.append("\t".join(str(c).replace("\t", " ") for c in row))
        if lines:
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def export_tables_to_csv(tables: list[dict], out_path: str, delimiter: str = ";") -> str:
    """Tabloları Türkçe Windows Excel uyumlu UTF-8 BOM CSV olarak kaydeder."""
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=delimiter)
        for idx, tbl in enumerate(tables):
            if len(tables) > 1:
                if idx > 0:
                    writer.writerow([])
                writer.writerow([tbl.get("title") or f"Tablo {idx + 1}"])
            for row in tbl.get("rows") or []:
                writer.writerow(row)
    return out_path


def _col_letter(col_idx_1based: int) -> str:
    s = ""
    n = int(col_idx_1based)
    while n > 0:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s or "A"


def _maybe_number(val: str):
    """Saf sayısal hücreleri (ör. 1250 veya 42.5) sayı tipi olarak algılar; baştaki sıfırlı kodları metin tutar."""
    s = (val or "").strip()
    if not s or len(s) > 18:
        return None
    if s.startswith("0") and len(s) > 1 and not s.startswith(("0.", "0,")):
        return None
    if re.fullmatch(r"-?\d+", s):
        try:
            return int(s)
        except Exception:
            return None
    if re.fullmatch(r"-?\d+\.\d+", s):
        try:
            return float(s)
        except Exception:
            return None
    return None


def _build_sheet_xml(rows: list[list[str]]) -> bytes:
    max_cols = max((len(r) for r in rows), default=1)
    widths = [10.0] * max_cols
    for r in rows:
        for ci, val in enumerate(r):
            widths[ci] = max(widths[ci], min(48.0, len(str(val or "")) + 3.0))

    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{widths[i]:.1f}" customWidth="1"/>'
        for i in range(max_cols)
    )

    row_parts: list[str] = []
    for r_i, row in enumerate(rows, start=1):
        style_id = 1 if r_i == 1 else 2
        cells_xml: list[str] = []
        for c_i, raw_v in enumerate(row, start=1):
            ref = f"{_col_letter(c_i)}{r_i}"
            num_val = None if r_i == 1 else _maybe_number(raw_v)
            if num_val is not None:
                cells_xml.append(f'<c r="{ref}" s="{style_id}"><v>{num_val}</v></c>')
            else:
                txt = _xml_escape(str(raw_v or ""))
                cells_xml.append(f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t xml:space="preserve">{txt}</t></is></c>')
        row_parts.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')

    xml_str = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(row_parts)}</sheetData>'
        '</worksheet>'
    )
    return xml_str.encode("utf-8")


def export_tables_to_xlsx(tables: list[dict], out_path: str) -> str:
    """
    Tabloları biçimlendirilmiş (kalın başlık satırı, kenarlıklı hücreler, otomatik sütun genişliği)
    gerçek Excel (.xlsx) çalışma kitabı olarak dışa aktarır. Harici kütüphane gerektirmez.
    """
    if not tables:
        raise ValueError("Dışa aktarılacak tablo bulunamadı.")

    used_names: set[str] = set()
    sheets: list[tuple[str, list[list[str]]]] = []
    for i, tbl in enumerate(tables, start=1):
        raw_name = f"Sayfa{tbl.get('page_idx', 0) + 1}_Tablo{i}"
        clean_name = re.sub(r'[\[\]:*?/\\]+', "_", raw_name)[:28]
        base = clean_name
        k = 2
        while clean_name in used_names:
            clean_name = f"{base[:24]}_{k}"
            k += 1
        used_names.add(clean_name)
        rows = tbl.get("rows") or [[""]]
        sheets.append((clean_name, rows))

    content_types_overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(sheets) + 1)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f'{content_types_overrides}'
        '</Types>'
    ).encode("utf-8")

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    ).encode("utf-8")

    sheet_entries = "".join(
        f'<sheet name="{_xml_escape(nm)}" sheetId="{i}" r:id="rId{i}"/>'
        for i, (nm, _) in enumerate(sheets, start=1)
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{sheet_entries}</sheets>'
        '</workbook>'
    ).encode("utf-8")

    wb_rels_entries = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(sheets) + 1)
    )
    styles_rel_id = len(sheets) + 1
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{wb_rels_entries}'
        f'<Relationship Id="rId{styles_rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    ).encode("utf-8")

    # style 0 = default, style 1 = header (kalin + #EEF2FF dolgu + kenarlik), style 2 = hucre (kenarlik)
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF1E3A8A"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFEEF2FF"/></patternFill></fill>'
        '</fills>'
        '<borders count="2">'
        '<border><left/><right/><top/><bottom/><diagonal/></border>'
        '<border>'
        '<left style="thin"><color rgb="FFD1D5DB"/></left>'
        '<right style="thin"><color rgb="FFD1D5DB"/></right>'
        '<top style="thin"><color rgb="FFD1D5DB"/></top>'
        '<bottom style="thin"><color rgb="FFD1D5DB"/></bottom>'
        '<diagonal/>'
        '</border>'
        '</borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
        '</cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", styles_xml)
        for i, (_nm, rows) in enumerate(sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _build_sheet_xml(rows))

    with open(out_path, "wb") as f:
        f.write(buf.getvalue())
    return out_path
