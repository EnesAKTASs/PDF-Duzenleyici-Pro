"""Modern Windows Yazdırma İletişim Penceresi — Canlı Ön İzleme, Ağ/Kablolu Yazıcı Seçimi ve Ölçekleme."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image, ImageOps, ImageTk
import pymupdf

from pdf_editor.config.theme import COLORS, FONT_FAMILY, get_resource_path
from pdf_editor.core.header_footer import parse_page_range_spec
from pdf_editor.core.printer import (
    PrinterDeviceInfo,
    PrintJobOptions,
    get_default_printer_name,
    is_virtual_file_printer,
    list_printers,
    open_printer_preferences,
    print_pdf_document,
)
from pdf_editor.ui.widgets import ModernTooltip, UiDispatcher


class PrintDialog(ctk.CTkToplevel):
    """Kablolu, ağ ve sanal PDF yazıcıları destekleyen canlı ön izlemeli yazdırma penceresi."""

    def __init__(
        self,
        master,
        pdf_path: str,
        *,
        total_pages: int,
        current_page_idx: int = 0,
        display_title: str = "",
        password: str | None = None,
        owns_temp_pdf: bool = False,
        on_print_finished: Callable[[str], None] | None = None,
    ):
        super().__init__(master)
        self.pdf_path = pdf_path
        self.total_pages = max(1, int(total_pages))
        self.current_page_idx = max(0, min(int(current_page_idx), self.total_pages - 1))
        self.display_title = display_title.strip() or os.path.basename(pdf_path)
        self.password = password
        self.owns_temp_pdf = bool(owns_temp_pdf)
        self.on_print_finished = on_print_finished

        self.title(f"Yazdır — {self.display_title}")
        self.geometry("940x680")
        self.minsize(820, 590)
        self.configure(fg_color=COLORS["bg_main"])
        self.transient(master)

        try:
            ico_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.ico"))
            if os.path.isfile(ico_p):
                self.after(200, lambda p=ico_p: self.iconbitmap(p) if self.winfo_exists() else None)
        except Exception:
            pass

        self.dispatcher = UiDispatcher(self)
        self._printers: list[PrinterDeviceInfo] = []
        self._printer_by_label: dict[str, PrinterDeviceInfo] = {}
        self._devmode_by_printer: dict[str, bytes] = {}
        self._probe_running: bool = False
        self._is_printing: bool = False
        self._worker_active: bool = False
        self._close_after_print: bool = False
        self._closed: bool = False
        self._cancel_event: threading.Event | None = None

        self._preview_doc: pymupdf.Document | None = None
        self._preview_pil_cache: OrderedDict[tuple[int, bool], tuple[Image.Image, float, float]] = OrderedDict()
        self._preview_photo: ImageTk.PhotoImage | None = None
        self._preview_seq_pos: int = 0
        self._preview_job: str | None = None
        self._range_job: str | None = None

        # Kontrol Değişkenleri
        self.printer_var = ctk.StringVar(value="")
        self.range_mode_var = ctk.StringVar(value="all")
        self.range_custom_var = ctk.StringVar(value=f"1-{self.total_pages}")
        self.subset_var = ctk.StringVar(value="Tümü")
        self.copies_var = ctk.StringVar(value="1")
        self.collate_var = ctk.BooleanVar(value=True)
        self.orientation_var = ctk.StringVar(value="Otomatik")
        self.scale_var = ctk.StringVar(value="Sayfaya Sığdır")
        self.grayscale_var = ctk.BooleanVar(value=False)
        self.dpi_var = ctk.StringVar(value="Standart (300 DPI)")

        self._build_ui()
        self._load_printers_into_ui(include_network_probe=False)
        self._refresh_resolved_summary()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: self._on_escape())
        self.after(70, self._schedule_preview_redraw)
        self._center_over_master(master)

    def _center_over_master(self, master):
        try:
            self.update_idletasks()
            mw = max(800, master.winfo_width())
            mh = max(600, master.winfo_height())
            mx = master.winfo_rootx()
            my = master.winfo_rooty()
            w = 940
            h = 680
            x = max(20, mx + (mw - w) // 2)
            y = max(20, my + (mh - h) // 2)
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    def _build_ui(self):
        # ── Üst Başlık ──
        hdr = ctk.CTkFrame(
            self,
            fg_color=COLORS["bg_card"],
            corner_radius=0,
            border_width=0,
        )
        hdr.pack(side="top", fill="x")
        title_wrap = ctk.CTkFrame(hdr, fg_color="transparent")
        title_wrap.pack(fill="x", padx=18, pady=(12, 10))

        ctk.CTkLabel(
            title_wrap,
            text="🖨  Belgeyi Yazdır",
            font=ctk.CTkFont(family=FONT_FAMILY, size=18, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        short_doc = self.display_title if len(self.display_title) <= 52 else self.display_title[:49] + "..."
        ctk.CTkLabel(
            title_wrap,
            text=f"{short_doc}  •  {self.total_pages} sayfa",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
        ).pack(side="right")

        tk.Frame(self, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(side="top", fill="x")

        # ── Alt İşlem Çubuğu ──
        footer = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=0)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(side="top", fill="x")

        f_inner = ctk.CTkFrame(footer, fg_color="transparent")
        f_inner.pack(fill="x", padx=18, pady=12)

        prog_box = ctk.CTkFrame(f_inner, fg_color="transparent")
        prog_box.pack(side="left", fill="x", expand=True, padx=(0, 14))

        self.lbl_progress = ctk.CTkLabel(
            prog_box,
            text="Yazıcıyı seçin ve ayarları doğrulayın.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_progress.pack(fill="x")

        self.progress_bar = ctk.CTkProgressBar(
            prog_box,
            height=8,
            corner_radius=4,
            fg_color=COLORS["sand_bg"],
            progress_color=COLORS["peach_accent"],
        )
        self.progress_bar.set(0.0)
        self.progress_bar.pack(fill="x", pady=(4, 0))

        btn_box = ctk.CTkFrame(f_inner, fg_color="transparent")
        btn_box.pack(side="right")

        self.btn_close = ctk.CTkButton(
            btn_box,
            text="Kapat",
            width=92,
            height=36,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._on_close,
        )
        self.btn_close.pack(side="left", padx=(0, 8))

        self.btn_cancel_print = ctk.CTkButton(
            btn_box,
            text="Durdur",
            width=96,
            height=36,
            corner_radius=8,
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            border_width=1,
            border_color=COLORS["rose_border"],
            text_color=COLORS["rose_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            state="disabled",
            command=self._cancel_active_print,
        )
        self.btn_cancel_print.pack(side="left", padx=(0, 8))

        self.btn_print = ctk.CTkButton(
            btn_box,
            text="🖨  Yazdır",
            width=140,
            height=36,
            corner_radius=8,
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            command=self._start_print,
        )
        self.btn_print.pack(side="left")

        # ── Ana İki Sütun Gövde ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(side="top", fill="both", expand=True, padx=14, pady=12)

        left_scroll = ctk.CTkScrollableFrame(
            body,
            width=418,
            fg_color="transparent",
            corner_radius=0,
        )
        left_scroll.pack(side="left", fill="y", padx=(0, 12))

        right_panel = ctk.CTkFrame(
            body,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        right_panel.pack(side="right", fill="both", expand=True)

        self._build_printer_card(left_scroll)
        self._build_range_copies_card(left_scroll)
        self._build_layout_quality_card(left_scroll)
        self._build_preview_pane(right_panel)

    def _make_card(self, parent, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=COLORS["bg_surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        card.pack(fill="x", pady=(0, 10), padx=2)
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))
        return card

    def _build_printer_card(self, parent):
        card = self._make_card(parent, "1. Yazıcı Seçimi (Yerel / Ağ / PDF)")
        self.printer_menu = ctk.CTkOptionMenu(
            card,
            values=["Yazıcılar yükleniyor..."],
            variable=self.printer_var,
            height=34,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            dropdown_hover_color=COLORS["tab_hover"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._on_printer_selected,
        )
        self.printer_menu.pack(fill="x", padx=12, pady=(0, 6))

        self.lbl_printer_meta = ctk.CTkLabel(
            card,
            text="Bağlantı bilgisi hazırlanıyor...",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
            justify="left",
            wraplength=375,
        )
        self.lbl_printer_meta.pack(fill="x", padx=12, pady=(0, 8))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=12, pady=(0, 10))

        self.btn_refresh_printers = ctk.CTkButton(
            btn_row,
            text="🔄 Yenile / Ağda Ara",
            height=30,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_refresh_network_printers,
        )
        self.btn_refresh_printers.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_refresh_printers, "Kablolu (USB) ve ağ/Wi-Fi yazıcılarını yeniden tara")

        self.btn_printer_prefs = ctk.CTkButton(
            btn_row,
            text="⚙ Tercihler",
            width=96,
            height=30,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_open_printer_preferences,
        )
        self.btn_printer_prefs.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_printer_prefs, "Yazıcı sürücüsünün kendi gelişmiş kağıt/tepsi ayarlarını aç")

        self.btn_add_printer = ctk.CTkButton(
            btn_row,
            text="➕ Ekle",
            width=74,
            height=30,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_open_windows_printers_settings,
        )
        self.btn_add_printer.pack(side="right")
        ModernTooltip(self.btn_add_printer, "Windows Yazıcılar ve Tarayıcılar ayarını aç (yeni ağ yazıcısı bağla)")

    def _build_range_copies_card(self, parent):
        card = self._make_card(parent, "2. Sayfalar ve Kopya Sayısı")

        radios = ctk.CTkFrame(card, fg_color="transparent")
        radios.pack(fill="x", padx=12, pady=(0, 6))

        ctk.CTkRadioButton(
            radios,
            text=f"Tüm Sayfalar (1–{self.total_pages})",
            variable=self.range_mode_var,
            value="all",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            command=self._on_options_changed,
        ).pack(anchor="w", pady=2)

        ctk.CTkRadioButton(
            radios,
            text=f"Geçerli Sayfa (S. {self.current_page_idx + 1})",
            variable=self.range_mode_var,
            value="current",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            command=self._on_options_changed,
        ).pack(anchor="w", pady=2)

        custom_row = ctk.CTkFrame(radios, fg_color="transparent")
        custom_row.pack(fill="x", pady=(2, 2))
        ctk.CTkRadioButton(
            custom_row,
            text="Özel Aralık:",
            width=102,
            variable=self.range_mode_var,
            value="custom",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            command=self._on_options_changed,
        ).pack(side="left")

        self.entry_range = ctk.CTkEntry(
            custom_row,
            textvariable=self.range_custom_var,
            height=30,
            corner_radius=7,
            placeholder_text="Örn: 1-3, 5, 8-10",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry_range.pack(side="left", fill="x", expand=True)
        self.entry_range.bind("<FocusIn>", lambda _e: self._activate_custom_range())
        self.entry_range.bind("<KeyRelease>", self._on_range_key_release)

        sub_row = ctk.CTkFrame(card, fg_color="transparent")
        sub_row.pack(fill="x", padx=12, pady=(4, 6))
        ctk.CTkLabel(
            sub_row,
            text="Alt Küme:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 8))

        self.subset_menu = ctk.CTkOptionMenu(
            sub_row,
            values=["Tümü", "Yalnızca Tek Sayfalar", "Yalnızca Çift Sayfalar"],
            variable=self.subset_var,
            height=28,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=lambda _v: self._on_options_changed(),
        )
        self.subset_menu.pack(side="left", fill="x", expand=True)

        self.lbl_range_summary = ctk.CTkLabel(
            card,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["sage_text"],
            anchor="w",
        )
        self.lbl_range_summary.pack(fill="x", padx=12, pady=(0, 6))

        cop_row = ctk.CTkFrame(card, fg_color="transparent")
        cop_row.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkLabel(
            cop_row,
            text="Kopya:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            cop_row,
            text="−",
            width=28,
            height=28,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            command=lambda: self._step_copies(-1),
        ).pack(side="left")

        self.entry_copies = ctk.CTkEntry(
            cop_row,
            textvariable=self.copies_var,
            width=50,
            height=28,
            justify="center",
            corner_radius=6,
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )
        self.entry_copies.pack(side="left", padx=4)
        self.entry_copies.bind("<KeyRelease>", lambda _e: self._refresh_resolved_summary())

        ctk.CTkButton(
            cop_row,
            text="+",
            width=28,
            height=28,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            command=lambda: self._step_copies(1),
        ).pack(side="left", padx=(0, 12))

        ctk.CTkCheckBox(
            cop_row,
            text="Harmanla (1,2,3 - 1,2,3)",
            variable=self.collate_var,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            border_color=COLORS["sand_border"],
            command=self._refresh_resolved_summary,
        ).pack(side="left")

    def _build_layout_quality_card(self, parent):
        card = self._make_card(parent, "3. Yönlendirme, Ölçekleme ve Kalite")

        o_row = ctk.CTkFrame(card, fg_color="transparent")
        o_row.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(
            o_row,
            text="Yönlendirme:",
            width=88,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left")

        ctk.CTkSegmentedButton(
            o_row,
            values=["Otomatik", "Dikey", "Yatay"],
            variable=self.orientation_var,
            height=28,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            selected_color=COLORS["peach_bg"],
            selected_hover_color=COLORS["peach_hover"],
            unselected_color=COLORS["sand_bg"],
            unselected_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=lambda _v: self._on_options_changed(),
        ).pack(side="left", fill="x", expand=True)

        s_row = ctk.CTkFrame(card, fg_color="transparent")
        s_row.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(
            s_row,
            text="Ölçekleme:",
            width=88,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left")

        ctk.CTkOptionMenu(
            s_row,
            values=["Sayfaya Sığdır", "Gerçek Boyut (%100)", "Büyüğü Küçült"],
            variable=self.scale_var,
            height=28,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=lambda _v: self._on_options_changed(),
        ).pack(side="left", fill="x", expand=True)

        d_row = ctk.CTkFrame(card, fg_color="transparent")
        d_row.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(
            d_row,
            text="Baskı Kalitesi:",
            width=88,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left")

        ctk.CTkOptionMenu(
            d_row,
            values=["Taslak (150 DPI)", "Standart (300 DPI)", "Yüksek (600 DPI)"],
            variable=self.dpi_var,
            height=28,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(side="left", fill="x", expand=True)

        ctk.CTkCheckBox(
            card,
            text="Siyah-Beyaz (Gri Tonlama) Yazdır",
            variable=self.grayscale_var,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            border_color=COLORS["sand_border"],
            command=self._on_options_changed,
        ).pack(anchor="w", padx=12, pady=(0, 10))

    def _build_preview_pane(self, panel):
        top = ctk.CTkFrame(panel, fg_color="transparent")
        top.pack(side="top", fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            top,
            text="Canlı Baskı Önizleme",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        self.lbl_preview_sheet_info = ctk.CTkLabel(
            top,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        )
        self.lbl_preview_sheet_info.pack(side="right")

        self.preview_canvas = tk.Canvas(
            panel,
            bg=COLORS["canvas_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.preview_canvas.pack(side="top", fill="both", expand=True, padx=12, pady=(0, 8))
        self.preview_canvas.bind("<Configure>", lambda _e: self._schedule_preview_redraw())

        nav = ctk.CTkFrame(panel, fg_color="transparent")
        nav.pack(side="bottom", fill="x", padx=12, pady=(0, 10))

        self.btn_prev_sheet = ctk.CTkButton(
            nav,
            text="◀ Önceki",
            width=92,
            height=28,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=lambda: self._step_preview(-1),
        )
        self.btn_prev_sheet.pack(side="left")

        self.lbl_preview_pager = ctk.CTkLabel(
            nav,
            text="Sayfa 1 / 1",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_preview_pager.pack(side="left", fill="x", expand=True)

        self.btn_next_sheet = ctk.CTkButton(
            nav,
            text="Sonraki ▶",
            width=92,
            height=28,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=lambda: self._step_preview(1),
        )
        self.btn_next_sheet.pack(side="right")

    # ── Yazıcı Listeleme & Tercihler ──

    def _load_printers_into_ui(self, *, include_network_probe: bool = False):
        printers = list_printers(include_network_probe=include_network_probe)
        self._apply_printer_list(printers)

    def _apply_printer_list(self, printers: list[PrinterDeviceInfo]):
        prev_name = self.printer_var.get().strip()
        self._printers = list(printers)
        self._printer_by_label.clear()

        if not self._printers:
            self.printer_menu.configure(values=["Kurulu yazıcı bulunamadı"])
            self.printer_var.set("Kurulu yazıcı bulunamadı")
            self.lbl_printer_meta.configure(
                text="Sistemde kayıtlı yazıcı yok. '➕ Ekle' üzerinden yazıcı bağlayabilirsiniz.",
                text_color=COLORS["rose_text"],
            )
            return

        labels: list[str] = []
        for p in self._printers:
            labels.append(p.name)
            self._printer_by_label[p.name] = p

        self.printer_menu.configure(values=labels)
        if prev_name in self._printer_by_label:
            chosen = prev_name
        else:
            default_p = next((p.name for p in self._printers if p.is_default), "")
            if not default_p:
                default_p = get_default_printer_name()
            chosen = default_p if default_p in self._printer_by_label else labels[0]

        self.printer_var.set(chosen)
        self._update_printer_meta(chosen)

    def _on_printer_selected(self, value: str):
        self._update_printer_meta(value)

    def _update_printer_meta(self, printer_name: str):
        info = self._printer_by_label.get(printer_name)
        if info is None:
            self.lbl_printer_meta.configure(text="Seçili yazıcı bilgisi bulunamadı.", text_color=COLORS["text_muted"])
            return
        parts = [info.connection_label, info.status_label]
        if info.port_name:
            parts.append(f"Port: {info.port_name}")
        if info.is_default:
            parts.append("Varsayılan")
        line = " • ".join(parts)
        if info.needs_connect_hint:
            line += "\nBu ağ yazıcısı henüz yerel kuyruğa eklenmemiş; seçildiğinde Windows paylaşımına bağlanmayı dener."
        color = COLORS["rose_text"] if info.is_offline else COLORS["text_muted"]
        self.lbl_printer_meta.configure(text=line, text_color=color)

    def _on_refresh_network_printers(self):
        if self._probe_running:
            return
        self._probe_running = True
        self.btn_refresh_printers.configure(state="disabled", text="🔄 Aranıyor...")
        self.lbl_progress.configure(text="Yerel (USB) ve ağ yazıcıları taranıyor...", text_color=COLORS["text_muted"])

        def _worker():
            try:
                printers = list_printers(include_network_probe=True)
                self.dispatcher.post(self._on_network_probe_done, printers, None)
            except Exception as exc:
                self.dispatcher.post(self._on_network_probe_done, None, str(exc))

        threading.Thread(target=_worker, name="pdfpro-printer-scan", daemon=True).start()

    def _on_network_probe_done(self, printers: list[PrinterDeviceInfo] | None, err: str | None):
        if self._closed or not self.winfo_exists():
            return
        self._probe_running = False
        self.btn_refresh_printers.configure(state="normal", text="🔄 Yenile / Ağda Ara")
        if err:
            self.lbl_progress.configure(text=f"Yazıcı taraması kısmen başarısız: {err}", text_color=COLORS["rose_text"])
            return
        if printers is not None:
            self._apply_printer_list(printers)
            self.lbl_progress.configure(text=f"✓ {len(printers)} yazıcı listelendi.", text_color=COLORS["sage_text"])

    def _on_open_printer_preferences(self):
        info = self._printer_by_label.get(self.printer_var.get().strip())
        if info is None:
            return
        try:
            hwnd = int(self.winfo_id())
        except Exception:
            hwnd = 0
        cur_dm = self._devmode_by_printer.get(info.name)
        updated = open_printer_preferences(info.name, hwnd=hwnd, current_devmode=cur_dm)
        if updated:
            self._devmode_by_printer[info.name] = updated
            self.lbl_progress.configure(text=f"✓ {info.name} sürücü tercihleri güncellendi.", text_color=COLORS["sage_text"])

    def _on_open_windows_printers_settings(self):
        try:
            os.startfile("ms-settings:printers")
        except Exception as exc:
            messagebox.showinfo(
                "Yazıcı Ekle",
                f"Windows Yazıcılar ve Tarayıcılar penceresi açılamadı ({exc}).\n"
                "Başlat menüsünden 'Yazıcılar ve tarayıcılar' bölümünü açıp yazıcınızı ekledikten sonra 'Yenile / Ağda Ara'ya basın.",
                parent=self,
            )

    # ── Sayfa Aralığı, Kopya ve Ayar Yardımcıları ──

    def _activate_custom_range(self):
        if self.range_mode_var.get() != "custom":
            self.range_mode_var.set("custom")
            self._on_options_changed()

    def _on_range_key_release(self, _event=None):
        if self.range_mode_var.get() != "custom":
            self.range_mode_var.set("custom")
        if self._range_job is not None:
            try:
                self.after_cancel(self._range_job)
            except Exception:
                pass
        self._range_job = self.after(140, self._on_options_changed)

    def _step_copies(self, delta: int):
        cur = self._get_copies()
        nxt = max(1, min(999, cur + delta))
        self.copies_var.set(str(nxt))
        self._refresh_resolved_summary()

    def _get_copies(self) -> int:
        try:
            val = int((self.copies_var.get() or "1").strip())
            return max(1, min(999, val))
        except Exception:
            return 1

    def _get_orientation_code(self) -> str:
        val = self.orientation_var.get()
        if val == "Dikey":
            return "portrait"
        if val == "Yatay":
            return "landscape"
        return "auto"

    def _get_scale_code(self) -> str:
        val = self.scale_var.get()
        if "Gerçek" in val:
            return "actual"
        if "Küçült" in val:
            return "shrink"
        return "fit"

    def _get_quality_dpi(self) -> int:
        val = self.dpi_var.get()
        if "150" in val:
            return 150
        if "600" in val:
            return 600
        return 300

    def resolve_selected_indices(self) -> tuple[list[int], str | None]:
        """Seçili aralık + alt kümeye göre 0-tabanlı sayfa listesini ve varsa doğrulama hatasını döndürür."""
        mode = self.range_mode_var.get()
        if mode == "current":
            base = [self.current_page_idx]
        elif mode == "custom":
            spec = (self.range_custom_var.get() or "").strip()
            if not spec:
                return [], "Özel aralık boş. Örn: 1-3, 5"
            try:
                base = parse_page_range_spec(spec, self.total_pages)
            except ValueError as err:
                return [], str(err)
        else:
            base = list(range(self.total_pages))

        subset = self.subset_var.get()
        if "Tek" in subset:
            base = [idx for idx in base if ((idx + 1) % 2) == 1]
        elif "Çift" in subset:
            base = [idx for idx in base if ((idx + 1) % 2) == 0]

        if not base:
            return [], "Seçilen aralık ve alt küme eşleşen sayfa içermiyor."
        return base, None

    def _on_options_changed(self):
        self._refresh_resolved_summary()
        self._schedule_preview_redraw()

    def _refresh_resolved_summary(self):
        indices, err = self.resolve_selected_indices()
        if err:
            self.lbl_range_summary.configure(text=f"⚠ {err}", text_color=COLORS["rose_text"])
            if not self._is_printing:
                self.btn_print.configure(state="disabled")
            return
        copies = self._get_copies()
        total_sheets = len(indices) * copies
        if copies > 1:
            txt = f"✓ {len(indices)} sayfa × {copies} kopya = toplam {total_sheets} sayfa"
        else:
            txt = f"✓ Yazdırılacak: {len(indices)} sayfa"
        self.lbl_range_summary.configure(text=txt, text_color=COLORS["sage_text"])
        if not self._is_printing:
            self.btn_print.configure(state="normal")

    # ── Canlı Kağıt Önizleme ──

    def _ensure_preview_doc(self) -> pymupdf.Document | None:
        if self._closed:
            return None
        if self._preview_doc is not None:
            return self._preview_doc
        doc = pymupdf.open(self.pdf_path)
        if getattr(doc, "needs_pass", False):
            if not self.password or not doc.authenticate(self.password):
                doc.close()
                raise RuntimeError("Yazdırma önizlemesi için PDF şifresi doğrulanamadı.")
        self._preview_doc = doc
        return doc

    def _close_preview_doc(self):
        if self._preview_doc is not None:
            try:
                self._preview_doc.close()
            except Exception:
                pass
            self._preview_doc = None

    def _step_preview(self, delta: int):
        indices, _err = self.resolve_selected_indices()
        if not indices:
            return
        self._preview_seq_pos = max(0, min(len(indices) - 1, self._preview_seq_pos + delta))
        self._redraw_preview()

    def _schedule_preview_redraw(self):
        if self._preview_job is not None:
            try:
                self.after_cancel(self._preview_job)
            except Exception:
                pass
        self._preview_job = self.after(35, self._redraw_preview)

    def _get_preview_page_image(self, page_idx: int, grayscale: bool) -> tuple[Image.Image, float, float]:
        key = (page_idx, bool(grayscale))
        cached = self._preview_pil_cache.get(key)
        if cached is not None:
            self._preview_pil_cache.move_to_end(key)
            return cached

        doc = self._ensure_preview_doc()
        page = doc[page_idx]
        pw_pt = float(page.rect.width)
        ph_pt = float(page.rect.height)
        scale = min(144.0 / 72.0, 1200.0 / max(1.0, max(pw_pt, ph_pt)))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=True)
        pil_img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if grayscale:
            pil_img = ImageOps.grayscale(pil_img).convert("RGB")

        val = (pil_img, pw_pt, ph_pt)
        self._preview_pil_cache[key] = val
        while len(self._preview_pil_cache) > 12:
            self._preview_pil_cache.popitem(last=False)
        return val

    def _redraw_preview(self):
        self._preview_job = None
        if self._closed or not self.winfo_exists():
            return
        cv = self.preview_canvas
        cv.delete("all")
        cw = max(120, int(cv.winfo_width()))
        ch = max(120, int(cv.winfo_height()))

        indices, err = self.resolve_selected_indices()
        if err or not indices:
            self.lbl_preview_pager.configure(text="Önizleme yok")
            self.lbl_preview_sheet_info.configure(text="")
            self.btn_prev_sheet.configure(state="disabled")
            self.btn_next_sheet.configure(state="disabled")
            cv.create_text(
                cw // 2,
                ch // 2,
                text=err or "Seçili sayfa yok.",
                fill=COLORS["rose_text"],
                font=(FONT_FAMILY, 11, "bold"),
            )
            return

        self._preview_seq_pos = max(0, min(len(indices) - 1, self._preview_seq_pos))
        page_idx = indices[self._preview_seq_pos]
        self.lbl_preview_pager.configure(
            text=f"{self._preview_seq_pos + 1} / {len(indices)}  (Belge S. {page_idx + 1})"
        )
        self.btn_prev_sheet.configure(state="normal" if self._preview_seq_pos > 0 else "disabled")
        self.btn_next_sheet.configure(state="normal" if self._preview_seq_pos < len(indices) - 1 else "disabled")

        try:
            src_img, pw_pt, ph_pt = self._get_preview_page_image(page_idx, bool(self.grayscale_var.get()))
        except Exception as exc:
            cv.create_text(cw // 2, ch // 2, text=f"Önizleme hatası:\n{exc}", fill=COLORS["rose_text"], font=(FONT_FAMILY, 10))
            return

        ori = self._get_orientation_code()
        if ori == "portrait":
            sheet_landscape = False
        elif ori == "landscape":
            sheet_landscape = True
        else:
            sheet_landscape = pw_pt > ph_pt

        # A4 kağıt oranı (595.3 x 841.9 pt)
        paper_w_pt, paper_h_pt = (841.9, 595.3) if sheet_landscape else (595.3, 841.9)
        pad = 22
        avail_w = max(40, cw - pad * 2)
        avail_h = max(40, ch - pad * 2)
        sheet_scale = min(avail_w / paper_w_pt, avail_h / paper_h_pt)
        sheet_w = max(40, int(round(paper_w_pt * sheet_scale)))
        sheet_h = max(40, int(round(paper_h_pt * sheet_scale)))
        sx0 = (cw - sheet_w) // 2
        sy0 = (ch - sheet_h) // 2

        # Kağıt gölgesi + beyaz kağıt
        shadow_col = "#111827" if COLORS["bg_main"].lower().startswith("#1") else "#D2CEC6"
        cv.create_rectangle(sx0 + 4, sy0 + 4, sx0 + sheet_w + 4, sy0 + sheet_h + 4, fill=shadow_col, outline="")
        cv.create_rectangle(sx0, sy0, sx0 + sheet_w, sy0 + sheet_h, fill="#FFFFFF", outline="#B8B3AA", width=1)

        # Fiziksel yazıcı kenar boşluğu (~4% marj)
        margin_x = max(6, int(round(sheet_w * 0.04)))
        margin_y = max(6, int(round(sheet_h * 0.04)))
        print_w = max(20, sheet_w - margin_x * 2)
        print_h = max(20, sheet_h - margin_y * 2)
        px0 = sx0 + margin_x
        py0 = sy0 + margin_y

        scale_mode = self._get_scale_code()
        nat_w_px = pw_pt * sheet_scale
        nat_h_px = ph_pt * sheet_scale

        if scale_mode == "fit" or (scale_mode == "shrink" and (nat_w_px > print_w or nat_h_px > print_h)):
            fit_ratio = min(print_w / pw_pt, print_h / ph_pt)
            draw_w = max(4, int(round(pw_pt * fit_ratio)))
            draw_h = max(4, int(round(ph_pt * fit_ratio)))
        else:
            draw_w = max(4, int(round(nat_w_px)))
            draw_h = max(4, int(round(nat_h_px)))

        dst_x = px0 + (print_w - draw_w) // 2
        dst_y = py0 + (print_h - draw_h) // 2

        # Taşan alanı kağıt sınırında kırp
        crop_left = max(0, sx0 + 2 - dst_x)
        crop_top = max(0, sy0 + 2 - dst_y)
        crop_right = max(0, (dst_x + draw_w) - (sx0 + sheet_w - 2))
        crop_bottom = max(0, (dst_y + draw_h) - (sy0 + sheet_h - 2))

        resized = src_img.resize((draw_w, draw_h), Image.Resampling.LANCZOS)
        if crop_left or crop_top or crop_right or crop_bottom:
            x1 = min(draw_w, crop_left)
            y1 = min(draw_h, crop_top)
            x2 = max(x1 + 1, draw_w - crop_right)
            y2 = max(y1 + 1, draw_h - crop_bottom)
            resized = resized.crop((x1, y1, x2, y2))
            dst_x += x1
            dst_y += y1

        self._preview_photo = ImageTk.PhotoImage(resized)
        cv.create_image(dst_x, dst_y, anchor="nw", image=self._preview_photo)

        # İnce yazdırılabilir alan çizgisi
        cv.create_rectangle(
            px0,
            py0,
            px0 + print_w,
            py0 + print_h,
            outline="#CBD5E1",
            dash=(3, 3),
            width=1,
        )

        ori_lbl = "Yatay" if sheet_landscape else "Dikey"
        col_lbl = "Siyah-Beyaz" if self.grayscale_var.get() else "Renkli"
        self.lbl_preview_sheet_info.configure(text=f"{ori_lbl} • {self.scale_var.get()} • {col_lbl}")

    # ── Yazdırma İşlemi ──

    def _start_print(self):
        if self._is_printing or self._closed:
            return
        printer_name = self.printer_var.get().strip()
        info = self._printer_by_label.get(printer_name)
        if info is None:
            messagebox.showwarning("Yazıcı Seçilmedi", "Lütfen geçerli bir yazıcı seçin.", parent=self)
            return

        indices, err = self.resolve_selected_indices()
        if err or not indices:
            messagebox.showwarning("Sayfa Aralığı Hatası", err or "Yazdırılacak sayfa seçilmedi.", parent=self)
            return

        output_path: str | None = None
        if is_virtual_file_printer(info.name, info.port_name):
            base = os.path.splitext(self.display_title)[0] or "belge"
            ext = ".oxps" if "xps" in info.name.lower() else ".pdf"
            ftypes = [("XPS Belgesi", "*.oxps *.xps")] if ext == ".oxps" else [("PDF Dosyası", "*.pdf")]
            chosen_out = filedialog.asksaveasfilename(
                parent=self,
                title=f"{info.name} — Çıktı Dosyası",
                defaultextension=ext,
                initialdir=os.path.dirname(os.path.abspath(self.pdf_path)) if not self.owns_temp_pdf else os.path.expanduser("~"),
                initialfile=f"{base}_yazdir{ext}",
                filetypes=ftypes,
            )
            if not chosen_out:
                return
            output_path = chosen_out

        # Önizleme dosya tutamacını serbest bırak; yazdırma worker'ı okuyacak
        self._close_preview_doc()

        opts = PrintJobOptions(
            printer_name=info.name,
            page_indices=indices,
            copies=self._get_copies(),
            collate=bool(self.collate_var.get()),
            orientation=self._get_orientation_code(),
            scale_mode=self._get_scale_code(),
            grayscale=bool(self.grayscale_var.get()),
            quality_dpi=self._get_quality_dpi(),
            output_path=output_path,
            doc_title=f"PDF Düzenleyici Pro — {self.display_title}",
            devmode_bytes=self._devmode_by_printer.get(info.name),
        )

        self._is_printing = True
        self._worker_active = True
        self._cancel_event = threading.Event()
        self.btn_print.configure(state="disabled", text="Yazdırılıyor...")
        self.btn_cancel_print.configure(state="normal")
        self.btn_refresh_printers.configure(state="disabled")
        self.btn_printer_prefs.configure(state="disabled")
        self.progress_bar.set(0.02)
        self.lbl_progress.configure(text=f"'{info.name}' yazıcısına gönderiliyor...", text_color=COLORS["text_main"])

        def _on_prog(done: int, total: int, msg: str):
            self.dispatcher.post(self._update_print_progress, done, total, msg)

        def _worker():
            printed = 0
            err_msg: str | None = None
            cancelled = False
            try:
                printed = print_pdf_document(
                    self.pdf_path,
                    opts,
                    password=self.password,
                    cancel_event=self._cancel_event,
                    progress_cb=_on_prog,
                )
            except Exception as exc:
                if self._cancel_event is not None and self._cancel_event.is_set():
                    cancelled = True
                else:
                    err_msg = str(exc)
            finally:
                self._worker_active = False
                if self._close_after_print and self.owns_temp_pdf and self.pdf_path and os.path.exists(self.pdf_path):
                    try:
                        os.remove(self.pdf_path)
                    except Exception:
                        pass
            self.dispatcher.post(self._on_print_complete, printed, err_msg, cancelled, info.name, output_path)

        threading.Thread(target=_worker, name="pdfpro-print-job", daemon=True).start()

    def _update_print_progress(self, done: int, total: int, msg: str):
        if self._closed or not self.winfo_exists():
            return
        ratio = max(0.02, min(1.0, done / max(1, total)))
        self.progress_bar.set(ratio)
        self.lbl_progress.configure(text=msg, text_color=COLORS["text_main"])

    def _cancel_active_print(self):
        if not self._is_printing or self._cancel_event is None:
            return
        self._cancel_event.set()
        self.btn_cancel_print.configure(state="disabled")
        self.lbl_progress.configure(text="Yazdırma iptal ediliyor...", text_color=COLORS["rose_text"])

    def _on_print_complete(
        self,
        printed_count: int,
        err_msg: str | None,
        cancelled: bool,
        printer_name: str,
        output_path: str | None,
    ):
        self._is_printing = False
        if self._close_after_print:
            self._finish_destroy()
            return
        if self._closed or not self.winfo_exists():
            return

        self.btn_cancel_print.configure(state="disabled")
        self.btn_refresh_printers.configure(state="normal")
        self.btn_printer_prefs.configure(state="normal")
        self.btn_print.configure(text="🖨  Yazdır")
        self._refresh_resolved_summary()

        if cancelled:
            self.progress_bar.set(0.0)
            self.lbl_progress.configure(text="Yazdırma kullanıcı tarafından iptal edildi.", text_color=COLORS["rose_text"])
            return

        if err_msg:
            self.progress_bar.set(0.0)
            self.lbl_progress.configure(text=f"Hata: {err_msg}", text_color=COLORS["rose_text"])
            messagebox.showerror("Yazdırma Hatası", err_msg, parent=self)
            return

        self.progress_bar.set(1.0)
        if output_path:
            summary = f"✓ {printed_count} sayfa kaydedildi: {os.path.basename(output_path)}"
        else:
            summary = f"✓ {printed_count} sayfa '{printer_name}' yazıcı kuyruğuna gönderildi."
        self.lbl_progress.configure(text=summary, text_color=COLORS["sage_text"])
        if self.on_print_finished is not None:
            try:
                self.on_print_finished(summary)
            except Exception:
                pass

    def _on_escape(self):
        if not self._is_printing:
            self._on_close()

    def _cleanup_owned_temp(self):
        self._close_preview_doc()
        if not self._worker_active and self.owns_temp_pdf and self.pdf_path and os.path.exists(self.pdf_path):
            try:
                os.remove(self.pdf_path)
            except Exception:
                pass

    def _finish_destroy(self):
        self._closed = True
        for job_attr in ("_preview_job", "_range_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, job_attr, None)
        self._cleanup_owned_temp()
        self.dispatcher.stop()
        try:
            super().destroy()
        except Exception:
            pass

    def destroy(self):
        if not self._closed:
            self._closed = True
            for job_attr in ("_preview_job", "_range_job"):
                job = getattr(self, job_attr, None)
                if job is not None:
                    try:
                        self.after_cancel(job)
                    except Exception:
                        pass
                    setattr(self, job_attr, None)
            if self._is_printing and self._cancel_event is not None:
                self._close_after_print = True
                self._cancel_event.set()
            self._cleanup_owned_temp()
            self.dispatcher.stop()
        super().destroy()

    def _on_close(self):
        if self._is_printing:
            if not messagebox.askyesno(
                "Yazdırma Sürüyor",
                "Belge yazdırılıyor. İşlemi durdurup pencereyi kapatmak istiyor musunuz?",
                parent=self,
            ):
                return
            self._close_after_print = True
            self._closed = True
            self._close_preview_doc()
            if self._cancel_event is not None:
                self._cancel_event.set()
            try:
                self.withdraw()
            except Exception:
                pass
            return
        self._finish_destroy()
