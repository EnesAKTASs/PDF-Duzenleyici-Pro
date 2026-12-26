"""İki PDF Karşılaştırma Penceresi — Senkronize Yan Yana Görsel + Piksel Fark Vurgusu + Satır Farkları."""

from collections import OrderedDict
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import customtkinter as ctk
from PIL import Image, ImageTk
import pymupdf

from pdf_editor.config.theme import COLORS, FONT_FAMILY, get_resource_path
from pdf_editor.core.ai_assistant import build_compare_ai_prompts, parse_page_citations
from pdf_editor.core.pdf_compare import (
    compare_pdf_documents,
    format_comparison_report_markdown,
    render_comparison_page_pair,
)
from pdf_editor.core.pdf_security import inspect_pdf_security
from pdf_editor.ui.icons import apply_crisp_window_icon
from pdf_editor.ui.popups import prompt_pdf_password
from pdf_editor.ui.widgets import ModernTooltip, UiDispatcher


class PDFCompareDialog(ctk.CTkToplevel):
    """İki PDF sürümünü yan yana senkronize kaydırma, görsel vurgu ve metin farklarıyla karşılaştırır."""

    def __init__(
        self,
        master=None,
        *,
        initial_path_a: str | None = None,
        initial_pw_a: str | None = None,
        initial_path_b: str | None = None,
        initial_pw_b: str | None = None,
    ):
        super().__init__(master)
        self._master_app = master
        self._closed = False
        self.dispatcher = UiDispatcher(self)

        self.path_a: str | None = None
        self.pw_a: str | None = None
        self.path_b: str | None = None
        self.pw_b: str | None = None

        self._doc_a: pymupdf.Document | None = None
        self._doc_b: pymupdf.Document | None = None
        self.report: dict | None = None
        self.current_page_idx: int = 0
        self.zoom_scale: float = 1.0
        self._fit_width: bool = True
        self._view_mode: str = "side_highlight"  # 'side_highlight' | 'side_clean' | 'overlay'

        self._is_comparing: bool = False
        self._compare_gen: int = 0
        self._cancel_event: threading.Event | None = None
        self._syncing_scroll: bool = False
        self._resize_job: str | None = None

        self._pair_cache: OrderedDict[tuple[int, int, bool], dict] = OrderedDict()
        self._photo_refs: list[ImageTk.PhotoImage] = []
        self._page_row_btns: dict[int, ctk.CTkButton] = {}
        self._ai_comment_win: ctk.CTkToplevel | None = None
        self._ai_comment_cancel: threading.Event | None = None
        self._ai_comment_gen: int = 0

        self.title("İki PDF Karşılaştırma (Görsel & Metin Farkları)")
        self.geometry("1220x820")
        self.minsize(940, 640)
        self.configure(fg_color=COLORS["bg_main"])
        if master is not None:
            try:
                self.transient(master)
            except Exception:
                pass
        try:
            ico_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.ico"))
            png_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.png"))
            apply_crisp_window_icon(self, ico_p, png_p, default_children=False)
        except Exception:
            pass

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if initial_path_a and os.path.isfile(initial_path_a):
            self.set_pdf_a(initial_path_a, password=initial_pw_a, auto_compare=False)
        if initial_path_b and os.path.isfile(initial_path_b):
            self.set_pdf_b(initial_path_b, password=initial_pw_b, auto_compare=False)
        if self.path_a and self.path_b:
            self.after(60, self.start_comparison)

    def _is_dark_ui(self) -> bool:
        return getattr(self._master_app, "app_ui_theme", "cream") == "dark"

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 1) Üst Dosya Seçim Çubuğu
        top_card = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        top_card.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        top_card.grid_columnconfigure((1, 4), weight=1)

        ctk.CTkButton(
            top_card,
            text="1. PDF Seç (Eski)",
            command=self.pick_pdf_a,
            width=136,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        ).grid(row=0, column=0, padx=(10, 6), pady=8)

        self.lbl_file_a = ctk.CTkLabel(
            top_card,
            text="1. belge seçilmedi",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
        )
        self.lbl_file_a.grid(row=0, column=1, sticky="ew", padx=4, pady=8)

        btn_swap = ctk.CTkButton(
            top_card,
            text="⇄",
            command=self.swap_documents,
            width=36,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_swap.grid(row=0, column=2, padx=6, pady=8)
        ModernTooltip(btn_swap, "Eski ve Yeni PDF'lerin yerini değiştir")

        ctk.CTkButton(
            top_card,
            text="2. PDF Seç (Yeni)",
            command=self.pick_pdf_b,
            width=138,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        ).grid(row=0, column=3, padx=(6, 6), pady=8)

        self.lbl_file_b = ctk.CTkLabel(
            top_card,
            text="2. belge seçilmedi",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
        )
        self.lbl_file_b.grid(row=0, column=4, sticky="ew", padx=4, pady=8)

        self.btn_compare = ctk.CTkButton(
            top_card,
            text="🔍 Karşılaştır",
            command=self.start_comparison,
            width=132,
            height=34,
            corner_radius=9,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        )
        self.btn_compare.grid(row=0, column=5, padx=(8, 10), pady=8)

        # 2) Kontrol & Özet Şeridi
        ctrl_bar = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        ctrl_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))

        self.lbl_summary = ctk.CTkLabel(
            ctrl_bar,
            text="Karşılaştırmak için iki PDF dosyası seçip 'Karşılaştır' düğmesine tıklayın.",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_summary.pack(side="left", padx=12, pady=6)

        ctk.CTkButton(
            ctrl_bar,
            text="📄 Rapor (.md)",
            command=self.export_report_dialog,
            width=108,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        ).pack(side="right", padx=(4, 10), pady=6)

        self.btn_ai_comment = ctk.CTkButton(
            ctrl_bar,
            text="✨ AI Yorumla",
            command=self.open_ai_comparison_commentary,
            width=108,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color="#4F46E5",
            hover_color="#4338CA",
            text_color="#FFFFFF",
        )
        self.btn_ai_comment.pack(side="right", padx=(4, 2), pady=6)
        ModernTooltip(self.btn_ai_comment, "İki PDF arasındaki önemli farkları ve riskleri Yapay Zekâ ile Türkçe özetle")

        ctk.CTkButton(
            ctrl_bar,
            text="Sığdır",
            command=self.fit_to_width,
            width=58,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=2, pady=6)

        ctk.CTkButton(
            ctrl_bar,
            text="+",
            command=lambda: self._adjust_zoom(1.18),
            width=28,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=2, pady=6)

        self.lbl_zoom = ctk.CTkLabel(
            ctrl_bar,
            text="Sığdır",
            width=48,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_zoom.pack(side="right", padx=2, pady=6)

        ctk.CTkButton(
            ctrl_bar,
            text="−",
            command=lambda: self._adjust_zoom(1.0 / 1.18),
            width=28,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=2, pady=6)

        self.view_menu = ctk.CTkOptionMenu(
            ctrl_bar,
            values=["Yan Yana (Fark Vurgulu)", "Yan Yana (Saf Görünüm)", "Üst Üste Fark Katmanı"],
            command=self._on_view_mode_select,
            width=184,
            height=29,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self.view_menu.pack(side="right", padx=6, pady=6)
        self.view_menu.set("Yan Yana (Fark Vurgulu)")

        ctk.CTkButton(
            ctrl_bar,
            text="Sonraki Fark ▶",
            command=lambda: self.jump_diff(1),
            width=106,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        ).pack(side="right", padx=2, pady=6)

        ctk.CTkButton(
            ctrl_bar,
            text="◀ Önceki Fark",
            command=lambda: self.jump_diff(-1),
            width=104,
            height=29,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=2, pady=6)

        # 3) Ana Bölünmüş Gövde: Sol Sayfa Listesi + Sağ Görsel & Metin Fark Alanı
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 10))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        left_sidebar = ctk.CTkFrame(
            body,
            width=230,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        left_sidebar.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        left_sidebar.grid_propagate(False)
        left_sidebar.pack_propagate(False)

        self.var_only_changed = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            left_sidebar,
            text="Yalnızca fark olan sayfalar",
            variable=self.var_only_changed,
            command=self._populate_page_list,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=10, pady=(10, 6))

        self.page_list_scroll = ctk.CTkScrollableFrame(
            left_sidebar,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.page_list_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        right_pane = ctk.CTkFrame(body, fg_color="transparent")
        right_pane.grid(row=0, column=1, sticky="nsew")
        right_pane.grid_columnconfigure(0, weight=1)
        right_pane.grid_rowconfigure(0, weight=3)
        right_pane.grid_rowconfigure(1, weight=1)

        # Görsel Yan Yana Karşılaştırma Çerçevesi
        self.visual_wrap = ctk.CTkFrame(
            right_pane,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self.visual_wrap.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        self.visual_wrap.grid_columnconfigure((0, 1), weight=1)
        self.visual_wrap.grid_rowconfigure(1, weight=1)

        self.lbl_pane_a = ctk.CTkLabel(
            self.visual_wrap,
            text="1. Belge (Referans / Eski — Silinenler Kırmızı)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["rose_text"],
        )
        self.lbl_pane_a.grid(row=0, column=0, sticky="w", padx=12, pady=(6, 2))

        self.lbl_pane_b = ctk.CTkLabel(
            self.visual_wrap,
            text="2. Belge (Yeni — Eklenenler Yeşil)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["sage_text"],
        )
        self.lbl_pane_b.grid(row=0, column=1, sticky="w", padx=12, pady=(6, 2))

        pane_a_box = tk.Frame(self.visual_wrap, bg=COLORS["canvas_bg"], bd=1, relief="flat")
        pane_a_box.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=(0, 8))
        pane_a_box.grid_columnconfigure(0, weight=1)
        pane_a_box.grid_rowconfigure(0, weight=1)
        self.canvas_a = tk.Canvas(pane_a_box, bg=COLORS["canvas_bg"], bd=0, highlightthickness=0)
        self.canvas_a.grid(row=0, column=0, sticky="nsew")
        self.vbar_a = ttk.Scrollbar(pane_a_box, orient="vertical", command=self._scroll_both_y)
        self.vbar_a.grid(row=0, column=1, sticky="ns")
        self.canvas_a.configure(yscrollcommand=self._on_canvas_a_yscroll)

        self.pane_b_box = tk.Frame(self.visual_wrap, bg=COLORS["canvas_bg"], bd=1, relief="flat")
        self.pane_b_box.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=(0, 8))
        self.pane_b_box.grid_columnconfigure(0, weight=1)
        self.pane_b_box.grid_rowconfigure(0, weight=1)
        self.canvas_b = tk.Canvas(self.pane_b_box, bg=COLORS["canvas_bg"], bd=0, highlightthickness=0)
        self.canvas_b.grid(row=0, column=0, sticky="nsew")
        self.vbar_b = ttk.Scrollbar(self.pane_b_box, orient="vertical", command=self._scroll_both_y)
        self.vbar_b.grid(row=0, column=1, sticky="ns")
        self.canvas_b.configure(yscrollcommand=self._on_canvas_b_yscroll)

        self.canvas_a.bind("<MouseWheel>", self._on_dual_wheel)
        self.canvas_b.bind("<MouseWheel>", self._on_dual_wheel)
        self.visual_wrap.bind("<Configure>", self._on_visual_resize)

        # Alt Satır Bazlı Metin Farkları Kutusu
        diff_card = ctk.CTkFrame(
            right_pane,
            height=175,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        diff_card.grid(row=1, column=0, sticky="nsew")
        diff_card.grid_columnconfigure(0, weight=1)
        diff_card.grid_rowconfigure(1, weight=1)

        self.lbl_diff_header = ctk.CTkLabel(
            diff_card,
            text="Satır Bazlı Metin Farkları",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_diff_header.grid(row=0, column=0, sticky="ew", padx=12, pady=(6, 2))

        txt_wrap = tk.Frame(diff_card, bg=COLORS["input_bg"])
        txt_wrap.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        txt_wrap.grid_columnconfigure(0, weight=1)
        txt_wrap.grid_rowconfigure(0, weight=1)

        is_dark = self._is_dark_ui()
        self.diff_text = tk.Text(
            txt_wrap,
            height=6,
            wrap="word",
            bd=0,
            padx=10,
            pady=6,
            font=("Consolas", 10),
            bg=COLORS["input_bg"],
            fg=COLORS["text_main"],
            insertbackground=COLORS["text_main"],
            state="disabled",
        )
        self.diff_text.grid(row=0, column=0, sticky="nsew")
        diff_sb = ttk.Scrollbar(txt_wrap, orient="vertical", command=self.diff_text.yview)
        diff_sb.grid(row=0, column=1, sticky="ns")
        self.diff_text.configure(yscrollcommand=diff_sb.set)

        self.diff_text.tag_configure(
            "del",
            foreground="#FCA5A5" if is_dark else "#991B1B",
            background="#450A0A" if is_dark else "#FEE2E2",
        )
        self.diff_text.tag_configure(
            "add",
            foreground="#86EFAC" if is_dark else "#166534",
            background="#052E16" if is_dark else "#DCFCE7",
        )
        self.diff_text.tag_configure("muted", foreground=COLORS["text_muted"])
        self.diff_text.tag_configure("note", foreground=COLORS["peach_accent"])

    # ── Senkronize Kaydırma & Görünüm Kontrolleri ──

    def _scroll_both_y(self, *args):
        self._syncing_scroll = True
        try:
            self.canvas_a.yview(*args)
            self.canvas_b.yview(*args)
        finally:
            self._syncing_scroll = False

    def _on_canvas_a_yscroll(self, first: str, last: str):
        self.vbar_a.set(first, last)
        if not self._syncing_scroll:
            self._syncing_scroll = True
            try:
                self.canvas_b.yview_moveto(first)
                self.vbar_b.set(first, last)
            finally:
                self._syncing_scroll = False

    def _on_canvas_b_yscroll(self, first: str, last: str):
        self.vbar_b.set(first, last)
        if not self._syncing_scroll:
            self._syncing_scroll = True
            try:
                self.canvas_a.yview_moveto(first)
                self.vbar_a.set(first, last)
            finally:
                self._syncing_scroll = False

    def _on_dual_wheel(self, event):
        steps = int(-1 * (event.delta / 120)) or (-1 if event.delta > 0 else 1)
        self._syncing_scroll = True
        try:
            self.canvas_a.yview_scroll(steps, "units")
            self.canvas_b.yview_scroll(steps, "units")
        finally:
            self._syncing_scroll = False
        return "break"

    def _on_visual_resize(self, _event=None):
        if not self._fit_width or self.report is None:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(90, self._redraw_current_page)

    def _on_view_mode_select(self, choice: str):
        if "Üst Üste" in choice:
            self._view_mode = "overlay"
        elif "Saf" in choice:
            self._view_mode = "side_clean"
        else:
            self._view_mode = "side_highlight"
        self._redraw_current_page()

    def _adjust_zoom(self, factor: float):
        self._fit_width = False
        self.zoom_scale = max(0.35, min(3.0, round(self.zoom_scale * factor, 2)))
        self.lbl_zoom.configure(text=f"{int(self.zoom_scale * 100)}%")
        self._redraw_current_page()

    def fit_to_width(self):
        self._fit_width = True
        self.lbl_zoom.configure(text="Sığdır")
        self._redraw_current_page()

    # ── Belge Seçimi & Arka Plan Karşılaştırma ──

    def _resolve_pdf_auth(self, path: str, given_pw: str | None) -> tuple[bool, str | None]:
        info = inspect_pdf_security(path, password=given_pw)
        if not info["needs_pass"] or info["authenticated"]:
            return True, given_pw
        pw = prompt_pdf_password(
            self,
            os.path.basename(path),
            validator=lambda cand: inspect_pdf_security(path, password=cand)["authenticated"],
        )
        if not pw:
            return False, None
        return True, pw

    def set_pdf_a(self, path: str, *, password: str | None = None, auto_compare: bool = True) -> bool:
        ok, pw = self._resolve_pdf_auth(path, password)
        if not ok:
            return False
        self.path_a = os.path.abspath(path)
        self.pw_a = pw
        self.lbl_file_a.configure(text=os.path.basename(path), text_color=COLORS["text_main"])
        if auto_compare and self.path_a and self.path_b:
            self.start_comparison()
        return True

    def set_pdf_b(self, path: str, *, password: str | None = None, auto_compare: bool = True) -> bool:
        ok, pw = self._resolve_pdf_auth(path, password)
        if not ok:
            return False
        self.path_b = os.path.abspath(path)
        self.pw_b = pw
        self.lbl_file_b.configure(text=os.path.basename(path), text_color=COLORS["text_main"])
        if auto_compare and self.path_a and self.path_b:
            self.start_comparison()
        return True

    def pick_pdf_a(self):
        if self._is_comparing:
            return
        p = filedialog.askopenfilename(title="1. PDF (Referans / Eski) Seçin", filetypes=[("PDF Dosyaları", "*.pdf")], parent=self)
        if p:
            self.set_pdf_a(p)

    def pick_pdf_b(self):
        if self._is_comparing:
            return
        p = filedialog.askopenfilename(title="2. PDF (Karşılaştırılan / Yeni) Seçin", filetypes=[("PDF Dosyaları", "*.pdf")], parent=self)
        if p:
            self.set_pdf_b(p)

    def swap_documents(self):
        if self._is_comparing:
            return
        self.path_a, self.path_b = self.path_b, self.path_a
        self.pw_a, self.pw_b = self.pw_b, self.pw_a
        self.lbl_file_a.configure(
            text=os.path.basename(self.path_a) if self.path_a else "1. belge seçilmedi",
            text_color=COLORS["text_main"] if self.path_a else COLORS["text_muted"],
        )
        self.lbl_file_b.configure(
            text=os.path.basename(self.path_b) if self.path_b else "2. belge seçilmedi",
            text_color=COLORS["text_main"] if self.path_b else COLORS["text_muted"],
        )
        if self.path_a and self.path_b:
            self.start_comparison()

    def _close_open_docs(self):
        for attr in ("_doc_a", "_doc_b"):
            d = getattr(self, attr, None)
            if d is not None:
                try:
                    d.close()
                except Exception:
                    pass
                setattr(self, attr, None)
        self._pair_cache.clear()
        self._photo_refs.clear()

    def start_comparison(self):
        if self._is_comparing:
            return
        if not self.path_a or not os.path.isfile(self.path_a):
            messagebox.showinfo("Bilgi", "Lütfen önce 1. PDF (Referans / Eski) belgesini seçin.", parent=self)
            return
        if not self.path_b or not os.path.isfile(self.path_b):
            messagebox.showinfo("Bilgi", "Lütfen 2. PDF (Karşılaştırılan / Yeni) belgesini seçin.", parent=self)
            return

        self._close_open_docs()
        self._is_comparing = True
        self._compare_gen += 1
        gen = self._compare_gen
        ev = threading.Event()
        self._cancel_event = ev
        pa, pb = self.path_a, self.path_b
        pwa, pwb = self.pw_a, self.pw_b

        self.btn_compare.configure(state="disabled", text="Taranıyor...")
        self.lbl_summary.configure(text="Sayfalar karşılaştırılıyor, lütfen bekleyin...")
        self.dispatcher.begin_work()

        def worker():
            try:
                rep = compare_pdf_documents(
                    pa,
                    pb,
                    password_a=pwa,
                    password_b=pwb,
                    cancel_event=ev,
                    progress_cb=lambda cur, tot: self.dispatcher.post(self._on_progress, gen, cur, tot),
                )
                self.dispatcher.post(self._on_compare_done, gen, rep, "")
            except Exception as exc:
                self.dispatcher.post(self._on_compare_done, gen, None, str(exc))
            finally:
                self.dispatcher.post(self.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_progress(self, gen: int, cur: int, tot: int):
        if self._closed or gen != self._compare_gen or not self.winfo_exists():
            return
        self.lbl_summary.configure(text=f"Karşılaştırılıyor: Sayfa {cur} / {tot}...")

    def _on_compare_done(self, gen: int, report: dict | None, err: str):
        if self._closed or gen != self._compare_gen or not self.winfo_exists():
            return
        self._is_comparing = False
        self._cancel_event = None
        self.btn_compare.configure(state="normal", text="🔍 Karşılaştır")

        if err or report is None:
            self.lbl_summary.configure(text="Karşılaştırma tamamlanamadı.")
            if err and "iptal" not in err.lower():
                messagebox.showerror("Karşılaştırma Hatası", err, parent=self)
            return

        try:
            self._doc_a = pymupdf.open(report["path_a"])
            if self._doc_a.needs_pass and self.pw_a:
                self._doc_a.authenticate(self.pw_a)
            self._doc_b = pymupdf.open(report["path_b"])
            if self._doc_b.needs_pass and self.pw_b:
                self._doc_b.authenticate(self.pw_b)
        except Exception as exc:
            messagebox.showerror("Hata", f"Belgeler görüntüleme için açılamadı:\n{exc}", parent=self)
            return

        self.report = report
        changed_n = len(report["changed_pages"])
        if changed_n == 0:
            self.lbl_summary.configure(
                text=f"✓ İki PDF birebir aynı ({report['max_pages']} sayfa • %100 benzerlik)."
            )
        else:
            self.lbl_summary.configure(
                text=(
                    f"Toplam {report['max_pages']} sayfa  •  "
                    f"{report['modified_count']} değişen  •  "
                    f"+{report['added_pages_count']} yeni  •  "
                    f"-{report['removed_pages_count']} silinen  •  "
                    f"Benzerlik: %{report['overall_similarity_pct']:.1f}"
                )
            )

        self._populate_page_list()
        first_target = report["changed_pages"][0] if report["changed_pages"] else 0
        self.select_page(first_target)

    def _populate_page_list(self):
        for w in self.page_list_scroll.winfo_children():
            w.destroy()
        self._page_row_btns.clear()
        if not self.report:
            return

        only_diff = bool(self.var_only_changed.get())
        shown = 0
        for p in self.report["pages"]:
            idx = p["page_idx"]
            st = p["status"]
            if only_diff and st == "identical":
                continue
            shown += 1
            if st == "identical":
                badge = f"S. {idx + 1}   ✓ Aynı"
                txt_col = COLORS["text_muted"]
            elif st == "added_page":
                badge = f"S. {idx + 1}   + Yeni Sayfa"
                txt_col = COLORS["sage_text"]
            elif st == "removed_page":
                badge = f"S. {idx + 1}   − Silindi"
                txt_col = COLORS["rose_text"]
            else:
                badge = f"S. {idx + 1}   ● Değişti (-{p['removed_count']}/+{p['added_count']})"
                txt_col = COLORS["peach_accent"]

            btn = ctk.CTkButton(
                self.page_list_scroll,
                text=badge,
                anchor="w",
                height=30,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold" if st != "identical" else "normal"),
                fg_color=COLORS["peach_bg"] if idx == self.current_page_idx else "transparent",
                hover_color=COLORS["tab_hover"],
                text_color=txt_col,
                command=lambda i=idx: self.select_page(i),
            )
            btn.pack(fill="x", padx=2, pady=2)
            self._page_row_btns[idx] = btn

        if shown == 0:
            ctk.CTkLabel(
                self.page_list_scroll,
                text="Farklı sayfa bulunamadı.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_muted"],
            ).pack(pady=18)

    def select_page(self, page_idx: int):
        if not self.report or not (0 <= page_idx < self.report["max_pages"]):
            return
        prev = self.current_page_idx
        self.current_page_idx = page_idx
        if prev in self._page_row_btns and self._page_row_btns[prev].winfo_exists():
            self._page_row_btns[prev].configure(fg_color="transparent")
        if page_idx in self._page_row_btns and self._page_row_btns[page_idx].winfo_exists():
            self._page_row_btns[page_idx].configure(fg_color=COLORS["peach_bg"])
        self._redraw_current_page()
        self._populate_diff_text_box(page_idx)

    def jump_diff(self, step: int):
        if not self.report or not self.report["changed_pages"]:
            return
        ch = self.report["changed_pages"]
        if step > 0:
            nxt = next((p for p in ch if p > self.current_page_idx), ch[0])
        else:
            nxt = next((p for p in reversed(ch) if p < self.current_page_idx), ch[-1])
        self.select_page(nxt)

    def _get_cached_pair(self, page_idx: int, dpi: int, hl: bool) -> dict:
        key = (page_idx, dpi, hl)
        cached = self._pair_cache.get(key)
        if cached is not None:
            self._pair_cache.move_to_end(key)
            return cached
        res = render_comparison_page_pair(
            self._doc_a,
            self._doc_b,
            page_idx,
            dpi=dpi,
            highlight_changes=hl,
        )
        self._pair_cache[key] = res
        while len(self._pair_cache) > 14:
            self._pair_cache.popitem(last=False)
        return res

    def _redraw_current_page(self):
        self._resize_job = None
        if self._closed or not self.report or self._doc_a is None or self._doc_b is None:
            return

        overlay_only = self._view_mode == "overlay"
        hl = self._view_mode == "side_highlight"

        if overlay_only:
            self.pane_b_box.grid_remove()
            self.lbl_pane_b.grid_remove()
            self.visual_wrap.grid_columnconfigure(0, weight=1)
            self.visual_wrap.grid_columnconfigure(1, weight=0)
            self.lbl_pane_a.configure(
                text=f"Sayfa {self.current_page_idx + 1} — Üst Üste Fark Katmanı (Kırmızı: Silinen • Yeşil: Eklenen)",
                text_color=COLORS["text_main"],
            )
        else:
            self.visual_wrap.grid_columnconfigure((0, 1), weight=1)
            self.lbl_pane_b.grid()
            self.pane_b_box.grid()
            self.lbl_pane_a.configure(
                text=f"1. Belge (Eski): {self.report['name_a']} — Sayfa {self.current_page_idx + 1}",
                text_color=COLORS["rose_text"],
            )
            self.lbl_pane_b.configure(
                text=f"2. Belge (Yeni): {self.report['name_b']} — Sayfa {self.current_page_idx + 1}",
                text_color=COLORS["sage_text"],
            )

        self.update_idletasks()
        avail_w = max(240, self.canvas_a.winfo_width() - 24)
        base_dpi = 110 if self._fit_width else max(54, min(220, int(round(105 * self.zoom_scale))))
        pair = self._get_cached_pair(self.current_page_idx, base_dpi, hl)

        im_left = pair["overlay_img"] if overlay_only else pair["img_a"]
        im_right = pair["img_b"]

        def _scale_for_pane(im: Image.Image) -> Image.Image:
            if self._fit_width:
                ratio = avail_w / max(1, im.width)
                nh = max(40, int(round(im.height * ratio)))
                return im.resize((avail_w, nh), Image.Resampling.LANCZOS)
            return im

        disp_l = _scale_for_pane(im_left)
        ph_l = ImageTk.PhotoImage(disp_l)
        self._photo_refs = [ph_l]

        self.canvas_a.delete("all")
        cx_a = max(disp_l.width // 2 + 12, self.canvas_a.winfo_width() // 2)
        self.canvas_a.create_image(cx_a, 12, anchor="n", image=ph_l)
        self.canvas_a.configure(scrollregion=(0, 0, max(cx_a * 2, disp_l.width + 24), disp_l.height + 24))

        if not overlay_only:
            disp_r = _scale_for_pane(im_right)
            ph_r = ImageTk.PhotoImage(disp_r)
            self._photo_refs.append(ph_r)
            self.canvas_b.delete("all")
            cx_b = max(disp_r.width // 2 + 12, self.canvas_b.winfo_width() // 2)
            self.canvas_b.create_image(cx_b, 12, anchor="n", image=ph_r)
            self.canvas_b.configure(scrollregion=(0, 0, max(cx_b * 2, disp_r.width + 24), disp_r.height + 24))

        self._scroll_both_y("moveto", 0.0)

    def _populate_diff_text_box(self, page_idx: int):
        if not self.report:
            return
        p = self.report["pages"][page_idx]
        self.lbl_diff_header.configure(
            text=(
                f"Sayfa {page_idx + 1} Metin & Görsel Analizi  •  "
                f"Silinen: {p['removed_count']} satır  •  Eklenen: {p['added_count']} satır  •  "
                f"Görsel Fark: %{p['visual_diff_pct']:.2f}  •  Benzerlik: %{p['similarity_pct']:.1f}"
            )
        )
        self.diff_text.configure(state="normal")
        self.diff_text.delete("1.0", "end")
        d_lines = p.get("diff_lines") or []
        if not d_lines:
            self.diff_text.insert("end", "✓ Bu sayfada metin veya görsel fark bulunmadı.", "muted")
        else:
            for sym, txt in d_lines:
                if sym == "-":
                    self.diff_text.insert("end", f"− {txt}\n", "del")
                elif sym == "+":
                    self.diff_text.insert("end", f"+ {txt}\n", "add")
                elif sym == "~":
                    self.diff_text.insert("end", f"◆ {txt}\n", "note")
                else:
                    self.diff_text.insert("end", f"  {txt}\n", "muted")
        self.diff_text.configure(state="disabled")

    def export_report_dialog(self):
        if not self.report:
            messagebox.showinfo("Bilgi", "Önce iki PDF dosyasını karşılaştırın.", parent=self)
            return
        out = filedialog.asksaveasfilename(
            title="Karşılaştırma Raporunu Kaydet",
            defaultextension=".md",
            initialfile="pdf_karsilastirma_raporu.md",
            filetypes=[("Markdown Raporu", "*.md"), ("Metin Dosyası", "*.txt")],
            parent=self,
        )
        if not out:
            return
        try:
            md = format_comparison_report_markdown(self.report)
            with open(out, "w", encoding="utf-8") as f:
                f.write(md)
            messagebox.showinfo("Kaydedildi", f"Karşılaştırma raporu kaydedildi:\n{out}", parent=self)
        except Exception as exc:
            messagebox.showerror("Hata", f"Rapor kaydedilemedi:\n{exc}", parent=self)

    def open_ai_comparison_commentary(self):
        """Karşılaştırma farklarını mevcut AI anahtarıyla özetleyen ve [S.N] atıflarıyla sayfaya zıplayan pencereyi açar."""
        if not self.report:
            messagebox.showinfo("Bilgi", "Önce iki PDF dosyasını karşılaştırın.", parent=self)
            return
        app = self._master_app
        if app is None or not hasattr(app, "translation_config"):
            messagebox.showwarning("AI Kullanılamıyor", "AI yapılandırmasına erişilemedi.", parent=self)
            return
        if not app.translation_config.is_ready():
            messagebox.showwarning("AI Ayarı Gerekli", "Önce AI Ayarlarından API anahtarı girin veya yerel Ollama seçin.", parent=self)
            app.open_translation_settings()
            return

        if self._ai_comment_win is not None and self._ai_comment_win.winfo_exists():
            self._ai_comment_win.lift()
            self._ai_comment_win.focus_force()
            return

        win = ctk.CTkToplevel(self)
        win.title("AI Fark Analizi & Risk Yorumu")
        win.geometry("680x520")
        win.minsize(520, 380)
        win.configure(fg_color=COLORS["bg_main"])
        win.transient(self)
        self._ai_comment_win = win
        dark = self._is_dark_ui()

        lbl_st = ctk.CTkLabel(
            win,
            text="⏳ Farklar Yapay Zekâ tarafından analiz ediliyor...",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        lbl_st.pack(fill="x", padx=14, pady=(12, 6))

        wrap = tk.Frame(win, bg=COLORS["input_bg"], highlightbackground=COLORS["border"], highlightthickness=1)
        wrap.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        txt = tk.Text(
            wrap,
            wrap="word",
            bd=0,
            padx=12,
            pady=10,
            spacing2=2,
            spacing3=3,
            font=(FONT_FAMILY, 11),
            bg=COLORS["input_bg"],
            fg=COLORS["text_main"],
            state="disabled",
        )
        txt.grid(row=0, column=0, sticky="nsew")
        self._ai_comment_status = lbl_st
        self._ai_comment_text = txt
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        sb.grid(row=0, column=1, sticky="ns")
        txt.configure(yscrollcommand=sb.set)
        txt.tag_configure(
            "citation",
            font=(FONT_FAMILY, 10, "bold"),
            foreground="#C7D2FE" if dark else "#3730A3",
            background="#312E81" if dark else "#EEF2FF",
            underline=True,
        )
        txt.tag_bind("citation", "<Enter>", lambda _e: txt.configure(cursor="hand2"))
        txt.tag_bind("citation", "<Leave>", lambda _e: txt.configure(cursor="arrow"))

        result_holder = {"text": ""}

        def _copy_ai():
            if result_holder["text"]:
                win.clipboard_clear()
                win.clipboard_append(result_holder["text"])
                lbl_st.configure(text="✓ AI yorumu panoya kopyalandı.")

        def _close_ai():
            self._ai_comment_gen += 1
            if self._ai_comment_cancel is not None:
                self._ai_comment_cancel.set()
                self._ai_comment_cancel = None
            try:
                win.destroy()
            except Exception:
                pass
            self._ai_comment_win = None

        btm = ctk.CTkFrame(win, fg_color="transparent")
        btm.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(
            btm, text="📋 Kopyala", width=92, height=30, corner_radius=7,
            fg_color=COLORS["sand_bg"], hover_color=COLORS["sand_hover"], text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), command=_copy_ai,
        ).pack(side="left")
        ctk.CTkButton(
            btm, text="Kapat", width=82, height=30, corner_radius=7,
            fg_color=COLORS["peach_bg"], hover_color=COLORS["peach_hover"], text_color=COLORS["peach_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), command=_close_ai,
        ).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", _close_ai)

        self._ai_comment_gen += 1
        gen = self._ai_comment_gen
        cancel_ev = threading.Event()
        self._ai_comment_cancel = cancel_ev
        sys_p, usr_p = build_compare_ai_prompts(self.report)
        pid = app.translation_config.active_provider
        pcfg = app.translation_config.get_provider_config(pid)

        def _on_chunk(g, ch):
            if g != self._ai_comment_gen or self._closed or not win.winfo_exists():
                return
            result_holder["text"] += ch
            txt.configure(state="normal")
            txt.insert("end", ch)
            txt.see("end")
            txt.configure(state="disabled")

        def _on_done(g, full_txt):
            if g != self._ai_comment_gen or self._closed or not win.winfo_exists():
                return
            final = (full_txt or result_holder["text"]).strip()
            result_holder["text"] = final
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            pos = 0
            for idx_c, c in enumerate(parse_page_citations(final)):
                if c["start"] > pos:
                    txt.insert("end", final[pos : c["start"]])
                tn = f"cmp_cite_{idx_c}"
                txt.insert("end", c["label"], ("citation", tn))
                pg_i = int(c["page_idx"])
                txt.tag_bind(tn, "<Button-1>", lambda _e, p=pg_i: (self.select_page(p), self.lift()))
                pos = c["end"]
            if pos < len(final):
                txt.insert("end", final[pos:])
            txt.configure(state="disabled")
            lbl_st.configure(text="✓ AI fark analizi tamamlandı • [S.N] atıflarına tıklayarak sayfaya gidin.")

        def _on_err(g, err_s):
            if g != self._ai_comment_gen or self._closed or not win.winfo_exists():
                return
            lbl_st.configure(text="⚠ AI analizi alınamadı.")
            txt.configure(state="normal")
            txt.insert("end", f"\n⚠ {err_s}\n")
            txt.configure(state="disabled")

        self.dispatcher.begin_work()

        def _worker():
            try:
                full = app.translator_service.stream_chat(
                    provider=pid,
                    provider_cfg=pcfg,
                    system_prompt=sys_p,
                    messages=[{"role": "user", "content": usr_p}],
                    temperature=0.2,
                    max_tokens=3072,
                    on_chunk=lambda ch: self.dispatcher.post(_on_chunk, gen, ch),
                    cancel_event=cancel_ev,
                )
                if not cancel_ev.is_set():
                    self.dispatcher.post(_on_done, gen, full)
            except Exception as exc:
                if not cancel_ev.is_set():
                    self.dispatcher.post(_on_err, gen, str(exc))
            finally:
                self.dispatcher.post(self.dispatcher.end_work)

        threading.Thread(target=_worker, name="pdfpro-compare-ai", daemon=True).start()

    def _on_close(self):
        if self._closed:
            return
        self._closed = True
        self._compare_gen += 1
        self._ai_comment_gen += 1
        if self._ai_comment_cancel is not None:
            self._ai_comment_cancel.set()
            self._ai_comment_cancel = None
        if self._ai_comment_win is not None:
            try:
                if self._ai_comment_win.winfo_exists():
                    self._ai_comment_win.destroy()
            except Exception:
                pass
            self._ai_comment_win = None
        if self._cancel_event is not None:
            self._cancel_event.set()
        for attr in ("_resize_job", "_crisp_icon_job"):
            jid = getattr(self, attr, None)
            if jid is not None:
                try:
                    self.after_cancel(jid)
                except Exception:
                    pass
                setattr(self, attr, None)
        self.dispatcher.stop()
        self._close_open_docs()
        try:
            self.destroy()
        except Exception:
            pass
