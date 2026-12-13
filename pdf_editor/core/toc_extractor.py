"""PDF İçindekiler (TOC) çıkarıcı: yerleşik yer imleri, dahili bağlantılar ve tipografik başlık tespiti."""

from collections import Counter
import re
import pymupdf

_NUMBERED_HEADING_RE = re.compile(
    r"^(?:(?:\d+(?:\.\d+){0,3})|(?:[IVXLC]{1,6}))[\.\)]\s+\S"
)
_KEYWORD_HEADING_RE = re.compile(
    r"^(?:BÖLÜM|Bölüm|CHAPTER|Chapter|KISIM|Kısım|PART|Part|ÜNİTE|Ünite|"
    r"GİRİŞ|Giriş|SONUÇ|Sonuç|ÖZET|Özet|KAYNAKÇA|Kaynakça|EKLER|Ekler)\b"
)
_TRAILING_LEADER_RE = re.compile(r"(?:[._·•\-]\s*|\s{2,})\d{1,4}$")


def _clean_title(text: str) -> str:
    return " ".join(str(text or "").replace("\x00", " ").split())


def _extract_outline_toc(doc: pymupdf.Document) -> list[tuple[int, str, int]]:
    """PDF'in yerleşik bookmark / outline ağacını çıkarır."""
    page_count = doc.page_count
    if page_count <= 0:
        return []

    raw_toc = doc.get_toc(simple=False) or []
    entries: list[tuple[int, str, int]] = []
    for item in raw_toc:
        if len(item) < 3:
            continue
        lvl = max(1, int(item[0] or 1))
        title = _clean_title(item[1]) or "Bölüm"
        page_num = item[2]
        dest = item[3] if len(item) >= 4 and isinstance(item[3], dict) else {}

        page_idx: int | None = None
        if isinstance(page_num, int) and 1 <= page_num <= page_count:
            page_idx = page_num - 1
        elif isinstance(dest.get("page"), int) and 0 <= dest["page"] < page_count:
            page_idx = int(dest["page"])

        if page_idx is not None:
            entries.append((lvl, title, page_idx))
    return entries


