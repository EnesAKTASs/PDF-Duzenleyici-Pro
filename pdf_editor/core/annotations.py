"""Yapışkan not, serbest metin kutusu (FreeText) ve serbest kalem (Ink) PDF anotasyon işlemleri."""

from contextlib import contextmanager
from datetime import datetime
import html
import json
import logging
import math
import os
import re
from PIL import Image, ImageDraw, ImageFont
import pymupdf

from pdf_editor.config.theme import INLINE_EDIT_FONT_SPECS, STICKY_THEMES
from pdf_editor.core.pdf_helpers import strip_html_tags

_logger = logging.getLogger(__name__)


def _pick_unicode_fontfile(bold: bool = False, italic: bool = False) -> str | None:
    """Türkçe karakterleri, parantezleri ve standart boşluğu PyMuPDF rawdict ile uyumlu biçimde koruyan Unicode TTF yolunu seçer.

    Not: segoeui*.ttf, PyMuPDF TextWriter/rawdict içinde parantez '(' / ')' içeren metinlerde
    ValueError/SystemError hatasına yol açabildiği için kasıtlı olarak tercih edilmez.
    """
    win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    candidates = []
    if bold and italic:
        candidates = ["arialbi.ttf", "calibriz.ttf", "verdanaz.ttf", "timesbi.ttf"]
    elif bold:
        candidates = ["arialbd.ttf", "calibrib.ttf", "tahomabd.ttf", "verdanab.ttf", "timesbd.ttf"]
    elif italic:
        candidates = ["ariali.ttf", "calibrii.ttf", "verdanai.ttf", "timesi.ttf"]
    else:
        candidates = ["arial.ttf", "calibri.ttf", "tahoma.ttf", "verdana.ttf", "times.ttf"]
    candidates.extend(["arial.ttf", "calibri.ttf", "tahoma.ttf", "verdana.ttf"])
    for fn in candidates:
        fp = os.path.join(win_fonts, fn)
        if os.path.isfile(fp):
            return fp
    return None


def apply_modern_sticky_appearance(
    doc: pymupdf.Document,
    annot: pymupdf.Annot,
    theme_rgb: tuple[float, float, float] | None = None,
):
    """Demode varsayılan PDF Not ikonu yerine modern yuvarlatılmış rozet görünümlü vektör /AP yazar."""
    try:
        r, g, b = theme_rgb or annot.colors.get("stroke") or (0.96, 0.65, 0.05)
        dr = max(0.0, r * 0.68)
        dg = max(0.0, g * 0.68)
        db = max(0.0, b * 0.68)
        ap_stream = (
            "q\n"
            "0.18 0.20 0.25 rg\n"
            "5 1.8 m 19.5 1.8 l 21.8 4 21.8 18.2 19.5 20.5 c 5 20.5 l 2.8 18.2 2.8 4 5 1.8 c f\n"
            f"{r:.3f} {g:.3f} {b:.3f} rg {dr:.3f} {dg:.3f} {db:.3f} RG 1.15 w 1 j\n"
            "4.2 4.0 m 7.2 4.0 l 4.2 1.2 l 4.2 4.0 l h f\n"
            "4.5 3.4 m 19.0 3.4 l 21.2 5.6 21.2 19.8 19.0 22.0 c 4.5 22.0 l 2.3 19.8 2.3 5.6 4.5 3.4 c B\n"
            "1 1 1 rg\n"
            "5.8 15.8 m 17.6 15.8 l 17.6 17.5 l 5.8 17.5 l f\n"
            "5.8 11.6 m 17.6 11.6 l 17.6 13.3 l 5.8 13.3 l f\n"
            "5.8 7.5 m 13.6 7.5 l 13.6 9.2 l 5.8 9.2 l f\n"
            "Q\n"
        ).encode("ascii")
        ap_xref = doc.get_new_xref()
        doc.update_object(ap_xref, "<< /Type /XObject /Subtype /Form /BBox [0 0 24 24] /Resources << >> >>")
        doc.update_stream(ap_xref, ap_stream)
        doc.xref_set_key(annot.xref, "AP", f"<< /N {ap_xref} 0 R >>")
    except Exception as exc:
        _logger.debug("Modern sticky AP yazılamadı: %s", exc)


@contextmanager
def mutate_page(doc: pymupdf.Document, page_idx: int):
    """Sayfa üzerinde güvenli anotasyon değişikliği yapıp çıkışta reload_page uygular."""
    page = doc[page_idx]
    try:
        yield page
        try:
            doc.reload_page(page)
        except AssertionError as exc:
            _logger.debug("Sayfa yenileme uyarısı (açık Page referansı): %s", exc)
    finally:
        del page


def hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    """#RRGGBB hex rengini [0.0, 1.0] aralığında (r, g, b) demetine çevirir."""
    hx = (hex_color or "#1E1E1E").lstrip("#")
    if len(hx) != 6:
        return (0.12, 0.12, 0.12)
    try:
        return (
            int(hx[0:2], 16) / 255.0,
            int(hx[2:4], 16) / 255.0,
            int(hx[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.12, 0.12, 0.12)


def simplify_stroke_points(pts: list[tuple[float, float]], min_dist_sq: float = 2.25) -> list[tuple[float, float]]:
    """Yakın nokta kümelerini seyrelterek akıcı ancak hafif kalem çizgisi üretir."""
    if len(pts) <= 2:
        return list(pts)
    out = [pts[0]]
    lx, ly = pts[0]
    for x, y in pts[1:-1]:
        if (x - lx) ** 2 + (y - ly) ** 2 >= min_dist_sq:
            out.append((x, y))
            lx, ly = x, y
    out.append(pts[-1])
    return out


def _dist_point_to_segment_sq(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= 1e-6:
        return (px - x1) ** 2 + (py - y1) ** 2
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg_len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return (px - proj_x) ** 2 + (py - proj_y) ** 2


def find_ink_at(p_entry: dict, cx: float, cy: float, hit_pad: float = 7.0) -> dict | None:
    """Tuval üzerindeki (cx, cy) noktasına temas eden serbest kalem çizimini (Ink) bulur."""
    for ink in reversed(p_entry.get("ink_annots", ())):
        ax0, ay0, ax1, ay1 = ink["rect"]
        radius = hit_pad + ink.get("hit_radius", 3.0)
        if not ((ax0 - radius) <= cx <= (ax1 + radius) and (ay0 - radius) <= cy <= (ay1 + radius)):
            continue
        r_sq = radius * radius
        for path in ink.get("paths", ()):
            if len(path) == 1:
                px, py = path[0]
                if (cx - px) ** 2 + (cy - py) ** 2 <= r_sq:
                    return ink
            else:
                for i in range(len(path) - 1):
                    x1, y1 = path[i]
                    x2, y2 = path[i + 1]
                    if _dist_point_to_segment_sq(cx, cy, x1, y1, x2, y2) <= r_sq:
                        return ink
    return None


def extract_page_annotations(
    page: pymupdf.Page,
    full_mat: pymupdf.Matrix,
    page_x: int,
    page_y: int,
    sticky_cache: dict[int, dict],
    freetext_meta: dict[int, dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Sayfadaki yapışkan not, FreeText ve kalem (Ink) anotasyonlarını tuval koordinatlarına eşler."""
    sticky_annots: list[dict] = []
    freetext_annots: list[dict] = []
    ink_annots: list[dict] = []

    try:
        annots_list = list(page.annots())
    except Exception:
        annots_list = []

    a, b, c, d, e, f = full_mat.a, full_mat.b, full_mat.c, full_mat.d, full_mat.e, full_mat.f
    tx = e + page_x
    ty = f + page_y
    scale_px = max(0.5, math.hypot(a, b))

    for annot in annots_list:
        try:
            atype = annot.type[0]
            r_px = annot.rect * full_mat
            ax0 = page_x + min(r_px.x0, r_px.x1)
            ay0 = page_y + min(r_px.y0, r_px.y1)
            ax1 = page_x + max(r_px.x0, r_px.x1)
            ay1 = page_y + max(r_px.y0, r_px.y1)

            if atype == pymupdf.PDF_ANNOT_TEXT:
                cached = sticky_cache.get(annot.xref)
                if cached is not None:
                    content = cached["content"]
                    color = STICKY_THEMES[cached["theme_key"]]["rgb"]
                else:
                    content = annot.info.get("content", "")
                    color = annot.colors.get("stroke") or (0.96, 0.65, 0.05)

                cx_mid = (ax0 + ax1) * 0.5
                cy_mid = (ay0 + ay1) * 0.5
                hw = max(13.0, (ax1 - ax0) * 0.5)
                hh = max(13.0, (ay1 - ay0) * 0.5)
                sticky_annots.append({
                    "xref": annot.xref,
                    "rect": (cx_mid - hw, cy_mid - hh, cx_mid + hw, cy_mid + hh),
                    "color": color,
                    "content": content,
                })

            elif atype == pymupdf.PDF_ANNOT_FREE_TEXT:
                subj = annot.info.get("subject", "")
                if subj.startswith("PDFPRO_MEASURE_LABEL"):
                    continue
                meta = freetext_meta.get(annot.xref)
                if not meta:
                    if subj.startswith("PDFPRO_FT:"):
                        try:
                            meta = json.loads(subj[len("PDFPRO_FT:"):])
                        except Exception:
                            meta = None
                if meta and meta.get("text"):
                    ft_text = meta["text"]
                else:
                    ft_text = annot.get_text().strip() or strip_html_tags(annot.info.get("content", ""))

                freetext_annots.append({
                    "xref": annot.xref,
                    "rect": (ax0, ay0, ax1, ay1),
                    "text": ft_text,
                    "meta": meta,
                })

            elif atype == pymupdf.PDF_ANNOT_INK:
                raw_vertices = annot.vertices or []
                canvas_paths: list[list[tuple[float, float]]] = []
                for sub_path in raw_vertices:
                    c_path: list[tuple[float, float]] = []
                    for pt in sub_path:
                        vx, vy = pt[0], pt[1]
                        c_path.append((vx * a + vy * c + tx, vx * b + vy * d + ty))
                    if c_path:
                        canvas_paths.append(c_path)
                border_w = float((annot.border or {}).get("width") or 2.0)
                nib_meta = "round"
                subj = annot.info.get("subject", "")
                if subj.startswith("PDFPRO_INK:"):
                    try:
                        nib_meta = str(json.loads(subj[len("PDFPRO_INK:"):]).get("nib") or "round")
                    except Exception:
                        pass
                ink_annots.append({
                    "xref": annot.xref,
                    "subtype": "ink",
                    "nib": nib_meta,
                    "rect": (ax0, ay0, ax1, ay1),
                    "paths": canvas_paths,
                    "hit_radius": max(4.0, (border_w * scale_px) * 0.55),
                })

            elif atype in (
                pymupdf.PDF_ANNOT_HIGHLIGHT,
                pymupdf.PDF_ANNOT_UNDERLINE,
                pymupdf.PDF_ANNOT_STRIKE_OUT,
            ):
                mid_y = (ay0 + ay1) * 0.5
                subtype_name = (
                    "highlight"
                    if atype == pymupdf.PDF_ANNOT_HIGHLIGHT
                    else ("underline" if atype == pymupdf.PDF_ANNOT_UNDERLINE else "strikeout")
                )
                ink_annots.append({
                    "xref": annot.xref,
                    "subtype": subtype_name,
                    "rect": (ax0, ay0, ax1, ay1),
                    "paths": [[(ax0, mid_y), (ax1, mid_y)]],
                    "hit_radius": max(4.0, (ay1 - ay0) * 0.5),
                })

            elif atype == pymupdf.PDF_ANNOT_LINE:
                raw_verts = annot.vertices or ()
                if len(raw_verts) >= 2:
                    p0, p1 = raw_verts[0], raw_verts[1]
                    line_paths = [[
                        (p0[0] * a + p0[1] * c + tx, p0[0] * b + p0[1] * d + ty),
                        (p1[0] * a + p1[1] * c + tx, p1[0] * b + p1[1] * d + ty),
                    ]]
                else:
                    line_paths = [[(ax0, ay0), (ax1, ay1)]]
                border_w = float((annot.border or {}).get("width") or 2.5)
                ink_annots.append({
                    "xref": annot.xref,
                    "subtype": "shape",
                    "shape_kind": "line",
                    "rect": (ax0, ay0, ax1, ay1),
                    "paths": line_paths,
                    "hit_radius": max(5.5, (border_w * scale_px) * 0.65),
                })

            elif atype == pymupdf.PDF_ANNOT_SQUARE:
                border_w = float((annot.border or {}).get("width") or 2.5)
                ink_annots.append({
                    "xref": annot.xref,
                    "subtype": "shape",
                    "shape_kind": "rect",
                    "rect": (ax0, ay0, ax1, ay1),
                    "paths": [[(ax0, ay0), (ax1, ay0), (ax1, ay1), (ax0, ay1), (ax0, ay0)]],
                    "hit_radius": max(5.5, (border_w * scale_px) * 0.65),
                })

            elif atype == pymupdf.PDF_ANNOT_CIRCLE:
                border_w = float((annot.border or {}).get("width") or 2.5)
                cx_m = (ax0 + ax1) * 0.5
                cy_m = (ay0 + ay1) * 0.5
                rx_m = max(1.0, (ax1 - ax0) * 0.5)
                ry_m = max(1.0, (ay1 - ay0) * 0.5)
                ell_pts = [
                    (
                        cx_m + rx_m * math.cos(2.0 * math.pi * k / 24.0),
                        cy_m + ry_m * math.sin(2.0 * math.pi * k / 24.0),
                    )
                    for k in range(25)
                ]
                ink_annots.append({
                    "xref": annot.xref,
                    "subtype": "shape",
                    "shape_kind": "ellipse",
                    "rect": (ax0, ay0, ax1, ay1),
                    "paths": [ell_pts],
                    "hit_radius": max(5.5, (border_w * scale_px) * 0.65),
                })
        except Exception:
            continue

    return sticky_annots, freetext_annots, ink_annots


def offset_page_annotations(
    base_stickies: list[dict],
    base_freetexts: list[dict],
    base_inks: list[dict],
    dx: float,
    dy: float,
    sticky_cache: dict[int, dict] | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    """(0, 0) orijinli önbellekli sayfa anotasyonlarını (dx, dy) kaydırarak tuval koordinatlarına uyarlar."""
    s_cache = sticky_cache or {}
    stickies: list[dict] = []
    for st in base_stickies:
        rx0, ry0, rx1, ry1 = st["rect"]
        cached = s_cache.get(st["xref"])
        if cached is not None:
            content = cached["content"]
            color = STICKY_THEMES[cached["theme_key"]]["rgb"]
        else:
            content = st["content"]
            color = st["color"]
        stickies.append({
            "xref": st["xref"],
            "rect": (rx0 + dx, ry0 + dy, rx1 + dx, ry1 + dy),
            "color": color,
            "content": content,
        })

    freetexts = [
        {
            "xref": ft["xref"],
            "rect": (ft["rect"][0] + dx, ft["rect"][1] + dy, ft["rect"][2] + dx, ft["rect"][3] + dy),
            "text": ft["text"],
            "meta": ft["meta"],
        }
        for ft in base_freetexts
    ]

    inks = [
        {
            **ik,
            "rect": (ik["rect"][0] + dx, ik["rect"][1] + dy, ik["rect"][2] + dx, ik["rect"][3] + dy),
            "paths": [[(px + dx, py + dy) for px, py in sub] for sub in ik["paths"]],
        }
        for ik in base_inks
    ]
    return stickies, freetexts, inks


def extract_page_links(page: pymupdf.Page, pix_mat: pymupdf.Matrix, page_count: int) -> list[dict]:
    """Sayfadaki tıklanabilir PDF bağlantılarını (iç atlama / harici URI / adlandırılmış hedef) çıkarır."""
    links_out: list[dict] = []
    try:
        raw_links = page.get_links()
    except Exception:
        raw_links = []

    for lnk in raw_links:
        try:
            kind = int(lnk.get("kind", pymupdf.LINK_NONE))
            from_r = lnk.get("from")
            if from_r is None:
                continue
            # page.get_links()["from"] zaten döndürülmüş görüntüleme (page.rect) uzayındadır
            r_px = pymupdf.Rect(from_r) * pix_mat
            rx0, rx1 = min(r_px.x0, r_px.x1), max(r_px.x0, r_px.x1)
            ry0, ry1 = min(r_px.y0, r_px.y1), max(r_px.y0, r_px.y1)
            if (rx1 - rx0) < 2.0 or (ry1 - ry0) < 2.0:
                continue

            item: dict | None = None
            if kind == pymupdf.LINK_GOTO:
                target_p = lnk.get("page")
                if isinstance(target_p, int) and 0 <= target_p < page_count:
                    to_pt = lnk.get("to")
                    to_y = float(to_pt.y) if (to_pt is not None and hasattr(to_pt, "y")) else None
                    item = {
                        "kind": "goto",
                        "rect": (rx0, ry0, rx1, ry1),
                        "page": target_p,
                        "to_y": to_y,
                        "label": f"Sayfa {target_p + 1}",
                    }
            elif kind == pymupdf.LINK_URI:
                uri = str(lnk.get("uri") or "").strip()
                if uri:
                    item = {
                        "kind": "uri",
                        "rect": (rx0, ry0, rx1, ry1),
                        "uri": uri,
                        "label": uri if len(uri) <= 72 else uri[:69] + "...",
                    }
            elif kind == pymupdf.LINK_NAMED:
                named = str(lnk.get("nameddest") or lnk.get("name") or "").strip()
                if named:
                    item = {
                        "kind": "named",
                        "rect": (rx0, ry0, rx1, ry1),
                        "name": named,
                        "label": f"Bölüm / Eylem: {named}",
                    }
            if item is not None:
                links_out.append(item)
        except Exception:
            continue
    return links_out


def offset_page_links(base_links: list[dict], dx: float, dy: float) -> list[dict]:
    """Önbellekli sayfa bağlantı dikdörtgenlerini (dx, dy) kaydırarak tuval koordinatlarına uyarlar."""
    return [
        {
            **lnk,
            "rect": (lnk["rect"][0] + dx, lnk["rect"][1] + dy, lnk["rect"][2] + dx, lnk["rect"][3] + dy),
        }
        for lnk in base_links
    ]


def flush_sticky_cache_to_doc(doc: pymupdf.Document, total_pages: int, sticky_cache: dict[int, dict]):
    """Bellek önbelleğindeki yapışkan not değişikliklerini kaydedilmeden önce PDF'e işler."""
    for xref, data in list(sticky_cache.items()):
        p_idx = data["page_idx"]
        if 0 <= p_idx < total_pages:
            page = doc[p_idx]
            try:
                annot = page.load_annot(xref)
                rgb = STICKY_THEMES[data["theme_key"]]["rgb"]
                annot.set_info(content=data["content"])
                annot.set_colors(stroke=rgb)
                annot.update()
                apply_modern_sticky_appearance(doc, annot, rgb)
                del annot
                try:
                    doc.reload_page(page)
                except AssertionError:
                    pass
            except Exception:
                pass
            finally:
                del page


def build_freetext_html(raw_text: str, css_font: str, pt_size: int, hex_color: str, bold: bool, italic: bool) -> str:
    """FreeText anotasyonu için biçimlendirilmiş HTML gövdesi üretir."""
    safe_font = re.sub(r"[^A-Za-z0-9 ,'\-_]", "", str(css_font or "sans-serif")).strip() or "sans-serif"
    escaped = html.escape(raw_text).replace("\n", "<br/>")
    if bold:
        escaped = f"<b>{escaped}</b>"
    if italic:
        escaped = f"<i>{escaped}</i>"
    return (
        f'<p style="margin:0; padding:2px; line-height:1.25; text-align:left; '
        f'font-family:{safe_font}; font-size:{pt_size}pt; color:{hex_color};">{escaped}</p>'
    )


def create_sticky_annot_at_pdf_point(
    doc: pymupdf.Document,
    page_idx: int,
    disp_x: float,
    disp_y: float,
    sticky_color_key: str,
    content: str = "",
) -> tuple[int, dict]:
    """Doğrudan sayfa görüntüleme (pt) koordinatına yapışkan not ekler (zoom/scroll bağımsız)."""
    theme = STICKY_THEMES[sticky_color_key]
    with mutate_page(doc, page_idx) as page:
        clamped_x = max(4.0, min(disp_x, page.rect.width - 24.0))
        clamped_y = max(4.0, min(disp_y, page.rect.height - 24.0))
        rot = int(page.rotation or 0) % 360
        unrot_pt = pymupdf.Point(clamped_x, clamped_y) * page.derotation_matrix
        annot = page.add_text_annot(unrot_pt, content, icon="Note")
        annot.set_colors(stroke=theme["rgb"])
        if content:
            annot.set_info(content=content)
        # Döndürülmüş sayfalarda NoRotate simgesinin dik konumu sapmasın diye hedef kutuyu hizala
        target_disp = pymupdf.Rect(clamped_x, clamped_y, clamped_x + 21.0, clamped_y + 21.0)
        if rot == 0:
            annot.update()
            try:
                cur_r = annot.rect
                annot.set_rect(pymupdf.Rect(cur_r.x0, cur_r.y0, cur_r.x0 + 21.0, cur_r.y0 + 21.0))
            except Exception:
                pass
        else:
            try:
                annot.set_rect(target_disp * page.derotation_matrix)
            except Exception:
                pass
            annot.update()
        apply_modern_sticky_appearance(doc, annot, theme["rgb"])
        new_xref = annot.xref
        del annot
    return new_xref, {"xref": new_xref, "color": theme["rgb"], "content": content}


def create_sticky_annot(
    doc: pymupdf.Document,
    page_entry: dict,
    cx: float,
    cy: float,
    sticky_color_key: str,
) -> tuple[int, dict]:
    """Tıklanan tuval koordinatına yeni bir yapışkan not ekler ve (xref, info) döndürür."""
    page_idx = page_entry["page_idx"]
    inv_mat = page_entry["inv_pix_mat"]
    px_pt = pymupdf.Point(cx - page_entry["x"], cy - page_entry["y"])
    disp_pt = px_pt * inv_mat
    return create_sticky_annot_at_pdf_point(
        doc, page_idx, disp_pt.x - 10.0, disp_pt.y - 10.0, sticky_color_key
    )


def _build_calligraphy_stream(
    page: pymupdf.Page,
    disp_pts: list[tuple[float, float]],
    half_w: float,
    rgb: tuple[float, float, float],
) -> tuple[bytes, list[pymupdf.Point]]:
    """45° eğik uçlu kaligrafi darbesi için PDF Form XObject akışı oluşturur."""
    ux = half_w * 0.70710678
    uy = -half_w * 0.70710678
    # CropBox != MediaBox ve döndürülmüş sayfalarda page.transformation_matrix ofseti sıfırlayabildiği için açık CropBox/MediaBox Y-flip matrisi kullan
    inv_page_mat = pymupdf.Matrix(1.0, 0.0, 0.0, -1.0, page.cropbox.x0, page.mediabox.y1 - page.cropbox.y0)
    to_pdf = page.derotation_matrix * inv_page_mat
    r, g, b = rgb
    cmds = [f"{r:.4f} {g:.4f} {b:.4f} rg", f"{r:.4f} {g:.4f} {b:.4f} RG", "0.4 w", "1 j"]
    all_pdf_pts: list[pymupdf.Point] = []

    if len(disp_pts) == 1:
        x, y = disp_pts[0]
        quad_d = [
            (x - ux, y - uy),
            (x + ux, y + uy),
            (x + ux + 0.8, y + uy + 0.8),
            (x - ux + 0.8, y - uy + 0.8),
        ]
        q_pdf = [pymupdf.Point(qx, qy) * to_pdf for qx, qy in quad_d]
        all_pdf_pts.extend(q_pdf)
        cmds.append(
            f"{q_pdf[0].x:.2f} {q_pdf[0].y:.2f} m "
            + " ".join(f"{pt.x:.2f} {pt.y:.2f} l" for pt in q_pdf[1:])
            + " h B"
        )
    else:
        for i in range(len(disp_pts) - 1):
            x0, y0 = disp_pts[i]
            x1, y1 = disp_pts[i + 1]
            cross = (x1 - x0) * (2.0 * uy) - (y1 - y0) * (2.0 * ux)
            if abs(cross) < 1e-3:
                nx, ny = -uy * 0.35, ux * 0.35
                quad_d = [
                    (x0 - ux - nx, y0 - uy - ny),
                    (x0 + ux - nx, y0 + uy - ny),
                    (x1 + ux + nx, y1 + uy + ny),
                    (x1 - ux + nx, y1 - uy + ny),
                ]
            else:
                quad_d = [
                    (x0 - ux, y0 - uy),
                    (x0 + ux, y0 + uy),
                    (x1 + ux, y1 + uy),
                    (x1 - ux, y1 - uy),
                ]
            q_pdf = [pymupdf.Point(qx, qy) * to_pdf for qx, qy in quad_d]
            all_pdf_pts.extend(q_pdf)
            cmds.append(
                f"{q_pdf[0].x:.2f} {q_pdf[0].y:.2f} m "
                + " ".join(f"{pt.x:.2f} {pt.y:.2f} l" for pt in q_pdf[1:])
                + " h B"
            )

    return "\n".join(cmds).encode("ascii"), all_pdf_pts


def create_ink_annot(
    doc: pymupdf.Document,
    page_entry: dict,
    canvas_pts: list[tuple[float, float]],
    color_hex: str,
    thickness_pt: float,
    nib_type: str,
    disp_pts_override: list[tuple[float, float]] | None = None,
) -> int:
    """
    Tuval veya sayfa-pt noktalarını seçilen kalınlık, uç tipi ve renkte
    kalıcı PDF Ink anotasyonu olarak sayfaya ekler ve xref numarasını döndürür.
    """
    page_idx = page_entry["page_idx"]
    inv_mat = page_entry["inv_pix_mat"]
    ox, oy = page_entry["x"], page_entry["y"]

    with mutate_page(doc, page_idx) as page:
        derot = page.derotation_matrix
        max_w = max(1.0, page.rect.width)
        max_h = max(1.0, page.rect.height)

        raw_disp_pts: list[tuple[float, float]] = []
        if disp_pts_override:
            for dx_in, dy_in in disp_pts_override:
                raw_disp_pts.append((max(1.0, min(dx_in, max_w - 1.0)), max(1.0, min(dy_in, max_h - 1.0))))
        else:
            for cx, cy in canvas_pts:
                disp_pt = pymupdf.Point(cx - ox, cy - oy) * inv_mat
                raw_disp_pts.append((max(1.0, min(disp_pt.x, max_w - 1.0)), max(1.0, min(disp_pt.y, max_h - 1.0))))

        # Zoom seviyesinden bağımsız olarak PDF puan (pt) uzayında sadeleştir (1.1 pt tolerans)
        disp_pts = simplify_stroke_points(raw_disp_pts, min_dist_sq=1.21)
        unrot_pts: list[tuple[float, float]] = []
        for dx, dy in disp_pts:
            upt = pymupdf.Point(dx, dy) * derot
            unrot_pts.append((float(upt.x), float(upt.y)))

        if len(unrot_pts) == 1:
            ux0, uy0 = unrot_pts[0]
            unrot_pts.append((ux0 + 0.35, uy0 + 0.35))

        rgb = hex_to_rgb01(color_hex)
        annot = page.add_ink_annot([unrot_pts])
        annot.set_colors(stroke=rgb)

        w_pt = max(1.0, float(thickness_pt))
        opacity = 1.0
        if nib_type == "highlighter":
            eff_w = max(w_pt * 2.8, 10.0)
            opacity = 0.38
            annot.set_border(width=eff_w)
            annot.set_opacity(opacity)
        elif nib_type == "dashed":
            eff_w = w_pt
            d1 = max(4, int(round(w_pt * 3.0)))
            d2 = max(3, int(round(w_pt * 2.0)))
            annot.set_border(width=eff_w, dashes=[d1, d2])
            annot.set_opacity(1.0)
        elif nib_type == "dotted":
            eff_w = w_pt
            gap = max(4, int(round(w_pt * 2.4)))
            annot.set_border(width=eff_w, dashes=[1, gap])
            annot.set_opacity(1.0)
        elif nib_type == "calligraphy":
            eff_w = max(w_pt * 1.4, 4.0)
            annot.set_border(width=eff_w)
            annot.set_opacity(1.0)
        else:
            eff_w = w_pt
            annot.set_border(width=eff_w)
            annot.set_opacity(1.0)

        annot.update()
        new_xref = annot.xref

        try:
            annot.set_info(
                subject="PDFPRO_INK:" + json.dumps({"nib": nib_type, "width": w_pt, "color": color_hex}, ensure_ascii=False)
            )
        except Exception:
            pass

        if nib_type == "highlighter":
            try:
                ap_key = doc.xref_get_key(new_xref, "AP/N")
                if ap_key[0] == "xref":
                    ap_xref = int(ap_key[1].split()[0])
                    stream = doc.xref_stream(ap_xref)
                    if b"\n1 J\n" in stream:
                        doc.update_stream(ap_xref, stream.replace(b"\n1 J\n", b"\n2 J\n"))
            except Exception:
                pass
        elif nib_type == "calligraphy":
            try:
                ap_key = doc.xref_get_key(new_xref, "AP/N")
                if ap_key[0] == "xref":
                    ap_xref = int(ap_key[1].split()[0])
                    half_w = max(w_pt * 0.85, 2.5)
                    stream, pdf_pts = _build_calligraphy_stream(page, disp_pts, half_w, rgb)
                    if pdf_pts:
                        xs = [pt.x for pt in pdf_pts]
                        ys = [pt.y for pt in pdf_pts]
                        pad = 2.0
                        bbox = f"[ {min(xs) - pad:.2f} {min(ys) - pad:.2f} {max(xs) + pad:.2f} {max(ys) + pad:.2f} ]"
                        doc.xref_set_key(ap_xref, "BBox", bbox)
                        doc.xref_set_key(new_xref, "Rect", bbox)
                    doc.update_stream(ap_xref, stream)
            except Exception:
                pass

        del annot
    return new_xref


def _apply_compact_arrow_appearance(
    doc: pymupdf.Document,
    annot_xref: int,
    shape_kind: str,
    rgb: tuple[float, float, float],
    w_pt: float,
    dashed: bool,
):
    """PyMuPDF'nin aşırı büyük varsayılan ok başlarını zarif, orantılı vektör /AP/N akışıyla değiştirir."""
    if shape_kind not in ("arrow_open", "arrow_closed", "arrow_double"):
        return
    try:
        l_key = doc.xref_get_key(annot_xref, "L")
        ap_key = doc.xref_get_key(annot_xref, "AP/N")
        if l_key[0] != "array" or ap_key[0] != "xref":
            return
        nums = [float(x) for x in l_key[1].strip("[] ").split()]
        if len(nums) != 4:
            return
        x1, y1, x2, y2 = nums
        dx = x2 - x1
        dy = y2 - y1
        seg_len = math.hypot(dx, dy)
        if seg_len < 1e-3:
            return
        ux, uy = dx / seg_len, dy / seg_len
        nx, ny = -uy, ux

        # Kompakt ve çizgi kalınlığıyla dengeli ok başı boyutları (MuPDF varsayılanının ~1/3'ü)
        head_len = min(seg_len * 0.42, max(5.5, w_pt * 2.2 + 3.0))
        half_w = head_len * 0.42

        sx1, sy1, sx2, sy2 = x1, y1, x2, y2
        if shape_kind == "arrow_closed":
            pull = head_len * 0.82
            sx2, sy2 = x2 - pull * ux, y2 - pull * uy
        else:
            # Açık okta yuvarlak çizgi ucunun V ucundan taşmaması için gövdeyi hafif geri çek
            pull = min(seg_len * 0.15, w_pt * 0.25)
            sx2, sy2 = x2 - pull * ux, y2 - pull * uy
            if shape_kind == "arrow_double":
                sx1, sy1 = x1 + pull * ux, y1 + pull * uy

        r, g, b = rgb
        cmds = [
            f"{w_pt:.2f} w",
            "1 J",
            "1 j",
            f"{r:.3f} {g:.3f} {b:.3f} RG",
            f"{r:.3f} {g:.3f} {b:.3f} rg",
        ]
        if dashed:
            d1 = max(4, int(round(w_pt * 2.6)))
            d2 = max(3, int(round(w_pt * 1.8)))
            cmds.append(f"[{d1} {d2}] 0 d")
        cmds.append(f"{sx1:.2f} {sy1:.2f} m\n{sx2:.2f} {sy2:.2f} l\nS")
        if dashed:
            cmds.append("[] 0 d")

        all_xs = [x1, x2]
        all_ys = [y1, y2]

        def _wing_pts(tx: float, ty: float, dir_x: float, dir_y: float):
            bx, by = tx - head_len * dir_x, ty - head_len * dir_y
            pwx, pwy = -dir_y * half_w, dir_x * half_w
            return (bx + pwx, by + pwy), (bx - pwx, by - pwy)

        if shape_kind in ("arrow_open", "arrow_double"):
            p1, p2 = _wing_pts(x2, y2, ux, uy)
            all_xs.extend([p1[0], p2[0]])
            all_ys.extend([p1[1], p2[1]])
            cmds.append(f"{p1[0]:.2f} {p1[1]:.2f} m\n{x2:.2f} {y2:.2f} l\n{p2[0]:.2f} {p2[1]:.2f} l\nS")
        if shape_kind == "arrow_double":
            p1, p2 = _wing_pts(x1, y1, -ux, -uy)
            all_xs.extend([p1[0], p2[0]])
            all_ys.extend([p1[1], p2[1]])
            cmds.append(f"{p1[0]:.2f} {p1[1]:.2f} m\n{x1:.2f} {y1:.2f} l\n{p2[0]:.2f} {p2[1]:.2f} l\nS")
        elif shape_kind == "arrow_closed":
            p1, p2 = _wing_pts(x2, y2, ux, uy)
            all_xs.extend([p1[0], p2[0]])
            all_ys.extend([p1[1], p2[1]])
            # İnce kenar çizgisi + dolgu: kalın gövdede bile üçgen uç sivri ve orantılı kalır
            edge_w = min(w_pt * 0.35, 1.0)
            cmds.append(
                f"{edge_w:.2f} w\n"
                f"{x2:.2f} {y2:.2f} m\n{p1[0]:.2f} {p1[1]:.2f} l\n{p2[0]:.2f} {p2[1]:.2f} l\nh\nB"
            )

        ap_xref = int(ap_key[1].split()[0])
        pad = max(2.0, w_pt * 0.9 + 1.0)
        bbox = f"[ {min(all_xs) - pad:.2f} {min(all_ys) - pad:.2f} {max(all_xs) + pad:.2f} {max(all_ys) + pad:.2f} ]"
        doc.xref_set_key(ap_xref, "BBox", bbox)
        doc.xref_set_key(annot_xref, "Rect", bbox)
        doc.update_stream(ap_xref, ("\n".join(cmds) + "\n").encode("ascii"))
    except Exception:
        pass


def create_shape_annot(
    doc: pymupdf.Document,
    page_entry: dict,
    shape_kind: str,
    p1_canvas: tuple[float, float],
    p2_canvas: tuple[float, float],
    color_hex: str,
    thickness_pt: float = 3.0,
    dashed: bool = False,
    filled: bool = False,
    p1_disp_override: tuple[float, float] | None = None,
    p2_disp_override: tuple[float, float] | None = None,
) -> int:
    """Dikdörtgen, Elips, Çizgi veya Ok çeşitlerini kalıcı PDF vektör anotasyonu olarak ekler."""
    page_idx = page_entry["page_idx"]
    inv_mat = page_entry["inv_pix_mat"]
    ox, oy = page_entry["x"], page_entry["y"]

    with mutate_page(doc, page_idx) as page:
        max_w = max(20.0, float(page.rect.width))
        max_h = max(20.0, float(page.rect.height))
        derot = page.derotation_matrix

        if p1_disp_override is not None and p2_disp_override is not None:
            dx1, dy1 = p1_disp_override
            dx2, dy2 = p2_disp_override
        else:
            d1 = pymupdf.Point(p1_canvas[0] - ox, p1_canvas[1] - oy) * inv_mat
            d2 = pymupdf.Point(p2_canvas[0] - ox, p2_canvas[1] - oy) * inv_mat
            dx1, dy1 = float(d1.x), float(d1.y)
            dx2, dy2 = float(d2.x), float(d2.y)

        dx1 = max(2.0, min(dx1, max_w - 2.0))
        dy1 = max(2.0, min(dy1, max_h - 2.0))
        dx2 = max(2.0, min(dx2, max_w - 2.0))
        dy2 = max(2.0, min(dy2, max_h - 2.0))

        rgb = hex_to_rgb01(color_hex)
        w_pt = max(1.0, float(thickness_pt))

        if shape_kind in ("rect", "ellipse"):
            if abs(dx2 - dx1) < 8.0 and abs(dy2 - dy1) < 8.0:
                dx2 = min(max_w - 3.0, dx1 + 56.0)
                dy2 = min(max_h - 3.0, dy1 + 36.0)
            rx0, rx1 = min(dx1, dx2), max(dx1, dx2)
            ry0, ry1 = min(dy1, dy2), max(dy1, dy2)
            if (rx1 - rx0) < 3.0:
                rx1 = min(max_w - 2.0, rx0 + 3.0)
            if (ry1 - ry0) < 3.0:
                ry1 = min(max_h - 2.0, ry0 + 3.0)
            unrot_rect = pymupdf.Rect(rx0, ry0, rx1, ry1) * derot
            annot = page.add_rect_annot(unrot_rect) if shape_kind == "rect" else page.add_circle_annot(unrot_rect)
            if filled:
                annot.set_colors(stroke=rgb, fill=rgb)
                annot.set_opacity(0.36)
            else:
                annot.set_colors(stroke=rgb)
                annot.set_opacity(1.0)
        else:
            if math.hypot(dx2 - dx1, dy2 - dy1) < 8.0:
                dx2 = min(max_w - 4.0, dx1 + 54.0)
                if abs(dx2 - dx1) < 8.0:
                    dx2 = max(4.0, dx1 - 54.0)
            u1 = pymupdf.Point(dx1, dy1) * derot
            u2 = pymupdf.Point(dx2, dy2) * derot
            annot = page.add_line_annot(u1, u2)
            le_map = {
                "line": (pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_NONE),
                "arrow_open": (pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW),
                "arrow_closed": (pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_CLOSED_ARROW),
                "arrow_double": (pymupdf.PDF_ANNOT_LE_OPEN_ARROW, pymupdf.PDF_ANNOT_LE_OPEN_ARROW),
            }
            le_start, le_end = le_map.get(shape_kind, le_map["arrow_open"])
            annot.set_line_ends(le_start, le_end)
            if shape_kind == "arrow_closed":
                annot.set_colors(stroke=rgb, fill=rgb)
            else:
                annot.set_colors(stroke=rgb)
            annot.set_opacity(1.0)

        if dashed:
            d1 = max(4, int(round(w_pt * 2.6)))
            d2 = max(3, int(round(w_pt * 1.8)))
            annot.set_border(width=w_pt, dashes=[d1, d2])
        else:
            annot.set_border(width=w_pt)

        annot.update()
        new_xref = annot.xref
        if shape_kind in ("arrow_open", "arrow_closed", "arrow_double"):
            _apply_compact_arrow_appearance(doc, new_xref, shape_kind, rgb, w_pt, dashed)
        try:
            annot.set_info(
                subject="PDFPRO_SHAPE:" + json.dumps(
                    {"kind": shape_kind, "width": w_pt, "color": color_hex, "dashed": bool(dashed), "filled": bool(filled)},
                    ensure_ascii=False,
                )
            )
        except Exception:
            pass
        del annot
    return new_xref


def upsert_freetext_annot(
    doc: pymupdf.Document,
    page_entry: dict,
    cx: float,
    cy: float,
    raw_text: str,
    meta_dict: dict,
    css_font: str,
    box_w_pts: float,
    box_h_pts: float,
    freetext_meta: dict[int, dict],
    existing_ft: dict | None = None,
) -> int:
    """Yeni FreeText anotasyonu oluşturur; güncellemede veri kaybı olmaması için önce yenisini ekler, sonra eskisini siler."""
    page_idx = page_entry["page_idx"]
    inv_mat = page_entry["inv_pix_mat"]

    if existing_ft is not None:
        ax0, ay0, _, _ = existing_ft["rect"]
        px_pt = pymupdf.Point(ax0 - page_entry["x"], ay0 - page_entry["y"])
    else:
        px_pt = pymupdf.Point(cx - page_entry["x"], cy - page_entry["y"])

    with mutate_page(doc, page_idx) as page:
        disp_pt = px_pt * inv_mat
        box_w = min(box_w_pts, max(80.0, page.rect.width - 16.0))
        box_h = min(box_h_pts, max(40.0, page.rect.height - 16.0))
        disp_x = max(6.0, min(disp_pt.x, page.rect.width - box_w - 6.0))
        disp_y = max(6.0, min(disp_pt.y, page.rect.height - box_h - 6.0))

        disp_rect = pymupdf.Rect(disp_x, disp_y, disp_x + box_w, disp_y + box_h)
        unrot_rect = disp_rect * page.derotation_matrix

        pt_size = int(meta_dict["size"])
        fill_rgb = (1, 1, 1) if meta_dict["bg"] == "Beyaz" else None
        html_body = build_freetext_html(
            raw_text, css_font, pt_size, meta_dict["color"], meta_dict["bold"], meta_dict["italic"]
        )

        new_annot = page.add_freetext_annot(
            unrot_rect,
            html_body,
            fontsize=pt_size,
            fill_color=fill_rgb,
            border_width=0,
            rotate=page.rotation,
            richtext=True,
        )
        new_xref = new_annot.xref
        freetext_meta[new_xref] = meta_dict
        try:
            new_annot.set_info(subject="PDFPRO_FT:" + json.dumps(meta_dict, ensure_ascii=False))
        except Exception:
            pass
        del new_annot

        # Yeni anotasyon başarıyla eklendikten sonra eskiyi sil
        if existing_ft is not None and existing_ft.get("xref") != new_xref:
            old_xref = existing_ft["xref"]
            try:
                old_a = page.load_annot(old_xref)
                page.delete_annot(old_a)
                del old_a
            except Exception:
                _logger.warning("Eski FreeText silinemedi (xref=%s)", old_xref)
            freetext_meta.pop(old_xref, None)

    return new_xref


def delete_annot_by_xref(doc: pymupdf.Document, page_idx: int, xref: int):
    """Sayfadaki belirtilen xref numaralı anotasyonu (varsa bağlı ölçüm etiketini de) siler ve sayfayı yeniler."""
    with mutate_page(doc, page_idx) as page:
        annot = page.load_annot(xref)
        companion_xref = None
        try:
            subj = annot.info.get("subject", "") or ""
            if subj.startswith("PDFPRO_MEASURE:"):
                meta = json.loads(subj[len("PDFPRO_MEASURE:"):])
                companion_xref = meta.get("label_xref")
        except Exception:
            companion_xref = None
        page.delete_annot(annot)
        del annot
        if isinstance(companion_xref, int) and companion_xref > 0:
            try:
                comp = page.load_annot(companion_xref)
                page.delete_annot(comp)
                del comp
            except Exception:
                pass


def create_text_markup_annot(
    doc: pymupdf.Document,
    page_idx: int,
    raw_line_rects: list[tuple[float, float, float, float]],
    kind: str,
    color_rgb: tuple[float, float, float] | None = None,
) -> int:
    """
    Seçili metin satır dikdörtgenlerini (ham MuPDF uzayında) kalıcı PDF
    Vurgulama (Highlight), Altı Çizili (Underline) veya Üstü Çizili (StrikeOut)
    anotasyonu olarak ekler ve xref döndürür.
    """
    if not raw_line_rects:
        raise ValueError("İşaretlenecek metin alanı boş.")
    page = doc[page_idx]
    rects = [pymupdf.Rect(r) for r in raw_line_rects]

    if kind == "underline":
        annot = page.add_underline_annot(rects)
        default_col = (0.15, 0.45, 0.95)
    elif kind == "strikeout":
        annot = page.add_strikeout_annot(rects)
        default_col = (0.88, 0.20, 0.20)
    else:
        annot = page.add_highlight_annot(rects)
        default_col = (1.0, 0.92, 0.25)

    annot.set_colors(stroke=color_rgb or default_col)
    annot.update()
    new_xref = annot.xref
    del annot
    try:
        doc.reload_page(page)
    except AssertionError:
        pass
    del page
    return new_xref


def move_annot_to_canvas_pos(
    doc: pymupdf.Document,
    page_entry: dict,
    xref: int,
    target_cx0: float,
    target_cy0: float,
    width_px: float,
    height_px: float,
):
    """Var olan bir anotasyonu (Yapışkan Not, Metin Kutusu veya Damga/İmza) yeni tuval konumuna taşır."""
    resize_annot_to_canvas_rect(
        doc,
        page_entry,
        xref,
        target_cx0,
        target_cy0,
        target_cx0 + width_px,
        target_cy0 + height_px,
        keep_size=True,
    )


def resize_annot_to_canvas_rect(
    doc: pymupdf.Document,
    page_entry: dict,
    xref: int,
    target_cx0: float,
    target_cy0: float,
    target_cx1: float,
    target_cy1: float,
    min_w_pt: float = 16.0,
    min_h_pt: float = 12.0,
    keep_size: bool = False,
):
    """Var olan bir anotasyonu (Metin Kutusu, Damga/İmza veya Yapışkan Not) yeni tuval dikdörtgenine taşır/boyutlandırır."""
    page_idx = page_entry["page_idx"]
    inv_mat = page_entry["inv_pix_mat"]
    ox, oy = page_entry["x"], page_entry["y"]

    cx0, cy0 = min(target_cx0, target_cx1), min(target_cy0, target_cy1)
    cx1, cy1 = max(target_cx0, target_cx1), max(target_cy0, target_cy1)
    p_tl = pymupdf.Point(cx0 - ox, cy0 - oy) * inv_mat
    p_br = pymupdf.Point(cx1 - ox, cy1 - oy) * inv_mat

    with mutate_page(doc, page_idx) as page:
        annot = page.load_annot(xref)
        annot_type = annot.type[0]
        annot_rgb = annot.colors.get("stroke")

        w_pt = max(min_w_pt, abs(p_br.x - p_tl.x))
        h_pt = max(min_h_pt, abs(p_br.y - p_tl.y))
        pw = max(20.0, float(page.rect.width))
        ph = max(20.0, float(page.rect.height))
        if keep_size:
            dx0 = max(2.0, min(min(p_tl.x, p_br.x), max(2.0, pw - w_pt - 2.0)))
            dy0 = max(2.0, min(min(p_tl.y, p_br.y), max(2.0, ph - h_pt - 2.0)))
            dx1 = min(pw - 2.0, dx0 + w_pt)
            dy1 = min(ph - 2.0, dy0 + h_pt)
        else:
            dx0 = max(2.0, min(min(p_tl.x, p_br.x), pw - min_w_pt - 2.0))
            dy0 = max(2.0, min(min(p_tl.y, p_br.y), ph - min_h_pt - 2.0))
            dx1 = min(pw - 2.0, max(dx0 + min_w_pt, max(p_tl.x, p_br.x)))
            dy1 = min(ph - 2.0, max(dy0 + min_h_pt, max(p_tl.y, p_br.y)))

        disp_rect = pymupdf.Rect(dx0, dy0, dx1, dy1)
        unrot_rect = disp_rect * page.derotation_matrix
        if annot_type == pymupdf.PDF_ANNOT_TEXT and int(page.rotation or 0) % 360 != 0:
            # NoRotate metin notunda döndürülmüş sayfa üzerinde 21x21 boyutunu koru
            sq_disp = pymupdf.Rect(dx0, dy0, dx0 + min(w_pt, 21.0), dy0 + min(h_pt, 21.0))
            unrot_rect = sq_disp * page.derotation_matrix
        annot.set_rect(unrot_rect)
        # PDF_ANNOT_STAMP kendi özel şeffaf resim/damga AP/N akışını koruduğu için update() çağrılmaz
        if annot_type != pymupdf.PDF_ANNOT_STAMP:
            annot.update()
        if annot_type == pymupdf.PDF_ANNOT_TEXT:
            apply_modern_sticky_appearance(doc, annot, annot_rgb)
        del annot


def extract_page_stamps(
    page: pymupdf.Page,
    full_mat: pymupdf.Matrix,
    page_x: int,
    page_y: int,
) -> list[dict]:
    """Sayfadaki damga, imza ve görsel anotasyonlarını (PDF_ANNOT_STAMP) tuval koordinatlarına eşler."""
    stamps: list[dict] = []
    try:
        annots_list = list(page.annots() or ())
    except Exception:
        return stamps

    for annot in annots_list:
        try:
            if annot.type[0] != pymupdf.PDF_ANNOT_STAMP:
                continue
            r_px = annot.rect * full_mat
            ax0 = page_x + min(r_px.x0, r_px.x1)
            ay0 = page_y + min(r_px.y0, r_px.y1)
            ax1 = page_x + max(r_px.x0, r_px.x1)
            ay1 = page_y + max(r_px.y0, r_px.y1)
            subj = annot.info.get("subject", "") or ""
            kind = "stamp"
            label = annot.info.get("content", "") or "Damga"
            if subj.startswith("PDFPRO_STAMP:"):
                try:
                    meta = json.loads(subj[len("PDFPRO_STAMP:"):])
                    kind = str(meta.get("kind") or "stamp")
                    label = str(meta.get("label") or label)
                except Exception:
                    pass
            stamps.append({
                "xref": annot.xref,
                "subtype": "stamp",
                "stamp_kind": kind,
                "label": label,
                "rect": (ax0, ay0, ax1, ay1),
                "hit_radius": 4.0,
            })
        except Exception:
            continue
    return stamps


def offset_page_stamps(base_stamps: list[dict], dx: float, dy: float) -> list[dict]:
    """(0, 0) orijinli önbellekli damga/imza listesini (dx, dy) kaydırır."""
    if not base_stamps:
        return []
    return [
        {
            **st,
            "rect": (st["rect"][0] + dx, st["rect"][1] + dy, st["rect"][2] + dx, st["rect"][3] + dy),
        }
        for st in base_stamps
    ]


def render_text_stamp_rgba(
    text: str,
    color_hex: str = "#15803D",
    include_date: bool = False,
) -> Image.Image:
    """Türkçe karakter destekli, çift çerçeveli ve şeffaf arka planlı yüksek çözünürlüklü resmî damga PNG'si üretir."""
    label = (text or "ONAYLANDI").strip().upper()
    rgb = hex_to_rgb01(color_hex)
    c255 = (int(round(rgb[0] * 255)), int(round(rgb[1] * 255)), int(round(rgb[2] * 255)))

    font_path = _pick_unicode_fontfile(bold=True, italic=False)
    font_main = ImageFont.truetype(font_path, 76) if font_path else ImageFont.load_default()
    font_sub = ImageFont.truetype(font_path, 34) if font_path else ImageFont.load_default()

    probe = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    pd = ImageDraw.Draw(probe)
    tb = pd.textbbox((0, 0), label, font=font_main)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]

    date_str = datetime.now().strftime("%d.%m.%Y") if include_date else ""
    db = pd.textbbox((0, 0), date_str, font=font_sub) if date_str else (0, 0, 0, 0)
    dw, dh = db[2] - db[0], db[3] - db[1]

    pad_x = 58
    pad_y = 34
    inner_w = max(tw, dw, 220)
    total_w = int(inner_w + pad_x * 2)
    gap_y = 14 if date_str else 0
    total_h = int(th + dh + gap_y + pad_y * 2)

    img = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)

    # Hafif yarı saydam iç dolgu + net çift damga çerçevesi
    dr.rounded_rectangle(
        [8, 8, total_w - 9, total_h - 9],
        radius=24,
        fill=(c255[0], c255[1], c255[2], 18),
        outline=(c255[0], c255[1], c255[2], 238),
        width=9,
    )
    dr.rounded_rectangle(
        [21, 21, total_w - 22, total_h - 22],
        radius=16,
        outline=(c255[0], c255[1], c255[2], 195),
        width=3,
    )

    tx = (total_w - tw) / 2.0 - tb[0]
    ty = pad_y - tb[1]
    dr.text((tx, ty), label, font=font_main, fill=(c255[0], c255[1], c255[2], 242))

    if date_str:
        dx = (total_w - dw) / 2.0 - db[0]
        dy = pad_y + th + gap_y - db[1]
        dr.text((dx, dy), date_str, font=font_sub, fill=(c255[0], c255[1], c255[2], 225))

    return img


def create_image_stamp_annot(
    doc: pymupdf.Document,
    page_idx: int,
    disp_rect: pymupdf.Rect | tuple[float, float, float, float],
    rgba_im: Image.Image,
    *,
    kind: str = "signature",
    label: str = "İmza",
) -> int:
    """
    Şeffaf arka planlı RGBA imzayı, logoyu veya damgayı PDF_ANNOT_STAMP (/AP/N Form XObject + SMask)
    olarak sayfaya yerleştirir; 4 sayfa rotasyonunda dik, taşınabilir ve yeniden boyutlandırılabilir kalır.
    """
    rgba = rgba_im.convert("RGBA")
    w_px, h_px = max(1, rgba.width), max(1, rgba.height)
    rgb_raw = rgba.convert("RGB").tobytes()
    alp_raw = rgba.getchannel("A").tobytes()

    with mutate_page(doc, page_idx) as page:
        pr = page.rect
        req = pymupdf.Rect(disp_rect)
        rw = max(18.0, min(req.width, float(pr.width) - 8.0))
        rh = max(12.0, min(req.height, float(pr.height) - 8.0))
        rx0 = max(4.0, min(req.x0, max(4.0, float(pr.width) - rw - 4.0)))
        ry0 = max(4.0, min(req.y0, max(4.0, float(pr.height) - rh - 4.0)))
        clamped_disp = pymupdf.Rect(rx0, ry0, rx0 + rw, ry0 + rh)
        unrot_rect = clamped_disp * page.derotation_matrix

        annot = page.add_stamp_annot(unrot_rect, stamp=0)
        annot.set_info(
            subject="PDFPRO_STAMP:" + json.dumps({"kind": kind, "label": label}, ensure_ascii=False),
            content=label,
        )
        annot.update()
        annot.set_rect(unrot_rect)
        ax = annot.xref

        smask_x = doc.get_new_xref()
        doc.update_object(
            smask_x,
            f"<< /Type /XObject /Subtype /Image /Width {w_px} /Height {h_px} /ColorSpace /DeviceGray /BitsPerComponent 8 >>",
        )
        doc.update_stream(smask_x, alp_raw, compress=True)

        img_x = doc.get_new_xref()
        doc.update_object(
            img_x,
            f"<< /Type /XObject /Subtype /Image /Width {w_px} /Height {h_px} /ColorSpace /DeviceRGB /BitsPerComponent 8 /SMask {smask_x} 0 R >>",
        )
        doc.update_stream(img_x, rgb_raw, compress=True)

        rot = int(page.rotation) % 360
        bw = max(1.0, float(unrot_rect.width))
        bh = max(1.0, float(unrot_rect.height))
        cm_mat = {
            0: f"{bw:.4f} 0 0 {bh:.4f} 0 0 cm",
            90: f"0 {bh:.4f} {-bw:.4f} 0 {bw:.4f} 0 cm",
            180: f"{-bw:.4f} 0 0 {-bh:.4f} {bw:.4f} {bh:.4f} cm",
            270: f"0 {-bh:.4f} {bw:.4f} 0 0 {bh:.4f} cm",
        }.get(rot, f"{bw:.4f} 0 0 {bh:.4f} 0 0 cm")

        ap_x = doc.get_new_xref()
        doc.update_object(
            ap_x,
            f"<< /Type /XObject /Subtype /Form /BBox [ 0 0 {bw:.4f} {bh:.4f} ] /Resources << /XObject << /Im0 {img_x} 0 R >> >> >>",
        )
        doc.update_stream(ap_x, f"q\n{cm_mat}\n/Im0 Do\nQ\n".encode("ascii"), compress=True)
        doc.xref_set_key(ax, "AP/N", f"{ap_x} 0 R")
        del annot
    return ax


def redact_pdf_regions(
    doc: pymupdf.Document,
    page_idx: int,
    raw_rects: list[tuple[float, float, float, float] | pymupdf.Rect],
    fill_rgb: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> int:
    """
    Belirtilen ham PDF (döndürülmemiş) dikdörtgenleri altındaki metni, vektörü ve görsel piksellerini
    PyMuPDF gerçek sansür motoruyla kalıcı olarak siler. Uygulanan sansür kutusu sayısını döndürür.
    """
    if not raw_rects:
        return 0
    added = 0
    with mutate_page(doc, page_idx) as page:
        rot_mat = page.rotation_matrix
        for r in raw_rects:
            disp_r = pymupdf.Rect(r) * rot_mat
            if disp_r.width < 1.0 or disp_r.height < 1.0:
                continue
            page.add_redact_annot(disp_r, fill=fill_rgb)
            added += 1
        if added > 0:
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
    return added


def flatten_document_annotations(doc: pymupdf.Document) -> tuple[int, int]:
    """
    Belgedeki tüm etkileşimli form alanlarını (Widgets) ve imzaları/notları/anotasyonları
    kalıcı sayfa içeriğine gömer (Flatten / Bake). Döndürür: (sabitlenen_anot, sabitlenen_form).
    """
    annot_cnt = 0
    widget_cnt = 0
    for pg in doc:
        annot_cnt += sum(1 for _ in (pg.annots() or ()))
        widget_cnt += sum(1 for _ in (pg.widgets() or ()))
    doc.bake(annots=True, widgets=True)
    return annot_cnt, widget_cnt


def scrub_document_metadata(doc: pymupdf.Document) -> int:
    """PDF içindeki yazar, uygulama, oluşturma tarihi ve XMP gizli metadata izlerini temizler."""
    meta = dict(doc.metadata or {})
    cleared = sum(1 for v in meta.values() if str(v or "").strip())
    had_xml = False
    try:
        had_xml = bool(doc.get_xml_metadata())
    except Exception:
        had_xml = False
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
    return cleared + (1 if had_xml else 0)


_INLINE_FONT_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("times", "nimbusrom", "tinos"), "Times New Roman"),
    (("calibri",), "Calibri"),
    (("cambria",), "Cambria"),
    (("segoe",), "Segoe UI"),
    (("georgia",), "Georgia"),
    (("verdana",), "Verdana"),
    (("tahoma",), "Tahoma"),
    (("consola",), "Consolas"),
    (("courier", "nimbusmono", "freemono"), "Courier New"),
    (("arial", "helvetica", "helv", "nimbussan", "liberation", "arimo", "dejavusans"), "Arial"),
)


def resolve_inline_font_family(raw_font: str | None, flags: int = 0) -> str:
    """PDF span yazı tipi adını ve bayraklarını standart Windows yazı tipi ailesine eşler."""
    raw = (raw_font or "").split("+")[-1].strip().lower()
    compact = raw.replace("-", "").replace("_", "").replace(" ", "")
    for keywords, family in _INLINE_FONT_HINTS:
        if any(kw in raw or kw in compact for kw in keywords):
            return family
    if flags & 8:
        return "Courier New"
    if flags & 4:
        return "Times New Roman"
    return "Arial"


def _pick_family_fontfile(font_family: str | None, bold: bool = False, italic: bool = False) -> tuple[str | None, str]:
    """Seçilen/algılanan font ailesi ve kalın-italik durumuna uygun Windows TTF dosya yolunu ve CSS yedeğini döndürür."""
    spec = INLINE_EDIT_FONT_SPECS.get(font_family or "")
    if spec is not None:
        reg, b_f, i_f, bi_f, css_fb, _tk_fam = spec
        if bold and italic:
            order = (bi_f, b_f, i_f, reg)
        elif bold:
            order = (b_f, reg)
        elif italic:
            order = (i_f, reg)
        else:
            order = (reg,)
        win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for fname in order:
            cand = os.path.join(win_fonts, fname)
            if os.path.isfile(cand):
                return cand, css_fb
        return _pick_unicode_fontfile(bold, italic), css_fb
    return _pick_unicode_fontfile(bold, italic), "sans-serif"


def inspect_inline_text_style(page: pymupdf.Page, raw_line_rects: list[tuple[float, float, float, float]]) -> dict:
    """Seçili satır dikdörtgenlerinin dominant yazı boyutunu, font ailesini, rengini, kalınlık/italik durumunu ve taban çizgisini bulur."""
    rot_mat = page.rotation_matrix
    disp_rects = [pymupdf.Rect(r) * rot_mat for r in raw_line_rects]
    if not disp_rects:
        return {
            "fontsize": 11.0,
            "color_hex": "#1E1E1E",
            "bold": False,
            "italic": False,
            "font_family": "Arial",
            "raw_font": "",
            "disp_rects": [],
            "baseline_y": 0.0,
        }

    u_rect = pymupdf.Rect(disp_rects[0])
    for dr in disp_rects[1:]:
        u_rect |= dr

    best_span = None
    best_overlap = 0.0
    same_line_trailing: list[dict] = []

    raw_dict = page.get_text("rawdict")
    for blk in raw_dict.get("blocks", ()):
        if blk.get("type", 0) != 0:
            continue
        for ln in blk.get("lines", ()):
            for sp in ln.get("spans", ()):
                sb = pymupdf.Rect(sp["bbox"]) * rot_mat
                inter = sb & u_rect
                if not inter.is_empty:
                    area = inter.width * inter.height
                    if area > best_overlap:
                        best_overlap = area
                        best_span = sp
                if len(disp_rects) == 1:
                    vert_ov = min(sb.y1, u_rect.y1) - max(sb.y0, u_rect.y0)
                    if vert_ov > min(sb.height, u_rect.height) * 0.45:
                        sp_chars = sp.get("chars") or ()
                        if sp_chars:
                            disp_chars = []
                            for ch in sp_chars:
                                cb = ch.get("bbox")
                                if not cb:
                                    continue
                                cr = pymupdf.Rect(cb) * rot_mat
                                co = ch.get("origin")
                                co_disp = tuple(pymupdf.Point(co) * rot_mat) if co else (cr.x0, sb.y1 - 2.0)
                                disp_chars.append((ch, cr, co_disp))
                            trail_chars = [
                                item for item in disp_chars
                                if ((item[1].x0 + item[1].x1) * 0.5) >= (u_rect.x1 - 0.5)
                            ]
                            first_non_ws = next(
                                (idx for idx, item in enumerate(trail_chars) if not str(item[0].get("c", "")).isspace()),
                                None,
                            )
                            if first_non_ws is not None:
                                t_items = trail_chars[first_non_ws:]
                                t_text = "".join(str(item[0].get("c", "")) for item in t_items).rstrip()
                                if t_text:
                                    same_line_trailing.append({
                                        "text": t_text,
                                        "bbox": (
                                            min(item[1].x0 for item in t_items),
                                            min(item[1].y0 for item in t_items),
                                            max(item[1].x1 for item in t_items),
                                            max(item[1].y1 for item in t_items),
                                        ),
                                        "origin": t_items[0][2],
                                        "size": sp.get("size"),
                                        "color": sp.get("color"),
                                        "flags": sp.get("flags"),
                                        "font": sp.get("font"),
                                    })
                        elif sb.x0 >= u_rect.x1 - 1.5 and str(sp.get("text", "")).strip():
                            sp_copy = dict(sp)
                            sp_copy["bbox"] = (sb.x0, sb.y0, sb.x1, sb.y1)
                            if sp.get("origin"):
                                sp_copy["origin"] = tuple(pymupdf.Point(sp["origin"]) * rot_mat)
                            same_line_trailing.append(sp_copy)

    if best_span is not None:
        fs = float(best_span.get("size") or 11.0)
        c_int = int(best_span.get("color") or 0)
        c_hex = f"#{(c_int >> 16) & 255:02X}{(c_int >> 8) & 255:02X}{c_int & 255:02X}"
        flags = int(best_span.get("flags") or 0)
        raw_font = str(best_span.get("font") or "")
        fname_l = raw_font.lower()
        is_bold = bool(flags & 16) or ("bold" in fname_l) or ("black" in fname_l)
        is_italic = bool(flags & 2) or ("italic" in fname_l) or ("oblique" in fname_l)
        font_family = resolve_inline_font_family(raw_font, flags)
        orig_raw = best_span.get("origin")
        if orig_raw:
            baseline_y = float((pymupdf.Point(orig_raw) * rot_mat).y)
        else:
            baseline_y = u_rect.y1 - 2.0
    else:
        fs = max(8.0, round(disp_rects[0].height * 0.78, 1))
        c_hex = "#1E1E1E"
        raw_font = ""
        is_bold = False
        is_italic = False
        font_family = "Arial"
        baseline_y = disp_rects[0].y1 - max(1.5, disp_rects[0].height * 0.2)

    same_line_trailing.sort(key=lambda s: s["bbox"][0])
    return {
        "fontsize": round(fs, 1),
        "color_hex": c_hex,
        "bold": is_bold,
        "italic": is_italic,
        "font_family": font_family,
        "raw_font": raw_font,
        "baseline_y": baseline_y,
        "disp_rects": disp_rects,
        "u_rect": u_rect,
        "trailing_spans": same_line_trailing,
    }


def replace_pdf_text_inline(
    doc: pymupdf.Document,
    page_idx: int,
    raw_line_rects: list[tuple[float, float, float, float]],
    new_text: str,
    color_hex: str | None = None,
    fontsize: float | None = None,
    font_family: str | None = None,
) -> bool:
    """
    PDF içindeki seçili metin parçasını (ör. 'Ali okula gitti' -> 'Ali eve gitti')
    komşu satırları bozmadan doğrudan değiştirir; algılanan veya seçilen yazı tipini uygular.
    """
    if not raw_line_rects:
        return False
    clean_new = (new_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not clean_new:
        return False

    with mutate_page(doc, page_idx) as page:
        style = inspect_inline_text_style(page, raw_line_rects)
        disp_rects = style["disp_rects"]
        u_rect = style["u_rect"]
        fs = float(fontsize if fontsize is not None else style["fontsize"])
        rgb = hex_to_rgb01(color_hex or style["color_hex"])
        chosen_family = font_family or style.get("font_family") or "Arial"
        fontfile, css_fallback = _pick_family_fontfile(chosen_family, style["bold"], style["italic"])
        font_obj = pymupdf.Font(fontfile=fontfile) if fontfile else pymupdf.Font("helv")

        trailing = style.get("trailing_spans", ())
        single_line_mode = (len(disp_rects) == 1) and ("\n" not in clean_new)

        if single_line_mode:
            new_w = font_obj.text_length(clean_new, fontsize=fs)
            avail_gap = (trailing[0]["bbox"][0] - u_rect.x0 - 2.0) if trailing else (page.rect.width - 14.0 - u_rect.x0)

            # Seçilen metnin arkasında aynı satırda devam eden kelimeler varsa ve yeni metin daha uzunsa
            # çakışmayı önlemek için kalan satırı sağa kaydır
            shift_trailing = bool(trailing) and (new_w > avail_gap)
            if shift_trailing:
                line_end_x = max(sp["bbox"][2] for sp in trailing)
                redact_u = pymupdf.Rect(
                    u_rect.x0 - 0.5,
                    u_rect.y0 + u_rect.height * 0.13,
                    line_end_x + 0.6,
                    u_rect.y1 - u_rect.height * 0.13,
                )
                page.add_redact_annot(redact_u, fill=False)
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                )
            else:
                r = disp_rects[0]
                shrink = pymupdf.Rect(
                    r.x0 - 0.4,
                    r.y0 + r.height * 0.13,
                    r.x1 + 0.4,
                    r.y1 - r.height * 0.13,
                )
                page.add_redact_annot(shrink, fill=False)
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                )

            fname = f"IED_{page_idx}"
            if fontfile:
                page.insert_font(fontname=fname, fontfile=fontfile)
            else:
                fname = "helv"

            # Sağ kenara taşma olacaksa yalnızca sığacak kadar yazı boyutunu nazikçe ölçekle
            max_line_w = max(40.0, page.rect.width - u_rect.x0 - 16.0)
            eff_fs = fs
            if not trailing and new_w > max_line_w:
                eff_fs = max(7.0, fs * (max_line_w / new_w))

            page.insert_text(
                (u_rect.x0, style["baseline_y"]),
                clean_new,
                fontname=fname,
                fontsize=eff_fs,
                color=rgb,
            )

            if shift_trailing:
                space_w = font_obj.text_length(" ", fontsize=eff_fs)
                cursor_x = u_rect.x0 + font_obj.text_length(clean_new, fontsize=eff_fs) + max(2.5, space_w)
                for sp in trailing:
                    sp_txt = sp.get("text", "").lstrip()
                    if not sp_txt:
                        continue
                    sp_fs = float(sp.get("size") or fs)
                    sp_c = int(sp.get("color") or 0)
                    sp_rgb = (((sp_c >> 16) & 255) / 255.0, ((sp_c >> 8) & 255) / 255.0, (sp_c & 255) / 255.0)
                    sp_flags = int(sp.get("flags") or 0)
                    sp_raw_f = str(sp.get("font") or "")
                    sp_raw_l = sp_raw_f.lower()
                    sp_b = bool(sp_flags & 16) or ("bold" in sp_raw_l)
                    sp_i = bool(sp_flags & 2) or ("italic" in sp_raw_l) or ("oblique" in sp_raw_l)
                    sp_fam = resolve_inline_font_family(sp_raw_f, sp_flags)
                    sp_ff, _ = _pick_family_fontfile(sp_fam, sp_b, sp_i)
                    sp_tag = "".join(ch for ch in sp_fam if ch.isalnum())[:8]
                    sp_fname = f"IEDT_{sp_tag}_{int(sp_b)}{int(sp_i)}"
                    if sp_ff:
                        page.insert_font(fontname=sp_fname, fontfile=sp_ff)
                    else:
                        sp_fname = "helv"
                    sp_base_y = float((sp.get("origin") or (cursor_x, style["baseline_y"]))[1])
                    page.insert_text((cursor_x, sp_base_y), sp_txt, fontname=sp_fname, fontsize=sp_fs, color=sp_rgb)
                    sp_font = pymupdf.Font(fontfile=sp_ff) if sp_ff else pymupdf.Font("helv")
                    cursor_x += sp_font.text_length(sp_txt, fontsize=sp_fs) + space_w
            return True

        # Çok satırlı paragraf/bölüm düzenlemesi
        for dr in disp_rects:
            shrink = pymupdf.Rect(
                dr.x0 - 0.4,
                dr.y0 + dr.height * 0.13,
                dr.x1 + 0.4,
                dr.y1 - dr.height * 0.13,
            )
            page.add_redact_annot(shrink, fill=False)
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_NONE,
            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
        )
        hex_c = color_hex or style["color_hex"]
        box = pymupdf.Rect(
            u_rect.x0,
            u_rect.y0 - 1.5,
            max(u_rect.x1 + 6.0, u_rect.x0 + 80.0),
            min(page.rect.height - 10.0, u_rect.y1 + max(40.0, fs * 3.0)),
        )
        if fontfile and os.path.isfile(fontfile):
            ff_base = os.path.basename(fontfile)
            face_name = "InlineEditFont"
            fw = "bold" if style["bold"] else "normal"
            fst = "italic" if style["italic"] else "normal"
            css_rule = f"@font-face {{ font-family: '{face_name}'; font-weight: {fw}; font-style: {fst}; src: url({ff_base}); }}"
            escaped = html.escape(clean_new).replace("\n", "<br/>")
            if style["bold"]:
                escaped = f"<b>{escaped}</b>"
            if style["italic"]:
                escaped = f"<i>{escaped}</i>"
            html_body = (
                f'<p style="margin:0; padding:0; line-height:1.25; text-align:left; '
                f"font-family:'{face_name}', {css_fallback}; font-size:{fs:.1f}pt; color:{hex_c};\">{escaped}</p>"
            )
            page.insert_htmlbox(box, html_body, css=css_rule, archive=pymupdf.Archive(os.path.dirname(fontfile)))
        else:
            html_body = build_freetext_html(clean_new, css_fallback, int(round(fs)), hex_c, style["bold"], style["italic"])
            page.insert_htmlbox(box, html_body)
        return True


