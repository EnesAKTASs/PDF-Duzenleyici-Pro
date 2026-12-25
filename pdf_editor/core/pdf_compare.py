"""İki PDF belgesini hem satır bazlı metin farklarıyla hem de piksel bazlı görsel farklarla karşılaştırma motoru."""

import difflib
import os
import threading
from typing import Callable
import numpy as np
from PIL import Image, ImageDraw
import pymupdf


def _norm_lines(raw_text: str) -> list[str]:
    out: list[str] = []
    for ln in (raw_text or "").splitlines():
        cleaned = " ".join(ln.split())
        if cleaned:
            out.append(cleaned)
    return out


def _fast_page_gray_array(page: pymupdf.Page, dpi: int = 44) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False, annots=True)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width))
    return arr.copy()


def _compute_gray_visual_diff_pct(arr_a: np.ndarray, arr_b: np.ndarray) -> float:
    if arr_a.shape != arr_b.shape:
        im_b = Image.fromarray(arr_b, mode="L").resize((arr_a.shape[1], arr_a.shape[0]), Image.Resampling.BILINEAR)
        arr_b = np.asarray(im_b, dtype=np.uint8)
    diff = np.abs(arr_a.astype(np.int16) - arr_b.astype(np.int16))
    changed_px = int(np.count_nonzero(diff > 20))
    total_px = max(1, int(diff.size))
    return round((changed_px / total_px) * 100.0, 3)


