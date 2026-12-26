"""Uygulama genelinde paylaşılan renk paleti, tema ve eşleme sabitleri."""

import os
import sys

FONT_FAMILY = "Segoe UI"


def get_resource_path(rel_path: str) -> str:
    """Uzaktan güncelleme katmanı, normal Python ve PyInstaller (.exe) için varlık dosya yolunu çözer."""
    overlay_dir = os.environ.get("PDFPRO_OVERLAY_DIR", "").strip()
    if overlay_dir:
        cand = os.path.join(overlay_dir, rel_path)
        if os.path.exists(cand):
            return cand
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(base_dir, rel_path)

TAB_GRID_TITLE = "  Görsel Sayfa Düzenle  "
TAB_MERGE_TITLE = "  PDF Birleştir  "
TAB_COMPRESS_TITLE = "  PDF Küçült  "
TAB_CONVERT_TITLE = "  Dönüştürücü  "
TAB_WATERMARK_TITLE = "  Filigran Ekle  "
TAB_SECURITY_TITLE = "  Şifrele / Kaldır  "

COLORS = {
    "bg_main": "#FCFCFB",
    "bg_card": "#F7F6F4",
    "bg_surface": "#FFFFFF",
    "border": "#E2DFDA",
    "text_main": "#2F2A26",
    "text_muted": "#6E675F",
    "tab_bg": "#F2F1EE",
    "tab_selected": "#F4C7B8",
    "tab_hover": "#E6E4DF",
    "peach_bg": "#F4C7B8",
    "peach_hover": "#EAB3A1",
    "peach_border": "#E2AC9A",
    "peach_text": "#4A2E25",
    "peach_accent": "#D9826C",
    "sage_bg": "#B8D8BE",
    "sage_hover": "#A3CBA9",
    "sage_border": "#9AC2A0",
    "sage_text": "#253B29",
    "rose_bg": "#EEB8B8",
    "rose_hover": "#E3A1A1",
    "rose_border": "#DA9B9B",
    "rose_text": "#4E2525",
    "honey_bg": "#F3D9A4",
    "honey_hover": "#E8C889",
    "honey_border": "#DDBB78",
    "honey_text": "#4A391C",
    "sand_bg": "#F0EEE9",
    "sand_hover": "#E4E1DA",
    "sand_border": "#D6D3CB",
    "sand_text": "#403933",
    "list_item": "#FFFFFF",
    "list_item_hover": "#F5F4F1",
    "list_selected": "#F6DDD3",
    "list_selected_hover": "#EFCFBE",
    "ribbon_header_bg": "#F7F6F4",
    "ribbon_tab_row_bg": "#EFEFED",
    "ribbon_body_bg": "#FFFFFF",
    "ribbon_tab_hover": "#E6E4DF",
    "ribbon_tab_active_bg": "#FFFFFF",
    "ribbon_tab_active_text": "#C2410C",
    "ribbon_tab_inactive_text": "#334155",
    "ribbon_accent": "#EA580C",
    "ribbon_group_title": "#646970",
    "ribbon_sep": "#BCB8AF",
    "input_bg": "#FFFFFF",
    "canvas_bg": "#F7F6F4",
    "canvas_border": "#D4D1CA",
    "credit_text": "#A8A29E",
    "find_bg": "#FFFFFF",
    "find_border": "#D6CFC4",
    "find_text": "#475569",
    "tools_bg": "#EDE9FE",
    "tools_hover": "#DDD6FE",
    "tools_border": "#C4B5FD",
    "tools_text": "#5B21B6",
    "update_btn_bg": "#ECFDF5",
    "update_btn_hover": "#D1FAE5",
    "update_btn_border": "#A7F3D0",
    "update_btn_text": "#065F46",
}

