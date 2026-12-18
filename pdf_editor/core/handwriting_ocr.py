"""Yapay Zekâ Destekli El Yazısı Notlarını Düz Metne Çevirme ve PDF Entegrasyon Motoru."""

from __future__ import annotations

from collections.abc import Callable
import re
import threading
import pymupdf
from PIL import Image, ImageOps

from pdf_editor.core.annotations import (
    _pick_unicode_fontfile,
    build_freetext_html,
    mutate_page,
)
from pdf_editor.services.translator import (
    TranslationConfigManager,
    TranslationError,
    run_ai_vision,
)

HANDWRITING_MODES: tuple[tuple[str, str, str], ...] = (
    ("exact", "Birebir Çevir", "El yazısını anlamını ve yapısını değiştirmeden sadık şekilde düz yazıya aktarır."),
    ("clean", "Düzenli Notlar (İmlâ Düzelt)", "Okunaksız satır kırıklarını ve yazım/noktalama eksiklerini toparlayarak düzenli not üretir."),
    ("summary", "Madde Madde Çalışma Özeti", "El yazısı notlardaki ana fikirleri ve yapılacakları madde işaretli özet haline getirir."),
)

HANDWRITING_LANG_HINTS: tuple[tuple[str, str], ...] = (
    ("auto", "Otomatik (Türkçe + İngilizce)"),
    ("tr", "Türkçe Odaklı"),
    ("en", "İngilizce Odaklı"),
)

_OUTER_FENCE_RE = re.compile(r"^\s*```(?:markdown|md|text|txt)?\s*\n([\s\S]*?)\n```\s*$", re.IGNORECASE)


def build_handwriting_prompts(mode: str = "exact", lang_hint: str = "auto") -> tuple[str, str]:
    """El yazısı OCR modu ve dil ipucuna göre sistem + kullanıcı istemlerini üretir."""
    lang_rule = {
        "tr": "Primary language is Turkish; preserve all Turkish characters (ç, ğ, ı, İ, ö, ş, ü) carefully.",
        "en": "Primary language is English; preserve technical terms and abbreviations accurately.",
    }.get(lang_hint, "Text may be Turkish, English, or mixed Turkish-English; preserve Turkish characters (ç, ğ, ı, İ, ö, ş, ü) accurately.")

    system_prompt = (
        "You are a precision handwriting OCR and note transcription assistant. "
        "The image may show photographed/scanned handwritten paper notes, tablet stylus handwriting, "
        "or PDF ink pen annotations written over a page.\n"
        f"{lang_rule}\n"
        "Strict rules:\n"
        "1. Transcribe ONLY text that actually appears in the image. NEVER invent or hallucinate missing content.\n"
        "2. If a single word or symbol is completely illegible, mark it as [?] instead of guessing.\n"
        "3. Preserve numbered lists, bullet points, headings, formulas, arrows (→), and equations cleanly.\n"
        "4. Return ONLY the resulting text with no introductory chatter, explanations, or markdown wrapper fences."
    )

    if mode == "clean":
        user_prompt = (
            "Read all handwritten notes in this image and convert them into clean, well-punctuated plain text. "
            "Fix obvious handwriting spelling slips and broken line wraps, keeping all original ideas and bullet structure intact."
        )
    elif mode == "summary":
        user_prompt = (
            "Read all handwritten notes in this image and organize them into a concise, accurate bullet-point study summary "
            "(matching the document's language: Turkish if notes are Turkish, English if English). Keep key formulas and dates exact."
        )
    else:
        user_prompt = (
            "Transcribe every handwritten line, word, heading, bullet point, and formula in this image accurately into plain text "
            "while preserving reading order and paragraph breaks."
        )

    return system_prompt, user_prompt


def prepare_handwriting_pil_for_ai(pil_img: Image.Image) -> Image.Image:
    """RGBA şeffaf kalem katmanlarını beyaz zemine oturtur ve küçük kırpımları okunabilir boyuta yükseltir."""
    if pil_img.mode == "RGBA":
        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
        bg.paste(pil_img, mask=pil_img.getchannel("A"))
        work = bg
    elif pil_img.mode != "RGB":
        work = pil_img.convert("RGB")
    else:
        work = pil_img.copy()

    w, h = work.size
    long_side = max(1, w, h)
    if long_side < 760:
        scale = min(2.2, 1100.0 / long_side)
        work = work.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.LANCZOS)
    elif long_side > 2000:
        work.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    return work