def compare_pdf_documents(
    path_a: str,
    path_b: str,
    *,
    password_a: str | None = None,
    password_b: str | None = None,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict:
    """
    İki PDF dosyasını sayfa sayfa karşılaştırır; metin satır farklarını (eklenen/silinen)
    ve piksel bazlı görsel değişim yüzdelerini döndürür.
    """
    if not path_a or not os.path.isfile(path_a):
        raise FileNotFoundError("1. PDF (Referans / Eski) dosyası bulunamadı.")
    if not path_b or not os.path.isfile(path_b):
        raise FileNotFoundError("2. PDF (Karşılaştırılan / Yeni) dosyası bulunamadı.")

    doc_a = pymupdf.open(path_a)
    doc_b = None
    try:
        if doc_a.needs_pass and (not password_a or not doc_a.authenticate(password_a)):
            raise ValueError("1. PDF şifre korumalı ve parolası doğrulanamadı.")
        doc_b = pymupdf.open(path_b)
        if doc_b.needs_pass and (not password_b or not doc_b.authenticate(password_b)):
            raise ValueError("2. PDF şifre korumalı ve parolası doğrulanamadı.")

        cnt_a = int(doc_a.page_count)
        cnt_b = int(doc_b.page_count)
        max_pages = max(cnt_a, cnt_b)

        pages_report: list[dict] = []
        changed_indices: list[int] = []
        identical_cnt = 0
        modified_cnt = 0
        added_pg_cnt = 0
        removed_pg_cnt = 0
        sim_sum = 0.0

        for idx in range(max_pages):
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Karşılaştırma iptal edildi.")
            if progress_cb is not None:
                progress_cb(idx + 1, max_pages)

            has_a = idx < cnt_a
            has_b = idx < cnt_b

            if has_a and not has_b:
                pg_a = doc_a[idx]
                lines_a = _norm_lines(pg_a.get_text("text"))
                del pg_a
                removed_pg_cnt += 1
                changed_indices.append(idx)
                pages_report.append({
                    "page_idx": idx,
                    "status": "removed_page",
                    "has_a": True,
                    "has_b": False,
                    "added_count": 0,
                    "removed_count": len(lines_a),
                    "visual_diff_pct": 100.0,
                    "similarity_pct": 0.0,
                    "diff_lines": [("-", ln) for ln in lines_a[:120]],
                })
                continue

            if has_b and not has_a:
                pg_b = doc_b[idx]
                lines_b = _norm_lines(pg_b.get_text("text"))
                del pg_b
                added_pg_cnt += 1
                changed_indices.append(idx)
                pages_report.append({
                    "page_idx": idx,
                    "status": "added_page",
                    "has_a": False,
                    "has_b": True,
                    "added_count": len(lines_b),
                    "removed_count": 0,
                    "visual_diff_pct": 100.0,
                    "similarity_pct": 0.0,
                    "diff_lines": [("+", ln) for ln in lines_b[:120]],
                })
                continue

            pg_a = doc_a[idx]
            pg_b = doc_b[idx]
            try:
                lines_a = _norm_lines(pg_a.get_text("text"))
                lines_b = _norm_lines(pg_b.get_text("text"))
                arr_a = _fast_page_gray_array(pg_a, dpi=44)
                arr_b = _fast_page_gray_array(pg_b, dpi=44)
            finally:
                del pg_a
                del pg_b

            vis_diff = _compute_gray_visual_diff_pct(arr_a, arr_b)
            sm = difflib.SequenceMatcher(None, lines_a, lines_b)
            text_ratio = sm.ratio() if (lines_a or lines_b) else 1.0

            diff_entries: list[tuple[str, str]] = []
            add_n = 0
            rem_n = 0
            if lines_a != lines_b:
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag == "equal":
                        # Değişikliğin çevresinden kısa bağlam satırı bırak
                        eq_slice = lines_a[i1:i2]
                        if len(eq_slice) <= 2:
                            for ln in eq_slice:
                                diff_entries.append((" ", ln))
                        elif eq_slice:
                            diff_entries.append((" ", eq_slice[0]))
                            if len(eq_slice) > 2:
                                diff_entries.append(("…", f"... ({len(eq_slice) - 2} değişmeyen satır) ..."))
                            diff_entries.append((" ", eq_slice[-1]))
                    else:
                        if tag in ("replace", "delete"):
                            for ln in lines_a[i1:i2]:
                                rem_n += 1
                                diff_entries.append(("-", ln))
                        if tag in ("replace", "insert"):
                            for ln in lines_b[j1:j2]:
                                add_n += 1
                                diff_entries.append(("+", ln))

            is_same = (lines_a == lines_b) and (vis_diff < 0.08)
            sim_pct = 100.0 if is_same else round(
                (text_ratio * 0.7 + max(0.0, 1.0 - vis_diff / 100.0) * 0.3) * 100.0, 1
            )
            sim_sum += sim_pct

            if is_same:
                identical_cnt += 1
                status = "identical"
            else:
                modified_cnt += 1
                status = "modified"
                changed_indices.append(idx)
                if not diff_entries and vis_diff >= 0.08:
                    diff_entries.append((
                        "~",
                        f"Metin satırları aynı ancak görsel/yerleşim farkı algılandı (Görsel değişim: %{vis_diff:.2f}).",
                    ))

            pages_report.append({
                "page_idx": idx,
                "status": status,
                "has_a": True,
                "has_b": True,
                "added_count": add_n,
                "removed_count": rem_n,
                "visual_diff_pct": vis_diff,
                "similarity_pct": sim_pct,
                "diff_lines": diff_entries[:250],
            })

        overall_sim = round(sim_sum / max(1, max_pages), 1) if max_pages > 0 else 100.0
        return {
            "path_a": os.path.abspath(path_a),
            "path_b": os.path.abspath(path_b),
            "name_a": os.path.basename(path_a),
            "name_b": os.path.basename(path_b),
            "page_count_a": cnt_a,
            "page_count_b": cnt_b,
            "max_pages": max_pages,
            "identical_count": identical_cnt,
            "modified_count": modified_cnt,
            "added_pages_count": added_pg_cnt,
            "removed_pages_count": removed_pg_cnt,
            "changed_pages": changed_indices,
            "overall_similarity_pct": overall_sim,
            "pages": pages_report,
        }
    finally:
        doc_a.close()
        if doc_b is not None:
            doc_b.close()


def _render_single_page_rgb(page: pymupdf.Page, dpi: int) -> Image.Image:
    pix = page.get_pixmap(dpi=max(36, int(dpi)), alpha=False, annots=True)
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def _placeholder_missing_page(size: tuple[int, int], title: str) -> Image.Image:
    w, h = max(120, size[0]), max(160, size[1])
    im = Image.new("RGB", (w, h), (248, 250, 252))
    d = ImageDraw.Draw(im)
    d.rectangle([2, 2, w - 3, h - 3], outline=(203, 213, 225), width=2)
    d.text((max(16, w // 2 - 90), h // 2 - 10), title, fill=(100, 116, 139))
    return im


def render_comparison_page_pair(
    doc_a: pymupdf.Document,
    doc_b: pymupdf.Document,
    page_idx: int,
    *,
    dpi: int = 105,
    highlight_changes: bool = True,
) -> dict:
    """
    Seçilen sayfa çifti için Sol (Eski), Sağ (Yeni) ve Üst Üste Fark Katmanı PIL görsellerini üretir.
    highlight_changes=True olduğunda değişen pikselleri Sol'da kırmızı, Sağ'da yeşil vurguyla işaretler.
    """
    has_a = 0 <= page_idx < doc_a.page_count
    has_b = 0 <= page_idx < doc_b.page_count

    raw_a = _render_single_page_rgb(doc_a[page_idx], dpi) if has_a else None
    raw_b = _render_single_page_rgb(doc_b[page_idx], dpi) if has_b else None

    if raw_a is None and raw_b is None:
        empty = _placeholder_missing_page((420, 594), "Sayfa Yok")
        return {"img_a": empty, "img_b": empty, "overlay_img": empty}

    if raw_a is None:
        ph_a = _placeholder_missing_page(raw_b.size, "Bu sayfa Eski PDF'te yok")
        return {"img_a": ph_a, "img_b": raw_b, "overlay_img": raw_b}

    if raw_b is None:
        ph_b = _placeholder_missing_page(raw_a.size, "Bu sayfa Yeni PDF'te silinmiş")
        return {"img_a": raw_a, "img_b": ph_b, "overlay_img": raw_a}

    arr_a = np.asarray(raw_a, dtype=np.int16)
    if raw_b.size != raw_a.size:
        b_aligned = raw_b.resize(raw_a.size, Image.Resampling.BILINEAR)
    else:
        b_aligned = raw_b
    arr_b = np.asarray(b_aligned, dtype=np.int16)

    max_diff = np.max(np.abs(arr_a - arr_b), axis=2)
    mask = max_diff > 24

    # Üst üste fark katmanı: değişmeyen alanları soluklaştır, A'da koyu olanı kırmızı, B'de koyu olanı yeşil çiz
    gray_base = ((arr_a[:, :, 0] + arr_a[:, :, 1] + arr_a[:, :, 2]) // 3)
    faded = np.clip(255 - (255 - gray_base) * 0.25, 0, 255).astype(np.uint8)
    ov = np.stack([faded, faded, faded], axis=2)
    if np.any(mask):
        lum_a = arr_a.mean(axis=2)
        lum_b = arr_b.mean(axis=2)
        added_mask = mask & (lum_b <= lum_a + 12)
        removed_mask = mask & ~added_mask
        ov[removed_mask] = np.array([220, 38, 38], dtype=np.uint8)
        ov[added_mask] = np.array([22, 163, 74], dtype=np.uint8)
    overlay_img = Image.fromarray(ov, mode="RGB")

    if not highlight_changes or not np.any(mask):
        return {"img_a": raw_a, "img_b": raw_b, "overlay_img": overlay_img}

    # Yan yana görseller üzerinde değişen piksellere yumuşak yarı-saydam kırmızı / yeşil ton uygula
    hl_a = arr_a.copy()
    hl_a[mask] = (hl_a[mask] * 0.52 + np.array([239, 68, 68], dtype=np.int16) * 0.48).astype(np.int16)
    img_a_out = Image.fromarray(np.clip(hl_a, 0, 255).astype(np.uint8), mode="RGB")

    hl_b = arr_b.copy()
    hl_b[mask] = (hl_b[mask] * 0.52 + np.array([34, 197, 94], dtype=np.int16) * 0.48).astype(np.int16)
    img_b_out = Image.fromarray(np.clip(hl_b, 0, 255).astype(np.uint8), mode="RGB")
    if raw_b.size != raw_a.size:
        img_b_out = img_b_out.resize(raw_b.size, Image.Resampling.BILINEAR)

    return {"img_a": img_a_out, "img_b": img_b_out, "overlay_img": overlay_img}


def format_comparison_report_markdown(report: dict) -> str:
    """Karşılaştırma sonucunu dışa aktarılabilir düzenli Markdown raporuna dönüştürür."""
    lines = [
        "# PDF Karşılaştırma Raporu",
        "",
        f"- **Referans (Eski) Belge:** `{report.get('name_a', '')}` ({report.get('page_count_a', 0)} sayfa)",
        f"- **Karşılaştırılan (Yeni) Belge:** `{report.get('name_b', '')}` ({report.get('page_count_b', 0)} sayfa)",
        f"- **Genel Benzerlik:** `%{report.get('overall_similarity_pct', 100.0):.1f}`",
        f"- **Özet:** `{report.get('identical_count', 0)}` aynı sayfa • "
        f"`{report.get('modified_count', 0)}` değişen sayfa • "
        f"`{report.get('added_pages_count', 0)}` eklenen sayfa • "
        f"`{report.get('removed_pages_count', 0)}` silinen sayfa",
        "",
        "---",
        "",
    ]
    status_tr = {
        "identical": "Aynı",
        "modified": "Değişti",
        "added_page": "Yeni Eklenen Sayfa",
        "removed_page": "Silinen Sayfa",
    }
    changed = [p for p in report.get("pages", ()) if p.get("status") != "identical"]
    if not changed:
        lines.append("İki PDF belgesi arasında hiçbir metin veya görsel fark bulunamadı.")
        return "\n".join(lines) + "\n"

    for p in changed:
        pno = int(p["page_idx"]) + 1
        st = status_tr.get(p["status"], p["status"])
        lines.append(
            f"## Sayfa {pno} — {st} "
            f"(`-{p['removed_count']}` / `+{p['added_count']}` satır • Görsel fark: `%{p['visual_diff_pct']:.2f}`)"
        )
        lines.append("")
        d_lines = p.get("diff_lines") or []
        if d_lines:
            lines.append("```diff")
            for sym, txt in d_lines:
                lines.append(f"{sym} {txt}")
            lines.append("```")
            lines.append("")
    return "\n".join(lines) + "\n"