def _extract_markup_excerpt(page: pymupdf.Page, annot: pymupdf.Annot) -> str:
    """Vurgu, altı çizili veya üstü çizili anotasyonun altındaki PDF metnini çıkarır."""
    rot_mat = page.rotation_matrix
    verts = annot.vertices or []
    snippets: list[str] = []
    if len(verts) >= 4 and len(verts) % 4 == 0:
        for i in range(0, len(verts), 4):
            q = verts[i : i + 4]
            xs = [pt[0] for pt in q]
            ys = [pt[1] for pt in q]
            clip = pymupdf.Rect(min(xs), min(ys), max(xs), max(ys)) * rot_mat
            clip = clip + (-1.0, -1.0, 1.0, 1.0)
            txt = " ".join(page.get_text("text", clip=clip).split())
            if txt:
                snippets.append(txt)
    if not snippets:
        clip = (annot.rect * rot_mat) + (-1.0, -1.0, 1.0, 1.0)
        txt = " ".join(page.get_text("text", clip=clip).split())
        if txt:
            snippets.append(txt)
    return " ".join(snippets).strip()


def collect_page_annotation_items(
    page: pymupdf.Page,
    page_idx: int,
    s_cache: dict[int, dict],
    ft_cache: dict[int, dict],
) -> list[dict]:
    """Tek bir PDF sayfasındaki not, metin kutusu, vurgu ve çizim özet öğelerini çıkarır."""
    items: list[dict] = []
    try:
        annots = list(page.annots())
    except Exception:
        annots = []
    ink_count = 0
    shape_count = 0
    for annot in annots:
        try:
            atype = annot.type[0]
            if atype == pymupdf.PDF_ANNOT_TEXT:
                cached = s_cache.get(annot.xref)
                text = cached["content"] if cached is not None else (annot.info.get("content", "") or "")
                text = text.strip()
                is_ai = text.startswith("[Yapay Zekâ Çevirisi]")
                items.append({
                    "page_idx": page_idx,
                    "xref": annot.xref,
                    "kind": "ai_sticky" if is_ai else "sticky",
                    "kind_label": "AI Çeviri Notu" if is_ai else "Yapışkan Not",
                    "text": text or "(Boş yapışkan not)",
                })
            elif atype == pymupdf.PDF_ANNOT_FREE_TEXT:
                subj = annot.info.get("subject", "")
                if subj.startswith("PDFPRO_MEASURE_LABEL"):
                    continue
                meta = ft_cache.get(annot.xref)
                if not meta:
                    if subj.startswith("PDFPRO_FT:"):
                        try:
                            meta = json.loads(subj[len("PDFPRO_FT:"):])
                        except Exception:
                            meta = None
                ft_text = (meta.get("text") if meta else "") or annot.get_text().strip() or strip_html_tags(annot.info.get("content", ""))
                ft_text = ft_text.strip()
                if ft_text:
                    items.append({
                        "page_idx": page_idx,
                        "xref": annot.xref,
                        "kind": "freetext",
                        "kind_label": "Metin Kutusu",
                        "text": ft_text,
                    })
            elif atype in (
                pymupdf.PDF_ANNOT_HIGHLIGHT,
                pymupdf.PDF_ANNOT_UNDERLINE,
                pymupdf.PDF_ANNOT_STRIKE_OUT,
            ):
                lbl_map = {
                    pymupdf.PDF_ANNOT_HIGHLIGHT: ("highlight", "Vurgulama"),
                    pymupdf.PDF_ANNOT_UNDERLINE: ("underline", "Altı Çizili"),
                    pymupdf.PDF_ANNOT_STRIKE_OUT: ("strikeout", "Üstü Çizili"),
                }
                k_key, k_lbl = lbl_map[atype]
                excerpt = _extract_markup_excerpt(page, annot)
                items.append({
                    "page_idx": page_idx,
                    "xref": annot.xref,
                    "kind": k_key,
                    "kind_label": k_lbl,
                    "text": excerpt or "(Metin parçası)",
                })
            elif atype == pymupdf.PDF_ANNOT_INK:
                subj = annot.info.get("subject", "") or ""
                if subj.startswith("PDFPRO_MEASURE:"):
                    m_txt = annot.info.get("content", "") or "Ölçüm"
                    items.append({
                        "page_idx": page_idx,
                        "xref": annot.xref,
                        "kind": "measure",
                        "kind_label": "Ölçüm",
                        "text": m_txt,
                    })
                else:
                    ink_count += 1
            elif atype == pymupdf.PDF_ANNOT_STAMP:
                st_label = annot.info.get("content", "") or "İmza / Damga"
                items.append({
                    "page_idx": page_idx,
                    "xref": annot.xref,
                    "kind": "stamp",
                    "kind_label": "Damga / İmza",
                    "text": st_label,
                })
            elif atype in (pymupdf.PDF_ANNOT_SQUARE, pymupdf.PDF_ANNOT_CIRCLE, pymupdf.PDF_ANNOT_LINE):
                shape_count += 1
        except Exception:
            continue
    if ink_count > 0:
        items.append({
            "page_idx": page_idx,
            "xref": -1,
            "kind": "ink",
            "kind_label": "Kalem Çizimi",
            "text": f"{ink_count} adet serbest çizim",
        })
    if shape_count > 0:
        items.append({
            "page_idx": page_idx,
            "xref": -2,
            "kind": "shape",
            "kind_label": "Şekil / Ok",
            "text": f"{shape_count} adet geometrik şekil veya ok",
        })
    return items


