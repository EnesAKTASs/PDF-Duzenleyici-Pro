"""Vektör ve kalibre ölçek destekli PDF ölçüm araçları (Mesafe, Çevre, Alan)."""

from __future__ import annotations

import html
import json
import math
import pymupdf

from pdf_editor.core.annotations import _pick_unicode_fontfile, hex_to_rgb01, mutate_page

MEASURE_UNIT_SPECS = {
    "cm": ("cm", "cm²", 2.54 / 72.0),
    "mm": ("mm", "mm²", 25.4 / 72.0),
    "m": ("m", "m²", 0.0254 / 72.0),
    "in": ("in", "in²", 1.0 / 72.0),
    "pt": ("pt", "pt²", 1.0),
}


def convert_pt_length(pts: float, unit: str = "cm", scale_ratio: float = 1.0) -> float:
    _u_len, _u_area, fac = MEASURE_UNIT_SPECS.get(unit, MEASURE_UNIT_SPECS["cm"])
    return float(pts) * fac * max(1e-6, float(scale_ratio))


def convert_pt_area(area_pt2: float, unit: str = "cm", scale_ratio: float = 1.0) -> float:
    _u_len, _u_area, fac = MEASURE_UNIT_SPECS.get(unit, MEASURE_UNIT_SPECS["cm"])
    sc = max(1e-6, float(scale_ratio))
    return float(area_pt2) * (fac * sc) ** 2


def compute_distance_metrics(
    p0_pt: tuple[float, float],
    p1_pt: tuple[float, float],
    unit: str = "cm",
    scale_ratio: float = 1.0,
) -> dict:
    dx = float(p1_pt[0]) - float(p0_pt[0])
    dy = float(p1_pt[1]) - float(p0_pt[1])
    len_pt = math.hypot(dx, dy)
    val = convert_pt_length(len_pt, unit=unit, scale_ratio=scale_ratio)
    angle = math.degrees(math.atan2(-dy, dx))
    u_lbl = MEASURE_UNIT_SPECS.get(unit, MEASURE_UNIT_SPECS["cm"])[0]
    return {
        "length_pt": len_pt,
        "value": val,
        "angle_deg": angle,
        "label": f"{val:.2f} {u_lbl}",
    }


def compute_polyline_perimeter(
    pts_pt: list[tuple[float, float]],
    unit: str = "cm",
    scale_ratio: float = 1.0,
) -> dict:
    if len(pts_pt) < 2:
        u_lbl = MEASURE_UNIT_SPECS.get(unit, MEASURE_UNIT_SPECS["cm"])[0]
        return {"length_pt": 0.0, "value": 0.0, "label": f"Çevre: 0.00 {u_lbl}"}
    total_pt = sum(
        math.hypot(pts_pt[i + 1][0] - pts_pt[i][0], pts_pt[i + 1][1] - pts_pt[i][1])
        for i in range(len(pts_pt) - 1)
    )
    val = convert_pt_length(total_pt, unit=unit, scale_ratio=scale_ratio)
    u_lbl = MEASURE_UNIT_SPECS.get(unit, MEASURE_UNIT_SPECS["cm"])[0]
    return {
        "length_pt": total_pt,
        "value": val,
        "label": f"Çevre: {val:.2f} {u_lbl}",
    }


def compute_polygon_area_and_perimeter(
    pts_pt: list[tuple[float, float]],
    unit: str = "cm",
    scale_ratio: float = 1.0,
) -> dict:
    """Shoelace (Gauss) formülüyle kapalı çokgen alanını ve çevresini hesaplar."""
    u_len, u_area, _ = MEASURE_UNIT_SPECS.get(unit, MEASURE_UNIT_SPECS["cm"])
    n = len(pts_pt)
    if n < 3:
        return {
            "area_pt2": 0.0,
            "area": 0.0,
            "perimeter_pt": 0.0,
            "perimeter": 0.0,
            "label": f"Alan: 0.00 {u_area}",
        }
    s = 0.0
    perim_pt = 0.0
    for i in range(n):
        x0, y0 = pts_pt[i]
        x1, y1 = pts_pt[(i + 1) % n]
        s += x0 * y1 - x1 * y0
        perim_pt += math.hypot(x1 - x0, y1 - y0)
    area_pt2 = 0.5 * abs(s)
    area_val = convert_pt_area(area_pt2, unit=unit, scale_ratio=scale_ratio)
    perim_val = convert_pt_length(perim_pt, unit=unit, scale_ratio=scale_ratio)
    return {
        "area_pt2": area_pt2,
        "area": area_val,
        "perimeter_pt": perim_pt,
        "perimeter": perim_val,
        "label": f"Alan: {area_val:.2f} {u_area} | Çevre: {perim_val:.2f} {u_len}",
    }


