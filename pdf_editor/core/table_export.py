"""PDF tablolarını otomatik algılama ve tek tıkla Excel (.xlsx), CSV (.csv) ve Pano (TSV) dışa aktarma motoru."""

from __future__ import annotations

import csv
import io
import re
import statistics
import zipfile
from xml.sax.saxutils import escape as _xml_escape
import pymupdf


def _clean_cell_text(val) -> str:
    if val is None:
        return ""
    s = str(val).replace("\xa0", " ").replace("\r", "\n")
    s = re.sub(r"[ \t]*\n+[ \t]*", " ", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def _extract_rows_accurate(page: pymupdf.Page, table_obj) -> list[list[str]]:
    """
    t.extract() dönem dönem noktalama (ör. 1250.50 -> '1250 50 .') ve Türkçe büyük harfleri böldüğü için,
    her hücrenin kesin koordinat kutusundan page.get_text('text', clip=...) ile okuma yapar.
    """
    t_rows = getattr(table_obj, "rows", None)
    if not t_rows:
        return table_obj.extract()
    out_rows: list[list[str]] = []
    for row_obj in t_rows:
        cells = getattr(row_obj, "cells", None) or ()
        r_vals: list[str] = []
        prev_rect = None
        for c_rect in cells:
            if c_rect is None:
                r_vals.append("")
                prev_rect = None
                continue
            if prev_rect is not None and tuple(c_rect) == tuple(prev_rect):
                r_vals.append("")
                continue
            prev_rect = c_rect
            try:
                txt = page.get_text("text", clip=pymupdf.Rect(c_rect))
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


def _fallback_cluster_words_to_table(page: pymupdf.Page, clip_rect: pymupdf.Rect | None) -> list[list[str]]:
    """Çizgisiz (borderless) alan seçildiğinde kelimelerin (x, y) hizalamasından sütun/satır çıkarır."""
    if clip_rect is not None:
        q_rect = (pymupdf.Rect(clip_rect) + (-3.0, -3.0, 3.0, 3.0)).intersect(page.rect)
        raw_words = page.get_text("words", clip=q_rect)
        keep_box = pymupdf.Rect(clip_rect) + (-2.0, -2.0, 2.0, 2.0)
        words = [
            w for w in raw_words
            if keep_box.contains(pymupdf.Point((w[0] + w[2]) * 0.5, (w[1] + w[3]) * 0.5))
        ]
    else:
        words = page.get_text("words")
    if not words:
        return []

    # (x0, y0, x1, y1, word, block, line, word_no)
    sorted_w = sorted(words, key=lambda w: ((w[1] + w[3]) * 0.5, w[0]))
    rows_words: list[list[tuple]] = []
    cur_row: list[tuple] = []
    cur_y: float | None = None
    heights = [max(4.0, float(w[3] - w[1])) for w in sorted_w]
    med_h = statistics.median(heights) if heights else 10.0
    row_tol = max(3.5, med_h * 0.52)

    for w in sorted_w:
        ym = (w[1] + w[3]) * 0.5
        if cur_y is None or abs(ym - cur_y) <= row_tol:
            cur_row.append(w)
            cur_y = ym if cur_y is None else (cur_y * 0.7 + ym * 0.3)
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

    # Hücre kümelerini aynı satırdaki büyük yatay boşluklara göre böl
    gap_thresh = max(7.0, med_h * 0.85)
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

    # Çoklu hücreli satırların X aralıklarından sütun bantlarını çıkar (tek satırlık geniş başlıklar sütunları eritmesin)
    span_source.sort(key=lambda sp: sp[0])
    col_bands: list[list[float]] = []
    for sp0, sp1 in span_source:
        if not col_bands or sp0 > col_bands[-1][1] + 4.0:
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
    """Seçilen kırpma alanı içinde gerçek kenarlık çizgisi/kutusu olup olmadığını kontrol eder."""
    q_r = (clip_r + (-4.0, -4.0, 4.0, 4.0)).intersect(page.rect)
    try:
        drawings = page.get_drawings()
    except Exception:
        return True
    line_hits = 0
    for dr in drawings:
        r = dr.get("rect")
        if r is None:
            continue
        dr_r = pymupdf.Rect(r)
        if not dr_r.intersects(q_r):
            continue
        w, h = dr_r.width, dr_r.height
        if w >= 12.0 or h >= 12.0:
            line_hits += 1
            if line_hits >= 2:
                return True
    return False


def extract_tables_from_page(
    page: pymupdf.Page,
    page_idx: int = 0,
    clip_disp_rect: pymupdf.Rect | tuple[float, float, float, float] | None = None,
) -> list[dict]:
    """
    Sayfadaki (veya belirtilen kırpma kutusundaki) PDF tablolarını bulur.
    Önce çizgili tabloları (lines_strict -> lines), ardından çizgisiz metin hizalı tabloları dener.
    """
    clip_r = pymupdf.Rect(clip_disp_rect) if clip_disp_rect is not None else None
    extracted: list[dict] = []
    clip_word_count = 0
    use_lines = True
    if clip_r is not None:
        try:
            q_r = (clip_r + (-2.0, -2.0, 2.0, 2.0)).intersect(page.rect)
            clip_word_count = len(page.get_text("words", clip=q_r))
        except Exception:
            clip_word_count = 0
        use_lines = _clip_has_table_lines(page, clip_r)

    strategies = (("lines_strict", "lines") if use_lines else ()) if clip_r is not None else ("lines_strict", "lines", "text")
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
                if inter.get_area() < bbox_t.get_area() * 0.45:
                    continue
            try:
                raw_mat = _extract_rows_accurate(page, t)
                rows = _normalize_table_rows(raw_mat)
            except Exception:
                rows = []
            if not rows:
                continue
            col_cnt = max(len(r) for r in rows)
            if strat == "text" and col_cnt < 2 and len(rows) < 2:
                continue
            total_cells_words += sum(len(c.split()) for r in rows for c in r if c)
            bbox = tuple(float(v) for v in bbox_t)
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

    # Kullanıcı dikdörtgen bölge seçtiyse ve çizgili yakalanmadıysa sıkı koordinat kümelemesiyle çıkar
    if not extracted and clip_r is not None:
        fb_rows = _fallback_cluster_words_to_table(page, clip_r)
        if fb_rows:
            extracted.append({
                "page_idx": int(page_idx),
                "table_idx": 1,
                "title": f"Sayfa {page_idx + 1} - Seçilen Tablo",
                "rows": fb_rows,
                "row_count": len(fb_rows),
                "col_count": max(len(r) for r in fb_rows),
                "bbox": tuple(float(v) for v in clip_r),
                "strategy": "word_cluster",
            })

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