def collect_document_annotations(
    doc: pymupdf.Document,
    sticky_cache: dict[int, dict] | None = None,
    freetext_meta: dict[int, dict] | None = None,
) -> list[dict]:
    """Belgedeki tüm not, metin kutusu ve işaretlemeleri sayfa sırasıyla toplar."""
    s_cache = sticky_cache or {}
    ft_cache = freetext_meta or {}
    items: list[dict] = []

    for page_idx in range(doc.page_count):
        page = doc[page_idx]
        items.extend(collect_page_annotation_items(page, page_idx, s_cache, ft_cache))
        del page
    return items


def format_annotations_export(doc_title: str, items: list[dict], as_markdown: bool = True) -> str:
    """Toplanan belge notlarını, vurguları ve çevirileri Markdown veya düz metin özetine dönüştürür."""
    title = doc_title or "PDF Dokümanı"
    lines: list[str] = []
    if as_markdown:
        lines.append(f"# {title} — Okuma Notları & Vurgular")
    else:
        lines.append(f"{title} — Okuma Notları & Vurgular")
        lines.append("=" * min(64, len(lines[0])))
    lines.append("")

    if not items:
        lines.append("Bu belgede henüz kaydedilmiş vurgu veya not bulunmuyor.")
        return "\n".join(lines)

    by_page: dict[int, list[dict]] = {}
    for item in items:
        by_page.setdefault(item["page_idx"], []).append(item)

    for page_idx in sorted(by_page):
        lines.append(f"## Sayfa {page_idx + 1}" if as_markdown else f"[Sayfa {page_idx + 1}]")
        for item in by_page[page_idx]:
            body = item["text"].strip()
            lbl = item["kind_label"]
            if as_markdown:
                body_fmt = "\n  ".join(body.splitlines())
                lines.append(f"- **{lbl}:** {body_fmt}")
            else:
                body_fmt = " / ".join(ln.strip() for ln in body.splitlines() if ln.strip())
                lines.append(f"  * [{lbl}] {body_fmt}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
