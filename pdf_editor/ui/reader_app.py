"""Ana PDF Okuyucu ve Anotasyon Uygulaması (SumatraPDFReaderApp)."""

from collections import OrderedDict
import bisect
import ctypes
import ctypes.wintypes as wintypes
import json
import math
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
from urllib.parse import urlparse
import webbrowser
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk
import pymupdf

from pdf_editor.config.theme import (
    COLORS,
    FONT_FAMILY,
    PEN_COLORS,
    PEN_DEFAULT_COLOR,
    PEN_NIB_SPECS,
    PEN_NIB_TYPES,
    PEN_THICKNESS_PRESETS,
    READING_THEMES,
    RIBBON_TAB_SPECS,
    SHAPE_DEFAULT_COLOR,
    SHAPE_THICKNESS_PRESETS,
    SHAPE_TOOL_SPECS,
    STICKY_THEMES,
    TAB_GRID_TITLE,
    get_resource_path,
)
from pdf_editor.core.annotations import (
    apply_modern_sticky_appearance,
    collect_document_annotations,
    collect_page_annotation_items,
    create_ink_annot,
    create_shape_annot,
    create_sticky_annot,
    create_sticky_annot_at_pdf_point,
    create_text_markup_annot,
    delete_annot_by_xref,
    extract_page_annotations,
    extract_page_links,
    find_ink_at,
    flush_sticky_cache_to_doc,
    format_annotations_export,
    inspect_inline_text_style,
    move_annot_to_canvas_pos,
    mutate_page,
    offset_page_annotations,
    offset_page_links,
    replace_pdf_text_inline,
    upsert_freetext_annot,
)
from pdf_editor.core.ocr_engine import (
    apply_ocr_results_to_pdf_doc,
    get_cached_ocr_languages_fast,
    has_meaningful_page_text,
    ocr_pdf_source_pages,
    prewarm_ocr_daemon,
    shutdown_ocr_daemon,
)
from pdf_editor.core.pdf_helpers import (
    find_closest_sticky_theme,
    is_same_path,
)
from pdf_editor.core.text_selection import (
    build_line_selection_rects,
    compute_selection_spans,
    extract_raw_page_text,
    extract_selected_string,
    find_nearest_char,
    find_word_bounds,
    offset_projected_text,
    project_page_text,
)
from pdf_editor.core.toc_extractor import extract_document_toc
from pdf_editor.services.pdf_operations import render_page_thumbnail_pil
from pdf_editor.services.translator import (
    DEFAULT_CONFIG_DIR,
    TRANSLATION_DIRECTIONS,
    TRANSLATOR_PROVIDERS,
    HybridTranslatorService,
    TranslationCache,
    TranslationConfigManager,
    TranslationError,
    build_translation_prompts,
    clean_pdf_selection_text,
    extract_selection_context,
    is_short_word_query,
    trigger_cancel_event,
)
from pdf_editor.ui.icons import apply_crisp_window_icon, create_modern_icons
from pdf_editor.ui.popups import (
    FindBarWidget,
    FreeTextEditorPopup,
    InlineTextEditorPopup,
    SelectionToolbarPopup,
    StickyBubblePopup,
    TranslationBubblePopup,
)
from pdf_editor.config.version import APP_VERSION
from pdf_editor.services.updater import (
    RemoteUpdaterService,
    UpdateCheckResult,
    UpdateConfigManager,
    launch_restart_or_installer,
)
from pdf_editor.ui.translation_dialog import TranslationSettingsDialog
from pdf_editor.ui.update_dialog import RemoteUpdateDialog
from pdf_editor.ui.widgets import ModernTooltip, UiDispatcher

ctk.set_appearance_mode("Light")

MAX_RENDER_CACHE_BYTES = 180 * 1024 * 1024
PASSIVE_TAB_CACHE_BYTES = 24 * 1024 * 1024
MAX_RAW_TEXT_CACHE_PAGES = 60
MAX_PROJ_META_CACHE_PAGES = 36
THUMB_BATCH_SIZE = 60


def _build_reading_luts() -> dict[str, list[int]]:
    """Sepya ve Koyu okuma modları için hızlı 256'lı RGB renk arama tablolarını (LUT) oluşturur."""
    sepia_r = [int(28 + (v / 255.0) * (246 - 28)) for v in range(256)]
    sepia_g = [int(22 + (v / 255.0) * (236 - 22)) for v in range(256)]
    sepia_b = [int(16 + (v / 255.0) * (214 - 16)) for v in range(256)]

    dark_r = [int(26 + ((255 - v) / 255.0) * (232 - 26)) for v in range(256)]
    dark_g = [int(28 + ((255 - v) / 255.0) * (226 - 28)) for v in range(256)]
    dark_b = [int(34 + ((255 - v) / 255.0) * (214 - 34)) for v in range(256)]
    return {
        "sepia": sepia_r + sepia_g + sepia_b,
        "dark": dark_r + dark_g + dark_b,
    }


_READING_LUTS = _build_reading_luts()


def apply_reading_theme_to_pil(img: Image.Image, theme_key: str) -> Image.Image:
    """PIL RGB sayfa görüntüsüne göz koruyucu Sepya veya Koyu okuma filtresi uygular."""
    lut = _READING_LUTS.get(theme_key)
    if lut is None:
        return img
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img.point(lut)