def render_page_handwriting_pil(
    page: pymupdf.Page,
    *,
    clip_disp_rect: pymupdf.Rect | tuple[float, float, float, float] | None = None,
    dpi: int = 230,
) -> Image.Image:
    """
    Sayfanın tamamını veya seçilen görünüm (display) bölgesini kalem çizimleri dâhil (annots=True)
    yüksek netlikte RGB PIL görüntüsüne dönüştürür.
    """
    pr = page.rect
    if clip_disp_rect is not None:
        clip_r = pymupdf.Rect(clip_disp_rect).intersect(pr)
        if clip_r.is_empty or clip_r.width < 2.0 or clip_r.height < 2.0:
            clip_r = pymupdf.Rect(pr)
    else:
        clip_r = pymupdf.Rect(pr)

    long_pt = max(1.0, float(clip_r.width), float(clip_r.height))
    eff_dpi = min(max(120, int(dpi)), max(110, int(2400.0 * 72.0 / long_pt)))
    pix = page.get_pixmap(dpi=eff_dpi, clip=clip_r, alpha=False, annots=True)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    if clip_disp_rect is not None:
        im = ImageOps.expand(im, border=12, fill=(255, 255, 255))
    return im


def _clean_ocr_output(raw_text: str) -> str:
    txt = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    m = _OUTER_FENCE_RE.match(txt)
    if m:
        txt = m.group(1).strip()
    return txt


def transcribe_handwriting_image(
    pil_img: Image.Image,
    *,
    mode: str = "exact",
    lang_hint: str = "auto",
    config_mgr: TranslationConfigManager | None = None,
    cancel_event: threading.Event | None = None,
    timeout: float = 45.0,
    diagnostics: dict | None = None,
) -> tuple[str, str]:
    """
    El yazısı görüntüsünü mevcut AI API anahtarı (Gemini / OpenAI / Anthropic / Ollama)
    üzerinden düz metne çevirir. Hata veya anahtar eksikliğinde TranslationError yükseltir.
    """
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    prepped = prepare_handwriting_pil_for_ai(pil_img)
    sys_p, usr_p = build_handwriting_prompts(mode=mode, lang_hint=lang_hint)

    raw_txt, prov_lbl = run_ai_vision(
        prepped,
        usr_p,
        config_mgr=config_mgr,
        system_prompt=sys_p,
        json_mode=False,
        temperature=0.05,
        max_tokens=4096,
        timeout=timeout,
        max_dim=1800,
        cancel_event=cancel_event,
        provider_fallback=True,
        diagnostics=diag,
    )
    if cancel_event is not None and cancel_event.is_set():
        return "", ""

    cleaned = _clean_ocr_output(raw_txt)
    if cleaned:
        return cleaned, prov_lbl

    err_kind = str(diag.get("ai_error_kind") or "general")
    err_msg = str(diag.get("ai_error") or "").strip()
    if err_kind == "no_key":
        raise TranslationError(
            "El yazısı OCR için kayıtlı bir yapay zekâ API anahtarı bulunamadı.\n"
            "Üst penceredeki '⚙ AI Ayarları' butonundan Gemini, OpenAI, Claude veya yerel Ollama ayarınızı girin.",
            kind="no_key",
        )
    raise TranslationError(err_msg or "AI modeli görüntüden okunabilir bir metin döndüremedi.", kind=err_kind)


