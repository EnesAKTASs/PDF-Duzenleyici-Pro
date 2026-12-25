"""Sekme 1: Sanallaştırılmış (Virtualized) Görsel Sayfa Düzenleme (1.200+ sayfada sıfır donma)."""

from collections import OrderedDict
import math
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import customtkinter as ctk
from PIL import Image, ImageTk
import pymupdf

from pdf_editor.config.theme import COLORS, FONT_FAMILY, TAB_GRID_TITLE
from pdf_editor.core.header_footer import parse_page_range_spec
from pdf_editor.core.pdf_helpers import EncryptedPDFError, is_same_path, open_pdf_checked
from pdf_editor.services.pdf_operations import (
    detect_blank_pages,
    render_page_thumbnail_pil,
    save_arranged_pdf,
)
from pdf_editor.ui.popups import prompt_pdf_password
from pdf_editor.ui.widgets import ModernTooltip


# Sanallaştırılmış kart ölçüleri (tüm sayfa sayılarında yalnızca tek bir tk.Canvas HWND kullanılır)
_CARD_W = 192
_CARD_H = 248
_GAP_X = 14
_GAP_Y = 14
_PAD_X = 14
_PAD_Y = 14
_HEADER_H = 30
_FOOTER_H = 30
_THUMB_MAX_SIZE = (156, 156)
_MAX_THUMB_CACHE = 220
_MAX_PHOTO_CACHE = 120
_WORKER_IDLE_CLOSE_SEC = 2.5