UI_THEMES = {
    "cream": {
        "label": "Klasik Sıcak",
        "ctk_mode": "Light",
        "reading_theme": "normal",
        "palette": dict(COLORS),
    },
    "white": {
        "label": "Tam Beyaz",
        "ctk_mode": "Light",
        "reading_theme": "normal",
        "palette": {
            "bg_main": "#FFFFFF",
            "bg_card": "#F8FAFC",
            "bg_surface": "#FFFFFF",
            "border": "#E2E8F0",
            "text_main": "#0F172A",
            "text_muted": "#475569",
            "tab_bg": "#F1F5F9",
            "tab_selected": "#FFEAD5",
            "tab_hover": "#E2E8F0",
            "peach_bg": "#FFEDD5",
            "peach_hover": "#FED7AA",
            "peach_border": "#FDBA74",
            "peach_text": "#9A3412",
            "peach_accent": "#EA580C",
            "sage_bg": "#DCFCE7",
            "sage_hover": "#BBF7D0",
            "sage_border": "#86EFAC",
            "sage_text": "#166534",
            "rose_bg": "#FEE2E2",
            "rose_hover": "#FECACA",
            "rose_border": "#FCA5A5",
            "rose_text": "#991B1B",
            "honey_bg": "#FEF3C7",
            "honey_hover": "#FDE68A",
            "honey_border": "#FCD34D",
            "honey_text": "#92400E",
            "sand_bg": "#F1F5F9",
            "sand_hover": "#E2E8F0",
            "sand_border": "#CBD5E1",
            "sand_text": "#1E293B",
            "list_item": "#FFFFFF",
            "list_item_hover": "#F8FAFC",
            "list_selected": "#FFF7ED",
            "list_selected_hover": "#FFEDD5",
            "ribbon_header_bg": "#F8FAFC",
            "ribbon_tab_row_bg": "#F1F5F9",
            "ribbon_body_bg": "#FFFFFF",
            "ribbon_tab_hover": "#E2E8F0",
            "ribbon_tab_active_bg": "#FFFFFF",
            "ribbon_tab_active_text": "#C2410C",
            "ribbon_tab_inactive_text": "#1E293B",
            "ribbon_accent": "#EA580C",
            "ribbon_group_title": "#64748B",
            "ribbon_sep": "#CBD5E1",
            "input_bg": "#FFFFFF",
            "canvas_bg": "#E2E8F0",
            "canvas_border": "#CBD5E1",
            "credit_text": "#94A3B8",
            "find_bg": "#FFFFFF",
            "find_border": "#CBD5E1",
            "find_text": "#334155",
            "tools_bg": "#F3E8FF",
            "tools_hover": "#E9D5FF",
            "tools_border": "#D8B4FE",
            "tools_text": "#6B21A8",
            "update_btn_bg": "#ECFDF5",
            "update_btn_hover": "#D1FAE5",
            "update_btn_border": "#A7F3D0",
            "update_btn_text": "#065F46",
        },
    },
    "dark": {
        "label": "Tam Koyu",
        "ctk_mode": "Dark",
        "reading_theme": "dark",
        "palette": {
            "bg_main": "#0F172A",
            "bg_card": "#1E293B",
            "bg_surface": "#162032",
            "border": "#334155",
            "text_main": "#F1F5F9",
            "text_muted": "#94A3B8",
            "tab_bg": "#1E293B",
            "tab_selected": "#7C2D12",
            "tab_hover": "#334155",
            "peach_bg": "#7C2D12",
            "peach_hover": "#9A3412",
            "peach_border": "#EA580C",
            "peach_text": "#FFEDD5",
            "peach_accent": "#FB923C",
            "sage_bg": "#064E3B",
            "sage_hover": "#065F46",
            "sage_border": "#10B981",
            "sage_text": "#D1FAE5",
            "rose_bg": "#7F1D1D",
            "rose_hover": "#991B1B",
            "rose_border": "#EF4444",
            "rose_text": "#FEE2E2",
            "honey_bg": "#78350F",
            "honey_hover": "#92400E",
            "honey_border": "#F59E0B",
            "honey_text": "#FEF3C7",
            "sand_bg": "#1E293B",
            "sand_hover": "#334155",
            "sand_border": "#475569",
            "sand_text": "#E2E8F0",
            "list_item": "#162032",
            "list_item_hover": "#243249",
            "list_selected": "#3D261D",
            "list_selected_hover": "#543225",
            "ribbon_header_bg": "#0B1120",
            "ribbon_tab_row_bg": "#111827",
            "ribbon_body_bg": "#162032",
            "ribbon_tab_hover": "#263349",
            "ribbon_tab_active_bg": "#162032",
            "ribbon_tab_active_text": "#FDBA74",
            "ribbon_tab_inactive_text": "#CBD5E1",
            "ribbon_accent": "#F97316",
            "ribbon_group_title": "#94A3B8",
            "ribbon_sep": "#334155",
            "input_bg": "#0F172A",
            "canvas_bg": "#181A1F",
            "canvas_border": "#383D47",
            "credit_text": "#64748B",
            "find_bg": "#1E293B",
            "find_border": "#475569",
            "find_text": "#E2E8F0",
            "tools_bg": "#3B0764",
            "tools_hover": "#581C87",
            "tools_border": "#7E22CE",
            "tools_text": "#E9D5FF",
            "update_btn_bg": "#064E3B",
            "update_btn_hover": "#065F46",
            "update_btn_border": "#10B981",
            "update_btn_text": "#A7F3D0",
        },
    },
}


