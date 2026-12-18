"""Yapay Zekâ Destekli El Yazısı Notları → Düz Metin Dönüştürme İletişim Penceresi."""

from __future__ import annotations

from collections.abc import Callable
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image, ImageTk

from pdf_editor.config.theme import COLORS, FONT_FAMILY, get_resource_path
from pdf_editor.core.handwriting_ocr import (
    HANDWRITING_LANG_HINTS,
    HANDWRITING_MODES,
    format_handwriting_results_text,
    prepare_handwriting_pil_for_ai,
    transcribe_handwriting_image,
    transcribe_pdf_handwriting_pages,
)
from pdf_editor.core.header_footer import parse_page_range_spec
from pdf_editor.services.translator import (
    TRANSLATOR_PROVIDERS,
    TranslationConfigManager,
    trigger_cancel_event,
)
from pdf_editor.ui.widgets import ModernTooltip, UiDispatcher


class HandwritingOcrDialog(ctk.CTkToplevel):
    """El yazısı notları mevcut AI anahtarıyla okuyup kopyalanabilir/eklenebilir düz metne çevirir."""

    def __init__(
        self,
        master,
        *,
        pdf_path: str | None = None,
        total_pages: int = 1,
        current_page_idx: int = 0,
        display_title: str = "",
        region_pil: Image.Image | None = None,
        anchor_disp_rect: tuple[float, float, float, float] | None = None,
        source_pdf_bytes_provider: Callable[[], bytes | None] | None = None,
        password: str | None = None,
        config_mgr: TranslationConfigManager | None = None,
        auto_start: bool = True,
        on_open_ai_settings: Callable[[], None] | None = None,
        on_insert_freetext: Callable[[int, str, tuple[float, float, float, float] | None], None] | None = None,
        on_insert_sticky: Callable[[int, str, tuple[float, float, float, float] | None], None] | None = None,
        on_send_study_notes: Callable[[str], None] | None = None,
        on_embed_search_layer: Callable[[list[tuple[int, str]], tuple[float, float, float, float] | None], None] | None = None,
    ):
        super().__init__(master)
        self.pdf_path = pdf_path
        self.total_pages = max(1, int(total_pages))
        self.current_page_idx = max(0, min(int(current_page_idx), self.total_pages - 1))
        self.display_title = display_title.strip() or (os.path.basename(pdf_path) if pdf_path else "Belge")
        self._region_pil: Image.Image | None = region_pil.copy() if region_pil is not None else None
        self._anchor_disp_rect = anchor_disp_rect
        self._bytes_provider = source_pdf_bytes_provider
        self.password = password
        self._config_mgr = config_mgr

        self.on_open_ai_settings = on_open_ai_settings
        self.on_insert_freetext = on_insert_freetext
        self.on_insert_sticky = on_insert_sticky
        self.on_send_study_notes = on_send_study_notes
        self.on_embed_search_layer = on_embed_search_layer

        self.title(f"El Yazısı → Düz Metin (AI OCR) — {self.display_title}")
        self.geometry("930x660")
        self.minsize(810, 560)
        self.configure(fg_color=COLORS["bg_main"])
        self.transient(master)

        try:
            ico_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.ico"))
            if os.path.isfile(ico_p):
                self.after(200, lambda p=ico_p: self.iconbitmap(p) if self.winfo_exists() else None)
        except Exception:
            pass

        self.dispatcher = UiDispatcher(self)
        self._busy: bool = False
        self._closed: bool = False
        self._gen: int = 0
        self._cancel_event: threading.Event | None = None
        self._preview_photo: ImageTk.PhotoImage | None = None
        self._preview_pil: Image.Image | None = self._region_pil.copy() if self._region_pil is not None else None
        self._last_results: list[tuple[int, str, str]] = []

        self._mode_label_to_key = {lbl: k for k, lbl, _d in HANDWRITING_MODES}
        self._lang_label_to_key = {lbl: k for k, lbl in HANDWRITING_LANG_HINTS}

        self.mode_var = ctk.StringVar(value=HANDWRITING_MODES[0][1])
        self.lang_var = ctk.StringVar(value=HANDWRITING_LANG_HINTS[0][1])
        self.scope_var = ctk.StringVar(value="region" if self._region_pil is not None else "current")
        self.range_var = ctk.StringVar(value=str(self.current_page_idx + 1))

        self._build_ui()
        self._refresh_ai_badge()
        self._render_preview_image()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: self._on_close() if not self._busy else None)
        self.bind("<FocusIn>", lambda _e: self._refresh_ai_badge())
        self._center_over_master(master)

        if auto_start:
            cfg = self._config_mgr if self._config_mgr is not None else TranslationConfigManager()
            if cfg.is_ready():
                self.after(140, self.start_transcription)
            else:
                self._show_missing_key_hint()

    def _center_over_master(self, master):
        try:
            self.update_idletasks()
            mw = max(800, master.winfo_width())
            mh = max(600, master.winfo_height())
            mx = master.winfo_rootx()
            my = master.winfo_rooty()
            w, h = 930, 660
            self.geometry(f"{w}x{h}+{max(20, mx + (mw - w) // 2)}+{max(20, my + (mh - h) // 2)}")
        except Exception:
            pass

    def _build_ui(self):
        # ── Üst Başlık & AI Sağlayıcı Şeridi ──
        hdr = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=0)
        hdr.pack(side="top", fill="x")
        hdr_in = ctk.CTkFrame(hdr, fg_color="transparent")
        hdr_in.pack(fill="x", padx=18, pady=(11, 10))

        title_col = ctk.CTkFrame(hdr_in, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_col,
            text="✍  AI El Yazısı → Düz Metin (OCR)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=17, weight="bold"),
            text_color=COLORS["text_main"],
            anchor="w",
        ).pack(anchor="w")
        scope_txt = (
            f"Seçilen Bölge • Sayfa {self.current_page_idx + 1}"
            if self._region_pil is not None
            else f"Sayfa / Belge Modu • {self.display_title} ({self.total_pages} sayfa)"
        )
        ctk.CTkLabel(
            title_col,
            text=scope_txt,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(anchor="w")

        right_hdr = ctk.CTkFrame(hdr_in, fg_color="transparent")
        right_hdr.pack(side="right")

        self.lbl_ai_badge = ctk.CTkLabel(
            right_hdr,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["sage_text"],
            padx=10,
        )
        self.lbl_ai_badge.pack(side="left")

        self.btn_ai_settings = ctk.CTkButton(
            right_hdr,
            text="⚙ AI Ayarları",
            width=108,
            height=30,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._handle_open_settings,
        )
        self.btn_ai_settings.pack(side="left")
        ModernTooltip(self.btn_ai_settings, "Mevcut Gemini / OpenAI / Claude / Ollama anahtarını ve modeli düzenle")

        tk.Frame(self, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(side="top", fill="x")

        # ── Ana İki Sütun Gövde ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(side="top", fill="both", expand=True, padx=14, pady=12)

        left_pane = ctk.CTkFrame(
            body,
            width=318,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        left_pane.pack(side="left", fill="y", padx=(0, 12))
        left_pane.pack_propagate(False)

        right_pane = ctk.CTkFrame(
            body,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        right_pane.pack(side="right", fill="both", expand=True)

        self._build_left_controls(left_pane)
        self._build_right_editor(right_pane)

    def _build_left_controls(self, pane):
        ctk.CTkLabel(
            pane,
            text="Kaynak Görüntü & Ayarlar",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        self.preview_box = tk.Canvas(
            pane,
            width=292,
            height=190,
            bg=COLORS["canvas_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.preview_box.pack(padx=12, pady=(0, 10))
        self.preview_box.bind("<Configure>", lambda _e: self._render_preview_image())

        # Dönüştürme Modu
        ctk.CTkLabel(
            pane,
            text="Dönüştürme Biçimi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=12)
        ctk.CTkOptionMenu(
            pane,
            values=[m[1] for m in HANDWRITING_MODES],
            variable=self.mode_var,
            height=30,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        ).pack(fill="x", padx=12, pady=(2, 8))

        # Dil İpucu
        ctk.CTkLabel(
            pane,
            text="Dil İpucu:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=12)
        ctk.CTkOptionMenu(
            pane,
            values=[lh[1] for lh in HANDWRITING_LANG_HINTS],
            variable=self.lang_var,
            height=30,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(fill="x", padx=12, pady=(2, 8))

        # Kaynak Kapsamı (Bölge / Aktif Sayfa / Özel Aralık)
        if self._region_pil is None:
            ctk.CTkLabel(
                pane,
                text="Taranacak Sayfa:",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                text_color=COLORS["text_muted"],
                anchor="w",
            ).pack(fill="x", padx=12, pady=(2, 2))
            ctk.CTkRadioButton(
                pane,
                text=f"Geçerli Sayfa (S. {self.current_page_idx + 1})",
                variable=self.scope_var,
                value="current",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_main"],
                fg_color=COLORS["peach_accent"],
            ).pack(anchor="w", padx=14, pady=2)

            r_row = ctk.CTkFrame(pane, fg_color="transparent")
            r_row.pack(fill="x", padx=14, pady=(2, 8))
            ctk.CTkRadioButton(
                r_row,
                text="Aralık:",
                width=74,
                variable=self.scope_var,
                value="range",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_main"],
                fg_color=COLORS["peach_accent"],
            ).pack(side="left")
            self.entry_range = ctk.CTkEntry(
                r_row,
                textvariable=self.range_var,
                height=28,
                corner_radius=7,
                placeholder_text="Örn: 1-3, 5",
                fg_color=COLORS["input_bg"],
                border_color=COLORS["sand_border"],
                text_color=COLORS["text_main"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            )
            self.entry_range.pack(side="left", fill="x", expand=True)
            self.entry_range.bind("<FocusIn>", lambda _e: self.scope_var.set("range"))

        # Alt ilerleme + Çalıştır / Durdur
        bottom_left = ctk.CTkFrame(pane, fg_color="transparent")
        bottom_left.pack(side="bottom", fill="x", padx=12, pady=12)

        self.lbl_status = ctk.CTkLabel(
            bottom_left,
            text="Hazır.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
            justify="left",
            wraplength=290,
        )
        self.lbl_status.pack(fill="x", pady=(0, 4))

        self.progress_bar = ctk.CTkProgressBar(
            bottom_left,
            height=8,
            corner_radius=4,
            fg_color=COLORS["sand_bg"],
            progress_color=COLORS["tools_text"],
        )
        self.progress_bar.set(0.0)
        self.progress_bar.pack(fill="x", pady=(0, 10))

        act_row = ctk.CTkFrame(bottom_left, fg_color="transparent")
        act_row.pack(fill="x")
        self.btn_run = ctk.CTkButton(
            act_row,
            text="✨ Metne Çevir" if self._region_pil is None else "🔄 Seçili Modla Çevir",
            height=36,
            corner_radius=8,
            fg_color=COLORS["tools_bg"],
            hover_color=COLORS["tools_hover"],
            border_width=1,
            border_color=COLORS["tools_border"],
            text_color=COLORS["tools_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.start_transcription,
        )
        self.btn_run.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_stop = ctk.CTkButton(
            act_row,
            text="Durdur",
            width=74,
            height=36,
            corner_radius=8,
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            border_width=1,
            border_color=COLORS["rose_border"],
            text_color=COLORS["rose_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            state="disabled",
            command=self._cancel_transcription,
        )
        self.btn_stop.pack(side="right")

    def _build_right_editor(self, pane):
        top = ctk.CTkFrame(pane, fg_color="transparent")
        top.pack(side="top", fill="x", padx=14, pady=(10, 6))

        ctk.CTkLabel(
            top,
            text="Tanınan Düz Metin (Düzenlenebilir)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        self.lbl_metrics = ctk.CTkLabel(
            top,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["sage_text"],
        )
        self.lbl_metrics.pack(side="right")

        self.result_textbox = ctk.CTkTextbox(
            pane,
            corner_radius=10,
            fg_color=COLORS["input_bg"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            wrap="word",
        )
        self.result_textbox.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self.result_textbox.bind("<KeyRelease>", lambda _e: self._update_text_metrics())

        # İki temiz satırlık çıktı aksiyon çubuğu
        actions = ctk.CTkFrame(pane, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=14, pady=(0, 12))

        row1 = ctk.CTkFrame(actions, fg_color="transparent")
        row1.pack(fill="x", pady=(0, 6))

        self.btn_copy = ctk.CTkButton(
            row1,
            text="📋 Panoya Kopyala",
            height=34,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._copy_result,
        )
        self.btn_copy.pack(side="left", padx=(0, 6))

        self.btn_add_freetext = ctk.CTkButton(
            row1,
            text="📝 Metin Kutusu Ekle",
            height=34,
            corner_radius=8,
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._apply_freetext,
        )
        self.btn_add_freetext.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_add_freetext, "Düz metni sayfanın üzerine taşınabilir beyaz metin kutusu olarak ekle (Ctrl+Z destekli)")

        self.btn_add_sticky = ctk.CTkButton(
            row1,
            text="🗒 Yapışkan Not Ekle",
            height=34,
            corner_radius=8,
            fg_color=COLORS["honey_bg"],
            hover_color=COLORS["honey_hover"],
            border_width=1,
            border_color=COLORS["honey_border"],
            text_color=COLORS["honey_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._apply_sticky,
        )
        self.btn_add_sticky.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_add_sticky, "Düz metni PDF sayfasına modern yapışkan not olarak sabitle")

        row2 = ctk.CTkFrame(actions, fg_color="transparent")
        row2.pack(fill="x")

        self.btn_send_notes = ctk.CTkButton(
            row2,
            text="📒 Çalışma Notlarına Ekle",
            height=32,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._apply_study_notes,
        )
        self.btn_send_notes.pack(side="left", padx=(0, 6))

        self.btn_embed_layer = ctk.CTkButton(
            row2,
            text="🔍 PDF'de Aranabilir Yap",
            height=32,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._apply_search_layer,
        )
        self.btn_embed_layer.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_embed_layer, "Görünmez Unicode metin katmanı gömerek el yazısını Ctrl+F aramasında bulunur hale getir")

        self.btn_save_file = ctk.CTkButton(
            row2,
            text="💾 .txt / .md Kaydet",
            height=32,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._export_to_file,
        )
        self.btn_save_file.pack(side="left")

        ctk.CTkButton(
            row2,
            text="Kapat",
            width=78,
            height=32,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_close,
        ).pack(side="right")

    # ── Yapay Zekâ Durumu & Önizleme ──

    def _refresh_ai_badge(self):
        if self._closed or not self.winfo_exists():
            return
        try:
            cfg = self._config_mgr if self._config_mgr is not None else TranslationConfigManager()
            pid = str(cfg.data.get("active_provider") or "gemini")
            p_cfg = cfg.get_provider_config(pid)
            p_lbl = TRANSLATOR_PROVIDERS.get(pid, {}).get("label", pid).split("(")[0].strip()
            mdl = str(p_cfg.get("model") or "").strip()
            if cfg.is_ready():
                self.lbl_ai_badge.configure(
                    text=f"● {p_lbl} ({mdl})" if mdl else f"● {p_lbl}",
                    text_color=COLORS["sage_text"],
                )
            else:
                self.lbl_ai_badge.configure(
                    text="⚠ AI API Anahtarı Gerekli",
                    text_color=COLORS["rose_text"],
                )
        except Exception:
            pass

    def _handle_open_settings(self):
        if self.on_open_ai_settings is not None:
            self.on_open_ai_settings()
        self.after(200, self._refresh_ai_badge)

    def _show_missing_key_hint(self):
        self.lbl_status.configure(
            text="API anahtarı bulunamadı. Sağ üstteki 'AI Ayarları'nı açıp anahtarınızı girin.",
            text_color=COLORS["rose_text"],
        )
        if not self.result_textbox.get("1.0", "end").strip():
            self.result_textbox.insert(
                "1.0",
                "El yazısı OCR özelliği mevcut Yapay Zekâ (Gemini / OpenAI / Claude / Ollama) ayarlarınızı kullanır.\n\n"
                "Sağ üstteki '⚙ AI Ayarları' butonundan API anahtarınızı seçip kaydettikten sonra "
                "sol alttaki '✨ Metne Çevir' düğmesine basabilirsiniz.",
            )

    def _render_preview_image(self):
        if self._closed or not self.winfo_exists():
            return
        cv = self.preview_box
        cv.delete("all")
        cw = max(120, int(cv.winfo_width()))
        ch = max(100, int(cv.winfo_height()))

        im = self._preview_pil
        if im is None:
            cv.create_text(
                cw // 2,
                ch // 2,
                text="Sayfa analizi başlatıldığında\nönizleme burada görünür.",
                fill=COLORS["text_muted"],
                font=(FONT_FAMILY, 10),
                justify="center",
            )
            return

        work = prepare_handwriting_pil_for_ai(im)
        ratio = min((cw - 14) / max(1, work.width), (ch - 14) / max(1, work.height))
        nw = max(16, int(round(work.width * ratio)))
        nh = max(16, int(round(work.height * ratio)))
        thumb = work.resize((nw, nh), Image.Resampling.LANCZOS)
        self._preview_photo = ImageTk.PhotoImage(thumb)
        cv.create_image(cw // 2, ch // 2, anchor="center", image=self._preview_photo)

    def _update_text_metrics(self, provider_label: str = ""):
        txt = self.result_textbox.get("1.0", "end").strip()
        w_cnt = len(txt.split()) if txt else 0
        c_cnt = len(txt)
        parts = [f"{w_cnt} kelime", f"{c_cnt} karakter"]
        if provider_label:
            parts.append(provider_label)
        self.lbl_metrics.configure(text=" • ".join(parts) if txt else "")

    # ── Arka Plan AI El Yazısı OCR Çalıştırıcısı ──

    def _resolve_target_pages(self) -> list[int]:
        if self._region_pil is not None:
            return [self.current_page_idx]
        if self.scope_var.get() == "range":
            spec = (self.range_var.get() or "").strip()
            pages = parse_page_range_spec(spec, self.total_pages)
            if not pages:
                raise ValueError(f"Geçerli aralıkta sayfa bulunamadı (1–{self.total_pages}).")
            return pages
        return [self.current_page_idx]

    def start_transcription(self):
        if self._busy or self._closed:
            return

        mode_code = self._mode_label_to_key.get(self.mode_var.get(), "exact")
        lang_code = self._lang_label_to_key.get(self.lang_var.get(), "auto")

        target_pages: list[int] = [self.current_page_idx]
        pdf_bytes: bytes | None = None
        src_path = self.pdf_path

        if self._region_pil is None:
            try:
                target_pages = self._resolve_target_pages()
            except ValueError as err:
                messagebox.showwarning("Sayfa Aralığı Hatası", str(err), parent=self)
                return
            if self._bytes_provider is not None:
                pdf_bytes = self._bytes_provider()
            if pdf_bytes is None and (not src_path or not os.path.isfile(src_path)):
                messagebox.showwarning("PDF Bulunamadı", "Okunacak geçerli bir PDF kaynağı bulunamadı.", parent=self)
                return

        self._gen += 1
        req_gen = self._gen
        cancel_ev = threading.Event()
        self._cancel_event = cancel_ev
        self._busy = True

        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.progress_bar.set(0.08)
        self.lbl_status.configure(
            text="⏳ Yapay Zekâ el yazısını çözümlüyor...",
            text_color=COLORS["text_main"],
        )

        region_copy = self._region_pil.copy() if self._region_pil is not None else None
        self.dispatcher.begin_work()

        def _worker():
            try:
                if region_copy is not None:
                    diag: dict = {}
                    txt, prov = transcribe_handwriting_image(
                        region_copy,
                        mode=mode_code,
                        lang_hint=lang_code,
                        config_mgr=self._config_mgr,
                        cancel_event=cancel_ev,
                        diagnostics=diag,
                    )
                    if cancel_ev.is_set():
                        self.dispatcher.post(self._on_ocr_cancelled, req_gen)
                        return
                    res_list = [(self.current_page_idx, txt, prov)]
                    self.dispatcher.post(self._on_ocr_success, req_gen, res_list, None)
                else:
                    def _prog(done: int, total: int, msg: str):
                        self.dispatcher.post(self._on_ocr_progress, req_gen, done, total, msg)

                    res_list, preview_pil = transcribe_pdf_handwriting_pages(
                        pdf_path=None if pdf_bytes is not None else src_path,
                        pdf_bytes=pdf_bytes,
                        page_indices=target_pages,
                        mode=mode_code,
                        lang_hint=lang_code,
                        password=self.password,
                        cancel_event=cancel_ev,
                        progress_cb=_prog,
                        config_mgr=self._config_mgr,
                    )
                    if cancel_ev.is_set():
                        self.dispatcher.post(self._on_ocr_cancelled, req_gen)
                        return
                    self.dispatcher.post(self._on_ocr_success, req_gen, res_list, preview_pil)
            except Exception as exc:
                if cancel_ev.is_set():
                    self.dispatcher.post(self._on_ocr_cancelled, req_gen)
                else:
                    kind = str(getattr(exc, "kind", "general"))
                    self.dispatcher.post(self._on_ocr_error, req_gen, str(exc), kind)
            finally:
                self.dispatcher.post(self.dispatcher.end_work)

        threading.Thread(target=_worker, name="pdfpro-hw-ocr", daemon=True).start()

    def _cancel_transcription(self):
        if self._cancel_event is not None:
            trigger_cancel_event(self._cancel_event)
        self.btn_stop.configure(state="disabled")
        self.lbl_status.configure(text="İşlem durduruluyor...", text_color=COLORS["rose_text"])

    def _on_ocr_progress(self, gen: int, done: int, total: int, msg: str):
        if gen != self._gen or self._closed or not self.winfo_exists():
            return
        ratio = max(0.08, min(0.95, (done + 0.25) / max(1, total)))
        self.progress_bar.set(ratio)
        self.lbl_status.configure(text=f"⏳ {msg}", text_color=COLORS["text_main"])

    def _on_ocr_cancelled(self, gen: int):
        if gen != self._gen or self._closed or not self.winfo_exists():
            return
        self._busy = False
        self._cancel_event = None
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.progress_bar.set(0.0)
        self.lbl_status.configure(text="İşlem durduruldu.", text_color=COLORS["rose_text"])

    def _on_ocr_error(self, gen: int, err_msg: str, err_kind: str):
        if gen != self._gen or self._closed or not self.winfo_exists():
            return
        self._busy = False
        self._cancel_event = None
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.progress_bar.set(0.0)
        self.lbl_status.configure(text=f"Hata: {err_msg}", text_color=COLORS["rose_text"])
        if err_kind == "no_key":
            self._show_missing_key_hint()
        else:
            messagebox.showerror("El Yazısı OCR Hatası", err_msg, parent=self)

    def _on_ocr_success(self, gen: int, results: list[tuple[int, str, str]], preview_pil: Image.Image | None):
        if gen != self._gen or self._closed or not self.winfo_exists():
            return
        self._busy = False
        self._cancel_event = None
        self._last_results = list(results)
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.progress_bar.set(1.0)

        if preview_pil is not None and self._region_pil is None:
            self._preview_pil = preview_pil
            self._render_preview_image()

        formatted = format_handwriting_results_text(results)
        self.result_textbox.delete("1.0", "end")
        self.result_textbox.insert("1.0", formatted)
        prov_lbl = next((prov for _p, _t, prov in results if prov), "")
        self._update_text_metrics(prov_lbl)
        self.lbl_status.configure(
            text=f"✓ Tamamlandı ({len(results)} sayfa/alan düz yazıya çevrildi).",
            text_color=COLORS["sage_text"],
        )

    # ── Çıktı Aksiyonları ──

    def _get_edited_text(self) -> str:
        return self.result_textbox.get("1.0", "end").strip()

    def _copy_result(self):
        txt = self._get_edited_text()
        if not txt:
            messagebox.showinfo("Bilgi", "Kopyalanacak metin bulunmuyor.", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.lbl_status.configure(text="✓ Düz metin panoya kopyalandı.", text_color=COLORS["sage_text"])

    def _target_page_for_single_insert(self) -> int:
        if self._last_results:
            return self._last_results[0][0]
        return self.current_page_idx

    def _apply_freetext(self):
        txt = self._get_edited_text()
        if not txt or self.on_insert_freetext is None:
            return
        self.on_insert_freetext(self._target_page_for_single_insert(), txt, self._anchor_disp_rect)
        self.lbl_status.configure(text="✓ Sayfaya Metin Kutusu olarak eklendi.", text_color=COLORS["sage_text"])

    def _apply_sticky(self):
        txt = self._get_edited_text()
        if not txt or self.on_insert_sticky is None:
            return
        self.on_insert_sticky(self._target_page_for_single_insert(), txt, self._anchor_disp_rect)
        self.lbl_status.configure(text="✓ Sayfaya Yapışkan Not olarak sabitlendi.", text_color=COLORS["sage_text"])

    def _apply_study_notes(self):
        txt = self._get_edited_text()
        if not txt or self.on_send_study_notes is None:
            return
        self.on_send_study_notes(txt)
        self.lbl_status.configure(text="✓ Sağ çalışma notlarına eklendi.", text_color=COLORS["sage_text"])

    def _apply_search_layer(self):
        txt = self._get_edited_text()
        if not txt or self.on_embed_search_layer is None:
            return
        if len(self._last_results) > 1:
            pairs = [(p_idx, p_txt) for p_idx, p_txt, _ in self._last_results if p_txt.strip()]
            rect_arg = None
        else:
            pairs = [(self._target_page_for_single_insert(), txt)]
            rect_arg = self._anchor_disp_rect
        self.on_embed_search_layer(pairs, rect_arg)
        self.lbl_status.configure(text="✓ PDF sayfasında Ctrl+F aramasına eklendi.", text_color=COLORS["sage_text"])

    def _export_to_file(self):
        txt = self._get_edited_text()
        if not txt:
            messagebox.showinfo("Bilgi", "Kaydedilecek metin bulunmuyor.", parent=self)
            return
        base = os.path.splitext(self.display_title)[0] or "el_yazisi"
        out_p = filedialog.asksaveasfilename(
            parent=self,
            title="Çevrilen El Yazısını Kaydet",
            defaultextension=".txt",
            initialfile=f"{base}_el_yazisi_metin.txt",
            filetypes=[("Metin Dosyası", "*.txt"), ("Markdown", "*.md")],
        )
        if not out_p:
            return
        with open(out_p, "w", encoding="utf-8") as f:
            if out_p.lower().endswith(".md"):
                f.write(f"# {self.display_title} — El Yazısı Notları\n\n{txt}\n")
            else:
                f.write(txt + "\n")
        self.lbl_status.configure(text=f"✓ Kaydedildi: {os.path.basename(out_p)}", text_color=COLORS["sage_text"])

    def _on_close(self):
        self._closed = True
        self._gen += 1
        if self._cancel_event is not None:
            trigger_cancel_event(self._cancel_event)
            self._cancel_event = None
        self.dispatcher.stop()
        try:
            super().destroy()
        except Exception:
            pass

    def destroy(self):
        if not self._closed:
            self._closed = True
            self._gen += 1
            if self._cancel_event is not None:
                trigger_cancel_event(self._cancel_event)
                self._cancel_event = None
            self.dispatcher.stop()
        super().destroy()
