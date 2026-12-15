"""Etkileşimli PDF Form (AcroForm) okuma, koordinat eşleme ve alan güncelleme motoru."""

from __future__ import annotations

import pymupdf

from pdf_editor.core.annotations import mutate_page

_WIDGET_KIND_MAP = {
    pymupdf.PDF_WIDGET_TYPE_TEXT: "text",
    pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "checkbox",
    pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "radio",
    pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "combobox",
    pymupdf.PDF_WIDGET_TYPE_LISTBOX: "listbox",
    pymupdf.PDF_WIDGET_TYPE_BUTTON: "button",
    pymupdf.PDF_WIDGET_TYPE_SIGNATURE: "signature",
}


def extract_page_widgets(
    page: pymupdf.Page,
    full_mat: pymupdf.Matrix,
    page_x: int,
    page_y: int,
) -> list[dict]:
    """Sayfadaki tüm AcroForm alanlarını (Text, CheckBox, Radio, ComboBox, ListBox) tuval koordinatlarına eşler."""
    out: list[dict] = []
    try:
        widgets = list(page.widgets() or ())
    except Exception:
        return out

    rot_mat = page.rotation_matrix
    for w in widgets:
        try:
            r_px = w.rect * full_mat
            wx0 = page_x + min(r_px.x0, r_px.x1)
            wy0 = page_y + min(r_px.y0, r_px.y1)
            wx1 = page_x + max(r_px.x0, r_px.x1)
            wy1 = page_y + max(r_px.y0, r_px.y1)

            disp_r = w.rect * rot_mat
            dx0, dy0, dx1, dy1 = (
                min(disp_r.x0, disp_r.x1),
                min(disp_r.y0, disp_r.y1),
                max(disp_r.x0, disp_r.x1),
                max(disp_r.y0, disp_r.y1),
            )

            ftype = int(getattr(w, "field_type", pymupdf.PDF_WIDGET_TYPE_UNKNOWN))
            kind = _WIDGET_KIND_MAP.get(ftype, "unknown")
            flags = int(getattr(w, "field_flags", 0) or 0)
            readonly = bool(flags & 1)
            multiline = bool(flags & (1 << 12))
            raw_choices = getattr(w, "choice_values", None)
            choices: list[str] = []
            if raw_choices:
                for ch in raw_choices:
                    if isinstance(ch, (list, tuple)) and len(ch) >= 1:
                        choices.append(str(ch[-1]))
                    else:
                        choices.append(str(ch))

            on_val = "Yes"
            if kind in ("checkbox", "radio"):
                try:
                    on_s = w.on_state()
                    if on_s and str(on_s) != "Off":
                        on_val = str(on_s)
                except Exception:
                    on_val = "Yes"

            cur_val = getattr(w, "field_value", "")
            if cur_val is None:
                cur_val = ""
            else:
                cur_val = str(cur_val)

            out.append({
                "xref": int(w.xref),
                "kind": kind,
                "name": str(getattr(w, "field_name", "") or ""),
                "label": str(getattr(w, "field_label", "") or getattr(w, "field_name", "") or ""),
                "value": cur_val,
                "on_state": on_val,
                "choices": choices,
                "readonly": readonly,
                "multiline": multiline,
                "rect": (wx0, wy0, wx1, wy1),
                "disp_rect": (dx0, dy0, dx1, dy1),
            })
        except Exception:
            continue
    return out


def offset_page_widgets(base_widgets: list[dict], dx: float, dy: float) -> list[dict]:
    """(0, 0) orijinli form alanı önbelleğini (dx, dy) kaydırarak tuval konumuna uyarlar."""
    if not base_widgets:
        return []
    return [
        {
            **w,
            "rect": (w["rect"][0] + dx, w["rect"][1] + dy, w["rect"][2] + dx, w["rect"][3] + dy),
        }
        for w in base_widgets
    ]


def apply_widget_value(doc: pymupdf.Document, page_idx: int, widget_xref: int, new_value) -> tuple[bool, str]:
    """
    Belirtilen AcroForm widget alanının değerini günceller ve görünüm akışını yeniler.
    Döndürür: (güncellendi_mi, yeni_normalize_değer)
    """
    final_val = ""
    updated = False
    with mutate_page(doc, page_idx) as page:
        target = None
        cand = None
        for cand in page.widgets() or ():
            if int(cand.xref) == int(widget_xref):
                target = cand
                break
        del cand
        if target is None:
            return False, ""

        ftype = int(getattr(target, "field_type", pymupdf.PDF_WIDGET_TYPE_UNKNOWN))
        kind = _WIDGET_KIND_MAP.get(ftype, "unknown")

        if kind in ("checkbox", "radio"):
            on_s = "Yes"
            try:
                cand_on = target.on_state()
                if cand_on and str(cand_on) != "Off":
                    on_s = str(cand_on)
            except Exception:
                pass
            if isinstance(new_value, bool):
                final_val = on_s if new_value else "Off"
            elif str(new_value).strip().lower() in ("off", "false", "0", ""):
                final_val = "Off"
            else:
                final_val = on_s
            target.field_value = True if final_val != "Off" else False
            if final_val != "Off":
                target.field_value = final_val
            else:
                target.field_value = "Off"
        else:
            final_val = "" if new_value is None else str(new_value)
            target.field_value = final_val

        target.update()
        del target
        updated = True
    return updated, final_val