def apply_ui_palette(theme_key: str) -> str:
    """Global COLORS sözlüğünü seçilen arayüz temasıyla (cream / white / dark) yerinde günceller."""
    key = theme_key if theme_key in UI_THEMES else "cream"
    COLORS.update(UI_THEMES[key]["palette"])
    return key

STICKY_THEMES = {
    "yellow": {
        "name": "Sarı",
        "rgb": (0.96, 0.65, 0.05),
        "hex": "#F59E0B",
        "bg": "#FEF9C3",
        "header": "#FDE68A",
        "border": "#D97706",
    },
    "pink": {
        "name": "Mercan",
        "rgb": (0.93, 0.27, 0.27),
        "hex": "#EF4444",
        "bg": "#FEE2E2",
        "header": "#FECACA",
        "border": "#DC2626",
    },
    "green": {
        "name": "Yeşil",
        "rgb": (0.06, 0.72, 0.50),
        "hex": "#10B981",
        "bg": "#D1FAE5",
        "header": "#A7F3D0",
        "border": "#059669",
    },
    "blue": {
        "name": "Mavi",
        "rgb": (0.23, 0.51, 0.96),
        "hex": "#3B82F6",
        "bg": "#DBEAFE",
        "header": "#BFDBFE",
        "border": "#2563EB",
    },
    "purple": {
        "name": "Mor",
        "rgb": (0.55, 0.36, 0.96),
        "hex": "#8B5CF6",
        "bg": "#EDE9FE",
        "header": "#DDD6FE",
        "border": "#7C3AED",
    },
}

FREETEXT_COLORS = [
    ("#1E1E1E", "Siyah"),
    ("#DC2626", "Kırmızı"),
    ("#2563EB", "Mavi"),
    ("#15803D", "Yeşil"),
    ("#EA580C", "Turuncu"),
]

FREETEXT_FONT_MAP = {
    "Modern (Sans)": ("Segoe UI", "sans-serif"),
    "Klasik (Serif)": ("Times New Roman", "serif"),
    "Daktilo (Mono)": ("Consolas", "monospace"),
}

# Doğrudan PDF metin düzenleme için Windows TTF eşlemesi:
# görünen_ad -> (regular, bold, italic, bold_italic, css_fallback, tk_family)
INLINE_EDIT_FONT_SPECS = {
    "Arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "sans-serif", "Arial"),
    "Calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf", "sans-serif", "Calibri"),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf", "sans-serif", "Segoe UI"),
    "Verdana": ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf", "sans-serif", "Verdana"),
    "Tahoma": ("tahoma.ttf", "tahomabd.ttf", "tahoma.ttf", "tahomabd.ttf", "sans-serif", "Tahoma"),
    "Times New Roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf", "serif", "Times New Roman"),
    "Georgia": ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf", "serif", "Georgia"),
    "Cambria": ("cambria.ttc", "cambriab.ttf", "cambriai.ttf", "cambriaz.ttf", "serif", "Cambria"),
    "Consolas": ("consola.ttf", "consolab.ttf", "consolai.ttf", "consolaz.ttf", "monospace", "Consolas"),
    "Courier New": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf", "monospace", "Courier New"),
}

