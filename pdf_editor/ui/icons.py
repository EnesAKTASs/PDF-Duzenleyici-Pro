"""Programatik vektörel/raster modern araç çubuğu ikon üreticisi."""

import os
import sys
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk


_RESIZED_ICON_PIL_CACHE: dict[str, tuple[Image.Image, int]] | None = None
_ICON_SUPERSAMPLE = 4
_ICON_MASTER_PX = 128


class _SupersampledDraw:
    """64x64 mantıksal ikon koordinatlarını 4x (256x256) süper örneklemeyle çizerek kenar tırtıklarını (aliasing) yok eder."""

    __slots__ = ("_draw", "_s")

    def __init__(self, pil_img: Image.Image, scale: int = _ICON_SUPERSAMPLE):
        self._draw = ImageDraw.Draw(pil_img)
        self._s = scale

    def _xy(self, xy):
        s = self._s
        if not xy:
            return xy
        first = xy[0]
        if isinstance(first, (tuple, list)):
            return [(int(round(float(p[0]) * s)), int(round(float(p[1]) * s))) for p in xy]
        return [int(round(float(v) * s)) for v in xy]

    def _w(self, width: int | float = 1) -> int:
        return max(1, int(round(float(width) * self._s)))

    def line(self, xy, fill=None, width: int = 1, joint=None):
        s_xy = self._xy(xy)
        eff_joint = joint
        if eff_joint is None:
            pts_n = len(s_xy) if (s_xy and isinstance(s_xy[0], tuple)) else (len(s_xy) // 2 if s_xy else 0)
            if pts_n >= 3:
                eff_joint = "curve"
        self._draw.line(s_xy, fill=fill, width=self._w(width if width > 0 else 1), joint=eff_joint)

    def rectangle(self, xy, fill=None, outline=None, width: int = 1):
        self._draw.rectangle(self._xy(xy), fill=fill, outline=outline, width=self._w(width))

    def rounded_rectangle(self, xy, radius: int = 0, fill=None, outline=None, width: int = 1):
        self._draw.rounded_rectangle(
            self._xy(xy),
            radius=int(round(float(radius) * self._s)),
            fill=fill,
            outline=outline,
            width=self._w(width),
        )

    def ellipse(self, xy, fill=None, outline=None, width: int = 1):
        self._draw.ellipse(self._xy(xy), fill=fill, outline=outline, width=self._w(width))

    def arc(self, xy, start: float, end: float, fill=None, width: int = 1):
        self._draw.arc(self._xy(xy), start=start, end=end, fill=fill, width=self._w(width))

    def polygon(self, xy, fill=None, outline=None, width: int = 1):
        self._draw.polygon(self._xy(xy), fill=fill, outline=outline, width=self._w(width))


def create_modern_icons() -> dict[str, ctk.CTkImage]:
    """Uygulama araç çubuğu ve şerit için 4x süper-örneklemeli yüksek-DPI CTkImage ikonlarını üretir."""
    global _RESIZED_ICON_PIL_CACHE
    if _RESIZED_ICON_PIL_CACHE is not None:
        return {
            key: ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(sz, sz))
            for key, (pil_img, sz) in _RESIZED_ICON_PIL_CACHE.items()
        }

    size = 64
    ss_canvas_px = size * _ICON_SUPERSAMPLE

    def _new_icon_canvas() -> tuple[Image.Image, _SupersampledDraw]:
        canvas_im = Image.new("RGBA", (ss_canvas_px, ss_canvas_px), (0, 0, 0, 0))
        return canvas_im, _SupersampledDraw(canvas_im, _ICON_SUPERSAMPLE)

    def _make_master(img: Image.Image) -> Image.Image:
        if img.size == (_ICON_MASTER_PX, _ICON_MASTER_PX):
            return img
        return img.resize((_ICON_MASTER_PX, _ICON_MASTER_PX), Image.Resampling.LANCZOS)

    def to_ctk(img: Image.Image, target_size: int = 20) -> ctk.CTkImage:
        master_pil = _make_master(img)
        return ctk.CTkImage(light_image=master_pil, dark_image=master_pil, size=(target_size, target_size))

    def set_icon(key: str, img: Image.Image, std_size: int = 18, with_large: bool = False):
        # id(img) önbelleklemesi CPython adres geri dönüşümü nedeniyle ikonları birbirine karıştırıyordu;
        # master PIL görselini doğrudan her ikon için bir kez oluşturup küçük ve büyük boyutta paylaş.
        master_pil = _make_master(img)
        icons[key] = to_ctk(master_pil, std_size)
        if with_large:
            icons[f"lg_{key}"] = to_ctk(master_pil, 30)

    icons: dict[str, ctk.CTkImage] = {}

    # Gezinme (Mavi)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 10, 58, 54], radius=10, fill="#DBEAFE", outline="#3B82F6", width=4)
    d.rounded_rectangle([6, 10, 24, 54], fill="#3B82F6", radius=8)
    d.line([32, 22, 50, 22], fill="#3B82F6", width=4)
    d.line([32, 32, 50, 32], fill="#60A5FA", width=4)
    d.line([32, 42, 45, 42], fill="#60A5FA", width=4)
    set_icon("nav", im, 20, with_large=True)

    # PDF Aç (Turuncu)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 12, 30, 30], radius=6, fill="#EA580C")
    d.rounded_rectangle([6, 20, 58, 52], radius=9, fill="#F59E0B", outline="#C2410C", width=3)
    d.rounded_rectangle([14, 28, 50, 46], radius=4, fill="#FEF3C7")
    set_icon("open", im, 20, with_large=True)

    # Not Paneli (Zümrüt Yeşili)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 8, 54, 56], radius=9, fill="#D1FAE5", outline="#10B981", width=4)
    d.rectangle([12, 8, 22, 56], fill="#10B981")
    d.line([28, 22, 46, 22], fill="#059669", width=4)
    d.line([28, 32, 46, 32], fill="#059669", width=4)
    d.line([28, 42, 40, 42], fill="#34D399", width=4)
    set_icon("notes", im, 20, with_large=True)

    # Araçlar (Mor)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 8, 29, 29], radius=6, fill="#8B5CF6")
    d.rounded_rectangle([35, 8, 56, 29], radius=6, fill="#A78BFA")
    d.rounded_rectangle([8, 35, 29, 56], radius=6, fill="#A78BFA")
    d.rounded_rectangle([35, 35, 56, 56], radius=6, fill="#7C3AED")
    set_icon("tools", im, 20, with_large=True)

    # Döndür (Gök Mavisi)
    im, d = _new_icon_canvas()
    d.arc([10, 10, 54, 54], start=35, end=315, fill="#0284C7", width=6)
    d.polygon([(52, 12), (56, 28), (40, 24)], fill="#0284C7")
    set_icon("rotate", im, 18, with_large=True)

    # Tam Ekran
    im, d = _new_icon_canvas()
    c = "#475569"
    d.line([10, 24, 10, 10, 24, 10], fill=c, width=6)
    d.line([40, 10, 54, 10, 54, 24], fill=c, width=6)
    d.line([10, 40, 10, 54, 24, 54], fill=c, width=6)
    d.line([40, 54, 54, 54, 54, 40], fill=c, width=6)
    set_icon("fullscreen", im, 18, with_large=True)

    # Seçim İmleci (Mavi Ok)
    im, d = _new_icon_canvas()
    d.polygon([(16, 8), (16, 52), (28, 40), (38, 56), (45, 52), (35, 36), (50, 36)], fill="#3B82F6", outline="#1D4ED8", width=3)
    set_icon("cursor", im, 18, with_large=True)

    # Metin Kutusu (Camgöbeği [T])
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 56, 54], radius=9, fill="#E0F2FE", outline="#0284C7", width=4)
    d.line([20, 22, 44, 22], fill="#0369A1", width=6)
    d.line([32, 22, 32, 45], fill="#0369A1", width=6)
    set_icon("textbox", im, 18, with_large=True)

    # Yapışkan Not (Altın Sarısı Konuşma/Not Balonu)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 8, 56, 46], radius=10, fill="#FEF3C7", outline="#D97706", width=4)
    d.polygon([(18, 46), (14, 58), (30, 46)], fill="#FEF3C7", outline="#D97706")
    d.line([18, 22, 46, 22], fill="#D97706", width=4)
    d.line([18, 32, 38, 32], fill="#F59E0B", width=4)
    set_icon("sticky", im, 18, with_large=True)

    # Kalem (Modern Şık Çift Tonlu Dolma/Stilus Kalem + Akıcı Mürekkep Çizgisi)
    im, d = _new_icon_canvas()
    # Alt mürekkep izi
    d.line([10, 54, 34, 54], fill="#EA580C", width=5)
    # Gövde (koyu lacivert-arduvaz şık stilus gövde)
    d.polygon([(19, 43), (45, 17), (53, 25), (27, 51)], fill="#334155", outline="#1E293B", width=2)
    # Parlak vurgulu yan şerit + altın halka
    d.line([25, 42, 46, 21], fill="#64748B", width=3)
    d.polygon([(43, 19), (49, 13), (57, 21), (51, 27)], fill="#F97316", outline="#C2410C", width=2)
    d.line([40, 22, 48, 30], fill="#FBBF24", width=4)
    # Uç konisi (altın/şampanya uç + yarık + siyah sivri nokta)
    d.polygon([(11, 52), (19, 41), (29, 51)], fill="#FDE68A", outline="#B45309", width=2)
    d.line([14, 49, 21, 45], fill="#92400E", width=2)
    d.polygon([(9, 55), (14, 47), (17, 50)], fill="#0F172A")
    set_icon("pen", im, 19, with_large=True)

    # Silgi (Pembe Çift Renkli Silgi)
    im, d = _new_icon_canvas()
    d.polygon([(10, 44), (32, 18), (52, 30), (30, 56)], fill="#FBCFE8", outline="#9D174D", width=3)
    d.polygon([(22, 30), (32, 18), (52, 30), (42, 42)], fill="#F472B6", outline="#9D174D", width=3)
    d.line([12, 56, 52, 56], fill="#9D174D", width=4)
    set_icon("eraser", im, 16, with_large=True)

    # Arama Büyüteci (Ctrl+F)
    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 42, 42], outline="#475569", width=5, fill="#E2E8F0")
    d.line([38, 38, 54, 54], fill="#334155", width=7)
    icons["search"] = to_ctk(im, 16)

    # AI Bağlamsal Çeviri İkonu (İki Kart: A ↔ Ç / Küre Çizgileri)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 8, 36, 38], radius=7, fill="#DBEAFE", outline="#2563EB", width=3)
    d.line([15, 29, 21, 14, 27, 29], fill="#1D4ED8", width=3)
    d.line([17, 24, 25, 24], fill="#1D4ED8", width=3)
    d.rounded_rectangle([28, 26, 58, 56], radius=7, fill="#EDE9FE", outline="#7C3AED", width=3)
    d.arc([35, 32, 51, 48], start=35, end=310, fill="#6D28D9", width=4)
    d.ellipse([41, 49, 45, 53], fill="#6D28D9")
    set_icon("translate", im, 18, with_large=True)

    # Kalem Uç Tipi İkonları
    # 1. Normal (Yuvarlak Uç)
    im, d = _new_icon_canvas()
    d.line([10, 46, 28, 34, 42, 48, 54, 38], fill="#334155", width=5)
    d.ellipse([26, 12, 44, 30], fill="#DC2626", outline="#991B1B", width=3)
    icons["nib_round"] = to_ctk(im, 18)

    # 2. Fosforlu Kalem (Eğik Kesik Uç + Saydam Sarı Bant)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 36, 56, 54], radius=4, fill=(250, 204, 21, 180))
    d.polygon([(18, 42), (32, 12), (48, 20), (32, 46)], fill="#FDE047", outline="#B45309", width=3)
    d.polygon([(18, 42), (24, 32), (34, 38), (28, 46)], fill="#F59E0B")
    icons["nib_highlighter"] = to_ctk(im, 18)

    # 3. Kesikli Çizgi
    im, d = _new_icon_canvas()
    d.line([8, 34, 20, 34], fill="#2563EB", width=6)
    d.line([26, 34, 38, 34], fill="#2563EB", width=6)
    d.line([44, 34, 56, 34], fill="#2563EB", width=6)
    d.line([12, 18, 52, 18], fill="#93C5FD", width=3)
    icons["nib_dashed"] = to_ctk(im, 18)

    # 4. Noktalı Çizgi
    im, d = _new_icon_canvas()
    for cx in (12, 25, 39, 52):
        d.ellipse([cx - 5, 29, cx + 5, 39], fill="#7C3AED")
    icons["nib_dotted"] = to_ctk(im, 18)

    # 5. Kaligrafi (Dolma Kalem Ucu + Kalın/İnce Çizgi)
    im, d = _new_icon_canvas()
    d.polygon([(14, 50), (24, 24), (44, 10), (54, 20), (40, 40)], fill="#FDBA74", outline="#9A3412", width=3)
    d.line([14, 50, 34, 30], fill="#9A3412", width=3)
    d.ellipse([30, 26, 38, 34], fill="#9A3412")
    d.polygon([(10, 56), (26, 46), (56, 48), (52, 56)], fill="#334155")
    icons["nib_calligraphy"] = to_ctk(im, 18)

    # Kalem Kalınlığı İkonları (2, 4, 8, 14 pt)
    for thick_val, radius in ((2, 5), (4, 9), (8, 14), (14, 20)):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        c = size // 2
        d.ellipse([c - radius, c - radius, c + radius, c + radius], fill="#3D332C")
        icons[f"thick_{thick_val}"] = to_ctk(im, 16)

    # Kaydet (Yeşil Disket)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 8, 56, 56], radius=8, fill="#10B981", outline="#047857", width=3)
    d.rectangle([18, 8, 44, 24], fill="#ECFDF5")
    d.rounded_rectangle([16, 32, 48, 52], radius=4, fill="#FFFFFF")
    icons["save"] = to_ctk(im, 18)

    # Farklı Kaydet (Mavi Disket + Köşe "+" Kopya Rozeti)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 10, 50, 54], radius=8, fill="#3B82F6", outline="#1D4ED8", width=3)
    d.rectangle([16, 10, 38, 24], fill="#EFF6FF")
    d.rounded_rectangle([14, 32, 42, 49], radius=4, fill="#FFFFFF")
    d.ellipse([34, 34, 58, 58], fill="#F59E0B", outline="#B45309", width=3)
    d.line([46, 39, 46, 53], fill="#FFFFFF", width=4)
    d.line([39, 46, 53, 46], fill="#FFFFFF", width=4)
    icons["save_as"] = to_ctk(im, 18)

    # Doğrudan Metin Düzenleme ([T] + Düzenleme Çizgisi)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 52, 52], radius=8, fill="#E0F2FE", outline="#0284C7", width=3)
    d.line([18, 22, 40, 22], fill="#0369A1", width=5)
    d.line([29, 22, 29, 42], fill="#0369A1", width=5)
    d.line([42, 48, 56, 34], fill="#F97316", width=6)
    set_icon("edit_text", im, 18, with_large=True)

    # Geri Al (Kavisli Ok)
    im, d = _new_icon_canvas()
    d.arc([12, 18, 54, 56], start=190, end=20, fill="#475569", width=5)
    d.polygon([(8, 30), (22, 18), (24, 34)], fill="#475569")
    set_icon("undo", im, 16, with_large=True)

    # Geometrik Şekiller ve Ok Çeşitleri
    # Dikdörtgen
    im, d = _new_icon_canvas()
    d.rounded_rectangle([10, 14, 54, 50], radius=5, fill="#E0E7FF", outline="#4F46E5", width=5)
    set_icon("shape_rect", im, 18, with_large=True)

    # Elips / Daire
    im, d = _new_icon_canvas()
    d.ellipse([10, 14, 54, 50], fill="#CCFBF1", outline="#0D9488", width=5)
    set_icon("shape_ellipse", im, 18, with_large=True)

    # Düz Çizgi
    im, d = _new_icon_canvas()
    d.line([12, 50, 52, 14], fill="#334155", width=5)
    d.ellipse([8, 44, 18, 54], fill="#334155")
    d.ellipse([46, 10, 56, 20], fill="#334155")
    set_icon("shape_line", im, 18, with_large=True)

    # Tek Yönlü Açık Ok (orantılı zarif ok başı)
    im, d = _new_icon_canvas()
    d.line([12, 50, 50, 14], fill="#2563EB", width=5)
    d.line([36, 14, 50, 14, 50, 28], fill="#2563EB", width=5)
    set_icon("shape_arrow_open", im, 18, with_large=True)

    # Dolgulu Üçgen Başlı Ok (orantılı küçük üçgen baş)
    im, d = _new_icon_canvas()
    d.line([12, 50, 42, 22], fill="#EA580C", width=5)
    d.polygon([(52, 12), (35, 17), (47, 29)], fill="#EA580C")
    set_icon("shape_arrow_closed", im, 18, with_large=True)

    # Çift Yönlü Ok (orantılı küçük ok başları)
    im, d = _new_icon_canvas()
    d.line([16, 32, 48, 32], fill="#7C3AED", width=5)
    d.polygon([(8, 32), (20, 23), (20, 41)], fill="#7C3AED")
    d.polygon([(56, 32), (44, 23), (44, 41)], fill="#7C3AED")
    set_icon("shape_arrow_double", im, 18, with_large=True)

    # Görünüm Modları
    im, d = _new_icon_canvas()
    d.rounded_rectangle([16, 8, 48, 56], radius=5, fill="#FFFDF9", outline="#4A3E36", width=4)
    d.line([23, 20, 41, 20], fill="#9C8F82", width=4)
    d.line([23, 30, 41, 30], fill="#9C8F82", width=4)
    d.line([23, 40, 35, 40], fill="#9C8F82", width=4)
    set_icon("mode_single", im, 18, with_large=True)

    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 12, 30, 52], radius=4, fill="#FFFDF9", outline="#4A3E36", width=4)
    d.rounded_rectangle([34, 12, 58, 52], radius=4, fill="#FFFDF9", outline="#4A3E36", width=4)
    d.line([12, 24, 24, 24], fill="#9C8F82", width=3)
    d.line([40, 24, 52, 24], fill="#9C8F82", width=3)
    set_icon("mode_double", im, 18, with_large=True)

    im, d = _new_icon_canvas()
    d.rounded_rectangle([16, 4, 48, 28], radius=4, fill="#FFFDF9", outline="#4A3E36", width=4)
    d.rounded_rectangle([16, 36, 48, 60], radius=4, fill="#FFFDF9", outline="#4A3E36", width=4)
    set_icon("mode_continuous", im, 18, with_large=True)

    # Şerit Ek İkonları (Foxit Tarzı Masaüstü Şerit)
    # Sayfaya Sığdır
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 8, 52, 56], radius=6, fill="#F8FAFC", outline="#475569", width=4)
    d.line([20, 32, 44, 32], fill="#EA580C", width=4)
    d.polygon([(20, 32), (28, 25), (28, 39)], fill="#EA580C")
    d.polygon([(44, 32), (36, 25), (36, 39)], fill="#EA580C")
    d.line([32, 16, 32, 48], fill="#64748B", width=3)
    set_icon("fit_page", im, 18, with_large=True)

    # Genişliğe Sığdır
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 12, 56, 52], radius=6, fill="#F8FAFC", outline="#475569", width=4)
    d.line([16, 32, 48, 32], fill="#2563EB", width=4)
    d.polygon([(14, 32), (24, 24), (24, 40)], fill="#2563EB")
    d.polygon([(50, 32), (40, 24), (40, 40)], fill="#2563EB")
    set_icon("fit_width", im, 18, with_large=True)

    # Bağlantı Geri Dönüş (Yeşil Sol Ok)
    im, d = _new_icon_canvas()
    d.ellipse([8, 8, 56, 56], fill="#ECFDF5", outline="#10B981", width=3)
    d.line([22, 32, 46, 32], fill="#059669", width=5)
    d.polygon([(16, 32), (30, 20), (30, 44)], fill="#059669")
    set_icon("back_nav", im, 16, with_large=True)

    # Vurgula / Altını Çiz / Üstünü Çiz (Foxit Comment Stili)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 12, 56, 52], radius=8, fill="#FEF08A", outline="#CA8A04", width=3)
    d.line([20, 42, 32, 18, 44, 42], fill="#713F12", width=5)
    d.line([24, 34, 40, 34], fill="#713F12", width=4)
    set_icon("markup_highlight", im, 16, with_large=True)

    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 56, 54], radius=8, fill="#EFF6FF", outline="#3B82F6", width=3)
    d.line([22, 18, 22, 34], fill="#1D4ED8", width=4)
    d.line([42, 18, 42, 34], fill="#1D4ED8", width=4)
    d.arc([22, 24, 42, 40], start=0, end=180, fill="#1D4ED8", width=4)
    d.line([16, 46, 48, 46], fill="#2563EB", width=5)
    set_icon("markup_underline", im, 16, with_large=True)

    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 56, 54], radius=8, fill="#FEF2F2", outline="#EF4444", width=3)
    d.line([20, 22, 44, 22], fill="#991B1B", width=5)
    d.line([32, 22, 32, 46], fill="#991B1B", width=5)
    d.line([14, 33, 50, 33], fill="#DC2626", width=5)
    set_icon("markup_strikeout", im, 16, with_large=True)

    # Okuma Teması (Güneş / Ay)
    im, d = _new_icon_canvas()
    d.ellipse([20, 20, 44, 44], fill="#F59E0B", outline="#B45309", width=3)
    for px, py, qx, qy in ((32, 8, 32, 15), (32, 49, 32, 56), (8, 32, 15, 32), (49, 32, 56, 32), (15, 15, 20, 20), (44, 44, 49, 49), (49, 15, 44, 20), (15, 49, 20, 44)):
        d.line([px, py, qx, qy], fill="#D97706", width=4)
    set_icon("theme_mode", im, 18, with_large=True)

    # Not Dışa Aktar (.md)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 8, 52, 56], radius=6, fill="#ECFDF5", outline="#059669", width=4)
    d.line([32, 20, 32, 42], fill="#047857", width=5)
    d.polygon([(22, 34), (42, 34), (32, 46)], fill="#047857")
    set_icon("export_doc", im, 18, with_large=True)

    # Büyüteç + Yakınlaştır / Uzaklaştır
    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 42, 42], outline="#334155", width=4, fill="#F1F5F9")
    d.line([38, 38, 54, 54], fill="#334155", width=6)
    d.line([19, 26, 33, 26], fill="#2563EB", width=4)
    d.line([26, 19, 26, 33], fill="#2563EB", width=4)
    icons["zoom_in"] = to_ctk(im, 16)

    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 42, 42], outline="#334155", width=4, fill="#F1F5F9")
    d.line([38, 38, 54, 54], fill="#334155", width=6)
    d.line([19, 26, 33, 26], fill="#DC2626", width=4)
    icons["zoom_out"] = to_ctk(im, 16)

    # Windows Yerleşik OCR (Belge + Tarama Çizgisi + Büyüteç)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([10, 8, 48, 56], radius=6, fill="#ECFEFF", outline="#0891B2", width=4)
    d.line([18, 20, 40, 20], fill="#0E7490", width=4)
    d.line([18, 30, 36, 30], fill="#0E7490", width=4)
    d.line([6, 38, 52, 38], fill="#F97316", width=4)
    d.ellipse([32, 32, 56, 56], fill="#CCFBF1", outline="#0F766E", width=4)
    d.line([44, 38, 44, 50], fill="#0F766E", width=3)
    d.line([38, 44, 50, 44], fill="#0F766E", width=3)
    set_icon("ocr", im, 18, with_large=True)

    # Şerit Sekme İkonları (Giriş, Yorum & Not, Çizim & Şekil, Görünüm)
    # 1) Giriş (Ev İkonu — Turuncu)
    im, d = _new_icon_canvas()
    d.polygon([(32, 8), (6, 30), (14, 30), (14, 56), (50, 56), (50, 30), (58, 30)], fill="#FFEDD5", outline="#EA580C", width=4)
    d.rounded_rectangle([26, 36, 38, 56], radius=3, fill="#EA580C")
    icons["tab_home"] = to_ctk(im, 18)

    # 2) Yorum & Not (Konuşma Balonu — Kehribar / Mavi)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 56, 44], radius=10, fill="#FEF3C7", outline="#D97706", width=4)
    d.polygon([(18, 44), (30, 44), (16, 56)], fill="#FEF3C7", outline="#D97706")
    d.line([18, 22, 46, 22], fill="#B45309", width=4)
    d.line([18, 32, 38, 32], fill="#D97706", width=4)
    icons["tab_comment"] = to_ctk(im, 18)

    # 3) Çizim & Şekil (Geometrik Şekiller + Kalem — İndigo / Turkuaz)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 22, 36, 50], radius=5, fill="#E0E7FF", outline="#4F46E5", width=4)
    d.ellipse([26, 10, 56, 40], fill="#CCFBF1", outline="#0D9488", width=4)
    d.polygon([(36, 56), (50, 34), (58, 56)], fill="#FDE68A", outline="#D97706", width=3)
    icons["tab_draw"] = to_ctk(im, 18)

    # 4) Görünüm (Göz / Sayfa İnceleme — Zümrüt / Mavi)
    im, d = _new_icon_canvas()
    d.polygon([(6, 32), (20, 16), (44, 16), (58, 32), (44, 48), (20, 48)], fill="#EFF6FF", outline="#2563EB", width=4)
    d.ellipse([22, 22, 42, 42], fill="#3B82F6", outline="#1D4ED8", width=3)
    d.ellipse([28, 28, 34, 34], fill="#FFFFFF")
    icons["tab_view"] = to_ctk(im, 18)

    # Dosya Menüsü İkonu (Foxit Tarzı Beyaz/Krem Klasör-Sayfa İkonu)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 8, 52, 56], radius=6, fill="#FFFFFF", outline="#FFF7ED", width=3)
    d.polygon([(38, 8), (52, 22), (38, 22)], fill="#FDBA74")
    d.line([20, 28, 44, 28], fill="#EA580C", width=4)
    d.line([20, 38, 44, 38], fill="#EA580C", width=4)
    d.line([20, 48, 36, 48], fill="#FB923C", width=4)
    icons["file_menu"] = to_ctk(im, 18)

    # Sekme Kapat (Kırmızı Daire İçinde Çarpı)
    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 54, 54], fill="#FEE2E2", outline="#DC2626", width=4)
    d.line([22, 22, 42, 42], fill="#B91C1C", width=5)
    d.line([42, 22, 22, 42], fill="#B91C1C", width=5)
    icons["close_tab"] = to_ctk(im, 18)

    # Uzaktan Güncelleme İkonu (Bulut + İndirme/Yenileme Oku)
    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 54, 54], fill="#ECFDF5", outline="#059669", width=4)
    d.line([32, 18, 32, 40], fill="#047857", width=5)
    d.polygon([(20, 32), (44, 32), (32, 46)], fill="#047857")
    set_icon("update", im, 18, with_large=True)

    im, d = _new_icon_canvas()
    d.ellipse([8, 10, 52, 54], fill="#FEF3C7", outline="#EA580C", width=4)
    d.line([30, 18, 30, 40], fill="#C2410C", width=5)
    d.polygon([(18, 32), (42, 32), (30, 46)], fill="#C2410C")
    d.ellipse([42, 6, 58, 22], fill="#16A34A", outline="#FFFFFF", width=2)
    icons["update_badge"] = to_ctk(im, 18)

    # Yinele / Redo (Sağa kavisli ok — Mavi-Slate)
    im, d = _new_icon_canvas()
    d.arc([14, 18, 52, 54], start=185, end=340, fill="#2563EB", width=6)
    d.polygon([(52, 26), (36, 14), (39, 34)], fill="#2563EB")
    set_icon("redo", im, 18, with_large=True)

    # Son Açılan Dosyalar / Recent (Saat ikonu — Amber-Slate)
    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 54, 54], fill="#FEF3C7", outline="#D97706", width=4)
    d.line([32, 20, 32, 34], fill="#92400E", width=4)
    d.line([32, 34, 43, 39], fill="#92400E", width=4)
    icons["recent"] = to_ctk(im, 18)

    # Form & İmza Şerit Sekme İkonu
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 48, 54], radius=7, fill="#ECFDF5", outline="#059669", width=4)
    d.line([17, 23, 38, 23], fill="#047857", width=4)
    d.line([17, 34, 32, 34], fill="#10B981", width=4)
    d.line([28, 46, 56, 22], fill="#1D4ED8", width=6)
    icons["tab_forms"] = to_ctk(im, 18)

    # Etkileşimli Form Doldurma Modu
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 12, 56, 52], radius=8, fill="#EEF2FF", outline="#4F46E5", width=4)
    d.rounded_rectangle([15, 20, 27, 32], radius=3, fill="#4F46E5")
    d.line([33, 26, 49, 26], fill="#3730A3", width=4)
    d.line([15, 41, 49, 41], fill="#6366F1", width=4)
    set_icon("form_mode", im, 18, with_large=True)

    # El Yazısı İmza (Safir Mürekkep Kalemi + Kavisli İmza)
    im, d = _new_icon_canvas()
    d.line([(10, 46), (20, 26), (28, 44), (39, 22), (52, 42)], fill="#1E3A8A", width=5)
    d.line([(10, 52), (54, 52)], fill="#60A5FA", width=4)
    d.polygon([(40, 20), (54, 8), (58, 12), (44, 24)], fill="#1D4ED8")
    set_icon("signature", im, 18, with_large=True)

    # Resmî Damga (Stamp)
    im, d = _new_icon_canvas()
    d.ellipse([24, 8, 40, 24], fill="#FCA5A5", outline="#B91C1C", width=3)
    d.rectangle([28, 22, 36, 36], fill="#B91C1C")
    d.rounded_rectangle([10, 35, 54, 48], radius=5, fill="#FEE2E2", outline="#B91C1C", width=4)
    d.line([12, 54, 52, 54], fill="#15803D", width=5)
    set_icon("stamp", im, 18, with_large=True)

    # Sayfaya Görsel / Logo Ekleme
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 12, 56, 52], radius=8, fill="#ECFEFF", outline="#0891B2", width=4)
    d.ellipse([16, 19, 26, 29], fill="#F59E0B")
    d.polygon([(12, 47), (26, 31), (36, 40), (44, 28), (53, 47)], fill="#06B6D4")
    set_icon("insert_image", im, 18, with_large=True)

    # Bölge Ekran Görüntüsü (Snapshot Kırpma)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 12, 52, 52], radius=6, fill="#FFFBEB", outline="#D97706", width=4)
    d.ellipse([23, 23, 41, 41], fill="#FEF3C7", outline="#B45309", width=4)
    d.line([6, 18, 16, 18], fill="#B45309", width=4)
    d.line([18, 6, 18, 16], fill="#B45309", width=4)
    d.line([48, 46, 58, 46], fill="#B45309", width=4)
    d.line([46, 48, 46, 58], fill="#B45309", width=4)
    set_icon("snapshot", im, 18, with_large=True)

    # Gerçek Kalıcı Sansürleme (Redaction)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 12, 56, 52], radius=6, fill="#FEF2F2", outline="#DC2626", width=4)
    d.rectangle([15, 22, 49, 31], fill="#111827")
    d.rectangle([15, 36, 41, 45], fill="#111827")
    set_icon("redact", im, 18, with_large=True)

    # Değiştirilemez Yap (Flatten / Bake)
    im, d = _new_icon_canvas()
    d.polygon([(32, 10), (54, 20), (32, 30), (10, 20)], fill="#DDD6FE", outline="#6D28D9", width=3)
    d.polygon([(32, 26), (54, 36), (32, 46), (10, 36)], fill="#C4B5FD", outline="#5B21B6", width=3)
    d.line([32, 38, 32, 54], fill="#4C1D95", width=5)
    d.polygon([(22, 48), (42, 48), (32, 58)], fill="#4C1D95")
    set_icon("flatten", im, 18, with_large=True)

    # Gizli Metadata Temizle
    im, d = _new_icon_canvas()
    d.polygon([(32, 8), (54, 18), (50, 42), (32, 56), (14, 42), (10, 18)], fill="#ECFDF5", outline="#047857", width=4)
    d.line([23, 33, 30, 40, 43, 24], fill="#059669", width=5)
    set_icon("clean_meta", im, 18, with_large=True)

    # Üstbilgi / Altbilgi & Sayfa Numarası
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 8, 52, 56], radius=6, fill="#FFFFFF", outline="#64748B", width=3)
    d.rectangle([17, 13, 47, 20], fill="#93C5FD")
    d.line([18, 28, 46, 28], fill="#CBD5E1", width=3)
    d.line([18, 36, 40, 36], fill="#CBD5E1", width=3)
    d.rectangle([22, 45, 42, 52], fill="#EA580C")
    set_icon("header_footer", im, 18, with_large=True)

    # Windows Yerleşik Sesli Okuma (Hoparlör + Ses Dalgaları)
    im, d = _new_icon_canvas()
    d.polygon([(12, 24), (24, 24), (36, 13), (36, 51), (24, 40), (12, 40)], fill="#DBEAFE", outline="#1D4ED8", width=3)
    d.arc([34, 20, 46, 44], start=300, end=60, fill="#2563EB", width=4)
    d.arc([36, 12, 56, 52], start=300, end=60, fill="#3B82F6", width=4)
    set_icon("tts_read", im, 18, with_large=True)

    # PDF Tablosundan Excel (.xlsx / .csv) Çıkarma
    im, d = _new_icon_canvas()
    d.rounded_rectangle([10, 10, 54, 54], radius=7, fill="#ECFDF5", outline="#15803D", width=4)
    d.rectangle([12, 12, 52, 24], fill="#15803D")
    d.line([28, 12, 28, 52], fill="#16A34A", width=3)
    d.line([41, 24, 41, 52], fill="#22C55E", width=2)
    d.line([12, 34, 52, 34], fill="#22C55E", width=2)
    d.line([12, 44, 52, 44], fill="#22C55E", width=2)
    set_icon("table_excel", im, 18, with_large=True)

    # Ölçüm Cetveli (Genel / Mesafe)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 22, 56, 42], radius=5, fill="#E0F2FE", outline="#0284C7", width=4)
    for tx in (16, 24, 32, 40, 48):
        th = 11 if tx in (16, 32, 48) else 7
        d.line([tx, 22, tx, 22 + th], fill="#0369A1", width=3)
    set_icon("measure", im, 18, with_large=True)

    # Mesafe (2 Nokta Ölçü Okları)
    im, d = _new_icon_canvas()
    d.line([12, 18, 12, 46], fill="#0369A1", width=4)
    d.line([52, 18, 52, 46], fill="#0369A1", width=4)
    d.line([14, 32, 50, 32], fill="#0284C7", width=4)
    d.polygon([(13, 32), (22, 25), (22, 39)], fill="#0284C7")
    d.polygon([(51, 32), (42, 25), (42, 39)], fill="#0284C7")
    set_icon("measure_dist", im, 18, with_large=True)

    # Çevre (Açık Çokgen Kenar Uzunlukları)
    im, d = _new_icon_canvas()
    d.line([(12, 48), (18, 18), (48, 16), (52, 46)], fill="#0284C7", width=4)
    for px, py in ((12, 48), (18, 18), (48, 16), (52, 46)):
        d.ellipse([px - 5, py - 5, px + 5, py + 5], fill="#BAE6FD", outline="#0369A1", width=3)
    set_icon("measure_perim", im, 18, with_large=True)

    # Alan (Taralı Çokgen)
    im, d = _new_icon_canvas()
    d.polygon([(12, 46), (18, 16), (50, 20), (46, 50)], fill="#BAE6FD", outline="#0284C7", width=4)
    d.line([20, 36, 38, 22], fill="#0369A1", width=2)
    d.line([28, 44, 44, 30], fill="#0369A1", width=2)
    set_icon("measure_area", im, 18, with_large=True)

    # Klasik Normal (Krem), Tam Beyaz & Tam Koyu Tema İkonları
    im, d = _new_icon_canvas()
    d.rounded_rectangle([10, 12, 54, 52], radius=10, fill="#F5EFE6", outline="#B45309", width=3)
    d.ellipse([20, 20, 44, 44], fill="#FDBA74", outline="#C2410C", width=2)
    set_icon("theme_cream", im, 18, with_large=True)

    im, d = _new_icon_canvas()
    d.ellipse([18, 18, 46, 46], fill="#FEF08A", outline="#D97706", width=4)
    for px0, py0, px1, py1 in [(32, 6, 32, 13), (32, 51, 32, 58), (6, 32, 13, 32), (51, 32, 58, 32)]:
        d.line([px0, py0, px1, py1], fill="#D97706", width=4)
    set_icon("theme_white", im, 18, with_large=True)

    im, d = _new_icon_canvas()
    d.ellipse([10, 10, 54, 54], fill="#1E293B", outline="#475569", width=3)
    d.ellipse([22, 18, 46, 46], fill="#FDE68A")
    d.ellipse([29, 15, 50, 42], fill="#1E293B")
    set_icon("theme_dark", im, 18, with_large=True)

    # Şerit Sabitle (Pin Aktif — Turuncu/Arduvaz Raptiye)
    im, d = _new_icon_canvas()
    d.polygon([(22, 12), (42, 12), (38, 28), (46, 36), (18, 36), (26, 28)], fill="#FDBA74", outline="#C2410C", width=3)
    d.line([32, 36, 32, 56], fill="#C2410C", width=5)
    set_icon("pin_on", im, 18, with_large=True)

    # Kayan Şerit (Pin Pasif — Açık Raptiye / Yukarı Daralt)
    im, d = _new_icon_canvas()
    d.polygon([(24, 14), (44, 14), (40, 28), (46, 35), (22, 35), (28, 28)], fill="#E2E8F0", outline="#475569", width=3)
    d.line([34, 35, 22, 52], fill="#475569", width=4)
    d.line([14, 16, 52, 54], fill="#DC2626", width=4)
    set_icon("pin_off", im, 18, with_large=True)

    # Sade Tek Satır Görünüm İkonu
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 10, 58, 54], radius=8, fill="#F8FAFC", outline="#475569", width=4)
    d.rectangle([8, 12, 56, 24], fill="#EA580C")
    d.line([16, 34, 48, 34], fill="#CBD5E1", width=4)
    d.line([16, 44, 42, 44], fill="#E2E8F0", width=4)
    set_icon("layout_compact", im, 18, with_large=True)

    # Standart Şerit Görünüm İkonu
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 10, 58, 54], radius=8, fill="#FFFFFF", outline="#0284C7", width=4)
    d.rectangle([8, 12, 56, 32], fill="#3B82F6")
    d.line([16, 22, 26, 22], fill="#FFFFFF", width=4)
    d.line([32, 22, 46, 22], fill="#DBEAFE", width=4)
    d.line([16, 42, 48, 42], fill="#93C5FD", width=4)
    set_icon("layout_ribbon", im, 18, with_large=True)

    # Yazdır (Lacivert/Camgöbeği Modern Yazıcı)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([18, 8, 46, 22], radius=4, fill="#FFFFFF", outline="#64748B", width=3)
    d.rounded_rectangle([8, 20, 56, 44], radius=7, fill="#334155", outline="#1E293B", width=3)
    d.ellipse([44, 26, 50, 32], fill="#38BDF8")
    d.rounded_rectangle([16, 36, 48, 56], radius=4, fill="#FFFFFF", outline="#0284C7", width=3)
    d.line([22, 43, 42, 43], fill="#64748B", width=3)
    d.line([22, 49, 38, 49], fill="#94A3B8", width=3)
    set_icon("print", im, 18, with_large=True)

    # El Yazısı → Metin (AI El Yazısı OCR: Kağıt üzerinde el yazısı dalgası + kalem ucu + AI yıldızı)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([10, 8, 48, 56], radius=7, fill="#F5F3FF", outline="#6D28D9", width=3)
    # Üstte el yazısı kıvrımı (mavi-mor el yazısı)
    d.line([(16, 22), (21, 17), (26, 24), (31, 18), (36, 23)], fill="#7C3AED", width=3)
    # Altta düz basılı metin satırları (temiz düz yazı)
    d.line([16, 34, 41, 34], fill="#4C1D95", width=3)
    d.line([16, 42, 37, 42], fill="#4C1D95", width=3)
    # Sağ altta dolmakalem/kalem ucu
    d.polygon([(36, 54), (42, 40), (54, 28), (58, 32), (46, 44)], fill="#EA580C", outline="#9A3412")
    # Sağ üstte küçük AI parıltısı
    d.polygon([(52, 8), (54, 13), (59, 15), (54, 17), (52, 22), (50, 17), (45, 15), (50, 13)], fill="#F59E0B")
    set_icon("handwriting_ocr", im, 18, with_large=True)

    # PDF Şifrele / Parola Kaldır (Zümrüt Kalkan + Altın Asma Kilit)
    im, d = _new_icon_canvas()
    d.polygon(
        [(32, 6), (54, 14), (52, 34), (44, 49), (32, 58), (20, 49), (12, 34), (10, 14)],
        fill="#ECFDF5",
        outline="#059669",
        width=3,
    )
    d.arc([23, 16, 41, 34], start=180, end=360, fill="#B45309", width=4)
    d.rounded_rectangle([20, 27, 44, 46], radius=5, fill="#F59E0B", outline="#B45309", width=3)
    d.ellipse([30, 33, 34, 37], fill="#451A03")
    d.line([32, 37, 32, 42], fill="#451A03", width=3)
    set_icon("pdf_security", im, 18, with_large=True)

    # İki PDF Karşılaştır (Yan Yana İki Sayfa + Kırmızı/Yeşil Fark Çubukları + Oklar)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 10, 31, 52], radius=5, fill="#FFFFFF", outline="#64748B", width=3)
    d.line([11, 19, 25, 19], fill="#94A3B8", width=3)
    d.line([11, 27, 26, 27], fill="#EF4444", width=4)
    d.line([11, 35, 23, 35], fill="#94A3B8", width=3)
    d.rounded_rectangle([33, 12, 58, 54], radius=5, fill="#EFF6FF", outline="#2563EB", width=3)
    d.line([38, 21, 52, 21], fill="#93C5FD", width=3)
    d.line([38, 29, 53, 29], fill="#10B981", width=4)
    d.line([38, 37, 50, 37], fill="#93C5FD", width=3)
    d.ellipse([23, 38, 41, 56], fill="#EA580C", outline="#FFFFFF", width=2)
    d.line([27, 47, 37, 47], fill="#FFFFFF", width=3)
    d.polygon([(38, 47), (34, 43), (34, 51)], fill="#FFFFFF")
    set_icon("pdf_compare", im, 18, with_large=True)

    # Sekme İkonu: Yapay Zekâ (Mor/Turuncu Çift Parıltı Yıldızı)
    im, d = _new_icon_canvas()
    d.polygon([(28, 6), (34, 22), (50, 28), (34, 34), (28, 50), (22, 34), (6, 28), (22, 22)], fill="#7C3AED", outline="#4C1D95", width=2)
    d.polygon([(48, 36), (51, 44), (59, 47), (51, 50), (48, 58), (45, 50), (37, 47), (45, 44)], fill="#F59E0B")
    icons["tab_ai"] = to_ctk(im, 16)

    # AI Sohbet (PDF ile Sohbet: Konuşma Balonu + Mor Yıldız)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 10, 58, 44], radius=10, fill="#EDE9FE", outline="#6D28D9", width=3)
    d.polygon([(18, 43), (12, 56), (30, 43)], fill="#EDE9FE", outline="#6D28D9")
    d.line([14, 43, 28, 43], fill="#EDE9FE", width=4)
    d.polygon([(24, 17), (27, 24), (34, 27), (27, 30), (24, 37), (21, 30), (14, 27), (21, 24)], fill="#7C3AED")
    d.line([38, 23, 50, 23], fill="#5B21B6", width=3)
    d.line([38, 31, 47, 31], fill="#8B5CF6", width=3)
    set_icon("ai_chat", im, 18, with_large=True)

    # AI Belge Özeti (Belge + Özet Maddeleri + Sarı Parıltı)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([10, 8, 48, 56], radius=7, fill="#EFF6FF", outline="#2563EB", width=3)
    d.line([18, 20, 40, 20], fill="#1D4ED8", width=4)
    d.ellipse([17, 29, 22, 34], fill="#7C3AED")
    d.line([26, 31, 41, 31], fill="#3B82F6", width=3)
    d.ellipse([17, 40, 22, 45], fill="#7C3AED")
    d.line([26, 42, 38, 42], fill="#3B82F6", width=3)
    d.polygon([(50, 8), (53, 15), (60, 18), (53, 21), (50, 28), (47, 21), (40, 18), (47, 15)], fill="#F59E0B")
    set_icon("ai_summary", im, 18, with_large=True)

    # AI Bölüm / Sayfa Özeti (Açık Kitap + Yıldız Rozeti)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([6, 14, 32, 50], radius=4, fill="#FFFFFF", outline="#0284C7", width=3)
    d.rounded_rectangle([32, 14, 58, 50], radius=4, fill="#E0F2FE", outline="#0284C7", width=3)
    d.line([12, 24, 26, 24], fill="#64748B", width=3)
    d.line([12, 32, 26, 32], fill="#94A3B8", width=3)
    d.line([38, 24, 52, 24], fill="#0369A1", width=3)
    d.line([38, 32, 49, 32], fill="#0369A1", width=3)
    d.polygon([(32, 4), (35, 11), (42, 14), (35, 17), (32, 24), (29, 17), (22, 14), (29, 11)], fill="#8B5CF6")
    set_icon("ai_section", im, 18, with_large=True)

    # AI Sadeleştir / Açıkla (Sihirli Değnek & Parıltı)
    im, d = _new_icon_canvas()
    d.line([12, 52, 44, 20], fill="#4F46E5", width=7)
    d.line([36, 28, 44, 20], fill="#F59E0B", width=7)
    d.polygon([(48, 8), (50, 14), (56, 16), (50, 18), (48, 24), (46, 18), (40, 16), (46, 14)], fill="#F59E0B")
    d.ellipse([20, 12, 28, 20], fill="#A78BFA")
    d.ellipse([46, 36, 54, 44], fill="#38BDF8")
    set_icon("ai_simplify", im, 18, with_large=True)

    # AI Terim Sözlüğü Çıkar (Etiket / Kitap Ayracı + Çizgiler)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([12, 8, 52, 56], radius=7, fill="#ECFDF5", outline="#059669", width=3)
    d.rectangle([12, 8, 20, 56], fill="#10B981")
    d.line([26, 22, 45, 22], fill="#065F46", width=4)
    d.line([26, 32, 42, 32], fill="#059669", width=3)
    d.line([26, 42, 44, 42], fill="#34D399", width=3)
    set_icon("ai_terms", im, 18, with_large=True)

    # AI Maddelere Böl (Yapılandırılmış 3 Satır Liste)
    im, d = _new_icon_canvas()
    d.rounded_rectangle([8, 10, 56, 54], radius=8, fill="#FFF7ED", outline="#EA580C", width=3)
    for yy, col in ((22, "#EA580C"), (32, "#7C3AED"), (42, "#0284C7")):
        d.ellipse([15, yy - 4, 23, yy + 4], fill=col)
        d.line([28, yy, 48, yy], fill="#334155", width=4)
    set_icon("ai_bullets", im, 18, with_large=True)

    _RESIZED_ICON_PIL_CACHE = {
        k: (v._light_image, int(v._size[0]))
        for k, v in icons.items()
        if getattr(v, "_light_image", None) is not None
    }
    return icons