class SumatraPDFReaderApp(ctk.CTk):
    """Ana PDF okuyucu, metin seçici ve anotasyon düzenleyici penceresi."""

    def __init__(self, initial_pdf: str | None = None):
        if sys.platform == "win32":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PDFDuzenleyiciPro.Reader.2")
            except Exception:
                pass
        super().__init__()

        self.title(f"PDF Düzenleyici Pro v{APP_VERSION}")
        self.geometry("1280x900")
        self.minsize(680, 540)
        self.configure(fg_color=COLORS["bg_main"])
        self._apply_window_icon()

        self.icons = create_modern_icons()

        # Doküman Durumu
        self.doc: pymupdf.Document | None = None
        self.doc_path: str | None = None
        self.current_page: int = 0
        self.total_pages: int = 0
        self.zoom_level: float = 1.0
        self.fit_mode: str | None = "page"
        self.view_mode: str = "single"
        self.reading_theme: str = "normal"
        self.is_fullscreen: bool = False
        self.has_unsaved_annots: bool = False
        self._pre_fs_left: bool = False
        self._pre_fs_right: bool = False

        # Çoklu Belge Sekmesi Durumu
        self._tabs: dict[str, dict] = {}
        self._tab_order: list[str] = []
        self._active_tab_id: str | None = None
        self._next_tab_seq: int = 1

        # Windows Doğal Sürükle-Bırak (Drag & Drop) Durumu
        self._dnd_hwnd = None
        self._dnd_old_proc = None
        self._dnd_wndproc_ref = None

        # İçindekiler (TOC) Durumu
        self._toc_all_entries: list[tuple[int, str, int]] = []
        self._toc_source_kind: str = "empty"
        self._toc_scan_pending: bool = False
        self._toc_filter_job: str | None = None
        self._toc_item_pages: dict[str, int] = {}
        self._toc_expanded_all: bool = True

        # Etkileşim Modu ('select', 'edit_text', 'freetext', 'sticky', 'pen', 'shape')
        self.interaction_mode: str = "select"
        self.sticky_color_key: str = "yellow"
        self._active_ribbon_tab: str = "home"

        # Kalem ve Geometrik Şekil/Ok Ayarları
        self.pen_color: str = PEN_DEFAULT_COLOR
        self.pen_width: float = 4.0
        self.pen_nib: str = "round"
        self.pen_eraser_mode: bool = False
        self._active_stroke: dict | None = None
        self.shape_kind: str = "arrow_open"
        self.shape_color: str = SHAPE_DEFAULT_COLOR
        self.shape_width: float = 3.0
        self.shape_dashed: bool = False
        self.shape_filled: bool = False
        self._active_shape: dict | None = None
        self._erasing_drag: bool = False
        self._ink_undo_stack: list[tuple[int, int]] = []

        # Güvenilir Bellek ve Render Önbellekleri
        self._sticky_cache: dict[int, dict] = {}
        self._freetext_meta: dict[int, dict] = {}
        self._raw_text_cache: OrderedDict[tuple[int, int], tuple[list[tuple], list[tuple]]] = OrderedDict()
        self._proj_meta_cache: OrderedDict[tuple[int, int, int, int], dict] = OrderedDict()
        self._page_image_cache: OrderedDict[tuple[int, int, int, int, str], Image.Image] = OrderedDict()
        self._page_annot_summary_cache: dict[int, list[dict]] | None = None
        self._notes_summary_dirty: bool = True
        self._cache_bytes_used: int = 0
        self._page_versions: dict[int, int] = {}
        self._page_sizes_pt: list[tuple[float, float]] = []
        self._thumb_gen: int = 0
        self._thumb_loaded_count: int = 0
        self._thumb_loading_batch: bool = False
        self._thumbs_pending: bool = False
        self._active_left_thumb_idx: int | None = None
        self._toc_gen: int = 0
        self._fallback_unsaved_tmp: str | None = None
        self._recent_state_path = os.path.join(DEFAULT_CONFIG_DIR, "recent_state.json")
        self._ui_dispatcher = UiDispatcher(self)

        # Sürekli Görünüm Sanal Yerleşimi (Fark-Bazlı Görünüm Güncellemesi)
        self._continuous_layout: list[dict] = []
        self._continuous_y_ends: list[int] = []
        self._continuous_total_h: int = 0
        self._continuous_total_w: int = 0
        self._continuous_rendered_set: set[int] = set()
        self._continuous_page_entries: dict[int, dict] = {}
        self._continuous_page_photos: dict[int, ImageTk.PhotoImage] = {}
        self._cont_sync_job: str | None = None
        self._wheel_accum: float = 0.0
        self._last_wheel_flip_ts: float = 0.0

        # Metin Seçim, Taşıma ve Arama Motoru
        self._rendered_pages: list[dict] = []
        self._sel_start_info: tuple[int, int] | None = None
        self._press_pos: tuple[float, float, int, int] | None = None
        self._last_sel_range: tuple[int, int, int] | None = None
        self._last_sel_page_and_range: tuple[int, int, int] | None = None
        self._last_sel_spans: list[tuple[int, int, int]] = []
        self._drawn_sel_sig: tuple | None = None
        self._sel_overlay_photo: ImageTk.PhotoImage | None = None
        self._sel_overlay_photos: list[ImageTk.PhotoImage] = []
        self._sel_autoscroll_job: str | None = None
        self._sel_drag_job: str | None = None
        self._pending_drag_xy: tuple[float, float] | None = None
        self._last_drag_xy: tuple[float, float] | None = None
        self.selected_text: str = ""
        self._last_hover_xref: int | None = None
        self._last_hover_link: tuple[int, tuple[float, float, float, float]] | None = None
        self._link_hover_status_active: bool = False
        self._nav_history: list[tuple[int, float]] = []
        self._current_canvas_cursor: str = "xterm"
        self._fs_exit_shown: bool = False
        self._drag_annot: dict | None = None
        self._is_panning: bool = False
        self._space_pan_down: bool = False

        # Arama (Ctrl+F) Durumu
        self._find_matches: list[tuple[int, pymupdf.Rect]] = []
        self._find_current_idx: int = -1
        self._find_bar_visible: bool = False
        self._find_gen: int = 0

        # Açık Baloncuk / Metin Editörü / Yüzen Seçim & Çeviri Referansları
        self._sticky_popup: StickyBubblePopup | None = None
        self._open_sticky_xref: int | None = None
        self._freetext_popup: FreeTextEditorPopup | None = None
        self._inline_edit_popup: InlineTextEditorPopup | None = None
        self._selection_toolbar: SelectionToolbarPopup | None = None
        self._translation_popup: TranslationBubblePopup | None = None
        self._trans_dialog: TranslationSettingsDialog | None = None

        # Hibrit Yapay Zekâ Çeviri Motoru & Önbellek
        self.translation_config = TranslationConfigManager()
        self.translation_cache = TranslationCache()
        self.translator_service = HybridTranslatorService()
        self._trans_cancel_event: threading.Event | None = None
        self._trans_req_gen: int = 0
        self._trans_last_ctx: dict | None = None
        self._ocr_cancel_event: threading.Event | None = None
        self._ocr_gen: int = 0
        self._ocr_running: bool = False
        self._ocr_apply_job: str | None = None

        # Uzaktan Güncelleme Servisi
        self.update_config = UpdateConfigManager()
        self.updater_service = RemoteUpdaterService(self.update_config)
        self._update_dialog: RemoteUpdateDialog | None = None
        self._latest_update_result: UpdateCheckResult | None = None
        self._has_pending_remote_update: bool = False

        # Görsel Önbellekleri ve Zamanlayıcılar
        self._rendered_photos: list[ImageTk.PhotoImage] = []
        self._left_thumbs: dict[int, ImageTk.PhotoImage] = {}
        self._left_thumb_frames: dict[int, tk.Frame] = {}
        self._resize_job: str | None = None
        self._slider_job: str | None = None
        self._last_canvas_size: tuple[int, int] | None = None

        self.tools_window = None

        self._build_top_toolbar()
        self._build_tab_bar()
        self._build_sticky_bar()
        self._build_pen_bar()
        self._build_shape_bar()
        self._build_find_bar()
        self._build_main_split_layout()
        self._build_bottom_status_bar()
        self._build_fullscreen_exit_btn()
        self._build_context_menu()
        self._bind_shortcuts()
        self._sync_sidebar_toggle_buttons()

        self.protocol("WM_DELETE_WINDOW", self._on_app_close)
        if sys.platform == "win32":
            self.after(200, self._setup_windows_drag_drop)
            self.after(750, prewarm_ocr_daemon)
        self.after(2200, self._silent_check_updates_on_startup)
        if initial_pdf and os.path.isfile(initial_pdf):
            self.after(70, lambda p=initial_pdf: self.load_pdf(p))

    def _apply_window_icon(self):
        try:
            ico_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.ico"))
            png_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.png"))
            apply_crisp_window_icon(self, ico_p, png_p, default_children=True)
        except Exception:
            pass

    # ======================== 1. TEK SIRA ÜST ARAÇ ÇUBUĞU ========================
    def _add_toolbar_sep(self, parent, side: str = "left", padx: int = 6, height: int = 22):
        sep = ctk.CTkFrame(parent, width=1, height=height, fg_color=COLORS["border"])
        sep.pack(side=side, padx=padx, pady=6)

    @staticmethod
    def _style_action_btn(btn, active: bool, inactive_fg: str = "transparent", active_style: str = "peach"):
        if active:
            if active_style == "sage":
                fg, hv, bd, tc = COLORS["sage_bg"], COLORS["sage_hover"], COLORS["sage_border"], COLORS["sage_text"]
            elif active_style == "rose":
                fg, hv, bd, tc = COLORS["rose_bg"], COLORS["rose_hover"], COLORS["rose_border"], COLORS["rose_text"]
            else:
                fg, hv, bd, tc = "#FFF3E8", "#FFE6D0", "#F59E0B", "#9A3412"
            btn.configure(fg_color=fg, hover_color=hv, border_width=1, border_color=bd, text_color=tc)
        else:
            btn.configure(
                fg_color=inactive_fg,
                hover_color="#F3EFE8" if inactive_fg == "transparent" else COLORS["sand_hover"],
                border_width=0 if inactive_fg == "transparent" else 1,
                border_color=COLORS["border"] if inactive_fg == "transparent" else COLORS["sand_border"],
                text_color="#2C2622",
            )

    def _make_ribbon_group(self, parent, title: str, has_sep: bool = True) -> ctk.CTkFrame:
        # Tüm şerit kapsayıcılarında açık height=10 verilerek CustomTkinter'ın 200px varsayılan yüksekliği engellenir
        grp_outer = ctk.CTkFrame(parent, height=10, fg_color="transparent")
        grp_outer.pack(side="left", fill="y", padx=(1, 0), pady=2)

        body = ctk.CTkFrame(grp_outer, height=10, fg_color="transparent")
        body.pack(side="left", fill="y", padx=(2, 3))

        tools_row = ctk.CTkFrame(body, height=10, fg_color="transparent")
        tools_row.pack(side="top", fill="both", expand=True)

        ctk.CTkLabel(
            body,
            text=title,
            height=16,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color="#6E6256",
        ).pack(side="bottom", fill="x", pady=(1, 0))

        if has_sep:
            ctk.CTkFrame(grp_outer, width=1, height=10, fg_color="#E2DBD0").pack(side="right", fill="y", padx=(2, 1), pady=(4, 5))

        return tools_row

    def _make_ribbon_big_btn(
        self,
        parent,
        text: str,
        icon_key: str,
        command,
        width: int = 64,
        tooltip: str = "",
        active: bool = False,
    ) -> ctk.CTkButton:
        lg_key = f"lg_{icon_key}"
        img = self.icons.get(lg_key, self.icons[icon_key])
        eff_w = max(width + 2, 58)
        btn = ctk.CTkButton(
            parent,
            text=text,
            image=img,
            compound="top",
            command=command,
            width=eff_w,
            height=68,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )
        btn.pack(side="left", fill="y", padx=1, pady=1)
        self._style_action_btn(btn, active, inactive_fg="transparent")
        if tooltip:
            ModernTooltip(btn, tooltip)
        return btn

    def _make_ribbon_mini_btn(
        self,
        parent,
        text: str,
        icon_key: str,
        command,
        width: int = 86,
        tooltip: str = "",
        active: bool = False,
    ) -> ctk.CTkButton:
        eff_w = max(width + 2, 74)
        btn = ctk.CTkButton(
            parent,
            text=text,
            image=self.icons[icon_key],
            compound="left",
            command=command,
            width=eff_w,
            height=31,
            corner_radius=6,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        btn.pack(side="top", fill="x", pady=1)
        self._style_action_btn(btn, active, inactive_fg="transparent")
        if tooltip:
            ModernTooltip(btn, tooltip)
        return btn

    def _build_top_toolbar(self):
        # 1) Üst Başlık, "Dosya" Açılır Menüsü & Duyarlı İkonlu Sekme Şeridi
        self.ribbon_tabs_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color="#EFECE6",
            border_width=0,
            height=42,
        )
        self.ribbon_tabs_bar.pack(fill="x", side="top")

        self._top_qa_row = ctk.CTkFrame(self.ribbon_tabs_bar, corner_radius=0, fg_color="transparent", height=42)
        self._top_qa_row.pack(side="top", fill="x")

        self._dedicated_tabs_row = ctk.CTkFrame(self.ribbon_tabs_bar, corner_radius=0, fg_color="#E8E3DA", height=38)
        self._ribbon_header_layout_mode: str = ""
        self._ribbon_layout_job: str | None = None
        self._file_menu_popup: ctk.CTkFrame | None = None
        self._file_menu_open: bool = False

        # Sol Hızlı Erişim: Aşağı doğru açılan "Dosya ▾" başlığı + Gezinme
        self._qa_left = ctk.CTkFrame(self._top_qa_row, height=34, fg_color="transparent")
        self._qa_left.pack(side="left", fill="y", padx=(8, 4), pady=4)

        qa_font = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")

        self.btn_file_menu = ctk.CTkButton(
            self._qa_left,
            text="Dosya  ▾",
            image=self.icons["file_menu"],
            compound="left",
            command=self.toggle_file_menu,
            width=108,
            height=33,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color="#EA580C",
            hover_color="#C2410C",
            border_width=0,
            text_color="#FFFFFF",
        )
        self.btn_file_menu.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_file_menu, "Dosya menüsü: Aç, Kaydet, Farklı Kaydet ve araçlar")

        self.btn_toggle_left = ctk.CTkButton(
            self._qa_left,
            text="Gezinme",
            image=self.icons["nav"],
            compound="left",
            command=self.toggle_left_sidebar,
            width=96,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color="transparent",
            hover_color="#E4DFD6",
            border_width=0,
            text_color=COLORS["sand_text"],
        )
        self.btn_toggle_left.pack(side="left", padx=(0, 2))
        ModernTooltip(self.btn_toggle_left, "İçindekiler ve sayfa önizlemelerini aç/kapa (F4)")

        self._qa_sep = ctk.CTkFrame(self._top_qa_row, width=1, height=22, fg_color="#D4CDC2")
        self._qa_sep.pack(side="left", padx=(4, 6), pady=9)

        # Sağ Sabit Hızlı Araçlar, Uzaktan Güncelleme & Bul Kutusu
        self._qa_right = ctk.CTkFrame(self._top_qa_row, height=34, fg_color="transparent")
        self._qa_right.pack(side="right", fill="y", padx=(4, 8), pady=4)

        self.btn_fullscreen = ctk.CTkButton(
            self._qa_right,
            text="",
            image=self.icons["fullscreen"],
            command=self.toggle_fullscreen,
            width=34,
            height=33,
            corner_radius=7,
            fg_color="transparent",
            hover_color="#E4DFD6",
            border_width=0,
        )
        self.btn_fullscreen.pack(side="right", padx=(2, 0))
        ModernTooltip(self.btn_fullscreen, "Tam Ekran Modu (F11)")

        self.btn_toggle_right = ctk.CTkButton(
            self._qa_right,
            text="Çalışma",
            image=self.icons["notes"],
            compound="left",
            command=self.toggle_right_panel,
            width=92,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color="transparent",
            hover_color="#E4DFD6",
            border_width=0,
            text_color=COLORS["sand_text"],
        )
        self.btn_toggle_right.pack(side="right", padx=2)
        ModernTooltip(self.btn_toggle_right, "Not defteri ve çalışma panelini aç/kapa (F8)")

        self.btn_tools_top = ctk.CTkButton(
            self._qa_right,
            text="Araçlar",
            image=self.icons["tools"],
            compound="left",
            command=self.open_pdf_tools_window,
            width=88,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color="#EDE9FE",
            hover_color="#DDD6FE",
            border_width=1,
            border_color="#C4B5FD",
            text_color="#5B21B6",
        )
        self.btn_tools_top.pack(side="right", padx=2)
        ModernTooltip(self.btn_tools_top, "Birleştirme, sayfa düzenleme, küçültme, görsel/Word/OCR dönüştürücü ve filigran")

        self.btn_check_updates = ctk.CTkButton(
            self._qa_right,
            text="Güncelle",
            image=self.icons["update"],
            compound="left",
            command=self.open_update_dialog,
            width=96,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color="#ECFDF5",
            hover_color="#D1FAE5",
            border_width=1,
            border_color="#A7F3D0",
            text_color="#065F46",
        )
        self.btn_check_updates.pack(side="right", padx=2)
        ModernTooltip(self.btn_check_updates, "Güncellemeleri Denetle: Yeni sürümü uzaktan kontrol et ve tek tıkla indir")

        self.btn_find = ctk.CTkButton(
            self._qa_right,
            text="Bul...",
            image=self.icons["search"],
            compound="left",
            command=self.toggle_find_bar,
            width=86,
            height=33,
            corner_radius=7,
            anchor="w",
            font=qa_font,
            fg_color="#FFFFFF",
            hover_color="#F8FAFC",
            border_width=1,
            border_color="#D6CFC4",
            text_color="#475569",
        )
        self.btn_find.pack(side="right", padx=(2, 3))
        ModernTooltip(self.btn_find, "Belgede Metin Ara (Ctrl+F)")

        # Klasik Foxit / PDF-XChange İkonlu Altı Açık Klasör Sekmeleri
        self._tabs_host = ctk.CTkFrame(self.ribbon_tabs_bar, height=36, fg_color="transparent")
        self._tabs_host.pack(in_=self._top_qa_row, side="left", fill="y", pady=(6, 0))

        self.ribbon_tab_btns: dict[str, ctk.CTkButton] = {}
        self._ribbon_tab_wrappers: dict[str, tuple[ctk.CTkFrame, ctk.CTkFrame]] = {}
        self._ribbon_tab_full_specs = {
            "home": ("Giriş", 96),
            "comment": ("Yorum & Not", 136),
            "draw": ("Çizim & Şekil", 138),
            "view": ("Görünüm", 112),
        }
        self._ribbon_tab_compact_specs = {
            "home": ("Giriş", 84),
            "comment": ("Yorum", 92),
            "draw": ("Çizim", 90),
            "view": ("Görünüm", 102),
        }
        tab_icons = {
            "home": self.icons["tab_home"],
            "comment": self.icons["tab_comment"],
            "draw": self.icons["tab_draw"],
            "view": self.icons["tab_view"],
        }
        for key, label in RIBBON_TAB_SPECS:
            full_lbl, full_w = self._ribbon_tab_full_specs.get(key, (label, 102))
            wrap = ctk.CTkFrame(self._tabs_host, width=full_w, height=36, corner_radius=0, fg_color="transparent")
            wrap.pack(side="left", fill="y", padx=(0, 3))
            accent = ctk.CTkFrame(wrap, width=10, height=3, corner_radius=0, fg_color="transparent")
            accent.pack(side="top", fill="x")
            tb = ctk.CTkButton(
                wrap,
                text=full_lbl,
                image=tab_icons.get(key),
                compound="left",
                width=full_w,
                height=33,
                corner_radius=0,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
                command=lambda k=key: self.select_ribbon_tab(k),
            )
            tb.pack(side="bottom")
            self.ribbon_tab_btns[key] = tb
            self._ribbon_tab_wrappers[key] = (wrap, accent)
        self._tabs_host.lift()

        # Aşağı Doğru Genişleyen "Dosya" Açılır Menüsü (Aç / Kaydet / Farklı Kaydet / Araçlar / Güncelle)
        self._build_file_dropdown_menu()

        # 2) İkinci Satır: Klasik Masaüstü Şerit Gövdesi (Tam boy hizalı + yatay kaydırma destekli)
        self.toolbar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color="#FFFFFF",
            border_width=0,
            height=102,
        )
        self.toolbar.pack(fill="x", side="top")
        self.toolbar.pack_propagate(False)
        ctk.CTkFrame(self.toolbar, height=1, corner_radius=0, fg_color="#DDD6CA").pack(side="bottom", fill="x")

        self._btn_rib_scroll_l = ctk.CTkButton(
            self.toolbar,
            text="‹",
            width=22,
            height=90,
            corner_radius=4,
            font=ctk.CTkFont(family=FONT_FAMILY, size=17, weight="bold"),
            fg_color="#F8F5F0",
            hover_color="#EAE4DA",
            text_color="#5C5349",
            command=lambda: self._scroll_ribbon_horizontal(-140),
        )
        self._btn_rib_scroll_r = ctk.CTkButton(
            self.toolbar,
            text="›",
            width=22,
            height=90,
            corner_radius=4,
            font=ctk.CTkFont(family=FONT_FAMILY, size=17, weight="bold"),
            fg_color="#F8F5F0",
            hover_color="#EAE4DA",
            text_color="#5C5349",
            command=lambda: self._scroll_ribbon_horizontal(140),
        )

        self._ribbon_canvas = tk.Canvas(
            self.toolbar,
            bg="#FFFFFF",
            bd=0,
            highlightthickness=0,
            height=101,
        )
        self._ribbon_canvas.pack(side="left", fill="both", expand=True)
        self._ribbon_inner = ctk.CTkFrame(self._ribbon_canvas, height=100, corner_radius=0, fg_color="#FFFFFF")
        self._ribbon_canvas_win = self._ribbon_canvas.create_window(
            (0, 0), window=self._ribbon_inner, anchor="nw", height=100
        )

        self._ribbon_inner.bind("<Configure>", lambda _e: self._update_ribbon_scroll_controls())
        self._ribbon_canvas.bind("<Configure>", self._on_ribbon_canvas_configure)
        self.ribbon_tabs_bar.bind("<Configure>", self._on_ribbon_header_configure)
        self.bind("<ButtonPress-1>", self._on_global_left_press_for_menus, add="+")

        self._ribbon_panels: dict[str, ctk.CTkFrame] = {}
        self._ribbon_mode_btns: dict[str, ctk.CTkButton] = {}
        self.shape_tool_btns: dict[str, ctk.CTkButton] = {}
        self._home_shape_mini_btns: dict[str, ctk.CTkButton] = {}
        self._draw_pen_btn: ctk.CTkButton | None = None
        self._comment_tool_btns: dict[str, ctk.CTkButton] = {}
        self._translate_cfg_btns: list[ctk.CTkButton] = []

        self._build_ribbon_home_tab()
        self._build_ribbon_comment_tab()
        self._build_ribbon_draw_tab()
        self._build_ribbon_view_tab()
        self.select_ribbon_tab("home")
        self.after(30, self._sync_responsive_ribbon_header)

    def _build_file_dropdown_menu(self):
        self._file_menu_popup = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color="#FFFFFF",
            border_width=1,
            border_color="#D6CFC4",
            width=266,
            height=10,
        )
        inner = ctk.CTkFrame(self._file_menu_popup, height=10, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=7, pady=7)

        def _run_and_close(fn):
            def _wrapped():
                self.close_file_menu()
                fn()
            return _wrapped

        def _make_menu_row(
            text: str,
            icon_key: str,
            command,
            shortcut: str = "",
            text_color: str = "#1E293B",
            hover_color: str = "#FFF3E8",
            fg_color: str = "transparent",
        ) -> ctk.CTkButton:
            row = ctk.CTkFrame(inner, height=36, fg_color="transparent")
            row.pack(fill="x", pady=1)
            btn = ctk.CTkButton(
                row,
                text=text,
                image=self.icons[icon_key],
                compound="left",
                command=_run_and_close(command),
                width=248,
                height=34,
                corner_radius=7,
                anchor="w",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                fg_color=fg_color,
                hover_color=hover_color,
                text_color=text_color,
            )
            btn.pack(fill="x")
            if shortcut:
                sc_lbl = ctk.CTkLabel(
                    row,
                    text=shortcut,
                    height=18,
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                    text_color="#78716C",
                    fg_color="transparent",
                )
                sc_lbl.place(relx=1.0, rely=0.5, x=-10, anchor="e")
            return btn

        self.btn_open_top = _make_menu_row(
            "Aç", "open", self.open_pdf_dialog, shortcut="Ctrl+O", text_color="#9A3412", hover_color="#FFEDD5"
        )
        self.btn_save_pdf = _make_menu_row(
            "Kaydet", "save", self.save_pdf_inplace, shortcut="Ctrl+S", text_color=COLORS["sage_text"], hover_color=COLORS["sage_hover"]
        )
        self.btn_save_as = _make_menu_row(
            "Farklı Kaydet", "save_as", self.save_pdf_as, shortcut="Ctrl+Shift+S", text_color="#1E3A8A", hover_color="#DBEAFE"
        )

        ctk.CTkFrame(inner, height=1, fg_color="#EAE3D9").pack(fill="x", padx=6, pady=6)

        _make_menu_row(
            "PDF Araçları (Birleştir / OCR)", "tools", self.open_pdf_tools_window,
            text_color="#5B21B6", hover_color="#EDE9FE",
        )
        _make_menu_row(
            "Güncellemeleri Denetle", "update", self.open_update_dialog,
            text_color="#065F46", hover_color="#ECFDF5",
        )

        ctk.CTkFrame(inner, height=1, fg_color="#EAE3D9").pack(fill="x", padx=6, pady=6)

        self._btn_file_close_tab = _make_menu_row(
            "Aktif Sekmeyi Kapat", "close_tab", lambda: self.close_tab(self._active_tab_id) if self._active_tab_id else None,
            text_color="#991B1B", hover_color="#FEE2E2",
        )

    def open_file_menu(self):
        if self._file_menu_popup is None or not self.winfo_exists():
            return
        self.update_idletasks()
        try:
            scale = max(1.0, float(self._get_widget_scaling()))
        except Exception:
            scale = 1.0
        bx = self.btn_file_menu.winfo_rootx() - self.winfo_rootx()
        by = (self.btn_file_menu.winfo_rooty() - self.winfo_rooty()) + self.btn_file_menu.winfo_height() + 2
        px = max(6, int(round(bx / scale)))
        py = max(36, int(round(by / scale)))
        self._btn_file_close_tab.configure(state="normal" if self._active_tab_id else "disabled")
        self._file_menu_popup.place(x=px, y=py)
        self._file_menu_popup.lift()
        self._file_menu_open = True
        self.btn_file_menu.configure(fg_color="#C2410C")

    def close_file_menu(self):
        if not self._file_menu_open or self._file_menu_popup is None:
            return
        self._file_menu_popup.place_forget()
        self._file_menu_open = False
        if self.btn_file_menu.winfo_exists():
            self.btn_file_menu.configure(fg_color="#EA580C")

    def toggle_file_menu(self):
        if self._file_menu_open:
            self.close_file_menu()
        else:
            self.open_file_menu()

    def _on_global_left_press_for_menus(self, event):
        if not self._file_menu_open or self._file_menu_popup is None:
            return
        w = getattr(event, "widget", None)
        cur = w
        while cur is not None:
            if cur is self._file_menu_popup or cur is self.btn_file_menu:
                return
            cur = getattr(cur, "master", None)
        self.close_file_menu()

    def _build_ribbon_home_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["home"] = panel

        # Grup 1: Gezinti & Seçim
        g_nav = self._make_ribbon_group(panel, "Araçlar")
        self.btn_tool_select = self._make_ribbon_big_btn(
            g_nav, "Seç", "cursor", lambda: self.set_interaction_mode("select"),
            width=58, tooltip="Metin seç; bağlantıları aç, kutu veya notu sürükle", active=True,
        )
        self._make_ribbon_big_btn(
            g_nav, "Geri Dön", "back_nav", self._navigate_back_link,
            width=68, tooltip="Bağlantı/İçindekiler atlamasından önceki konuma dön (Alt+Sol)",
        )

        # Grup 2: Metin, Not & İşaretleme
        g_txt = self._make_ribbon_group(panel, "Düzenle & Not")
        self.btn_tool_edit_text = self._make_ribbon_big_btn(
            g_txt, "Metni\nDüzenle", "edit_text", lambda: self.set_interaction_mode("edit_text"),
            width=70, tooltip="Sayfadaki mevcut satır/cümleye tıklayıp doğrudan değiştir (ESC ile çık)",
        )
        self.btn_tool_freetext = self._make_ribbon_big_btn(
            g_txt, "Metin\nKutusu", "textbox", lambda: self.set_interaction_mode("freetext"),
            width=68, tooltip="Sayfada istediğin yere serbest metin kutusu ekle",
        )
        self.btn_tool_sticky = self._make_ribbon_big_btn(
            g_txt, "Yapışkan\nNot", "sticky", lambda: self.set_interaction_mode("sticky"),
            width=70, tooltip="Sayfaya renkli yapışkan not ekle (ESC ile çık)",
        )
        mk_col = ctk.CTkFrame(g_txt, height=10, fg_color="transparent")
        mk_col.pack(side="left", padx=(3, 1), pady=1)
        self._make_ribbon_mini_btn(
            mk_col, "Vurgula", "markup_highlight", lambda: self._apply_selection_markup("highlight"),
            width=92, tooltip="Seçili metni fosforlu kalemle vurgula",
        )
        self._make_ribbon_mini_btn(
            mk_col, "Altını Çiz", "markup_underline", lambda: self._apply_selection_markup("underline"),
            width=92, tooltip="Seçili metnin altını çiz",
        )

        # Grup 3: Çizim & Geometrik Şekiller (Foxit mini ızgara + Büyük Kalem)
        g_draw = self._make_ribbon_group(panel, "Çizim & Şekil")
        self.btn_tool_pen = self._make_ribbon_big_btn(
            g_draw, "Kalem", "pen", lambda: self.set_interaction_mode("pen"),
            width=60, tooltip="Kalem: Farklı uç tipi, kalınlık ve renklerle serbest çizim yap",
        )
        shape_grid = ctk.CTkFrame(g_draw, height=10, fg_color="transparent")
        shape_grid.pack(side="left", padx=(3, 2), pady=2)
        for idx, (s_key, _s_lbl, s_tip) in enumerate(SHAPE_TOOL_SPECS):
            r_i, c_i = divmod(idx, 3)
            sb_mini = ctk.CTkButton(
                shape_grid,
                text="",
                image=self.icons[f"shape_{s_key}"],
                command=lambda k=s_key: self.set_shape_tool(k),
                width=30,
                height=29,
                corner_radius=6,
            )
            sb_mini.grid(row=r_i, column=c_i, padx=1, pady=1)
            self._style_action_btn(sb_mini, False, inactive_fg="transparent")
            ModernTooltip(sb_mini, s_tip)
            self._home_shape_mini_btns[s_key] = sb_mini

        act_col = ctk.CTkFrame(g_draw, height=10, fg_color="transparent")
        act_col.pack(side="left", padx=(2, 0), pady=1)
        self.btn_home_eraser = self._make_ribbon_mini_btn(
            act_col, "Silgi", "eraser", self.toggle_pen_eraser,
            width=76, tooltip="Çizim, şekil veya ok üzerine tıklayıp sil",
        )
        self._make_ribbon_mini_btn(
            act_col, "Geri Al", "undo", self.undo_last_ink,
            width=76, tooltip="Son çizimi veya eklenen şekli geri al (Ctrl+Z)",
        )

        # Grup 4: Görünüm & Sayfa
        g_view = self._make_ribbon_group(panel, "Sayfa Görünümü")
        self._make_ribbon_big_btn(
            g_view, "Sayfaya\nSığdır", "fit_page", self.set_fit_to_page,
            width=66, tooltip="Sayfayı ekrana sığdırıp ortala (Ctrl+0)",
        )
        self._make_ribbon_big_btn(
            g_view, "Genişliğe\nSığdır", "fit_width", self.set_fit_to_width,
            width=72, tooltip="Sayfayı pencere genişliğine sığdır",
        )
        zm_col = ctk.CTkFrame(g_view, height=10, fg_color="transparent")
        zm_col.pack(side="left", padx=(2, 2), pady=1)
        self._make_ribbon_mini_btn(
            zm_col, "Yakınlaş", "zoom_in", self.zoom_in,
            width=88, tooltip="Yakınlaştır (Ctrl+Artı)",
        )
        self._make_ribbon_mini_btn(
            zm_col, "Uzaklaş", "zoom_out", self.zoom_out,
            width=88, tooltip="Uzaklaştır (Ctrl+Eksi)",
        )
        self._make_ribbon_big_btn(
            g_view, "Döndür", "rotate", self.rotate_current_view,
            width=62, tooltip="Aktif sayfayı 90° sağa döndür",
        )

        # Grup 5: Yapay Zekâ
        g_ai = self._make_ribbon_group(panel, "Yapay Zekâ", has_sep=False)
        self._make_ribbon_big_btn(
            g_ai, "AI\nÇevir", "translate", self.translate_current_selection,
            width=64, tooltip="Seçili metni Yapay Zekâ ile bağlamsal çevir (Ctrl+T)",
        )
        ready = self.translation_config.is_ready()
        self.btn_translate_cfg = self._make_ribbon_big_btn(
            g_ai, "AI\nAyarları", "translate", self.open_translation_settings,
            width=70, tooltip="Yapay Zekâ Çeviri Ayarları (API Key / Ollama / Model)", active=False,
        )
        if ready:
            self.btn_translate_cfg.configure(fg_color="#EEF2FF", hover_color="#E0E7FF", border_width=1, border_color="#C7D2FE")
        self._translate_cfg_btns.append(self.btn_translate_cfg)

    def _build_ribbon_comment_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["comment"] = panel

        g_note = self._make_ribbon_group(panel, "Not & Metin")
        for m_key, m_lbl, icon_k, tip_txt in (
            ("sticky", "Yapışkan\nNot", "sticky", "Sayfaya renkli yapışkan not ekle"),
            ("freetext", "Metin\nKutusu", "textbox", "Sayfaya serbest metin kutusu ekle"),
            ("edit_text", "Metni\nDüzenle", "edit_text", "Mevcut PDF metnine tıklayıp doğrudan düzenle"),
        ):
            cb = self._make_ribbon_big_btn(
                g_note, m_lbl, icon_k, lambda m=m_key: self.set_interaction_mode(m),
                width=70, tooltip=tip_txt,
            )
            self._comment_tool_btns[m_key] = cb

        g_mk = self._make_ribbon_group(panel, "Metin İşaretleri")
        self._make_ribbon_big_btn(
            g_mk, "Vurgula", "markup_highlight", lambda: self._apply_selection_markup("highlight"),
            width=68, tooltip="Seçili metni fosforlu kalemle vurgula",
        )
        self._make_ribbon_big_btn(
            g_mk, "Altını\nÇiz", "markup_underline", lambda: self._apply_selection_markup("underline"),
            width=64, tooltip="Seçili metnin altını çiz",
        )
        self._make_ribbon_big_btn(
            g_mk, "Üstünü\nÇiz", "markup_strikeout", lambda: self._apply_selection_markup("strikeout"),
            width=64, tooltip="Seçili metnin üstünü çiz",
        )

        g_ai = self._make_ribbon_group(panel, "Yapay Zekâ Çeviri")
        self._make_ribbon_big_btn(
            g_ai, "AI Çevir\n(Ctrl+T)", "translate", self.translate_current_selection,
            width=76, tooltip="Seçili metni Yapay Zekâ ile çevir",
        )
        ready = self.translation_config.is_ready()
        btn_c_cfg = self._make_ribbon_big_btn(
            g_ai, "AI\nAyarları", "translate", self.open_translation_settings,
            width=70, tooltip="Yapay Zekâ Çeviri Ayarları (API Key / Ollama / Model)",
        )
        if ready:
            btn_c_cfg.configure(fg_color="#EEF2FF", hover_color="#E0E7FF", border_width=1, border_color="#C7D2FE")
        self._translate_cfg_btns.append(btn_c_cfg)

        g_ocr = self._make_ribbon_group(panel, "Metin Tanıma (OCR)")
        self._make_ribbon_big_btn(
            g_ocr, "Sayfaya\nOCR", "ocr", lambda: self.run_reader_ocr(all_pages=False),
            width=68, tooltip="Windows yerleşik OCR ile taranmış aktif sayfaya seçilebilir/aranabilir metin katmanı ekle",
        )
        ocr_col = ctk.CTkFrame(g_ocr, height=10, fg_color="transparent")
        ocr_col.pack(side="left", padx=(2, 0), pady=1)
        self._make_ribbon_mini_btn(
            ocr_col, "Tüm Belge OCR", "ocr", lambda: self.run_reader_ocr(all_pages=True),
            width=114, tooltip="Belgedeki taranmış sayfalara toplu Windows OCR uygula",
        )
        self._make_ribbon_mini_btn(
            ocr_col, "OCR → Metin", "export_doc", lambda: self.run_reader_ocr(all_pages=True, export_txt=True),
            width=114, tooltip="Taranmış belgeden OCR ile metin çıkarıp .txt olarak kaydet",
        )

        g_exp = self._make_ribbon_group(panel, "Yönetim & Dışa Aktar", has_sep=False)
        self._make_ribbon_big_btn(
            g_exp, "Notları\nAktar (.md)", "export_doc", lambda: self._export_notes_dialog(as_markdown=True),
            width=82, tooltip="Belgedeki tüm yapışkan not, metin kutusu ve vurguları Markdown olarak dışa aktar",
        )
        exp_col = ctk.CTkFrame(g_exp, height=10, fg_color="transparent")
        exp_col.pack(side="left", padx=(3, 0), pady=1)
        self._make_ribbon_mini_btn(
            exp_col, ".txt Çıktı", "export_doc", lambda: self._export_notes_dialog(as_markdown=False),
            width=92, tooltip="Notları düz metin (.txt) olarak dışa aktar",
        )
        self._make_ribbon_mini_btn(
            exp_col, "Not Paneli", "notes", self.toggle_right_panel,
            width=92, tooltip="Sağ çalışma & not defteri panelini aç/kapa (F8)",
        )

    def _build_ribbon_draw_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["draw"] = panel

        g_pen = self._make_ribbon_group(panel, "Serbest Kalem")
        self._draw_pen_btn = self._make_ribbon_big_btn(
            g_pen, "Serbest\nKalem", "pen", lambda: self.set_interaction_mode("pen"),
            width=70, tooltip="Serbest kalem ile çizim yap",
        )
        nib_col1 = ctk.CTkFrame(g_pen, height=10, fg_color="transparent")
        nib_col1.pack(side="left", padx=(3, 1), pady=1)
        nib_col2 = ctk.CTkFrame(g_pen, height=10, fg_color="transparent")
        nib_col2.pack(side="left", padx=(1, 1), pady=1)
        for idx, (nk, n_lbl, n_tip) in enumerate(PEN_NIB_SPECS[:4]):
            target_col = nib_col1 if idx < 2 else nib_col2
            self._make_ribbon_mini_btn(
                target_col, n_lbl, f"nib_{nk}",
                lambda k=nk: (self.set_pen_nib(k), self.set_interaction_mode("pen")),
                width=84, tooltip=n_tip,
            )

        g_shapes = self._make_ribbon_group(panel, "Geometrik Şekiller & Ok Çeşitleri")
        for s_key, s_lbl, s_tip in SHAPE_TOOL_SPECS:
            lbl_2line = s_lbl.replace(" ", "\n", 1)
            sb = self._make_ribbon_big_btn(
                g_shapes, lbl_2line, f"shape_{s_key}", lambda k=s_key: self.set_shape_tool(k),
                width=74 if len(s_lbl) >= 9 else 66, tooltip=s_tip,
            )
            self.shape_tool_btns[s_key] = sb

        g_edit = self._make_ribbon_group(panel, "Düzenle", has_sep=False)
        self.btn_draw_eraser = self._make_ribbon_big_btn(
            g_edit, "Silgi", "eraser", self.toggle_pen_eraser,
            width=62, tooltip="Çizim, şekil veya ok üzerine tıklayıp sil",
        )
        self._make_ribbon_big_btn(
            g_edit, "Geri Al", "undo", self.undo_last_ink,
            width=64, tooltip="Son çizimi veya eklenen şekli geri al (Ctrl+Z)",
        )

    def _build_ribbon_view_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["view"] = panel

        g_layout = self._make_ribbon_group(panel, "Sayfa Düzeni")
        for m_key, m_lbl, m_tip in (
            ("single", "Tek\nSayfa", "Tek Sayfa Görünümü"),
            ("double", "Çift\nSayfa", "İkili Sayfa (Kitap Modu)"),
            ("continuous", "Sürekli\nKaydır", "Sürekli Kayan Sayfalar"),
        ):
            mb = self._make_ribbon_big_btn(
                g_layout, m_lbl, f"mode_{m_key}", lambda m=m_key: self.set_view_mode(m),
                width=70, tooltip=m_tip, active=(m_key == self.view_mode),
            )
            self._ribbon_mode_btns[m_key] = mb

        g_zoom = self._make_ribbon_group(panel, "Yakınlaştırma")
        self._make_ribbon_big_btn(
            g_zoom, "Sayfaya\nSığdır", "fit_page", self.set_fit_to_page,
            width=68, tooltip="Sayfayı ekrana sığdırıp ortala (Ctrl+0)",
        )
        self._make_ribbon_big_btn(
            g_zoom, "Genişliğe\nSığdır", "fit_width", self.set_fit_to_width,
            width=72, tooltip="Sayfayı pencere genişliğine sığdır",
        )
        zm_stack = ctk.CTkFrame(g_zoom, height=10, fg_color="transparent")
        zm_stack.pack(side="left", padx=(3, 1), pady=1)
        self._make_ribbon_mini_btn(zm_stack, "Yakınlaş (+)", "zoom_in", self.zoom_in, width=102, tooltip="Yakınlaştır (Ctrl+Artı)")
        self._make_ribbon_mini_btn(zm_stack, "Uzaklaş (−)", "zoom_out", self.zoom_out, width=102, tooltip="Uzaklaştır (Ctrl+Eksi)")

        btn_100 = ctk.CTkButton(
            g_zoom,
            text="%100",
            command=lambda: self._zoom_to(1.0),
            width=58,
            height=68,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
        )
        btn_100.pack(side="left", fill="y", padx=2, pady=1)
        self._style_action_btn(btn_100, False, inactive_fg="transparent")
        ModernTooltip(btn_100, "Gerçek boyut (%100)")

        g_disp = self._make_ribbon_group(panel, "Ekran & Tema")
        self._make_ribbon_big_btn(
            g_disp, "90°\nDöndür", "rotate", self.rotate_current_view,
            width=66, tooltip="Aktif sayfayı 90° sağa döndür",
        )
        self.btn_reading_theme = self._make_ribbon_big_btn(
            g_disp, f"Tema:\n{READING_THEMES['normal']['label']}", "theme_mode", self.cycle_reading_theme,
            width=70, tooltip="Okuma Modu: Normal → Sepya → Koyu (Ctrl+D)",
        )
        self._make_ribbon_big_btn(
            g_disp, "Tam\nEkran", "fullscreen", self.toggle_fullscreen,
            width=62, tooltip="Tam Ekran Modu (F11)",
        )
        pan_col = ctk.CTkFrame(g_disp, height=10, fg_color="transparent")
        pan_col.pack(side="left", padx=(3, 0), pady=1)
        self._make_ribbon_mini_btn(pan_col, "Sol Gezinme", "nav", self.toggle_left_sidebar, width=104, tooltip="Sol paneli aç/kapa (F4)")
        self._make_ribbon_mini_btn(pan_col, "Sağ Çalışma", "notes", self.toggle_right_panel, width=104, tooltip="Sağ paneli aç/kapa (F8)")

        g_upd = self._make_ribbon_group(panel, "Uygulama", has_sep=False)
        self._make_ribbon_big_btn(
            g_upd, "Güncellemeleri\nDenetle", "update", self.open_update_dialog,
            width=98, tooltip="Yeni bir sürüm olup olmadığını uzaktan kontrol et ve tek tıkla indir",
        )

    def _on_ribbon_header_configure(self, _event=None):
        if self._ribbon_layout_job is not None:
            try:
                self.after_cancel(self._ribbon_layout_job)
            except Exception:
                pass
        self._ribbon_layout_job = self.after(35, self._sync_responsive_ribbon_header)

    def _sync_responsive_ribbon_header(self):
        self._ribbon_layout_job = None
        if not self.winfo_exists() or not hasattr(self, "ribbon_tabs_bar"):
            return
        self.close_file_menu()
        bar_w = int(self.ribbon_tabs_bar.winfo_width() or 0)
        if bar_w <= 10:
            bar_w = int(self.winfo_width() or 1280)
        try:
            scale = max(1.0, float(self.ribbon_tabs_bar._get_widget_scaling()))
        except Exception:
            scale = 1.0

        wide_thresh = int(1150 * scale)
        compact_thresh = int(820 * scale)

        if bar_w >= wide_thresh:
            target_mode = "wide"
        elif bar_w >= compact_thresh:
            target_mode = "stacked"
        else:
            target_mode = "compact"

        if target_mode == self._ribbon_header_layout_mode:
            return
        self._ribbon_header_layout_mode = target_mode

        is_compact = target_mode == "compact"
        spec_map = self._ribbon_tab_compact_specs if is_compact else self._ribbon_tab_full_specs
        for key, btn in self.ribbon_tab_btns.items():
            lbl, w_px = spec_map.get(key, ("", 92))
            if lbl:
                btn.configure(text=lbl, width=w_px)
                wrap, _ = self._ribbon_tab_wrappers[key]
                wrap.configure(width=w_px)

        self.btn_toggle_left.configure(
            text="" if is_compact else "Gezinme",
            width=36 if is_compact else 96,
        )
        self.btn_find.configure(
            text="" if is_compact else "Bul...",
            width=36 if is_compact else 86,
            anchor="center" if is_compact else "w",
        )
        if not getattr(self, "_has_pending_remote_update", False):
            self.btn_check_updates.configure(
                text="" if is_compact else "Güncelle",
                width=36 if is_compact else 96,
            )
        self.btn_toggle_right.configure(
            text="" if is_compact else "Çalışma",
            width=36 if is_compact else 92,
        )

        self._tabs_host.pack_forget()
        if target_mode == "wide":
            if self._dedicated_tabs_row.winfo_manager():
                self._dedicated_tabs_row.pack_forget()
            if not self._qa_sep.winfo_manager():
                self._qa_sep.pack(side="left", padx=(4, 6), pady=9)
            self._tabs_host.pack(in_=self._top_qa_row, side="left", fill="y", pady=(6, 0))
        else:
            if self._qa_sep.winfo_manager():
                self._qa_sep.pack_forget()
            if not self._dedicated_tabs_row.winfo_manager():
                self._dedicated_tabs_row.pack(side="bottom", fill="x")
            self._tabs_host.pack(in_=self._dedicated_tabs_row, side="left", fill="y", padx=(8, 4), pady=(3, 0))
        self._tabs_host.lift()

    def _on_ribbon_canvas_configure(self, event=None):
        if not hasattr(self, "_ribbon_canvas") or not self.winfo_exists():
            return
        if event is not None and event.height > 20:
            self._ribbon_canvas.itemconfigure(self._ribbon_canvas_win, height=event.height - 1)
        self._update_ribbon_scroll_controls()

    def _scroll_ribbon_horizontal(self, delta_px: int):
        if not hasattr(self, "_ribbon_canvas"):
            return
        cv_w = max(1, self._ribbon_canvas.winfo_width())
        inner_w = max(1, self._ribbon_inner.winfo_reqwidth())
        if inner_w <= cv_w:
            return
        cur_left = self._ribbon_canvas.xview()[0] * inner_w
        new_frac = max(0.0, min(1.0, (cur_left + delta_px) / inner_w))
        self._ribbon_canvas.xview_moveto(new_frac)

    def _update_ribbon_scroll_controls(self):
        if not hasattr(self, "_ribbon_canvas") or not self.winfo_exists():
            return
        inner_w = max(1, self._ribbon_inner.winfo_reqwidth())
        cv_h = max(96, self._ribbon_canvas.winfo_height() - 1)
        self._ribbon_canvas.itemconfigure(self._ribbon_canvas_win, height=cv_h)
        self._ribbon_canvas.configure(scrollregion=(0, 0, inner_w, cv_h))
        toolbar_w = max(1, self.toolbar.winfo_width())
        need_scroll = toolbar_w > 40 and inner_w > (toolbar_w - 6)
        if need_scroll:
            if not self._btn_rib_scroll_l.winfo_manager():
                self._btn_rib_scroll_l.pack(side="left", before=self._ribbon_canvas, padx=(2, 1), pady=4)
                self._btn_rib_scroll_r.pack(side="right", before=self._ribbon_canvas, padx=(1, 2), pady=4)
        else:
            if self._btn_rib_scroll_l.winfo_manager():
                self._btn_rib_scroll_l.pack_forget()
                self._btn_rib_scroll_r.pack_forget()
            self._ribbon_canvas.xview_moveto(0.0)

    def select_ribbon_tab(self, tab_key: str):
        if tab_key not in self._ribbon_panels:
            return
        self.close_file_menu()
        self._active_ribbon_tab = tab_key
        for k, panel in self._ribbon_panels.items():
            if k == tab_key:
                panel.pack(fill="both", expand=True, padx=6, pady=(2, 1))
            elif panel.winfo_manager():
                panel.pack_forget()
        for k, btn in self.ribbon_tab_btns.items():
            wrap, accent = self._ribbon_tab_wrappers[k]
            if k == tab_key:
                wrap.configure(fg_color="#FFFFFF")
                accent.configure(fg_color="#EA580C")
                btn.configure(fg_color="#FFFFFF", hover_color="#FFFFFF", text_color="#C2410C")
            else:
                wrap.configure(fg_color="transparent")
                accent.configure(fg_color="transparent")
                btn.configure(fg_color="transparent", hover_color="#DDD7CC", text_color="#334155")
        if hasattr(self, "_ribbon_canvas"):
            self._ribbon_canvas.xview_moveto(0.0)
            self.after_idle(self._update_ribbon_scroll_controls)

    def open_update_dialog(self):
        """Uzaktan güncelleme denetleme ve uygulama penceresini açar."""
        if hasattr(self, "_open_remote_updater_window"):
            self._open_remote_updater_window()

    def _open_draw_tab_shape(self):
        self.select_ribbon_tab("draw")
        self.set_shape_tool(self.shape_kind)

    def _build_tab_bar(self):
        """Sol üstte açık PDF sekmelerini yan yana gösteren sekme çubuğunu oluşturur."""
        self.tab_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["tab_bg"],
            border_width=1,
            border_color=COLORS["border"],
            height=34,
        )
        self.tabs_scroll_inner = ctk.CTkFrame(self.tab_bar, fg_color="transparent")
        self.tabs_scroll_inner.pack(side="left", fill="x", expand=True, padx=(8, 4), pady=3)

    def _render_tab_bar(self):
        for w in self.tabs_scroll_inner.winfo_children():
            w.destroy()
        for tid in self._tab_order:
            t_info = self._tabs.get(tid)
            if not t_info:
                continue
            is_act = tid == self._active_tab_id
            unsaved = self.has_unsaved_annots if is_act else bool(t_info.get("has_unsaved_annots"))
            name = os.path.basename(t_info.get("doc_path") or "Belge.pdf")
            short_n = name if len(name) <= 22 else name[:19] + "..."
            label_txt = f"• {short_n}" if unsaved else short_n

            pill = ctk.CTkFrame(
                self.tabs_scroll_inner,
                corner_radius=8,
                fg_color=COLORS["bg_surface"] if is_act else COLORS["sand_bg"],
                border_width=1.5 if is_act else 1,
                border_color=COLORS["peach_accent"] if is_act else COLORS["sand_border"],
                height=26,
            )
            pill.pack(side="left", padx=(0, 4))

            btn_tab = ctk.CTkButton(
                pill,
                text=label_txt,
                width=24,
                height=22,
                corner_radius=6,
                fg_color="transparent",
                hover_color=COLORS["list_selected"] if is_act else COLORS["sand_hover"],
                text_color=COLORS["text_main"] if is_act else COLORS["text_muted"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold" if is_act else "normal"),
                command=lambda target_id=tid: self.switch_tab(target_id),
            )
            btn_tab.pack(side="left", padx=(4, 1), pady=1)

            btn_x = ctk.CTkButton(
                pill,
                text="✕",
                width=20,
                height=20,
                corner_radius=5,
                fg_color="transparent",
                hover_color=COLORS["rose_bg"],
                text_color=COLORS["text_muted"],
                font=ctk.CTkFont(size=10, weight="bold"),
                command=lambda target_id=tid: self.close_tab(target_id),
            )
            btn_x.pack(side="right", padx=(0, 3), pady=1)

        if self._tab_order:
            btn_new_tab = ctk.CTkButton(
                self.tabs_scroll_inner,
                text="+",
                width=26,
                height=24,
                corner_radius=7,
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["sand_border"],
                text_color=COLORS["sand_text"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=self.open_pdf_dialog,
            )
            btn_new_tab.pack(side="left", padx=(2, 0))
            ModernTooltip(btn_new_tab, "Yeni sekmede başka bir PDF aç (Ctrl+O)")

    # ======================== 2. BAĞLAMSAL YAPIŞKAN NOT ÇUBUĞU ========================
    def _build_sticky_bar(self):
        self.sticky_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            height=34,
        )
        grp = ctk.CTkFrame(self.sticky_bar, fg_color="transparent")
        grp.pack(side="left", padx=12, pady=4)

        ctk.CTkLabel(
            grp,
            text="Yapışkan Not Rengi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.sticky_color_btns: dict[str, ctk.CTkButton] = {}
        for key, info in STICKY_THEMES.items():
            b = ctk.CTkButton(
                grp,
                text="",
                width=20,
                height=20,
                corner_radius=10,
                fg_color=info["hex"],
                hover_color=info["border"],
                border_width=2 if key == self.sticky_color_key else 0,
                border_color=COLORS["text_main"],
                command=lambda k=key: self.set_sticky_color(k),
            )
            b.pack(side="left", padx=3)
            ModernTooltip(b, f"Yapışkan Not Rengi: {info['name']}")
            self.sticky_color_btns[key] = b

        ctk.CTkLabel(
            grp,
            text="  •  Sayfada not eklemek istediğiniz konuma tıklayın (Çıkmak için ESC)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(8, 0))

    def _build_pen_bar(self):
        self.pen_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )

        row_top = ctk.CTkFrame(self.pen_bar, fg_color="transparent")
        row_top.pack(fill="x", padx=12, pady=(4, 2))

        ctk.CTkLabel(
            row_top,
            text="Uç Tipi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.pen_nib_var = ctk.StringVar(value=PEN_NIB_SPECS[0][2])
        self.pen_nib_btns: dict[str, ctk.CTkButton] = {}
        for nib_key, short_lbl, tip_txt in PEN_NIB_SPECS:
            is_active = nib_key == self.pen_nib
            nb = ctk.CTkButton(
                row_top,
                text=short_lbl,
                image=self.icons[f"nib_{nib_key}"],
                compound="left",
                command=lambda k=nib_key: self.set_pen_nib(k),
                width=84,
                height=26,
                corner_radius=8,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color=COLORS["peach_bg"] if is_active else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_active else COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["peach_border"] if is_active else COLORS["sand_border"],
                text_color=COLORS["peach_text"] if is_active else COLORS["sand_text"],
            )
            nb.pack(side="left", padx=2)
            ModernTooltip(nb, tip_txt)
            self.pen_nib_btns[nib_key] = nb

        self.btn_pen_undo = ctk.CTkButton(
            row_top,
            text="↩ Geri Al",
            command=self.undo_last_ink,
            width=82,
            height=26,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_pen_undo.pack(side="right", padx=(6, 0))
        ModernTooltip(self.btn_pen_undo, "Son kalem çizimini veya vurgulamayı geri al (Ctrl+Z)")

        self.btn_pen_eraser = ctk.CTkButton(
            row_top,
            text="Silgi",
            image=self.icons["eraser"],
            compound="left",
            command=self.toggle_pen_eraser,
            width=74,
            height=26,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_pen_eraser.pack(side="right", padx=2)
        ModernTooltip(self.btn_pen_eraser, "Çizilen kalem izlerine tıklayarak veya sürükleyerek silin")

        row_btm = ctk.CTkFrame(self.pen_bar, fg_color="transparent")
        row_btm.pack(fill="x", padx=12, pady=(2, 5))

        ctk.CTkLabel(
            row_btm,
            text="Kalınlık:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.pen_thick_btns: dict[int, ctk.CTkButton] = {}
        for thick_val, tip_txt in PEN_THICKNESS_PRESETS:
            is_act = int(self.pen_width) == thick_val
            tb = ctk.CTkButton(
                row_btm,
                text="",
                image=self.icons[f"thick_{thick_val}"],
                command=lambda v=thick_val: self.set_pen_width(v),
                width=28,
                height=24,
                corner_radius=7,
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
            )
            tb.pack(side="left", padx=2)
            ModernTooltip(tb, tip_txt)
            self.pen_thick_btns[thick_val] = tb

        self.pen_width_slider = ctk.CTkSlider(
            row_btm,
            from_=1,
            to=20,
            number_of_steps=19,
            width=92,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
            command=self._on_pen_width_change,
        )
        self.pen_width_slider.pack(side="left", padx=(6, 4))
        self.pen_width_slider.set(self.pen_width)

        self.lbl_pen_width = ctk.CTkLabel(
            row_btm,
            text=f"{int(self.pen_width)} pt",
            width=36,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_pen_width.pack(side="left", padx=(2, 6))

        self.pen_preview_canvas = tk.Canvas(
            row_btm,
            width=28,
            height=24,
            bg=COLORS["bg_surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.pen_preview_canvas.pack(side="left", padx=(0, 14))
        ModernTooltip(self.pen_preview_canvas, "Aktif kalem ucu ve kalınlık önizlemesi")

        ctk.CTkLabel(
            row_btm,
            text="Renk:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 4))

        self.pen_color_btns: dict[str, ctk.CTkButton] = {}
        for hx, cname in PEN_COLORS:
            cb = ctk.CTkButton(
                row_btm,
                text="",
                width=18,
                height=18,
                corner_radius=9,
                fg_color=hx,
                hover_color=hx,
                border_width=2 if hx == self.pen_color else 0,
                border_color=COLORS["text_main"],
                command=lambda c=hx: self.set_pen_color(c),
            )
            cb.pack(side="left", padx=2)
            ModernTooltip(cb, f"Kalem Rengi: {cname}")
            self.pen_color_btns[hx] = cb

        self.btn_pen_custom_color = ctk.CTkButton(
            row_btm,
            text="🎨",
            width=28,
            height=24,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=12),
            command=self._pick_custom_pen_color,
        )
        self.btn_pen_custom_color.pack(side="left", padx=(4, 0))
        ModernTooltip(self.btn_pen_custom_color, "Özel kalem rengi seç")

        self._update_pen_preview()

    def set_pen_nib(self, nib_key: str):
        self.pen_nib = nib_key
        for k, _, tip in PEN_NIB_SPECS:
            if k == nib_key:
                self.pen_nib_var.set(tip)
                break
        for k, btn in self.pen_nib_btns.items():
            is_act = k == nib_key
            btn.configure(
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
                text_color=COLORS["peach_text"] if is_act else COLORS["sand_text"],
            )
        if self.pen_eraser_mode:
            self.toggle_pen_eraser()
        self._update_pen_preview()

    def _on_pen_nib_change(self, label_or_key: str):
        nib_key = PEN_NIB_TYPES.get(label_or_key, label_or_key if label_or_key in self.pen_nib_btns else "round")
        self.set_pen_nib(nib_key)

    def set_pen_width(self, value: float):
        self.pen_width = max(1.0, round(float(value), 1))
        self.pen_width_slider.set(self.pen_width)
        self._sync_thickness_widgets()

    def _on_pen_width_change(self, value: float):
        self.pen_width = max(1.0, round(float(value), 1))
        self._sync_thickness_widgets()

    def _sync_thickness_widgets(self):
        w_int = int(round(self.pen_width))
        self.lbl_pen_width.configure(text=f"{w_int} pt")
        for val, btn in self.pen_thick_btns.items():
            is_act = w_int == val
            btn.configure(
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
            )
        self._update_pen_preview()

    def _build_shape_bar(self):
        self.shape_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            height=36,
        )
        row = ctk.CTkFrame(self.shape_bar, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(
            row,
            text="Çizgi Kalınlığı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.shape_thick_btns: dict[int, ctk.CTkButton] = {}
        for thick_val, tip_txt in SHAPE_THICKNESS_PRESETS:
            is_act = int(round(self.shape_width)) == thick_val
            tb = ctk.CTkButton(
                row,
                text="",
                image=self.icons[f"thick_{thick_val}"],
                command=lambda v=thick_val: self.set_shape_width(v),
                width=28,
                height=24,
                corner_radius=7,
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
            )
            tb.pack(side="left", padx=2)
            ModernTooltip(tb, tip_txt)
            self.shape_thick_btns[thick_val] = tb

        self.shape_width_slider = ctk.CTkSlider(
            row,
            from_=1,
            to=16,
            number_of_steps=15,
            width=82,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
            command=self._on_shape_width_change,
        )
        self.shape_width_slider.pack(side="left", padx=(6, 4))
        self.shape_width_slider.set(self.shape_width)

        self.lbl_shape_width = ctk.CTkLabel(
            row,
            text=f"{int(round(self.shape_width))} pt",
            width=34,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_shape_width.pack(side="left", padx=(2, 10))

        ctk.CTkLabel(
            row,
            text="Renk:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 4))

        self.shape_color_btns: dict[str, ctk.CTkButton] = {}
        for hx, cname in PEN_COLORS:
            cb = ctk.CTkButton(
                row,
                text="",
                width=18,
                height=18,
                corner_radius=9,
                fg_color=hx,
                hover_color=hx,
                border_width=2 if hx.lower() == self.shape_color.lower() else 0,
                border_color=COLORS["text_main"],
                command=lambda c=hx: self.set_shape_color(c),
            )
            cb.pack(side="left", padx=2)
            ModernTooltip(cb, f"Şekil Rengi: {cname}")
            self.shape_color_btns[hx] = cb

        self.btn_shape_custom_color = ctk.CTkButton(
            row,
            text="🎨",
            width=26,
            height=24,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=12),
            command=self._pick_custom_shape_color,
        )
        self.btn_shape_custom_color.pack(side="left", padx=(4, 10))
        ModernTooltip(self.btn_shape_custom_color, "Özel şekil rengi seç")

        self.btn_shape_dashed = ctk.CTkButton(
            row,
            text="Kesikli",
            width=64,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=self.toggle_shape_dashed,
        )
        self.btn_shape_dashed.pack(side="left", padx=2)
        self._style_action_btn(self.btn_shape_dashed, self.shape_dashed, inactive_fg=COLORS["sand_bg"])
        ModernTooltip(self.btn_shape_dashed, "Kesik çizgili kenar / ok stili")

        self.btn_shape_filled = ctk.CTkButton(
            row,
            text="İçi Dolu",
            width=66,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=self.toggle_shape_filled,
        )
        self.btn_shape_filled.pack(side="left", padx=2)
        self._style_action_btn(self.btn_shape_filled, self.shape_filled, inactive_fg=COLORS["sand_bg"])
        ModernTooltip(self.btn_shape_filled, "Dikdörtgen ve Elips için yarı saydam renk dolgusu")

        btn_shape_undo = ctk.CTkButton(
            row,
            text="↩ Geri Al",
            command=self.undo_last_ink,
            width=76,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_shape_undo.pack(side="right", padx=(4, 0))
        ModernTooltip(btn_shape_undo, "Son şekli veya çizimi geri al (Ctrl+Z)")

        self.btn_shape_eraser = ctk.CTkButton(
            row,
            text="Silgi",
            image=self.icons["eraser"],
            compound="left",
            command=self.toggle_pen_eraser,
            width=68,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_shape_eraser.pack(side="right", padx=2)
        ModernTooltip(self.btn_shape_eraser, "Eklenen şekil, ok veya çizimin kenarına tıklayarak sil")

    def set_shape_tool(self, shape_kind: str):
        self.shape_kind = shape_kind
        if self.pen_eraser_mode:
            self.pen_eraser_mode = False
            self._sync_eraser_buttons()
        self.set_interaction_mode("shape")

    def set_shape_width(self, value: float):
        self.shape_width = max(1.0, round(float(value), 1))
        self.shape_width_slider.set(self.shape_width)
        self._sync_shape_width_widgets()

    def _on_shape_width_change(self, value: float):
        self.shape_width = max(1.0, round(float(value), 1))
        self._sync_shape_width_widgets()

    def _sync_shape_width_widgets(self):
        w_int = int(round(self.shape_width))
        self.lbl_shape_width.configure(text=f"{w_int} pt")
        for val, btn in self.shape_thick_btns.items():
            self._style_action_btn(btn, w_int == val, inactive_fg=COLORS["sand_bg"])

    def set_shape_color(self, hex_color: str):
        self.shape_color = hex_color
        for hx, btn in self.shape_color_btns.items():
            btn.configure(border_width=2 if hx.lower() == hex_color.lower() else 0)
        is_preset = any(hx.lower() == hex_color.lower() for hx in self.shape_color_btns)
        self.btn_shape_custom_color.configure(
            fg_color=COLORS["sand_bg"] if is_preset else hex_color,
            border_color=COLORS["sand_border"] if is_preset else COLORS["text_main"],
        )
        if self.pen_eraser_mode:
            self.toggle_pen_eraser()

    def _pick_custom_shape_color(self):
        _, hex_val = colorchooser.askcolor(color=self.shape_color, title="Şekil Rengi Seçin", parent=self)
        if hex_val:
            self.set_shape_color(hex_val)

    def toggle_shape_dashed(self):
        self.shape_dashed = not self.shape_dashed
        self._style_action_btn(self.btn_shape_dashed, self.shape_dashed, inactive_fg=COLORS["sand_bg"])

    def toggle_shape_filled(self):
        self.shape_filled = not self.shape_filled
        self._style_action_btn(self.btn_shape_filled, self.shape_filled, inactive_fg=COLORS["sand_bg"])

    def _build_find_bar(self):
        self.find_bar = FindBarWidget(
            self,
            on_search=self._run_document_search,
            on_prev=self._find_prev_match,
            on_next=self._find_next_match,
            on_close=self.close_find_bar,
        )

    def _sync_top_bars_visibility(self):
        """Sekmeli şerit üst çubuk, belge sekmeleri ve bağlamsal çubukların yerleşim sırasını yönetir."""
        if self.is_fullscreen:
            for bar in (self.ribbon_tabs_bar, self.toolbar, self.tab_bar, self.sticky_bar, self.pen_bar, self.shape_bar, self.find_bar):
                if bar.winfo_manager():
                    bar.pack_forget()
            return

        if not self.ribbon_tabs_bar.winfo_manager():
            self.ribbon_tabs_bar.pack(fill="x", side="top", before=self.paned_window)
        if not self.toolbar.winfo_manager():
            self.toolbar.pack(fill="x", side="top", before=self.paned_window)

        for bar in (self.tab_bar, self.sticky_bar, self.pen_bar, self.shape_bar, self.find_bar):
            if bar.winfo_manager():
                bar.pack_forget()

        if self._tab_order:
            self.tab_bar.pack(fill="x", side="top", before=self.paned_window)

        if self.interaction_mode == "pen":
            self.pen_bar.pack(fill="x", side="top", before=self.paned_window)
        elif self.interaction_mode == "shape":
            self.shape_bar.pack(fill="x", side="top", before=self.paned_window)
        elif self.interaction_mode == "sticky":
            self.sticky_bar.pack(fill="x", side="top", before=self.paned_window)

        if self._find_bar_visible:
            self.find_bar.pack(fill="x", side="top", before=self.paned_window)

    def toggle_find_bar(self):
        if self._find_bar_visible:
            self.close_find_bar()
        else:
            self.open_find_bar()

    def open_find_bar(self):
        if self.is_fullscreen:
            return
        if not self._find_bar_visible:
            self._find_bar_visible = True
            self._sync_top_bars_visibility()
            self.btn_find.configure(fg_color=COLORS["peach_bg"], border_color=COLORS["peach_border"])
        self.find_bar.focus_search()

    def close_find_bar(self):
        self._find_gen += 1
        self.find_bar.cancel_pending()
        if self._find_bar_visible:
            self._find_bar_visible = False
            self._sync_top_bars_visibility()
            self.btn_find.configure(fg_color="#FFFFFF", border_color="#D6CFC4")
        self._find_matches.clear()
        self._find_current_idx = -1
        self.canvas.delete("find_highlight")
        self.canvas.focus_set()

    def set_pen_color(self, hex_color: str):
        self.pen_color = hex_color
        for hx, btn in self.pen_color_btns.items():
            btn.configure(border_width=2 if hx.lower() == hex_color.lower() else 0)
        is_preset = any(hx.lower() == hex_color.lower() for hx in self.pen_color_btns)
        self.btn_pen_custom_color.configure(
            fg_color=COLORS["sand_bg"] if is_preset else hex_color,
            border_color=COLORS["sand_border"] if is_preset else COLORS["text_main"],
        )
        if self.pen_eraser_mode:
            self.toggle_pen_eraser()
        self._update_pen_preview()

    def _pick_custom_pen_color(self):
        _, hex_val = colorchooser.askcolor(color=self.pen_color, title="Kalem Rengi Seçin", parent=self)
        if hex_val:
            self.set_pen_color(hex_val)

    def _sync_eraser_buttons(self):
        for btn_attr, inact_fg in (
            ("btn_pen_eraser", COLORS["sand_bg"]),
            ("btn_shape_eraser", COLORS["sand_bg"]),
            ("btn_draw_eraser", "transparent"),
            ("btn_home_eraser", "transparent"),
        ):
            btn = getattr(self, btn_attr, None)
            if btn is not None:
                self._style_action_btn(
                    btn,
                    self.pen_eraser_mode,
                    inactive_fg=inact_fg,
                    active_style="rose",
                )

    def toggle_pen_eraser(self):
        self.pen_eraser_mode = not self.pen_eraser_mode
        self._sync_eraser_buttons()
        if self.pen_eraser_mode:
            if self.interaction_mode in ("pen", "shape"):
                self.canvas.configure(cursor="circle")
                self.status_label.configure(text="Silgi Modu: Silmek istediğiniz çizim, şekil veya oka tıklayın.")
        else:
            if self.interaction_mode == "pen":
                self.canvas.configure(cursor="pencil")
                self.status_label.configure(text="Kalem Modu: Sayfada istediğiniz yere çizim yapın (Geri al: Ctrl+Z, Çıkış: ESC).")
            elif self.interaction_mode == "shape":
                self.canvas.configure(cursor="tcross")
                shape_lbl = dict((k, lbl) for k, lbl, _ in SHAPE_TOOL_SPECS).get(self.shape_kind, "Şekil")
                self.status_label.configure(text=f"Şekil Modu ({shape_lbl}): Sürükleyerek ekleyin (Shift: Orantılı/45°, Çıkış: ESC).")

    def _update_pen_preview(self):
        if not hasattr(self, "pen_preview_canvas"):
            return
        c = self.pen_preview_canvas
        c.delete("all")
        w, h = 28, 24
        cx, cy = w / 2, h / 2
        if self.pen_nib == "calligraphy":
            r = min(8.0, max(2.5, self.pen_width * 0.55))
            c.create_polygon(cx - r, cy + r * 0.5, cx + r * 0.3, cy - r * 0.8, cx + r, cy - r * 0.5, cx - r * 0.3, cy + r * 0.8, fill=self.pen_color, outline=self.pen_color)
        elif self.pen_nib == "highlighter":
            bar_h = min(14.0, max(6.0, self.pen_width * 0.85))
            c.create_rectangle(4, cy - bar_h / 2, w - 4, cy + bar_h / 2, fill=self.pen_color, outline="", stipple="gray50")
        elif self.pen_nib == "dashed":
            lw = min(6.0, max(1.5, self.pen_width * 0.45))
            c.create_line(3, cy, w - 3, cy, fill=self.pen_color, width=lw, dash=(5, 3), capstyle=tk.ROUND)
        elif self.pen_nib == "dotted":
            lw = min(6.0, max(1.5, self.pen_width * 0.45))
            c.create_line(4, cy, w - 3, cy, fill=self.pen_color, width=lw, dash=(1, 4), capstyle=tk.ROUND)
        else:
            r = min(9.0, max(1.5, self.pen_width * 0.5))
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=self.pen_color, outline="")

    def set_sticky_color(self, color_key: str):
        self.sticky_color_key = color_key
        for k, btn in self.sticky_color_btns.items():
            btn.configure(border_width=2 if k == color_key else 0)
        if self.interaction_mode != "sticky":
            self.set_interaction_mode("sticky")

    def _cancel_active_stroke(self):
        self._active_stroke = None
        self._active_shape = None
        self._erasing_drag = False
        if hasattr(self, "canvas"):
            self.canvas.delete("active_ink_preview")
            self.canvas.delete("active_shape_preview")

    def set_interaction_mode(self, mode: str):
        self.interaction_mode = mode
        self._close_freetext_editor()
        self._cancel_active_stroke()
        self.canvas.delete("annot_hover")
        self.canvas.delete("link_hover")
        self._last_hover_xref = None
        self._last_hover_link = None

        mapping = {
            "select": self.btn_tool_select,
            "edit_text": self.btn_tool_edit_text,
            "freetext": self.btn_tool_freetext,
            "sticky": self.btn_tool_sticky,
            "pen": self.btn_tool_pen,
        }
        for m, btn in mapping.items():
            self._style_action_btn(btn, m == mode, inactive_fg="transparent")

        if getattr(self, "_draw_pen_btn", None) is not None:
            self._style_action_btn(self._draw_pen_btn, mode == "pen", inactive_fg="transparent")
        for sk, sbtn in getattr(self, "shape_tool_btns", {}).items():
            self._style_action_btn(sbtn, mode == "shape" and sk == self.shape_kind, inactive_fg="transparent")
        for sk, sbtn in getattr(self, "_home_shape_mini_btns", {}).items():
            self._style_action_btn(sbtn, mode == "shape" and sk == self.shape_kind, inactive_fg="transparent")
        for cm, cbtn in getattr(self, "_comment_tool_btns", {}).items():
            self._style_action_btn(cbtn, cm == mode, inactive_fg="transparent")

        if mode not in ("pen", "shape") and self.pen_eraser_mode:
            self.pen_eraser_mode = False
            self._sync_eraser_buttons()
        self._sync_top_bars_visibility()

        if mode == "select":
            self.canvas.configure(cursor="xterm")
            self.status_label.configure(text="Metin Seç modu: Metin seçin veya kutu/not kenarından tutup taşıyın.")
        elif mode == "edit_text":
            self.canvas.configure(cursor="xterm")
            self.status_label.configure(text="Metin Düzenle Modu: PDF içindeki herhangi bir satır/cümleye tıklayıp metni değiştirin (ESC ile çık).")
        elif mode == "freetext":
            self.canvas.configure(cursor="tcross")
            self.status_label.configure(text="Metin Kutusu Modu: Boş yere tıklayıp yazın; kutu kenarından sürükleyip taşıyabilirsiniz (ESC ile çık).")
        elif mode == "sticky":
            self.canvas.configure(cursor="plus")
            self.status_label.configure(text="Yapışkan Not Modu: Sayfada istediğiniz yere tıklayıp modern not bırakın (ESC ile çık).")
        elif mode == "shape":
            if self.pen_eraser_mode:
                self.canvas.configure(cursor="circle")
                self.status_label.configure(text="Silgi Modu: Silmek istediğiniz şekil, ok veya çizime tıklayın.")
            else:
                self.canvas.configure(cursor="tcross")
                shape_lbl = dict((k, lbl) for k, lbl, _ in SHAPE_TOOL_SPECS).get(self.shape_kind, "Şekil")
                self.status_label.configure(text=f"Şekil Modu ({shape_lbl}): Sürükleyerek çizin (Shift: Orantılı/45°, Geri al: Ctrl+Z, Çıkış: ESC).")
        elif mode == "pen":
            if self.pen_eraser_mode:
                self.canvas.configure(cursor="circle")
                self.status_label.configure(text="Silgi Modu: Silmek istediğiniz kalem çizgisine tıklayın veya üzerinden geçin.")
            else:
                self.canvas.configure(cursor="pencil")
                self.status_label.configure(text="Kalem Modu: Sayfada istediğiniz yere çizim yapın (Geri al: Ctrl+Z, Çıkış: ESC).")

    def _set_canvas_cursor(self, cursor_name: str):
        if cursor_name != self._current_canvas_cursor:
            self._current_canvas_cursor = cursor_name
            self.canvas.configure(cursor=cursor_name)

    def _mark_unsaved(self, state: bool = True, force_ui: bool = False):
        prev = self.has_unsaved_annots
        self.has_unsaved_annots = state
        tab_changed = False
        if self._active_tab_id and self._active_tab_id in self._tabs:
            if self._tabs[self._active_tab_id].get("has_unsaved_annots") != state:
                self._tabs[self._active_tab_id]["has_unsaved_annots"] = state
                tab_changed = True
        if prev == state and not tab_changed and not force_ui:
            return
        if tab_changed or force_ui:
            self._render_tab_bar()
        self.lbl_unsaved.configure(text="• Kaydedilmemiş" if state else "")
        if state:
            self.btn_save_pdf.configure(
                text="• Kaydet",
                fg_color="#FEF3C7",
                hover_color="#FDE68A",
                border_width=1,
                border_color="#F59E0B",
                text_color="#92400E",
            )
        else:
            self.btn_save_pdf.configure(
                text="Kaydet",
                fg_color="transparent",
                hover_color=COLORS["sage_hover"],
                border_width=0,
                border_color=COLORS["sage_border"],
                text_color=COLORS["sage_text"],
            )

    # ======================== 3. GENİŞLİĞİ AYARLANABİLİR SPLIT DÜZENİ ========================
    def _build_main_split_layout(self):
        self.paned_window = ttk.PanedWindow(self, orient="horizontal")
        self.paned_window.pack(fill="both", expand=True)

        self.left_sidebar = ctk.CTkFrame(
            self.paned_window,
            width=250,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self._build_left_sidebar_content()

        self.center_viewer_frame = tk.Frame(self.paned_window, bg=COLORS["border"])
        self.canvas = tk.Canvas(
            self.center_viewer_frame,
            bg=COLORS["bg_card"],
            bd=0,
            highlightthickness=0,
            relief="flat",
            cursor="xterm",
        )
        self.v_scrollbar = ttk.Scrollbar(self.center_viewer_frame, orient="vertical", command=self._on_v_scrollbar_cmd)
        self.h_scrollbar = ttk.Scrollbar(self.center_viewer_frame, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.h_scrollbar.set, yscrollcommand=self._on_canvas_yscroll_set)

        self.v_scrollbar.pack(side="right", fill="y")
        self.h_scrollbar.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.right_panel = ctk.CTkFrame(
            self.paned_window,
            width=336,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self._build_right_panel_content()

        # Varsayılan olarak hem Gezinme (sol) hem Çalışma Paneli (sağ) kapalı başlar.
        self.paned_window.add(self.center_viewer_frame, weight=1)

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<ButtonPress-1>", self._on_canvas_left_down)
        self.canvas.bind("<B1-Motion>", self._on_selection_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_selection_end)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<Motion>", self._on_canvas_hover)
        self.canvas.bind("<Button-3>", self._show_context_menu)
        self.canvas.bind("<ButtonPress-2>", self._on_pan_start)
        self.canvas.bind("<B2-Motion>", self._on_pan_move)
        self.canvas.bind("<ButtonRelease-2>", self._on_pan_end)

    def _build_left_sidebar_content(self):
        self.left_tabs = ctk.CTkTabview(
            self.left_sidebar,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            segmented_button_fg_color=COLORS["tab_bg"],
            segmented_button_selected_color=COLORS["peach_bg"],
            segmented_button_selected_hover_color=COLORS["peach_hover"],
            segmented_button_unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
        )
        self.left_tabs.pack(fill="both", expand=True, padx=6, pady=4)

        self.tab_toc = self.left_tabs.add("  İçindekiler  ")
        self.tab_thumbs = self.left_tabs.add("  Sayfalar  ")

        # İçindekiler filtre + daralt/genişlet çubuğu
        toc_ctrl = ctk.CTkFrame(self.tab_toc, fg_color="transparent")
        toc_ctrl.pack(fill="x", padx=4, pady=(4, 2))

        self.toc_search_var = tk.StringVar(value="")
        self.toc_search_entry = ctk.CTkEntry(
            toc_ctrl,
            textvariable=self.toc_search_var,
            placeholder_text="Başlık filtrele...",
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            fg_color="#FFFFFF",
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.toc_search_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.toc_search_entry.bind("<KeyRelease>", self._on_toc_search_key)

        self.btn_toc_expand = ctk.CTkButton(
            toc_ctrl,
            text="▾",
            command=self._toggle_toc_expand_all,
            width=26,
            height=26,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.btn_toc_expand.pack(side="right")
        ModernTooltip(self.btn_toc_expand, "Tüm alt başlıkları genişlet / daralt")

        self.lbl_toc_source = ctk.CTkLabel(
            self.tab_toc,
            text="",
            height=16,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
        )
        self.lbl_toc_source.pack(fill="x", padx=6, pady=(0, 2))

        toc_tree_wrap = tk.Frame(self.tab_toc, bg=COLORS["bg_surface"])
        toc_tree_wrap.pack(fill="both", expand=True, padx=2, pady=(0, 2))

        style = ttk.Style()
        style.configure(
            "Toc.Treeview",
            font=(FONT_FAMILY, 10),
            rowheight=25,
            background="#FFFFFF",
            fieldbackground="#FFFFFF",
            foreground=COLORS["text_main"],
        )
        style.map(
            "Toc.Treeview",
            background=[("selected", COLORS["peach_bg"])],
            foreground=[("selected", COLORS["text_main"])],
        )
        style.configure(
            "Toc.Treeview.Heading",
            font=(FONT_FAMILY, 9, "bold"),
            foreground=COLORS["text_muted"],
        )

        self.toc_tree = ttk.Treeview(
            toc_tree_wrap,
            style="Toc.Treeview",
            columns=("page",),
            selectmode="browse",
            show="tree headings",
        )
        self.toc_tree.heading("#0", text="Başlık", anchor="w")
        self.toc_tree.heading("page", text="S.", anchor="e")
        self.toc_tree.column("#0", width=165, minwidth=110, stretch=True)
        self.toc_tree.column("page", width=42, minwidth=36, stretch=False, anchor="e")

        toc_scroll = ttk.Scrollbar(toc_tree_wrap, orient="vertical", command=self.toc_tree.yview)
        self.toc_tree.configure(yscrollcommand=toc_scroll.set)

        toc_scroll.pack(side="right", fill="y")
        self.toc_tree.pack(side="left", fill="both", expand=True)
        self.toc_tree.bind("<ButtonRelease-1>", self._on_toc_mouse_release)
        self.toc_tree.bind("<Double-1>", self._on_toc_click)
        self.toc_tree.bind("<Return>", self._on_toc_click)

        self.thumbs_canvas = tk.Canvas(self.tab_thumbs, bg=COLORS["bg_surface"], bd=0, highlightthickness=0)
        thumbs_scroll = ttk.Scrollbar(self.tab_thumbs, orient="vertical", command=self.thumbs_canvas.yview)
        self.thumbs_canvas.configure(yscrollcommand=thumbs_scroll.set)

        self.thumbs_inner = tk.Frame(self.thumbs_canvas, bg=COLORS["bg_surface"])
        self.thumbs_canvas.create_window((0, 0), window=self.thumbs_inner, anchor="nw")
        self.thumbs_inner.bind("<Configure>", lambda _e: self.thumbs_canvas.configure(scrollregion=self.thumbs_canvas.bbox("all")))
        self.thumbs_canvas.bind("<MouseWheel>", self._on_thumbs_wheel)
        self.thumbs_inner.bind("<MouseWheel>", self._on_thumbs_wheel)

        thumbs_scroll.pack(side="right", fill="y")
        self.thumbs_canvas.pack(side="left", fill="both", expand=True)

    def _on_thumbs_wheel(self, event):
        self.thumbs_canvas.yview_scroll(int(-1 * (event.delta / 120)) or (-1 if event.delta > 0 else 1), "units")
        if self.thumbs_canvas.yview()[1] > 0.80:
            self._load_next_thumbnail_batch()
        return "break"

    def _build_right_panel_content(self):
        self.right_tabs = ctk.CTkTabview(
            self.right_panel,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            segmented_button_fg_color=COLORS["tab_bg"],
            segmented_button_selected_color=COLORS["peach_bg"],
            segmented_button_selected_hover_color=COLORS["peach_hover"],
            segmented_button_unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
            command=self._on_right_tab_changed,
        )
        self.right_tabs.pack(fill="both", expand=True, padx=6, pady=4)

        self.tab_r_pad = self.right_tabs.add("Not Defteri")
        self.tab_r_notes = self.right_tabs.add("Notlar & Özet")
        self.tab_r_terms = self.right_tabs.add("Terim & Geçmiş")

        # 1) Hızlı Not Defteri Sekmesi
        ctk.CTkLabel(
            self.tab_r_pad,
            text="Kişisel Çalışma Notları",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=8, pady=(6, 3))

        pad_top = ctk.CTkFrame(self.tab_r_pad, fg_color="transparent")
        pad_top.pack(fill="x", padx=6, pady=(0, 5))

        ctk.CTkButton(
            pad_top,
            text="📋 Kopyala",
            command=self._copy_notepad_text,
            width=74,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="left")

        ctk.CTkButton(
            pad_top,
            text="📝 .txt",
            command=lambda: self._export_notepad_dialog(as_markdown=False),
            width=54,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=(3, 0))

        ctk.CTkButton(
            pad_top,
            text="📄 Dışa Aktar (.md)",
            command=lambda: self._export_notepad_dialog(as_markdown=True),
            width=114,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
        ).pack(side="right")

        self.note_box = ctk.CTkTextbox(
            self.tab_r_pad,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color="#FFFFFF",
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.note_box.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.note_box.insert(
            "1.0",
            "Hızlı Notlar:\n- Değişiklikler Ctrl+S ile asıl PDF üzerine yazılır.\n- Metin kutusu / Yapışkan not modundan çıkmak için ESC'ye basabilirsiniz.",
        )

        # 2) Belgedeki Tüm Notlar, Vurgular & Markdown Dışa Aktarma Sekmesi
        notes_top = ctk.CTkFrame(self.tab_r_notes, fg_color="transparent")
        notes_top.pack(fill="x", padx=6, pady=(6, 4))

        ctk.CTkButton(
            notes_top,
            text="🔄 Yenile",
            command=self._refresh_notes_summary_panel,
            width=66,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="left")

        ctk.CTkButton(
            notes_top,
            text="📝 .txt",
            command=lambda: self._export_notes_dialog(as_markdown=False),
            width=54,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=(3, 0))

        ctk.CTkButton(
            notes_top,
            text="📄 Dışa Aktar (.md)",
            command=lambda: self._export_notes_dialog(as_markdown=True),
            width=114,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
        ).pack(side="right")

        self.lbl_notes_count = ctk.CTkLabel(
            self.tab_r_notes,
            text="Henüz belge yüklenmedi",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_notes_count.pack(fill="x", padx=8, pady=(0, 4))

        self.notes_list_frame = ctk.CTkScrollableFrame(
            self.tab_r_notes,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.notes_list_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))

        # 3) Belge Terim Sözlüğü & Çeviri Geçmişi Sekmesi
        ctk.CTkLabel(
            self.tab_r_terms,
            text="Belge Terim Sözlüğü (AI Tutarlılık)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=6, pady=(6, 3))

        gl_add = ctk.CTkFrame(self.tab_r_terms, fg_color="transparent")
        gl_add.pack(fill="x", padx=6, pady=(0, 4))
        self.entry_glossary_src = ctk.CTkEntry(
            gl_add,
            placeholder_text="Kaynak terim...",
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            fg_color="#FFFFFF",
            border_color=COLORS["sand_border"],
        )
        self.entry_glossary_src.pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.entry_glossary_tgt = ctk.CTkEntry(
            gl_add,
            placeholder_text="Karşılık...",
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            fg_color="#FFFFFF",
            border_color=COLORS["sand_border"],
        )
        self.entry_glossary_tgt.pack(side="left", fill="x", expand=True, padx=(0, 3))
        ctk.CTkButton(
            gl_add,
            text="+",
            width=26,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._add_glossary_from_panel,
        ).pack(side="right")

        self.glossary_list_frame = ctk.CTkScrollableFrame(
            self.tab_r_terms,
            height=135,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.glossary_list_frame.pack(fill="x", padx=4, pady=(0, 8))

        hist_hdr = ctk.CTkFrame(self.tab_r_terms, fg_color="transparent")
        hist_hdr.pack(fill="x", padx=6, pady=(2, 3))
        ctk.CTkLabel(
            hist_hdr,
            text="Çeviri & Açıklama Geçmişi",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")
        ctk.CTkButton(
            hist_hdr,
            text="Temizle",
            width=54,
            height=22,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            command=self._clear_translation_history,
        ).pack(side="right")

        self.history_list_frame = ctk.CTkScrollableFrame(
            self.tab_r_terms,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.history_list_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))

    def _doc_cache_key(self) -> str:
        doc_title = ""
        if self.doc is not None:
            doc_title = (self.doc.metadata or {}).get("title") or ""
        return TranslationCache.normalize_doc_key(self.doc_path, doc_title)

    def _get_cached_document_annotations(self) -> list[dict]:
        if self.doc is None:
            return []
        if self._page_annot_summary_cache is None:
            cache: dict[int, list[dict]] = {}
            for p_i in range(self.total_pages):
                pg = self.doc[p_i]
                cache[p_i] = collect_page_annotation_items(pg, p_i, self._sticky_cache, self._freetext_meta)
                del pg
            self._page_annot_summary_cache = cache
        items: list[dict] = []
        for p_i in range(self.total_pages):
            page_items = self._page_annot_summary_cache.get(p_i)
            if page_items:
                items.extend(page_items)
        return items

    def _on_right_tab_changed(self):
        if self._notes_summary_dirty and self.right_tabs.get() == "Notlar & Özet":
            self._refresh_notes_summary_panel()

    def _refresh_right_panel_tabs(self):
        if str(self.right_panel) not in self.paned_window.panes():
            self._notes_summary_dirty = True
            return
        if self.right_tabs.get() == "Notlar & Özet":
            self._refresh_notes_summary_panel()
        else:
            self._notes_summary_dirty = True
        self._refresh_glossary_and_history_panel()

    def _refresh_notes_summary_panel(self):
        self._notes_summary_dirty = False
        for w in self.notes_list_frame.winfo_children():
            w.destroy()
        if self.doc is None:
            self.lbl_notes_count.configure(text="Henüz PDF açık değil")
            return
        items = self._get_cached_document_annotations()
        self.lbl_notes_count.configure(text=f"Toplam {len(items)} not / vurgu bulundu (tıkla → sayfaya git)")
        if not items:
            ctk.CTkLabel(
                self.notes_list_frame,
                text="Bu PDF üzerinde henüz not, metin kutusu veya vurgu bulunmuyor.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_muted"],
                wraplength=250,
            ).pack(padx=8, pady=12)
            return

        badge_colors = {
            "ai_sticky": ("#EEF2FF", "#3730A3"),
            "sticky": ("#FEF3C7", "#92400E"),
            "freetext": ("#E0F2FE", "#0369A1"),
            "highlight": ("#FEF08A", "#713F12"),
            "underline": ("#DBEAFE", "#1E3A8A"),
            "strikeout": ("#FEE2E2", "#991B1B"),
            "ink": ("#F3E8FF", "#6B21A8"),
            "shape": ("#E0E7FF", "#3730A3"),
        }
        for item in items:
            bg_c, fg_c = badge_colors.get(item["kind"], (COLORS["sand_bg"], COLORS["text_main"]))
            preview = " ".join(item["text"].split())
            if len(preview) > 110:
                preview = preview[:107] + "..."
            card = ctk.CTkFrame(
                self.notes_list_frame,
                fg_color="#FFFFFF",
                corner_radius=7,
                border_width=1,
                border_color=COLORS["border"],
            )
            card.pack(fill="x", padx=2, pady=3)
            btn = ctk.CTkButton(
                card,
                text=f"S.{item['page_idx'] + 1} • {item['kind_label']}",
                height=22,
                corner_radius=5,
                anchor="w",
                fg_color=bg_c,
                hover_color=COLORS["peach_hover"],
                text_color=fg_c,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                command=lambda p=item["page_idx"]: self.go_to_page(p),
            )
            btn.pack(fill="x", padx=5, pady=(4, 2))
            lbl = ctk.CTkLabel(
                card,
                text=preview,
                anchor="w",
                justify="left",
                wraplength=260,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_main"],
            )
            lbl.pack(fill="x", padx=6, pady=(0, 5))
            lbl.bind("<Button-1>", lambda _e, p=item["page_idx"]: self.go_to_page(p))

    def _export_notes_dialog(self, as_markdown: bool = True):
        if self.doc is None:
            messagebox.showwarning("Uyarı", "Dışa aktarılacak açık bir PDF belgesi yok.")
            return
        items = self._get_cached_document_annotations()
        doc_title = (self.doc.metadata or {}).get("title") or (
            os.path.splitext(os.path.basename(self.doc_path))[0] if self.doc_path else "PDF_Notlari"
        )
        content = format_annotations_export(doc_title, items, as_markdown=as_markdown)
        ext = ".md" if as_markdown else ".txt"
        ftype = [("Markdown Dosyası", "*.md")] if as_markdown else [("Metin Dosyası", "*.txt")]
        out_path = filedialog.asksaveasfilename(
            title="Okuma Notlarını ve Vurguları Dışa Aktar",
            defaultextension=ext,
            initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
            initialfile=f"{os.path.splitext(os.path.basename(self.doc_path or 'notlar'))[0]}_notlar{ext}",
            filetypes=ftype,
        )
        if not out_path:
            return
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(content)
        self.status_label.configure(text=f"✓ {len(items)} not ve vurgu dışa aktarıldı: {os.path.basename(out_path)}")

    def _build_notepad_export_content(self, raw_notes: str, as_markdown: bool = True) -> str:
        if self.doc is not None:
            doc_title = (self.doc.metadata or {}).get("title") or (
                os.path.splitext(os.path.basename(self.doc_path))[0] if self.doc_path else "PDF_Belgesi"
            )
        else:
            doc_title = "Kişisel Çalışma Notları"
        if as_markdown:
            return f"# {doc_title} — Kişisel Çalışma Notları\n\n{raw_notes}\n"
        return f"{doc_title} — Kişisel Çalışma Notları\n{'=' * 44}\n\n{raw_notes}\n"

    def _copy_notepad_text(self):
        raw_notes = self.note_box.get("1.0", "end-1c").strip()
        if not raw_notes:
            messagebox.showwarning("Uyarı", "Kopyalanacak kişisel çalışma notu bulunamadı.")
            return
        self.clipboard_clear()
        self.clipboard_append(raw_notes)
        self.status_label.configure(text="✓ Kişisel çalışma notları panoya kopyalandı.")

    def _export_notepad_dialog(self, as_markdown: bool = True, out_path: str | None = None):
        raw_notes = self.note_box.get("1.0", "end-1c").strip()
        if not raw_notes:
            messagebox.showwarning("Uyarı", "Dışa aktarılacak kişisel çalışma notu bulunamadı.")
            return
        base_stem = (
            os.path.splitext(os.path.basename(self.doc_path))[0]
            if (self.doc is not None and self.doc_path)
            else "calisma_notlari"
        )
        ext = ".md" if as_markdown else ".txt"
        ftype = [("Markdown Dosyası", "*.md")] if as_markdown else [("Metin Dosyası", "*.txt")]
        target_path = out_path or filedialog.asksaveasfilename(
            title="Kişisel Çalışma Notlarını Dışa Aktar",
            defaultextension=ext,
            initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
            initialfile=f"{base_stem}_kisisel_notlar{ext}",
            filetypes=ftype,
        )
        if not target_path:
            return
        content = self._build_notepad_export_content(raw_notes, as_markdown=as_markdown)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(content)
        self.status_label.configure(text=f"✓ Kişisel çalışma notları dışa aktarıldı: {os.path.basename(target_path)}")

    def _add_glossary_from_panel(self):
        if self.doc is None:
            return
        src = self.entry_glossary_src.get().strip()
        tgt = self.entry_glossary_tgt.get().strip()
        if not src or not tgt:
            return
        self.translation_cache.set_glossary_term(self._doc_cache_key(), src, tgt)
        self.entry_glossary_src.delete(0, "end")
        self.entry_glossary_tgt.delete(0, "end")
        self._refresh_glossary_and_history_panel()
        self.status_label.configure(text=f"✓ Sözlüğe eklendi: {src} → {tgt}")

    def _remove_glossary_entry(self, src_term: str):
        if self.doc is None:
            return
        self.translation_cache.remove_glossary_term(self._doc_cache_key(), src_term)
        self._refresh_glossary_and_history_panel()

    def _clear_translation_history(self):
        if self.doc is None:
            return
        self.translation_cache.clear_history(self._doc_cache_key())
        self._refresh_glossary_and_history_panel()

    def _refresh_glossary_and_history_panel(self):
        for w in self.glossary_list_frame.winfo_children():
            w.destroy()
        for w in self.history_list_frame.winfo_children():
            w.destroy()

        if self.doc is None:
            return
        doc_key = self._doc_cache_key()
        terms = self.translation_cache.get_glossary_terms(doc_key)
        if not terms:
            ctk.CTkLabel(
                self.glossary_list_frame,
                text="Henüz terim eklenmedi.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_muted"],
            ).pack(padx=6, pady=6)
        else:
            for src_t, tgt_t in terms:
                row = ctk.CTkFrame(self.glossary_list_frame, fg_color="#FFFFFF", corner_radius=6)
                row.pack(fill="x", padx=2, pady=2)
                ctk.CTkLabel(
                    row,
                    text=f"{src_t} → {tgt_t}",
                    anchor="w",
                    wraplength=220,
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                    text_color=COLORS["text_main"],
                ).pack(side="left", fill="x", expand=True, padx=6, pady=3)
                ctk.CTkButton(
                    row,
                    text="✕",
                    width=20,
                    height=20,
                    corner_radius=5,
                    fg_color="transparent",
                    hover_color=COLORS["rose_bg"],
                    text_color=COLORS["rose_text"],
                    font=ctk.CTkFont(size=10, weight="bold"),
                    command=lambda s=src_t: self._remove_glossary_entry(s),
                ).pack(side="right", padx=3)

        history = self.translation_cache.get_history(doc_key, limit=30)
        if not history:
            ctk.CTkLabel(
                self.history_list_frame,
                text="Bu belgede henüz çeviri geçmişi yok.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_muted"],
            ).pack(padx=6, pady=8)
        else:
            mode_names = {"translate": "Çeviri", "simplify": "Sade", "summarize": "Özet", "explain": "Açıklama"}
            for h in history:
                card = ctk.CTkFrame(
                    self.history_list_frame,
                    fg_color="#FFFFFF",
                    corner_radius=7,
                    border_width=1,
                    border_color=COLORS["border"],
                )
                card.pack(fill="x", padx=2, pady=3)
                hdr = ctk.CTkFrame(card, fg_color="transparent")
                hdr.pack(fill="x", padx=5, pady=(3, 1))
                ctk.CTkButton(
                    hdr,
                    text=f"S.{h['page_idx'] + 1} • {mode_names.get(h['task_mode'], 'Çeviri')}",
                    height=20,
                    width=110,
                    corner_radius=5,
                    anchor="w",
                    fg_color="#EEF2FF",
                    hover_color="#E0E7FF",
                    text_color="#3730A3",
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                    command=lambda p=h["page_idx"]: self.go_to_page(p),
                ).pack(side="left")
                ctk.CTkButton(
                    hdr,
                    text="📋",
                    width=24,
                    height=20,
                    corner_radius=5,
                    fg_color=COLORS["sand_bg"],
                    hover_color=COLORS["sand_hover"],
                    text_color=COLORS["sand_text"],
                    font=ctk.CTkFont(size=10),
                    command=lambda r=h["result"]: self._copy_translation_text(r),
                ).pack(side="right")

                src_prev = h["source_text"][:70] + ("..." if len(h["source_text"]) > 70 else "")
                res_prev = " ".join(h["result"].split())
                if len(res_prev) > 120:
                    res_prev = res_prev[:117] + "..."
                ctk.CTkLabel(
                    card,
                    text=f"“{src_prev}”\n{res_prev}",
                    anchor="w",
                    justify="left",
                    wraplength=255,
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                    text_color=COLORS["text_main"],
                ).pack(fill="x", padx=6, pady=(1, 4))

    # ======================== 4. ALT DURUM, GÖRÜNÜM & YAKINLAŞTIRMA ÇUBUĞU ========================
    def _build_bottom_status_bar(self):
        self.bottom_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            height=36,
        )
        self.bottom_bar.pack(fill="x", side="bottom")

        # Sağ kontrolleri önce paketleyerek uzun dosya adı / durum metninde sağ barın kaymasını önle
        right_ctrl = ctk.CTkFrame(self.bottom_bar, fg_color="transparent")
        right_ctrl.pack(side="right", padx=10, pady=4)

        left_info = ctk.CTkFrame(self.bottom_bar, fg_color="transparent")
        left_info.pack(side="left", fill="x", expand=True)

        self.lbl_doc_title = ctk.CTkLabel(
            left_info,
            text="Belge seçilmedi",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_doc_title.pack(side="left", padx=(12, 6))

        self.lbl_unsaved = ctk.CTkLabel(
            left_info,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color="#D97706",
        )
        self.lbl_unsaved.pack(side="left", padx=(0, 6))

        self.status_label = ctk.CTkLabel(
            left_info,
            text="Hazır",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        )
        self.status_label.pack(side="left", padx=4)

        self.lbl_credit = ctk.CTkLabel(
            left_info,
            text="Design by EA and Antigravity",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, slant="italic"),
            text_color="#B4A899",
        )
        self.lbl_credit.pack(side="right", padx=(8, 10))

        # Sayfa gezinme ve 90° döndürme kontrolleri (sağ alt görünüm ve boyut çubuğunun hemen yanında)
        btn_prev = ctk.CTkButton(
            right_ctrl,
            text="◀",
            command=self.prev_page,
            width=24,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(size=10),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_prev.pack(side="left", padx=(0, 2))
        ModernTooltip(btn_prev, "Önceki Sayfa (Sol Ok / K)", position="top")

        self.entry_page = ctk.CTkEntry(
            right_ctrl,
            width=36,
            height=26,
            justify="center",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color="#FFFFFF",
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry_page.pack(side="left", padx=2)
        self.entry_page.insert(0, "0")
        self.entry_page.bind("<Return>", self._on_page_entry_submit)

        self.lbl_page_count = ctk.CTkLabel(
            right_ctrl,
            text="/ 0",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        )
        self.lbl_page_count.pack(side="left", padx=(2, 3))

        btn_next = ctk.CTkButton(
            right_ctrl,
            text="▶",
            command=self.next_page,
            width=24,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(size=10),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_next.pack(side="left", padx=(0, 3))
        ModernTooltip(btn_next, "Sonraki Sayfa (Sağ Ok / J)", position="top")

        btn_rot = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self.icons["rotate"],
            command=self.rotate_current_view,
            width=28,
            height=26,
            corner_radius=6,
            fg_color="#F0F9FF",
            hover_color="#E0F2FE",
            border_width=1,
            border_color="#BAE6FD",
        )
        btn_rot.pack(side="left", padx=(1, 2))
        ModernTooltip(btn_rot, "Aktif sayfayı 90° sağa döndür", position="top")

        ctk.CTkFrame(right_ctrl, width=1, height=18, fg_color=COLORS["border"]).pack(side="left", padx=6)

        self.btn_mode_single = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self.icons["mode_single"],
            width=30,
            height=26,
            corner_radius=6,
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            command=lambda: self.set_view_mode("single"),
        )
        self.btn_mode_single.pack(side="left", padx=2)
        ModernTooltip(self.btn_mode_single, "Tek Sayfa Görünümü", position="top")

        self.btn_mode_double = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self.icons["mode_double"],
            width=30,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            command=lambda: self.set_view_mode("double"),
        )
        self.btn_mode_double.pack(side="left", padx=2)
        ModernTooltip(self.btn_mode_double, "İkili Sayfa (Kitap Modu)", position="top")

        self.btn_mode_continuous = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self.icons["mode_continuous"],
            width=30,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            command=lambda: self.set_view_mode("continuous"),
        )
        self.btn_mode_continuous.pack(side="left", padx=2)
        ModernTooltip(self.btn_mode_continuous, "Sürekli Kayan Sayfalar", position="top")

        ctk.CTkFrame(right_ctrl, width=1, height=18, fg_color=COLORS["border"]).pack(side="left", padx=8)

        btn_zoom_out = ctk.CTkButton(
            right_ctrl,
            text="−",
            command=self.zoom_out,
            width=24,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_zoom_out.pack(side="left", padx=2)
        ModernTooltip(btn_zoom_out, "Uzaklaştır (Ctrl + Eksi)", position="top")

        self.zoom_slider = ctk.CTkSlider(
            right_ctrl,
            from_=0.25,
            to=5.0,
            number_of_steps=95,
            width=96,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
            command=self._on_zoom_slider_change,
        )
        self.zoom_slider.pack(side="left", padx=4)
        self.zoom_slider.set(1.0)
        ModernTooltip(self.zoom_slider, "Yakınlaştırma Ölçeği", position="top")

        btn_zoom_in = ctk.CTkButton(
            right_ctrl,
            text="+",
            command=self.zoom_in,
            width=24,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_zoom_in.pack(side="left", padx=2)
        ModernTooltip(btn_zoom_in, "Yakınlaştır (Ctrl + Artı)", position="top")

        self.lbl_zoom = ctk.CTkLabel(
            right_ctrl,
            text="Sığdır",
            width=42,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_zoom.pack(side="left", padx=(2, 4))

        btn_fit = ctk.CTkButton(
            right_ctrl,
            text="Sığdır",
            command=self.set_fit_to_page,
            width=54,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_fit.pack(side="left", padx=(2, 0))
        ModernTooltip(btn_fit, "Sayfayı ekrana sığdırıp ortala", position="top")

    def _sync_view_mode_buttons(self):
        mode_buttons = {
            "single": self.btn_mode_single,
            "double": self.btn_mode_double,
            "continuous": self.btn_mode_continuous,
        }
        for m, btn in mode_buttons.items():
            btn.configure(
                fg_color=COLORS["peach_bg"] if m == self.view_mode else COLORS["sand_bg"],
                border_color=COLORS["peach_border"] if m == self.view_mode else COLORS["sand_border"],
            )
        for m, btn in getattr(self, "_ribbon_mode_btns", {}).items():
            self._style_action_btn(btn, m == self.view_mode, inactive_fg="transparent")

    def set_view_mode(self, mode: str):
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_inline_text_editor()
        self.view_mode = mode
        self._sync_view_mode_buttons()
        if mode == "continuous" and self.fit_mode == "page":
            self.fit_mode = "width"
        elif mode != "continuous" and self.fit_mode == "width":
            self.fit_mode = "page"
        self.render_view()

    # ======================== 5. TAM EKRAN MODU ========================
    def _build_fullscreen_exit_btn(self):
        self.btn_exit_fullscreen = ctk.CTkButton(
            self,
            text="✕   Tam Ekrandan Çık",
            command=self.toggle_fullscreen,
            width=175,
            height=36,
            corner_radius=18,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            border_width=1,
            border_color=COLORS["rose_border"],
            text_color=COLORS["rose_text"],
        )

    def _on_fullscreen_motion(self, event):
        if not self.is_fullscreen:
            return
        rel_y = event.y_root - self.winfo_rooty()
        if rel_y <= 50:
            if not self._fs_exit_shown:
                self._fs_exit_shown = True
                self.btn_exit_fullscreen.place(relx=0.5, y=14, anchor="n")
                self.btn_exit_fullscreen.lift()
        elif rel_y > 80 and self._fs_exit_shown:
            self._fs_exit_shown = False
            self.btn_exit_fullscreen.place_forget()

    def toggle_fullscreen(self):
        self.is_fullscreen = not self.is_fullscreen
        self.attributes("-fullscreen", self.is_fullscreen)
        panes = self.paned_window.panes()

        if self.is_fullscreen:
            self._pre_fs_left = str(self.left_sidebar) in panes
            self._pre_fs_right = str(self.right_panel) in panes
            self._sync_top_bars_visibility()
            self.bottom_bar.pack_forget()
            if self._pre_fs_left:
                self.paned_window.forget(self.left_sidebar)
            if self._pre_fs_right:
                self.paned_window.forget(self.right_panel)
            self.status_label.configure(text="Tam ekran: Çıkmak için üst kenara gelip çarpıya veya ESC tuşuna basın.")
        else:
            self._fs_exit_shown = False
            self.btn_exit_fullscreen.place_forget()
            self._sync_top_bars_visibility()
            self.bottom_bar.pack(fill="x", side="bottom")
            if self._pre_fs_left and str(self.left_sidebar) not in panes:
                self.paned_window.insert(0, self.left_sidebar, weight=0)
            if self._pre_fs_right and str(self.right_panel) not in self.paned_window.panes():
                self.paned_window.add(self.right_panel, weight=0)
        self._sync_sidebar_toggle_buttons()
        self.update_idletasks()
        self.render_view()

    def _sync_sidebar_toggle_buttons(self):
        panes = self.paned_window.panes()
        left_open = str(self.left_sidebar) in panes
        right_open = str(self.right_panel) in panes

        self.btn_toggle_left.configure(
            fg_color="#EEF4FF" if left_open else "transparent",
            hover_color="#DCE8FF" if left_open else "#E4DFD6",
            border_width=1 if left_open else 0,
            border_color="#BFDBFE" if left_open else COLORS["sand_border"],
            text_color="#1E3A8A" if left_open else COLORS["sand_text"],
        )
        self.btn_toggle_right.configure(
            fg_color="#ECFDF5" if right_open else "transparent",
            hover_color="#D1FAE5" if right_open else "#E4DFD6",
            border_width=1 if right_open else 0,
            border_color="#A7F3D0" if right_open else COLORS["sand_border"],
            text_color="#065F46" if right_open else COLORS["sand_text"],
        )

    def toggle_left_sidebar(self):
        if str(self.left_sidebar) in self.paned_window.panes():
            self.paned_window.forget(self.left_sidebar)
        else:
            self.paned_window.insert(0, self.left_sidebar, weight=0)
            if self._toc_scan_pending and self.doc is not None:
                self._start_async_toc_scan()
            if self._thumbs_pending and self.doc is not None:
                self._thumbs_pending = False
                self._load_next_thumbnail_batch()
            self.update_idletasks()
            self.thumbs_canvas.configure(scrollregion=self.thumbs_canvas.bbox("all"))
            self._highlight_active_left_thumb(self.current_page)
        self._sync_sidebar_toggle_buttons()
        if self.doc is not None and self.fit_mode in ("page", "width"):
            self.update_idletasks()
            self.render_view()

    def toggle_right_panel(self):
        if str(self.right_panel) in self.paned_window.panes():
            self.paned_window.forget(self.right_panel)
        else:
            self.paned_window.add(self.right_panel, weight=0)
            if self._notes_summary_dirty:
                self._refresh_notes_summary_panel()
            self._refresh_glossary_and_history_panel()
        self._sync_sidebar_toggle_buttons()
        if self.doc is not None and self.fit_mode in ("page", "width"):
            self.update_idletasks()
            self.render_view()

    def set_reading_theme(self, theme_key: str):
        if theme_key not in READING_THEMES:
            theme_key = "normal"
        self.reading_theme = theme_key
        t = READING_THEMES[theme_key]
        self.canvas.configure(bg=t["canvas_bg"])
        is_dark = theme_key == "dark"
        is_sepia = theme_key == "sepia"
        self.btn_reading_theme.configure(
            text=f"Tema:\n{t['label']}",
            fg_color="#282C34" if is_dark else ("#FEF3C7" if is_sepia else "transparent"),
            hover_color="#383D47" if is_dark else ("#FDE68A" if is_sepia else "#F3EFE8"),
            border_width=1 if (is_dark or is_sepia) else 0,
            border_color="#4B5563" if is_dark else ("#F59E0B" if is_sepia else COLORS["border"]),
            text_color="#E5E7EB" if is_dark else ("#78350F" if is_sepia else "#2C2622"),
        )
        self.render_view()
        self.status_label.configure(text=f"Okuma modu: {t['label']} (Değiştirmek için Ctrl+D)")

    def cycle_reading_theme(self):
        order = ("normal", "sepia", "dark")
        cur_i = order.index(self.reading_theme) if self.reading_theme in order else 0
        self.set_reading_theme(order[(cur_i + 1) % len(order)])

    def _setup_windows_drag_drop(self):
        if sys.platform != "win32" or self._dnd_old_proc is not None or not self.winfo_exists():
            return
        try:
            self.update_idletasks()
            user32 = ctypes.windll.user32
            shell32 = ctypes.windll.shell32
            GWL_WNDPROC = -4
            WM_DROPFILES = 0x0233
            LONG_PTR = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LONG_PTR, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = LONG_PTR
            user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, LONG_PTR]
            user32.SetWindowLongPtrW.restype = LONG_PTR
            user32.CallWindowProcW.argtypes = [LONG_PTR, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.CallWindowProcW.restype = LONG_PTR
            shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
            shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
            shell32.DragQueryFileW.restype = wintypes.UINT
            shell32.DragFinish.argtypes = [wintypes.HANDLE]

            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            if not hwnd:
                return
            shell32.DragAcceptFiles(hwnd, True)

            def _dnd_proc(h, msg, wp, lp):
                if msg == WM_DROPFILES:
                    hdrop = wintypes.HANDLE(wp)
                    dropped_pdf = None
                    try:
                        count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
                        for idx in range(count):
                            buf = ctypes.create_unicode_buffer(1024)
                            shell32.DragQueryFileW(hdrop, idx, buf, 1024)
                            candidate = buf.value.strip()
                            if candidate and os.path.isfile(candidate) and candidate.lower().endswith(".pdf"):
                                dropped_pdf = candidate
                                break
                    finally:
                        shell32.DragFinish(hdrop)
                    if dropped_pdf:
                        self.after(10, lambda p=dropped_pdf: self._open_dropped_pdf(p))
                    return 0
                return user32.CallWindowProcW(self._dnd_old_proc, h, msg, wp, lp)

            proc_ref = WNDPROC(_dnd_proc)
            ptr_val = ctypes.cast(proc_ref, ctypes.c_void_p).value
            old_proc = user32.SetWindowLongPtrW(hwnd, GWL_WNDPROC, ptr_val)
            if old_proc:
                self._dnd_hwnd = hwnd
                self._dnd_old_proc = old_proc
                self._dnd_wndproc_ref = proc_ref
        except Exception:
            self._dnd_hwnd = None
            self._dnd_old_proc = None
            self._dnd_wndproc_ref = None

    def _teardown_windows_drag_drop(self):
        if sys.platform != "win32" or not self._dnd_old_proc or not self._dnd_hwnd:
            return
        try:
            ctypes.windll.user32.SetWindowLongPtrW(self._dnd_hwnd, -4, self._dnd_old_proc)
        except Exception:
            pass
        self._dnd_hwnd = None
        self._dnd_old_proc = None
        self._dnd_wndproc_ref = None

    def _open_dropped_pdf(self, pdf_path: str):
        self.load_pdf(pdf_path)

    def _prune_render_cache_to(self, max_bytes: int):
        while len(self._page_image_cache) > 1 and self._cache_bytes_used > max_bytes:
            _, evicted = self._page_image_cache.popitem(last=False)
            self._cache_bytes_used = max(0, self._cache_bytes_used - evicted.width * evicted.height * 3)

    def _save_active_tab_snapshot(self, prune_passive: bool = False):
        if not self._active_tab_id or self._active_tab_id not in self._tab_order:
            return
        if prune_passive:
            self._prune_render_cache_to(PASSIVE_TAB_CACHE_BYTES)
        scroll_y = 0.0
        try:
            scroll_y = float(self.canvas.yview()[0])
        except Exception:
            pass
        self._tabs[self._active_tab_id] = {
            "doc": self.doc,
            "doc_path": self.doc_path,
            "current_page": self.current_page,
            "total_pages": self.total_pages,
            "zoom_level": self.zoom_level,
            "fit_mode": self.fit_mode,
            "view_mode": self.view_mode,
            "has_unsaved_annots": self.has_unsaved_annots,
            "sticky_cache": self._sticky_cache,
            "freetext_meta": self._freetext_meta,
            "ink_undo_stack": self._ink_undo_stack,
            "raw_text_cache": self._raw_text_cache,
            "proj_meta_cache": self._proj_meta_cache,
            "page_image_cache": self._page_image_cache,
            "page_annot_summary_cache": self._page_annot_summary_cache,
            "cache_bytes_used": self._cache_bytes_used,
            "page_versions": self._page_versions,
            "page_sizes_pt": self._page_sizes_pt,
            "fallback_unsaved_tmp": self._fallback_unsaved_tmp,
            "toc_all_entries": list(self._toc_all_entries),
            "toc_source_kind": self._toc_source_kind,
            "toc_scan_pending": self._toc_scan_pending,
            "nav_history": list(self._nav_history),
            "scroll_frac_y": scroll_y,
        }

    def _detach_empty_doc_caches(self):
        self._sticky_cache = {}
        self._freetext_meta = {}
        self._ink_undo_stack = []
        self._nav_history = []
        self._last_hover_link = None
        self._link_hover_status_active = False
        self._cancel_active_stroke()
        self._raw_text_cache = OrderedDict()
        self._proj_meta_cache = OrderedDict()
        self._page_image_cache = OrderedDict()
        self._page_annot_summary_cache = None
        self._notes_summary_dirty = True
        self._cache_bytes_used = 0
        self._page_versions = {}
        self._page_sizes_pt = []
        self._continuous_layout.clear()
        self._continuous_y_ends.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._rendered_pages.clear()
        self._rendered_photos.clear()
        self._trans_last_ctx = None
        self._sel_anchor = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._sel_overlay_photos.clear()
        self._find_gen += 1
        self._find_matches.clear()
        self._find_current_idx = -1
        self.find_bar.set_match_status(0, 0, not_found=False)

    def _load_tab_snapshot(self, tab_id: str):
        st = self._tabs[tab_id]
        self._active_tab_id = tab_id
        self.doc = st["doc"]
        self.doc_path = st["doc_path"]
        self.current_page = st["current_page"]
        self.total_pages = st["total_pages"]
        self.zoom_level = st["zoom_level"]
        self.fit_mode = st["fit_mode"]
        self.view_mode = st["view_mode"]
        self._sticky_cache = st["sticky_cache"]
        self._freetext_meta = st["freetext_meta"]
        self._ink_undo_stack = st["ink_undo_stack"]
        self._nav_history = list(st.get("nav_history") or [])
        self._last_hover_link = None
        self._link_hover_status_active = False
        self._raw_text_cache = st["raw_text_cache"]
        self._proj_meta_cache = st.get("proj_meta_cache") or OrderedDict()
        self._page_image_cache = st["page_image_cache"]
        self._page_annot_summary_cache = st.get("page_annot_summary_cache")
        self._notes_summary_dirty = True
        self._cache_bytes_used = st["cache_bytes_used"]
        self._page_versions = st["page_versions"]
        self._page_sizes_pt = st["page_sizes_pt"]
        self._fallback_unsaved_tmp = st["fallback_unsaved_tmp"]
        self._continuous_layout.clear()
        self._continuous_y_ends.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._rendered_pages.clear()
        self._rendered_photos.clear()
        self._trans_last_ctx = None
        self._sel_anchor = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._sel_overlay_photos.clear()
        self._find_gen += 1
        self._find_matches.clear()
        self._find_current_idx = -1
        self.find_bar.set_match_status(0, 0, not_found=False)

        self._mark_unsaved(bool(st["has_unsaved_annots"]), force_ui=False)
        self._sync_view_mode_buttons()
        filename = os.path.basename(self.doc_path or "Belge.pdf")
        short_name = filename if len(filename) <= 30 else filename[:27] + "..."
        self.lbl_doc_title.configure(text=short_name, text_color=COLORS["text_main"])
        self.lbl_page_count.configure(text=f"/ {self.total_pages}")
        self.title(f"{filename} — PDF Düzenleyici Pro v{APP_VERSION}")
        if st.get("toc_all_entries") or (not st.get("toc_scan_pending", True) and st.get("toc_source_kind")):
            self._toc_gen += 1
            self._toc_scan_pending = bool(st.get("toc_scan_pending", False))
            self.toc_search_var.set("")
            self._apply_toc_result(list(st.get("toc_all_entries") or []), st.get("toc_source_kind", "empty"))
            if self._toc_scan_pending and str(self.left_sidebar) in self.paned_window.panes():
                self._start_async_toc_scan()
        else:
            self._populate_toc()
        self._populate_left_thumbnails()
        self._sync_top_bars_visibility()
        self._render_tab_bar()
        self.update_idletasks()
        self.render_view()
        if st.get("view_mode") == "continuous" and st.get("scroll_frac_y", 0.0) > 0:
            self.canvas.yview_moveto(st["scroll_frac_y"])
            self._sync_continuous_visible_pages(force=False)
        self._refresh_right_panel_tabs()
        self.status_label.configure(text=f"Aktif sekme: {filename} ({self.total_pages} sayfa)")

    def switch_tab(self, tab_id: str):
        if tab_id == self._active_tab_id or tab_id not in self._tabs:
            return
        self._cancel_active_ocr()
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_inline_text_editor()
        self._close_translation_popup()
        self._close_selection_toolbar()
        self._save_recent_doc_state()
        self._save_active_tab_snapshot(prune_passive=True)
        self._load_tab_snapshot(tab_id)

    def close_tab(self, tab_id: str) -> bool:
        if tab_id not in self._tabs:
            return True
        is_act = tab_id == self._active_tab_id
        unsaved = self.has_unsaved_annots if is_act else bool(self._tabs[tab_id].get("has_unsaved_annots"))
        if unsaved:
            if not is_act:
                self.switch_tab(tab_id)
            res = messagebox.askyesnocancel(
                "Kaydedilmemiş Değişiklikler",
                f"'{os.path.basename(self.doc_path or 'PDF')}' üzerinde kaydedilmemiş değişiklikler var.\nSekmeyi kapatmadan önce kaydetmek ister misiniz?",
            )
            if res is None:
                return False
            if res is True and not self.save_pdf_inplace():
                return False

        self._save_recent_doc_state()
        if is_act:
            self._save_active_tab_snapshot()
        closed = self._tabs.pop(tab_id)
        if tab_id in self._tab_order:
            idx = self._tab_order.index(tab_id)
            self._tab_order.pop(idx)
        else:
            idx = 0
        try:
            if closed.get("doc") is not None:
                closed["doc"].close()
        except Exception:
            pass
        tmp_f = closed.get("fallback_unsaved_tmp")
        if tmp_f and os.path.exists(tmp_f):
            try:
                os.remove(tmp_f)
            except Exception:
                pass

        if not self._tab_order:
            self._active_tab_id = None
            self.doc = None
            self.doc_path = None
            self.total_pages = 0
            self.current_page = 0
            self._fallback_unsaved_tmp = None
            self._detach_empty_doc_caches()
            self.canvas.delete("all")
            self._populate_toc()
            self._populate_left_thumbnails()
            self._mark_unsaved(False)
            self.lbl_doc_title.configure(text="Belge seçilmedi", text_color=COLORS["text_muted"])
            self.lbl_page_count.configure(text="/ 0")
            self.entry_page.delete(0, "end")
            self.entry_page.insert(0, "0")
            self.title(f"PDF Düzenleyici Pro v{APP_VERSION}")
            self._sync_top_bars_visibility()
            self._render_tab_bar()
            self.status_label.configure(text="Tüm sekmeler kapatıldı.")
            return True

        if is_act:
            next_idx = min(idx, len(self._tab_order) - 1)
            next_tid = self._tab_order[next_idx]
            self._load_tab_snapshot(next_tid)
        else:
            self._sync_top_bars_visibility()
            self._render_tab_bar()
        return True

    # ======================== 6. DOKÜMAN YÜKLEME & GÜVENLİ KAYDETME ========================
    def _cleanup_fallback_tmp(self):
        if self._fallback_unsaved_tmp and os.path.exists(self._fallback_unsaved_tmp):
            try:
                os.remove(self._fallback_unsaved_tmp)
            except Exception:
                pass
        self._fallback_unsaved_tmp = None

    def _load_recent_doc_state(self, path: str) -> dict | None:
        try:
            abs_p = os.path.normcase(os.path.abspath(path))
            if os.path.normcase(tempfile.gettempdir()) in abs_p:
                return None
            if not os.path.exists(self._recent_state_path):
                return None
            with open(self._recent_state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get(abs_p) if isinstance(data, dict) else None
        except Exception:
            return None

    def _save_recent_doc_state(self):
        if not self.doc_path or self.doc is None:
            return
        try:
            abs_p = os.path.normcase(os.path.abspath(self.doc_path))
            if os.path.normcase(tempfile.gettempdir()) in abs_p:
                return
            os.makedirs(os.path.dirname(self._recent_state_path), exist_ok=True)
            data = {}
            if os.path.exists(self._recent_state_path):
                try:
                    with open(self._recent_state_path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        data = loaded
                except Exception:
                    data = {}
            data[abs_p] = {
                "page": self.current_page,
                "view_mode": self.view_mode,
                "zoom_level": self.zoom_level,
                "fit_mode": self.fit_mode,
                "ts": time.time(),
            }
            if len(data) > 80:
                oldest = sorted(data.items(), key=lambda kv: kv[1].get("ts", 0.0))[:-80]
                for k, _ in oldest:
                    data.pop(k, None)
            fd, tmp_s = tempfile.mkstemp(prefix=".st_", suffix=".tmp", dir=os.path.dirname(self._recent_state_path))
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp_s, self._recent_state_path)
        except Exception:
            pass

    def _clear_doc_caches(self):
        self._sticky_cache.clear()
        self._freetext_meta.clear()
        self._ink_undo_stack.clear()
        self._nav_history.clear()
        self._last_hover_link = None
        self._link_hover_status_active = False
        self._cancel_active_stroke()
        self._raw_text_cache.clear()
        self._proj_meta_cache.clear()
        self._page_image_cache.clear()
        self._page_annot_summary_cache = None
        self._notes_summary_dirty = True
        self._cache_bytes_used = 0
        self._page_versions.clear()
        self._page_sizes_pt.clear()
        self._continuous_layout.clear()
        self._continuous_y_ends.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._trans_last_ctx = None
        self._sel_anchor = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._sel_overlay_photos.clear()
        self._find_gen += 1
        self._find_matches.clear()
        self._find_current_idx = -1
        self.find_bar.set_match_status(0, 0, not_found=False)

    def _invalidate_page_cache(self, page_idx: int, clear_text: bool = False):
        self._page_versions[page_idx] = self._page_versions.get(page_idx, 0) + 1
        stale_imgs = [k for k in self._page_image_cache if k[0] == page_idx]
        for k in stale_imgs:
            old_im = self._page_image_cache.pop(k, None)
            if old_im is not None:
                self._cache_bytes_used = max(0, self._cache_bytes_used - old_im.width * old_im.height * 3)
        for k in [k for k in self._proj_meta_cache if k[0] == page_idx]:
            self._proj_meta_cache.pop(k, None)
        if clear_text:
            stale_txt = [k for k in self._raw_text_cache if k[0] == page_idx]
            for k in stale_txt:
                self._raw_text_cache.pop(k, None)
        if self._page_annot_summary_cache is not None and self.doc is not None and 0 <= page_idx < self.total_pages:
            pg = self.doc[page_idx]
            self._page_annot_summary_cache[page_idx] = collect_page_annotation_items(
                pg, page_idx, self._sticky_cache, self._freetext_meta
            )
            del pg
        self._notes_summary_dirty = True

    def _commit_page_edit(self, page_idx: int, clear_text: bool = False):
        self._invalidate_page_cache(page_idx, clear_text=clear_text)
        self._mark_unsaved(True)
        self._refresh_single_rendered_page(page_idx)
        self._refresh_right_panel_tabs()

    def open_pdf_dialog(self):
        path = filedialog.askopenfilename(title="Yeni Sekmede Açılacak PDF Dosyasını Seçin", filetypes=[("PDF Dosyaları", "*.pdf")])
        if path:
            self.load_pdf(path)

    def load_pdf(self, path: str):
        try:
            existing_tid = None
            for tid in self._tab_order:
                t_path = self.doc_path if tid == self._active_tab_id else self._tabs[tid].get("doc_path")
                if t_path and is_same_path(t_path, path):
                    existing_tid = tid
                    break

            if existing_tid is not None:
                t_unsaved = (
                    self.has_unsaved_annots
                    if existing_tid == self._active_tab_id
                    else bool(self._tabs[existing_tid].get("has_unsaved_annots"))
                )
                if t_unsaved:
                    self.switch_tab(existing_tid)
                    self.status_label.configure(text=f"Bu PDF zaten açık sekmede: {os.path.basename(path)}")
                    return

            new_doc = pymupdf.open(path)
            if new_doc.needs_pass:
                pw = ctk.CTkInputDialog(
                    text="Bu PDF şifre korumalıdır. Açmak için belge şifresini girin:",
                    title="Şifreli PDF",
                ).get_input()
                if not pw or not new_doc.authenticate(pw):
                    new_doc.close()
                    if pw is not None:
                        messagebox.showwarning("Şifreli Belge", "Şifre doğrulanamadığı için PDF açılamadı.")
                    return

            self._save_recent_doc_state()
            self._cancel_active_ocr()

            # Açık popup'ları geçerli belge üzerinde kaydet & kapat
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_inline_text_editor()
            self._close_translation_popup()
            self._close_selection_toolbar()

            if existing_tid is not None:
                if existing_tid == self._active_tab_id:
                    if self.doc is not None:
                        self.doc.close()
                        self.doc = None
                    self._cleanup_fallback_tmp()
                    self._clear_doc_caches()
                else:
                    old_d = self._tabs[existing_tid].get("doc")
                    if old_d is not None:
                        old_d.close()
                    self._tabs[existing_tid]["doc"] = None
                    self._load_tab_snapshot(existing_tid)
                    self._cleanup_fallback_tmp()
                    self._clear_doc_caches()
                target_tid = existing_tid
            else:
                if self._active_tab_id is not None and self.doc is not None:
                    self._save_active_tab_snapshot(prune_passive=True)
                self._detach_empty_doc_caches()
                self._fallback_unsaved_tmp = None
                target_tid = f"tab_{self._next_tab_seq}"
                self._next_tab_seq += 1
                self._tab_order.append(target_tid)
                self._active_tab_id = target_tid

            self.doc = new_doc
            self.doc_path = path
            self.total_pages = self.doc.page_count
            # Sayfa boyut listesi yalnızca sürekli görünüm (continuous) gerektiğinde tembel hesaplanır
            self._page_sizes_pt = []
            self.current_page = 0
            self.fit_mode = "width" if self.view_mode == "continuous" else "page"

            saved_st = self._load_recent_doc_state(path)
            if isinstance(saved_st, dict):
                sp = saved_st.get("page")
                if isinstance(sp, int) and 0 <= sp < self.total_pages:
                    self.current_page = sp
                sv = saved_st.get("view_mode")
                if sv in ("single", "double", "continuous"):
                    self.view_mode = sv
                sf = saved_st.get("fit_mode")
                sz = saved_st.get("zoom_level")
                if sf in ("page", "width", None):
                    self.fit_mode = sf
                if sf is None and isinstance(sz, (int, float)) and 0.25 <= sz <= 5.0:
                    self.zoom_level = float(sz)

            self._sync_view_mode_buttons()
            self._left_thumbs.clear()
            self._left_thumb_frames.clear()
            self._active_left_thumb_idx = None
            self._thumb_loaded_count = 0
            self.has_unsaved_annots = False
            self._save_active_tab_snapshot()
            self._mark_unsaved(False, force_ui=False)

            filename = os.path.basename(path)
            short_name = filename if len(filename) <= 30 else filename[:27] + "..."
            self.lbl_doc_title.configure(text=short_name, text_color=COLORS["text_main"])
            self.lbl_page_count.configure(text=f"/ {self.total_pages}")
            self.title(f"{filename} — PDF Düzenleyici Pro v{APP_VERSION}")

            self._sync_top_bars_visibility()
            self._render_tab_bar()
            self._populate_toc()
            self._populate_left_thumbnails()

            self.update_idletasks()
            self.render_view()
            self._refresh_right_panel_tabs()
            self.status_label.configure(text=f"Yüklendi: {filename} ({self.total_pages} sayfa)")
        except Exception as e:
            messagebox.showerror("Hata", f"PDF yüklenirken bir hata oluştu:\n{e}")

    def _write_doc_to_path(self, out_path: str):
        # Açık popup'ların içeriğini belgeye işle ve eski xref tutmamaları için kapat
        self._save_active_sticky_content_if_open()
        self._close_sticky_popup()
        self._close_freetext_editor()
        flush_sticky_cache_to_doc(self.doc, self.total_pages, self._sticky_cache)

        # Küçük resim iş parçacığının dosyayı kilitlemesini engelle
        self._thumb_gen += 1

        if is_same_path(self.doc_path, out_path) and self._fallback_unsaved_tmp is None:
            # 1) Mümkünse artımlı (incremental) kayıt: çok hızlıdır ve xref numaralarını korur!
            # Not: PyMuPDF 2.1'de aynı açık Document üzerinde 2. kez saveIncr() çağrılırsa ilk EOF'a
            # geri dönüp önceki artımlı kaydı ezdiği için saveIncr() sonrası belge yeniden açılır.
            if self.doc.can_save_incrementally():
                try:
                    self.doc.saveIncr()
                    self.doc.close()
                    self.doc = pymupdf.open(out_path)
                    self._sticky_cache.clear()
                    self._proj_meta_cache.clear()
                    self._page_image_cache.clear()
                    self._page_annot_summary_cache = None
                    self._notes_summary_dirty = True
                    self._cache_bytes_used = 0
                    self._page_versions.clear()
                    return
                except Exception:
                    if self.doc is None and os.path.exists(out_path):
                        self.doc = pymupdf.open(out_path)

        if is_same_path(self.doc_path, out_path):
            fd, tmp_path = tempfile.mkstemp(suffix=".pdf", dir=os.path.dirname(out_path))
            os.close(fd)
            try:
                self.doc.save(tmp_path, garbage=3, deflate=True)
                self.doc.close()
                self.doc = None
                os.replace(tmp_path, out_path)
                self._cleanup_fallback_tmp()
                self.doc = pymupdf.open(out_path)
            except Exception as err:
                # Veri kaybı koruması: os.replace başarısızsa (ör. dosya başka programda açıksa)
                # tmp_path içindeki güncel anotasyonlu belgeyi bellekte açık tut!
                if self.doc is None and os.path.exists(tmp_path):
                    self._cleanup_fallback_tmp()
                    self._fallback_unsaved_tmp = tmp_path
                    self.doc = pymupdf.open(tmp_path)
                elif os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass
                raise RuntimeError(
                    f"Dosya başka bir uygulamada açık olduğu için üzerine yazılamadı ({err}).\n\n"
                    "Merak etmeyin: tüm çizim ve notlarınız bellekte korundu! "
                    "Diğer programı kapatıp tekrar Ctrl+S yapabilir veya 'Dosya → Farklı Kaydet' ile yeni isimde kaydedebilirsiniz."
                ) from err
        else:
            self.doc.save(out_path, garbage=3, deflate=True)
            self.doc.close()
            self._cleanup_fallback_tmp()
            self.doc = pymupdf.open(out_path)
            self.doc_path = out_path
            filename = os.path.basename(out_path)
            short_name = filename if len(filename) <= 30 else filename[:27] + "..."
            self.lbl_doc_title.configure(text=short_name)
            self.title(f"{filename} — PDF Düzenleyici Pro v{APP_VERSION}")
            if self._active_tab_id and self._active_tab_id in self._tabs:
                self._tabs[self._active_tab_id]["doc_path"] = out_path
                self._tabs[self._active_tab_id]["doc"] = self.doc
                self._render_tab_bar()

        self._sticky_cache.clear()
        self._freetext_meta.clear()
        self._ink_undo_stack.clear()
        self._proj_meta_cache.clear()
        self._page_image_cache.clear()
        self._page_annot_summary_cache = None
        self._notes_summary_dirty = True
        self._cache_bytes_used = 0
        self._page_versions.clear()

    def save_pdf_inplace(self) -> bool:
        if self.doc is None or not self.doc_path:
            messagebox.showwarning("Uyarı", "Kaydedilecek açık bir PDF belgesi yok.")
            return False

        self._save_active_sticky_content_if_open()
        try:
            self._write_doc_to_path(self.doc_path)
            self._mark_unsaved(False)
            self.render_view()
            self.status_label.configure(text=f"✓ Asıl PDF üzerine kaydedildi: {os.path.basename(self.doc_path)}")
            return True
        except PermissionError:
            messagebox.showerror(
                "Dosya Kullanımda",
                "Asıl PDF dosyası şu anda başka bir programda (ör. Chrome veya Adobe Reader) açık olduğu için üzerine yazılamadı.\n"
                "Lütfen diğer programı kapatıp tekrar Ctrl+S yapın veya 'Farklı Kaydet' kullanın.",
            )
            return False
        except Exception as e:
            messagebox.showerror("Kayıt Hatası", f"PDF kaydedilirken hata oluştu:\n{e}")
            return False

    def save_pdf_as(self) -> bool:
        if self.doc is None or not self.doc_path:
            messagebox.showwarning("Uyarı", "Kaydedilecek açık bir PDF belgesi yok.")
            return False

        self._save_active_sticky_content_if_open()
        base_name = os.path.splitext(os.path.basename(self.doc_path))[0]
        out_path = filedialog.asksaveasfilename(
            title="PDF'i Farklı Kaydet",
            defaultextension=".pdf",
            initialdir=os.path.dirname(self.doc_path),
            initialfile=f"{base_name}_notlu.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
        )
        if not out_path:
            return False

        try:
            self._write_doc_to_path(out_path)
            self._mark_unsaved(False)
            self.render_view()
            self.status_label.configure(text=f"✓ Farklı kaydedildi: {os.path.basename(out_path)}")
            messagebox.showinfo("Kaydedildi", f"PDF başarıyla kaydedildi!\n\nDosya:\n{out_path}")
            return True
        except Exception as e:
            messagebox.showerror("Kayıt Hatası", f"PDF kaydedilirken hata oluştu:\n{e}")
            return False

    def _on_app_close(self):
        for tid in list(self._tab_order):
            is_act = tid == self._active_tab_id
            unsaved = self.has_unsaved_annots if is_act else bool(self._tabs.get(tid, {}).get("has_unsaved_annots"))
            if unsaved:
                if not is_act:
                    self.switch_tab(tid)
                res = messagebox.askyesnocancel(
                    "Kaydedilmemiş Notlar",
                    f"'{os.path.basename(self.doc_path or 'PDF')}' üzerinde kaydedilmemiş metin kutusu, yapışkan not veya kalem çizimleri var.\nÇıkmadan önce asıl dosyaya kaydetmek ister misiniz?",
                )
                if res is None:
                    return
                if res is True and not self.save_pdf_inplace():
                    return

        self._save_recent_doc_state()
        self._thumb_gen += 1
        self._toc_gen += 1
        self._find_gen += 1
        self._cancel_active_translation()
        self._cancel_active_ocr()
        shutdown_ocr_daemon()
        self.find_bar.cancel_pending()
        self._ui_dispatcher.stop()
        for job_attr in ("_resize_job", "_slider_job", "_cont_sync_job", "_sel_autoscroll_job", "_sel_drag_job", "_toc_filter_job", "_ocr_apply_job", "_ribbon_layout_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, job_attr, None)

        self.translation_cache.close()

        self._teardown_windows_drag_drop()
        self._save_active_tab_snapshot()
        for t_info in self._tabs.values():
            try:
                if t_info.get("doc") is not None:
                    t_info["doc"].close()
            except Exception:
                pass
            tf = t_info.get("fallback_unsaved_tmp")
            if tf and os.path.exists(tf):
                try:
                    os.remove(tf)
                except Exception:
                    pass
        self._tabs.clear()
        self._tab_order.clear()
        self.doc = None
        self._cleanup_fallback_tmp()
        self.destroy()

    def _on_toc_search_key(self, _event=None):
        if self._toc_filter_job is not None:
            try:
                self.after_cancel(self._toc_filter_job)
            except Exception:
                pass
        self._toc_filter_job = self.after(150, self._fire_toc_filter)

    def _fire_toc_filter(self):
        self._toc_filter_job = None
        if self.winfo_exists():
            self._render_toc_tree()

    def _apply_toc_result(self, entries: list[tuple[int, str, int]], source_kind: str):
        self._toc_all_entries = entries
        self._toc_source_kind = source_kind
        count = len(entries)
        source_labels = {
            "outline": f"Yerleşik yer imi • {count} başlık",
            "links": f"Belge içi bağlantılar • {count} başlık",
            "headings": f"Otomatik başlık taraması • {count} başlık",
            "empty": "Başlık veya yer imi bulunamadı",
        }
        self.lbl_toc_source.configure(text=source_labels.get(source_kind, ""))
        self._render_toc_tree()

    def _start_async_toc_scan(self):
        if self.doc is None or not self.doc_path:
            self._toc_scan_pending = False
            return
        self._toc_scan_pending = False
        self._toc_gen += 1
        gen = self._toc_gen
        doc_path = self.doc_path
        self.lbl_toc_source.configure(text="Başlıklar taranıyor...")
        self._ui_dispatcher.begin_work()

        def toc_worker():
            try:
                with pymupdf.open(doc_path) as bg_doc:
                    entries, source_kind = extract_document_toc(bg_doc)
                self._ui_dispatcher.post(self._on_async_toc_ready, gen, entries, source_kind)
            except Exception:
                self._ui_dispatcher.post(self._on_async_toc_ready, gen, [], "empty")
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=toc_worker, daemon=True).start()

    def _populate_toc(self):
        self._toc_gen += 1
        self._toc_scan_pending = False
        if self.doc is None:
            self._toc_all_entries = []
            self._toc_source_kind = "empty"
            self._render_toc_tree()
            self.lbl_toc_source.configure(text="")
            return

        self.toc_search_var.set("")

        # Yerleşik yer imleri milisaniyeler içinde okunur; yoksa yalnızca Gezinme paneli açıkken arka planda tara
        raw_fast = self.doc.get_toc(simple=False)
        if raw_fast or not self.doc_path:
            entries, source_kind = extract_document_toc(self.doc)
            self._apply_toc_result(entries, source_kind)
            return

        if str(self.left_sidebar) not in self.paned_window.panes():
            self._toc_all_entries = []
            self._toc_source_kind = "empty"
            self._toc_scan_pending = True
            return

        self._start_async_toc_scan()

    def _on_async_toc_ready(self, gen: int, entries: list[tuple[int, str, int]], source_kind: str):
        if gen != self._toc_gen or not self.winfo_exists():
            return
        self._apply_toc_result(entries, source_kind)

    def _render_toc_tree(self):
        for item in self.toc_tree.get_children():
            self.toc_tree.delete(item)
        self._toc_item_pages.clear()

        if not self._toc_all_entries:
            self.toc_tree.insert("", "end", text="Bu PDF'te başlık bulunamadı.", values=("",))
            return

        q = self.toc_search_var.get().strip().lower() if hasattr(self, "toc_search_var") else ""
        if q:
            matched = [(lvl, title, p_idx) for lvl, title, p_idx in self._toc_all_entries if q in title.lower()]
            if not matched:
                self.toc_tree.insert("", "end", text="Eşleşen başlık yok.", values=("",))
                return
            for _, title, p_idx in matched:
                node_id = self.toc_tree.insert("", "end", text=f" {title}", values=(str(p_idx + 1),))
                self._toc_item_pages[node_id] = p_idx
            return

        parent_stack: dict[int, str] = {0: ""}
        for lvl, title, p_idx in self._toc_all_entries:
            for stale_lvl in [k for k in parent_stack if k >= lvl]:
                parent_stack.pop(stale_lvl, None)
            parent = ""
            for prev_lvl in range(lvl - 1, -1, -1):
                if prev_lvl in parent_stack:
                    parent = parent_stack[prev_lvl]
                    break
            node_id = self.toc_tree.insert(
                parent,
                "end",
                text=f" {title}",
                values=(str(p_idx + 1),),
                open=self._toc_expanded_all or (lvl <= 1),
            )
            self._toc_item_pages[node_id] = p_idx
            parent_stack[lvl] = node_id

    def _toggle_toc_expand_all(self):
        self._toc_expanded_all = not self._toc_expanded_all
        self.btn_toc_expand.configure(text="▾" if self._toc_expanded_all else "▸")

        def apply_open(parent: str):
            for cid in self.toc_tree.get_children(parent):
                self.toc_tree.item(cid, open=self._toc_expanded_all)
                apply_open(cid)

        apply_open("")

    def _on_toc_mouse_release(self, event):
        if self.toc_tree.identify_element(event.x, event.y) == "Treeitem.indicator":
            return
        self._on_toc_click()

    def _on_toc_click(self, _event=None):
        selected = self.toc_tree.selection()
        if not selected:
            return
        target_idx = self._toc_item_pages.get(selected[0])
        if target_idx is not None:
            self._push_nav_history()
            self.go_to_page(target_idx)

    def _populate_left_thumbnails(self):
        for w in self.thumbs_inner.winfo_children():
            w.destroy()
        self._left_thumbs.clear()
        self._left_thumb_frames.clear()
        self._active_left_thumb_idx = None
        self._thumb_gen += 1
        self._thumb_loaded_count = 0
        self._thumb_loading_batch = False
        self._thumbs_pending = False
        if self.doc is None or not self.doc_path:
            return
        if str(self.left_sidebar) not in self.paned_window.panes():
            self._thumbs_pending = True
            return
        self._load_next_thumbnail_batch()

    def _load_next_thumbnail_batch(self):
        if self.doc is None or not self.doc_path or self._thumb_loading_batch:
            return
        start_idx = self._thumb_loaded_count
        if start_idx >= self.total_pages:
            return
        end_idx = min(self.total_pages, start_idx + THUMB_BATCH_SIZE)
        self._thumb_loaded_count = end_idx
        self._thumb_loading_batch = True

        gen = self._thumb_gen
        doc_path = self.doc_path
        self._ui_dispatcher.begin_work()

        def thumb_worker():
            thumb_doc = None
            try:
                if os.path.getsize(doc_path) <= 120 * 1024 * 1024:
                    with open(doc_path, "rb") as fh:
                        raw_bytes = fh.read()
                    thumb_doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
                else:
                    thumb_doc = pymupdf.open(doc_path)
                for i in range(start_idx, end_idx):
                    if gen != self._thumb_gen:
                        return
                    img = render_page_thumbnail_pil(thumb_doc[i], dpi=30, max_size=(120, 140))
                    self._ui_dispatcher.post(self._add_single_left_thumb, gen, i, img)
            except Exception:
                return
            finally:
                if thumb_doc is not None:
                    try:
                        thumb_doc.close()
                    except Exception:
                        pass
                self._ui_dispatcher.post(self._on_thumb_batch_finished, gen)
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=thumb_worker, daemon=True).start()

    def _on_thumb_batch_finished(self, gen: int):
        if gen == self._thumb_gen:
            self._thumb_loading_batch = False

    def _add_single_left_thumb(self, gen: int, idx: int, img: Image.Image):
        if gen != self._thumb_gen or not self.winfo_exists():
            return
        photo = ImageTk.PhotoImage(img)
        self._left_thumbs[idx] = photo
        is_cur = idx == self.current_page
        frame = tk.Frame(
            self.thumbs_inner,
            bg=COLORS["list_selected"] if is_cur else COLORS["bg_surface"],
            highlightbackground=COLORS["peach_accent"] if is_cur else COLORS["bg_surface"],
            highlightthickness=2 if is_cur else 0,
            pady=6,
        )
        frame.pack(fill="x", padx=10, pady=2)
        self._left_thumb_frames[idx] = frame
        if is_cur:
            self._active_left_thumb_idx = idx
        lbl_img = tk.Label(frame, image=photo, bg=frame["bg"], cursor="hand2")
        lbl_img.image = photo
        lbl_img.pack()
        lbl_img.bind("<Button-1>", lambda _e, p=idx: self.go_to_page(p))
        lbl_txt = tk.Label(
            frame,
            text=f"Sayfa {idx + 1}",
            font=(FONT_FAMILY, 9, "bold" if is_cur else "normal"),
            bg=frame["bg"],
            fg=COLORS["text_main"] if is_cur else COLORS["text_muted"],
        )
        lbl_txt.pack()
        lbl_txt.bind("<Button-1>", lambda _e, p=idx: self.go_to_page(p))

    def _style_single_left_thumb(self, idx: int, is_cur: bool):
        frame = self._left_thumb_frames.get(idx)
        if frame is None or not frame.winfo_exists():
            return
        bg = COLORS["list_selected"] if is_cur else COLORS["bg_surface"]
        frame.configure(
            bg=bg,
            highlightbackground=COLORS["peach_accent"] if is_cur else COLORS["bg_surface"],
            highlightthickness=2 if is_cur else 0,
        )
        for child in frame.winfo_children():
            child.configure(bg=bg)
            if isinstance(child, tk.Label) and child.cget("text"):
                child.configure(
                    font=(FONT_FAMILY, 9, "bold" if is_cur else "normal"),
                    fg=COLORS["text_main"] if is_cur else COLORS["text_muted"],
                )

    def _highlight_active_left_thumb(self, active_idx: int):
        prev_idx = self._active_left_thumb_idx
        if prev_idx == active_idx:
            return
        if prev_idx is not None:
            self._style_single_left_thumb(prev_idx, False)
        self._active_left_thumb_idx = active_idx
        self._style_single_left_thumb(active_idx, True)

    # ======================== 7. RENDER MOTORU & KESİN ANOTASYON HARİTALAMA ========================
    def _has_active_gesture(self) -> bool:
        return (
            self._active_stroke is not None
            or self._active_shape is not None
            or self._erasing_drag
            or self._drag_annot is not None
            or self._sel_start_info is not None
        )

    def _get_rendered_page_by_id(self, page_idx: int) -> dict | None:
        for p in self._rendered_pages:
            if p["page_idx"] == page_idx:
                return p
        return None

    def _on_canvas_configure(self, event):
        new_size = (event.width, event.height)
        if new_size == self._last_canvas_size:
            return
        self._last_canvas_size = new_size
        if self.doc is not None and not self._has_active_gesture():
            if self._resize_job is not None:
                self.after_cancel(self._resize_job)
            self._resize_job = self.after(90, self.render_view)

    def _on_zoom_slider_change(self, value: float):
        if self._slider_job is not None:
            self.after_cancel(self._slider_job)
        self._slider_job = self.after(70, lambda v=value: self._apply_slider_zoom(v))

    def _apply_slider_zoom(self, value: float):
        self._slider_job = None
        self.fit_mode = None
        self.zoom_level = round(value, 2)
        self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")
        self.render_view()

    def set_fit_to_page(self):
        self.fit_mode = "width" if self.view_mode == "continuous" else "page"
        self.render_view()

    def set_fit_to_width(self):
        self.fit_mode = "width"
        self.render_view()

    def zoom_in(self, anchor_screen: tuple[float, float] | None = None):
        if self.zoom_level < 5.0:
            step = max(self.zoom_level * 1.15, self.zoom_level + 0.08)
            self._zoom_to(min(5.0, round(step, 2)), anchor_screen=anchor_screen)

    def zoom_out(self, anchor_screen: tuple[float, float] | None = None):
        if self.zoom_level > 0.25:
            step = min(self.zoom_level / 1.15, self.zoom_level - 0.06)
            self._zoom_to(max(0.25, round(step, 2)), anchor_screen=anchor_screen)

    def _zoom_to(self, new_zoom: float, anchor_screen: tuple[float, float] | None = None):
        """İmlecin altındaki sayfa koordinatını koruyarak çarpımsal yakınlaştırma uygular."""
        anchor_info = None
        if anchor_screen is not None and self.doc is not None:
            sx, sy = anchor_screen
            cx = self.canvas.canvasx(sx)
            cy = self.canvas.canvasy(sy)
            p_idx_hit = self._find_page_at(cx, cy)
            if p_idx_hit is not None:
                p_ent = self._rendered_pages[p_idx_hit]
                anchor_info = (
                    p_ent["page_idx"],
                    (cx - p_ent["x"]) / max(1.0, p_ent["w"]),
                    (cy - p_ent["y"]) / max(1.0, p_ent["h"]),
                    sx,
                    sy,
                )

        self.fit_mode = None
        self.zoom_level = max(0.25, min(5.0, round(new_zoom, 2)))
        self.zoom_slider.set(min(5.0, max(0.25, self.zoom_level)))
        self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")
        self.render_view()

        if anchor_info is not None:
            target_page, rel_x, rel_y, sx, sy = anchor_info
            target_box = None
            if self.view_mode == "continuous" and 0 <= target_page < len(self._continuous_layout):
                target_box = self._continuous_layout[target_page]
            else:
                target_box = self._get_rendered_page_by_id(target_page)
            if target_box is not None:
                sr = self.canvas.cget("scrollregion")
                if sr:
                    parts = [float(v) for v in str(sr).split()]
                    if len(parts) == 4:
                        total_w = max(1.0, parts[2] - parts[0])
                        total_h = max(1.0, parts[3] - parts[1])
                        new_cx = target_box["x"] + rel_x * target_box["w"]
                        new_cy = target_box["y"] + rel_y * target_box["h"]
                        self.canvas.xview_moveto(max(0.0, (new_cx - sx) / total_w))
                        self.canvas.yview_moveto(max(0.0, (new_cy - sy) / total_h))
                        if self.view_mode == "continuous":
                            # force=False ile zaten çizilmiş sayfaları tekrar rasterize etmeden sadece yeni girenleri ekle
                            self._sync_continuous_visible_pages(force=False)

    def rotate_current_view(self):
        if self.doc is None:
            return
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_selection_toolbar()
        page = self.doc[self.current_page]
        page.set_rotation((page.rotation + 90) % 360)
        if 0 <= self.current_page < len(self._page_sizes_pt):
            self._page_sizes_pt[self.current_page] = (max(1.0, page.rect.width), max(1.0, page.rect.height))
        del page
        self._commit_page_edit(self.current_page, clear_text=True)

    def _get_page_pixmap_and_image(self, page_idx: int, page: pymupdf.Page, dpi: int) -> tuple[pymupdf.IRect, Image.Image]:
        version = self._page_versions.get(page_idx, 0)
        cache_key = (page_idx, dpi, page.rotation, version, self.reading_theme)
        cached_img = self._page_image_cache.get(cache_key)
        if cached_img is not None:
            self._page_image_cache.move_to_end(cache_key)
            irect = pymupdf.IRect(0, 0, cached_img.width, cached_img.height)
            return irect, cached_img

        pix = page.get_pixmap(dpi=dpi, alpha=False, annots=True)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img = apply_reading_theme_to_pil(img, self.reading_theme)
        img_bytes = img.width * img.height * 3
        self._page_image_cache[cache_key] = img
        self._page_image_cache.move_to_end(cache_key)
        self._cache_bytes_used += img_bytes
        while len(self._page_image_cache) > 1 and self._cache_bytes_used > MAX_RENDER_CACHE_BYTES:
            _, evicted = self._page_image_cache.popitem(last=False)
            self._cache_bytes_used = max(0, self._cache_bytes_used - evicted.width * evicted.height * 3)
        return pymupdf.IRect(pix.irect), img

    def _get_cached_raw_text(self, page_idx: int, page: pymupdf.Page):
        text_key = (page_idx, page.rotation)
        raw_text_data = self._raw_text_cache.get(text_key)
        if raw_text_data is not None:
            self._raw_text_cache.move_to_end(text_key)
            return raw_text_data
        raw_text_data = extract_raw_page_text(page)
        self._raw_text_cache[text_key] = raw_text_data
        while len(self._raw_text_cache) > MAX_RAW_TEXT_CACHE_PAGES:
            self._raw_text_cache.popitem(last=False)
        return raw_text_data

    def _extract_page_metadata(self, page_idx: int, page: pymupdf.Page, irect: pymupdf.IRect, page_x: int, page_y: int):
        ir = pymupdf.IRect(irect)
        version = self._page_versions.get(page_idx, 0)
        meta_key = (page_idx, ir.width, ir.height, page.rotation, version)
        cached_meta = self._proj_meta_cache.get(meta_key)
        if cached_meta is not None:
            self._proj_meta_cache.move_to_end(meta_key)
            pix_mat = cached_meta["pix_mat"]
            full_mat = cached_meta["full_mat"]
            base_chars = cached_meta["base_chars"]
            base_lines = cached_meta["base_lines"]
            base_stickies = cached_meta["base_stickies"]
            base_freetexts = cached_meta["base_freetexts"]
            base_inks = cached_meta["base_inks"]
            base_links = cached_meta.get("base_links", ())
        else:
            rot_mat = page.rotation_matrix
            pix_mat = page.rect.torect(irect)
            full_mat = rot_mat * pix_mat
            raw_text_data = self._get_cached_raw_text(page_idx, page)
            base_chars, base_lines = project_page_text(raw_text_data, full_mat, 0, 0)
            base_stickies, base_freetexts, base_inks = extract_page_annotations(
                page, full_mat, 0, 0, self._sticky_cache, self._freetext_meta
            )
            base_links = extract_page_links(page, pix_mat, self.total_pages)
            self._proj_meta_cache[meta_key] = {
                "pix_mat": pix_mat,
                "full_mat": full_mat,
                "base_chars": base_chars,
                "base_lines": base_lines,
                "base_stickies": base_stickies,
                "base_freetexts": base_freetexts,
                "base_inks": base_inks,
                "base_links": base_links,
            }
            while len(self._proj_meta_cache) > MAX_PROJ_META_CACHE_PAGES:
                self._proj_meta_cache.popitem(last=False)

        chars, lines_meta = offset_projected_text(base_chars, base_lines, float(page_x), float(page_y))
        sticky_annots, freetext_annots, ink_annots = offset_page_annotations(
            base_stickies, base_freetexts, base_inks, float(page_x), float(page_y), self._sticky_cache
        )
        links = offset_page_links(base_links, float(page_x), float(page_y))
        return chars, lines_meta, sticky_annots, freetext_annots, ink_annots, links, pix_mat, full_mat

    def render_view(self):
        if self.doc is None or self.total_pages == 0:
            return

        self._cancel_sel_drag_job()
        self._close_selection_toolbar()
        self._rendered_photos.clear()
        self._rendered_pages.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._sel_overlay_photo = None
        self._sel_overlay_photos.clear()
        self._sel_start_info = None
        self._last_sel_range = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._last_hover_xref = None
        self._last_hover_link = None
        self._link_hover_status_active = False
        self.canvas.delete("all")

        canv_w = max(120, self.canvas.winfo_width())
        canv_h = max(120, self.canvas.winfo_height())

        first_p = self.doc[self.current_page]
        orig_w = max(1.0, first_p.rect.width)
        orig_h = max(1.0, first_p.rect.height)

        if self.fit_mode == "page":
            avail_w = max(80, canv_w - 48)
            avail_h = max(80, canv_h - 48)
            if self.view_mode == "double" and self.current_page + 1 < self.total_pages:
                second_p = self.doc[self.current_page + 1]
                total_pts_w = orig_w + second_p.rect.width + 16 * (72.0 / 96.0)
                max_pts_h = max(orig_h, second_p.rect.height)
                scale_pt = min(avail_w / total_pts_w, avail_h / max_pts_h)
            else:
                scale_pt = min(avail_w / orig_w, avail_h / orig_h)
            self.zoom_level = max(0.25, min(5.0, round(scale_pt * (72.0 / 96.0), 2)))
            self.zoom_slider.set(self.zoom_level)
            self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")
        elif self.fit_mode == "width":
            avail_w = max(80, canv_w - 56)
            scale_pt = avail_w / orig_w
            self.zoom_level = max(0.25, min(3.0, round(scale_pt * (72.0 / 96.0), 2)))
            self.zoom_slider.set(self.zoom_level)
            self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")

        dpi = max(24, int(96 * self.zoom_level))

        if self.view_mode == "single":
            self._render_single_page_mode(dpi, canv_w, canv_h)
        elif self.view_mode == "double":
            self._render_double_page_mode(dpi, canv_w, canv_h)
        elif self.view_mode == "continuous":
            self._render_continuous_mode(dpi, canv_w)

        self._render_find_highlights()
        self._update_page_indicator(self.current_page)

    def _draw_page_shadow_and_image(
        self, x: int, y: int, img: Image.Image, extra_tag: str | None = None
    ) -> tuple[ImageTk.PhotoImage, int]:
        rect_tags = (extra_tag,) if extra_tag else ()
        img_tags = ("page_img", extra_tag) if extra_tag else ("page_img",)
        theme_info = READING_THEMES.get(self.reading_theme, READING_THEMES["normal"])
        self.canvas.create_rectangle(
            x - 1,
            y - 1,
            x + img.width + 1,
            y + img.height + 1,
            outline=theme_info["border_outline"],
            width=1,
            fill="#FFFFFF",
            tags=rect_tags,
        )
        photo = ImageTk.PhotoImage(img)
        self._rendered_photos.append(photo)
        img_item_id = self.canvas.create_image(x, y, anchor="nw", image=photo, tags=img_tags)
        return photo, img_item_id

    def _build_page_entry_dict(
        self,
        page_idx: int,
        page: pymupdf.Page,
        x: int,
        y: int,
        irect: pymupdf.IRect,
        img: Image.Image,
        dpi: int,
        canvas_img_id: int | None = None,
        photo: ImageTk.PhotoImage | None = None,
    ) -> dict:
        chars, lines_meta, stickies, freetexts, inks, links, pix_mat, full_mat = self._extract_page_metadata(
            page_idx, page, irect, x, y
        )
        return {
            "page_idx": page_idx,
            "x": x,
            "y": y,
            "w": img.width,
            "h": img.height,
            "dpi": dpi,
            "pix_mat": pix_mat,
            "inv_pix_mat": ~pix_mat,
            "full_mat": full_mat,
            "img": img,
            "canvas_img_id": canvas_img_id,
            "photo": photo,
            "chars": chars,
            "lines": lines_meta,
            "sticky_annots": stickies,
            "freetext_annots": freetexts,
            "ink_annots": inks,
            "links": links,
        }

    def _append_rendered_page(
        self,
        page_idx: int,
        page: pymupdf.Page,
        x: int,
        y: int,
        irect: pymupdf.IRect,
        img: Image.Image,
        dpi: int,
        canvas_img_id: int | None = None,
        photo: ImageTk.PhotoImage | None = None,
    ):
        self._rendered_pages.append(
            self._build_page_entry_dict(page_idx, page, x, y, irect, img, dpi, canvas_img_id=canvas_img_id, photo=photo)
        )

    def _refresh_single_rendered_page(self, page_idx: int):
        """Tüm tuvali silip baştan kurmak yerine yalnızca değişen sayfanın görüntüsünü ve verisini yerinde günceller."""
        if self.doc is None:
            return
        list_idx = next((i for i, pe in enumerate(self._rendered_pages) if pe["page_idx"] == page_idx), -1)
        if list_idx < 0:
            self.render_view()
            return
        old_pe = self._rendered_pages[list_idx]
        img_id = old_pe.get("canvas_img_id")
        if img_id is None:
            self.render_view()
            return

        page = self.doc[page_idx]
        irect, img = self._get_page_pixmap_and_image(page_idx, page, old_pe["dpi"])
        if img.width != old_pe["w"] or img.height != old_pe["h"]:
            del page
            self.render_view()
            return

        new_photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfigure(img_id, image=new_photo)
        new_pe = self._build_page_entry_dict(
            page_idx, page, old_pe["x"], old_pe["y"], irect, img, old_pe["dpi"],
            canvas_img_id=img_id, photo=new_photo,
        )
        del page

        self._rendered_pages[list_idx] = new_pe
        if self.view_mode == "continuous" and page_idx in self._continuous_page_entries:
            self._continuous_page_entries[page_idx] = new_pe
            self._continuous_page_photos[page_idx] = new_photo
            self._rendered_photos = [
                self._continuous_page_photos[p["page_idx"]]
                for p in self._rendered_pages
                if p["page_idx"] in self._continuous_page_photos
            ]
        else:
            old_photo = old_pe.get("photo")
            replaced = False
            for pi, ph_ref in enumerate(self._rendered_photos):
                if ph_ref is old_photo:
                    self._rendered_photos[pi] = new_photo
                    replaced = True
                    break
            if not replaced:
                self._rendered_photos.append(new_photo)

        self.canvas.delete("annot_hover")
        self.canvas.delete("link_hover")
        self._last_hover_xref = None
        self._last_hover_link = None
        if self._drawn_sel_sig is not None and self._last_sel_spans:
            self._drawn_sel_sig = None
            self._highlight_selection_spans(self._last_sel_spans)

    def _render_single_page_mode(self, dpi: int, canv_w: int, canv_h: int):
        page = self.doc[self.current_page]
        irect, img = self._get_page_pixmap_and_image(self.current_page, page, dpi)

        x = max(20, (canv_w - img.width) // 2)
        y = max(20, (canv_h - img.height) // 2)

        photo, img_id = self._draw_page_shadow_and_image(x, y, img)
        self.canvas.configure(scrollregion=(0, 0, max(canv_w, x + img.width + 20), max(canv_h, y + img.height + 20)))
        self._append_rendered_page(self.current_page, page, x, y, irect, img, dpi, canvas_img_id=img_id, photo=photo)

    def _render_double_page_mode(self, dpi: int, canv_w: int, canv_h: int):
        p1_idx = self.current_page
        p2_idx = self.current_page + 1 if self.current_page + 1 < self.total_pages else None

        page1 = self.doc[p1_idx]
        irect1, img1 = self._get_page_pixmap_and_image(p1_idx, page1, dpi)

        total_w = img1.width
        max_h = img1.height
        page2 = img2 = irect2 = None
        if p2_idx is not None:
            page2 = self.doc[p2_idx]
            irect2, img2 = self._get_page_pixmap_and_image(p2_idx, page2, dpi)
            total_w += img2.width + 16
            max_h = max(max_h, img2.height)

        start_x = max(20, (canv_w - total_w) // 2)
        y = max(20, (canv_h - max_h) // 2)

        ph1, id1 = self._draw_page_shadow_and_image(start_x, y, img1)
        self._append_rendered_page(p1_idx, page1, start_x, y, irect1, img1, dpi, canvas_img_id=id1, photo=ph1)

        if img2 is not None and page2 is not None and irect2 is not None:
            x2 = start_x + img1.width + 16
            ph2, id2 = self._draw_page_shadow_and_image(x2, y, img2)
            self._append_rendered_page(p2_idx, page2, x2, y, irect2, img2, dpi, canvas_img_id=id2, photo=ph2)

        self.canvas.configure(scrollregion=(0, 0, max(canv_w, start_x + total_w + 20), max(canv_h, y + max_h + 20)))

    def _update_page_indicator(self, page_idx: int):
        self.entry_page.delete(0, "end")
        self.entry_page.insert(0, str(page_idx + 1))
        self._highlight_active_left_thumb(page_idx)

    def _on_v_scrollbar_cmd(self, *args):
        self.canvas.yview(*args)
        if self.view_mode == "continuous":
            self._schedule_continuous_sync()

    def _on_canvas_yscroll_set(self, first, last):
        self.v_scrollbar.set(first, last)
        if self.view_mode == "continuous" and self._continuous_layout:
            self._schedule_continuous_sync()

    def _schedule_continuous_sync(self):
        if self._cont_sync_job is not None:
            return
        self._cont_sync_job = self.after(16, self._run_scheduled_continuous_sync)

    def _run_scheduled_continuous_sync(self):
        self._cont_sync_job = None
        if self._active_stroke is not None or self._drag_annot is not None or self._erasing_drag:
            self._schedule_continuous_sync()
            return
        self._sync_continuous_visible_pages(force=False)

    def _render_continuous_mode(self, dpi: int, canv_w: int):
        """Tüm belge için sanal sayfa yerleşimi hesaplar ve yalnızca ekranda görünen sayfaları rasterize eder."""
        scale = dpi / 72.0
        y_offset = 20
        max_page_w = 0
        self._continuous_layout = []
        self._continuous_y_ends = []

        if len(self._page_sizes_pt) != self.total_pages:
            self._page_sizes_pt = [(max(1.0, p.rect.width), max(1.0, p.rect.height)) for p in self.doc]

        for i in range(self.total_pages):
            pt_w, pt_h = self._page_sizes_pt[i]
            pw = max(1, int(round(pt_w * scale)))
            ph = max(1, int(round(pt_h * scale)))
            x = max(20, (canv_w - pw) // 2)
            self._continuous_layout.append({
                "page_idx": i,
                "x": x,
                "y": y_offset,
                "w": pw,
                "h": ph,
                "dpi": dpi,
            })
            self._continuous_y_ends.append(y_offset + ph)
            max_page_w = max(max_page_w, pw)
            y_offset += ph + 20

        self._continuous_total_w = max(canv_w, max_page_w + 40)
        self._continuous_total_h = max(120, y_offset + 30)
        self.canvas.configure(scrollregion=(0, 0, self._continuous_total_w, self._continuous_total_h))

        # Geçerli sayfa ekranda değilse onun konumuna hizala
        if 0 <= self.current_page < len(self._continuous_layout):
            cur_box = self._continuous_layout[self.current_page]
            vy0 = self.canvas.canvasy(0)
            vy1 = vy0 + max(120, self.canvas.winfo_height())
            if cur_box["y"] + cur_box["h"] < vy0 or cur_box["y"] > vy1:
                self.canvas.yview_moveto(max(0.0, (cur_box["y"] - 18) / self._continuous_total_h))

        self._sync_continuous_visible_pages(force=True)

    def _sync_continuous_visible_pages(self, force: bool = False):
        if self.doc is None or self.view_mode != "continuous" or not self._continuous_layout:
            return

        canv_h = max(120, self.canvas.winfo_height())
        vy0 = self.canvas.canvasy(0)
        vy1 = vy0 + canv_h
        buf = 260

        # O(log N) ikili arama ile yalnızca görünür penceredeki sayfaları bul
        best_page = self.current_page
        best_ratio = 0.0
        target_indices: list[int] = []
        n_pages = len(self._continuous_layout)
        start_i = bisect.bisect_left(self._continuous_y_ends, vy0 - buf) if self._continuous_y_ends else 0

        for idx in range(start_i, n_pages):
            box = self._continuous_layout[idx]
            by0 = box["y"]
            if by0 > vy1 + buf:
                break
            by1 = by0 + box["h"]
            if by1 >= vy0 - buf:
                target_indices.append(box["page_idx"])
            overlap = min(vy1, by1) - max(vy0, by0)
            if overlap > 0:
                ratio = overlap / max(1.0, box["h"])
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_page = box["page_idx"]

        if best_ratio == 0.0 and self._continuous_y_ends:
            fb_i = min(n_pages - 1, bisect.bisect_right(self._continuous_y_ends, vy0))
            best_page = self._continuous_layout[fb_i]["page_idx"]

        if best_page != self.current_page:
            self.current_page = best_page
            self._update_page_indicator(best_page)

        target_set = set(target_indices)
        if not force and target_set == self._continuous_rendered_set:
            return

        if force:
            self._continuous_rendered_set.clear()
            self._continuous_page_entries.clear()
            self._continuous_page_photos.clear()
            self._rendered_photos.clear()
            self._rendered_pages.clear()
            self._sel_overlay_photo = None
            self._drawn_sel_sig = None
            self._last_sel_range = None
            self._sel_start_info = None
            self.canvas.delete("all")

        leaving = self._continuous_rendered_set - target_set
        for old_i in leaving:
            self.canvas.delete(f"cont_page_{old_i}")
            self._continuous_page_entries.pop(old_i, None)
            self._continuous_page_photos.pop(old_i, None)

        for i in target_indices:
            if i not in self._continuous_page_entries:
                box = self._continuous_layout[i]
                page = self.doc[i]
                irect, img = self._get_page_pixmap_and_image(i, page, box["dpi"])
                photo, img_id = self._draw_page_shadow_and_image(box["x"], box["y"], img, extra_tag=f"cont_page_{i}")
                entry = self._build_page_entry_dict(
                    i, page, box["x"], box["y"], irect, img, box["dpi"], canvas_img_id=img_id, photo=photo
                )
                del page
                self._continuous_page_photos[i] = photo
                self._continuous_page_entries[i] = entry

        self._continuous_rendered_set = target_set
        self._rendered_pages = [self._continuous_page_entries[i] for i in target_indices if i in self._continuous_page_entries]
        self._rendered_photos = [self._continuous_page_photos[i] for i in target_indices if i in self._continuous_page_photos]
        self._render_find_highlights()

    # ======================== 8. FARE ETKİLEŞİMİ & ANOTASYON SEÇİMİ ========================
    def _find_page_at(self, cx: float, cy: float) -> int | None:
        for i, p in enumerate(self._rendered_pages):
            if p["x"] <= cx <= p["x"] + p["w"] and p["y"] <= cy <= p["y"] + p["h"]:
                return i
        return None

    def _find_sticky_at(self, p_entry: dict, cx: float, cy: float) -> dict | None:
        for st in p_entry.get("sticky_annots", ()):
            ax0, ay0, ax1, ay1 = st["rect"]
            if (ax0 - 6) <= cx <= (ax1 + 6) and (ay0 - 6) <= cy <= (ay1 + 6):
                return st
        return None

    def _find_freetext_at(self, p_entry: dict, cx: float, cy: float) -> dict | None:
        for ft in p_entry.get("freetext_annots", ()):
            ax0, ay0, ax1, ay1 = ft["rect"]
            if (ax0 - 5) <= cx <= (ax1 + 5) and (ay0 - 5) <= cy <= (ay1 + 5):
                return ft
        return None

    def _hit_freetext_border(self, ft_rect: tuple[float, float, float, float], cx: float, cy: float, tol: float = 9.0) -> bool:
        ax0, ay0, ax1, ay1 = ft_rect
        if not ((ax0 - tol) <= cx <= (ax1 + tol) and (ay0 - tol) <= cy <= (ay1 + tol)):
            return False
        near_lr = abs(cx - ax0) <= tol or abs(cx - ax1) <= tol
        near_tb = abs(cy - ay0) <= tol or abs(cy - ay1) <= tol
        return near_lr or near_tb

    def _on_canvas_hover(self, event):
        if self._active_stroke is not None or self._active_shape is not None or self._erasing_drag or self._drag_annot is not None or self._is_panning:
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)

        hovered_xref = None
        hover_rect = None
        hover_color = "#3B82F6"
        hover_is_ft = False
        hovered_link = None
        if self._space_pan_down:
            new_cursor = "fleur"
        elif self.interaction_mode == "pen":
            new_cursor = "circle" if self.pen_eraser_mode else "pencil"
        elif self.interaction_mode == "shape":
            new_cursor = "circle" if self.pen_eraser_mode else "tcross"
        elif self.interaction_mode == "freetext":
            new_cursor = "tcross"
        elif self.interaction_mode == "sticky":
            new_cursor = "plus"
        else:
            new_cursor = "xterm"

        if not self._space_pan_down and p_idx is not None:
            p_entry = self._rendered_pages[p_idx]
            if self.interaction_mode in ("pen", "shape"):
                if self.pen_eraser_mode:
                    hit_ink = find_ink_at(p_entry, cx, cy)
                    if hit_ink is not None:
                        hovered_xref = hit_ink["xref"]
                        hover_rect = hit_ink["rect"]
                        hover_color = "#DC2626"
                        new_cursor = "hand2"
            elif self.interaction_mode != "edit_text":
                hit_st = self._find_sticky_at(p_entry, cx, cy)
                if hit_st is not None:
                    hovered_xref = hit_st["xref"]
                    hover_rect = hit_st["rect"]
                    hover_color = "#D97706"
                    new_cursor = "hand2"
                else:
                    hit_ft = self._find_freetext_at(p_entry, cx, cy)
                    if hit_ft is not None:
                        hovered_xref = hit_ft["xref"]
                        hover_rect = hit_ft["rect"]
                        hover_color = "#0284C7"
                        hover_is_ft = True
                        new_cursor = "fleur" if self._hit_freetext_border(hit_ft["rect"], cx, cy) else "hand2"
                    elif self.interaction_mode == "select":
                        hit_lnk = self._find_link_at(p_entry, cx, cy)
                        if hit_lnk is not None:
                            hovered_link = (p_entry["page_idx"], hit_lnk["rect"], hit_lnk.get("label", ""))
                            new_cursor = "hand2"

        self._set_canvas_cursor(new_cursor)

        if hovered_xref != self._last_hover_xref:
            self.canvas.delete("annot_hover")
            self._last_hover_xref = hovered_xref
            if hover_rect is not None:
                hx0, hy0, hx1, hy1 = hover_rect
                self.canvas.create_rectangle(
                    hx0 - 4,
                    hy0 - 4,
                    hx1 + 4,
                    hy1 + 4,
                    outline=hover_color,
                    width=1.8 if hover_is_ft else 1.5,
                    dash=(5, 3) if hover_is_ft else (4, 3),
                    tags="annot_hover",
                )
                if hover_is_ft:
                    for kx, ky in ((hx0 - 4, hy0 - 4), (hx1 + 4, hy0 - 4), (hx0 - 4, hy1 + 4), (hx1 + 4, hy1 + 4)):
                        self.canvas.create_rectangle(
                            kx - 3,
                            ky - 3,
                            kx + 3,
                            ky + 3,
                            fill="#FFFFFF",
                            outline=hover_color,
                            width=1.5,
                            tags="annot_hover",
                        )

        hover_link_sig = (hovered_link[0], hovered_link[1]) if hovered_link is not None else None
        if hover_link_sig != self._last_hover_link:
            self.canvas.delete("link_hover")
            self._last_hover_link = hover_link_sig
            if hovered_link is not None:
                _, (lx0, ly0, lx1, ly1), l_lbl = hovered_link
                self.canvas.create_line(
                    lx0,
                    ly1 + 1,
                    lx1,
                    ly1 + 1,
                    fill="#2563EB",
                    width=1.6,
                    tags="link_hover",
                )
                self.canvas.create_rectangle(
                    lx0 - 1,
                    ly0 - 1,
                    lx1 + 1,
                    ly1 + 1,
                    outline="#93C5FD",
                    width=1.0,
                    dash=(3, 2),
                    tags="link_hover",
                )
                self._link_hover_status_active = True
                self.status_label.configure(text=f"🔗 Bağlantı: {l_lbl}")
            elif self._link_hover_status_active:
                self._link_hover_status_active = False
                if self.doc is not None:
                    self.status_label.configure(text=f"Sayfa {self.current_page + 1} / {self.total_pages}")

    @staticmethod
    def _find_link_at(p_entry: dict, cx: float, cy: float) -> dict | None:
        for lnk in reversed(p_entry.get("links", ())):
            lx0, ly0, lx1, ly1 = lnk["rect"]
            if (lx0 - 1.0) <= cx <= (lx1 + 1.0) and (ly0 - 1.0) <= cy <= (ly1 + 1.0):
                return lnk
        return None

    def _push_nav_history(self):
        if self.doc is None:
            return
        try:
            y_frac = float(self.canvas.yview()[0])
        except Exception:
            y_frac = 0.0
        state = (self.current_page, y_frac)
        if not self._nav_history or self._nav_history[-1][0] != state[0] or abs(self._nav_history[-1][1] - state[1]) > 0.002:
            self._nav_history.append(state)
            if len(self._nav_history) > 40:
                self._nav_history = self._nav_history[-40:]

    def _navigate_back_link(self, _event=None):
        if self.doc is None or not self._nav_history:
            return
        prev_page, prev_y = self._nav_history.pop()
        if 0 <= prev_page < self.total_pages:
            self.go_to_page(prev_page)
            if self.view_mode == "continuous" and len(self._continuous_layout) == self.total_pages:
                self.canvas.yview_moveto(max(0.0, min(1.0, prev_y)))
                self._sync_continuous_visible_pages(force=False)
                self.current_page = prev_page
                self._update_page_indicator(prev_page)
            self.status_label.configure(text=f"↩ Önceki konuma dönüldü (Sayfa {prev_page + 1}).")

    def _jump_to_internal_dest(self, target_p: int, to_y: float | None = None):
        if self.doc is None or not (0 <= target_p < self.total_pages):
            return
        self._push_nav_history()
        self.go_to_page(target_p)
        if to_y is not None:
            pg = self.doc[target_p]
            pg_h = max(1.0, float(pg.rect.height))
            del pg
            frac_in_page = max(0.0, min(1.0, float(to_y) / pg_h))
            if self.view_mode == "continuous" and len(self._continuous_layout) == self.total_pages:
                target_box = self._continuous_layout[target_p]
                target_y = target_box["y"] + frac_in_page * target_box["h"] - 24
                self.canvas.yview_moveto(max(0.0, min(1.0, target_y / max(1.0, self._continuous_total_h))))
                self._sync_continuous_visible_pages(force=False)
                self.current_page = target_p
                self._update_page_indicator(target_p)
            else:
                y0, y1 = self.canvas.yview()
                if (y1 - y0) < 0.99:
                    self.canvas.yview_moveto(max(0.0, frac_in_page - 0.04))
        self.status_label.configure(text=f"↪ Sayfa {target_p + 1} konumuna gidildi (Geri: Alt+Sol).")

    def _follow_pdf_link(self, lnk: dict):
        if self.doc is None or not lnk:
            return
        kind = lnk.get("kind")
        if kind == "goto":
            self._jump_to_internal_dest(lnk["page"], lnk.get("to_y"))
            return
        if kind == "named":
            name = (lnk.get("name") or "").strip()
            low = name.lower()
            if low == "goback":
                self._navigate_back_link()
                return
            if low == "nextpage":
                self._push_nav_history()
                self.next_page()
                return
            if low == "prevpage":
                self._push_nav_history()
                self.prev_page()
                return
            if low == "firstpage":
                self._jump_to_internal_dest(0, None)
                return
            if low == "lastpage" and self.total_pages > 0:
                self._jump_to_internal_dest(self.total_pages - 1, None)
                return
            try:
                names = self.doc.resolve_names()
                dest = names.get(name) if isinstance(names, dict) else None
                if isinstance(dest, dict) and isinstance(dest.get("page"), int):
                    to_pt = dest.get("to")
                    to_y = float(to_pt[1]) if isinstance(to_pt, (tuple, list)) and len(to_pt) >= 2 else (
                        float(to_pt.y) if hasattr(to_pt, "y") else None
                    )
                    self._jump_to_internal_dest(dest["page"], to_y)
                    return
            except Exception:
                pass
            self.status_label.configure(text=f"Bağlantı hedefi çözümlenemedi: {name}")
            return
        if kind == "uri":
            uri = (lnk.get("uri") or "").strip()
            parsed = urlparse(uri)
            if parsed.scheme.lower() not in ("http", "https", "mailto"):
                messagebox.showwarning(
                    "Güvenli Olmayan Bağlantı",
                    f"Güvenlik nedeniyle yalnızca web (http/https) ve e-posta (mailto) bağlantıları açılabilir:\n\n{uri}",
                )
                return
            confirmed = messagebox.askyesno(
                "Harici Bağlantıyı Aç",
                f"Bu PDF içindeki harici bağlantıyı varsayılan tarayıcınızda açmak istiyor musunuz?\n\n{uri}",
            )
            if confirmed:
                webbrowser.open(uri, new=2)
                self.status_label.configure(text=f"🌐 Bağlantı tarayıcıda açıldı: {uri[:60]}")
            else:
                self.status_label.configure(text="Bağlantı açma iptal edildi.")

    def _on_pan_start(self, event):
        self._is_panning = True
        self.canvas.scan_mark(event.x, event.y)
        self._set_canvas_cursor("fleur")

    def _on_pan_move(self, event):
        if self._is_panning:
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_pan_end(self, _event=None):
        if self._is_panning:
            self._is_panning = False
            self._restore_mode_cursor()

    def _restore_mode_cursor(self):
        if self._space_pan_down:
            self._set_canvas_cursor("fleur")
        elif self.interaction_mode == "pen":
            self._set_canvas_cursor("circle" if self.pen_eraser_mode else "pencil")
        elif self.interaction_mode == "shape":
            self._set_canvas_cursor("circle" if self.pen_eraser_mode else "tcross")
        elif self.interaction_mode == "freetext":
            self._set_canvas_cursor("tcross")
        elif self.interaction_mode == "sticky":
            self._set_canvas_cursor("plus")
        else:
            self._set_canvas_cursor("xterm")

    def _on_canvas_left_down(self, event):
        if self._space_pan_down:
            self._on_pan_start(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)

        if p_idx is None:
            self._clear_selection()
            self._close_sticky_popup()
            self._close_freetext_editor()
            return

        p_entry = self._rendered_pages[p_idx]

        if self.interaction_mode == "pen":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            if self.pen_eraser_mode:
                self._erasing_drag = True
                self._erase_ink_at(p_entry, cx, cy)
            else:
                self._start_pen_stroke(p_idx, p_entry, cx, cy)
            return

        if self.interaction_mode == "shape":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            if self.pen_eraser_mode:
                self._erasing_drag = True
                self._erase_ink_at(p_entry, cx, cy)
            else:
                self._start_shape_draw(p_entry, cx, cy)
            return

        if self.interaction_mode == "sticky":
            hit_sticky = self._find_sticky_at(p_entry, cx, cy)
            if hit_sticky is not None:
                self._close_freetext_editor()
                self._toggle_sticky_bubble(p_entry["page_idx"], hit_sticky, event.x_root, event.y_root)
            else:
                self._close_freetext_editor()
                self._create_new_sticky_note(p_entry, cx, cy, event.x_root, event.y_root)
            return

        if self.interaction_mode == "edit_text":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_inline_text_editor()
            self._handle_edit_text_click(p_idx, p_entry, cx, cy)
            return

        if self.interaction_mode == "freetext":
            hit_sticky = self._find_sticky_at(p_entry, cx, cy)
            if hit_sticky is not None:
                self._close_freetext_editor()
                self._toggle_sticky_bubble(p_entry["page_idx"], hit_sticky, event.x_root, event.y_root)
                return
            self._close_sticky_popup()
            hit_ft = self._find_freetext_at(p_entry, cx, cy)
            if hit_ft is not None:
                ax0, ay0, ax1, ay1 = hit_ft["rect"]
                self._drag_annot = {
                    "kind": "freetext",
                    "page_idx": p_entry["page_idx"],
                    "annot": hit_ft,
                    "start_cx": cx,
                    "start_cy": cy,
                    "offset_x": cx - ax0,
                    "offset_y": cy - ay0,
                    "w": max(24.0, ax1 - ax0),
                    "h": max(18.0, ay1 - ay0),
                    "root_x": event.x_root,
                    "root_y": event.y_root,
                    "moved": False,
                }
                return
            self._open_freetext_editor(p_entry, cx, cy, event.x_root, event.y_root, existing_ft=None)
            return

        # Metin Seç modunda: Yapışkan Not veya Metin Kutusu üzerinde basıldıysa tıklama=aç, sürükleme=taşı
        hit_sticky = self._find_sticky_at(p_entry, cx, cy)
        if hit_sticky is not None:
            self._clear_selection()
            self._close_freetext_editor()
            ax0, ay0, ax1, ay1 = hit_sticky["rect"]
            self._drag_annot = {
                "kind": "sticky",
                "page_idx": p_entry["page_idx"],
                "annot": hit_sticky,
                "start_cx": cx,
                "start_cy": cy,
                "offset_x": cx - ax0,
                "offset_y": cy - ay0,
                "w": max(20.0, ax1 - ax0),
                "h": max(20.0, ay1 - ay0),
                "root_x": event.x_root,
                "root_y": event.y_root,
                "moved": False,
            }
            return

        hit_ft = self._find_freetext_at(p_entry, cx, cy)
        if hit_ft is not None:
            self._clear_selection()
            self._close_sticky_popup()
            ax0, ay0, ax1, ay1 = hit_ft["rect"]
            self._drag_annot = {
                "kind": "freetext",
                "page_idx": p_entry["page_idx"],
                "annot": hit_ft,
                "start_cx": cx,
                "start_cy": cy,
                "offset_x": cx - ax0,
                "offset_y": cy - ay0,
                "w": max(24.0, ax1 - ax0),
                "h": max(18.0, ay1 - ay0),
                "root_x": event.x_root,
                "root_y": event.y_root,
                "moved": False,
            }
            return

        self._close_sticky_popup()
        self._close_freetext_editor()
        self._press_pos = (cx, cy, event.x_root, event.y_root)
        self._on_selection_start(p_idx, cx, cy)

    # ======================== 8b. SERBEST KALEM ÇİZİM & SİLGİ MOTORU ========================
    def _start_pen_stroke(self, p_idx: int, p_entry: dict, cx: float, cy: float):
        self.canvas.delete("active_ink_preview")
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        self._active_stroke = {
            "p_idx": p_idx,
            "page_idx": p_entry["page_idx"],
            "points": [(px, py)],
            "flat_coords": [px, py],
            "disp_pts": [(float(dpt.x), float(dpt.y))],
            "dpi": p_entry["dpi"],
            "line_id": None,
            "dot_id": None,
        }
        self._draw_live_pen_segment(p_entry["dpi"], (px, py), (px, py), is_dot=True)

    def _draw_live_pen_segment(self, dpi: int, p0: tuple[float, float], p1: tuple[float, float], is_dot: bool = False):
        scale_px = dpi / 72.0
        px_w = max(1.5, self.pen_width * scale_px)
        x0, y0 = p0
        x1, y1 = p1

        if self.pen_nib == "calligraphy":
            half_w = max(self.pen_width * 0.85, 2.5) * scale_px
            ux = half_w * 0.70710678
            uy = -half_w * 0.70710678
            if is_dot:
                pts = [x0 - ux, y0 - uy, x0 + ux, y0 + uy, x0 + ux + 1.5, y0 + uy + 1.5, x0 - ux + 1.5, y0 - uy + 1.5]
            else:
                cross = (x1 - x0) * (2.0 * uy) - (y1 - y0) * (2.0 * ux)
                if abs(cross) < 1e-3:
                    nx, ny = -uy * 0.35, ux * 0.35
                    pts = [x0 - ux - nx, y0 - uy - ny, x0 + ux - nx, y0 + uy - ny, x1 + ux + nx, y1 + uy + ny, x1 - ux + nx, y1 - uy + ny]
                else:
                    pts = [x0 - ux, y0 - uy, x0 + ux, y0 + uy, x1 + ux, y1 + uy, x1 - ux, y1 - uy]
            self.canvas.create_polygon(*pts, fill=self.pen_color, outline=self.pen_color, tags="active_ink_preview")
            return

        if is_dot and self._active_stroke is not None:
            if self.pen_nib == "highlighter":
                r = max(px_w * 2.8, 10.0 * scale_px) * 0.5
                self._active_stroke["dot_id"] = self.canvas.create_rectangle(
                    x0 - r, y0 - r, x0 + r, y0 + r,
                    fill=self.pen_color, outline="", stipple="gray50", tags="active_ink_preview",
                )
            else:
                r = px_w * 0.5
                self._active_stroke["dot_id"] = self.canvas.create_oval(
                    x0 - r, y0 - r, x0 + r, y0 + r,
                    fill=self.pen_color, outline="", tags="active_ink_preview",
                )
            return

        if self._active_stroke is None:
            return
        if self._active_stroke.get("dot_id") is not None:
            self.canvas.delete(self._active_stroke["dot_id"])
            self._active_stroke["dot_id"] = None

        flat = self._active_stroke["flat_coords"]
        line_id = self._active_stroke.get("line_id")
        if line_id is not None and len(flat) <= 240:
            self.canvas.coords(line_id, *flat)
            return
        if line_id is not None and len(flat) > 240:
            # Çok uzun çizgilerde O(N²) Tcl koordinat kopyasını önlemek için son noktadan yeni parça başlat
            flat[:] = flat[-4:]

        kwargs = {"fill": self.pen_color, "joinstyle": tk.ROUND, "tags": "active_ink_preview"}
        if self.pen_nib == "highlighter":
            kwargs["width"] = max(px_w * 2.8, 10.0 * scale_px)
            kwargs["capstyle"] = tk.PROJECTING
            kwargs["stipple"] = "gray50"
        elif self.pen_nib == "dashed":
            kwargs["width"] = px_w
            kwargs["capstyle"] = tk.ROUND
            kwargs["dash"] = (max(4, int(round(px_w * 3.0))), max(3, int(round(px_w * 2.0))))
        elif self.pen_nib == "dotted":
            kwargs["width"] = px_w
            kwargs["capstyle"] = tk.ROUND
            kwargs["dash"] = (1, max(4, int(round(px_w * 2.4))))
        else:
            kwargs["width"] = px_w
            kwargs["capstyle"] = tk.ROUND

        self._active_stroke["line_id"] = self.canvas.create_line(*flat, **kwargs)

    def _continue_pen_stroke(self, cx: float, cy: float):
        if self._active_stroke is None:
            return
        p_entry = self._get_rendered_page_by_id(self._active_stroke["page_idx"])
        if p_entry is None:
            return
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        pts = self._active_stroke["points"]
        lx, ly = pts[-1]
        if (px - lx) ** 2 + (py - ly) ** 2 < 2.25:
            return
        pts.append((px, py))
        self._active_stroke["flat_coords"].extend((px, py))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        self._active_stroke["disp_pts"].append((float(dpt.x), float(dpt.y)))
        self._draw_live_pen_segment(self._active_stroke["dpi"], (lx, ly), (px, py))

    def _finish_pen_stroke(self):
        if self._active_stroke is None:
            return
        stroke = self._active_stroke
        self._active_stroke = None
        self.canvas.delete("active_ink_preview")

        if self.doc is None:
            return
        p_entry = self._get_rendered_page_by_id(stroke["page_idx"])
        if p_entry is None:
            return
        try:
            new_xref = create_ink_annot(
                self.doc,
                p_entry,
                stroke["points"],
                self.pen_color,
                self.pen_width,
                self.pen_nib,
                disp_pts_override=stroke.get("disp_pts"),
            )
            self._ink_undo_stack.append((stroke["page_idx"], new_xref))
            self._commit_page_edit(stroke["page_idx"])
        except Exception as e:
            messagebox.showerror("Hata", f"Kalem çizimi eklenemedi:\n{e}")

    def _start_shape_draw(self, p_entry: dict, cx: float, cy: float):
        self.canvas.delete("active_shape_preview")
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        self._active_shape = {
            "page_idx": p_entry["page_idx"],
            "kind": self.shape_kind,
            "start_cx": px,
            "start_cy": py,
            "end_cx": px,
            "end_cy": py,
            "start_disp": (float(dpt.x), float(dpt.y)),
            "end_disp": (float(dpt.x), float(dpt.y)),
            "dpi": p_entry["dpi"],
        }

    def _continue_shape_draw(self, cx: float, cy: float, shift_down: bool = False):
        sh = self._active_shape
        if sh is None:
            return
        p_entry = self._get_rendered_page_by_id(sh["page_idx"])
        if p_entry is None:
            return
        min_x, max_x = p_entry["x"], p_entry["x"] + p_entry["w"]
        min_y, max_y = p_entry["y"], p_entry["y"] + p_entry["h"]
        px = max(min_x, min(cx, max_x))
        py = max(min_y, min(cy, max_y))
        sx, sy = sh["start_cx"], sh["start_cy"]
        kind = sh["kind"]

        if shift_down:
            if kind in ("rect", "ellipse"):
                side = max(abs(px - sx), abs(py - sy))
                px = sx + (side if px >= sx else -side)
                py = sy + (side if py >= sy else -side)
            else:
                dx, dy = px - sx, py - sy
                ang = round(math.atan2(dy, dx) / (math.pi / 4.0)) * (math.pi / 4.0)
                dist = math.hypot(dx, dy)
                px = sx + dist * math.cos(ang)
                py = sy + dist * math.sin(ang)
            px = max(min_x, min(px, max_x))
            py = max(min_y, min(py, max_y))

        sh["end_cx"] = px
        sh["end_cy"] = py
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        sh["end_disp"] = (float(dpt.x), float(dpt.y))

        self.canvas.delete("active_shape_preview")
        px_w = max(1.5, self.shape_width * (sh["dpi"] / 72.0))
        dash_opt = (6, 4) if self.shape_dashed else None
        if kind in ("rect", "ellipse"):
            x0, x1 = min(sx, px), max(sx, px)
            y0, y1 = min(sy, py), max(sy, py)
            kw = {
                "outline": self.shape_color,
                "width": px_w,
                "tags": "active_shape_preview",
            }
            if dash_opt:
                kw["dash"] = dash_opt
            if self.shape_filled:
                kw["fill"] = self.shape_color
                kw["stipple"] = "gray25"
            if kind == "rect":
                self.canvas.create_rectangle(x0, y0, x1, y1, **kw)
            else:
                self.canvas.create_oval(x0, y0, x1, y1, **kw)
        else:
            kw = {
                "fill": self.shape_color,
                "width": px_w,
                "capstyle": tk.ROUND,
                "tags": "active_shape_preview",
            }
            if dash_opt:
                kw["dash"] = dash_opt
            if kind in ("arrow_open", "arrow_closed"):
                kw["arrow"] = tk.LAST
                kw["arrowshape"] = (12, 15, 5)
            elif kind == "arrow_double":
                kw["arrow"] = tk.BOTH
                kw["arrowshape"] = (11, 14, 5)
            self.canvas.create_line(sx, sy, px, py, **kw)

    def _finish_shape_draw(self):
        if self._active_shape is None:
            return
        sh = self._active_shape
        self._active_shape = None
        self.canvas.delete("active_shape_preview")

        if self.doc is None:
            return
        p_entry = self._get_rendered_page_by_id(sh["page_idx"])
        if p_entry is None:
            return
        try:
            new_xref = create_shape_annot(
                self.doc,
                p_entry,
                sh["kind"],
                (sh["start_cx"], sh["start_cy"]),
                (sh["end_cx"], sh["end_cy"]),
                self.shape_color,
                self.shape_width,
                dashed=self.shape_dashed,
                filled=self.shape_filled,
                p1_disp_override=sh.get("start_disp"),
                p2_disp_override=sh.get("end_disp"),
            )
            self._ink_undo_stack.append((sh["page_idx"], new_xref))
            self._commit_page_edit(sh["page_idx"])
            self.status_label.configure(text="✓ Şekil / ok PDF'e eklendi (Silgi veya Ctrl+Z ile kaldırılabilir).")
        except Exception as e:
            messagebox.showerror("Hata", f"Şekil eklenemedi:\n{e}")

    def _erase_ink_at(self, p_entry: dict, cx: float, cy: float) -> bool:
        hit_ink = find_ink_at(p_entry, cx, cy)
        if hit_ink is None or self.doc is None:
            return False
        xref = hit_ink["xref"]
        page_idx = p_entry["page_idx"]
        try:
            delete_annot_by_xref(self.doc, page_idx, xref)
            self._ink_undo_stack = [item for item in self._ink_undo_stack if item != (page_idx, xref)]
            self._invalidate_page_cache(page_idx)
            self._mark_unsaved(True)
            self._refresh_single_rendered_page(page_idx)
            self._refresh_right_panel_tabs()
            self.status_label.configure(text="✓ Çizim / şekil silindi.")
            return True
        except Exception:
            return False

    def undo_last_ink(self):
        if self.doc is None or not self._ink_undo_stack:
            return
        page_idx, xref = self._ink_undo_stack.pop()
        if not (0 <= page_idx < self.total_pages):
            return
        try:
            delete_annot_by_xref(self.doc, page_idx, xref)
            self._invalidate_page_cache(page_idx)
            self._mark_unsaved(True)
            self._refresh_single_rendered_page(page_idx)
            self._refresh_right_panel_tabs()
            self.status_label.configure(text="✓ Son çizim / şekil geri alındı.")
        except Exception:
            pass

    # ======================== 9. METİN KUTUSU (FREETEXT) EDİTÖRÜ ========================
    def _close_freetext_editor(self):
        if self._freetext_popup is not None:
            try:
                self._freetext_popup.destroy()
            except Exception:
                pass
            self._freetext_popup = None

    def _open_freetext_editor(self, p_entry: dict, cx: float, cy: float, root_x: int, root_y: int, existing_ft: dict | None = None):
        self._close_freetext_editor()
        page_idx = p_entry["page_idx"]

        def on_apply(raw_text: str, meta_dict: dict, css_font: str, box_w_pts: float, box_h_pts: float):
            try:
                upsert_freetext_annot(
                    self.doc,
                    p_entry,
                    cx,
                    cy,
                    raw_text,
                    meta_dict,
                    css_font,
                    box_w_pts,
                    box_h_pts,
                    self._freetext_meta,
                    existing_ft=existing_ft,
                )
                self._invalidate_page_cache(page_idx)
                self._mark_unsaved(True)
                self._close_freetext_editor()
                self.render_view()
                self.status_label.configure(text="✓ Metin kutusu güncellendi. Düzenlemek için kutuya tekrar tıklayabilirsiniz.")
            except Exception as e:
                messagebox.showerror("Hata", f"Metin kutusu eklenemedi:\n{e}")

        def on_delete():
            if existing_ft is None:
                return
            try:
                delete_annot_by_xref(self.doc, page_idx, existing_ft["xref"])
                self._freetext_meta.pop(existing_ft["xref"], None)
                self._invalidate_page_cache(page_idx)
                self._mark_unsaved(True)
                self._close_freetext_editor()
                self.render_view()
                self.status_label.configure(text="✓ Metin kutusu silindi.")
            except Exception as e:
                messagebox.showerror("Hata", f"Silinemedi:\n{e}")

        self._freetext_popup = FreeTextEditorPopup(
            self,
            root_x=root_x,
            root_y=root_y,
            existing_ft=existing_ft,
            on_apply=on_apply,
            on_delete=on_delete,
            on_close=self._close_freetext_editor,
        )

    # ======================== 10. RENKLİ YAPIŞKAN NOT (KESİN KONUM & GARANTİLİ AÇ/KAPA) ========================
    def _create_new_sticky_note(self, p_entry: dict, cx: float, cy: float, root_x: int, root_y: int):
        page_idx = p_entry["page_idx"]
        new_xref, sticky_info = create_sticky_annot(self.doc, p_entry, cx, cy, self.sticky_color_key)

        self._sticky_cache[new_xref] = {
            "page_idx": page_idx,
            "content": "",
            "theme_key": self.sticky_color_key,
        }
        self._invalidate_page_cache(page_idx)
        self._mark_unsaved(True)
        self.render_view()
        self._open_sticky_bubble(page_idx, sticky_info, root_x, root_y)

    def _toggle_sticky_bubble(self, page_idx: int, sticky_info: dict, root_x: int, root_y: int):
        if self._sticky_popup is not None and self._open_sticky_xref == sticky_info["xref"]:
            self._close_sticky_popup()
        else:
            self._open_sticky_bubble(page_idx, sticky_info, root_x, root_y)

    def _save_active_sticky_content_if_open(self):
        if self._sticky_popup is not None and self._open_sticky_xref is not None:
            self._sticky_popup.save_content(rerender=False)

    def _close_sticky_popup(self):
        if self._sticky_popup is not None:
            self._save_active_sticky_content_if_open()
            try:
                self._sticky_popup.destroy()
            except Exception:
                pass
            self._sticky_popup = None
            self._open_sticky_xref = None

    def _open_sticky_bubble(self, page_idx: int, sticky_info: dict, root_x: int, root_y: int):
        self._close_sticky_popup()

        annot_xref = sticky_info["xref"]
        cached = self._sticky_cache.get(annot_xref)
        if cached is not None:
            live_content = cached["content"]
            theme_key = cached["theme_key"]
        else:
            live_content = sticky_info.get("content", "")
            live_color = sticky_info.get("color")
            if self.doc is not None:
                try:
                    a = self.doc[page_idx].load_annot(annot_xref)
                    live_content = a.info.get("content", "") or live_content
                    live_color = a.colors.get("stroke") or live_color
                except Exception:
                    pass
            theme_key = find_closest_sticky_theme(live_color)
            self._sticky_cache[annot_xref] = {
                "page_idx": page_idx,
                "content": live_content,
                "theme_key": theme_key,
            }

        def on_sync(xref: int, p_idx: int, text: str, t_key: str):
            prev = self._sticky_cache.get(xref, {}).get("content", "")
            self._sticky_cache[xref] = {"page_idx": p_idx, "content": text, "theme_key": t_key}
            if text != prev:
                self._mark_unsaved(True)

        def on_save(xref: int, p_idx: int, new_text: str, t_key: str, rerender: bool, force_unsaved: bool):
            if self.doc is None:
                return
            target_rgb = STICKY_THEMES[t_key]["rgb"]
            prev_cached = self._sticky_cache.get(xref, {}).get("content", "")
            self._sticky_cache[xref] = {"page_idx": p_idx, "content": new_text, "theme_key": t_key}
            if force_unsaved or new_text != prev_cached:
                self._mark_unsaved(True)

            page = self.doc[p_idx]
            try:
                annot = page.load_annot(xref)
                annot.set_info(content=new_text)
                annot.set_colors(stroke=target_rgb)
                annot.update()
                apply_modern_sticky_appearance(self.doc, annot, target_rgb)
                del annot
                self.doc.reload_page(page)
                self._invalidate_page_cache(p_idx)
            except Exception:
                pass
            finally:
                del page

            for p_entry in self._rendered_pages:
                if p_entry["page_idx"] == p_idx:
                    for st in p_entry.get("sticky_annots", ()):
                        if st["xref"] == xref:
                            st["content"] = new_text
                            st["color"] = target_rgb
                            break

            if rerender:
                self.render_view()

        def on_delete(xref: int, p_idx: int):
            self._sticky_cache.pop(xref, None)
            try:
                delete_annot_by_xref(self.doc, p_idx, xref)
                self._invalidate_page_cache(p_idx)
            except Exception:
                pass
            self._mark_unsaved(True)
            if self._sticky_popup is not None:
                try:
                    self._sticky_popup.destroy()
                except Exception:
                    pass
            self._sticky_popup = None
            self._open_sticky_xref = None
            self.render_view()
            self.status_label.configure(text="✓ Yapışkan not silindi.")

        self._open_sticky_xref = annot_xref
        self._sticky_popup = StickyBubblePopup(
            self,
            annot_xref=annot_xref,
            page_idx=page_idx,
            live_content=live_content,
            theme_key=theme_key,
            root_x=root_x,
            root_y=root_y,
            on_sync=on_sync,
            on_save=on_save,
            on_delete=on_delete,
            on_close=self._close_sticky_popup,
        )

    # ======================== 11. GERÇEK SATIR AKIŞLI & SAYFALAR ARASI METİN SEÇİMİ ========================
    @staticmethod
    def _build_sel_lut(sel_rgba: tuple[int, int, int, int]) -> list[int]:
        sr, sg, sb, sa = sel_rgba
        alpha = sa / 255.0
        inv_a = 1.0 - alpha
        return (
            [min(255, max(0, int(round(v * inv_a + sr * alpha)))) for v in range(256)]
            + [min(255, max(0, int(round(v * inv_a + sg * alpha)))) for v in range(256)]
            + [min(255, max(0, int(round(v * inv_a + sb * alpha)))) for v in range(256)]
        )

    def _cancel_sel_drag_job(self):
        if self._sel_drag_job is not None:
            try:
                self.after_cancel(self._sel_drag_job)
            except Exception:
                pass
            self._sel_drag_job = None
        self._pending_drag_xy = None

    def _highlight_char_range(self, page_idx_in_list: int, lo: int, hi: int):
        if page_idx_in_list < 0 or page_idx_in_list >= len(self._rendered_pages):
            return
        page_idx = self._rendered_pages[page_idx_in_list]["page_idx"]
        self._last_sel_range = (page_idx_in_list, lo, hi)
        self._highlight_selection_spans([(page_idx, lo, hi)])

    def _highlight_selection_spans(self, spans: list[tuple[int, int, int]]):
        if not spans:
            return
        sel_sig = (
            tuple(spans),
            self.reading_theme,
            tuple((pe["page_idx"], pe["x"], pe["y"], pe["dpi"]) for pe in self._rendered_pages),
        )
        if sel_sig == self._drawn_sel_sig:
            return
        self._drawn_sel_sig = sel_sig

        self.canvas.delete("sel_overlay")
        self._sel_overlay_photos.clear()
        self._sel_overlay_photo = None
        sel_rgba = READING_THEMES.get(self.reading_theme, READING_THEMES["normal"])["sel_rgba"]
        lut_cache = getattr(self, "_sel_lut_cache", None)
        if lut_cache is None:
            lut_cache = {}
            self._sel_lut_cache = lut_cache
        sel_lut = lut_cache.get(sel_rgba)
        if sel_lut is None:
            sel_lut = self._build_sel_lut(sel_rgba)
            lut_cache[sel_rgba] = sel_lut

        for page_idx, lo, hi in spans:
            p = self._get_rendered_page_by_id(page_idx)
            if p is None or not p["chars"]:
                continue
            lo_c = max(0, min(lo, len(p["chars"]) - 1))
            hi_c = max(lo_c, min(hi, len(p["chars"]) - 1))
            px, py, pw, ph = p["x"], p["y"], p["w"], p["h"]
            line_rects = build_line_selection_rects(p["chars"], lo_c, hi_c)
            if not line_rects:
                continue

            base_img = p["img"]
            prev_bottom = -1
            prev_x0 = prev_x1 = -1
            for lx0, ly0, lx1, ly1 in line_rects:
                sx0 = max(0, int(lx0 - px) - 1)
                sy0 = max(0, int(ly0 - py) - 1)
                sx1 = min(pw, int(lx1 - px) + 2)
                sy1 = min(ph, int(ly1 - py) + 1)
                # Aynı dikey hizada 1px çakışan ardışık satırların çift koyulaşmasını önle
                if prev_bottom > sy0 and sx0 < prev_x1 and sx1 > prev_x0:
                    sy0 = prev_bottom
                if sx1 <= sx0 or sy1 <= sy0:
                    continue
                prev_bottom = sy1
                prev_x0, prev_x1 = sx0, sx1

                tinted = base_img.crop((sx0, sy0, sx1, sy1)).point(sel_lut)
                photo = ImageTk.PhotoImage(tinted)
                self._sel_overlay_photos.append(photo)
                if self._sel_overlay_photo is None:
                    self._sel_overlay_photo = photo

                self.canvas.create_image(
                    px + sx0,
                    py + sy0,
                    anchor="nw",
                    image=photo,
                    tags="sel_overlay",
                )

    def _page_raw_char_count(self, page_idx: int) -> int:
        p = self._get_rendered_page_by_id(page_idx)
        if p is not None:
            return len(p["chars"])
        if self.doc is None or not (0 <= page_idx < self.total_pages):
            return 0
        page = self.doc[page_idx]
        raw = self._get_cached_raw_text(page_idx, page)
        del page
        return len(raw[0])

    def _extract_text_for_spans(self, spans: list[tuple[int, int, int]]) -> str:
        if self.doc is None or not spans:
            return ""
        parts: list[str] = []
        for page_idx, lo, hi in spans:
            p = self._get_rendered_page_by_id(page_idx)
            if p is not None:
                chars = p["chars"]
            else:
                page = self.doc[page_idx]
                chars = self._get_cached_raw_text(page_idx, page)[0]
                del page
            if not chars:
                continue
            lo_c = max(0, min(lo, len(chars) - 1))
            hi_c = max(lo_c, min(hi, len(chars) - 1))
            seg = extract_selected_string(chars, lo_c, hi_c)
            if seg:
                parts.append(seg)
        return "\n".join(parts).strip()

    def _find_drag_target_char(self, cx: float, cy: float) -> tuple[int, int] | None:
        p_idx = self._find_page_at(cx, cy)
        if p_idx is not None:
            pe = self._rendered_pages[p_idx]
        elif self._rendered_pages:
            def _vert_dist(entry: dict) -> float:
                if entry["y"] <= cy <= entry["y"] + entry["h"]:
                    return 0.0
                return entry["y"] - cy if cy < entry["y"] else cy - (entry["y"] + entry["h"])

            pe = min(self._rendered_pages, key=_vert_dist)
        else:
            return None
        c_idx = find_nearest_char(pe, cx, cy)
        if c_idx is None:
            return None
        return pe["page_idx"], c_idx

    def _stop_sel_autoscroll(self):
        if self._sel_autoscroll_job is not None:
            try:
                self.after_cancel(self._sel_autoscroll_job)
            except Exception:
                pass
            self._sel_autoscroll_job = None

    def _schedule_sel_autoscroll(self, ev_x: float, ev_y: float):
        self._last_drag_xy = (ev_x, ev_y)
        if self.view_mode != "continuous" or self._sel_start_info is None:
            self._stop_sel_autoscroll()
            return
        canv_h = max(120, self.canvas.winfo_height())
        if 28 <= ev_y <= canv_h - 28:
            self._stop_sel_autoscroll()
            return
        if self._sel_autoscroll_job is None:
            self._sel_autoscroll_job = self.after(35, self._step_sel_autoscroll)

    def _step_sel_autoscroll(self):
        self._sel_autoscroll_job = None
        if self._sel_start_info is None or self.view_mode != "continuous" or self._last_drag_xy is None:
            return
        ev_x, ev_y = self._last_drag_xy
        canv_h = max(120, self.canvas.winfo_height())
        units = -2 if ev_y < 28 else (2 if ev_y > canv_h - 28 else 0)
        if units == 0:
            return
        self.canvas.yview_scroll(units, "units")
        self._sync_continuous_visible_pages(force=False)
        cx = self.canvas.canvasx(ev_x)
        cy = self.canvas.canvasy(ev_y)
        hit = self._find_drag_target_char(cx, cy)
        if hit is not None:
            p0, c0 = self._sel_start_info
            spans = compute_selection_spans(p0, c0, hit[0], hit[1], self._page_raw_char_count)
            if spans and spans != self._last_sel_spans:
                self._last_sel_spans = spans
                self._highlight_selection_spans(spans)
        self._sel_autoscroll_job = self.after(40, self._step_sel_autoscroll)

    def _on_selection_start(self, p_idx: int, cx: float, cy: float):
        self._clear_selection()
        p_entry = self._rendered_pages[p_idx]
        c_idx = find_nearest_char(p_entry, cx, cy)
        self._sel_start_info = (p_entry["page_idx"], c_idx) if c_idx is not None else None
        self._sel_anchor = self._sel_start_info

    def _on_selection_drag(self, event):
        if self._is_panning:
            self._on_pan_move(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)

        if self._drag_annot is not None:
            drag = self._drag_annot
            if not drag["moved"] and math.hypot(cx - drag["start_cx"], cy - drag["start_cy"]) <= 5.0:
                return
            drag["moved"] = True
            self._close_sticky_popup()
            self._close_freetext_editor()
            self.canvas.delete("annot_drag_preview")
            nx0 = cx - drag["offset_x"]
            ny0 = cy - drag["offset_y"]
            self.canvas.create_rectangle(
                nx0,
                ny0,
                nx0 + drag["w"],
                ny0 + drag["h"],
                outline="#D97706" if drag["kind"] == "sticky" else "#0284C7",
                width=2,
                dash=(4, 3),
                tags="annot_drag_preview",
            )
            self.canvas.configure(cursor="fleur")
            return

        if self.interaction_mode == "pen":
            if self.pen_eraser_mode and self._erasing_drag:
                p_idx = self._find_page_at(cx, cy)
                if p_idx is not None:
                    self._erase_ink_at(self._rendered_pages[p_idx], cx, cy)
            elif self._active_stroke is not None:
                self._continue_pen_stroke(cx, cy)
            return

        if self.interaction_mode == "shape":
            if self.pen_eraser_mode and self._erasing_drag:
                p_idx = self._find_page_at(cx, cy)
                if p_idx is not None:
                    self._erase_ink_at(self._rendered_pages[p_idx], cx, cy)
            elif self._active_shape is not None:
                shift_down = bool(getattr(event, "state", 0) & 0x0001)
                self._continue_shape_draw(cx, cy, shift_down=shift_down)
            return

        if self._sel_start_info is None or self.interaction_mode != "select":
            return
        self._schedule_sel_autoscroll(event.x, event.y)
        self._pending_drag_xy = (cx, cy)
        if self._sel_drag_job is None:
            self._sel_drag_job = self.after(16, self._flush_pending_selection_drag)

    def _flush_pending_selection_drag(self):
        self._sel_drag_job = None
        if self._pending_drag_xy is None or self._sel_start_info is None or self.interaction_mode != "select":
            self._pending_drag_xy = None
            return
        cx, cy = self._pending_drag_xy
        self._pending_drag_xy = None
        hit = self._find_drag_target_char(cx, cy)
        if hit is None:
            return
        p0, c0 = self._sel_start_info
        spans = compute_selection_spans(p0, c0, hit[0], hit[1], self._page_raw_char_count)
        if not spans or spans == self._last_sel_spans:
            return
        self._last_sel_spans = spans
        if len(spans) == 1:
            p_list_idx = next((i for i, pe in enumerate(self._rendered_pages) if pe["page_idx"] == spans[0][0]), -1)
            if p_list_idx >= 0:
                self._last_sel_range = (p_list_idx, spans[0][1], spans[0][2])
        self._highlight_selection_spans(spans)

    def _on_selection_end(self, event):
        self._stop_sel_autoscroll()
        self._cancel_sel_drag_job()
        if self._is_panning:
            self._on_pan_end(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)

        if self._drag_annot is not None:
            drag = self._drag_annot
            self._drag_annot = None
            self.canvas.delete("annot_drag_preview")
            p_entry = self._get_rendered_page_by_id(drag["page_idx"])
            if p_entry is None:
                return
            if drag["moved"]:
                try:
                    move_annot_to_canvas_pos(
                        self.doc,
                        p_entry,
                        drag["annot"]["xref"],
                        cx - drag["offset_x"],
                        cy - drag["offset_y"],
                        drag["w"],
                        drag["h"],
                    )
                    self._commit_page_edit(p_entry["page_idx"])
                    self.status_label.configure(text="✓ Anotasyon yeni konumuna taşındı.")
                except Exception as e:
                    messagebox.showerror("Hata", f"Anotasyon taşınamadı:\n{e}")
            else:
                if drag["kind"] == "sticky":
                    self._toggle_sticky_bubble(p_entry["page_idx"], drag["annot"], drag["root_x"], drag["root_y"])
                else:
                    self._open_freetext_editor(p_entry, cx, cy, drag["root_x"], drag["root_y"], existing_ft=drag["annot"])
            return

        if self.interaction_mode == "pen":
            if self._erasing_drag:
                self._erasing_drag = False
            else:
                self._finish_pen_stroke()
            return

        if self.interaction_mode == "shape":
            if self._erasing_drag:
                self._erasing_drag = False
            else:
                self._finish_shape_draw()
            return

        if self.interaction_mode != "select":
            return

        if self._press_pos is not None:
            px0, py0, _, _ = self._press_pos
            self._press_pos = None
            if math.hypot(cx - px0, cy - py0) <= 4.0:
                p_idx_hit = self._find_page_at(cx, cy)
                if p_idx_hit is not None:
                    p_entry = self._rendered_pages[p_idx_hit]
                    hit_ft = self._find_freetext_at(p_entry, cx, cy)
                    if hit_ft is not None:
                        self._sel_start_info = None
                        self._clear_selection()
                        self._open_freetext_editor(p_entry, cx, cy, event.x_root, event.y_root, existing_ft=hit_ft)
                        return
                    hit_lnk = self._find_link_at(p_entry, cx, cy)
                    if hit_lnk is not None:
                        self._sel_start_info = None
                        self._clear_selection()
                        self._follow_pdf_link(hit_lnk)
                        return

        if self._sel_start_info is None:
            return
        p0, c0 = self._sel_start_info
        self._sel_start_info = None
        hit = self._find_drag_target_char(cx, cy)
        if hit is None:
            if self._last_sel_spans:
                spans = self._last_sel_spans
            else:
                return
        else:
            p1, c1 = hit
            if p0 == p1 and c0 == c1 and self._last_sel_range is None and not self._last_sel_spans:
                return
            spans = compute_selection_spans(p0, c0, p1, c1, self._page_raw_char_count)
            if len(spans) == 1 and spans[0][1] == spans[0][2]:
                self._clear_selection()
                return

        if not spans:
            self._clear_selection()
            return
        self._last_sel_spans = spans
        self._highlight_selection_spans(spans)
        self.selected_text = self._extract_text_for_spans(spans)
        if self.selected_text:
            word_count = len(self.selected_text.split())
            page_note = f" ({len(spans)} sayfa)" if len(spans) > 1 else ""
            self.status_label.configure(
                text=f"✓ {word_count} kelime{page_note} seçildi (Kopyala: Ctrl+C • Çevir: Ctrl+T)."
            )
            self._show_selection_toolbar_for_spans(spans)
            if self.translation_config.should_auto_translate():
                self.translate_current_selection()

    def _on_double_click(self, event):
        if self.interaction_mode != "select":
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)
        if p_idx is None:
            return
        p_entry = self._rendered_pages[p_idx]

        hit_ft = self._find_freetext_at(p_entry, cx, cy)
        if hit_ft is not None:
            self._clear_selection()
            self._open_freetext_editor(p_entry, cx, cy, event.x_root, event.y_root, existing_ft=hit_ft)
            return

        c_idx = find_nearest_char(p_entry, cx, cy)
        if c_idx is None:
            return

        lo, hi = find_word_bounds(p_entry["chars"], c_idx)
        self._last_sel_spans = [(p_entry["page_idx"], lo, hi)]
        self._highlight_char_range(p_idx, lo, hi)
        self.selected_text = extract_selected_string(p_entry["chars"], lo, hi)
        if self.selected_text:
            self.status_label.configure(text=f"✓ Seçildi: {self.selected_text} (Kopyala: Ctrl+C • Çevir: Ctrl+T)")
            self._show_selection_toolbar(p_idx, lo, hi)
            if self.translation_config.should_auto_translate():
                self.translate_current_selection()

    def _close_selection_toolbar(self):
        if self._selection_toolbar is not None:
            try:
                self._selection_toolbar.destroy()
            except Exception:
                pass
            self._selection_toolbar = None

    def _show_selection_toolbar(self, p_idx: int, lo: int, hi: int):
        if p_idx >= len(self._rendered_pages):
            return
        p_entry = self._rendered_pages[p_idx]
        self._last_sel_spans = [(p_entry["page_idx"], lo, hi)]
        self._show_selection_toolbar_for_spans(self._last_sel_spans)

    def _show_selection_toolbar_for_spans(self, spans: list[tuple[int, int, int]]):
        self._close_selection_toolbar()
        if not spans:
            return
        p0, lo0, hi0 = spans[0]
        self._last_sel_spans = list(spans)
        self._last_sel_page_and_range = (p0, lo0, hi0)

        p_entry = self._get_rendered_page_by_id(p0)
        if p_entry is None:
            p_entry = self._get_rendered_page_by_id(spans[-1][0])
            if p_entry is None:
                return
            _, lo0, hi0 = spans[-1]
        sx0, sy0, sx1, sy1 = self._get_selection_screen_box(p_entry, lo0, hi0)

        self._selection_toolbar = SelectionToolbarPopup(
            self,
            sel_x0=sx0,
            sel_y0=sy0,
            sel_x1=sx1,
            sel_y1=sy1,
            on_copy=self._copy_and_dismiss_sel_bar,
            on_markup=self._apply_selection_markup,
            on_sticky=self._create_sticky_at_selection,
            on_translate=self.translate_current_selection,
            translate_icon=self.icons["translate"],
            on_toggle_auto=self._toggle_auto_translate,
            auto_enabled=bool(self.translation_config.data.get("auto_translate", False)),
            on_edit_text=self.open_inline_text_editor_for_selection,
        )

    def _toggle_auto_translate(self) -> bool:
        cur = bool(self.translation_config.data.get("auto_translate", True))
        new_val = not cur
        self.translation_config.data["auto_translate"] = new_val
        self.translation_config.save()
        msg = "✓ Otomatik çeviri açıldı." if new_val else "Otomatik çeviri kapatıldı (Çevir butonu veya Ctrl+T ile kullanabilirsiniz)."
        self.status_label.configure(text=msg)
        return new_val

    def _copy_and_dismiss_sel_bar(self):
        self._copy_selected_text()
        self._close_selection_toolbar()

    # ======================== 11b. HİBRİT YAPAY ZEKÂ BAĞLAMLI ÇEVİRİ ========================
    def open_translation_settings(self):
        if self._trans_dialog is not None and self._trans_dialog.winfo_exists():
            self._trans_dialog.lift()
            self._trans_dialog.focus()
            return
        self._trans_dialog = TranslationSettingsDialog(
            self,
            self.translation_config,
            on_saved=self._on_translation_settings_saved,
        )

    def _on_translation_settings_saved(self):
        ready = self.translation_config.is_ready()
        for btn in getattr(self, "_translate_cfg_btns", [self.btn_translate_cfg]):
            btn.configure(
                fg_color="#EEF2FF" if ready else COLORS["sand_bg"],
                hover_color="#E0E7FF" if ready else COLORS["sand_hover"],
                border_color="#C7D2FE" if ready else COLORS["sand_border"],
            )
        pid = self.translation_config.active_provider
        model = self.translation_config.get_provider_config(pid).get("model", "")
        self.status_label.configure(text=f"✓ Çeviri ayarları güncellendi ({TRANSLATOR_PROVIDERS[pid]['label']} • {model}).")
        if self._translation_popup is not None and self._translation_popup.winfo_exists() and self._trans_last_ctx is not None:
            self.translate_current_selection(bypass_cache=True)

    def _cancel_active_translation(self):
        self._trans_req_gen += 1
        if self._trans_cancel_event is not None:
            trigger_cancel_event(self._trans_cancel_event)
            self._trans_cancel_event = None

    def _close_translation_popup(self):
        self._cancel_active_translation()
        if self._translation_popup is not None:
            try:
                self._translation_popup.destroy()
            except Exception:
                pass
            self._translation_popup = None

    def _get_selection_screen_box(self, p_entry: dict, lo: int, hi: int) -> tuple[int, int, int, int]:
        line_rects = build_line_selection_rects(p_entry["chars"], lo, hi)
        if not line_rects:
            c0 = p_entry["chars"][lo]
            line_rects = [(c0[0], c0[1], c0[2], c0[3])]
        vx0 = self.canvas.canvasx(0)
        vy0 = self.canvas.canvasy(0)
        canv_off_x = self.canvas.winfo_rootx() - self.winfo_rootx()
        canv_off_y = self.canvas.winfo_rooty() - self.winfo_rooty()
        return (
            int(min(r[0] for r in line_rects) - vx0 + canv_off_x),
            int(min(r[1] for r in line_rects) - vy0 + canv_off_y),
            int(max(r[2] for r in line_rects) - vx0 + canv_off_x),
            int(max(r[3] for r in line_rects) - vy0 + canv_off_y),
        )

    def _get_current_toc_section_title(self, page_idx: int) -> str:
        best = ""
        for _, title, p_i in self._toc_all_entries:
            if p_i <= page_idx:
                best = title
            else:
                break
        return best

    def translate_current_selection(
        self,
        bypass_cache: bool = False,
        simplify: bool = False,
        task_mode: str | None = None,
    ):
        if self.doc is None:
            return
        eff_mode = task_mode or ("simplify" if simplify else "translate")
        is_fresh_sel = (not bypass_cache) and (eff_mode == "translate") and (
            self._last_sel_page_and_range is not None or bool(self._last_sel_spans)
        )

        if is_fresh_sel:
            spans = list(self._last_sel_spans) if self._last_sel_spans else [self._last_sel_page_and_range]
            if len(spans) == 1:
                sel_page_or_idx, lo, hi = spans[0]
                p_entry = self._get_rendered_page_by_id(sel_page_or_idx)
                if p_entry is None and 0 <= sel_page_or_idx < len(self._rendered_pages):
                    p_entry = self._rendered_pages[sel_page_or_idx]
                if p_entry is None:
                    return
                page_idx = p_entry["page_idx"]
                page = self.doc[page_idx]
                raw_text_data = self._get_cached_raw_text(page_idx, page)
                del page
                selected_text, context_snippet, is_word = extract_selection_context(raw_text_data[0], lo, hi)
                anchor_pe, anchor_lo, anchor_hi = p_entry, lo, hi
            else:
                raw_sel = self._extract_text_for_spans(spans)
                selected_text = clean_pdf_selection_text(raw_sel)
                p0, lo0, _ = spans[0]
                p1, _, hi1 = spans[-1]
                page0 = self.doc[p0]
                rc0 = self._get_cached_raw_text(p0, page0)[0]
                del page0
                page1 = self.doc[p1]
                rc1 = self._get_cached_raw_text(p1, page1)[0]
                del page1
                pre_ctx = extract_selected_string(rc0, max(0, lo0 - 260), len(rc0) - 1) if rc0 else ""
                post_ctx = extract_selected_string(rc1, 0, min(len(rc1) - 1, hi1 + 260)) if rc1 else ""
                context_snippet = clean_pdf_selection_text(f"{pre_ctx}\n{post_ctx}")
                is_word = False
                page_idx = p0
                anchor_pe = self._get_rendered_page_by_id(p0) or self._get_rendered_page_by_id(p1)
                anchor_lo, anchor_hi = (lo0, len(anchor_pe["chars"]) - 1) if anchor_pe and anchor_pe["page_idx"] == p0 else (0, hi1)
                if anchor_pe is None:
                    return
                lo, hi = anchor_lo, anchor_hi

            if not selected_text:
                return
            sel_box = self._get_selection_screen_box(anchor_pe, anchor_lo, min(anchor_hi, len(anchor_pe["chars"]) - 1))
            end_c = anchor_pe["chars"][min(anchor_hi, len(anchor_pe["chars"]) - 1)]
            anchor_cx = end_c[2] + 6
            anchor_cy = (end_c[1] + end_c[3]) * 0.5
            disp_pt = pymupdf.Point(anchor_cx - anchor_pe["x"], anchor_cy - anchor_pe["y"]) * anchor_pe["inv_pix_mat"]
            ctx = {
                "page_idx": page_idx,
                "lo": lo,
                "hi": hi,
                "selected_text": selected_text,
                "context_snippet": context_snippet,
                "is_word": is_word,
                "sel_box": sel_box,
                "anchor_disp_pt": (float(disp_pt.x) - 8.0, float(disp_pt.y) - 10.0),
            }
            self._trans_last_ctx = ctx
        elif self._trans_last_ctx is not None:
            ctx = self._trans_last_ctx
            page_idx = ctx["page_idx"]
            selected_text = ctx["selected_text"]
            context_snippet = ctx["context_snippet"]
            is_word = is_short_word_query(selected_text)
            live_pe = self._get_rendered_page_by_id(page_idx)
            if live_pe is not None and ctx["hi"] < len(live_pe["chars"]):
                sel_box = self._get_selection_screen_box(live_pe, ctx["lo"], ctx["hi"])
                ctx["sel_box"] = sel_box
            else:
                sel_box = ctx["sel_box"]
        else:
            return

        pid = self.translation_config.active_provider
        pcfg = self.translation_config.get_provider_config(pid)
        model = pcfg.get("model") or TRANSLATOR_PROVIDERS[pid]["models"][0]
        domain = self.translation_config.data.get("domain", "Genel & Akademik")
        direction = self.translation_config.data.get("direction", TRANSLATION_DIRECTIONS[0])
        provider_short = f"{pid} • {model[:24]}"
        mode_labels = {
            "simplify": "Sade Anlatım",
            "summarize": "Maddeli Özet",
            "explain": "Kavram Açıklama",
        }
        mode_label = mode_labels.get(eff_mode, "Kelime + Bağlam" if is_word else "Bağlamlı Çeviri")

        if self._translation_popup is not None:
            try:
                self._translation_popup.destroy()
            except Exception:
                pass
        tb_rect = (
            self._selection_toolbar.bar_rect
            if self._selection_toolbar is not None and self._selection_toolbar.winfo_exists()
            else None
        )
        self._translation_popup = TranslationBubblePopup(
            self,
            sel_x0=sel_box[0],
            sel_y0=sel_box[1],
            sel_x1=sel_box[2],
            sel_y1=sel_box[3],
            source_preview=selected_text,
            mode_label=mode_label,
            provider_label=provider_short,
            on_pin_sticky=self._pin_translation_as_sticky,
            on_copy=self._copy_translation_text,
            on_retry=lambda: self.translate_current_selection(bypass_cache=True, task_mode=eff_mode),
            on_simplify=lambda: self.translate_current_selection(bypass_cache=False, task_mode="simplify"),
            on_summarize=lambda: self.translate_current_selection(bypass_cache=False, task_mode="summarize"),
            on_explain=lambda: self.translate_current_selection(bypass_cache=False, task_mode="explain"),
            on_add_glossary=self._add_term_from_translation_bubble,
            on_open_settings=self.open_translation_settings,
            on_close=self._close_translation_popup,
            toolbar_rect=tb_rect,
        )

        if self._selection_toolbar is not None and self._selection_toolbar.winfo_exists():
            self._selection_toolbar.lift()

        if not self.translation_config.is_ready():
            self._translation_popup.set_error(
                "Henüz bir Yapay Zekâ API anahtarı girilmedi veya yerel Ollama seçilmedi.\n\n"
                "Sağ üstteki ⚙ Ayarlar butonuna basıp Gemini, OpenAI, Claude, Groq/DeepSeek API anahtarınızı "
                "girin veya ücretsiz Ollama (Yerel) sağlayıcısını seçin.",
                status_badge="⚙ Kurulum Gerekli",
                highlight_settings=True,
            )
            self.status_label.configure(text="Çeviri için AI ayarlarından API anahtarı girin veya Ollama seçin.")
            return

        doc_key = self._doc_cache_key()
        glossary_terms = self.translation_cache.get_glossary_terms(doc_key)
        glossary_sig = self.translation_cache.get_glossary_signature(doc_key, terms=glossary_terms)

        cache_key = self.translation_cache.make_key(
            pid, model, domain, eff_mode == "simplify", selected_text, context_snippet, direction,
            task_mode=eff_mode, glossary_sig=glossary_sig,
        )
        if not bypass_cache:
            cached_res = self.translation_cache.get(cache_key)
            if cached_res:
                self._translation_popup.set_final_text(cached_res, status_text="⚡ Önbellekten")
                return

        self._cancel_active_translation()
        req_gen = self._trans_req_gen
        cancel_ev = threading.Event()
        self._trans_cancel_event = cancel_ev

        doc_title = (self.doc.metadata or {}).get("title") or (os.path.basename(self.doc_path) if self.doc_path else "")
        sec_title = self._get_current_toc_section_title(ctx["page_idx"])
        system_prompt, user_prompt = build_translation_prompts(
            selected_text,
            context_snippet,
            domain=domain,
            simplify=(eff_mode == "simplify"),
            direction=direction,
            doc_title=doc_title[:80],
            section_title=sec_title[:80],
            task_mode=eff_mode,
            glossary_terms=glossary_terms,
        )
        temperature = float(self.translation_config.data.get("temperature", 0.2))

        self._ui_dispatcher.begin_work()

        def worker():
            try:
                full_text = self.translator_service.stream_translate(
                    provider=pid,
                    provider_cfg=pcfg,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    on_chunk=lambda ch: self._ui_dispatcher.post(self._on_translation_chunk, req_gen, ch),
                    cancel_event=cancel_ev,
                    on_model_resolved=lambda mid: self._ui_dispatcher.post(
                        self.translation_config.persist_resolved_model, pid, mid
                    ),
                )
                if not cancel_ev.is_set():
                    if full_text:
                        self.translation_cache.put_and_add_history(
                            cache_key, doc_key, page_idx, eff_mode, selected_text, full_text, pid, model
                        )
                    self._ui_dispatcher.post(self._on_translation_done, req_gen, full_text)
            except Exception as exc:
                if not cancel_ev.is_set():
                    err_kind = getattr(exc, "kind", "general")
                    self._ui_dispatcher.post(self._on_translation_error, req_gen, str(exc), err_kind)
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _add_term_from_translation_bubble(self, result_text: str):
        if self.doc is None or self._trans_last_ctx is None:
            return
        src_default = " ".join(self._trans_last_ctx["selected_text"].split()).strip()[:80]
        tgt_guess = ""
        for ln in (result_text or "").splitlines():
            clean = ln.strip().lstrip("•-*").strip()
            if ":" in clean and clean.split(":", 1)[0].lower().startswith("bağlamdaki"):
                clean = clean.split(":", 1)[1].strip()
            if clean:
                tgt_guess = clean[:80]
                break
        if not src_default:
            return
        val = ctk.CTkInputDialog(
            text=f"'{src_default}' terimi için bu belgede kullanılacak Türkçe karşılığı yazın:",
            title="Belge Terim Sözlüğüne Sabitle",
        ).get_input()
        target_term = (val or "").strip() if val is not None else tgt_guess
        if val is None or not target_term:
            return
        self.translation_cache.set_glossary_term(self._doc_cache_key(), src_default, target_term)
        self._refresh_glossary_and_history_panel()
        self.status_label.configure(text=f"✓ Terim sözlüğe eklendi: {src_default} → {target_term}")

    def _on_translation_chunk(self, req_gen: int, chunk: str):
        if req_gen != self._trans_req_gen or self._translation_popup is None or not self._translation_popup.winfo_exists():
            return
        self._translation_popup.append_text(chunk)

    def _on_translation_done(self, req_gen: int, full_text: str):
        if req_gen != self._trans_req_gen or self._translation_popup is None or not self._translation_popup.winfo_exists():
            return
        if full_text.strip():
            self._translation_popup.set_final_text(full_text, status_text="✓ Hazır")
            if str(self.right_panel) in self.paned_window.panes():
                self._refresh_glossary_and_history_panel()
        else:
            self._translation_popup.set_error(
                "Model yanıt üretmeden sonlandı (boş çıktı). Model adını veya internet bağlantınızı kontrol edebilirsiniz.",
                status_badge="⚠ Boş Yanıt",
                highlight_settings=True,
            )

    def _on_translation_error(self, req_gen: int, err_msg: str, err_kind: str = "general"):
        if req_gen != self._trans_req_gen or self._translation_popup is None or not self._translation_popup.winfo_exists():
            return
        badge_map = {
            "auth": "⚠ API Anahtarı Hatası",
            "billing": "⚠ Bakiye / Kredi Yetersiz",
            "not_found": "⚠ Model / URL Bulunamadı",
            "quota": "⚠ Kota Sınırı (429)",
            "blocked": "⚠ Güvenlik Filtresi",
            "empty": "⚠ Boş Yanıt",
            "network": "⚠ Bağlantı Hatası",
        }
        need_cfg = err_kind in ("auth", "billing", "not_found")
        self._translation_popup.set_error(
            err_msg,
            status_badge=badge_map.get(err_kind, "⚠ Çeviri Hatası"),
            highlight_settings=need_cfg,
        )

    def _copy_translation_text(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_label.configure(text="✓ Çeviri panoya kopyalandı.")

    def _pin_translation_as_sticky(self, translated_text: str):
        if self.doc is None or not translated_text.strip() or self._trans_last_ctx is None:
            return
        ctx = self._trans_last_ctx
        page_idx = ctx["page_idx"]
        if not (0 <= page_idx < self.total_pages):
            return

        src_clean = ctx["selected_text"].strip()
        if len(src_clean) > 240:
            src_clean = src_clean[:237] + "..."
        # Tüm PDF okuyucularda kutucuk (tofu) çıkmaması için emoji yerine düz metin başlık
        note_content = f"[Yapay Zekâ Çevirisi]\n{translated_text.strip()}\n\n--- Kaynak ---\n{src_clean}"
        disp_x, disp_y = ctx.get("anchor_disp_pt", (72.0, 72.0))

        try:
            new_xref, _ = create_sticky_annot_at_pdf_point(
                self.doc,
                page_idx,
                disp_x,
                disp_y,
                self.sticky_color_key,
                content=note_content,
            )
            self._sticky_cache[new_xref] = {
                "page_idx": page_idx,
                "content": note_content,
                "theme_key": self.sticky_color_key,
            }
            self._close_translation_popup()
            self._clear_selection()
            self._commit_page_edit(page_idx)
            self.status_label.configure(text=f"✓ Çeviri Sayfa {page_idx + 1} üzerine Yapışkan Not olarak sabitlendi (Ctrl+S ile kaydedin).")
        except Exception as e:
            messagebox.showerror("Hata", f"Çeviri yapışkan not olarak eklenemedi:\n{e}")

    def _apply_selection_markup(self, kind: str, color_rgb: tuple[float, float, float] | None = None):
        if self.doc is None:
            return
        spans = list(self._last_sel_spans) if self._last_sel_spans else (
            [self._last_sel_page_and_range] if self._last_sel_page_and_range is not None else []
        )
        if not spans:
            return
        modified_pages: list[int] = []
        try:
            for sel_page_or_idx, lo, hi in spans:
                p_entry = self._get_rendered_page_by_id(sel_page_or_idx)
                page_idx = p_entry["page_idx"] if p_entry is not None else (
                    sel_page_or_idx if 0 <= sel_page_or_idx < self.total_pages else -1
                )
                if not (0 <= page_idx < self.total_pages):
                    continue
                page = self.doc[page_idx]
                raw_text_data = self._get_cached_raw_text(page_idx, page)
                del page
                if not raw_text_data[0]:
                    continue
                lo_c = max(0, min(lo, len(raw_text_data[0]) - 1))
                hi_c = max(lo_c, min(hi, len(raw_text_data[0]) - 1))
                raw_line_rects = build_line_selection_rects(raw_text_data[0], lo_c, hi_c)
                if not raw_line_rects:
                    continue
                new_xref = create_text_markup_annot(
                    self.doc, page_idx, raw_line_rects, kind, color_rgb=color_rgb
                )
                self._ink_undo_stack.append((page_idx, new_xref))
                self._invalidate_page_cache(page_idx)
                modified_pages.append(page_idx)
            if modified_pages:
                self._clear_selection()
                self._mark_unsaved(True)
                self.render_view()
                self._refresh_right_panel_tabs()
                labels = {"highlight": "Vurgulama", "underline": "Altını çizme", "strikeout": "Üstünü çizme"}
                self.status_label.configure(
                    text=f"✓ {labels.get(kind, 'İşaret')} eklendi (Silgi veya Ctrl+Z ile geri alınabilir)."
                )
        except Exception as e:
            messagebox.showerror("Hata", f"İşaretleme eklenemedi:\n{e}")

    def _create_sticky_at_selection(self):
        if self.doc is None or self._last_sel_page_and_range is None:
            return
        sel_page_or_idx, _, hi = self._last_sel_page_and_range
        p_entry = self._get_rendered_page_by_id(sel_page_or_idx)
        if p_entry is None and 0 <= sel_page_or_idx < len(self._rendered_pages):
            p_entry = self._rendered_pages[sel_page_or_idx]
        if p_entry is None:
            return
        end_c = p_entry["chars"][min(hi, len(p_entry["chars"]) - 1)]
        cx, cy = end_c[2] + 6, (end_c[1] + end_c[3]) * 0.5
        root_x = int(self.canvas.winfo_rootx() + (cx - self.canvas.canvasx(0)))
        root_y = int(self.canvas.winfo_rooty() + (cy - self.canvas.canvasy(0)))
        self._clear_selection()
        self._create_new_sticky_note(p_entry, cx, cy, root_x, root_y)

    def _close_inline_text_editor(self):
        if self._inline_edit_popup is not None:
            try:
                self._inline_edit_popup.destroy()
            except Exception:
                pass
            self._inline_edit_popup = None

    def _handle_edit_text_click(self, p_idx: int, p_entry: dict, cx: float, cy: float):
        c_idx = find_nearest_char(p_entry, cx, cy)
        if c_idx is None:
            self.status_label.configure(text="Tıklanan konumda düzenlenebilir metin bulunamadı.")
            return
        chars = p_entry["chars"]
        target_line = chars[c_idx][5]
        lo = c_idx
        while lo > 0 and chars[lo - 1][5] == target_line:
            lo -= 1
        hi = c_idx
        while hi < len(chars) - 1 and chars[hi + 1][5] == target_line:
            hi += 1
        while lo < hi and chars[lo][4].isspace():
            lo += 1
        while hi > lo and chars[hi][4].isspace():
            hi -= 1
        self._last_sel_spans = [(p_entry["page_idx"], lo, hi)]
        self._last_sel_page_and_range = (p_entry["page_idx"], lo, hi)
        self._highlight_char_range(p_idx, lo, hi)
        self.selected_text = extract_selected_string(chars, lo, hi)
        self.open_inline_text_editor_for_selection()

    def open_inline_text_editor_for_selection(self):
        if self.doc is None:
            return
        spans = list(self._last_sel_spans) if self._last_sel_spans else (
            [self._last_sel_page_and_range] if self._last_sel_page_and_range is not None else []
        )
        if not spans:
            return
        p_or_idx, lo, hi = spans[0]
        p_entry = self._get_rendered_page_by_id(p_or_idx)
        page_idx = p_entry["page_idx"] if p_entry is not None else (p_or_idx if 0 <= p_or_idx < self.total_pages else -1)
        if not (0 <= page_idx < self.total_pages):
            return

        page = self.doc[page_idx]
        raw_text_data = self._get_cached_raw_text(page_idx, page)
        if not raw_text_data[0]:
            del page
            return
        lo_c = max(0, min(lo, len(raw_text_data[0]) - 1))
        hi_c = max(lo_c, min(hi, len(raw_text_data[0]) - 1))
        raw_line_rects = build_line_selection_rects(raw_text_data[0], lo_c, hi_c)
        orig_text = extract_selected_string(raw_text_data[0], lo_c, hi_c)
        if not raw_line_rects or not orig_text:
            del page
            return

        style = inspect_inline_text_style(page, raw_line_rects)
        del page

        if p_entry is not None:
            sx0, sy0, sx1, sy1 = self._get_selection_screen_box(p_entry, lo_c, min(hi_c, len(p_entry["chars"]) - 1))
        else:
            sx0, sy0, sx1, sy1 = 200, 200, 360, 220

        self._close_selection_toolbar()
        self._close_inline_text_editor()

        def on_apply(new_val: str, eff_fs: float, color_hex: str, chosen_font: str = "Arial"):
            try:
                ok = replace_pdf_text_inline(
                    self.doc,
                    page_idx,
                    raw_line_rects,
                    new_val,
                    color_hex=color_hex,
                    fontsize=eff_fs,
                    font_family=chosen_font,
                )
                self._close_inline_text_editor()
                self._clear_selection()
                if ok:
                    self._commit_page_edit(page_idx, clear_text=True)
                    self.status_label.configure(
                        text=f"✓ PDF metni doğrudan güncellendi ({chosen_font} • Ctrl+S ile kaydedin)."
                    )
            except Exception as err:
                messagebox.showerror("Metin Düzenleme Hatası", f"PDF metni güncellenemedi:\n{err}")

        self._inline_edit_popup = InlineTextEditorPopup(
            self,
            sel_x0=sx0,
            sel_y0=sy0,
            sel_x1=sx1,
            sel_y1=sy1,
            original_text=orig_text,
            detected_fontsize=style["fontsize"],
            detected_color_hex=style["color_hex"],
            on_apply=on_apply,
            on_close=self._close_inline_text_editor,
            detected_font_family=style.get("font_family", "Arial"),
        )

    def _copy_selected_text(self, _event=None):
        if self.selected_text:
            self.clipboard_clear()
            self.clipboard_append(self.selected_text)
            self.status_label.configure(text="✓ Seçili metin panoya kopyalandı.")

    def _clear_selection(self):
        self._stop_sel_autoscroll()
        self._cancel_sel_drag_job()
        self._close_selection_toolbar()
        self.canvas.delete("sel_overlay")
        self._sel_overlay_photo = None
        self._sel_overlay_photos.clear()
        self._drawn_sel_sig = None
        self._last_sel_range = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self.selected_text = ""

    def _build_context_menu(self):
        self.ctx_menu = tk.Menu(self, tearoff=0, font=(FONT_FAMILY, 10))
        self.ctx_menu.add_command(label="Yapay Zekâ ile Çevir (Ctrl+T)", command=self.translate_current_selection)
        self.ctx_menu.add_command(label="Metni Doğrudan Düzenle", command=self.open_inline_text_editor_for_selection)
        self.ctx_menu.add_command(label="Kopyala (Ctrl+C)", command=self._copy_selected_text)
        self.ctx_menu.add_command(label="Seçimi Temizle", command=self._clear_selection)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Metin Kutusu Moduna Geç", command=lambda: self.set_interaction_mode("freetext"))
        self.ctx_menu.add_command(label="Yapışkan Not Moduna Geç", command=lambda: self.set_interaction_mode("sticky"))
        self.ctx_menu.add_command(label="Kalem Moduna Geç", command=lambda: self.set_interaction_mode("pen"))
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Sayfayı 90° Sağa Döndür", command=self.rotate_current_view)
        self.ctx_menu.add_command(label="Bu Sayfada Metin Tanı (Windows OCR)", command=lambda: self.run_reader_ocr(all_pages=False))
        self.ctx_menu.add_command(label="Tam Ekran (F11)", command=self.toggle_fullscreen)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="↩ Bağlantıdan Geri Dön (Alt+Sol)", command=self._navigate_back_link)
        self._ctx_back_idx = self.ctx_menu.index("end")

    def _cancel_active_ocr(self):
        self._ocr_gen += 1
        self._ocr_running = False
        if self._ocr_apply_job is not None:
            try:
                self.after_cancel(self._ocr_apply_job)
            except Exception:
                pass
            self._ocr_apply_job = None
        if self._ocr_cancel_event is not None:
            trigger_cancel_event(self._ocr_cancel_event)
            self._ocr_cancel_event = None

    def run_reader_ocr(
        self,
        all_pages: bool = False,
        export_txt: bool = False,
        out_txt_path: str | None = None,
        silent_dialog: bool = False,
    ):
        if self.doc is None or self.total_pages == 0:
            return
        if self._ocr_running:
            self.status_label.configure(text="Windows OCR taraması devam ediyor (İptal etmek için ESC tuşuna basabilirsiniz)...")
            return

        txt_target = out_txt_path
        target_pages: list[int] | None = None
        only_missing = False

        if export_txt:
            target_pages = None
            if not txt_target:
                base_stem = os.path.splitext(os.path.basename(self.doc_path or "belge"))[0]
                txt_target = filedialog.asksaveasfilename(
                    title="OCR Metin Çıktısını (.txt) Kaydet",
                    defaultextension=".txt",
                    initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
                    initialfile=f"{base_stem}_ocr.txt",
                    filetypes=[("Metin Dosyası", "*.txt")],
                )
                if not txt_target:
                    return
        elif not all_pages:
            target_pages = [self.current_page]
            pg = self.doc[self.current_page]
            has_txt = bool(pg.get_text("text").strip())
            del pg
            if has_txt and not silent_dialog:
                ok = messagebox.askyesno(
                    "Sayfada Metin Mevcut",
                    f"Sayfa {self.current_page + 1} zaten seçilebilir metin içeriyor.\n\n"
                    "Windows yerleşik OCR metin katmanı yine de eklensin mi?",
                )
                if not ok:
                    return
        else:
            # Büyük belgelerde UI iş parçacığını kilitlememek için hızlı örnekleme yap; tam taramayı worker'a bırak
            probe_limit = min(self.total_pages, 30)
            sample_missing = False
            for p_i in range(probe_limit):
                pg = self.doc[p_i]
                empty_p = not has_meaningful_page_text(pg)
                del pg
                if empty_p:
                    sample_missing = True
                    break

            if not sample_missing and self.total_pages <= probe_limit:
                if not silent_dialog and not messagebox.askyesno(
                    "Metin Mevcut",
                    "Belgenin tüm sayfalarında zaten seçilebilir metin bulundu.\n"
                    "Tüm sayfalara yeniden Windows OCR uygulanmasını istiyor musunuz?",
                ):
                    return
                target_pages = None
                only_missing = False
            else:
                target_pages = None
                only_missing = True

        self._cancel_active_ocr()
        gen = self._ocr_gen
        tab_id = self._active_tab_id
        cancel_ev = threading.Event()
        self._ocr_cancel_event = cancel_ev
        self._ocr_running = True

        # Sıfır kopya optimizasyonu: Belgede kaydedilmemiş anotasyon yoksa diski doğrudan arka planda aç (0 MB RAM, 0 ms UI)
        src_pdf_path: str | None = None
        src_pdf_bytes: bytes | None = None
        index_remap: list[int] | None = None

        if not self.has_unsaved_annots and self.doc_path and os.path.isfile(self.doc_path):
            src_pdf_path = self.doc_path
        elif target_pages is not None and len(target_pages) <= 4:
            # Sadece hedeflenen 1-4 sayfayı küçük bir alt belge olarak kopyala (tüm kitabı belleğe serileştirme!)
            with pymupdf.open() as sub_doc:
                for p_i in target_pages:
                    sub_doc.insert_pdf(self.doc, from_page=p_i, to_page=p_i)
                src_pdf_bytes = sub_doc.tobytes(garbage=0)
            index_remap = list(target_pages)
            target_pages = list(range(len(index_remap)))
        else:
            src_pdf_bytes = self.doc.tobytes(garbage=0)

        fast_langs = get_cached_ocr_languages_fast()
        lang_hint = fast_langs[0] if fast_langs else None
        if index_remap is not None and len(index_remap) == 1:
            page_desc = f"Sayfa {index_remap[0] + 1}"
        elif target_pages is not None and len(target_pages) == 1:
            page_desc = f"Sayfa {target_pages[0] + 1}"
        elif target_pages is not None:
            page_desc = f"{len(target_pages)} sayfa"
        else:
            page_desc = f"{self.total_pages} sayfa"

        self.status_label.configure(text=f"🔍 Windows OCR taranıyor ({page_desc} • ESC ile iptal)...")
        self._ui_dispatcher.begin_work()

        def worker():
            last_prog_ts = 0.0

            def _throttled_prog(_fr: float, msg: str):
                nonlocal last_prog_ts
                now = time.monotonic()
                if now - last_prog_ts >= 0.065:
                    last_prog_ts = now
                    self._ui_dispatcher.post(self._on_reader_ocr_progress, gen, msg)

            try:
                results = ocr_pdf_source_pages(
                    pdf_path=src_pdf_path,
                    pdf_bytes=src_pdf_bytes,
                    page_indices=target_pages,
                    only_missing_text=only_missing,
                    lang_tag=lang_hint,
                    dpi=220,
                    progress_cb=_throttled_prog,
                    cancel_event=cancel_ev,
                )
                if index_remap is not None:
                    results = [(index_remap[sub_i], data) for sub_i, data in results if 0 <= sub_i < len(index_remap)]
                self._ui_dispatcher.post(
                    self._on_reader_ocr_done, gen, tab_id, results, export_txt, txt_target, silent_dialog
                )
            except Exception as err:
                self._ui_dispatcher.post(self._on_reader_ocr_error, gen, str(err), silent_dialog)
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_reader_ocr_progress(self, gen: int, msg: str):
        if gen == self._ocr_gen:
            self.status_label.configure(text=f"🔍 {msg}")

    def _on_reader_ocr_done(
        self,
        gen: int,
        tab_id: str | None,
        page_results: list[tuple[int, dict]],
        export_txt: bool,
        txt_target: str | None,
        silent_dialog: bool = False,
    ):
        self._ocr_cancel_event = None
        if gen != self._ocr_gen or self.doc is None or tab_id != self._active_tab_id:
            self._ocr_running = False
            return

        if export_txt and txt_target:
            self._ocr_running = False
            chunks: list[str] = []
            w_cnt = 0
            for p_idx, r in page_results:
                txt = (r.get("text") or "").strip()
                w_cnt += sum(len(ln.get("words") or ()) for ln in r.get("lines") or ())
                chunks.append(f"--- Sayfa {p_idx + 1} ---\n{txt}" if len(page_results) > 1 else txt)
            with open(txt_target, "w", encoding="utf-8") as f:
                f.write("\n\n".join(chunks).strip() + "\n")
            msg = f"✓ OCR metni dışa aktarıldı (~{w_cnt} kelime): {os.path.basename(txt_target)}"
            self.status_label.configure(text=msg)
            if not silent_dialog:
                messagebox.showinfo("OCR Tamamlandı", f"{w_cnt} kelime metne dönüştürüldü ve kaydedildi:\n{txt_target}")
            return

        # Küçük sayfa gruplarını anında uygula; çok sayfalı kitaplarda arayüzü hiç dondurmadan dilimli uygula
        if len(page_results) <= 8:
            upd_pages, w_cnt = apply_ocr_results_to_pdf_doc(self.doc, page_results)
            self._finish_reader_ocr_injection(page_results, upd_pages, w_cnt)
            return

        state = {"pos": 0, "upd": 0, "words": 0}
        total_items = len(page_results)
        slice_size = 6

        def _apply_slice():
            self._ocr_apply_job = None
            if gen != self._ocr_gen or self.doc is None or tab_id != self._active_tab_id:
                self._ocr_running = False
                return
            s = state["pos"]
            chunk = page_results[s : s + slice_size]
            u_c, w_c = apply_ocr_results_to_pdf_doc(self.doc, chunk)
            state["upd"] += u_c
            state["words"] += w_c
            state["pos"] = s + len(chunk)
            if state["pos"] < total_items:
                self.status_label.configure(
                    text=f"🔍 Metin katmanı belgeye işleniyor: {state['pos']} / {total_items} sayfa..."
                )
                self._ocr_apply_job = self.after(6, _apply_slice)
            else:
                self._finish_reader_ocr_injection(page_results, state["upd"], state["words"])

        _apply_slice()

    def _finish_reader_ocr_injection(
        self,
        page_results: list[tuple[int, dict]],
        upd_pages: int,
        w_cnt: int,
    ):
        self._ocr_running = False
        if w_cnt > 0:
            for p_idx, ocr_d in page_results:
                if ocr_d.get("lines"):
                    self._invalidate_page_cache(p_idx, clear_text=True)
            self._mark_unsaved(True)
            self.render_view()
            self.status_label.configure(
                text=f"✓ Windows OCR tamamlandı: {upd_pages} sayfaya {w_cnt} kelime eklendi (Artık seçebilir, arayabilir ve Ctrl+S ile kaydedebilirsiniz)."
            )
        else:
            self.status_label.configure(text="Windows OCR taraması tamamlandı ancak sayfada tanınabilir metin bulunamadı.")

    def _on_reader_ocr_error(self, gen: int, err_msg: str, silent_dialog: bool = False):
        self._ocr_running = False
        self._ocr_cancel_event = None
        if gen != self._ocr_gen:
            return
        self.status_label.configure(text="Windows OCR işlemi tamamlanamadı.")
        if not silent_dialog:
            messagebox.showerror("OCR Hatası", f"Windows yerleşik OCR çalıştırılamadı:\n{err_msg}")

    def _show_context_menu(self, event):
        state = "normal" if self.selected_text else "disabled"
        self.ctx_menu.entryconfigure(0, state=state)
        self.ctx_menu.entryconfigure(1, state=state)
        self.ctx_menu.entryconfigure(2, state=state)
        if getattr(self, "_ctx_back_idx", None) is not None:
            self.ctx_menu.entryconfigure(self._ctx_back_idx, state="normal" if self._nav_history else "disabled")
        self.ctx_menu.tk_popup(event.x_root, event.y_root)

    # ======================== 12. ARAMA (CTRL+F), GEZİNTİ & KISAYOL KORUMASI ========================
    @staticmethod
    def _search_single_page(page: pymupdf.Page, q: str, match_case: bool) -> list[pymupdf.Rect]:
        hits = page.search_for(q)
        if not hits:
            return []
        if match_case:
            filtered = []
            for rect in hits:
                txt = " ".join(page.get_textbox(rect + (-1, -1, 1, 1)).split())
                if q in txt:
                    filtered.append(rect)
            return filtered
        return list(hits)

    def _run_document_search(self, query: str, match_case: bool = False, jump_first: bool = True):
        self._find_gen += 1
        gen = self._find_gen
        self._find_matches.clear()
        self._find_current_idx = -1
        self.canvas.delete("find_highlight")

        q = (query or "").strip()
        if not q or self.doc is None:
            self.find_bar.set_match_status(0, 0, not_found=False)
            return

        has_any_text = False
        sync_deadline = time.perf_counter() + 0.018
        next_async_page = self.total_pages

        for p_idx in range(self.total_pages):
            page = self.doc[p_idx]
            if not has_any_text and p_idx < 8 and page.get_text("text").strip():
                has_any_text = True
            hits = self._search_single_page(page, q, match_case)
            del page
            if hits:
                has_any_text = True
                for rect in hits:
                    self._find_matches.append((p_idx, rect))
            # Küçük belgeleri (<20 sayfa) veya 18 ms altındaki aramaları anında bitir;
            # büyük belgelerde ana iş parçacığını kilitlememek için kalan sayfaları arka plana devret
            if p_idx >= 19 and (p_idx + 1) < self.total_pages and self.doc_path and time.perf_counter() >= sync_deadline:
                next_async_page = p_idx + 1
                break

        jumped = False
        if self._find_matches:
            if jump_first:
                target_idx = 0
                for idx, (p_idx, _) in enumerate(self._find_matches):
                    if p_idx >= self.current_page:
                        target_idx = idx
                        break
                self._find_current_idx = target_idx
                self._jump_to_find_match(target_idx)
                jumped = True
            else:
                self._find_current_idx = 0
                self.find_bar.set_match_status(0, len(self._find_matches))
                self._render_find_highlights()

        if next_async_page >= self.total_pages:
            if not self._find_matches:
                if not has_any_text:
                    self.find_bar.set_match_status(0, 0, custom_text="Metin katmanı yok")
                    self.status_label.configure(text="Bu PDF taranmış görsel içeriyor olabilir (metin katmanı bulunamadı).")
                else:
                    self.find_bar.set_match_status(0, 0, not_found=True)
            return

        if not self._find_matches:
            self.find_bar.set_match_status(0, 0, custom_text="Aranıyor...")

        doc_path = self.doc_path
        total_pages = self.total_pages
        self._ui_dispatcher.begin_work()

        def search_worker():
            bg_doc = None
            bg_has_text = has_any_text
            batch: list[tuple[int, pymupdf.Rect]] = []
            try:
                bg_doc = pymupdf.open(doc_path)
                n_pg = min(total_pages, bg_doc.page_count)
                for p_i in range(next_async_page, n_pg):
                    if gen != self._find_gen:
                        return
                    pg = bg_doc[p_i]
                    hits = self._search_single_page(pg, q, match_case)
                    if hits:
                        bg_has_text = True
                        for r in hits:
                            batch.append((p_i, r))
                    del pg
                    if len(batch) >= 24:
                        chunk = list(batch)
                        batch.clear()
                        self._ui_dispatcher.post(self._on_async_find_batch, gen, chunk, jump_first, False, bg_has_text)
                if gen == self._find_gen:
                    self._ui_dispatcher.post(self._on_async_find_batch, gen, list(batch), jump_first, True, bg_has_text)
            except Exception:
                if gen == self._find_gen:
                    self._ui_dispatcher.post(self._on_async_find_batch, gen, list(batch), jump_first, True, bg_has_text)
            finally:
                if bg_doc is not None:
                    try:
                        bg_doc.close()
                    except Exception:
                        pass
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        self._find_jumped_initial = jumped
        threading.Thread(target=search_worker, daemon=True).start()

    def _on_async_find_batch(
        self,
        gen: int,
        new_hits: list[tuple[int, pymupdf.Rect]],
        jump_first: bool,
        is_done: bool,
        has_any_text: bool,
    ):
        if gen != self._find_gen or not self.winfo_exists():
            return
        if new_hits:
            self._find_matches.extend(new_hits)
            if self._find_current_idx < 0:
                target_idx = 0
                for idx, (p_idx, _) in enumerate(self._find_matches):
                    if p_idx >= self.current_page:
                        target_idx = idx
                        break
                self._find_current_idx = target_idx
                if jump_first and not getattr(self, "_find_jumped_initial", False):
                    self._find_jumped_initial = True
                    self._jump_to_find_match(target_idx)
                    return
            self.find_bar.set_match_status(max(0, self._find_current_idx), len(self._find_matches))
            self._render_find_highlights()

        if is_done and not self._find_matches:
            if not has_any_text:
                self.find_bar.set_match_status(0, 0, custom_text="Metin katmanı yok")
                self.status_label.configure(text="Bu PDF taranmış görsel içeriyor olabilir (metin katmanı bulunamadı).")
            else:
                self.find_bar.set_match_status(0, 0, not_found=True)

    def _find_next_match(self):
        if not self._find_matches:
            return
        self._find_current_idx = (self._find_current_idx + 1) % len(self._find_matches)
        self._jump_to_find_match(self._find_current_idx)

    def _find_prev_match(self):
        if not self._find_matches:
            return
        self._find_current_idx = (self._find_current_idx - 1) % len(self._find_matches)
        self._jump_to_find_match(self._find_current_idx)

    def _jump_to_find_match(self, match_idx: int):
        if not (0 <= match_idx < len(self._find_matches)):
            return
        page_idx, rect = self._find_matches[match_idx]
        self.find_bar.set_match_status(match_idx, len(self._find_matches))
        if page_idx != self.current_page or self.view_mode == "continuous":
            self.go_to_page(page_idx)

        # Eşleşme kutusunu görünüm ortasına kaydır
        for p_entry in self._rendered_pages:
            if p_entry["page_idx"] == page_idx:
                full_mat = p_entry.get("full_mat")
                if full_mat is None:
                    page = self.doc[page_idx]
                    full_mat = page.rotation_matrix * p_entry["pix_mat"]
                    del page
                r_px = rect * full_mat
                cy = p_entry["y"] + (r_px.y0 + r_px.y1) * 0.5
                sr = self.canvas.cget("scrollregion")
                if sr:
                    parts = [float(v) for v in str(sr).split()]
                    if len(parts) == 4:
                        total_h = max(1.0, parts[3] - parts[1])
                        canv_h = max(120, self.canvas.winfo_height())
                        if self.view_mode == "continuous" or total_h > canv_h:
                            self.canvas.yview_moveto(max(0.0, (cy - canv_h * 0.4) / total_h))
                            if self.view_mode == "continuous":
                                self._sync_continuous_visible_pages(force=False)
                break

        self._render_find_highlights()

    def _render_find_highlights(self):
        self.canvas.delete("find_highlight")
        if not self._find_matches or self.doc is None:
            return

        by_page: dict[int, list[tuple[int, pymupdf.Rect]]] = {}
        for idx, (p_idx, rect) in enumerate(self._find_matches):
            by_page.setdefault(p_idx, []).append((idx, rect))

        for p_entry in self._rendered_pages:
            p_idx = p_entry["page_idx"]
            page_hits = by_page.get(p_idx)
            if not page_hits:
                continue
            full_mat = p_entry.get("full_mat")
            if full_mat is None:
                page = self.doc[p_idx]
                full_mat = page.rotation_matrix * p_entry["pix_mat"]
                del page
            ox, oy = p_entry["x"], p_entry["y"]
            for m_idx, rect in page_hits:
                r_px = rect * full_mat
                is_cur = m_idx == self._find_current_idx
                self.canvas.create_rectangle(
                    ox + r_px.x0 - 2,
                    oy + r_px.y0 - 2,
                    ox + r_px.x1 + 2,
                    oy + r_px.y1 + 2,
                    outline="#EA580C" if is_cur else "#D97706",
                    width=2 if is_cur else 1,
                    fill="#FACC15" if is_cur else "#FEF08A",
                    stipple="gray50",
                    tags="find_highlight",
                )

    def _is_typing_in_input(self) -> bool:
        w = self.focus_get()
        return w is not None and isinstance(w, (tk.Text, tk.Entry))

    def go_to_page(self, page_num: int):
        if self.doc is None:
            return
        if 0 <= page_num < self.total_pages:
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            self._close_translation_popup()
            self.current_page = page_num
            if self.view_mode == "continuous" and len(self._continuous_layout) == self.total_pages:
                target_box = self._continuous_layout[page_num]
                self.canvas.yview_moveto(max(0.0, (target_box["y"] - 16) / max(1.0, self._continuous_total_h)))
                self._sync_continuous_visible_pages(force=False)
                self.current_page = page_num
                self._update_page_indicator(page_num)
            else:
                self.render_view()
                self.canvas.yview_moveto(0)

    def next_page(self):
        if self.doc is None:
            return
        step = 2 if self.view_mode == "double" else 1
        if self.current_page + step < self.total_pages:
            self.go_to_page(self.current_page + step)

    def prev_page(self):
        if self.doc is None:
            return
        step = 2 if self.view_mode == "double" else 1
        if self.current_page - step >= 0:
            self.go_to_page(self.current_page - step)

    def _on_page_entry_submit(self, _event=None):
        val = self.entry_page.get().strip()
        if val.isdigit():
            self.go_to_page(int(val) - 1)
            self.canvas.focus_set()

    def _on_space_press(self, _event=None):
        if not self._is_typing_in_input() and not self._space_pan_down:
            self._space_pan_down = True
            self._restore_mode_cursor()

    def _on_space_release(self, _event=None):
        if self._space_pan_down:
            self._space_pan_down = False
            self._restore_mode_cursor()

    def _focus_page_entry(self):
        self.entry_page.focus_set()
        self.entry_page.select_range(0, "end")

    def _scroll_vertical_units(self, units: int):
        if self.view_mode == "continuous":
            self.canvas.yview_scroll(units, "units")
            self._schedule_continuous_sync()
        else:
            self.canvas.yview_scroll(units, "units")

    def _bind_shortcuts(self):
        def _bind_ctrl(letter: str, fn):
            self.bind(f"<Control-{letter.lower()}>", lambda _e: fn())
            self.bind(f"<Control-{letter.upper()}>", lambda _e: fn())

        _bind_ctrl("o", self.open_pdf_dialog)
        _bind_ctrl("s", self.save_pdf_inplace)
        self.bind("<Control-Shift-S>", lambda _e: self.save_pdf_as())
        self.bind("<Control-Shift-s>", lambda _e: self.save_pdf_as())
        _bind_ctrl("f", self.open_find_bar)
        _bind_ctrl("t", self.translate_current_selection)
        _bind_ctrl("d", self.cycle_reading_theme)
        _bind_ctrl("g", self._focus_page_entry)
        self.bind("<Control-0>", lambda _e: self.set_fit_to_page())
        _bind_ctrl("c", lambda: self._copy_selected_text() if not self._is_typing_in_input() else None)
        _bind_ctrl("z", lambda: self.undo_last_ink() if not self._is_typing_in_input() else None)

        self.bind("<Right>", lambda _e: self.next_page() if not self._is_typing_in_input() else None)
        self.bind("<Left>", lambda _e: self.prev_page() if not self._is_typing_in_input() else None)
        self.bind("<Alt-Left>", self._navigate_back_link)
        self.bind("<Next>", lambda _e: self.next_page() if not self._is_typing_in_input() else None)
        self.bind("<Prior>", lambda _e: self.prev_page() if not self._is_typing_in_input() else None)
        self.bind("<Home>", lambda _e: self.go_to_page(0) if not self._is_typing_in_input() else None)
        self.bind("<End>", lambda _e: self.go_to_page(max(0, self.total_pages - 1)) if not self._is_typing_in_input() else None)
        self.bind("<Down>", lambda _e: self._scroll_vertical_units(2) if not self._is_typing_in_input() else None)
        self.bind("<Up>", lambda _e: self._scroll_vertical_units(-2) if not self._is_typing_in_input() else None)
        # Vim / SumatraPDF standardı: j = sonraki sayfa, k = önceki sayfa
        self.bind("j", lambda _e: self.next_page() if not self._is_typing_in_input() else None)
        self.bind("k", lambda _e: self.prev_page() if not self._is_typing_in_input() else None)
        self.bind("<KeyPress-space>", self._on_space_press)
        self.bind("<KeyRelease-space>", self._on_space_release)

        self.bind("<F4>", lambda _e: self.toggle_left_sidebar())
        self.bind("<F8>", lambda _e: self.toggle_right_panel())
        self.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.bind("<Escape>", self._on_escape_key)
        self.bind("<Control-plus>", lambda _e: self.zoom_in())
        self.bind("<Control-equal>", lambda _e: self.zoom_in())
        self.bind("<Control-minus>", lambda _e: self.zoom_out())
        self.bind("<Motion>", self._on_fullscreen_motion, add="+")

        self.canvas.bind("<MouseWheel>", self._on_canvas_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._on_canvas_wheel(type("Ev", (), {"delta": 120, "state": getattr(e, "state", 0), "x": e.x, "y": e.y})()))
        self.canvas.bind("<Button-5>", lambda e: self._on_canvas_wheel(type("Ev", (), {"delta": -120, "state": getattr(e, "state", 0), "x": e.x, "y": e.y})()))

    def _on_escape_key(self, _event=None):
        if getattr(self, "_file_menu_open", False):
            self.close_file_menu()
        elif self._translation_popup is not None:
            self._close_translation_popup()
        elif self._inline_edit_popup is not None:
            self._close_inline_text_editor()
        elif self._freetext_popup is not None:
            self._close_freetext_editor()
        elif self._sticky_popup is not None:
            self._close_sticky_popup()
        elif self._find_bar_visible:
            self.close_find_bar()
        elif self._selection_toolbar is not None or self.selected_text:
            self._clear_selection()
        elif self.interaction_mode in ("pen", "shape") and self.pen_eraser_mode:
            self.toggle_pen_eraser()
        elif self.interaction_mode != "select":
            self.set_interaction_mode("select")
        elif self._ocr_running:
            self._cancel_active_ocr()
            self.status_label.configure(text="Windows OCR taraması iptal edildi.")
        elif self.is_fullscreen:
            self.toggle_fullscreen()

    def _on_canvas_wheel(self, event):
        delta = getattr(event, "delta", 0)
        if not delta:
            return
        state = getattr(event, "state", 0)
        if state & 0x0004:
            anchor = (getattr(event, "x", 200), getattr(event, "y", 200))
            if delta > 0:
                self.zoom_in(anchor_screen=anchor)
            else:
                self.zoom_out(anchor_screen=anchor)
            return

        # Windows hassas dokunmatik yüzey (precision touchpad) küçük delta'larını biriktir
        self._wheel_accum += delta
        if state & 0x0001:
            steps = int(self._wheel_accum / 60)
            if steps != 0:
                self._wheel_accum -= steps * 60
                self.canvas.xview_scroll(-steps, "units")
            return

        if self.view_mode == "continuous":
            steps = int(self._wheel_accum / 60)
            if steps != 0:
                self._wheel_accum -= steps * 60
                self.canvas.yview_scroll(-steps, "units")
                self._schedule_continuous_sync()
            return

        steps = int(self._wheel_accum / 90)
        if steps == 0:
            return
        self._wheel_accum -= steps * 90
        yview = self.canvas.yview()
        now = time.monotonic()
        if steps < 0:
            if yview[1] >= 0.98:
                if now - self._last_wheel_flip_ts >= 0.26:
                    self._last_wheel_flip_ts = now
                    self._wheel_accum = 0.0
                    self.next_page()
            else:
                self.canvas.yview_scroll(-steps, "units")
        else:
            if yview[0] <= 0.02:
                if now - self._last_wheel_flip_ts >= 0.26:
                    self._last_wheel_flip_ts = now
                    self._wheel_accum = 0.0
                    self.prev_page()
            else:
                self.canvas.yview_scroll(-steps, "units")

    def open_pdf_tools_window(self, auto_ask: bool = True):
        from pdf_editor.ui.tools.window import PDFToolsWindow

        created_new = self.tools_window is None or not self.tools_window.winfo_exists()
        if created_new:
            self.tools_window = PDFToolsWindow(self)
        win = self.tools_window
        win.bring_to_front()

        active_path = (
            self.doc_path
            if (self.doc is not None and self.doc_path and os.path.isfile(self.doc_path))
            else None
        )
        grid_tab = getattr(win, "grid_tab", None)
        if active_path and grid_tab is not None and not grid_tab.is_loading_grid:
            cur_grid_path = grid_tab.grid_file_path
            if not cur_grid_path:
                grid_tab.load_pdf_from_path(active_path)
                win.tabview.set(TAB_GRID_TITLE)
                win.active_tab_name = TAB_GRID_TITLE
                win.bring_to_front()
            elif not is_same_path(cur_grid_path, active_path) and auto_ask:
                ok = messagebox.askyesno(
                    "Aktif PDF'i Yükle",
                    f"Okuyucuda açık olan '{os.path.basename(active_path)}' belgesi "
                    "'Görsel Sayfa Düzenle' sekmesinde açılsın mı?",
                    parent=win,
                )
                if ok and win.winfo_exists():
                    grid_tab.load_pdf_from_path(active_path)
                    win.tabview.set(TAB_GRID_TITLE)
                    win.active_tab_name = TAB_GRID_TITLE
                win.bring_to_front()

    # ======================== 13. UZAKTAN GÜNCELLEME MERKEZİ ========================
    def _open_remote_updater_window(self):
        if self._update_dialog is not None and self._update_dialog.winfo_exists():
            self._update_dialog.lift()
            self._update_dialog.focus()
            return
        self._update_dialog = RemoteUpdateDialog(
            self,
            self.updater_service,
            on_restart_requested=self._restart_for_applied_update,
            on_update_found_badge=self._on_remote_update_badge_state,
            initial_result=self._latest_update_result,
        )

    def _on_remote_update_badge_state(self, res: UpdateCheckResult | None):
        if not self.winfo_exists() or not hasattr(self, "btn_check_updates"):
            return
        is_compact = getattr(self, "_ribbon_header_layout_mode", "") == "compact"
        if res is not None and res.has_update:
            self._has_pending_remote_update = True
            self._latest_update_result = res
            self.btn_check_updates.configure(
                text=f"v{res.remote_version}" if is_compact else f"v{res.remote_version} Hazır",
                image=self.icons.get("update_badge", self.icons["update"]),
                width=78 if is_compact else 116,
                fg_color="#FEF3C7",
                hover_color="#FDE68A",
                border_color="#F59E0B",
                text_color="#9A3412",
            )
        else:
            self._has_pending_remote_update = False
            self.btn_check_updates.configure(
                text="" if is_compact else "Güncelle",
                image=self.icons["update"],
                width=36 if is_compact else 96,
                fg_color="#ECFDF5",
                hover_color="#D1FAE5",
                border_color="#A7F3D0",
                text_color="#065F46",
            )

    def _silent_check_updates_on_startup(self):
        if not self.winfo_exists():
            return
        if not self.update_config.data.get("auto_check", True):
            return
        if not self.update_config.has_configured_source():
            return

        def _worker():
            try:
                res = self.updater_service.check_for_updates(timeout=8.0)
                if res.has_update:
                    self._ui_dispatcher.post(self._on_remote_update_badge_state, res)
            except Exception:
                pass

        self._ui_dispatcher.begin_work()

        def _wrapped():
            try:
                _worker()
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=_wrapped, daemon=True).start()

    def _restart_for_applied_update(self, apply_kind: str, target_path: str):
        reopen_pdf = self.doc_path if (self.doc_path and os.path.isfile(self.doc_path)) else None
        self._on_app_close()
        try:
            still_alive = self.winfo_exists()
        except Exception:
            still_alive = False
        if not still_alive:
            launch_restart_or_installer(apply_kind, target_path, reopen_pdf_path=reopen_pdf)