INLINE_EDIT_FONT_CHOICES = list(INLINE_EDIT_FONT_SPECS.keys())

TURKISH_FIX_PAIRS = {
    ("\u00b8", "s"): "ş", ("\u00b8", "S"): "Ş",
    ("\u00b8", "c"): "ç", ("\u00b8", "C"): "Ç",
    ("\u02db", "s"): "ş", ("\u02db", "S"): "Ş",
    ("\u02db", "c"): "ç", ("\u02db", "C"): "Ç",
    ("\u02d8", "g"): "ğ", ("\u02d8", "G"): "Ğ",
    ("\u00a8", "o"): "ö", ("\u00a8", "O"): "Ö",
    ("\u00a8", "u"): "ü", ("\u00a8", "U"): "Ü",
    ("\u02d9", "I"): "İ", ("\u02d9", "i"): "i",
    ("s", "\u00b8"): "ş", ("S", "\u00b8"): "Ş",
    ("c", "\u00b8"): "ç", ("C", "\u00b8"): "Ç",
    ("g", "\u02d8"): "ğ", ("G", "\u02d8"): "Ğ",
    ("o", "\u00a8"): "ö", ("O", "\u00a8"): "Ö",
    ("u", "\u00a8"): "ü", ("U", "\u00a8"): "Ü",
    ("I", "\u02d9"): "İ",
}

COMPRESS_PRESETS = {
    "low": (180, 150, 80),
    "medium": (120, 100, 60),
    "high": (75, 60, 35),
}

WATERMARK_COLOR_MAP = {
    "Gri": (0.5, 0.5, 0.5),
    "Kırmızı": (0.8, 0.2, 0.2),
    "Mavi": (0.2, 0.3, 0.8),
    "Siyah": (0.1, 0.1, 0.1),
}

# (font_family_key, style_label) -> (pymupdf_base14_name, windows_ttf_filename)
WATERMARK_FONT_MAP = {
    ("Helvetica", "Normal"): ("helv", "arial.ttf"),
    ("Helvetica", "Kalın (Bold)"): ("hebo", "arialbd.ttf"),
    ("Helvetica", "İtalik"): ("heit", "ariali.ttf"),
    ("Helvetica", "Kalın İtalik"): ("hebi", "arialbi.ttf"),
    ("Times", "Normal"): ("tiro", "times.ttf"),
    ("Times", "Kalın (Bold)"): ("tibo", "timesbd.ttf"),
    ("Times", "İtalik"): ("tiit", "timesi.ttf"),
    ("Times", "Kalın İtalik"): ("tibi", "timesbi.ttf"),
    ("Courier", "Normal"): ("cour", "cour.ttf"),
    ("Courier", "Kalın (Bold)"): ("cobo", "courbd.ttf"),
    ("Courier", "İtalik"): ("coit", "couri.ttf"),
    ("Courier", "Kalın İtalik"): ("cobi", "courbi.ttf"),
}

PEN_DEFAULT_COLOR = "#DC2626"

PEN_COLORS = [
    ("#1E1E1E", "Siyah"),
    ("#DC2626", "Kırmızı"),
    ("#2563EB", "Mavi"),
    ("#16A34A", "Yeşil"),
    ("#EA580C", "Turuncu"),
    ("#7C3AED", "Mor"),
    ("#EAB308", "Sarı"),
    ("#EC4899", "Pembe"),
]

# Kalem uç tipleri: (dahili_anahtar, kısa_etiket, ipucu_etiketi)
PEN_NIB_SPECS = [
    ("round", "Normal", "Normal Kalem (Yuvarlak Uç)"),
    ("highlighter", "Fosforlu", "Fosforlu İşaretleme Kalemi (Yarı Saydam)"),
    ("dashed", "Kesikli", "Kesik Çizgili Kalem"),
    ("dotted", "Noktalı", "Nokta Çizgili Kalem"),
    ("calligraphy", "Kaligrafi", "Kaligrafi Kalemi (45° Eğik Uç)"),
]