def _extract_link_toc(doc: pymupdf.Document, max_toc_pages: int = 15) -> list[tuple[int, str, int]]:
    """Yerleşik yer imi yoksa ilk sayfalardaki dahili İçindekiler bağlantılarından başlıkları çıkarır."""
    page_count = doc.page_count
    scan_pages = min(page_count, max_toc_pages)
    raw_items: list[tuple[float, str, int]] = []
    seen: set[tuple[str, int]] = set()

    for p_idx in range(scan_pages):
        page = doc[p_idx]
        try:
            links = page.get_links()
        except Exception:
            continue

        goto_links = [
            lnk for lnk in links
            if lnk.get("kind") == pymupdf.LINK_GOTO
            and isinstance(lnk.get("page"), int)
            and 0 <= lnk["page"] < page_count
            and lnk.get("from") is not None
        ]
        if not goto_links:
            continue

        # Y konumuna göre yukarıdan aşağı sırala
        goto_links.sort(key=lambda lnk: (round(lnk["from"].y0, 1), round(lnk["from"].x0, 1)))
        for lnk in goto_links:
            rect = pymupdf.Rect(lnk["from"]) + (-2, -1, 2, 1)
            raw_line = re.sub(r"[\r\n\t\x00]+", " ", str(page.get_textbox(rect) or "")).strip()
            if not raw_line:
                continue
            target = int(lnk["page"])
            stripped, leader_hits = _TRAILING_LEADER_RE.subn("", raw_line)
            if leader_hits == 0:
                stripped = re.sub(rf"\s+{target + 1}$", "", stripped)
            cleaned = _clean_title(stripped.strip(" .·•-"))
            if len(cleaned) < 2 or not any(ch.isalpha() for ch in cleaned):
                continue
            sig = (cleaned.lower(), target)
            if sig in seen:
                continue
            seen.add(sig)
            raw_items.append((float(lnk["from"].x0), cleaned[:110], target))

    if len(raw_items) < 3:
        return []

    min_x = min(item[0] for item in raw_items)
    entries: list[tuple[int, str, int]] = []
    for x0, title, target in raw_items:
        indent_lvl = 1 + min(2, max(0, int((x0 - min_x + 4.0) // 14.0)))
        entries.append((indent_lvl, title, target))
    return entries


def _extract_typographic_headings(doc: pymupdf.Document, max_scan_pages: int = 150) -> list[tuple[int, str, int]]:
    """Yer imi veya bağlantı yoksa font boyutu ve kalın yazı stilinden otomatik başlık çıkarır."""
    page_count = doc.page_count
    if page_count <= 0:
        return []

    scan_limit = min(page_count, max_scan_pages)
    size_char_counts: Counter[float] = Counter()
    line_records: list[tuple[int, float, float, str, float, bool]] = []
    line_page_presence: dict[str, set[int]] = {}

    for p_idx in range(scan_limit):
        page = doc[p_idx]
        p_h = max(1.0, float(page.rect.height))
        try:
            blocks = page.get_text("dict", flags=0).get("blocks", ())
        except Exception:
            continue

        for blk in blocks:
            if blk.get("type", 0) != 0:
                continue
            for ln in blk.get("lines", ()):
                spans = ln.get("spans", ())
                if not spans:
                    continue
                parts: list[str] = []
                max_sz = 0.0
                bold_chars = 0
                total_chars = 0

                for sp in spans:
                    txt = sp.get("text", "")
                    if not txt:
                        continue
                    sz = float(sp.get("size") or 0.0)
                    non_ws = len(txt.strip())
                    if non_ws > 0 and sz > 0:
                        size_char_counts[round(sz, 1)] += non_ws
                        total_chars += non_ws
                        font_name = str(sp.get("font") or "").lower()
                        is_sp_bold = bool(sp.get("flags", 0) & 16) or any(
                            k in font_name for k in ("bold", "black", "heavy", "demi", "semibold")
                        )
                        if is_sp_bold:
                            bold_chars += non_ws
                    if sz > max_sz:
                        max_sz = sz
                    parts.append(txt)

                clean_line = _clean_title("".join(parts))
                if not clean_line or total_chars <= 0:
                    continue
                bbox = ln.get("bbox", (0.0, 0.0, 0.0, 0.0))
                y0 = float(bbox[1])
                y1 = float(bbox[3])
                # Çok kenardaki üst/alt bilgi alanlarını ayrı takip et
                line_page_presence.setdefault(clean_line.lower(), set()).add(p_idx)
                is_bold = (bold_chars / total_chars) >= 0.75
                line_records.append((p_idx, y0 / p_h, y1 / p_h, clean_line, round(max_sz, 1), is_bold))

    if not size_char_counts or not line_records:
        return []

    body_size = size_char_counts.most_common(1)[0][0]
    candidates: list[tuple[int, str, float]] = []
    seen_per_page: set[tuple[int, str]] = set()

    for p_idx, y0_rel, y1_rel, txt, sz, is_bold in line_records:
        # 3+ sayfada birebir tekrar eden üst/alt başlıkları ele
        if len(line_page_presence.get(txt.lower(), ())) >= 3:
            continue
        if y0_rel < 0.04 or y1_rel > 0.96:
            if not _KEYWORD_HEADING_RE.match(txt) and sz < body_size * 1.25:
                continue
        if not (3 <= len(txt) <= 105):
            continue
        if len(txt.split()) > 14 or txt.endswith((",", ";", ":")):
            if not (sz >= body_size * 1.25 and not txt.endswith((",", ";"))):
                continue
        alpha_cnt = sum(1 for ch in txt if ch.isalpha())
        if alpha_cnt < 2 or "@" in txt or "http://" in txt.lower() or "https://" in txt.lower():
            continue

        is_numbered = bool(_NUMBERED_HEADING_RE.match(txt))
        is_keyword = bool(_KEYWORD_HEADING_RE.match(txt))
        clearly_larger = sz >= max(body_size * 1.18, body_size + 1.5)
        bold_heading = is_bold and sz >= body_size * 0.98 and (
            is_numbered or is_keyword or (len(txt) <= 68 and not txt.endswith("."))
        )

        if not (clearly_larger or bold_heading or (is_keyword and sz >= body_size * 0.95)):
            continue

        key = (p_idx, txt.lower())
        if key in seen_per_page:
            continue
        seen_per_page.add(key)
        candidates.append((p_idx, txt, sz))
        if len(candidates) >= 240:
            break

    if not candidates:
        return []

    distinct_sizes = sorted({c[2] for c in candidates}, reverse=True)
    size_to_lvl: dict[float, int] = {}
    for idx, sz in enumerate(distinct_sizes):
        size_to_lvl[sz] = min(3, idx + 1)

    return [(size_to_lvl[sz], txt, p_idx) for p_idx, txt, sz in candidates]


def extract_document_toc(doc: pymupdf.Document) -> tuple[list[tuple[int, str, int]], str]:
    """
    PDF belgesinden İçindekiler hiyerarşisini çıkarır.
    Dönüş: ([(level_1_based, title, page_idx_0_based), ...], source_kind)
    source_kind: "outline" | "links" | "headings" | "empty"
    """
    if doc is None or doc.page_count <= 0:
        return [], "empty"

    outline = _extract_outline_toc(doc)
    if outline:
        return outline, "outline"

    links_toc = _extract_link_toc(doc)
    if links_toc:
        return links_toc, "links"

    headings = _extract_typographic_headings(doc)
    if headings:
        return headings, "headings"

    return [], "empty"
