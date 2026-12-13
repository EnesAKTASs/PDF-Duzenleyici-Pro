"""Optimize edilmiş sayfa metin indeksleme, koordinat projeksiyonu ve metin seçim motoru."""

import pymupdf


def extract_raw_page_text(page: pymupdf.Page) -> tuple[list[tuple], list[tuple]]:
    """
    Sayfadaki ham karakter kutularını ve satır sınırlarını bir kez çıkarır.
    Döndürülen koordinatlar sayfanın ham (döndürülmemiş) PDF uzayındadır.
    """
    raw = page.get_text("rawdict", flags=0)
    raw_chars: list[tuple[float, float, float, float, str, int]] = []
    line_spans: list[tuple[int, int, int]] = []
    line_counter = 0

    for block in raw.get("blocks", ()):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", ()):
            line_start = len(raw_chars)
            for span in line.get("spans", ()):
                for ch_info in span.get("chars", ()):
                    ch = ch_info.get("c", "")
                    bbox = ch_info.get("bbox")
                    if not bbox or not ch:
                        continue
                    bx0, by0, bx1, by1 = bbox
                    raw_chars.append((bx0, by0, bx1, by1, ch, line_counter))
            line_end = len(raw_chars) - 1
            if line_end >= line_start:
                line_spans.append((line_counter, line_start, line_end))
                line_counter += 1

    return raw_chars, line_spans


def project_page_text(
    raw_text_data: tuple[list[tuple], list[tuple]],
    full_mat: pymupdf.Matrix,
    page_x: int,
    page_y: int,
) -> tuple[list[tuple], list[tuple]]:
    """
    Önbellekteki ham karakter koordinatlarını pymupdf.Rect nesnesi oluşturmadan
    hızlı afin matris aritmetiğiyle tuval piksel koordinatlarına dönüştürür.
    """
    raw_chars, line_spans = raw_text_data
    a, b, c, d, e, f = full_mat.a, full_mat.b, full_mat.c, full_mat.d, full_mat.e, full_mat.f
    tx = e + page_x
    ty = f + page_y

    chars: list[tuple[float, float, float, float, str, int]] = []
    lines_meta: list[tuple[int, float, float, int, int]] = []

    if b == 0.0 and c == 0.0 and a >= 0.0 and d >= 0.0:
        for bx0, by0, bx1, by1, ch, line_id in raw_chars:
            chars.append((bx0 * a + tx, by0 * d + ty, bx1 * a + tx, by1 * d + ty, ch, line_id))
    else:
        for bx0, by0, bx1, by1, ch, line_id in raw_chars:
            ax0, ax1 = a * bx0, a * bx1
            cy0, cy1 = c * by0, c * by1
            bx_0, bx_1 = b * bx0, b * bx1
            dy0, dy1 = d * by0, d * by1
            px0 = (ax0 if ax0 < ax1 else ax1) + (cy0 if cy0 < cy1 else cy1) + tx
            px1 = (ax1 if ax1 > ax0 else ax0) + (cy1 if cy1 > cy0 else cy0) + tx
            py0 = (bx_0 if bx_0 < bx_1 else bx_1) + (dy0 if dy0 < dy1 else dy1) + ty
            py1 = (bx_1 if bx_1 > bx_0 else bx_0) + (dy1 if dy1 > dy0 else dy0) + ty
            chars.append((px0, py0, px1, py1, ch, line_id))

    for line_id, line_start, line_end in line_spans:
        min_lx0 = float("inf")
        min_ly0 = float("inf")
        max_lx1 = float("-inf")
        max_ly1 = float("-inf")
        for idx in range(line_start, line_end + 1):
            cx0, cy0, cx1, cy1, _, _ = chars[idx]
            if cx0 < min_lx0:
                min_lx0 = cx0
            if cy0 < min_ly0:
                min_ly0 = cy0
            if cx1 > max_lx1:
                max_lx1 = cx1
            if cy1 > max_ly1:
                max_ly1 = cy1
        lines_meta.append((line_id, min_ly0, max_ly1, line_start, line_end, min_lx0, max_lx1))

    return chars, lines_meta


def offset_projected_text(
    base_chars: list[tuple],
    base_lines: list[tuple],
    dx: float,
    dy: float,
) -> tuple[list[tuple], list[tuple]]:
    """(0, 0) noktasında önbelleğe alınmış projeksiyon verisini hızlıca (dx, dy) kadar kaydırır."""
    if dx == 0.0 and dy == 0.0:
        return base_chars, base_lines
    shifted_chars = [
        (cx0 + dx, cy0 + dy, cx1 + dx, cy1 + dy, ch, lid)
        for cx0, cy0, cx1, cy1, ch, lid in base_chars
    ]
    shifted_lines = [
        (lid, ly0 + dy, ly1 + dy, s_idx, e_idx, lx0 + dx, lx1 + dx)
        for lid, ly0, ly1, s_idx, e_idx, lx0, lx1 in base_lines
    ]
    return shifted_chars, shifted_lines