def transcribe_pdf_handwriting_pages(
    *,
    pdf_path: str | None = None,
    pdf_bytes: bytes | None = None,
    page_indices: list[int] | None = None,
    mode: str = "exact",
    lang_hint: str = "auto",
    password: str | None = None,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
    dpi: int = 220,
    config_mgr: TranslationConfigManager | None = None,
) -> tuple[list[tuple[int, str, str]], Image.Image | None]:
    """
    Ayrı PDF tutamacıyla belirtilen sayfaları el yazısı OCR için işler (thread-safe).
    Dönüş: ([(page_idx, temiz_metin, saglayici_etiketi), ...], ilk_sayfa_onizleme_pil)
    """
    if not pdf_path and pdf_bytes is None:
        raise ValueError("PDF kaynağı belirtilmedi.")

    open_kw: dict = {"stream": pdf_bytes, "filetype": "pdf"} if pdf_bytes is not None else {}
    doc = pymupdf.open(pdf_path, **open_kw) if pdf_bytes is None else pymupdf.open(**open_kw)
    first_preview: Image.Image | None = None
    results: list[tuple[int, str, str]] = []

    try:
        if getattr(doc, "needs_pass", False):
            if not password or not doc.authenticate(password):
                raise RuntimeError("Şifreli PDF dosyası için parola doğrulanamadı.")
        total_doc = doc.page_count
        targets = [i for i in (page_indices if page_indices is not None else list(range(total_doc))) if 0 <= i < total_doc]
        if not targets:
            raise ValueError("Taranacak geçerli sayfa bulunamadı.")

        total_t = len(targets)
        for seq_i, p_idx in enumerate(targets):
            if cancel_event is not None and cancel_event.is_set():
                break
            if progress_cb is not None:
                progress_cb(seq_i, total_t, f"Sayfa {p_idx + 1} el yazısı okunuyor ({seq_i + 1} / {total_t})...")
            pg = doc[p_idx]
            try:
                pg_img = render_page_handwriting_pil(pg, dpi=dpi)
            finally:
                del pg
            if first_preview is None:
                first_preview = pg_img.copy()

            txt, prov = transcribe_handwriting_image(
                pg_img,
                mode=mode,
                lang_hint=lang_hint,
                config_mgr=config_mgr,
                cancel_event=cancel_event,
            )
            if cancel_event is not None and cancel_event.is_set():
                break
            results.append((p_idx, txt, prov))
            if progress_cb is not None:
                progress_cb(seq_i + 1, total_t, f"Sayfa {p_idx + 1} tamamlandı ({seq_i + 1} / {total_t}).")
    finally:
        doc.close()

    return results, first_preview


def format_handwriting_results_text(results: list[tuple[int, str, str]]) -> str:
    """Sayfa sonuçlarını okunaklı düz metin halinde birleştirir."""
    if not results:
        return ""
    if len(results) == 1:
        return results[0][1].strip()
    parts: list[str] = []
    for p_idx, txt, _prov in results:
        clean = txt.strip()
        if clean:
            parts.append(f"--- Sayfa {p_idx + 1} ---\n{clean}")
    return "\n\n".join(parts).strip()