_CRISP_LOGO_PIL_SIZES: dict[int, Image.Image] = {}
_HICON_CACHE: dict[tuple[str, int], int] = {}


def apply_crisp_window_icon(
    window,
    ico_path: str | None,
    png_path: str | None,
    *,
    default_children: bool = False,
):
    """
    Windows görev çubuğu ve başlık çubuğu için GDI bulanıklığı olmadan çok çözünürlüklü
    (16–256 px) net uygulama ikonu atar ve CustomTkinter varsayılan ikon üzerine yazmasını önler.
    """

    def _set_win32_hicons():
        if sys.platform != "win32" or not ico_path or not os.path.isfile(ico_path):
            return
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
            if not hwnd:
                return
            sm_cx = max(32, int(user32.GetSystemMetrics(11) or 32))     # SM_CXICON
            sm_cxsm = max(16, int(user32.GetSystemMetrics(49) or 16))  # SM_CXSMICON
            big_sz = max(48, sm_cx)
            for msg_param, px_sz in ((0, sm_cxsm), (1, big_sz)):
                key = (os.path.abspath(ico_path), px_sz)
                hicon = _HICON_CACHE.get(key)
                if not hicon:
                    hicon = user32.LoadImageW(None, ico_path, 1, px_sz, px_sz, 0x0010)
                    if hicon:
                        _HICON_CACHE[key] = hicon
                if hicon:
                    user32.SendMessageW(hwnd, 0x0080, msg_param, hicon)
        except Exception:
            pass

    def _apply_now():
        try:
            if not window.winfo_exists():
                return
        except Exception:
            return

        if ico_path and os.path.isfile(ico_path):
            try:
                if default_children:
                    window.iconbitmap(default=ico_path)
                else:
                    window.iconbitmap(ico_path)
            except Exception:
                pass

        if png_path and os.path.isfile(png_path):
            try:
                if not _CRISP_LOGO_PIL_SIZES:
                    with Image.open(png_path) as base:
                        rgba = base.convert("RGBA")
                        for sz in (256, 128, 48, 40, 32, 24, 20, 16):
                            _CRISP_LOGO_PIL_SIZES[sz] = rgba.resize((sz, sz), Image.Resampling.LANCZOS)
                root_master = window._root() if hasattr(window, "_root") else window
                photos = getattr(root_master, "_crisp_shared_photos", None)
                if photos is None:
                    photos = [
                        ImageTk.PhotoImage(_CRISP_LOGO_PIL_SIZES[sz], master=root_master)
                        for sz in (256, 128, 48, 40, 32, 24, 20, 16)
                    ]
                    root_master._crisp_shared_photos = photos
                window._crisp_icon_refs = photos
                window.iconphoto(default_children, *photos)
            except Exception:
                pass

        _set_win32_hicons()

    _apply_now()
    # CustomTkinter __init__ ~200 ms sonra varsayılan ikonu tekrar atayabildiği için ardından yenile
    try:
        window._crisp_icon_job = window.after(230, _apply_now)
    except Exception:
        pass
