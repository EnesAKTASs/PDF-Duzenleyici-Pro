"""Sekme 1: Görsel Sayfa Düzenleme (sıralama, döndürme, silme, boş sayfa temizleme)."""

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


class GridArrangeTab:
    """Görsel sayfa ızgarası ile sayfa sıralama, döndürme ve silme sekmesi."""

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

        self._thumb_cache: dict[int, Image.Image] = {}
        self._photo_cache: dict[tuple[int, int], ImageTk.PhotoImage] = {}
        self._card_widgets: list[dict] = []
        self._card_pool: list[dict] = []
        self._resize_job: str | None = None
        self._card_batch_job: str | None = None
        self._is_busy_op: bool = False
        self._wheel_accum: float = 0.0
        self._empty_state_lbl: tk.Label | None = None
        self._shared_tip_win: tk.Toplevel | None = None
        self._shared_tip_job: str | None = None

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

        self.canvas = tk.Canvas(container_frame, bg=COLORS["bg_surface"], bd=0, highlightthickness=0, relief="flat")
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=6)

        self.v_scrollbar = ttk.Scrollbar(container_frame, orient="vertical", command=self.canvas.yview)
        self.v_scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 6), pady=6)
        self.canvas.configure(yscrollcommand=self.v_scrollbar.set)

        self.grid_inner_frame = tk.Frame(self.canvas, bg=COLORS["bg_surface"])
        self.canvas_window_id = self.canvas.create_window((0, 0), window=self.grid_inner_frame, anchor="nw")

        self.grid_inner_frame.bind("<Configure>", self._on_inner_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        # Yalnızca araçlar penceresi içinde fare tekerleğini dinle (ana okuyucuya karışmaz)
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

        self._show_grid_empty_state("Henüz bir PDF seçilmedi.\nYukarıdaki 'PDF Dosyası Seç' butonunu kullanın.")

    def has_unsaved_changes(self) -> bool:
        if not self.grid_file_path or not self.pages_data:
            return False
        if len(self.pages_data) != len(self.initial_pages_state):
            return True
        return any(
            p1["orig_idx"] != p2["orig_idx"] or p1["rotation"] != p2["rotation"]
            for p1, p2 in zip(self.pages_data, self.initial_pages_state)
        )

    def _cancel_card_batch(self):
        if self._card_batch_job is not None:
            try:
                self.window.after_cancel(self._card_batch_job)
            except Exception:
                pass
            self._card_batch_job = None

    def _prune_unused_caches(self):
        alive_orig = {p["orig_idx"] for p in self.pages_data}
        for k in [k for k in self._thumb_cache if k not in alive_orig]:
            self._thumb_cache.pop(k, None)
        for k in [k for k in self._photo_cache if k[0] not in alive_orig]:
            self._photo_cache.pop(k, None)

    def reset_workspace(self):
        self._grid_load_gen += 1
        self.is_loading_grid = False
        self._is_busy_op = False
        self._cancel_card_batch()
        self._cancel_hover_timer()
        self._close_preview_popup()
        self.grid_file_path = None
        self._grid_password = None
        self.pages_data.clear()
        self.initial_pages_state.clear()
        self._thumb_cache.clear()
        self._photo_cache.clear()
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

    def _bind_card_tip(self, widget, text: str):
        widget.bind("<Enter>", lambda _e, w=widget, t=text: self._schedule_card_tip(w, t), add="+")
        widget.bind("<Leave>", lambda _e: self._hide_card_tip(), add="+")
        widget.bind("<ButtonPress>", lambda _e: self._hide_card_tip(), add="+")

    def _schedule_card_tip(self, widget, text: str):
        self._hide_card_tip()
        try:
            self._shared_tip_job = self.window.after(420, lambda w=widget, t=text: self._show_card_tip(w, t))
        except Exception:
            self._shared_tip_job = None

    def _show_card_tip(self, widget, text: str):
        self._shared_tip_job = None
        try:
            if not self.window.winfo_exists() or not widget.winfo_exists() or not widget.winfo_viewable():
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
            x = widget.winfo_rootx() + 8
            y = widget.winfo_rooty() + widget.winfo_height() + 5
            tw.wm_geometry(f"+{max(4, x)}+{max(4, y)}")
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
        """Pencere gizlenirken (withdraw) geçici önizleme ve ipucu pencerelerini anında kapatır."""
        self._cancel_hover_timer()
        self._close_preview_popup()
        self._hide_card_tip()

    def cleanup(self, *, for_destroy: bool = False):
        self._grid_load_gen += 1
        self._cancel_card_batch()
        self._cancel_hover_timer()
        self._close_preview_popup()
        self._hide_card_tip()
        if self._resize_job is not None:
            try:
                self.window.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        if for_destroy:
            try:
                self.grid_inner_frame.unbind("<Configure>")
                self.canvas.unbind("<Configure>")
            except Exception:
                pass

    def _on_inner_frame_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfig(self.canvas_window_id, width=event.width)
        if not self.pages_data or self.is_loading_grid:
            return
        if self._resize_job is not None:
            self.window.after_cancel(self._resize_job)
        self._resize_job = self.window.after(120, lambda w=event.width: self._apply_grid_resize(w))

    def _apply_grid_resize(self, width: int):
        self._resize_job = None
        cols = max(2, width // 210)
        if cols != self._last_cols:
            self._last_cols = cols
            self._render_grid_cards()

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
        except Exception:
            pass

    def _park_card_to_pool(self, card_ref: dict):
        try:
            card_ref["card_frame"].grid_forget()
            card_ref["img_label"].configure(image="")
            card_ref["img_label"].image = None
        except Exception:
            return
        card_ref["grid_rc"] = None
        self._card_pool.append(card_ref)

    def _clear_all_card_widgets_fast(self):
        self._hide_card_tip()
        if self._empty_state_lbl is not None:
            try:
                self._empty_state_lbl.destroy()
            except Exception:
                pass
            self._empty_state_lbl = None
        if not self._card_widgets:
            return
        try:
            self.grid_inner_frame.unbind("<Configure>")
        except Exception:
            pass
        try:
            for ref in reversed(self._card_widgets):
                self._park_card_to_pool(ref)
            self._card_widgets.clear()
        finally:
            try:
                self.grid_inner_frame.bind("<Configure>", self._on_inner_frame_configure)
            except Exception:
                pass

    def _show_grid_empty_state(self, msg: str):
        self._clear_all_card_widgets_fast()
        self.grid_inner_frame.grid_columnconfigure(0, weight=1)
        lbl = tk.Label(
            self.grid_inner_frame,
            text=msg,
            font=(FONT_FAMILY, 12),
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
        )
        lbl.grid(row=0, column=0, columnspan=max(1, self._last_cols), pady=100)
        self._empty_state_lbl = lbl
        self._on_inner_frame_configure()

    def load_pdf_from_path(self, path: str, password: str | None = None) -> bool:
        """Verilen PDF dosya yolunu doğrular ve sayfa düzenleme ızgarasında asenkron olarak açar."""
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
            filename = os.path.basename(path)
            self.grid_file_label.configure(text=f"{filename}  —  (Toplam {count} sayfa)", text_color=COLORS["text_main"])
            self._update_selection_counter()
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
        gen = self._grid_load_gen
        src_path = self.grid_file_path
        src_pw = self._grid_password
        page_count = len(self.pages_data)

        self._cancel_card_batch()
        self._thumb_cache.clear()
        self._photo_cache.clear()
        self._show_grid_empty_state("Sayfalar yükleniyor...")
        self.window.dispatcher.begin_work()

        def loader():
            try:
                first_batch_n = 24
                next_batch_n = 40
                chunk: dict[int, Image.Image] = {}
                is_first = True
                with pymupdf.open(src_path) as doc:
                    if doc.needs_pass and src_pw:
                        doc.authenticate(src_pw)
                    if page_count == 0:
                        self.window.dispatcher.post(self._on_async_grid_chunk, gen, {}, True, True)
                        return
                    for i in range(page_count):
                        if gen != self._grid_load_gen:
                            return
                        chunk[i] = render_page_thumbnail_pil(doc[i], dpi=44, max_size=(156, 156))
                        target_n = first_batch_n if is_first else next_batch_n
                        is_last_page = (i + 1) >= page_count
                        if len(chunk) >= target_n or is_last_page:
                            self.window.dispatcher.post(
                                self._on_async_grid_chunk,
                                gen,
                                chunk,
                                is_first,
                                is_last_page,
                            )
                            chunk = {}
                            is_first = False
            except Exception as e:
                err = str(e)
                self.window.dispatcher.post(self._on_async_grid_error, gen, err)
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=loader, daemon=True).start()

    def _on_async_grid_chunk(
        self,
        gen: int,
        chunk_thumbs: dict[int, Image.Image],
        is_first: bool,
        is_final: bool,
    ):
        if gen != self._grid_load_gen or not self.window.winfo_exists():
            return
        self._thumb_cache.update(chunk_thumbs)

        if is_first:
            if self._empty_state_lbl is not None:
                try:
                    self._empty_state_lbl.destroy()
                except Exception:
                    pass
                self._empty_state_lbl = None
            cols = self._last_cols
            for c in range(max(cols, self._rendered_cols)):
                self.grid_inner_frame.grid_columnconfigure(c, weight=1 if c < cols else 0)
            self._rendered_cols = cols

        ready_upto = min(len(self.pages_data), len(self._thumb_cache))
        cur_built = len(self._card_widgets)
        cols = self._last_cols
        if ready_upto > cur_built:
            try:
                self.grid_inner_frame.unbind("<Configure>")
            except Exception:
                pass
            try:
                for idx in range(cur_built, ready_upto):
                    self._build_single_card(idx, self.pages_data[idx], cols)
            finally:
                try:
                    self.grid_inner_frame.bind("<Configure>", self._on_inner_frame_configure)
                except Exception:
                    pass
            self._on_inner_frame_configure()

        if is_final:
            # Eksik kalan kart varsa tamamla ve yükleme bayrağını kapat
            if len(self._card_widgets) < len(self.pages_data):
                self._render_grid_cards(on_complete=self._mark_grid_load_finished)
            else:
                self._mark_grid_load_finished()
        else:
            self.set_status(f"Sayfalar yükleniyor... ({len(self._card_widgets)} / {len(self.pages_data)})")

    def _mark_grid_load_finished(self):
        self.is_loading_grid = False
        self.set_status(
            f"✓ {len(self.pages_data)} sayfa hazır. Farenin tekerleğiyle kaydırabilir veya kutucuklarla toplu seçim yapabilirsiniz."
        )

    def _on_async_grid_error(self, gen: int, err: str):
        if gen != self._grid_load_gen or not self.window.winfo_exists():
            return
        self.is_loading_grid = False
        self.set_status("Önizlemeler oluşturulamadı.")
        messagebox.showerror("Hata", f"Önizlemeler oluşturulamadı:\n{err}")

    def _get_photo_image(self, orig_idx: int, rotation: int) -> ImageTk.PhotoImage:
        cache_key = (orig_idx, rotation)
        cached = self._photo_cache.get(cache_key)
        if cached is not None:
            return cached
        base_img = self._thumb_cache.get(orig_idx)
        if base_img is None:
            with open_pdf_checked(self.grid_file_path, password=self._grid_password) as doc:
                base_img = render_page_thumbnail_pil(doc[orig_idx], dpi=50, max_size=(160, 160))
            self._thumb_cache[orig_idx] = base_img
        rot_img = base_img.rotate(-rotation, expand=True) if rotation != 0 else base_img
        photo = ImageTk.PhotoImage(rot_img)
        self._photo_cache[cache_key] = photo
        return photo

    def _sync_card_at(self, idx: int):
        """Kart widget'larını yok etmeden yalnızca değişen veriyi yerinde günceller."""
        if idx >= len(self._card_widgets) or idx >= len(self.pages_data):
            return
        p_info = self.pages_data[idx]
        card_ref = self._card_widgets[idx]
        is_sel = p_info.get("selected", False)
        border_c = COLORS["peach_accent"] if is_sel else COLORS["border"]
        bd_width = 2 if is_sel else 1

        card_ref["card_frame"].configure(highlightbackground=border_c, highlightcolor=border_c, highlightthickness=bd_width)
        card_ref["chk_btn"].configure(text="☑" if is_sel else "☐", fg=COLORS["peach_accent"] if is_sel else COLORS["text_muted"])
        card_ref["lbl_no"].configure(text=f"S. {idx + 1}")
        card_ref["lbl_rot"].configure(text=f"{p_info['rotation']}°" if p_info["rotation"] != 0 else "")

        photo = self._get_photo_image(p_info["orig_idx"], p_info["rotation"])
        card_ref["img_label"].configure(image=photo)
        card_ref["img_label"].image = photo

    def _toggle_page_select(self, idx: int):
        self.pages_data[idx]["selected"] = not self.pages_data[idx]["selected"]
        self._sync_card_at(idx)
        self._update_selection_counter()

    def _update_selection_counter(self):
        sel_count = sum(1 for p in self.pages_data if p.get("selected", False))
        total = len(self.pages_data)
        self.btn_select_all.configure(text="Seçimi Kaldır" if total > 0 and sel_count == total else "Tümünü Seç")
        self.selection_counter_label.configure(text=f"({sel_count} sayfa seçildi)" if sel_count > 0 else "")

    def select_all_pages(self):
        if not self.pages_data:
            return
        for idx, p in enumerate(self.pages_data):
            p["selected"] = True
            self._sync_card_at(idx)
        self._update_selection_counter()
        self.set_status(f"Tüm sayfalar seçildi ({len(self.pages_data)} sayfa).")

    def deselect_all_pages(self):
        if not self.pages_data:
            return
        for idx, p in enumerate(self.pages_data):
            p["selected"] = False
            self._sync_card_at(idx)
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
        for idx, p in enumerate(self.pages_data):
            p["selected"] = not p.get("selected", False)
            self._sync_card_at(idx)
        self._update_selection_counter()
        cnt = sum(1 for p in self.pages_data if p.get("selected", False))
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
        if not self._card_widgets or not (0 <= idx < len(self._card_widgets)):
            return
        try:
            self.window.update_idletasks()
            bbox = self.canvas.bbox("all")
            if not bbox:
                return
            total_h = max(1, bbox[3] - bbox[1])
            card_f = self._card_widgets[idx].get("card_frame")
            if card_f is not None and card_f.winfo_exists():
                y_frac = max(0.0, min(1.0, (card_f.winfo_y() - 12) / total_h))
                self.canvas.yview_moveto(y_frac)
        except Exception:
            pass

    def select_page_range_from_entry(self, spec: str | None = None, *, replace_existing: bool = True) -> list[int]:
        if not self.pages_data:
            messagebox.showinfo("Bilgi", "Önce bir PDF dosyası yükleyin.")
            return []
        raw_spec = (self.entry_page_range.get() if spec is None else spec).strip()
        if not raw_spec:
            messagebox.showinfo("Bilgi", "Lütfen '450-460' veya '1-3, 8' gibi bir sayfa aralığı girin.")
            try:
                self.entry_page_range.focus_set()
            except Exception:
                pass
            return []
        total = len(self.pages_data)
        try:
            chosen = parse_page_range_spec(raw_spec, total)
        except ValueError as exc:
            messagebox.showwarning("Geçersiz Sayfa Aralığı", f"{exc}\n\nÖrnek kullanım: 450-460 veya 1-5, 12, 20-25")
            return []
        if not chosen:
            messagebox.showwarning("Aralık Dışı", f"Girilen aralıkta geçerli sayfa numarası bulunamadı (Mevcut aralık: 1–{total}).")
            return []

        chosen_set = set(chosen)
        for idx, p in enumerate(self.pages_data):
            p["selected"] = (idx in chosen_set) if replace_existing else (p.get("selected", False) or idx in chosen_set)
            self._sync_card_at(idx)
        self._update_selection_counter()
        self._scroll_to_card_index(chosen[0])
        self.set_status(f"✓ '{raw_spec}' aralığından {len(chosen)} sayfa seçildi.")
        return chosen

    def keep_only_selected_pages(self, *, silent_confirm: bool = False) -> bool:
        if self._is_busy_op or self.is_loading_grid:
            return False
        if not self.pages_data:
            return False
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo(
                "Bilgi",
                "Lütfen önce kalmasını istediğiniz sayfaları işaretleyin veya 'Sayfa Aralığı' kutusundan seçin.",
            )
            return False
        if len(selected_indices) >= len(self.pages_data):
            messagebox.showinfo("Bilgi", "Zaten tüm sayfalar seçili; çıkarılacak başka sayfa yok.")
            return False
        drop_cnt = len(self.pages_data) - len(selected_indices)
        if not silent_confirm:
            ok = messagebox.askyesno(
                "Seçilenleri Bırak Onayı",
                f"Seçili {len(selected_indices)} sayfa korunup geri kalan {drop_cnt} sayfa listeden kaldırılsın mı?\n\n"
                "(İsterseniz kaynak dosyayı değiştirmeden 'Seçilenleri Ayır' ile ayrı PDF olarak da kaydedebilirsiniz.)",
            )
            if not ok:
                return False

        self.pages_data = [self.pages_data[i] for i in selected_indices]
        self._prune_unused_caches()
        self._render_grid_cards()
        self._update_selection_counter()
        self.set_status(f"✓ Seçilen {len(self.pages_data)} sayfa bırakıldı, {drop_cnt} sayfa listeden çıkarıldı.")
        return True

    def export_selected_pages_pdf(self, out_path: str | None = None, *, silent_done: bool = False):
        if self._is_busy_op or self.is_loading_grid:
            return
        if not self.grid_file_path or not self.pages_data:
            messagebox.showwarning("Uyarı", "Önce bir PDF dosyası yükleyin.")
            return
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo(
                "Bilgi",
                "Lütfen önce ayrı PDF'e aktarmak istediğiniz sayfaları seçin (veya Sayfa Aralığı kutusunu kullanın).",
            )
            return

        if out_path is None:
            base_name = os.path.splitext(os.path.basename(self.grid_file_path))[0]
            out_path = filedialog.asksaveasfilename(
                title="Seçilen Sayfaları Ayrı PDF Olarak Kaydet",
                defaultextension=".pdf",
                initialfile=f"{base_name}_secili_{len(selected_indices)}sayfa.pdf",
                filetypes=[("PDF Dosyaları", "*.pdf")],
            )
        if not out_path:
            return
        if is_same_path(out_path, self.grid_file_path):
            messagebox.showerror("Hata", "Kaynak dosyanın üzerine doğrudan kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.")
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
                messagebox.showinfo("Başarılı", f"Seçilen {page_cnt} sayfa ayrı PDF olarak kaydedildi!\n\nDosya:\n{out_path}")
        else:
            self.set_status("Seçili sayfaları dışa aktarma başarısız.")
            if not silent_done:
                messagebox.showerror("Hata", f"Seçilen sayfalar kaydedilirken hata oluştu:\n{err_msg}")

    def batch_rotate_selected(self):
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo("Bilgi", "Lütfen önce kutucukları işaretleyerek döndürmek istediğiniz sayfaları seçin.")
            return
        for idx in selected_indices:
            self.rotate_page(idx)
        self.set_status(f"✓ Seçilen {len(selected_indices)} sayfa 90° döndürüldü.")

    def batch_delete_selected(self, *, silent_confirm: bool = False):
        selected_indices = [i for i, p in enumerate(self.pages_data) if p.get("selected", False)]
        if not selected_indices:
            messagebox.showinfo("Bilgi", "Lütfen önce kutucukları işaretleyerek silmek istediğiniz sayfaları seçin.")
            return
        if len(selected_indices) >= len(self.pages_data):
            messagebox.showwarning("Uyarı", "Tüm sayfaları silemezsiniz. En az bir sayfa kalmalıdır.")
            return
        if not silent_confirm and not messagebox.askyesno("Toplu Silme Onayı", f"Seçilen {len(selected_indices)} adet sayfa silinsin mi?"):
            return
        for idx in reversed(selected_indices):
            del self.pages_data[idx]
        self._prune_unused_caches()
        self._render_grid_cards()
        self._update_selection_counter()
        self.set_status(f"✓ {len(selected_indices)} sayfa başarıyla silindi.")

    def _build_single_card(self, current_idx: int, p_info: dict, cols: int):
        r = current_idx // cols
        c = current_idx % cols
        if self._card_pool:
            card_ref = self._card_pool.pop()
            card_ref["idx"] = current_idx
            card_ref["grid_rc"] = (r, c)
            card_ref["card_frame"].grid(row=r, column=c, padx=8, pady=8, sticky="nsew")
            self._card_widgets.append(card_ref)
            self._sync_card_at(current_idx)
            return

        is_sel = p_info.get("selected", False)
        border_c = COLORS["peach_accent"] if is_sel else COLORS["border"]
        bd_width = 2 if is_sel else 1
        card_ref: dict = {"idx": current_idx, "grid_rc": (r, c)}

        card = tk.Frame(
            self.grid_inner_frame,
            bg=COLORS["bg_card"],
            bd=0,
            relief="flat",
            highlightbackground=border_c,
            highlightcolor=border_c,
            highlightthickness=bd_width,
        )
        card.grid(row=r, column=c, padx=8, pady=8, sticky="nsew")

        top_bar = tk.Frame(card, bg=COLORS["bg_card"], height=28)
        top_bar.pack(fill="x", padx=6, pady=(4, 2))

        btn_chk = tk.Button(
            top_bar,
            text="☑" if is_sel else "☐",
            font=(FONT_FAMILY, 12, "bold"),
            bg=COLORS["bg_card"],
            activebackground=COLORS["bg_card"],
            fg=COLORS["peach_accent"] if is_sel else COLORS["text_muted"],
            bd=0,
            padx=2,
            pady=0,
            cursor="hand2",
            command=lambda ref=card_ref: self._toggle_page_select(ref["idx"]),
        )
        btn_chk.pack(side="left")
        self._bind_card_tip(btn_chk, "Bu sayfayı toplu işlem için seç / kaldır")

        btn_rot = tk.Button(
            top_bar,
            text="🔄",
            font=(FONT_FAMILY, 9),
            bg=COLORS["sand_bg"],
            activebackground=COLORS["sand_hover"],
            fg=COLORS["sand_text"],
            bd=0,
            padx=4,
            pady=1,
            cursor="hand2",
            command=lambda ref=card_ref: self.rotate_page(ref["idx"]),
        )
        btn_rot.pack(side="left", padx=(3, 0))
        self._bind_card_tip(btn_rot, "90° Sağa Döndür")

        lbl_no = tk.Label(
            top_bar,
            text=f"S. {current_idx + 1}",
            font=(FONT_FAMILY, 10, "bold"),
            bg=COLORS["bg_card"],
            fg=COLORS["text_main"],
        )
        lbl_no.pack(side="left", expand=True)

        btn_del = tk.Button(
            top_bar,
            text="✕",
            font=(FONT_FAMILY, 10, "bold"),
            bg=COLORS["rose_bg"],
            activebackground=COLORS["rose_hover"],
            fg=COLORS["rose_text"],
            bd=0,
            padx=4,
            pady=0,
            cursor="hand2",
            command=lambda ref=card_ref: self.delete_single_page(ref["idx"]),
        )
        btn_del.pack(side="right")
        self._bind_card_tip(btn_del, "Bu Sayfayı Sil")

        photo = self._get_photo_image(p_info["orig_idx"], p_info["rotation"])
        img_label = tk.Label(card, image=photo, bg=COLORS["bg_card"], cursor="hand2")
        img_label.image = photo
        img_label.pack(expand=True, padx=6, pady=4)

        img_label.bind("<Button-1>", lambda _e, ref=card_ref: self._toggle_page_select(ref["idx"]))
        img_label.bind("<Enter>", lambda _e, ref=card_ref: self._on_card_hover_enter(ref["idx"]))
        img_label.bind("<Leave>", lambda _e: self._on_card_hover_leave())

        nav_bar = tk.Frame(card, bg=COLORS["bg_card"])
        nav_bar.pack(fill="x", padx=6, pady=(0, 6))

        btn_left = tk.Button(
            nav_bar,
            text="◀",
            font=(FONT_FAMILY, 9),
            bg=COLORS["sand_bg"],
            activebackground=COLORS["sand_hover"],
            fg=COLORS["sand_text"],
            bd=0,
            padx=8,
            pady=1,
            cursor="hand2",
            command=lambda ref=card_ref: self.move_page_left(ref["idx"]),
        )
        btn_left.pack(side="left")
        self._bind_card_tip(btn_left, "Sola / Başa Kaydır")

        rot_str = f"{p_info['rotation']}°" if p_info["rotation"] != 0 else ""
        lbl_rot = tk.Label(
            nav_bar,
            text=rot_str,
            font=(FONT_FAMILY, 9),
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
        )
        lbl_rot.pack(side="left", expand=True)

        btn_right = tk.Button(
            nav_bar,
            text="▶",
            font=(FONT_FAMILY, 9),
            bg=COLORS["sand_bg"],
            activebackground=COLORS["sand_hover"],
            fg=COLORS["sand_text"],
            bd=0,
            padx=8,
            pady=1,
            cursor="hand2",
            command=lambda ref=card_ref: self.move_page_right(ref["idx"]),
        )
        btn_right.pack(side="right")
        self._bind_card_tip(btn_right, "Sağa / Sona Kaydır")

        card_ref.update({
            "card_frame": card,
            "chk_btn": btn_chk,
            "img_label": img_label,
            "lbl_no": lbl_no,
            "lbl_rot": lbl_rot,
        })
        self._card_widgets.append(card_ref)

    def _render_grid_cards(self, on_complete=None):
        """Mevcut kart widget'larını yıkmadan yerinde günceller; yalnızca fark kadar kart ekler veya kırpar."""
        self._cancel_card_batch()
        self._hide_card_tip()
        if not self.pages_data:
            self._show_grid_empty_state("Hiç sayfa kalmadı.")
            if on_complete is not None:
                on_complete()
            return

        if self._empty_state_lbl is not None:
            try:
                self._empty_state_lbl.destroy()
            except Exception:
                pass
            self._empty_state_lbl = None

        cols = self._last_cols
        for c in range(max(cols, self._rendered_cols)):
            self.grid_inner_frame.grid_columnconfigure(c, weight=1 if c < cols else 0)
        self._rendered_cols = cols

        total = len(self.pages_data)
        existing_n = len(self._card_widgets)

        # 1) Fazla kartları <Configure> veya O(N²) destroy tetiklemeden kart havuzuna (pool) park et
        if existing_n > total:
            try:
                self.grid_inner_frame.unbind("<Configure>")
            except Exception:
                pass
            try:
                for extra in reversed(self._card_widgets[total:]):
                    self._park_card_to_pool(extra)
                del self._card_widgets[total:]
            finally:
                try:
                    self.grid_inner_frame.bind("<Configure>", self._on_inner_frame_configure)
                except Exception:
                    pass
            existing_n = total

        # 2) Hayatta kalan kartları 0 widget oluşturmayla yerinde güncelle
        for idx in range(existing_n):
            ref = self._card_widgets[idx]
            ref["idx"] = idx
            rc = (idx // cols, idx % cols)
            if ref.get("grid_rc") != rc:
                ref["card_frame"].grid(row=rc[0], column=rc[1], padx=8, pady=8, sticky="nsew")
                ref["grid_rc"] = rc
            self._sync_card_at(idx)

        if existing_n >= total:
            self._on_inner_frame_configure()
            if on_complete is not None:
                on_complete()
            return

        # 3) Yalnızca eksik yeni kartları dilimleyerek oluştur
        batch_size = 36

        def _render_slice(start_idx: int):
            self._card_batch_job = None
            if not self.window.winfo_exists():
                return
            end_idx = min(len(self.pages_data), start_idx + batch_size)
            try:
                self.grid_inner_frame.unbind("<Configure>")
            except Exception:
                pass
            try:
                for current_idx in range(start_idx, end_idx):
                    if current_idx < len(self.pages_data):
                        self._build_single_card(current_idx, self.pages_data[current_idx], cols)
            finally:
                try:
                    self.grid_inner_frame.bind("<Configure>", self._on_inner_frame_configure)
                except Exception:
                    pass
            self._on_inner_frame_configure()
            if end_idx < len(self.pages_data):
                self._card_batch_job = self.window.after(6, lambda nxt=end_idx: _render_slice(nxt))
            elif on_complete is not None:
                on_complete()

        _render_slice(existing_n)

    def rotate_page(self, idx: int):
        self._cancel_hover_timer()
        self.pages_data[idx]["rotation"] = (self.pages_data[idx]["rotation"] + 90) % 360
        self._sync_card_at(idx)

    def delete_single_page(self, idx: int):
        self._cancel_hover_timer()
        self._close_preview_popup()
        if len(self.pages_data) <= 1:
            messagebox.showwarning("Uyarı", "Son sayfayı silemezsiniz. En az bir sayfa kalmalıdır.")
            return
        del self.pages_data[idx]
        self._prune_unused_caches()
        self._render_grid_cards()
        self._update_selection_counter()

    def move_page_left(self, idx: int):
        if idx <= 0:
            return
        self.pages_data[idx - 1], self.pages_data[idx] = self.pages_data[idx], self.pages_data[idx - 1]
        self._sync_card_at(idx - 1)
        self._sync_card_at(idx)

    def move_page_right(self, idx: int):
        if idx >= len(self.pages_data) - 1:
            return
        self.pages_data[idx + 1], self.pages_data[idx] = self.pages_data[idx], self.pages_data[idx + 1]
        self._sync_card_at(idx)
        self._sync_card_at(idx + 1)

    def reverse_pages_order(self):
        if not self.pages_data:
            return
        self.pages_data.reverse()
        if len(self._card_widgets) == len(self.pages_data):
            for idx in range(len(self.pages_data)):
                self._sync_card_at(idx)
        else:
            self._render_grid_cards()
        self.set_status("Sayfa sırası baştan sona tersine çevrildi.")

    def _on_card_hover_enter(self, idx: int):
        self._cancel_hover_timer()
        self.hover_timer = self.window.after(2000, lambda: self._show_big_preview(idx))

    def _on_card_hover_leave(self):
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

    def detect_and_delete_blank_pages(self):
        if self._is_busy_op or self.is_loading_grid:
            return
        if not self.grid_file_path or not self.pages_data:
            messagebox.showwarning("Uyarı", "Lütfen önce bir PDF dosyası seçin.")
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
            messagebox.showerror("Hata", f"Boş sayfalar taranırken hata oluştu:\n{err}")
            return

        if not blank_current_indices:
            self.set_status("Hiç boş sayfa bulunamadı.")
            messagebox.showinfo("Sonuç", "Belgede tamamen boş veya beyaza yakın bir sayfa bulunamadı.")
            return

        if len(blank_current_indices) >= len(self.pages_data):
            self.set_status("Tüm sayfalar boş göründüğü için işlem durduruldu.")
            messagebox.showwarning("Uyarı", "Belgedeki tüm sayfalar boş görünüyor. En az bir sayfa kalmalıdır.")
            return

        pages_str = ", ".join(str(i + 1) for i in blank_current_indices)
        confirm = messagebox.askyesno(
            "Boş Sayfalar Bulundu",
            f"Toplam {len(blank_current_indices)} adet boş sayfa tespit edildi:\nSayfa No: {pages_str}\n\nBu sayfalar silinsin mi?",
        )
        if confirm:
            for i in reversed(blank_current_indices):
                if 0 <= i < len(self.pages_data):
                    del self.pages_data[i]
            self._prune_unused_caches()
            self._render_grid_cards()
            self._update_selection_counter()
            messagebox.showinfo("Tamamlandı", f"{len(blank_current_indices)} adet boş sayfa temizlendi.")
        else:
            self.set_status("Boş sayfa silme işlemi iptal edildi.")

    def save_arranged_pdf(self):
        if self._is_busy_op or self.is_loading_grid:
            return
        if not self.grid_file_path or not self.pages_data:
            messagebox.showwarning("Uyarı", "Kaydedilecek sayfa bulunamadı.")
            return
        base_name = os.path.splitext(os.path.basename(self.grid_file_path))[0]
        out_path = filedialog.asksaveasfilename(
            title="Düzenlenmiş PDF'i Kaydet",
            defaultextension=".pdf",
            initialfile=f"{base_name}_duzenlenmis.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
        )
        if not out_path:
            return
        if is_same_path(out_path, self.grid_file_path):
            messagebox.showerror("Hata", "Kaynak dosyanın üzerine doğrudan kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.")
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
            messagebox.showinfo("Başarılı", f"Düzenlenmiş PDF başarıyla kaydedildi!\n\nDosya:\n{out_path}")
        else:
            self.set_status("Kaydetme sırasında hata oluştu.")
            messagebox.showerror("Hata", f"PDF kaydedilirken hata oluştu:\n{err_msg}")
