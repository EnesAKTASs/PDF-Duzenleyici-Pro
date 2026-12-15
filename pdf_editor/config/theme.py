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

COLORS = {
    "bg_main": "#FBF7F2",
    "bg_card": "#F4EFE7",
    "bg_surface": "#FFFDF9",
    "border": "#E4DBD0",
    "text_main": "#3D332C",
    "text_muted": "#7D7166",
    "tab_bg": "#E7DDD0",
    "tab_selected": "#F4C7B8",
    "tab_hover": "#DDD0C0",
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
    "sand_bg": "#EAE2D6",
    "sand_hover": "#DDD2C2",
    "sand_border": "#D5C9B8",
    "sand_text": "#473E37",
    "list_item": "#FFFDF9",
    "list_item_hover": "#F3ECE2",
    "list_selected": "#F6DDD3",
    "list_selected_hover": "#EFCFBE",
}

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
        "canvas_bg": "#F4EFE7",
        "border_outline": "#CFC6BA",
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
]