def find_nearest_char(page_entry: dict, cx: float, cy: float) -> int | None:
    """Tuval üzerindeki (cx, cy) noktasına en yakın karakter indeksini döndürür."""
    lines = page_entry["lines"]
    chars = page_entry["chars"]
    if not lines or not chars:
        return None

    best_line = None
    best_dist_sq = float("inf")
    for line_info in lines:
        _, ly0, ly1, s_idx, e_idx = line_info[:5]
        lx0 = line_info[5] if len(line_info) > 5 else min(chars[s_idx][0], chars[e_idx][0])
        lx1 = line_info[6] if len(line_info) > 6 else max(chars[s_idx][2], chars[e_idx][2])

        dx = 0.0 if (lx0 - 8.0 <= cx <= lx1 + 8.0) else (lx0 - cx if cx < lx0 else cx - lx1)
        dy = 0.0 if (ly0 - 4.0 <= cy <= ly1 + 4.0) else (ly0 - cy if cy < ly0 else cy - ly1)
        dist_sq = dx * dx + dy * dy
        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best_line = (s_idx, e_idx)
            if dist_sq == 0.0:
                break

    if best_line is None:
        return None

    s_idx, e_idx = best_line
    best_c = s_idx
    best_d = float("inf")
    for idx in range(s_idx, e_idx + 1):
        c0, c1, c2, c3 = chars[idx][:4]
        mid_x = (c0 + c2) * 0.5
        mid_y = (c1 + c3) * 0.5
        d = (cx - mid_x) ** 2 + (cy - mid_y) ** 2
        if d < best_d:
            best_d = d
            best_c = idx
    return best_c


def build_line_selection_rects(chars: list[tuple], lo: int, hi: int) -> list[tuple[float, float, float, float]]:
    """Seçili karakter aralığını satır bazlı birleştirilmiş dikdörtgenlere dönüştürür."""
    line_rects: list[tuple[float, float, float, float]] = []
    cur_line = None
    rx0 = ry0 = rx1 = ry1 = 0.0

    for idx in range(lo, hi + 1):
        cx0, cy0, cx1, cy1, _, line_id = chars[idx]
        if line_id != cur_line:
            if cur_line is not None:
                line_rects.append((rx0, ry0, rx1, ry1))
            cur_line = line_id
            rx0, ry0, rx1, ry1 = cx0, cy0, cx1, cy1
        else:
            if cx0 < rx0:
                rx0 = cx0
            if cy0 < ry0:
                ry0 = cy0
            if cx1 > rx1:
                rx1 = cx1
            if cy1 > ry1:
                ry1 = cy1

    if cur_line is not None:
        line_rects.append((rx0, ry0, rx1, ry1))
    return line_rects


def _has_word_gap(ch_a: tuple, ch_b: tuple, factor: float = 0.25) -> bool:
    """İki komşu karakter kutusu arasında kelime boşluğu olup olmadığını kontrol eder (tüm yönlerde)."""
    ax0, ay0, ax1, ay1 = ch_a[:4]
    bx0, by0, bx1, by1 = ch_b[:4]
    gap_x = max(0.0, bx0 - ax1, ax0 - bx1)
    gap_y = max(0.0, by0 - ay1, ay0 - by1)
    char_dim = max(min(ax1 - ax0, ay1 - ay0), min(bx1 - bx0, by1 - by0), 6.0)
    return max(gap_x, gap_y) > char_dim * factor


def extract_selected_string(chars: list[tuple], lo: int, hi: int) -> str:
    """Seçili karakter aralığından satır ve boşlukları koruyarak metin üretir."""
    parts: list[str] = []
    prev_char = None

    for idx in range(lo, hi + 1):
        cur_char = chars[idx]
        ch = cur_char[4]
        if prev_char is not None:
            if cur_char[5] != prev_char[5]:
                parts.append("\n")
            elif _has_word_gap(prev_char, cur_char, factor=0.22):
                if not (parts and parts[-1].endswith(" ")) and ch != " ":
                    parts.append(" ")
        parts.append(ch)
        prev_char = cur_char

    return "".join(parts).strip()


_EDGE_PUNCT = ".,;:!?()[]{}<>\"'“”‘’«»"


def find_word_bounds(chars: list[tuple], c_idx: int, trim_punct: bool = True) -> tuple[int, int]:
    """Verilen karakter indeksini içeren kelimenin (lo, hi) sınırlarını döndürür."""
    target_line = chars[c_idx][5]
    lo = hi = c_idx
    while lo > 0 and chars[lo - 1][5] == target_line and not chars[lo - 1][4].isspace():
        if _has_word_gap(chars[lo - 1], chars[lo]):
            break
        lo -= 1
    while hi < len(chars) - 1 and chars[hi + 1][5] == target_line and not chars[hi + 1][4].isspace():
        if _has_word_gap(chars[hi], chars[hi + 1]):
            break
        hi += 1
    if trim_punct:
        while lo < hi and chars[lo][4] in _EDGE_PUNCT:
            lo += 1
        while hi > lo and chars[hi][4] in _EDGE_PUNCT:
            hi -= 1
    return lo, hi


def compute_selection_spans(
    p0: int,
    c0: int,
    p1: int,
    c1: int,
    char_count_fn,
) -> list[tuple[int, int, int]]:
    """
    İki (sayfa_indeksi, karakter_indeksi) noktası arasındaki tüm sayfa dilimlerini
    sıralı [(page_idx, lo, hi), ...] listesi olarak hesaplar (sayfalar arası seçim).
    """
    (a_p, a_c), (b_p, b_c) = sorted(((int(p0), int(c0)), (int(p1), int(c1))))
    if a_p == b_p:
        n = int(char_count_fn(a_p))
        if n <= 0:
            return []
        lo = max(0, min(a_c, n - 1))
        hi = max(lo, min(b_c, n - 1))
        return [(a_p, lo, hi)]

    spans: list[tuple[int, int, int]] = []
    for p in range(a_p, b_p + 1):
        n = int(char_count_fn(p))
        if n <= 0:
            continue
        lo = max(0, min(a_c, n - 1)) if p == a_p else 0
        hi = max(0, min(b_c, n - 1)) if p == b_p else (n - 1)
        if lo <= hi:
            spans.append((p, lo, hi))
    return spans