def insert_handwriting_freetext_on_page(
    doc: pymupdf.Document,
    page_idx: int,
    text: str,
    *,
    anchor_disp_rect: pymupdf.Rect | tuple[float, float, float, float] | None = None,
    freetext_meta: dict[int, dict] | None = None,
    color_hex: str = "#1E293B",
    font_size: int = 11,
) -> int:
    """
    Tanınan düz metni hedef sayfanın görünüm (display) koordinatlarına göre şık beyaz arka planlı
    düzenlenebilir FreeText kutusu olarak yerleştirir (4 rotasyon ve Undo geçmişiyle uyumlu).
    """
    clean = str(text or "").strip()
    if not clean:
        raise ValueError("Sayfaya eklenecek metin boş.")

    import json

    meta_dict = {
        "font": "Modern (Sans)",
        "size": str(max(8, min(28, int(font_size)))),
        "bold": False,
        "italic": False,
        "color": color_hex,
        "bg": "Beyaz",
    }

    with mutate_page(doc, page_idx) as page:
        pr = page.rect
        pw = max(120.0, float(pr.width))
        ph = max(120.0, float(pr.height))

        if anchor_disp_rect is not None:
            ar = pymupdf.Rect(anchor_disp_rect).intersect(pr)
            if ar.is_empty:
                ar = pymupdf.Rect(36.0, 36.0, min(pw - 24.0, 360.0), min(ph - 24.0, 220.0))
        else:
            ar = pymupdf.Rect(36.0, 36.0, min(pw - 36.0, 380.0), min(ph - 36.0, 240.0))

        lines = clean.splitlines() or [clean]
        longest_line = max((len(ln) for ln in lines), default=24)
        box_w = max(180.0, min(pw - 24.0, max(ar.width, longest_line * (font_size * 0.56) + 24.0)))
        wrapped_line_est = sum(max(1, (len(ln) * font_size * 0.56) // max(120.0, box_w - 18.0) + 1) for ln in lines)
        box_h = max(46.0, min(ph - 24.0, max(ar.height, wrapped_line_est * (font_size * 1.48) + 20.0)))

        # Kutuyu kırpılan el yazısının mümkünse hemen altına/sağına ya da üstüne konumla
        disp_x = max(8.0, min(ar.x0, pw - box_w - 8.0))
        if (ar.y1 + 8.0 + box_h) <= (ph - 8.0):
            disp_y = ar.y1 + 8.0
        elif (ar.y0 - 8.0 - box_h) >= 8.0:
            disp_y = ar.y0 - 8.0 - box_h
        else:
            disp_y = max(8.0, min(ar.y0, ph - box_h - 8.0))

        disp_rect = pymupdf.Rect(disp_x, disp_y, disp_x + box_w, disp_y + box_h)
        unrot_rect = disp_rect * page.derotation_matrix
        html_body = build_freetext_html(clean, "sans-serif", font_size, color_hex, False, False)

        new_annot = page.add_freetext_annot(
            unrot_rect,
            html_body,
            fontsize=font_size,
            fill_color=(1, 1, 1),
            border_width=1,
            border_color=(0.76, 0.72, 0.88),
            rotate=page.rotation,
            richtext=True,
        )
        new_xref = new_annot.xref
        if freetext_meta is not None:
            freetext_meta[new_xref] = meta_dict
        try:
            new_annot.set_info(subject="PDFPRO_FT:" + json.dumps(meta_dict, ensure_ascii=False))
        except Exception:
            pass
        del new_annot
    return new_xref


def embed_handwriting_text_layer_on_page(
    doc: pymupdf.Document,
    page_idx: int,
    text: str,
    *,
    disp_rect: pymupdf.Rect | tuple[float, float, float, float] | None = None,
) -> int:
    """
    El yazısından çıkarılan metni görünmez (render_mode=3) Türkçe Unicode katman olarak
    PDF sayfasına gömer; Ctrl+F arama ve seçip kopyalama el yazısı üzerinde de çalışır.
    """
    clean = str(text or "").strip()
    if not clean:
        return 0

    font_path = _pick_unicode_fontfile(bold=False, italic=False)
    font_obj = pymupdf.Font(fontfile=font_path) if font_path else pymupdf.Font("helv")
    word_count = 0

    with mutate_page(doc, page_idx) as page:
        pr = page.rect
        if disp_rect is not None:
            box = pymupdf.Rect(disp_rect).intersect(pr)
            if box.is_empty or box.width < 12.0 or box.height < 12.0:
                box = pymupdf.Rect(pr)
        else:
            box = pymupdf.Rect(24.0, 24.0, max(60.0, float(pr.width) - 24.0), max(60.0, float(pr.height) - 24.0))

        raw_lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
        if not raw_lines:
            return 0

        # Satır sayısına göre hedef kutu yüksekliğine rahat sığacak font boyutu seç
        est_lines = max(1, len(raw_lines))
        fs = max(7.0, min(14.0, (box.height * 0.85) / (est_lines * 1.35)))
        max_w = max(40.0, float(box.width) - 8.0)

        wrapped_lines: list[str] = []
        for ln in raw_lines:
            words = ln.split()
            cur = ""
            for w in words:
                cand = f"{cur} {w}".strip() if cur else w
                try:
                    w_len = font_obj.text_length(cand, fontsize=fs)
                except Exception:
                    w_len = len(cand) * fs * 0.55
                if cur and w_len > max_w:
                    wrapped_lines.append(cur)
                    cur = w
                else:
                    cur = cand
            if cur:
                wrapped_lines.append(cur)

        if not wrapped_lines:
            return 0

        line_h = min((box.height - 6.0) / max(1, len(wrapped_lines)), fs * 1.38)
        fs = max(5.0, min(fs, line_h * 0.82))
        tw = pymupdf.TextWriter(page.rect)

        cur_y = float(box.y0) + fs + 2.0
        for wln in wrapped_lines:
            if cur_y > float(box.y1) - 1.0:
                cur_y = float(box.y1) - 1.0
            try:
                tw.append((float(box.x0) + 3.0, cur_y), wln, font=font_obj, fontsize=fs)
                word_count += len(wln.split())
            except Exception:
                pass
            cur_y += line_h

        if word_count > 0:
            tw.write_text(page, render_mode=3)

    return word_count
