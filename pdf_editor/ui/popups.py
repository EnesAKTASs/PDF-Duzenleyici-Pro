"""Okuyucu penceresi üzerinde açılan Metin Kutusu (FreeText) ve Yapışkan Not baloncukları."""

import tkinter as tk
from tkinter import font as tkfont, messagebox
import customtkinter as ctk

from pdf_editor.config.theme import (
    COLORS,
    FONT_FAMILY,
    FREETEXT_COLORS,
    FREETEXT_FONT_MAP,
    HIGHLIGHT_COLOR_PRESETS,
    INLINE_EDIT_FONT_CHOICES,
    INLINE_EDIT_FONT_SPECS,
    STICKY_THEMES,
)
from pdf_editor.ui.widgets import ModernTooltip


class FreeTextEditorPopup(ctk.CTkFrame):
    """PDF üzerine serbest metin kutusu eklemek veya mevcut kutuyu düzenlemek için açılır editör."""

    def __init__(
        self,
        master,
        root_x: int,
        root_y: int,
        existing_ft: dict | None,
        on_apply,
        on_delete,
        on_close,
    ):
        popup_w, popup_h = 465, 270
        super().__init__(
            master,
            width=popup_w,
            height=popup_h,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=2,
            border_color=COLORS["peach_accent"],
        )

        rel_x = max(12, min(root_x - master.winfo_rootx(), master.winfo_width() - popup_w - 14))
        rel_y = max(92, min(root_y - master.winfo_rooty(), master.winfo_height() - popup_h - 44))
        self.place(x=rel_x, y=rel_y)
        self.lift()
        self.pack_propagate(False)

        self._existing_ft = existing_ft
        self._on_apply = on_apply
        self._on_delete = on_delete
        self._on_close = on_close
        self._drag_off: tuple[int, int] | None = None

        old_meta = existing_ft.get("meta") if existing_ft else None
        self.font_var = ctk.StringVar(value=old_meta["font"] if old_meta else "Modern (Sans)")
        self.size_var = ctk.StringVar(value=old_meta["size"] if old_meta else "14")
        self._bold = bool(old_meta["bold"]) if old_meta else False
        self._italic = bool(old_meta["italic"]) if old_meta else False
        self._color_hex = old_meta["color"] if old_meta else "#1E1E1E"
        self.bg_mode_var = ctk.StringVar(value=old_meta["bg"] if old_meta else "Saydam")
        self._color_btns: list[tuple[ctk.CTkButton, str]] = []

        self._build_ui()

    def _build_ui(self):
        header = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=8)
        header.pack(side="top", fill="x", padx=6, pady=(6, 4))
        header.bind("<ButtonPress-1>", self._start_drag)
        header.bind("<B1-Motion>", self._do_drag)

        lbl_grip = ctk.CTkLabel(
            header,
            text="⋮⋮",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=COLORS["text_muted"],
            width=16,
            cursor="fleur",
        )
        lbl_grip.pack(side="left", padx=(4, 2))
        lbl_grip.bind("<ButtonPress-1>", self._start_drag)
        lbl_grip.bind("<B1-Motion>", self._do_drag)

        self.font_menu = ctk.CTkOptionMenu(
            header,
            values=list(FREETEXT_FONT_MAP.keys()),
            variable=self.font_var,
            width=124,
            height=26,
            fg_color=COLORS["sand_bg"],
            button_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=lambda *_: self._refresh_live_style(),
        )
        self.font_menu.pack(side="left", padx=(6, 4), pady=4)

        self.size_menu = ctk.CTkOptionMenu(
            header,
            values=["10", "12", "14", "18", "24", "32"],
            variable=self.size_var,
            width=54,
            height=26,
            fg_color=COLORS["sand_bg"],
            button_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=lambda *_: self._refresh_live_style(),
        )
        self.size_menu.pack(side="left", padx=2, pady=4)

        self.btn_bold = ctk.CTkButton(
            header,
            text="B",
            width=28,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["peach_bg"] if self._bold else COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            command=self._toggle_bold,
        )
        self.btn_bold.pack(side="left", padx=2)

        self.btn_italic = ctk.CTkButton(
            header,
            text="I",
            width=28,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, slant="italic"),
            fg_color=COLORS["peach_bg"] if self._italic else COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            command=self._toggle_italic,
        )
        self.btn_italic.pack(side="left", padx=2)

        for hx, cname in FREETEXT_COLORS:
            cb = ctk.CTkButton(
                header,
                text="",
                width=18,
                height=18,
                corner_radius=9,
                fg_color=hx,
                hover_color=hx,
                border_width=2 if hx == self._color_hex else 0,
                border_color="#F59E0B",
                command=lambda c=hx: self._pick_color(c),
            )
            cb.pack(side="left", padx=2)
            ModernTooltip(cb, cname)
            self._color_btns.append((cb, hx))

        footer = ctk.CTkFrame(self, fg_color="transparent", height=36)
        footer.pack(side="bottom", fill="x", padx=8, pady=(4, 8))

        ctk.CTkSegmentedButton(
            footer,
            values=["Saydam", "Beyaz"],
            variable=self.bg_mode_var,
            width=110,
            height=28,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="✕ İptal",
            command=self._on_close,
            width=70,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(side="right", padx=(4, 0))

        if self._existing_ft is not None:
            ctk.CTkButton(
                footer,
                text="🗑️ Sil",
                command=self._on_delete,
                width=62,
                height=28,
                corner_radius=8,
                fg_color=COLORS["rose_bg"],
                hover_color=COLORS["rose_hover"],
                text_color=COLORS["rose_text"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            ).pack(side="right", padx=4)

        ctk.CTkButton(
            footer,
            text="✓ PDF'e Ekle" if self._existing_ft is None else "✓ Güncelle",
            command=self._submit,
            width=106,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        ).pack(side="right", padx=4)

        self.txt_box = tk.Text(
            self,
            height=4,
            wrap="word",
            bd=1,
            relief="solid",
            padx=8,
            pady=6,
            bg="#FFFFFF",
            fg="#1E1E1E",
            insertbackground="#1E1E1E",
        )
        self.txt_box.pack(fill="both", expand=True, padx=8, pady=4)
        if self._existing_ft and self._existing_ft.get("text"):
            self.txt_box.insert("1.0", self._existing_ft["text"])

        self.txt_box.bind("<Control-Return>", self._submit)
        self._refresh_live_style()
        self.txt_box.focus_set()

    def _refresh_live_style(self):
        tk_family, _ = FREETEXT_FONT_MAP.get(self.font_var.get(), ("Segoe UI", "sans-serif"))
        pt = int(self.size_var.get())
        styles = []
        if self._bold:
            styles.append("bold")
        if self._italic:
            styles.append("italic")
        font_spec = (tk_family, pt, " ".join(styles)) if styles else (tk_family, pt)
        self.txt_box.configure(font=font_spec, fg=self._color_hex)

    def _toggle_bold(self):
        self._bold = not self._bold
        self.btn_bold.configure(fg_color=COLORS["peach_bg"] if self._bold else COLORS["sand_bg"])
        self._refresh_live_style()

    def _toggle_italic(self):
        self._italic = not self._italic
        self.btn_italic.configure(fg_color=COLORS["peach_bg"] if self._italic else COLORS["sand_bg"])
        self._refresh_live_style()

    def _pick_color(self, hx: str):
        self._color_hex = hx
        for cb, chx in self._color_btns:
            cb.configure(border_width=2 if chx == hx else 0)
        self._refresh_live_style()

    def _start_drag(self, event):
        self._drag_off = (event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty())

    def _do_drag(self, event):
        if self._drag_off is None:
            return
        nx = event.x_root - self.master.winfo_rootx() - self._drag_off[0]
        ny = event.y_root - self.master.winfo_rooty() - self._drag_off[1]
        nx = max(8, min(nx, max(120, self.master.winfo_width() - 475)))
        ny = max(50, min(ny, max(120, self.master.winfo_height() - 280)))
        self.place(x=nx, y=ny)

    def _submit(self, _event=None):
        raw_text = self.txt_box.get("1.0", "end-1c").strip()
        if not raw_text:
            messagebox.showwarning("Uyarı", "Lütfen bir metin yazın.")
            return "break"

        f_choice = self.font_var.get()
        tk_family, css_font = FREETEXT_FONT_MAP.get(f_choice, ("Segoe UI", "sans-serif"))
        pt_size = int(self.size_var.get())

        measure_font = tkfont.Font(
            family=tk_family,
            size=pt_size,
            weight="bold" if self._bold else "normal",
            slant="italic" if self._italic else "roman",
        )
        lines = raw_text.splitlines() or [raw_text]
        max_px_w = max(measure_font.measure(ln) for ln in lines)
        box_w_pts = max(120.0, (max_px_w * 0.90) + 40.0)
        box_h_pts = max(pt_size * 2.4 + 16.0, len(lines) * (pt_size * 1.65) + 28.0)

        meta_dict = {
            "font": f_choice,
            "size": self.size_var.get(),
            "bold": self._bold,
            "italic": self._italic,
            "color": self._color_hex,
            "bg": self.bg_mode_var.get(),
            "text": raw_text,
        }
        self._on_apply(raw_text, meta_dict, css_font, box_w_pts, box_h_pts)
        return "break"


class InlineTextEditorPopup(ctk.CTkFrame):
    """PDF içindeki seçili metni ('Ali okula gitti' -> 'Ali eve gitti') doğrudan düzenleme penceresi."""

    def __init__(
        self,
        master,
        sel_x0: int,
        sel_y0: int,
        sel_x1: int,
        sel_y1: int,
        original_text: str,
        detected_fontsize: float,
        detected_color_hex: str,
        on_apply,
        on_close,
        detected_font_family: str = "Arial",
    ):
        self.pop_w, self.pop_h = 540, 224
        super().__init__(
            master,
            width=self.pop_w,
            height=self.pop_h,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=2,
            border_color="#0EA5E9",
        )
        self._on_apply = on_apply
        self._on_close = on_close
        self._drag_off: tuple[int, int] | None = None
        self._color_hex = detected_color_hex or "#1E1E1E"
        self._fontsize = detected_fontsize
        self._font_family = detected_font_family if detected_font_family in INLINE_EDIT_FONT_SPECS else "Arial"

        master_w = max(master.winfo_width(), 580)
        master_h = max(master.winfo_height(), 360)
        mid_x = (sel_x0 + sel_x1) // 2
        px = max(12, min(mid_x - self.pop_w // 2, master_w - self.pop_w - 14))
        py = sel_y1 + 10
        if py + self.pop_h > master_h - 42:
            py = max(54, sel_y0 - self.pop_h - 10)
        self.place(x=px, y=py)
        self.lift()
        self.pack_propagate(False)

        self._build_ui(original_text, detected_fontsize)

    def _build_ui(self, original_text: str, detected_fontsize: float):
        hdr = ctk.CTkFrame(self, fg_color="#E0F2FE", corner_radius=8, height=32)
        hdr.pack(side="top", fill="x", padx=6, pady=(6, 4))
        hdr.pack_propagate(False)
        hdr.bind("<ButtonPress-1>", self._start_drag)
        hdr.bind("<B1-Motion>", self._do_drag)

        lbl = ctk.CTkLabel(
            hdr,
            text=f"✏️ PDF Metnini Doğrudan Düzenle  •  Algılanan: {self._font_family}",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color="#0369A1",
        )
        lbl.pack(side="left", padx=8)
        lbl.bind("<ButtonPress-1>", self._start_drag)
        lbl.bind("<B1-Motion>", self._do_drag)

        ctk.CTkButton(
            hdr,
            text="✕",
            width=24,
            height=22,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_close,
        ).pack(side="right", padx=4)

        tk_fam = INLINE_EDIT_FONT_SPECS.get(self._font_family, ("", "", "", "", "", FONT_FAMILY))[5]
        self.txt_edit = tk.Text(
            self,
            height=4,
            wrap="word",
            font=(tk_fam, 12),
            bg="#FFFFFF",
            fg="#1E1E1E",
            insertbackground="#1E1E1E",
            bd=1,
            relief="solid",
            padx=8,
            pady=6,
        )
        self.txt_edit.pack(fill="both", expand=True, padx=8, pady=4)
        self.txt_edit.insert("1.0", original_text)
        self.txt_edit.tag_add("sel", "1.0", "end-1c")
        self.txt_edit.focus_set()
        self.txt_edit.bind("<Control-Return>", self._submit)
        self.txt_edit.bind("<Return>", self._on_return_single)

        ftr = ctk.CTkFrame(self, fg_color="transparent", height=36)
        ftr.pack(side="bottom", fill="x", padx=8, pady=(2, 8))

        ctk.CTkLabel(
            ftr,
            text="Font:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(2, 4))

        self.font_menu = ctk.CTkOptionMenu(
            ftr,
            values=INLINE_EDIT_FONT_CHOICES,
            width=136,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            command=self._on_font_changed,
        )
        self.font_menu.set(self._font_family)
        self.font_menu.pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            ftr,
            text="Pt:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 3))

        self.size_entry = ctk.CTkEntry(
            ftr,
            width=46,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["input_bg"],
            text_color=COLORS["text_main"],
            border_color=COLORS["sand_border"],
        )
        self.size_entry.pack(side="left")
        self.size_entry.insert(0, f"{detected_fontsize:.1f}")

        ctk.CTkButton(
            ftr,
            text="✕ İptal",
            command=self._on_close,
            width=64,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            ftr,
            text="✓ Metni Değiştir",
            command=self._submit,
            width=118,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        ).pack(side="right", padx=2)

    def _on_font_changed(self, choice: str):
        self._font_family = choice
        spec = INLINE_EDIT_FONT_SPECS.get(choice)
        if spec is not None:
            try:
                self.txt_edit.configure(font=(spec[5], 12))
            except Exception:
                pass

    def _on_return_single(self, event):
        if "\n" not in self.txt_edit.get("1.0", "end-1c"):
            return self._submit()
        return None

    def _start_drag(self, event):
        self._drag_off = (event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty())

    def _do_drag(self, event):
        if self._drag_off is None:
            return
        nx = event.x_root - self.master.winfo_rootx() - self._drag_off[0]
        ny = event.y_root - self.master.winfo_rooty() - self._drag_off[1]
        nx = max(8, min(nx, max(120, self.master.winfo_width() - self.pop_w - 8)))
        ny = max(50, min(ny, max(120, self.master.winfo_height() - self.pop_h - 40)))
        self.place(x=nx, y=ny)

    def _submit(self, _event=None):
        new_val = self.txt_edit.get("1.0", "end-1c").strip()
        if not new_val:
            messagebox.showwarning("Uyarı", "Metin boş bırakılamaz.")
            return "break"
        try:
            eff_fs = max(5.0, min(96.0, float(self.size_entry.get().replace(",", "."))))
        except Exception:
            eff_fs = self._fontsize
        chosen_font = self.font_menu.get()
        self._on_apply(new_val, eff_fs, self._color_hex, chosen_font)
        return "break"


class StickyBubblePopup(ctk.CTkFrame):
    """Yapışkan not içeriğini görüntülemek, düzenlemek, renklendirmek ve silmek için açılır baloncuk."""

    def __init__(
        self,
        master,
        annot_xref: int,
        page_idx: int,
        live_content: str,
        theme_key: str,
        root_x: int,
        root_y: int,
        on_sync,
        on_save,
        on_delete,
        on_close,
    ):
        theme = STICKY_THEMES[theme_key]
        pop_w, pop_h = 300, 245
        super().__init__(
            master,
            width=pop_w,
            height=pop_h,
            corner_radius=12,
            fg_color=theme["bg"],
            border_width=2,
            border_color=theme["border"],
        )

        rel_x = max(12, min(root_x - master.winfo_rootx() + 14, master.winfo_width() - pop_w - 14))
        rel_y = max(92, min(root_y - master.winfo_rooty() - 10, master.winfo_height() - pop_h - 44))
        self.place(x=rel_x, y=rel_y)
        self.lift()
        self.pack_propagate(False)

        self.annot_xref = annot_xref
        self.page_idx = page_idx
        self.theme_key = theme_key
        self._deleted = False
        self._on_sync = on_sync
        self._on_save = on_save
        self._on_delete = on_delete
        self._on_close = on_close

        self._build_ui(theme, live_content)

    def _build_ui(self, theme: dict, live_content: str):
        self.hdr = ctk.CTkFrame(self, fg_color=theme["header"], corner_radius=8, height=32)
        self.hdr.pack(side="top", fill="x", padx=4, pady=(4, 2))
        self.hdr.pack_propagate(False)

        ctk.CTkLabel(
            self.hdr,
            text="📌 Yapışkan Not",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=8)

        ctk.CTkButton(
            self.hdr,
            text="✕",
            width=24,
            height=22,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_close,
        ).pack(side="right", padx=(2, 4))

        ctk.CTkButton(
            self.hdr,
            text="🗑️",
            width=24,
            height=22,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["rose_text"],
            font=ctk.CTkFont(size=11),
            command=self._handle_delete,
        ).pack(side="right", padx=1)

        for k, t_info in STICKY_THEMES.items():
            ctk.CTkButton(
                self.hdr,
                text="",
                width=12,
                height=12,
                corner_radius=6,
                fg_color=t_info["hex"],
                hover_color=t_info["border"],
                command=lambda ck=k: self._change_color(ck),
            ).pack(side="right", padx=1)

        btm = ctk.CTkFrame(self, fg_color="transparent", height=32)
        btm.pack(side="bottom", fill="x", padx=6, pady=(2, 6))

        ctk.CTkLabel(
            btm,
            text="Tekrar açmak için ikona tıklayın",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            btm,
            text="✓ Tamam",
            command=self._on_close,
            width=76,
            height=26,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        ).pack(side="right")

        self.note_txt = tk.Text(
            self,
            height=5,
            wrap="word",
            font=(FONT_FAMILY, 11),
            bg=theme["bg"],
            fg=COLORS["text_main"],
            insertbackground=COLORS["text_main"],
            bd=0,
            highlightthickness=0,
            padx=8,
            pady=6,
        )
        self.note_txt.pack(fill="both", expand=True, padx=4, pady=2)
        self.note_txt.insert("1.0", live_content)
        self.note_txt.focus_set()
        self.note_txt.bind("<KeyRelease>", self._handle_key_release)

    def _handle_key_release(self, _event=None):
        if not self._deleted:
            self._on_sync(self.annot_xref, self.page_idx, self.note_txt.get("1.0", "end-1c"), self.theme_key)

    def _change_color(self, new_key: str):
        self.theme_key = new_key
        t = STICKY_THEMES[new_key]
        self.configure(fg_color=t["bg"], border_color=t["border"])
        self.hdr.configure(fg_color=t["header"])
        self.note_txt.configure(bg=t["bg"])
        self.save_content(rerender=True, force_unsaved=True)

    def _handle_delete(self):
        self._deleted = True
        self._on_delete(self.annot_xref, self.page_idx)

    def save_content(self, rerender: bool = True, force_unsaved: bool = False):
        if self._deleted:
            return
        text = self.note_txt.get("1.0", "end-1c")
        self._on_save(self.annot_xref, self.page_idx, text, self.theme_key, rerender, force_unsaved)


class SelectionToolbarPopup(ctk.CTkFrame):
    """SumatraPDF tarzı: Metin seçimi üzerinde açılan Çevir, Kopyala, Çok Renkli Vurgula, Altını/Üstünü Çiz ve Not Ekle çubuğu."""

    def __init__(
        self,
        master,
        sel_x0: int,
        sel_y0: int,
        sel_x1: int,
        sel_y1: int,
        on_copy,
        on_markup,
        on_sticky,
        on_translate=None,
        translate_icon=None,
        on_toggle_auto=None,
        auto_enabled: bool = True,
        on_edit_text=None,
        on_redact=None,
        on_ai_action=None,
    ):
        super().__init__(
            master,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            border_width=1.5,
            border_color=COLORS["peach_accent"],
            height=36,
        )
        self._on_markup = on_markup
        self._on_ai_action = on_ai_action
        self._ai_menu = None

        if on_translate is not None:
            btn_tr = ctk.CTkButton(
                self,
                text="Çevir",
                image=translate_icon,
                compound="left",
                command=on_translate,
                width=68,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color="#EEF2FF",
                hover_color="#E0E7FF",
                text_color="#3730A3",
            )
            btn_tr.pack(side="left", padx=(4, 2), pady=4)
            ModernTooltip(btn_tr, "Bağlama göre Yapay Zekâ ile çevir (Ctrl+T)", position="top")

        if on_ai_action is not None:
            self._btn_ai_menu = ctk.CTkButton(
                self,
                text="AI ▾",
                command=self._open_ai_dropdown,
                width=48,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color="#F5F3FF",
                hover_color="#EDE9FE",
                border_width=1,
                border_color="#C4B5FD",
                text_color="#5B21B6",
            )
            self._btn_ai_menu.pack(side="left", padx=(0, 2), pady=4)
            ModernTooltip(self._btn_ai_menu, "AI Hızlı Aksiyonlar: Basitleştir, Açıkla, Maddelere Böl, Terim Çıkar", position="top")
        else:
            self._btn_ai_menu = None

        if on_edit_text is not None:
            btn_ed = ctk.CTkButton(
                self,
                text="✏️ Düzenle",
                compound="left",
                command=on_edit_text,
                width=74,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color="#E0F2FE",
                hover_color="#BAE6FD",
                text_color="#0369A1",
            )
            btn_ed.pack(side="left", padx=2, pady=4)
            ModernTooltip(btn_ed, "Seçili PDF metnini doğrudan değiştir", position="top")

        btn_copy = ctk.CTkButton(
            self,
            text="Kopyala",
            compound="left",
            command=on_copy,
            width=58,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        )
        btn_copy.pack(side="left", padx=2, pady=4)
        ModernTooltip(btn_copy, "Seçili metni panoya kopyala", position="top")

        btn_hl = ctk.CTkButton(
            self,
            text="Vurgula",
            compound="left",
            command=lambda: self._emit_markup("highlight"),
            width=58,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color="#FEF08A",
            hover_color="#FDE047",
            text_color="#713F12",
        )
        btn_hl.pack(side="left", padx=(2, 1), pady=4)
        ModernTooltip(btn_hl, "Varsayılan sarı fosfor ile vurgula", position="top")

        # Çok renkli fosfor renk noktaları (alt çerçevede düzenli sıralanır)
        color_strip = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=7, height=26)
        color_strip.pack(side="left", padx=(1, 2), pady=4)
        for _key, cname, pdf_rgb, chip_bg, chip_hov in HIGHLIGHT_COLOR_PRESETS:
            cdot = ctk.CTkButton(
                color_strip,
                text="",
                width=14,
                height=14,
                corner_radius=7,
                fg_color=chip_hov,
                hover_color=chip_bg,
                border_width=1,
                border_color="#9CA3AF",
                command=lambda rgb=pdf_rgb: self._emit_markup("highlight", rgb),
            )
            cdot.pack(side="left", padx=2, pady=4)
            ModernTooltip(cdot, f"{cname} ile vurgula", position="top")

        other_specs = [
            ("Altını Çiz", "#DBEAFE", "#BFDBFE", "#1E3A8A", lambda: self._emit_markup("underline"), "Metnin altını çiz", 68),
            ("Üstünü Çiz", "#FEE2E2", "#FECACA", "#991B1B", lambda: self._emit_markup("strikeout"), "Metnin üstünü çiz", 68),
            ("📌 Not", COLORS["honey_bg"], COLORS["honey_hover"], COLORS["honey_text"], on_sticky, "Seçim sonuna yapışkan not ekle", 58),
        ]
        if on_redact is not None:
            other_specs.append(("⬛ Sansür", "#F3F4F6", "#FCA5A5", "#7F1D1D", on_redact, "Seçili metni ve altındaki bilgiyi kalıcı olarak sansürle", 68))
        for label, bg, hov, fg, cmd, tip, w in other_specs:
            btn = ctk.CTkButton(
                self,
                text=label,
                compound="left",
                command=cmd,
                width=w,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color=bg,
                hover_color=hov,
                text_color=fg,
            )
            btn.pack(side="left", padx=2, pady=4)
            ModernTooltip(btn, tip, position="top")

        self.btn_auto_tr = None
        if on_toggle_auto is not None:
            self._on_toggle_auto = on_toggle_auto
            self.btn_auto_tr = ctk.CTkButton(
                self,
                text="⚡ Oto",
                compound="left",
                command=self._handle_auto_toggle,
                width=50,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                border_width=1,
            )
            self.btn_auto_tr.pack(side="left", padx=(2, 4), pady=4)
            self.set_auto_state(auto_enabled)
            ModernTooltip(self.btn_auto_tr, "Metin seçer seçmez otomatik çeviri balonu açılsın mı? (Aç/Kapa)", position="top")

        self.update_idletasks()
        base_min = 720 if (on_edit_text is not None and on_redact is not None) else (645 if on_edit_text is not None else 580)
        min_w = base_min + (50 if on_ai_action is not None else 0)
        bar_w = max(self.winfo_reqwidth(), min_w)
        bar_h = 36
        master_w = max(master.winfo_width(), 620)
        master_h = max(master.winfo_height(), 300)

        mid_x = (sel_x0 + sel_x1) // 2
        px = max(12, min(mid_x - bar_w // 2, master_w - bar_w - 14))
        py = sel_y0 - bar_h - 8
        if py < 56:
            py = sel_y1 + 8
        py = max(56, min(py, master_h - bar_h - 42))

        self.bar_rect = (px, py, px + bar_w, py + bar_h)
        self.place(x=px, y=py)
        self.lift()

    def _open_ai_dropdown(self):
        if self._on_ai_action is None or self._btn_ai_menu is None:
            return
        if self._ai_menu is not None:
            try:
                self._ai_menu.destroy()
            except Exception:
                pass
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=COLORS["bg_surface"],
            fg=COLORS["text_main"],
            activebackground=COLORS["peach_bg"],
            activeforeground=COLORS["text_main"],
            font=(FONT_FAMILY, 10),
        )
        menu.add_command(label="✨ Basitleştir (Sade Anlat)", command=lambda: self._on_ai_action("simplify"))
        menu.add_command(label="🎓 Akademik / Teknik Açıkla", command=lambda: self._on_ai_action("explain"))
        menu.add_command(label="📋 Madde Madde Çıkar", command=lambda: self._on_ai_action("bullets"))
        menu.add_command(label="📚 Anahtar Terimleri Çıkar (Sözlük)", command=lambda: self._on_ai_action("terms"))
        menu.add_separator()
        menu.add_command(label="💬 AI Sohbet'e Gönder...", command=lambda: self._on_ai_action("chat"))
        self._ai_menu = menu
        try:
            rx = self._btn_ai_menu.winfo_rootx()
            ry = self._btn_ai_menu.winfo_rooty() + self._btn_ai_menu.winfo_height() + 2
            menu.tk_popup(rx, ry)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _emit_markup(self, kind: str, color_rgb=None):
        if color_rgb is None:
            self._on_markup(kind)
        else:
            self._on_markup(kind, color_rgb)

    def _handle_auto_toggle(self):
        if self._on_toggle_auto is not None:
            new_state = self._on_toggle_auto()
            self.set_auto_state(bool(new_state))

    def set_auto_state(self, enabled: bool):
        if self.btn_auto_tr is None:
            return
        if enabled:
            self.btn_auto_tr.configure(
                fg_color="#EEF2FF",
                hover_color="#E0E7FF",
                border_color="#818CF8",
                text_color="#3730A3",
            )
        else:
            self.btn_auto_tr.configure(
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                border_color=COLORS["sand_border"],
                text_color=COLORS["text_muted"],
            )


class TranslationBubblePopup(ctk.CTkFrame):
    """Seçilen kelime/cümle/paragrafın yanında açılan canlı streaming Yapay Zekâ çeviri, özet ve açıklama balonu."""

    def __init__(
        self,
        master,
        sel_x0: int,
        sel_y0: int,
        sel_x1: int,
        sel_y1: int,
        source_preview: str,
        mode_label: str,
        provider_label: str,
        on_pin_sticky,
        on_copy,
        on_retry,
        on_simplify,
        on_open_settings,
        on_close,
        toolbar_rect: tuple[int, int, int, int] | None = None,
        on_summarize=None,
        on_explain=None,
        on_add_glossary=None,
        on_speak=None,
        on_continue_chat=None,
    ):
        self.pop_w, self.pop_h = 608, 322
        super().__init__(
            master,
            width=self.pop_w,
            height=self.pop_h,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=2,
            border_color="#818CF8",
        )
        self._on_pin_sticky = on_pin_sticky
        self._on_copy = on_copy
        self._on_retry = on_retry
        self._on_simplify = on_simplify
        self._on_summarize = on_summarize
        self._on_explain = on_explain
        self._on_add_glossary = on_add_glossary
        self._on_speak = on_speak
        self._on_continue_chat = on_continue_chat
        self._on_open_settings = on_open_settings
        self._on_close = on_close
        self._drag_off: tuple[int, int] | None = None
        self._chunk_buf: list[str] = []
        self._flush_job: str | None = None

        master_w = max(master.winfo_width(), 500)
        master_h = max(master.winfo_height(), 360)
        mid_x = (sel_x0 + sel_x1) // 2
        px = max(12, min(mid_x - self.pop_w // 2, master_w - self.pop_w - 16))
        # Seçim çubuğu (Vurgula/Kopyala) ile çakışmadan yerleştir:
        # Çubuk üstteyse balon seçimin altına; çubuk tepe kenardan dolayı alta indiyse balon çubuğun altına yerleşir.
        if toolbar_rect is not None and toolbar_rect[1] >= sel_y1:
            py = toolbar_rect[3] + 8
        else:
            py = sel_y1 + 10

        if py + self.pop_h > master_h - 42:
            top_limit = toolbar_rect[1] if toolbar_rect is not None else sel_y0
            py_above = min(sel_y0, top_limit) - self.pop_h - 8
            if py_above >= 54:
                py = py_above
            else:
                py = max(54, master_h - self.pop_h - 42)
        py = max(54, min(py, master_h - self.pop_h - 42))
        self.place(x=px, y=py)
        self.lift()
        self.pack_propagate(False)

        self._build_ui(source_preview, mode_label, provider_label)

    def _build_ui(self, source_preview: str, mode_label: str, provider_label: str):
        self.hdr = ctk.CTkFrame(self, fg_color="#EEF2FF", corner_radius=8, height=34)
        self.hdr.pack(side="top", fill="x", padx=6, pady=(6, 4))
        self.hdr.pack_propagate(False)
        self.hdr.bind("<ButtonPress-1>", self._start_drag)
        self.hdr.bind("<B1-Motion>", self._do_drag)

        self.lbl_mode = ctk.CTkLabel(
            self.hdr,
            text=mode_label,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color="#3730A3",
        )
        self.lbl_mode.pack(side="left", padx=(8, 6))
        self.lbl_mode.bind("<ButtonPress-1>", self._start_drag)
        self.lbl_mode.bind("<B1-Motion>", self._do_drag)

        self.lbl_provider = ctk.CTkLabel(
            self.hdr,
            text=provider_label,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color="#4F46E5",
        )
        self.lbl_provider.pack(side="left", padx=(0, 6))
        self.lbl_provider.bind("<ButtonPress-1>", self._start_drag)
        self.lbl_provider.bind("<B1-Motion>", self._do_drag)

        ctk.CTkButton(
            self.hdr,
            text="✕",
            width=24,
            height=24,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_close,
        ).pack(side="right", padx=(2, 4))

        self.btn_cfg = ctk.CTkButton(
            self.hdr,
            text="⚙",
            width=24,
            height=24,
            corner_radius=6,
            fg_color="transparent",
            hover_color="#E0E7FF",
            text_color="#3730A3",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_open_settings,
        )
        self.btn_cfg.pack(side="right", padx=2)
        ModernTooltip(self.btn_cfg, "Yapay Zekâ Çeviri Ayarları (API Key / Model / Ollama)")

        self.lbl_status = ctk.CTkLabel(
            self.hdr,
            text="⏳ Çevriliyor...",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color="#6D28D9",
        )
        self.lbl_status.pack(side="right", padx=6)

        clean_prev = " ".join(source_preview.split())
        if len(clean_prev) > 68:
            clean_prev = clean_prev[:65] + "..."
        self.lbl_source = ctk.CTkLabel(
            self,
            text=f"“{clean_prev}”",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, slant="italic"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_source.pack(fill="x", padx=10, pady=(0, 4))

        footer = ctk.CTkFrame(self, fg_color="transparent", height=36)
        footer.pack(side="bottom", fill="x", padx=8, pady=(4, 8))

        self.btn_pin_sticky = ctk.CTkButton(
            footer,
            text="📌 Not Ekle",
            command=lambda: self._on_pin_sticky(self.get_translation_text()),
            width=82,
            height=28,
            corner_radius=8,
            fg_color=COLORS["honey_bg"],
            hover_color=COLORS["honey_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["honey_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        self.btn_pin_sticky.pack(side="left", padx=(0, 3))
        ModernTooltip(self.btn_pin_sticky, "Bu çeviriyi seçili yerin yanına Yapışkan Not olarak sabitle")

        self.btn_copy = ctk.CTkButton(
            footer,
            text="📋 Kopyala",
            command=self._handle_copy,
            width=76,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        self.btn_copy.pack(side="left", padx=2)

        if self._on_add_glossary is not None:
            self.btn_add_glossary = ctk.CTkButton(
                footer,
                text="🔖 Terim",
                command=lambda: self._on_add_glossary(self.get_translation_text()),
                width=68,
                height=28,
                corner_radius=8,
                fg_color="#ECFDF5",
                hover_color="#D1FAE5",
                border_width=1,
                border_color="#A7F3D0",
                text_color="#065F46",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            )
            self.btn_add_glossary.pack(side="left", padx=2)
            ModernTooltip(self.btn_add_glossary, "Bu terimi ve karşılığını Belge Sözlüğüne sabitle")
        else:
            self.btn_add_glossary = None

        self.btn_simplify = ctk.CTkButton(
            footer,
            text="Sade",
            command=self._on_simplify,
            width=54,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self.btn_simplify.pack(side="left", padx=2)
        ModernTooltip(self.btn_simplify, "Daha sade ve anlaşılır bir dille yeniden açıkla")

        if self._on_summarize is not None:
            self.btn_summarize = ctk.CTkButton(
                footer,
                text="Özetle",
                command=self._on_summarize,
                width=58,
                height=28,
                corner_radius=8,
                fg_color="#EEF2FF",
                hover_color="#E0E7FF",
                border_width=1,
                border_color="#C7D2FE",
                text_color="#3730A3",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            )
            self.btn_summarize.pack(side="left", padx=2)
            ModernTooltip(self.btn_summarize, "Seçili metni 3–5 net madde halinde özetle")
        else:
            self.btn_summarize = None

        if self._on_explain is not None:
            self.btn_explain = ctk.CTkButton(
                footer,
                text="Açıkla",
                command=self._on_explain,
                width=58,
                height=28,
                corner_radius=8,
                fg_color="#F0F9FF",
                hover_color="#E0F2FE",
                border_width=1,
                border_color="#BAE6FD",
                text_color="#0369A1",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            )
            self.btn_explain.pack(side="left", padx=2)
            ModernTooltip(self.btn_explain, "Teknik kavramı sezgisel mantığı ve örneğiyle açıkla")
        else:
            self.btn_explain = None

        self.btn_retry = ctk.CTkButton(
            footer,
            text="🔄",
            command=self._on_retry,
            width=30,
            height=28,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(size=12),
        )
        self.btn_retry.pack(side="right")
        ModernTooltip(self.btn_retry, "Önbelleği atlayıp yeniden oluştur")

        if self._on_continue_chat is not None:
            self.btn_to_chat = ctk.CTkButton(
                footer,
                text="💬",
                command=lambda: self._on_continue_chat(self.get_translation_text()),
                width=30,
                height=28,
                corner_radius=8,
                fg_color="#EEF2FF",
                hover_color="#E0E7FF",
                border_width=1,
                border_color="#C7D2FE",
                text_color="#3730A3",
                font=ctk.CTkFont(size=12),
            )
            self.btn_to_chat.pack(side="right", padx=(0, 3))
            ModernTooltip(self.btn_to_chat, "Bu sonucu AI Sohbet paneline aktarıp soru sormaya devam et")
        if self._on_speak is not None:
            self.btn_speak = ctk.CTkButton(
                footer,
                text="🔊",
                command=lambda: self._on_speak(self.get_translation_text()),
                width=30,
                height=28,
                corner_radius=8,
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["sand_border"],
                text_color=COLORS["sand_text"],
                font=ctk.CTkFont(size=12),
            )
            self.btn_speak.pack(side="right", padx=(0, 3))
            ModernTooltip(self.btn_speak, "Sonucu sesli oku")

        self.txt_result = ctk.CTkTextbox(
            self,
            wrap="word",
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.txt_result.pack(fill="both", expand=True, padx=8, pady=(0, 2))
        self.txt_result.configure(state="disabled")

    def _start_drag(self, event):
        self._drag_off = (event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty())

    def _do_drag(self, event):
        if self._drag_off is None:
            return
        nx = event.x_root - self.master.winfo_rootx() - self._drag_off[0]
        ny = event.y_root - self.master.winfo_rooty() - self._drag_off[1]
        nx = max(8, min(nx, max(100, self.master.winfo_width() - self.pop_w - 8)))
        ny = max(50, min(ny, max(100, self.master.winfo_height() - self.pop_h - 40)))
        self.place(x=nx, y=ny)

    def _handle_copy(self):
        txt = self.get_translation_text()
        if txt:
            self._on_copy(txt)
            self.lbl_status.configure(text="✓ Kopyalandı", text_color=COLORS["sage_text"])

    def _cancel_chunk_flush(self):
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None

    def _flush_chunks(self):
        self._flush_job = None
        if not self._chunk_buf or not self.winfo_exists():
            self._chunk_buf.clear()
            return
        merged = "".join(self._chunk_buf)
        self._chunk_buf.clear()
        self.txt_result.configure(state="normal")
        self.txt_result.insert("end", merged)
        self.txt_result.see("end")
        self.txt_result.configure(state="disabled")

    def destroy(self):
        self._cancel_chunk_flush()
        self._chunk_buf.clear()
        super().destroy()

    def reset_loading(self, mode_label: str, provider_label: str):
        self._cancel_chunk_flush()
        self._chunk_buf.clear()
        self.lbl_mode.configure(text=mode_label)
        self.lbl_provider.configure(text=provider_label)
        self.lbl_status.configure(text="⏳ Çevriliyor...", text_color="#6D28D9")
        self.btn_cfg.configure(text="⚙", width=24, fg_color="transparent")
        self.btn_pin_sticky.configure(state="disabled")
        self.txt_result.configure(state="normal")
        self.txt_result.delete("1.0", "end")
        self.txt_result.configure(state="disabled")

    def append_text(self, chunk: str):
        if not chunk:
            return
        self._chunk_buf.append(chunk)
        if self._flush_job is None:
            try:
                self._flush_job = self.after(35, self._flush_chunks)
            except Exception:
                self._flush_chunks()

    def set_final_text(self, full_text: str, status_text: str = "✓ Hazır"):
        self._cancel_chunk_flush()
        self._chunk_buf.clear()
        self.txt_result.configure(state="normal")
        self.txt_result.delete("1.0", "end")
        self.txt_result.insert("1.0", full_text.strip())
        self.txt_result.configure(state="disabled")
        self.lbl_status.configure(text=status_text, text_color=COLORS["sage_text"])
        self.btn_cfg.configure(text="⚙", width=24, fg_color="transparent")
        if full_text.strip():
            self.btn_pin_sticky.configure(state="normal")

    def set_error(self, err_msg: str, status_badge: str = "⚠ Hata", highlight_settings: bool = False):
        self._cancel_chunk_flush()
        self._chunk_buf.clear()
        self.txt_result.configure(state="normal")
        self.txt_result.delete("1.0", "end")
        self.txt_result.insert("1.0", err_msg.strip())
        self.txt_result.configure(state="disabled")
        self.lbl_status.configure(text=status_badge, text_color=COLORS["rose_text"])
        if highlight_settings:
            self.btn_cfg.configure(text="⚙ Ayarlar", width=68, fg_color="#E0E7FF")
        self.btn_pin_sticky.configure(state="disabled")

    def get_translation_text(self) -> str:
        if self._chunk_buf:
            self._flush_chunks()
        return self.txt_result.get("1.0", "end-1c").strip()


class FindBarWidget(ctk.CTkFrame):
    """SumatraPDF tarzı belge içi metin arama çubuğu (Ctrl+F)."""

    def __init__(self, master, on_search, on_prev, on_next, on_close):
        super().__init__(
            master,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            height=38,
        )
        self._on_search = on_search
        self._on_prev = on_prev
        self._on_next = on_next
        self._on_close = on_close
        self.match_case: bool = False

        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(
            inner,
            text="Belgede Ara:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.entry = ctk.CTkEntry(
            inner,
            width=240,
            height=28,
            corner_radius=8,
            placeholder_text="Kelime veya ifade yazın...",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry.pack(side="left", padx=(0, 6))
        self.entry.bind("<Return>", self._handle_return)
        self.entry.bind("<Shift-Return>", lambda _e: (self._on_prev(), "break")[1])
        self.entry.bind("<KeyRelease>", self._handle_key_release)

        self.btn_case = ctk.CTkButton(
            inner,
            text="Aa",
            width=32,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            command=self._toggle_case,
        )
        self.btn_case.pack(side="left", padx=2)
        ModernTooltip(self.btn_case, "Büyük/Küçük Harf Eşleştir")

        self.btn_prev = ctk.CTkButton(
            inner,
            text="▲",
            width=28,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._on_prev,
        )
        self.btn_prev.pack(side="left", padx=2)
        ModernTooltip(self.btn_prev, "Önceki Eşleşme (Shift+Enter)")

        self.btn_next = ctk.CTkButton(
            inner,
            text="▼",
            width=28,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._on_next,
        )
        self.btn_next.pack(side="left", padx=2)
        ModernTooltip(self.btn_next, "Sonraki Eşleşme (Enter)")

        self.lbl_status = ctk.CTkLabel(
            inner,
            text="0 / 0",
            width=72,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_status.pack(side="left", padx=8)

        ctk.CTkButton(
            inner,
            text="✕",
            width=26,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_close,
        ).pack(side="right")

        self._last_query = ""
        self._debounce_job: str | None = None

    def _cancel_debounce(self):
        if self._debounce_job is not None:
            try:
                self.after_cancel(self._debounce_job)
            except Exception:
                pass
            self._debounce_job = None

    def cancel_pending(self):
        self._cancel_debounce()

    def destroy(self):
        self._cancel_debounce()
        super().destroy()

    def _toggle_case(self):
        self._cancel_debounce()
        self.match_case = not self.match_case
        self.btn_case.configure(
            fg_color=COLORS["peach_bg"] if self.match_case else COLORS["sand_bg"],
            border_color=COLORS["peach_border"] if self.match_case else COLORS["sand_border"],
        )
        self._on_search(self.entry.get(), self.match_case, jump_first=True)

    def _handle_return(self, _event=None):
        self._cancel_debounce()
        q = self.entry.get()
        if q != self._last_query:
            self._last_query = q
            self._on_search(q, self.match_case, jump_first=True)
        else:
            self._on_next()
        return "break"

    def _handle_key_release(self, event):
        if event.keysym in ("Return", "Shift_L", "Shift_R", "Escape"):
            return
        q = self.entry.get()
        if q != self._last_query:
            self._cancel_debounce()
            self._debounce_job = self.after(240, lambda query=q: self._fire_debounced_search(query))

    def _fire_debounced_search(self, query: str):
        self._debounce_job = None
        if not self.winfo_exists():
            return
        self._last_query = query
        self._on_search(query, self.match_case, jump_first=True)

    def set_match_status(self, current_idx: int, total: int, not_found: bool = False, custom_text: str | None = None):
        if custom_text:
            self.lbl_status.configure(text=custom_text, text_color=COLORS["rose_text"])
        elif total == 0:
            self.lbl_status.configure(
                text="Bulunamadı" if not_found else "0 / 0",
                text_color=COLORS["rose_text"] if not_found else COLORS["text_muted"],
            )
        else:
            self.lbl_status.configure(text=f"{current_idx + 1} / {total}", text_color=COLORS["sage_text"])

    def focus_search(self):
        self.entry.focus_set()
        self.entry.select_range(0, "end")


class PasswordPromptDialog(ctk.CTkToplevel):
    """Şifreli PDF dosyaları için maskeli, göster/gizle destekli ve tekrar denemeli şifre penceresi."""

    def __init__(self, master, filename: str, validator=None):
        super().__init__(master)
        self.result: str | None = None
        self._validator = validator
        self._show_pw = False

        self.title("Şifreli PDF Belgesi")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_main"])
        if master is not None:
            try:
                self.transient(master)
            except Exception:
                pass

        w, h = 420, 225
        try:
            mx = master.winfo_rootx() + (master.winfo_width() - w) // 2
            my = master.winfo_rooty() + (master.winfo_height() - h) // 2
            self.geometry(f"{w}x{h}+{max(40, mx)}+{max(40, my)}")
        except Exception:
            self.geometry(f"{w}x{h}")

        card = ctk.CTkFrame(
            self,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        short_name = filename if len(filename) <= 44 else filename[:41] + "..."
        ctk.CTkLabel(
            card,
            text="🔒 Bu PDF şifre korumalıdır",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 2))

        ctk.CTkLabel(
            card,
            text=f"'{short_name}' belgesini açmak için şifreyi girin:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 10))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 6))

        self.entry = ctk.CTkEntry(
            row,
            show="•",
            placeholder_text="Belge şifresi...",
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["border"],
            text_color=COLORS["text_main"],
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_toggle = ctk.CTkButton(
            row,
            text="Göster",
            width=66,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._toggle_show,
        )
        self.btn_toggle.pack(side="right")

        self.lbl_error = ctk.CTkLabel(
            card,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["rose_text"],
            anchor="w",
        )
        self.lbl_error.pack(fill="x", padx=16, pady=(0, 8))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 12))

        ctk.CTkButton(
            btn_row,
            text="İptal",
            width=86,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._on_cancel,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            btn_row,
            text="Kilidi Aç",
            width=106,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
            command=self._on_submit,
        ).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.bind("<Return>", lambda _e: self._on_submit())
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.lift()
        self.grab_set()
        self.after(30, lambda: self.entry.focus_set() if self.winfo_exists() else None)

    def _toggle_show(self):
        self._show_pw = not self._show_pw
        self.entry.configure(show="" if self._show_pw else "•")
        self.btn_toggle.configure(text="Gizle" if self._show_pw else "Göster")

    def _on_submit(self):
        pw = self.entry.get()
        if not pw:
            self.lbl_error.configure(text="Lütfen şifreyi girin.")
            return
        if self._validator is not None:
            try:
                if not self._validator(pw):
                    self.lbl_error.configure(text="Şifre hatalı. Lütfen tekrar deneyin.")
                    self.entry.select_range(0, "end")
                    self.entry.focus_set()
                    return
            except Exception:
                self.lbl_error.configure(text="Şifre doğrulanamadı. Tekrar deneyin.")
                return
        self.result = pw
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()


def prompt_pdf_password(master, filename: str, validator=None) -> str | None:
    """Modal şifre penceresini açar ve doğrulanan şifreyi (iptalde None) döndürür."""
    dlg = PasswordPromptDialog(master, filename=filename, validator=validator)
    if master is not None:
        master.wait_window(dlg)
    else:
        dlg.wait_window(dlg)
    return dlg.result