def create_measurement_annot(
    doc: pymupdf.Document,
    page_idx: int,
    kind: str,
    disp_pts: list[tuple[float, float]],
    label_text: str,
    color_hex: str = "#0284C7",
) -> int:
    """
    Ölçüm çizgisini/çokgenini ve okunaklı etiketini PDF üzerine Ink anotasyonu olarak yazar.
    Hem Ctrl+Z/Y ile geri alınabilir hem Silgi ile tek tıklamada silinebilir.
    """
    if len(disp_pts) < 2:
        raise ValueError("Ölçüm için en az 2 nokta gereklidir.")

    rgb = hex_to_rgb01(color_hex)
    with mutate_page(doc, page_idx) as page:
        derot = page.derotation_matrix
        pts = list(disp_pts)
        if kind == "area" and len(pts) >= 3:
            pts.append(pts[0])

        def _to_raw_pair(px: float, py: float) -> tuple[float, float]:
            rp = pymupdf.Point(px, py) * derot
            return (float(rp.x), float(rp.y))

        # Çizgiye ek olarak dik ölçü bitiş uçları (distance tick) üret
        strokes: list[list[tuple[float, float]]] = [[_to_raw_pair(px, py) for px, py in pts]]
        if kind == "distance" and len(pts) == 2:
            dx = pts[1][0] - pts[0][0]
            dy = pts[1][1] - pts[0][1]
            d = max(1e-3, math.hypot(dx, dy))
            nx, ny = (-dy / d) * 6.0, (dx / d) * 6.0
            for px, py in pts:
                strokes.append([
                    _to_raw_pair(px - nx, py - ny),
                    _to_raw_pair(px + nx, py + ny),
                ])

        annot = page.add_ink_annot(strokes)
        annot.set_colors(stroke=rgb)
        annot.set_border(width=1.8)
        annot.set_info(
            subject="PDFPRO_MEASURE:" + json.dumps({"kind": kind, "label": label_text}, ensure_ascii=False),
            content=label_text,
        )
        annot.update()
        ax = annot.xref
        del annot

        # Sayfanın kendisi üzerinde net Türkçe ölçüm etiketi (veya küçük etiket anotasyonu değil,
        # AP akışına ekstra etiket çizimi eklemeden temiz FreeText yerine okunur FreeText + Ink yerine
        # tek xref içinde kalması için ek AP yerine Ink + opsiyonel FreeText kullanabiliriz;
        # burada içerik akışını kirletmemek için temiz etiket FreeText de eklenmeden Ink AP stream içine çizim ekleyebiliriz).
        try:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            cx = (min(xs) + max(xs)) * 0.5
            cy = (min(ys) + max(ys)) * 0.5
            if kind == "distance" and len(pts) == 2:
                cx = (pts[0][0] + pts[1][0]) * 0.5
                cy = (pts[0][1] + pts[1][1]) * 0.5 - 10.0

            pw = float(page.rect.width)
            ph = float(page.rect.height)
            font_p = _pick_unicode_fontfile(bold=True, italic=False)
            font = pymupdf.Font(fontfile=font_p) if font_p else pymupdf.Font("helv")
            fsize = 9.5
            tw = font.text_length(label_text, fontsize=fsize) + 12.0
            th = 16.0
            lx0 = max(4.0, min(cx - tw * 0.5, pw - tw - 4.0))
            ly0 = max(4.0, min(cy - th * 0.5, ph - th - 4.0))
            disp_r = pymupdf.Rect(lx0, ly0, lx0 + tw, ly0 + th)
            unrot_r = disp_r * derot
            safe_lbl = html.escape(label_text)
            html_body = (
                "<p style='margin:0;text-align:center;font-family:sans-serif;"
                f"font-size:9pt;font-weight:bold;color:#ffffff'>{safe_lbl}</p>"
            )
            ft = page.add_freetext_annot(
                unrot_r,
                html_body,
                richtext=True,
                fill_color=rgb,
                border_color=rgb,
            )
            ft.set_info(subject=f"PDFPRO_MEASURE_LABEL:{ax}", content=label_text)
            ft.update()
            ft_x = ft.xref
            del ft
            try:
                ink_a = page.load_annot(ax)
                ink_a.set_info(
                    subject="PDFPRO_MEASURE:" + json.dumps(
                        {"kind": kind, "label": label_text, "label_xref": ft_x},
                        ensure_ascii=False,
                    ),
                    content=label_text,
                )
                del ink_a
            except Exception:
                pass
        except Exception:
            pass
    return ax