class GridArrangeTab:
    """Sanallaştırılmış tuval tabanlı sayfa sıralama, döndürme, silme ve aralık seçme sekmesi."""

    def __init__(self, parent, window: ctk.CTkToplevel, set_status):
        self.parent = parent
        self.window = window
        self.set_status = set_status

        self.grid_file_path: str | None = None
        self._grid_password: str | None = None
        self.pages_data: list[dict] = []
        self.initial_pages_state: list[dict] = []
        self.hover_timer: str | None = None
        self.preview_popup: tk.Toplevel | None = None
        self.is_loading_grid: bool = False
        self._grid_load_gen: int = 0
        self._last_cols: int = 4
        self._rendered_cols: int = 4

        # LRU sınırlı bellek önbellekleri (1.225+ sayfada bile sabit ~15-20 MB RAM)
        self._thumb_cache: OrderedDict[int, Image.Image] = OrderedDict()
        self._photo_cache: OrderedDict[tuple[int, int], ImageTk.PhotoImage] = OrderedDict()
        self._drawn_card_photos: list[ImageTk.PhotoImage] = []
        # Hafif sanal kart slot listesi (gerçek Tk widget/HWND içermez — Windows 10.000 handle sınırına takılmaz)
        self._card_widgets: list[dict] = []
        self._visible_range: tuple[int, int] = (0, 0)
        self._visible_orig_set: set[int] = set()
        self._last_scrollregion: tuple[int, int, int, int] | None = None
        self._last_yscroll_tuple: tuple[str, str] | None = None
        self._is_redrawing: bool = False
        self._layout_geom: tuple[int, int, int, int] = (4, _PAD_X, 1, 1)  # (cols, origin_x, total_rows, total_h)

        self._resize_job: str | None = None
        self._redraw_job: str | None = None
        self._is_busy_op: bool = False
        self._wheel_accum: float = 0.0
        self._empty_msg: str = "Henüz bir PDF seçilmedi.\nYukarıdaki 'PDF Dosyası Seç' butonunu kullanın."
        self._shared_tip_win: tk.Toplevel | None = None
        self._shared_tip_job: str | None = None
        self._hover_zone_key: tuple[int | None, str | None] = (None, None)
        self._hover_img_idx: int | None = None

        # Görünür-öncelikli arka plan küçük resim işçisi durumu
        self._worker_cv = threading.Condition()
        self._worker_thread: threading.Thread | None = None
        self._worker_thread_gen: int = -1
        self._worker_wanted_orig: list[int] = []
        self._worker_sent_orig: set[int] = set()
        self._worker_force_close_doc: bool = False
        self._worker_first_batch_notified: bool = False

        self._build_ui()

    def _build_ui(self):
        self.parent.grid_columnconfigure(0, weight=1)
        self.parent.grid_rowconfigure(1, weight=1)

        top_bar = ctk.CTkFrame(
            self.parent,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        top_bar.grid(row=0, column=0, sticky="ew", padx=10, pady=(6, 8))

        top_row1 = ctk.CTkFrame(top_bar, fg_color="transparent")
        top_row1.pack(fill="x", padx=8, pady=(6, 4))

        ctk.CTkButton(
            top_row1,
            text="PDF Dosyası Seç",
            command=self.select_grid_file,
            width=138,
            height=34,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        ).pack(side="left", padx=(2, 8))

        self.grid_file_label = ctk.CTkLabel(
            top_row1,
            text="Henüz bir PDF seçilmedi.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=COLORS["text_muted"],
        )
        self.grid_file_label.pack(side="left", padx=4)

        self.btn_auto_blank = ctk.CTkButton(
            top_row1,
            text="Boşları Sil",
            command=self.detect_and_delete_blank_pages,
            width=90,
            height=31,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["honey_bg"],
            hover_color=COLORS["honey_hover"],
            border_width=1,
            border_color=COLORS["honey_border"],
            text_color=COLORS["honey_text"],
        )
        self.btn_auto_blank.pack(side="right", padx=(4, 2))
        ModernTooltip(self.btn_auto_blank, "Belgedeki boş/beyaz sayfaları otomatik bulup sorar")

        self.btn_reverse = ctk.CTkButton(
            top_row1,
            text="Ters Çevir",
            command=self.reverse_pages_order,
            width=84,
            height=31,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_reverse.pack(side="right", padx=4)
        ModernTooltip(self.btn_reverse, "Sayfa sırasını baştan sona tersine çevirir")

        self.btn_select_all = ctk.CTkButton(
            top_row1,
            text="Tümünü Seç",
            command=self.toggle_select_all,
            width=102,
            height=31,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_select_all.pack(side="right", padx=4)
        ModernTooltip(self.btn_select_all, "Tüm sayfaları seç veya seçimi kaldır (Ctrl+A)")

        self.selection_counter_label = ctk.CTkLabel(
            top_row1,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["peach_accent"],
        )
        self.selection_counter_label.pack(side="right", padx=6)

        tk.Frame(top_bar, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(fill="x", padx=10, pady=(1, 2))

        top_row2 = ctk.CTkFrame(top_bar, fg_color="transparent")
        top_row2.pack(fill="x", padx=8, pady=(4, 7))

        ctk.CTkLabel(
            top_row2,
            text="Sayfa Aralığı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(2, 6))

        self.entry_page_range = ctk.CTkEntry(
            top_row2,
            width=185,
            height=30,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            placeholder_text="Örn: 450-460 veya 1-3, 8",
        )
        self.entry_page_range.pack(side="left", padx=(0, 5))
        self.entry_page_range.bind("<Return>", lambda _e: self.select_page_range_from_entry())
        ModernTooltip(
            self.entry_page_range,
            "Seçmek veya ayırmak istediğiniz sayfa numaralarını girin (örn. 450-460 veya 1-5, 12) ve Enter'a basın",
        )

        self.btn_select_range = ctk.CTkButton(
            top_row2,
            text="Aralığı Seç",
            command=self.select_page_range_from_entry,
            width=92,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        )
        self.btn_select_range.pack(side="left", padx=(0, 4))
        ModernTooltip(self.btn_select_range, "Girilen aralıktaki sayfaları otomatik seçer")

        self.btn_invert_selection = ctk.CTkButton(
            top_row2,
            text="Tersini Seç",
            command=self.invert_selection,
            width=88,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_invert_selection.pack(side="left", padx=(0, 4))
        ModernTooltip(self.btn_invert_selection, "Seçili olmayan tüm sayfaları işaretler, seçili olanları kaldırır")

        self.btn_export_selected = ctk.CTkButton(
            top_row2,
            text="📤 Seçilenleri Ayır",
            command=self.export_selected_pages_pdf,
            width=126,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.btn_export_selected.pack(side="right", padx=(4, 2))
        ModernTooltip(self.btn_export_selected, "Mevcut listeyi bozmadan yalnızca seçili sayfaları ayrı yeni bir PDF olarak kaydeder")

        self.btn_keep_selected = ctk.CTkButton(
            top_row2,
            text="✂ Seçilenleri Bırak",
            command=self.keep_only_selected_pages,
            width=128,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["honey_bg"],
            hover_color=COLORS["honey_hover"],
            border_width=1,
            border_color=COLORS["honey_border"],
            text_color=COLORS["honey_text"],
        )
        self.btn_keep_selected.pack(side="right", padx=4)
        ModernTooltip(self.btn_keep_selected, "Yalnızca seçilen sayfaları çalışma alanında bırakıp diğer tüm sayfaları kaldırır")

        self.btn_batch_delete = ctk.CTkButton(
            top_row2,
            text="✕ Seçilenleri Sil",
            command=self.batch_delete_selected,
            width=116,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            border_width=1,
            border_color=COLORS["rose_border"],
            text_color=COLORS["rose_text"],
        )
        self.btn_batch_delete.pack(side="right", padx=4)
        ModernTooltip(self.btn_batch_delete, "Kutucuğu işaretli olan tüm sayfaları tek seferde siler")

        self.btn_batch_rotate = ctk.CTkButton(
            top_row2,
            text="🔄 Döndür",
            command=self.batch_rotate_selected,
            width=82,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_batch_rotate.pack(side="right", padx=4)
        ModernTooltip(self.btn_batch_rotate, "Kutucuğu işaretli sayfaların hepsini 90° sağa döndürür")

        container_frame = ctk.CTkFrame(
            self.parent,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        container_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        container_frame.grid_columnconfigure(0, weight=1)
        container_frame.grid_rowconfigure(0, weight=1)

        self.canvas = tk.Canvas(
            container_frame,
            bg=COLORS["bg_surface"],
            bd=0,
            highlightthickness=0,
            relief="flat",
            yscrollincrement=32,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=6)

        self.v_scrollbar = ttk.Scrollbar(container_frame, orient="vertical", command=self._on_scrollbar_cmd)
        self.v_scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 6), pady=6)
        self.canvas.configure(yscrollcommand=self._on_canvas_yscroll)

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        self.canvas.bind("<Leave>", self._on_canvas_leave)

        # Yalnızca araçlar penceresi içinde fare tekerleğini ve kısayolları dinle (ana okuyucuya karışmaz)
        self.window.bind("<MouseWheel>", self._on_mousewheel, add="+")
        self.window.bind("<Control-a>", self._on_ctrl_a_key, add="+")
        self.window.bind("<Control-A>", self._on_ctrl_a_key, add="+")
        self.window.bind("<Escape>", self._on_grid_escape_key, add="+")

        bottom_bar = ctk.CTkFrame(self.parent, fg_color="transparent")
        bottom_bar.grid(row=2, column=0, sticky="ew", padx=10, pady=(8, 4))
        bottom_bar.grid_columnconfigure(0, weight=1)

        self.save_grid_btn = ctk.CTkButton(
            bottom_bar,
            text="Düzenlenmiş PDF'i Kaydet",
            command=self.save_arranged_pdf,
            height=44,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.save_grid_btn.grid(row=0, column=0, sticky="ew")

        self._show_grid_empty_state(self._empty_msg)

    # ── Durum / Temizlik / Zamanlayıcı Yardımcıları ──

    def has_unsaved_changes(self) -> bool:
        if not self.grid_file_path or not self.pages_data:
            return False
        if len(self.pages_data) != len(self.initial_pages_state):
            return True
        return any(
            p1["orig_idx"] != p2["orig_idx"] or p1["rotation"] != p2["rotation"]
            for p1, p2 in zip(self.pages_data, self.initial_pages_state)
        )

    def _cancel_redraw_job(self):
        if self._redraw_job is not None:
            try:
                self.window.after_cancel(self._redraw_job)
            except Exception:
                pass
            self._redraw_job = None

    def _sync_virtual_slots(self):
        """self._card_widgets listesini sıfır HWND maliyetiyle pages_data uzunluğuna eşler."""
        target_n = len(self.pages_data)
        cur_n = len(self._card_widgets)
        if cur_n > target_n:
            del self._card_widgets[target_n:]
        elif cur_n < target_n:
            for i in range(cur_n, target_n):
                self._card_widgets.append({"idx": i, "virtual": True})
        for i in range(min(cur_n, target_n)):
            self._card_widgets[i]["idx"] = i

    def _evict_photo_for_orig(self, orig_idx: int):
        for k in [k for k in self._photo_cache if k[0] == orig_idx]:
            self._photo_cache.pop(k, None)

    def _prune_unused_caches(self):
        alive_orig = {p["orig_idx"] for p in self.pages_data}
        removed_keys: list[int] = []
        for k in [k for k in self._thumb_cache if k not in alive_orig]:
            self._thumb_cache.pop(k, None)
            removed_keys.append(k)
        for k in [k for k in self._photo_cache if k[0] not in alive_orig]:
            self._photo_cache.pop(k, None)
        if removed_keys:
            with self._worker_cv:
                for k in removed_keys:
                    self._worker_sent_orig.discard(k)

    def _store_thumb_lru(self, orig_idx: int, img: Image.Image):
        self._thumb_cache[orig_idx] = img
        self._thumb_cache.move_to_end(orig_idx)
        evicted: list[int] = []
        tries = len(self._thumb_cache)
        while len(self._thumb_cache) > _MAX_THUMB_CACHE and tries > 0:
            tries -= 1
            old_k, old_im = self._thumb_cache.popitem(last=False)
            if old_k in self._visible_orig_set:
                self._thumb_cache[old_k] = old_im
                self._thumb_cache.move_to_end(old_k)
                continue
            self._evict_photo_for_orig(old_k)
            evicted.append(old_k)
        if evicted:
            with self._worker_cv:
                for k in evicted:
                    self._worker_sent_orig.discard(k)

    def _get_photo_cached_only(self, orig_idx: int, rotation: int) -> ImageTk.PhotoImage | None:
        cache_key = (orig_idx, rotation)
        cached = self._photo_cache.get(cache_key)
        if cached is not None:
            self._photo_cache.move_to_end(cache_key)
            return cached
        base_img = self._thumb_cache.get(orig_idx)
        if base_img is None:
            return None
        self._thumb_cache.move_to_end(orig_idx)
        rot_img = base_img.rotate(-rotation, expand=True) if rotation != 0 else base_img
        if rot_img.width > _THUMB_MAX_SIZE[0] or rot_img.height > _THUMB_MAX_SIZE[1]:
            rot_copy = rot_img.copy()
            rot_copy.thumbnail(_THUMB_MAX_SIZE, Image.Resampling.LANCZOS)
            rot_img = rot_copy
        photo = ImageTk.PhotoImage(rot_img)
        self._photo_cache[cache_key] = photo
        self._photo_cache.move_to_end(cache_key)
        while len(self._photo_cache) > _MAX_PHOTO_CACHE:
            self._photo_cache.popitem(last=False)
        return photo

    def reset_workspace(self):
        self._grid_load_gen += 1
        self.is_loading_grid = False
        self._is_busy_op = False
        self._cancel_redraw_job()
        self._cancel_hover_timer()
        self._close_preview_popup()
        self._hide_card_tip()
        with self._worker_cv:
            self._worker_wanted_orig = []
            self._worker_sent_orig.clear()
            self._worker_force_close_doc = True
            self._worker_cv.notify_all()
        self.grid_file_path = None
        self._grid_password = None
        self.pages_data.clear()
        self.initial_pages_state.clear()
        self._card_widgets.clear()
        self._thumb_cache.clear()
        self._photo_cache.clear()
        self._drawn_card_photos.clear()
        self._visible_orig_set.clear()
        self._visible_range = (0, 0)
        for btn in (
            getattr(self, "btn_auto_blank", None),
            getattr(self, "save_grid_btn", None),
            getattr(self, "btn_export_selected", None),
        ):
            if btn is not None:
                try:
                    btn.configure(state="normal")
                except Exception:
                    pass
        if hasattr(self, "entry_page_range"):
            try:
                self.entry_page_range.delete(0, "end")
            except Exception:
                pass
        self.grid_file_label.configure(text="Henüz bir PDF seçilmedi.", text_color=COLORS["text_muted"])
        self._update_selection_counter()
        self._show_grid_empty_state("Henüz bir PDF seçilmedi.\nYukarıdaki 'PDF Dosyası Seç' butonunu kullanın.")

    def _schedule_card_tip_at(self, root_x: int, root_y: int, text: str):
        self._hide_card_tip()
        try:
            self._shared_tip_job = self.window.after(
                420,
                lambda rx=root_x, ry=root_y, t=text: self._show_card_tip_at(rx, ry, t),
            )
        except Exception:
            self._shared_tip_job = None

    def _show_card_tip_at(self, root_x: int, root_y: int, text: str):
        self._shared_tip_job = None
        try:
            if not self.window.winfo_exists() or not self.canvas.winfo_viewable():
                return
            tw = tk.Toplevel(self.window)
            tw.wm_overrideredirect(True)
            tw.wm_attributes("-topmost", True)
            lbl = tk.Label(
                tw,
                text=text,
                justify="left",
                bg="#1E293B",
                fg="#FFFFFF",
                relief="flat",
                bd=0,
                font=(FONT_FAMILY, 9),
                padx=8,
                pady=4,
            )
            lbl.pack()
            tw.wm_geometry(f"+{max(4, root_x + 12)}+{max(4, root_y + 18)}")
            self._shared_tip_win = tw
        except Exception:
            self._shared_tip_win = None

    def _hide_card_tip(self):
        if self._shared_tip_job is not None:
            try:
                self.window.after_cancel(self._shared_tip_job)
            except Exception:
                pass
            self._shared_tip_job = None
        if self._shared_tip_win is not None:
            try:
                self._shared_tip_win.destroy()
            except Exception:
                pass
            self._shared_tip_win = None

    def pause_ui(self):
        """Pencere gizlenirken (withdraw) önizleme/ipucu pencerelerini kapatır ve dosya tutamacını serbest bırakır."""
        self._cancel_hover_timer()
        self._close_preview_popup()
        self._hide_card_tip()
        with self._worker_cv:
            self._worker_force_close_doc = True
            self._worker_cv.notify_all()

    def cleanup(self, *, for_destroy: bool = False):
        self._grid_load_gen += 1
        self._cancel_redraw_job()
        self._cancel_hover_timer()
        self._close_preview_popup()
        self._hide_card_tip()
        with self._worker_cv:
            self._worker_wanted_orig = []
            self._worker_force_close_doc = True
            self._worker_cv.notify_all()
        if self._resize_job is not None:
            try:
                self.window.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        if for_destroy:
            try:
                self.canvas.unbind("<Configure>")
                self.canvas.unbind("<Button-1>")
                self.canvas.unbind("<Motion>")
                self.canvas.unbind("<Leave>")
            except Exception:
                pass

    # ── Tuval Yerleşimi & Sanallaştırılmış Çizim Motoru ──

    def _compute_layout(self, width: int | None = None, height: int | None = None) -> tuple[int, int, int, int]:
        canvas_w = max(440, int(width if width is not None else self.canvas.winfo_width()))
        canvas_h = max(320, int(height if height is not None else self.canvas.winfo_height()))
        cols = max(2, (canvas_w - 2 * _PAD_X + _GAP_X) // (_CARD_W + _GAP_X))
        grid_w = cols * _CARD_W + (cols - 1) * _GAP_X
        origin_x = max(_PAD_X, (canvas_w - grid_w) // 2)
        total = len(self.pages_data)
        total_rows = max(1, math.ceil(total / cols)) if total > 0 else 1
        total_h = max(canvas_h, 2 * _PAD_Y + total_rows * _CARD_H + max(0, total_rows - 1) * _GAP_Y)
        return cols, origin_x, total_rows, total_h

    def _card_rect(self, idx: int, cols: int, origin_x: int) -> tuple[int, int, int, int]:
        r = idx // cols
        c = idx % cols
        x0 = origin_x + c * (_CARD_W + _GAP_X)
        y0 = _PAD_Y + r * (_CARD_H + _GAP_Y)
        return x0, y0, x0 + _CARD_W, y0 + _CARD_H

    def _zone_rects(self, x0: int, y0: int) -> dict[str, tuple[int, int, int, int]]:
        return {
            "chk": (x0 + 6, y0 + 4, x0 + 30, y0 + 28),
            "rot": (x0 + 33, y0 + 6, x0 + 57, y0 + 26),
            "del": (x0 + _CARD_W - 30, y0 + 6, x0 + _CARD_W - 6, y0 + 26),
            "img": (x0 + 10, y0 + _HEADER_H + 4, x0 + _CARD_W - 10, y0 + _CARD_H - _FOOTER_H - 4),
            "left": (x0 + 6, y0 + _CARD_H - 28, x0 + 42, y0 + _CARD_H - 6),
            "right": (x0 + _CARD_W - 42, y0 + _CARD_H - 28, x0 + _CARD_W - 6, y0 + _CARD_H - 6),
        }

    def _hit_test(self, cx: float, cy: float) -> tuple[int | None, str | None]:
        total = len(self.pages_data)
        if total == 0:
            return None, None
        cols, origin_x, total_rows, _ = self._layout_geom
        col_stride = _CARD_W + _GAP_X
        row_stride = _CARD_H + _GAP_Y
        if cx < origin_x or cy < _PAD_Y:
            return None, None
        c = int((cx - origin_x) // col_stride)
        r = int((cy - _PAD_Y) // row_stride)
        if c < 0 or c >= cols or r < 0 or r >= total_rows:
            return None, None
        idx = r * cols + c
        if idx >= total:
            return None, None
        x0, y0, x1, y1 = self._card_rect(idx, cols, origin_x)
        if not (x0 <= cx <= x1 and y0 <= cy <= y1):
            return None, None
        zones = self._zone_rects(x0, y0)
        for z_name in ("chk", "rot", "del", "left", "right", "img"):
            zx0, zy0, zx1, zy1 = zones[z_name]
            if zx0 <= cx <= zx1 and zy0 <= cy <= zy1:
                return idx, z_name
        return idx, "img"

    def _on_canvas_configure(self, event):
        if self._resize_job is not None:
            try:
                self.window.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.window.after(60, lambda w=event.width, h=event.height: self._apply_grid_resize(w, h))

    def _apply_grid_resize(self, width: int, height: int):
        self._resize_job = None
        if not self.window.winfo_exists():
            return
        cols, _, _, _ = self._compute_layout(width, height)
        self._last_cols = cols
        self._rendered_cols = cols
        self._redraw_visible_cards(immediate=True)

    def _on_scrollbar_cmd(self, *args):
        self.canvas.yview(*args)
        self._schedule_viewport_redraw()

    def _on_canvas_yscroll(self, first: str, last: str):
        self.v_scrollbar.set(first, last)
        cur = (str(first), str(last))
        if self._is_redrawing or cur == self._last_yscroll_tuple:
            return
        self._last_yscroll_tuple = cur
        self._schedule_viewport_redraw()

    def _schedule_viewport_redraw(self):
        if self._is_redrawing or self._redraw_job is not None:
            return
        try:
            # after_idle yerine 16 ms gecikme: update_idletasks() döngüsünün sonsuz kilitlenmesini önler
            self._redraw_job = self.window.after(16, self._run_scheduled_redraw)
        except Exception:
            self._redraw_job = None

    def _run_scheduled_redraw(self):
        self._redraw_job = None
        if not self.window.winfo_exists():
            return
        self._redraw_visible_cards(immediate=True)

    def _on_mousewheel(self, event):
        if not self.window.winfo_exists() or not self.window.winfo_viewable():
            return
        if self.window.tabview.get() != TAB_GRID_TITLE:
            return
        try:
            rx = self.canvas.winfo_rootx()
            ry = self.canvas.winfo_rooty()
            rw = self.canvas.winfo_width()
            rh = self.canvas.winfo_height()
            if rx <= event.x_root <= rx + rw and ry <= event.y_root <= ry + rh:
                self._wheel_accum += float(event.delta)
                steps = int(self._wheel_accum / 120.0)
                if steps != 0:
                    self._wheel_accum -= steps * 120.0
                    self.canvas.yview_scroll(-steps, "units")
                    self._schedule_viewport_redraw()
        except Exception:
            pass

    def _on_canvas_click(self, event):
        if not self.pages_data:
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        idx, zone = self._hit_test(cx, cy)
        if idx is None:
            return
        self._hide_card_tip()
        self._cancel_hover_timer()
        if zone == "chk" or zone == "img":
            self._toggle_page_select(idx)
        elif zone == "rot":
            self.rotate_page(idx)
        elif zone == "del":
            self.delete_single_page(idx)
        elif zone == "left":
            self.move_page_left(idx)
        elif zone == "right":
            self.move_page_right(idx)

    def _on_canvas_motion(self, event):
        if not self.pages_data:
            self.canvas.configure(cursor="")
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        idx, zone = self._hit_test(cx, cy)
        key = (idx, zone)
        if key == self._hover_zone_key:
            return
        self._hover_zone_key = key

        if idx is None or zone is None:
            self.canvas.configure(cursor="")
            self._hide_card_tip()
            self._on_card_hover_leave()
            return

        self.canvas.configure(cursor="hand2")
        tips = {
            "chk": "Bu sayfayı toplu işlem için seç / kaldır",
            "rot": "90° Sağa Döndür",
            "del": "Bu Sayfayı Sil",
            "left": "Sola / Başa Kaydır",
            "right": "Sağa / Sona Kaydır",
        }
        tip_txt = tips.get(zone)
        if tip_txt:
            self._on_card_hover_leave()
            self._schedule_card_tip_at(event.x_root, event.y_root, tip_txt)
        elif zone == "img":
            self._hide_card_tip()
            if self._hover_img_idx != idx:
                self._hover_img_idx = idx
                self._on_card_hover_enter(idx)
        else:
            self._hide_card_tip()
            self._on_card_hover_leave()

    def _on_canvas_leave(self, _event=None):
        self._hover_zone_key = (None, None)
        self._hide_card_tip()
        self._on_card_hover_leave()
        try:
            self.canvas.configure(cursor="")
        except Exception:
            pass

    def _show_grid_empty_state(self, msg: str):
        self._empty_msg = msg
        self._card_widgets.clear()
        self._visible_orig_set.clear()
        self._visible_range = (0, 0)
        self._drawn_card_photos.clear()
        self.canvas.delete("all")
        canvas_w = max(440, self.canvas.winfo_width())
        canvas_h = max(320, self.canvas.winfo_height())
        sr = (0, 0, canvas_w, canvas_h)
        if self._last_scrollregion != sr:
            self.canvas.configure(scrollregion=sr)
            self._last_scrollregion = sr
        self.canvas.create_text(
            canvas_w // 2,
            max(140, canvas_h // 2 - 20),
            text=msg,
            fill=COLORS["text_muted"],
            font=(FONT_FAMILY, 12),
            justify="center",
            tags="empty",
        )

    def _redraw_visible_cards(self, *, immediate: bool = True):
        if not immediate:
            self._schedule_viewport_redraw()
            return
        if self._is_redrawing or not self.window.winfo_exists():
            return
        self._is_redrawing = True
        try:
            self._redraw_visible_cards_impl()
        finally:
            self._is_redrawing = False

    def _redraw_visible_cards_impl(self):
        self.canvas.configure(bg=COLORS["bg_surface"])
        total = len(self.pages_data)
        if total == 0:
            self._show_grid_empty_state(self._empty_msg or "Hiç sayfa kalmadı.")
            return

        canvas_w = max(440, self.canvas.winfo_width())
        canvas_h = max(320, self.canvas.winfo_height())
        cols, origin_x, total_rows, total_h = self._compute_layout(canvas_w, canvas_h)
        self._last_cols = cols
        self._rendered_cols = cols
        self._layout_geom = (cols, origin_x, total_rows, total_h)

        sr = (0, 0, canvas_w, total_h)
        if self._last_scrollregion != sr:
            self.canvas.configure(scrollregion=sr)
            self._last_scrollregion = sr

        y_top = max(0.0, float(self.canvas.canvasy(0)))
        if y_top + canvas_h > total_h:
            y_top = max(0.0, float(total_h - canvas_h))
        y_bot = y_top + canvas_h
        row_stride = _CARD_H + _GAP_Y
        first_row = max(0, int((y_top - _PAD_Y) // row_stride) - 1)
        last_row = min(total_rows - 1, int((y_bot - _PAD_Y) // row_stride) + 1)
        vis_start = first_row * cols
        vis_end = min(total, (last_row + 1) * cols)

        self._visible_range = (vis_start, vis_end)
        self._visible_orig_set = {self.pages_data[i]["orig_idx"] for i in range(vis_start, vis_end)}

        self.canvas.delete("all")
        self._drawn_card_photos.clear()

        bg_card = COLORS["bg_card"]
        bg_placeholder = COLORS["bg_main"]
        border_norm = COLORS["border"]
        border_sel = COLORS["peach_accent"]
        txt_main = COLORS["text_main"]
        txt_muted = COLORS["text_muted"]
        sand_bg = COLORS["sand_bg"]
        sand_txt = COLORS["sand_text"]
        rose_bg = COLORS["rose_bg"]
        rose_txt = COLORS["rose_text"]

        cv = self.canvas
        for idx in range(vis_start, vis_end):
            p_info = self.pages_data[idx]
            orig_idx = p_info["orig_idx"]
            rot = int(p_info["rotation"])
            is_sel = bool(p_info.get("selected", False))

            x0, y0, x1, y1 = self._card_rect(idx, cols, origin_x)
            zones = self._zone_rects(x0, y0)

            # Kart çerçevesi
            cv.create_rectangle(
                x0, y0, x1, y1,
                fill=bg_card,
                outline=border_sel if is_sel else border_norm,
                width=2 if is_sel else 1,
            )

            # Üst çubuk: Seçim kutucuğu, Döndür, Sayfa No, Sil
            zx0, zy0, zx1, zy1 = zones["chk"]
            cv.create_text(
                (zx0 + zx1) * 0.5,
                (zy0 + zy1) * 0.5,
                text="☑" if is_sel else "☐",
                fill=border_sel if is_sel else txt_muted,
                font=(FONT_FAMILY, 13, "bold"),
            )

            rx0, ry0, rx1, ry1 = zones["rot"]
            cv.create_rectangle(rx0, ry0, rx1, ry1, fill=sand_bg, outline="")
            cv.create_text(
                (rx0 + rx1) * 0.5,
                (ry0 + ry1) * 0.5,
                text="↻",
                fill=sand_txt,
                font=(FONT_FAMILY, 11, "bold"),
            )

            cv.create_text(
                x0 + 109,
                y0 + 16,
                text=f"S. {idx + 1}",
                fill=txt_main,
                font=(FONT_FAMILY, 10, "bold"),
            )

            dx0, dy0, dx1, dy1 = zones["del"]
            cv.create_rectangle(dx0, dy0, dx1, dy1, fill=rose_bg, outline="")
            cv.create_text(
                (dx0 + dx1) * 0.5,
                (dy0 + dy1) * 0.5,
                text="✕",
                fill=rose_txt,
                font=(FONT_FAMILY, 10, "bold"),
            )

            # Orta: Küçük resim veya hafif yer tutucu
            ix0, iy0, ix1, iy1 = zones["img"]
            icx = (ix0 + ix1) * 0.5
            icy = (iy0 + iy1) * 0.5
            photo = self._get_photo_cached_only(orig_idx, rot)
            if photo is not None:
                self._drawn_card_photos.append(photo)
                cv.create_image(icx, icy, image=photo)
            else:
                cv.create_rectangle(
                    icx - 56, icy - 76, icx + 56, icy + 76,
                    fill=bg_placeholder,
                    outline=border_norm,
                    width=1,
                )
                cv.create_text(
                    icx, icy - 6,
                    text=f"S. {idx + 1}",
                    fill=txt_muted,
                    font=(FONT_FAMILY, 11, "bold"),
                )
                cv.create_text(
                    icx, icy + 14,
                    text="Yükleniyor...",
                    fill=txt_muted,
                    font=(FONT_FAMILY, 8),
                )

            # Alt çubuk: Sola kaydır, Açı, Sağa kaydır
            lx0, ly0, lx1, ly1 = zones["left"]
            cv.create_rectangle(lx0, ly0, lx1, ly1, fill=sand_bg, outline="")
            cv.create_text(
                (lx0 + lx1) * 0.5,
                (ly0 + ly1) * 0.5,
                text="◀",
                fill=txt_muted if idx == 0 else sand_txt,
                font=(FONT_FAMILY, 9),
            )

            if rot != 0:
                cv.create_text(
                    x0 + _CARD_W * 0.5,
                    y0 + _CARD_H - 17,
                    text=f"{rot}°",
                    fill=border_sel,
                    font=(FONT_FAMILY, 9, "bold"),
                )

            nx0, ny0, nx1, ny1 = zones["right"]
            cv.create_rectangle(nx0, ny0, nx1, ny1, fill=sand_bg, outline="")
            cv.create_text(
                (nx0 + nx1) * 0.5,
                (ny0 + ny1) * 0.5,
                text="▶",
                fill=txt_muted if idx >= total - 1 else sand_txt,
                font=(FONT_FAMILY, 9),
            )

        self._update_worker_priority(vis_start, vis_end)

    def _update_worker_priority(self, vis_start: int, vis_end: int):
        if not self.grid_file_path or not self.pages_data:
            return
        total = len(self.pages_data)
        cols = max(1, self._last_cols)
        ahead_end = min(total, vis_end + cols * 3)
        behind_start = max(0, vis_start - cols * 2)

        ordered: list[int] = []
        seen: set[int] = set()
        for seq in (
            range(vis_start, vis_end),
            range(vis_end, ahead_end),
            range(vis_start - 1, behind_start - 1, -1),
        ):
            for idx in seq:
                orig = self.pages_data[idx]["orig_idx"]
                if orig not in seen and orig not in self._thumb_cache:
                    seen.add(orig)
                    ordered.append(orig)

        if ordered:
            self._ensure_thumb_worker()
            with self._worker_cv:
                self._worker_wanted_orig = ordered
                self._worker_cv.notify_all()
        elif self.is_loading_grid and not self._worker_first_batch_notified:
            self._worker_first_batch_notified = True
            self._mark_grid_load_finished()

    # ── Dosya Yükleme & Görünür-Öncelikli Arka Plan Küçük Resim İşçisi ──

    def load_pdf_from_path(self, path: str, password: str | None = None) -> bool:
        """Verilen PDF dosya yolunu doğrular ve sanallaştırılmış ızgarada anında açar."""
        if not path or not os.path.isfile(path) or self.is_loading_grid or self._is_busy_op:
            return False
        resolved_pw = password
        try:
            doc = pymupdf.open(path)
            try:
                if doc.needs_pass:
                    if resolved_pw is not None and doc.authenticate(resolved_pw):
                        pass
                    else:
                        pw = prompt_pdf_password(
                            self.window,
                            os.path.basename(path),
                            validator=lambda cand: bool(doc.authenticate(cand)),
                        )
                        if not pw:
                            return False
                        resolved_pw = pw
                count = doc.page_count
            finally:
                doc.close()
            self.grid_file_path = path
            self._grid_password = resolved_pw
            self.pages_data = [{"orig_idx": i, "rotation": 0, "selected": False} for i in range(count)]
            self.initial_pages_state = [dict(p) for p in self.pages_data]
            self._thumb_cache.clear()
            self._photo_cache.clear()
            self._drawn_card_photos.clear()
            self._sync_virtual_slots()
            filename = os.path.basename(path)
            self.grid_file_label.configure(text=f"{filename}  —  (Toplam {count} sayfa)", text_color=COLORS["text_main"])
            self._update_selection_counter()
            self.canvas.yview_moveto(0.0)
            self._start_async_grid_load()
            return True
        except EncryptedPDFError:
            messagebox.showwarning("Şifreli Dosya", "Bu PDF şifre korumalı olduğu için açılamadı.", parent=self.window)
            return False
        except Exception as e:
            messagebox.showerror("Hata", f"PDF açılamadı:\n{e}", parent=self.window)
            return False

    def select_grid_file(self):
        if self.is_loading_grid or self._is_busy_op:
            return
        path = filedialog.askopenfilename(title="Düzenlenecek PDF Dosyasını Seçin", filetypes=[("PDF Dosyaları", "*.pdf")], parent=self.window)
        if path:
            self.load_pdf_from_path(path)

    def _start_async_grid_load(self):
        self.set_status("Sayfalar hazırlanıyor...")
        self.is_loading_grid = True
        self._grid_load_gen += 1
        self._worker_first_batch_notified = False
        self._cancel_redraw_job()
        self._thumb_cache.clear()
        self._photo_cache.clear()
        self._drawn_card_photos.clear()
        self._sync_virtual_slots()

        with self._worker_cv:
            self._worker_wanted_orig = []
            self._worker_sent_orig.clear()
            self._worker_force_close_doc = True
            self._worker_cv.notify_all()

        if not self.pages_data:
            self._show_grid_empty_state("Bu PDF dosyasında sayfa bulunamadı.")
            self._mark_grid_load_finished()
            return

        self._empty_msg = "Hiç sayfa kalmadı."
        self._redraw_visible_cards(immediate=True)

    def _ensure_thumb_worker(self):
        gen = self._grid_load_gen
        if (
            self._worker_thread is not None
            and self._worker_thread.is_alive()
            and self._worker_thread_gen == gen
        ):
            return
        src_path = self.grid_file_path
        src_pw = self._grid_password
        if not src_path:
            return

        self.window.dispatcher.begin_work()

        def worker():
            doc = None
            first_sent = False
            try:
                while True:
                    batch_orig: list[int] = []
                    with self._worker_cv:
                        if gen != self._grid_load_gen:
                            return
                        if self._worker_force_close_doc and doc is not None:
                            try:
                                doc.close()
                            except Exception:
                                pass
                            doc = None
                            self._worker_force_close_doc = False

                        for cand in self._worker_wanted_orig:
                            if cand not in self._worker_sent_orig:
                                batch_orig.append(cand)
                                self._worker_sent_orig.add(cand)
                                if len(batch_orig) >= 6:
                                    break

                        if not batch_orig:
                            if not first_sent:
                                first_sent = True
                                self.window.dispatcher.post(self._on_worker_first_batch_done, gen)
                            # İstek yoksa kısa bekle; boşta 2.5 sn kalınca dosya tutamacını bırak
                            self._worker_cv.wait(timeout=_WORKER_IDLE_CLOSE_SEC)
                            if gen != self._grid_load_gen:
                                return
                            has_more = any(c not in self._worker_sent_orig for c in self._worker_wanted_orig)
                            if not has_more:
                                if doc is not None:
                                    try:
                                        doc.close()
                                    except Exception:
                                        pass
                                    doc = None
                                if self._worker_thread is threading.current_thread():
                                    self._worker_thread = None
                                return
                            continue

                    if doc is None:
                        doc = pymupdf.open(src_path)
                        if doc.needs_pass and src_pw:
                            doc.authenticate(src_pw)

                    rendered: dict[int, Image.Image] = {}
                    for orig_idx in batch_orig:
                        if gen != self._grid_load_gen:
                            return
                        if 0 <= orig_idx < doc.page_count:
                            rendered[orig_idx] = render_page_thumbnail_pil(
                                doc[orig_idx],
                                dpi=44,
                                max_size=_THUMB_MAX_SIZE,
                            )

                    if rendered:
                        self.window.dispatcher.post(self._on_worker_thumb_batch, gen, rendered, not first_sent)
                        first_sent = True
            except Exception as e:
                self.window.dispatcher.post(self._on_async_grid_error, gen, str(e))
            finally:
                if doc is not None:
                    try:
                        doc.close()
                    except Exception:
                        pass
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        self._worker_thread_gen = gen
        t = threading.Thread(target=worker, daemon=True)
        self._worker_thread = t
        t.start()

    def _on_worker_thumb_batch(self, gen: int, chunk: dict[int, Image.Image], is_first_visible: bool):
        if gen != self._grid_load_gen or not self.window.winfo_exists():
            return
        touches_visible = False
        for orig_idx, img in chunk.items():
            self._store_thumb_lru(orig_idx, img)
            if orig_idx in self._visible_orig_set:
                touches_visible = True
        if touches_visible:
            self._schedule_viewport_redraw()
        if is_first_visible and not self._worker_first_batch_notified:
            self._worker_first_batch_notified = True
            self._mark_grid_load_finished()

    def _on_worker_first_batch_done(self, gen: int):
        if gen != self._grid_load_gen or not self.window.winfo_exists():
            return
        if not self._worker_first_batch_notified:
            self._worker_first_batch_notified = True
            self._mark_grid_load_finished()

    def _mark_grid_load_finished(self):
        self.is_loading_grid = False
        self.set_status(
            f"✓ {len(self.pages_data)} sayfa hazır (sanallaştırılmış hızlı görünüm). Kaydırarak veya sayfa aralığı girerek düzenleyebilirsiniz."
        )

    def _on_async_grid_error(self, gen: int, err: str):
        if gen != self._grid_load_gen or not self.window.winfo_exists():
            return
        self.is_loading_grid = False
        self.set_status("Önizlemeler oluşturulamadı.")
        messagebox.showerror("Hata", f"Önizlemeler oluşturulamadı:\n{err}", parent=self.window)

    # ── Seçim, Aralık, Sıralama, Döndürme, Silme ──

    def _toggle_page_select(self, idx: int):
        if 0 <= idx < len(self.pages_data):
            self.pages_data[idx]["selected"] = not self.pages_data[idx]["selected"]
            self._redraw_visible_cards(immediate=True)
            self._update_selection_counter()

    def _update_selection_counter(self):
        sel_count = sum(1 for p in self.pages_data if p.get("selected", False))
        total = len(self.pages_data)
        self.btn_select_all.configure(text="Seçimi Kaldır" if total > 0 and sel_count == total else "Tümünü Seç")
        self.selection_counter_label.configure(text=f"({sel_count} sayfa seçildi)" if sel_count > 0 else "")

    def select_all_pages(self):
        if not self.pages_data:
            return
        for p in self.pages_data:
            p["selected"] = True
        self._redraw_visible_cards(immediate=True)
        self._update_selection_counter()
        self.set_status(f"Tüm sayfalar seçildi ({len(self.pages_data)} sayfa).")

    def deselect_all_pages(self):
        if not self.pages_data:
            return
        for p in self.pages_data:
            p["selected"] = False
        self._redraw_visible_cards(immediate=True)
        self._update_selection_counter()
        self.set_status("Sayfa seçimi temizlendi.")

    def toggle_select_all(self):
        if not self.pages_data:
            return
        if all(p.get("selected", False) for p in self.pages_data):
            self.deselect_all_pages()
        else:
            self.select_all_pages()

    def invert_selection(self):
        if not self.pages_data:
            return
        cnt = 0
        for p in self.pages_data:
            nv = not p.get("selected", False)
            p["selected"] = nv
            if nv:
                cnt += 1
        self._redraw_visible_cards(immediate=True)
        self._update_selection_counter()
        self.set_status(f"Seçim tersine çevrildi ({cnt} sayfa seçili).")

    def _on_ctrl_a_key(self, _event=None):
        if not self.window.winfo_exists() or self.window.tabview.get() != TAB_GRID_TITLE:
            return None
        focus_w = self.window.focus_get()
        if isinstance(focus_w, (tk.Entry, tk.Text)):
            return None
        if self.pages_data:
            self.select_all_pages()
            return "break"
        return None

    def _on_grid_escape_key(self, _event=None):
        if not self.window.winfo_exists() or self.window.tabview.get() != TAB_GRID_TITLE:
            return None
        focus_w = self.window.focus_get()
        if isinstance(focus_w, (tk.Entry, tk.Text)):
            return None
        if any(p.get("selected", False) for p in self.pages_data):
            self.deselect_all_pages()
            return "break"
        return None

    def _scroll_to_card_index(self, idx: int):
        total = len(self.pages_data)
        if total == 0 or not (0 <= idx < total):
            return
        try:
            cols, origin_x, _, total_h = self._compute_layout()
            _, y0, _, _ = self._card_rect(idx, cols, origin_x)
            y_frac = max(0.0, min(1.0, (y0 - _PAD_Y) / max(1, total_h)))
            self.canvas.yview_moveto(y_frac)
            self._redraw_visible_cards(immediate=True)
        except Exception:
            pass

    def select_page_range_from_entry(self, spec: str | None = None, *, replace_existing: bool = True) -> list[int]:
        if not self.pages_data:
            messagebox.showinfo("Bilgi", "Önce bir PDF dosyası yükleyin.", parent=self.window)
            return []
        raw_spec = (self.entry_page_range.get() if spec is None else spec).strip()
        if not raw_spec:
            messagebox.showinfo("Bilgi", "Lütfen '450-460' veya '1-3, 8' gibi bir sayfa aralığı girin.", parent=self.window)
            try:
                self.entry_page_range.focus_set()
            except Exception:
                pass
            return []
        total = len(self.pages_data)
        try:
            chosen = parse_page_range_spec(raw_spec, total)
        except ValueError as exc:
            messagebox.showwarning(
                "Geçersiz Sayfa Aralığı",
                f"{exc}\n\nÖrnek kullanım: 450-460 veya 1-5, 12, 20-25",
                parent=self.window,
            )
            return []
        if not chosen:
            messagebox.showwarning(
                "Aralık Dışı",
                f"Girilen aralıkta geçerli sayfa numarası bulunamadı (Mevcut aralık: 1–{total}).",
                parent=self.window,
            )
            return []

        chosen_set = set(chosen)
        for idx, p in enumerate(self.pages_data):
            p["selected"] = (idx in chosen_set) if replace_existing else (p.get("selected", False) or idx in chosen_set)
        self._update_selection_counter()
        self._scroll_to_card_index(chosen[0])
        self.set_status(f"✓ '{raw_spec}' aralığından {len(chosen)} sayfa seçildi.")
        return chosen

    def keep_only_selected_pages(self, *, silent_confirm: bool = False) -> bool:
        if self._is_busy_op or self.is_loading_grid or not self.pages_data:
            return False
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo(
                "Bilgi",
                "Lütfen önce kalmasını istediğiniz sayfaları işaretleyin veya 'Sayfa Aralığı' kutusundan seçin.",
                parent=self.window,
            )
            return False
        if len(selected_indices) >= len(self.pages_data):
            messagebox.showinfo("Bilgi", "Zaten tüm sayfalar seçili; çıkarılacak başka sayfa yok.", parent=self.window)
            return False
        drop_cnt = len(self.pages_data) - len(selected_indices)
        if not silent_confirm:
            ok = messagebox.askyesno(
                "Seçilenleri Bırak Onayı",
                f"Seçili {len(selected_indices)} sayfa korunup geri kalan {drop_cnt} sayfa listeden kaldırılsın mı?\n\n"
                "(İsterseniz kaynak dosyayı değiştirmeden 'Seçilenleri Ayır' ile ayrı PDF olarak da kaydedebilirsiniz.)",
                parent=self.window,
            )
            if not ok:
                return False

        self.pages_data = [self.pages_data[i] for i in selected_indices]
        self._sync_virtual_slots()
        self._prune_unused_caches()
        self.canvas.yview_moveto(0.0)
        self._redraw_visible_cards(immediate=True)
        self._update_selection_counter()
        self.set_status(f"✓ Seçilen {len(self.pages_data)} sayfa bırakıldı, {drop_cnt} sayfa listeden çıkarıldı.")
        return True

    def export_selected_pages_pdf(self, out_path: str | None = None, *, silent_done: bool = False):
        if self._is_busy_op or self.is_loading_grid:
            return
        if not self.grid_file_path or not self.pages_data:
            messagebox.showwarning("Uyarı", "Önce bir PDF dosyası yükleyin.", parent=self.window)
            return
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo(
                "Bilgi",
                "Lütfen önce ayrı PDF'e aktarmak istediğiniz sayfaları seçin (veya Sayfa Aralığı kutusunu kullanın).",
                parent=self.window,
            )
            return

        if out_path is None:
            base_name = os.path.splitext(os.path.basename(self.grid_file_path))[0]
            out_path = filedialog.asksaveasfilename(
                title="Seçilen Sayfaları Ayrı PDF Olarak Kaydet",
                defaultextension=".pdf",
                initialfile=f"{base_name}_secili_{len(selected_indices)}sayfa.pdf",
                filetypes=[("PDF Dosyaları", "*.pdf")],
                parent=self.window,
            )
        if not out_path:
            return
        if is_same_path(out_path, self.grid_file_path):
            messagebox.showerror(
                "Hata",
                "Kaynak dosyanın üzerine doğrudan kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.",
                parent=self.window,
            )
            return

        src_path = self.grid_file_path
        src_pw = self._grid_password
        snapshot_pages = [dict(self.pages_data[i]) for i in selected_indices]
        gen = self._grid_load_gen
        self._is_busy_op = True
        self.btn_export_selected.configure(state="disabled")
        self.save_grid_btn.configure(state="disabled")
        self.set_status(f"Seçili {len(snapshot_pages)} sayfa ayrı PDF olarak hazırlanıyor...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                save_arranged_pdf(src_path, out_path, snapshot_pages, password=src_pw)
                self.window.dispatcher.post(self._on_export_selected_done, gen, True, out_path, len(snapshot_pages), "", silent_done)
            except Exception as exc:
                self.window.dispatcher.post(self._on_export_selected_done, gen, False, out_path, len(snapshot_pages), str(exc), silent_done)
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_export_selected_done(self, gen: int, ok: bool, out_path: str, page_cnt: int, err_msg: str, silent_done: bool):
        if not self.window.winfo_exists() or gen != self._grid_load_gen:
            return
        self._is_busy_op = False
        self.btn_export_selected.configure(state="normal")
        self.save_grid_btn.configure(state="normal")
        if ok:
            self.set_status(f"✓ Seçilen {page_cnt} sayfa kaydedildi: {os.path.basename(out_path)}")
            if not silent_done:
                messagebox.showinfo(
                    "Başarılı",
                    f"Seçilen {page_cnt} sayfa ayrı PDF olarak kaydedildi!\n\nDosya:\n{out_path}",
                    parent=self.window,
                )
        else:
            self.set_status("Seçili sayfaları dışa aktarma başarısız.")
            if not silent_done:
                messagebox.showerror("Hata", f"Seçilen sayfalar kaydedilirken hata oluştu:\n{err_msg}", parent=self.window)

    def batch_rotate_selected(self):
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo("Bilgi", "Lütfen önce kutucukları işaretleyerek döndürmek istediğiniz sayfaları seçin.", parent=self.window)
            return
        for idx in selected_indices:
            self.pages_data[idx]["rotation"] = (self.pages_data[idx]["rotation"] + 90) % 360
        self._redraw_visible_cards(immediate=True)
        self.set_status(f"✓ Seçilen {len(selected_indices)} sayfa 90° döndürüldü.")

    def batch_delete_selected(self, *, silent_confirm: bool = False):
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo("Bilgi", "Lütfen önce kutucukları işaretleyerek silmek istediğiniz sayfaları seçin.", parent=self.window)
            return
        if len(selected_indices) >= len(self.pages_data):
            messagebox.showwarning("Uyarı", "Tüm sayfaları silemezsiniz. En az bir sayfa kalmalıdır.", parent=self.window)
            return
        if not silent_confirm and not messagebox.askyesno(
            "Toplu Silme Onayı",
            f"Seçilen {len(selected_indices)} adet sayfa silinsin mi?",
            parent=self.window,
        ):
            return
        for idx in reversed(selected_indices):
            del self.pages_data[idx]
        self._sync_virtual_slots()
        self._prune_unused_caches()
        self._redraw_visible_cards(immediate=True)
        self._update_selection_counter()
        self.set_status(f"✓ {len(selected_indices)} sayfa başarıyla silindi.")

    def rotate_page(self, idx: int):
        if 0 <= idx < len(self.pages_data):
            self._cancel_hover_timer()
            self.pages_data[idx]["rotation"] = (self.pages_data[idx]["rotation"] + 90) % 360
            self._redraw_visible_cards(immediate=True)

    def delete_single_page(self, idx: int):
        self._cancel_hover_timer()
        self._close_preview_popup()
        if len(self.pages_data) <= 1:
            messagebox.showwarning("Uyarı", "Son sayfayı silemezsiniz. En az bir sayfa kalmalıdır.", parent=self.window)
            return
        if 0 <= idx < len(self.pages_data):
            del self.pages_data[idx]
            self._sync_virtual_slots()
            self._prune_unused_caches()
            self._redraw_visible_cards(immediate=True)
            self._update_selection_counter()

    def move_page_left(self, idx: int):
        if idx <= 0 or idx >= len(self.pages_data):
            return
        self.pages_data[idx - 1], self.pages_data[idx] = self.pages_data[idx], self.pages_data[idx - 1]
        self._redraw_visible_cards(immediate=True)

    def move_page_right(self, idx: int):
        if idx < 0 or idx >= len(self.pages_data) - 1:
            return
        self.pages_data[idx + 1], self.pages_data[idx] = self.pages_data[idx], self.pages_data[idx + 1]
        self._redraw_visible_cards(immediate=True)

    def reverse_pages_order(self):
        if not self.pages_data:
            return
        self.pages_data.reverse()
        self._redraw_visible_cards(immediate=True)
        self.set_status("Sayfa sırası baştan sona tersine çevrildi.")

    # ── Büyük Önizleme Popup (2 sn hover) ──

    def _on_card_hover_enter(self, idx: int):
        self._cancel_hover_timer()
        self.hover_timer = self.window.after(2000, lambda i=idx: self._show_big_preview(i))

    def _on_card_hover_leave(self):
        self._hover_img_idx = None
        self._cancel_hover_timer()
        self._close_preview_popup()

    def _cancel_hover_timer(self):
        if self.hover_timer is not None:
            try:
                self.window.after_cancel(self.hover_timer)
            except Exception:
                pass
            self.hover_timer = None

    def _show_big_preview(self, idx: int):
        self.hover_timer = None
        if idx >= len(self.pages_data) or not self.window.winfo_exists():
            return
        if not self.grid_file_path or not self.pages_data:
            return
        p_info = self.pages_data[idx]
        self._close_preview_popup()

        try:
            with open_pdf_checked(self.grid_file_path, password=self._grid_password) as doc:
                pix = doc[p_info["orig_idx"]].get_pixmap(dpi=120)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            if p_info["rotation"] != 0:
                img = img.rotate(-p_info["rotation"], expand=True)
            img.thumbnail((450, 600))
            photo = ImageTk.PhotoImage(img)
        except Exception:
            return

        self.preview_popup = tk.Toplevel(self.window)
        self.preview_popup.title(f"Büyük Önizleme — Sayfa {idx + 1}")
        self.preview_popup.attributes("-topmost", True)
        self.preview_popup.configure(bg=COLORS["bg_card"])

        app_x = self.window.winfo_rootx()
        app_y = self.window.winfo_rooty()
        app_w = self.window.winfo_width()
        pop_w, pop_h = 480, 640
        pop_x = max(10, app_x + app_w - pop_w - 40)
        pop_y = app_y + 60
        self.preview_popup.geometry(f"{pop_w}x{pop_h}+{pop_x}+{pop_y}")

        lbl = tk.Label(self.preview_popup, image=photo, bg=COLORS["bg_card"])
        lbl.image = photo
        lbl.pack(expand=True, padx=10, pady=10)

    def _close_preview_popup(self):
        if self.preview_popup is not None:
            try:
                self.preview_popup.destroy()
            except Exception:
                pass
            self.preview_popup = None

    # ── Boş Sayfa Temizleme & Kaydetme ──

    def detect_and_delete_blank_pages(self):
        if self._is_busy_op or self.is_loading_grid:
            return
        if not self.grid_file_path or not self.pages_data:
            messagebox.showwarning("Uyarı", "Lütfen önce bir PDF dosyası seçin.", parent=self.window)
            return
        self._is_busy_op = True
        self.btn_auto_blank.configure(state="disabled")
        self.set_status("Boş sayfalar arka planda taranıyor...")
        src_path = self.grid_file_path
        src_pw = self._grid_password
        snapshot_pages = [dict(p) for p in self.pages_data]
        gen = self._grid_load_gen
        self.window.dispatcher.begin_work()

        def worker():
            try:
                blanks = detect_blank_pages(src_path, snapshot_pages, password=src_pw)
                self.window.dispatcher.post(self._on_blank_scan_done, gen, blanks, None)
            except Exception as exc:
                self.window.dispatcher.post(self._on_blank_scan_done, gen, [], str(exc))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_blank_scan_done(self, gen: int, blank_current_indices: list[int], err: str | None):
        if not self.window.winfo_exists() or gen != self._grid_load_gen:
            return
        self._is_busy_op = False
        self.btn_auto_blank.configure(state="normal")
        if err:
            self.set_status("Boş sayfa taraması başarısız oldu.")
            messagebox.showerror("Hata", f"Boş sayfalar taranırken hata oluştu:\n{err}", parent=self.window)
            return

        if not blank_current_indices:
            self.set_status("Hiç boş sayfa bulunamadı.")
            messagebox.showinfo("Sonuç", "Belgede tamamen boş veya beyaza yakın bir sayfa bulunamadı.", parent=self.window)
            return

        if len(blank_current_indices) >= len(self.pages_data):
            self.set_status("Tüm sayfalar boş göründüğü için işlem durduruldu.")
            messagebox.showwarning("Uyarı", "Belgedeki tüm sayfalar boş görünüyor. En az bir sayfa kalmalıdır.", parent=self.window)
            return

        pages_str = ", ".join(str(i + 1) for i in blank_current_indices)
        confirm = messagebox.askyesno(
            "Boş Sayfalar Bulundu",
            f"Toplam {len(blank_current_indices)} adet boş sayfa tespit edildi:\nSayfa No: {pages_str}\n\nBu sayfalar silinsin mi?",
            parent=self.window,
        )
        if confirm:
            for i in reversed(blank_current_indices):
                if 0 <= i < len(self.pages_data):
                    del self.pages_data[i]
            self._sync_virtual_slots()
            self._prune_unused_caches()
            self._redraw_visible_cards(immediate=True)
            self._update_selection_counter()
            messagebox.showinfo("Tamamlandı", f"{len(blank_current_indices)} adet boş sayfa temizlendi.", parent=self.window)
        else:
            self.set_status("Boş sayfa silme işlemi iptal edildi.")

    def save_arranged_pdf(self):
        if self._is_busy_op or self.is_loading_grid:
            return
        if not self.grid_file_path or not self.pages_data:
            messagebox.showwarning("Uyarı", "Kaydedilecek sayfa bulunamadı.", parent=self.window)
            return
        base_name = os.path.splitext(os.path.basename(self.grid_file_path))[0]
        out_path = filedialog.asksaveasfilename(
            title="Düzenlenmiş PDF'i Kaydet",
            defaultextension=".pdf",
            initialfile=f"{base_name}_duzenlenmis.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
            parent=self.window,
        )
        if not out_path:
            return
        if is_same_path(out_path, self.grid_file_path):
            messagebox.showerror(
                "Hata",
                "Kaynak dosyanın üzerine doğrudan kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.",
                parent=self.window,
            )
            return

        src_path = self.grid_file_path
        src_pw = self._grid_password
        snapshot_pages = [dict(p) for p in self.pages_data]
        gen = self._grid_load_gen
        self._is_busy_op = True
        self.save_grid_btn.configure(state="disabled")
        self.btn_export_selected.configure(state="disabled")
        self.set_status("Yeni PDF oluşturuluyor, lütfen bekleyin...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                save_arranged_pdf(src_path, out_path, snapshot_pages, password=src_pw)
                self.window.dispatcher.post(self._on_save_arranged_done, gen, True, out_path, snapshot_pages, "")
            except Exception as exc:
                self.window.dispatcher.post(self._on_save_arranged_done, gen, False, out_path, snapshot_pages, str(exc))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_save_arranged_done(self, gen: int, ok: bool, out_path: str, saved_snapshot: list[dict], err_msg: str):
        if not self.window.winfo_exists() or gen != self._grid_load_gen:
            return
        self._is_busy_op = False
        self.save_grid_btn.configure(state="normal")
        self.btn_export_selected.configure(state="normal")
        if ok:
            self.initial_pages_state = [dict(p) for p in saved_snapshot]
            self.set_status(f"✓ Başarıyla kaydedildi: {os.path.basename(out_path)}")
            messagebox.showinfo("Başarılı", f"Düzenlenmiş PDF başarıyla kaydedildi!\n\nDosya:\n{out_path}", parent=self.window)
        else:
            self.set_status("Kaydetme sırasında hata oluştu.")
            messagebox.showerror("Hata", f"PDF kaydedilirken hata oluştu:\n{err_msg}", parent=self.window)