PEN_NIB_TYPES = {tooltip: key for key, _, tooltip in PEN_NIB_SPECS}

PEN_THICKNESS_PRESETS = [
    (2, "İnce (2 pt)"),
    (4, "Orta (4 pt)"),
    (8, "Kalın (8 pt)"),
    (14, "Çok Kalın (14 pt)"),
]

# Çok renkli metin vurgulama paleti: (anahtar, ad, pdf_rgb, chip_bg, chip_hover)
HIGHLIGHT_COLOR_PRESETS = [
    ("yellow", "Sarı Fosfor", (1.0, 0.92, 0.25), "#FEF08A", "#FDE047"),
    ("green", "Yeşil Fosfor", (0.50, 0.92, 0.56), "#BBF7D0", "#86EFAC"),
    ("pink", "Pembe Fosfor", (0.98, 0.66, 0.80), "#FBCFE8", "#F9A8D4"),
    ("blue", "Mavi Fosfor", (0.58, 0.80, 0.99), "#BFDBFE", "#93C5FD"),
]

READING_THEMES = {
    "normal": {
        "label": "Normal",
        "btn_text": "☀ Normal",
        "canvas_bg": "#F7F6F4",
        "border_outline": "#D4D1CA",
        "sel_rgba": (59, 130, 246, 75),
    },
    "sepia": {
        "label": "Sepya",
        "btn_text": "📜 Sepya",
        "canvas_bg": "#E6D9C3",
        "border_outline": "#BFA98A",
        "sel_rgba": (180, 83, 9, 65),
    },
    "dark": {
        "label": "Koyu",
        "btn_text": "🌙 Koyu",
        "canvas_bg": "#181A1F",
        "border_outline": "#383D47",
        "sel_rgba": (96, 165, 250, 95),
    },
}

SHAPE_DEFAULT_COLOR = "#2563EB"

# Geometrik şekil ve ok çeşitleri: (anahtar, kısa_etiket, ipucu)
SHAPE_TOOL_SPECS = [
    ("rect", "Dikdörtgen", "Dikdörtgen çiz (Kare için Shift basılı tut)"),
    ("ellipse", "Elips", "Elips veya daire çiz (Tam daire için Shift basılı tut)"),
    ("line", "Çizgi", "Düz çizgi çiz (45° açı hizalama için Shift basılı tut)"),
    ("arrow_open", "Açık Ok", "Tek yönlü açık uçlu ok çiz"),
    ("arrow_closed", "Dolgulu Ok", "Tek yönlü dolgulu üçgen başlı ok çiz"),
    ("arrow_double", "Çift Ok", "Çift yönlü ok (↔) çiz"),
]

SHAPE_THICKNESS_PRESETS = [
    (2, "İnce (2 pt)"),
    (4, "Orta (4 pt)"),
    (8, "Kalın (8 pt)"),
]

OFFICE_STAMP_PRESETS = [
    ("approved", "ONAYLANDI", "#15803D", "Yeşil resmî onay damgası"),
    ("draft", "TASLAK", "#D97706", "Turuncu taslak damgası"),
    ("confidential", "GİZLİ", "#DC2626", "Kırmızı gizli belge damgası"),
    ("copy", "KOPYA", "#2563EB", "Mavi kopya damgası"),
    ("reviewed", "İNCELENDİ", "#7C3AED", "Mor inceleme damgası"),
    ("urgent", "ACİL", "#BE123C", "Acil işlem damgası"),
    ("paid", "ÖDENDİ", "#0F766E", "Turkuaz ödendi damgası"),
]

RIBBON_TAB_SPECS = [
    ("home", "Giriş"),
    ("comment", "Yorum & Not"),
    ("forms", "Form & İmza"),
    ("draw", "Çizim & Şekil"),
    ("view", "Görünüm"),
    ("ai", "Yapay Zekâ"),
]
