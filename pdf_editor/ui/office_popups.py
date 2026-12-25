"""v3.1 Ofis ve Resmî İşler açılır pencereleri: İmza Defteri, Hazır Damga, Form Alanı Editörü ve Snapshot Bildirimi."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from pdf_editor.config.theme import COLORS, FONT_FAMILY, OFFICE_STAMP_PRESETS
from pdf_editor.core.annotations import render_text_stamp_rgba
from pdf_editor.core.signatures import SignatureStore, crop_rgba_tight, remove_paper_background_rgba
from pdf_editor.core.table_export import (
    export_tables_to_csv,
    export_tables_to_xlsx,
    extract_tables_from_document,
    tables_to_tsv,
)


class SignaturePadDialog(ctk.CTkToplevel):
    """
    El yazısı imza çizme, görselden şeffaf arka plan temizleyerek imza içe aktarma ve
    kayıtlı imzaları yönetme penceresi.
    """

    def __init__(self, master, sig_store: SignatureStore, on_select_rgba):
        super().__init__(master)
        self.sig_store = sig_store
        self._on_select_rgba = on_select_rgba
        self._pen_color = "#1E3A8A"
        self._pen_width = 4
        self._strokes: list[tuple[list[tuple[float, float]], str, int]] = []
        self._cur_pts: list[tuple[float, float]] = []
        self._thumb_refs: list[ImageTk.PhotoImage] = []
        self._imported_rgba: Image.Image | None = None

        self.title("İmza Oluştur ve Yönet")
        self.geometry("620x520")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_main"])
        if master is not None:
            try:
                self.transient(master)
            except Exception:
                pass

        self._build_ui()
        self._refresh_saved_gallery()
        self.lift()
        self.focus_force()

    def _build_ui(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(
            hdr,
            text="✍️ Şeffaf El Yazısı İmzası",
            font=ctk.CTkFont(family=FONT_FAMILY, size=15, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        ctk.CTkButton(
            hdr,
            text="🖼️ Resimden İmza Yükle (Kâğıt Temizle)",
            height=28,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color="#EEF2FF",
            hover_color="#E0E7FF",
            text_color="#3730A3",
            command=self._import_image_signature,
        ).pack(side="right")

        # Çizim ayar şeridi
        ctrl = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=9, border_width=1, border_color=COLORS["border"])
        ctrl.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(ctrl, text="Mürekkep:", font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), text_color=COLORS["text_main"]).pack(side="left", padx=(10, 6), pady=6)
        self._color_btns: dict[str, ctk.CTkButton] = {}
        for hex_c, nm in (("#0F172A", "Siyah"), ("#1E3A8A", "Lacivert"), ("#DC2626", "Kırmızı")):
            b = ctk.CTkButton(
                ctrl,
                text=nm,
                width=62,
                height=26,
                corner_radius=6,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color="#FFFFFF" if hex_c != self._pen_color else COLORS["peach_bg"],
                hover_color=COLORS["peach_hover"],
                border_width=1,
                border_color=hex_c,
                text_color=hex_c,
                command=lambda c=hex_c: self._set_color(c),
            )
            b.pack(side="left", padx=3, pady=6)
            self._color_btns[hex_c] = b

        ctk.CTkLabel(ctrl, text="Kalınlık:", font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), text_color=COLORS["text_main"]).pack(side="left", padx=(14, 4))
        self._width_seg = ctk.CTkSegmentedButton(
            ctrl,
            values=["İnce", "Orta", "Kalın"],
            command=self._on_width_pick,
            height=26,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self._width_seg.set("Orta")
        self._width_seg.pack(side="left", padx=4)

        ctk.CTkButton(
            ctrl,
            text="Temizle",
            width=66,
            height=26,
            corner_radius=6,
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            text_color=COLORS["rose_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self.clear_pad,
        ).pack(side="right", padx=10, pady=6)

        # Çizim tuvali
        pad_wrap = ctk.CTkFrame(self, fg_color="#FFFFFF", corner_radius=10, border_width=1.5, border_color=COLORS["border"])
        pad_wrap.pack(fill="x", padx=16, pady=(0, 8))
        self.pad_canvas = tk.Canvas(pad_wrap, width=580, height=190, bg="#FFFFFF", bd=0, highlightthickness=0, cursor="pencil")
        self.pad_canvas.pack(fill="both", expand=True, padx=4, pady=4)
        self.pad_canvas.create_line(28, 146, 552, 146, fill="#E5E7EB", dash=(4, 4), tags="guide")
        self.pad_canvas.create_text(290, 166, text="Fareyle yukarıya imzanızı atın", fill="#9CA3AF", font=(FONT_FAMILY, 9), tags="guide")

        self.pad_canvas.bind("<ButtonPress-1>", self._on_down)
        self.pad_canvas.bind("<B1-Motion>", self._on_move)
        self.pad_canvas.bind("<ButtonRelease-1>", self._on_up)

        # İmza adı + Kaydet / Yerleştir satırı
        act = ctk.CTkFrame(self, fg_color="transparent")
        act.pack(fill="x", padx=16, pady=(0, 10))
        self.name_entry = ctk.CTkEntry(
            act,
            placeholder_text="İmza adı (ör. Enes Resmi İmza)",
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self.name_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            act,
            text="💾 Kaydet",
            width=92,
            height=32,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self.save_current_signature,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            act,
            text="✓ Belgeye Yerleştir",
            width=142,
            height=32,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.place_current_signature,
        ).pack(side="right")

        # Kayıtlı İmzalar Galerisi
        ctk.CTkLabel(
            self,
            text="Kayıtlı Şeffaf İmzalarınız (Tıklayıp doğrudan belgeye yerleştirin):",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(2, 4))

        self.gallery_frame = ctk.CTkScrollableFrame(
            self,
            orientation="horizontal",
            height=110,
            fg_color=COLORS["bg_surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        self.gallery_frame.pack(fill="x", padx=16, pady=(0, 12))

    def _set_color(self, hex_c: str):
        self._pen_color = hex_c
        for c, b in self._color_btns.items():
            b.configure(fg_color=COLORS["peach_bg"] if c == hex_c else "#FFFFFF")

    def _on_width_pick(self, val: str):
        self._pen_width = {"İnce": 2, "Orta": 4, "Kalın": 7}.get(val, 4)

    def clear_pad(self):
        self._strokes.clear()
        self._cur_pts.clear()
        self._imported_rgba = None
        self.pad_canvas.delete("sig_ink")

    def _on_down(self, event):
        self._imported_rgba = None
        self._cur_pts = [(float(event.x), float(event.y))]
        r = max(1.0, self._pen_width * 0.5)
        self.pad_canvas.create_oval(
            event.x - r, event.y - r, event.x + r, event.y + r,
            fill=self._pen_color, outline=self._pen_color, tags="sig_ink",
        )

    def _on_move(self, event):
        if not self._cur_pts:
            return
        x0, y0 = self._cur_pts[-1]
        x1, y1 = float(event.x), float(event.y)
        if (x1 - x0) ** 2 + (y1 - y0) ** 2 < 2.0:
            return
        self._cur_pts.append((x1, y1))
        self.pad_canvas.create_line(
            x0, y0, x1, y1,
            fill=self._pen_color,
            width=self._pen_width,
            capstyle=tk.ROUND,
            joinstyle=tk.ROUND,
            tags="sig_ink",
        )

    def _on_up(self, _event=None):
        if self._cur_pts:
            self._strokes.append((list(self._cur_pts), self._pen_color, self._pen_width))
            self._cur_pts.clear()

    def render_pad_to_rgba(self) -> Image.Image | None:
        """Çizilen imzayı 2x süper-örnekleme ile şeffaf arka planlı RGBA PNG görüntüsüne dönüştürür."""
        if self._imported_rgba is not None:
            return self._imported_rgba
        if not self._strokes:
            return None
        w = max(580, self.pad_canvas.winfo_width() or 580)
        h = max(190, self.pad_canvas.winfo_height() or 190)
        sc = 2
        hi = Image.new("RGBA", (w * sc, h * sc), (0, 0, 0, 0))
        dr = ImageDraw.Draw(hi)
        for pts, col_hex, lw in self._strokes:
            hx = col_hex.lstrip("#")
            rgb = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), 255)
            pw = max(2, int(lw * sc))
            if len(pts) == 1:
                px, py = pts[0][0] * sc, pts[0][1] * sc
                dr.ellipse([px - pw / 2, py - pw / 2, px + pw / 2, py + pw / 2], fill=rgb)
            else:
                scaled = [(px * sc, py * sc) for px, py in pts]
                dr.line(scaled, fill=rgb, width=pw, joint="curve")
                for px, py in scaled:
                    dr.ellipse([px - pw / 2, py - pw / 2, px + pw / 2, py + pw / 2], fill=rgb)
        out = hi.resize((w, h), Image.Resampling.LANCZOS)
        return crop_rgba_tight(out, pad_px=8)

    def _import_image_signature(self):
        p = filedialog.askopenfilename(
            title="İmza Görseli Seçin (PNG / JPG)",
            filetypes=[("Görsel Dosyaları", "*.png *.jpg *.jpeg *.bmp *.webp")],
            parent=self,
        )
        if not p:
            return
        try:
            with Image.open(p) as raw_im:
                clean_paper = messagebox.askyesno(
                    "Arka Plan Şeffaflığı",
                    "Seçilen görsel beyaz kâğıt üzerine atılmış fotoğraf/tarama ise beyaz arka plan otomatik silinip şeffaf yapılsın mı?",
                    parent=self,
                )
                if clean_paper:
                    rgba = remove_paper_background_rgba(raw_im)
                else:
                    rgba = crop_rgba_tight(raw_im.convert("RGBA"))
            self.clear_pad()
            self._imported_rgba = rgba
            disp = rgba.copy()
            disp.thumbnail((540, 170), Image.Resampling.LANCZOS)
            ph = ImageTk.PhotoImage(disp, master=self.pad_canvas)
            self._thumb_refs.append(ph)
            self.pad_canvas.create_image(290, 95, image=ph, tags="sig_ink")
            if not self.name_entry.get().strip():
                self.name_entry.insert(0, os.path.splitext(os.path.basename(p))[0])
        except Exception as err:
            messagebox.showerror("Hata", f"İmza görseli yüklenemedi:\n{err}", parent=self)

    def save_current_signature(self):
        rgba = self.render_pad_to_rgba()
        if rgba is None:
            messagebox.showinfo("İmza Boş", "Lütfen önce tuvale imza çizin veya bir görsel yükleyin.", parent=self)
            return
        self.sig_store.save_signature(rgba, name=self.name_entry.get())
        self._refresh_saved_gallery()

    def place_current_signature(self):
        rgba = self.render_pad_to_rgba()
        if rgba is None:
            messagebox.showinfo("İmza Boş", "Lütfen önce tuvale imza çizin veya aşağıdan kayıtlı imzanızı seçin.", parent=self)
            return
        lbl = self.name_entry.get().strip() or "El Yazısı İmza"
        if not self.sig_store.list_signatures() and self.name_entry.get().strip():
            self.sig_store.save_signature(rgba, name=lbl)
        self._on_select_rgba(rgba, lbl)
        self.destroy()

    def _refresh_saved_gallery(self):
        for w in self.gallery_frame.winfo_children():
            w.destroy()
        self._thumb_refs.clear()
        items = self.sig_store.list_signatures()
        if not items:
            ctk.CTkLabel(
                self.gallery_frame,
                text="Henüz kayıtlı imzanız yok. Yukarıdan çizip 'Kaydet' diyebilirsiniz.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_muted"],
            ).pack(padx=14, pady=32)
            return

        for it in items:
            card = ctk.CTkFrame(
                self.gallery_frame,
                fg_color="#FFFFFF",
                corner_radius=8,
                border_width=1,
                border_color=COLORS["border"],
            )
            card.pack(side="left", padx=5, pady=6)
            try:
                with Image.open(it["path"]) as im:
                    rgba = im.convert("RGBA")
                prev = rgba.copy()
                prev.thumbnail((116, 48), Image.Resampling.LANCZOS)
                ctk_im = ctk.CTkImage(light_image=prev, size=(max(24, prev.width), max(16, prev.height)))
                self._thumb_refs.append(ctk_im)
            except Exception:
                continue

            btn_pick = ctk.CTkButton(
                card,
                text="",
                image=ctk_im,
                width=126,
                height=54,
                fg_color="#FFFFFF",
                hover_color="#EEF2FF",
                command=lambda p=it["path"], nm=it["name"]: self._pick_saved(p, nm),
            )
            btn_pick.pack(padx=4, pady=(4, 2))

            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=(0, 3))
            short_n = it["name"] if len(it["name"]) <= 13 else it["name"][:11] + ".."
            ctk.CTkLabel(row, text=short_n, font=ctk.CTkFont(family=FONT_FAMILY, size=10), text_color=COLORS["text_main"]).pack(side="left", padx=2)
            ctk.CTkButton(
                row,
                text="✕",
                width=18,
                height=18,
                corner_radius=5,
                fg_color="transparent",
                hover_color=COLORS["rose_bg"],
                text_color=COLORS["rose_text"],
                font=ctk.CTkFont(size=10, weight="bold"),
                command=lambda p=it["path"]: self._delete_saved(p),
            ).pack(side="right")

    def _pick_saved(self, path: str, name: str):
        with Image.open(path) as im:
            rgba = im.convert("RGBA")
        self._on_select_rgba(rgba, name)
        self.destroy()

    def _delete_saved(self, path: str):
        self.sig_store.delete_signature(path)
        self._refresh_saved_gallery()


class StampPickerDialog(ctk.CTkToplevel):
    """Hazır resmî Türkçe damgalar ve tarihli özel damga oluşturucu penceresi."""

    def __init__(self, master, on_select_rgba):
        super().__init__(master)
        self._on_select_rgba = on_select_rgba
        self._custom_color = "#15803D"

        self.title("Hazır ve Özel Damga")
        self.geometry("460x420")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_main"])
        if master is not None:
            try:
                self.transient(master)
            except Exception:
                pass

        ctk.CTkLabel(
            self,
            text="🔖 Belgeye Basılacak Damgayı Seçin",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 6))

        self.date_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            self,
            text="Damganın altına bugünün tarihini otomatik ekle",
            variable=self.date_var,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=16, pady=(0, 8))

        grid = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=10, border_width=1, border_color=COLORS["border"])
        grid.pack(fill="x", padx=16, pady=(0, 12))
        grid.grid_columnconfigure((0, 1), weight=1)

        for idx, (_key, label, col_hex, _tip) in enumerate(OFFICE_STAMP_PRESETS):
            r, c = divmod(idx, 2)
            ctk.CTkButton(
                grid,
                text=label,
                height=38,
                corner_radius=8,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
                fg_color=COLORS["bg_card"],
                hover_color=COLORS["tab_hover"],
                border_width=2,
                border_color=col_hex,
                text_color=col_hex,
                command=lambda lbl=label, hx=col_hex: self._choose(lbl, hx),
            ).grid(row=r, column=c, sticky="ew", padx=8, pady=6)

        ctk.CTkLabel(
            self,
            text="Veya Özel Damga Metni:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(2, 4))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 8))
        self.custom_entry = ctk.CTkEntry(
            row,
            placeholder_text="Özel damga metni (ör. ASLINA UYGUNDUR)",
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self.custom_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            row,
            text="Uygula",
            width=86,
            height=34,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._choose_custom,
        ).pack(side="right")

        col_row = ctk.CTkFrame(self, fg_color="transparent")
        col_row.pack(fill="x", padx=16)
        ctk.CTkLabel(col_row, text="Özel Damga Rengi:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_muted"]).pack(side="left", padx=(0, 8))
        for hx in ("#15803D", "#DC2626", "#2563EB", "#D97706", "#7C3AED"):
            ctk.CTkButton(
                col_row,
                text="",
                width=22,
                height=22,
                corner_radius=11,
                fg_color=hx,
                hover_color=hx,
                command=lambda c=hx: setattr(self, "_custom_color", c),
            ).pack(side="left", padx=3)

        self.lift()
        self.focus_force()

    def _choose(self, label: str, color_hex: str):
        rgba = render_text_stamp_rgba(label, color_hex=color_hex, include_date=bool(self.date_var.get()))
        self._on_select_rgba(rgba, f"Damga: {label}")
        self.destroy()

    def _choose_custom(self):
        txt = self.custom_entry.get().strip()
        if not txt:
            return
        self._choose(txt, self._custom_color)


class InlineWidgetEditorPopup(ctk.CTkFrame):
    """Tıklanan PDF Form alanını (Metin veya Açılır Liste) doğrudan yerinde düzenler."""

    def __init__(
        self,
        master,
        widget_info: dict,
        anchor_x: int,
        anchor_y: int,
        on_commit,
        on_close,
    ):
        is_choice = widget_info["kind"] in ("combobox", "listbox") and bool(widget_info.get("choices"))
        is_multi = bool(widget_info.get("multiline")) and not is_choice
        pop_w = 320
        pop_h = 165 if is_multi else 120
        super().__init__(
            master,
            width=pop_w,
            height=pop_h,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            border_width=2,
            border_color="#4F46E5",
        )
        self._on_commit = on_commit
        self._on_close = on_close
        self._is_choice = is_choice
        self._is_multi = is_multi

        rel_x = max(12, min(anchor_x, master.winfo_width() - pop_w - 14))
        rel_y = max(92, min(anchor_y, master.winfo_height() - pop_h - 44))
        self.place(x=rel_x, y=rel_y)
        self.lift()
        self.pack_propagate(False)

        fld_lbl = widget_info.get("label") or widget_info.get("name") or "Form Alanı"
        short_lbl = fld_lbl if len(fld_lbl) <= 34 else fld_lbl[:31] + "..."
        hdr = ctk.CTkFrame(self, fg_color="#EEF2FF", corner_radius=7, height=28)
        hdr.pack(fill="x", padx=4, pady=(4, 4))
        hdr.pack_propagate(False)
        ctk.CTkLabel(
            hdr,
            text=f"📝 {short_lbl}",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color="#312E81",
        ).pack(side="left", padx=8)
        ctk.CTkButton(
            hdr,
            text="✕",
            width=22,
            height=20,
            corner_radius=5,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            command=self._on_close,
        ).pack(side="right", padx=4)

        cur_val = str(widget_info.get("value") or "")
        if is_choice:
            choices = list(widget_info["choices"])
            if cur_val and cur_val not in choices:
                choices.insert(0, cur_val)
            self._choice_var = ctk.StringVar(value=cur_val or choices[0])
            self.input_widget = ctk.CTkComboBox(
                self,
                values=choices,
                variable=self._choice_var,
                height=32,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            )
            self.input_widget.pack(fill="x", padx=10, pady=4)
        elif is_multi:
            self.input_widget = ctk.CTkTextbox(
                self,
                height=72,
                corner_radius=7,
                border_width=1,
                border_color=COLORS["border"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            )
            self.input_widget.pack(fill="both", expand=True, padx=10, pady=(2, 4))
            if cur_val:
                self.input_widget.insert("1.0", cur_val)
            self.input_widget.bind("<Control-Return>", lambda _e: self._submit())
        else:
            self.input_widget = ctk.CTkEntry(
                self,
                height=32,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            )
            self.input_widget.pack(fill="x", padx=10, pady=4)
            if cur_val:
                self.input_widget.insert(0, cur_val)
            self.input_widget.bind("<Return>", lambda _e: self._submit())
            self.input_widget.bind("<Escape>", lambda _e: self._on_close())

        btm = ctk.CTkFrame(self, fg_color="transparent", height=32)
        btm.pack(fill="x", padx=10, pady=(2, 6))
        ctk.CTkButton(
            btm,
            text="✓ Formu Güncelle",
            height=28,
            corner_radius=7,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._submit,
        ).pack(side="right")

        self.after(25, self._focus_input)

    def _focus_input(self):
        if not self.winfo_exists():
            return
        try:
            self.input_widget.focus_set()
            if not self._is_choice and not self._is_multi:
                self.input_widget.select_range(0, "end")
        except Exception:
            pass

    def _submit(self):
        if self._is_choice:
            val = self._choice_var.get()
        elif self._is_multi:
            val = self.input_widget.get("1.0", "end-1c")
        else:
            val = self.input_widget.get()
        self._on_commit(val)


class SnapshotToastPopup(ctk.CTkFrame):
    """Snapshot kırpma sonrası canlı küçük önizleme ve PNG kaydetme çubuğu."""

    def __init__(self, master, snap_img: Image.Image, clipboard_ok: bool, on_save_png, on_close):
        super().__init__(
            master,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            border_width=1.5,
            border_color="#D97706",
            height=58,
        )
        self._on_save_png = on_save_png
        self._on_close = on_close

        prev = snap_img.copy()
        prev.thumbnail((72, 42), Image.Resampling.LANCZOS)
        self._ctk_thumb = ctk.CTkImage(light_image=prev, size=(max(20, prev.width), max(16, prev.height)))

        ctk.CTkLabel(self, text="", image=self._ctk_thumb).pack(side="left", padx=(10, 8), pady=6)
        msg = (
            f"📷 {snap_img.width}×{snap_img.height} px (300 DPI) Windows panosuna kopyalandı!"
            if clipboard_ok
            else f"📷 {snap_img.width}×{snap_img.height} px (300 DPI) bölge yakalandı"
        )
        ctk.CTkLabel(
            self,
            text=msg,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 12))

        ctk.CTkButton(
            self,
            text="💾 PNG Kaydet",
            width=102,
            height=28,
            corner_radius=7,
            fg_color="#FEF3C7",
            hover_color="#FDE68A",
            text_color="#92400E",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=lambda im=snap_img: self._on_save_png(im),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            self,
            text="✕",
            width=26,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            command=self._on_close,
        ).pack(side="right", padx=(2, 8))

        self.place(relx=0.5, y=102, anchor="n")
        self.lift()


class HeaderFooterDialog(ctk.CTkToplevel):
    """Üstbilgi, altbilgi ve dinamik sayfa numarası ekleme ayar penceresi."""

    def __init__(self, master, total_pages: int, doc_title: str, on_apply):
        super().__init__(master)
        self.total_pages = max(1, int(total_pages))
        self.doc_title = doc_title or "Belge.pdf"
        self._on_apply = on_apply
        self._color_hex = "#334155"
        self._active_entry: ctk.CTkEntry | None = None

        self.title("Üstbilgi, Altbilgi ve Sayfa Numarası Ekle")
        self.geometry("620x520")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_main"])
        if master is not None:
            try:
                self.transient(master)
            except Exception:
                pass

        self._build_ui()
        self.lift()
        self.focus_force()

    def _build_ui(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(12, 6))
        ctk.CTkLabel(
            hdr,
            text="Üstbilgi / Altbilgi & Sayfa Numarası",
            font=ctk.CTkFont(family=FONT_FAMILY, size=15, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        # Hazır Şablonlar + Değişkenler
        pre = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=9, border_width=1, border_color=COLORS["border"])
        pre.pack(fill="x", padx=18, pady=(0, 8))
        ctk.CTkLabel(pre, text="Hızlı Şablonlar:", font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), text_color=COLORS["text_main"]).pack(side="left", padx=(10, 6), pady=7)
        for p_lbl, fn in (
            ("Sayfa 1 / N (Alt Orta)", lambda: self._apply_preset("", "", "", "", "Sayfa {page} / {total}", "")),
            ("Sadece No (Alt Sağ)", lambda: self._apply_preset("", "", "", "", "", "{page}")),
            ("Kurumsal Başlık + Tarih", lambda: self._apply_preset("{title}", "", "{date}", "", "Sayfa {page} / {total}", "")),
        ):
            ctk.CTkButton(
                pre,
                text=p_lbl,
                height=26,
                corner_radius=6,
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                text_color=COLORS["sand_text"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                command=fn,
            ).pack(side="left", padx=3, pady=7)

        # 6 Slot (Sol / Orta / Sağ)
        slots_card = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=10, border_width=1, border_color=COLORS["border"])
        slots_card.pack(fill="x", padx=18, pady=(0, 8))
        slots_card.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(slots_card, text="Üstbilgi (Üst Sol / Üst Orta / Üst Sağ):", font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), text_color=COLORS["text_main"]).grid(row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(8, 4))
        self.ent_hl = self._make_slot_entry(slots_card, "Üst Sol", 1, 0)
        self.ent_hc = self._make_slot_entry(slots_card, "Üst Orta", 1, 1)
        self.ent_hr = self._make_slot_entry(slots_card, "Üst Sağ", 1, 2)

        ctk.CTkLabel(slots_card, text="Altbilgi (Alt Sol / Alt Orta / Alt Sağ):", font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), text_color=COLORS["text_main"]).grid(row=2, column=0, columnspan=3, sticky="w", padx=10, pady=(8, 4))
        self.ent_fl = self._make_slot_entry(slots_card, "Alt Sol", 3, 0)
        self.ent_fc = self._make_slot_entry(slots_card, "Alt Orta", 3, 1, default="Sayfa {page} / {total}")
        self.ent_fr = self._make_slot_entry(slots_card, "Alt Sağ", 3, 2)
        self._active_entry = self.ent_fc

        tok_row = ctk.CTkFrame(slots_card, fg_color="transparent")
        tok_row.grid(row=4, column=0, columnspan=3, sticky="ew", padx=10, pady=(6, 8))
        ctk.CTkLabel(tok_row, text="Odaklanan kutuya ekle:", font=ctk.CTkFont(family=FONT_FAMILY, size=10), text_color=COLORS["text_muted"]).pack(side="left", padx=(0, 6))
        for tok, tip in (("{page}", "Sayfa No"), ("{total}", "Toplam Sayfa"), ("{date}", "Bugün"), ("{title}", "Belge Adı")):
            ctk.CTkButton(
                tok_row,
                text=f"+ {tip}",
                height=24,
                width=74,
                corner_radius=5,
                fg_color="#EEF2FF",
                hover_color="#E0E7FF",
                text_color="#3730A3",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                command=lambda t=tok: self._insert_token(t),
            ).pack(side="left", padx=2)

        # Görünüm & Sayfa Ayarları
        opt = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=10, border_width=1, border_color=COLORS["border"])
        opt.pack(fill="x", padx=18, pady=(0, 8))

        r1 = ctk.CTkFrame(opt, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkLabel(r1, text="Başlangıç No:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_main"]).pack(side="left")
        self.ent_start = ctk.CTkEntry(r1, width=48, height=28, justify="center")
        self.ent_start.insert(0, "1")
        self.ent_start.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(r1, text="Yazı Boyutu:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_main"]).pack(side="left")
        self.ent_size = ctk.CTkEntry(r1, width=48, height=28, justify="center")
        self.ent_size.insert(0, "10")
        self.ent_size.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(r1, text="Kenar (pt):", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_main"]).pack(side="left")
        self.ent_margin = ctk.CTkEntry(r1, width=48, height=28, justify="center")
        self.ent_margin.insert(0, "24")
        self.ent_margin.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(r1, text="Renk:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_main"]).pack(side="left", padx=(4, 4))
        for hx in ("#334155", "#0F172A", "#1E3A8A", "#991B1B"):
            ctk.CTkButton(
                r1, text="", width=20, height=20, corner_radius=10, fg_color=hx, hover_color=hx,
                command=lambda c=hx: setattr(self, "_color_hex", c),
            ).pack(side="left", padx=2)

        r2 = ctk.CTkFrame(opt, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=(4, 8))
        ctk.CTkLabel(r2, text=f"Sayfa Aralığı (1–{self.total_pages}, boş=Tümü):", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_main"]).pack(side="left")
        self.ent_range = ctk.CTkEntry(r2, width=110, height=28, placeholder_text="Örn: 1-5, 8")
        self.ent_range.pack(side="left", padx=(6, 12))

        self.skip_first_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            r2,
            text="İlk sayfayı atla (Kapak)",
            variable=self.skip_first_var,
            checkbox_width=18,
            checkbox_height=18,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        btm = ctk.CTkFrame(self, fg_color="transparent")
        btm.pack(fill="x", padx=18, pady=(6, 12))
        ctk.CTkButton(
            btm, text="Vazgeç", width=90, height=34, corner_radius=8,
            fg_color=COLORS["sand_bg"], hover_color=COLORS["sand_hover"], text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.destroy,
        ).pack(side="left")
        ctk.CTkButton(
            btm, text="✓ Sayfalara Uygula", width=165, height=34, corner_radius=8,
            fg_color=COLORS["sage_bg"], hover_color=COLORS["sage_hover"], text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._submit,
        ).pack(side="right")

    def _make_slot_entry(self, parent, placeholder: str, r: int, c: int, default: str = "") -> ctk.CTkEntry:
        ent = ctk.CTkEntry(parent, height=30, placeholder_text=placeholder, font=ctk.CTkFont(family=FONT_FAMILY, size=11))
        ent.grid(row=r, column=c, sticky="ew", padx=6, pady=2)
        if default:
            ent.insert(0, default)
        ent.bind("<FocusIn>", lambda _e, w=ent: setattr(self, "_active_entry", w))
        return ent

    def _apply_preset(self, hl: str, hc: str, hr: str, fl: str, fc: str, fr: str):
        for ent, val in (
            (self.ent_hl, hl), (self.ent_hc, hc), (self.ent_hr, hr),
            (self.ent_fl, fl), (self.ent_fc, fc), (self.ent_fr, fr),
        ):
            ent.delete(0, "end")
            if val:
                ent.insert(0, val)

    def _insert_token(self, tok: str):
        tgt = self._active_entry or self.ent_fc
        try:
            tgt.insert("insert", tok)
        except Exception:
            tgt.insert("end", tok)

    def _submit(self):
        try:
            start_n = int(self.ent_start.get().strip() or "1")
            f_sz = float(self.ent_size.get().strip() or "10")
            margin = float(self.ent_margin.get().strip() or "24")
        except ValueError:
            messagebox.showerror("Hatalı Değer", "Başlangıç numarası, yazı boyutu ve kenar boşluğu sayı olmalıdır.", parent=self)
            return

        payload = {
            "header_left": self.ent_hl.get().strip(),
            "header_center": self.ent_hc.get().strip(),
            "header_right": self.ent_hr.get().strip(),
            "footer_left": self.ent_fl.get().strip(),
            "footer_center": self.ent_fc.get().strip(),
            "footer_right": self.ent_fr.get().strip(),
            "start_number": start_n,
            "font_size": f_sz,
            "margin_pt": margin,
            "color_hex": self._color_hex,
            "skip_first_page": bool(self.skip_first_var.get()),
            "page_range": self.ent_range.get().strip(),
        }
        if not any(payload[k] for k in ("header_left", "header_center", "header_right", "footer_left", "footer_center", "footer_right")):
            messagebox.showwarning("Eksik Bilgi", "Lütfen en az bir üstbilgi veya altbilgi kutusu doldurun.", parent=self)
            return
        self._on_apply(payload)
        self.destroy()


class TableExportDialog(ctk.CTkToplevel):
    """PDF'ten algılanan tabloları önizleyip Excel (.xlsx), CSV ve Panoya aktarma penceresi."""

    _STRATEGY_BADGES = {
        "lines_strict": "Çizgili PDF",
        "lines": "Çizgili PDF",
        "text": "Metin Hizalı",
        "vector_grid": "Vektör Izgara",
        "word_cluster": "Metin Kümeleme",
        "ai_vision": "AI Vision",
        "pixel_ocr": "Piksel OCR",
    }

    def __init__(
        self,
        master,
        doc,
        doc_path: str,
        tables: list[dict],
        on_start_crop_mode,
        diag_info: dict | None = None,
        on_open_ai_settings=None,
    ):
        super().__init__(master)
        self.doc = doc
        self.doc_path = doc_path
        self.tables: list[dict] = list(tables)
        self._on_start_crop = on_start_crop_mode
        self._diag_info: dict = dict(diag_info or {})
        self._on_open_ai_settings = on_open_ai_settings
        self._cur_idx = 0

        self.title("PDF Tablosundan Excel / CSV Çıkar")
        self.geometry("760x540")
        self.minsize(640, 440)
        self.configure(fg_color=COLORS["bg_main"])
        if master is not None:
            try:
                self.transient(master)
            except Exception:
                pass

        self._build_ui()
        self._refresh_table_list()
        self.lift()
        self.focus_force()

    def _build_ui(self):
        top = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=10, border_width=1, border_color=COLORS["border"])
        top.pack(fill="x", padx=14, pady=(12, 8))

        self.lbl_summary = ctk.CTkLabel(
            top,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_summary.pack(side="left", padx=12, pady=8)

        ctk.CTkButton(
            top,
            text="📐 Sayfadan Tablo Alanı Seç",
            height=28,
            corner_radius=7,
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            text_color=COLORS["peach_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._choose_region_on_page,
        ).pack(side="right", padx=(4, 10), pady=8)

        ctk.CTkButton(
            top,
            text="🔍 Tüm Belgeyi Tara",
            height=28,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._scan_all_pages,
        ).pack(side="right", padx=4, pady=8)

        if self._on_open_ai_settings is not None:
            ctk.CTkButton(
                top,
                text="⚙ AI Ayarları",
                height=28,
                corner_radius=7,
                fg_color="#EEF2FF",
                hover_color="#E0E7FF",
                text_color="#3730A3",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                command=self._open_ai_settings,
            ).pack(side="right", padx=4, pady=8)

        self.lbl_diag = ctk.CTkLabel(
            self,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS.get("text_muted", "#6B7280"),
            anchor="w",
            wraplength=710,
            justify="left",
        )
        self.lbl_diag.pack(fill="x", padx=16, pady=(0, 4))

        sel_row = ctk.CTkFrame(self, fg_color="transparent")
        sel_row.pack(fill="x", padx=14, pady=(0, 6))
        ctk.CTkLabel(sel_row, text="Önizlenen Tablo:", font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"), text_color=COLORS["text_main"]).pack(side="left", padx=(0, 8))
        self.cmb_table = ctk.CTkComboBox(
            sel_row,
            values=["Tablo Yok"],
            command=self._on_pick_table,
            width=320,
            height=28,
            state="readonly",
        )
        self.cmb_table.pack(side="left")

        self.tree_wrap = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=9, border_width=1, border_color=COLORS["border"])
        self.tree_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        try:
            st = ttk.Style(self)
            st.configure(
                "TablePreview.Treeview",
                background=COLORS["bg_surface"],
                fieldbackground=COLORS["bg_surface"],
                foreground=COLORS["text_main"],
                rowheight=24,
            )
            st.configure(
                "TablePreview.Treeview.Heading",
                background=COLORS["bg_card"],
                foreground=COLORS["text_main"],
                font=(FONT_FAMILY, 10, "bold"),
            )
            self.tree = ttk.Treeview(self.tree_wrap, show="headings", style="TablePreview.Treeview")
        except Exception:
            self.tree = ttk.Treeview(self.tree_wrap, show="headings")
        ys = ttk.Scrollbar(self.tree_wrap, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(self.tree_wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y", padx=(0, 3), pady=3)
        xs.pack(side="bottom", fill="x", padx=3, pady=(0, 3))
        self.tree.pack(fill="both", expand=True, padx=(4, 0), pady=(4, 0))

        btm = ctk.CTkFrame(self, fg_color="transparent")
        btm.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(
            btm, text="Kapat", width=80, height=34, corner_radius=8,
            fg_color=COLORS["sand_bg"], hover_color=COLORS["sand_hover"], text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.destroy,
        ).pack(side="left")

        self.btn_xlsx = ctk.CTkButton(
            btm, text="📊 Excel Kaydet (.xlsx)", width=175, height=34, corner_radius=8,
            fg_color=COLORS["sage_bg"], hover_color=COLORS["sage_hover"], text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.save_xlsx_dialog,
        )
        self.btn_xlsx.pack(side="right", padx=(6, 0))

        self.btn_csv = ctk.CTkButton(
            btm, text="📄 CSV Kaydet (.csv)", width=148, height=34, corner_radius=8,
            fg_color="#EEF2FF", hover_color="#E0E7FF", text_color="#3730A3",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.save_csv_dialog,
        )
        self.btn_csv.pack(side="right", padx=6)

        self.btn_clip = ctk.CTkButton(
            btm, text="📋 Panoya Kopyala (Excel)", width=180, height=34, corner_radius=8,
            fg_color=COLORS["peach_bg"], hover_color=COLORS["peach_hover"], text_color=COLORS["peach_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.copy_to_clipboard,
        )
        self.btn_clip.pack(side="right")

    def _open_ai_settings(self):
        if callable(self._on_open_ai_settings):
            try:
                self._on_open_ai_settings()
            except Exception:
                pass

    def _choose_region_on_page(self):
        self.destroy()
        self._on_start_crop()

    def _scan_all_pages(self):
        if self.doc is None:
            return
        self.lbl_summary.configure(text="⏳ Tüm sayfalar taranıyor...")
        self.update_idletasks()
        found = extract_tables_from_document(self.doc)
        self.tables = found
        self._diag_info = {}
        self._cur_idx = 0
        self._refresh_table_list()

    def _refresh_table_list(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        if not self.tables:
            self.lbl_summary.configure(text="⚠ Seçilen alanda tablo algılanamadı — 'Sayfadan Tablo Alanı Seç' ile tekrar çizin.")
            ai_err = (self._diag_info or {}).get("ai_error", "").strip()
            if ai_err:
                self.lbl_diag.configure(text=f"Tanı bilgisi: AI Vision hatası ({ai_err}) ve çevrimdışı OCR hücre tespit edemedi. AI Ayarları'ndan anahtar/modelinizi kontrol edin veya tablo kenarlarını hafifçe dıştan seçin.")
            else:
                self.lbl_diag.configure(text="İpucu: Tabloyu tüm başlık ve sütunlarını kapsayacak şekilde biraz daha geniş seçmeyi deneyin; taranmış/görsel tablolarda AI Ayarları doğruluk sağlar.")
            self.cmb_table.configure(values=["Tablo Bulunamadı"])
            self.cmb_table.set("Tablo Bulunamadı")
            self.tree["columns"] = ()
            for b in (self.btn_xlsx, self.btn_csv, self.btn_clip):
                b.configure(state="disabled")
            return

        first_strat = self._STRATEGY_BADGES.get(self.tables[0].get("strategy", ""), "PDF")
        self.lbl_summary.configure(text=f"✓ {len(self.tables)} tablo çıkarıldı ({first_strat})")
        self.lbl_diag.configure(text="")
        labels = []
        for i, t in enumerate(self.tables):
            badge = self._STRATEGY_BADGES.get(t.get("strategy", ""), "Tablo")
            labels.append(f"{t.get('title', f'Tablo {i+1}')} [{badge}] ({t['row_count']}×{t['col_count']})")
        self.cmb_table.configure(values=labels)
        self._cur_idx = min(self._cur_idx, len(self.tables) - 1)
        self.cmb_table.set(labels[self._cur_idx])
        for b in (self.btn_xlsx, self.btn_csv, self.btn_clip):
            b.configure(state="normal")
        self._render_preview(self.tables[self._cur_idx])

    def _on_pick_table(self, choice: str):
        vals = list(self.cmb_table.cget("values") or ())
        if choice in vals:
            self._cur_idx = vals.index(choice)
            self._render_preview(self.tables[self._cur_idx])

    def _render_preview(self, tbl: dict):
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = tbl.get("rows") or []
        if not rows:
            self.tree["columns"] = ()
            return
        max_c = max(len(r) for r in rows)
        col_ids = [f"c{i}" for i in range(max_c)]
        self.tree["columns"] = col_ids
        headers = rows[0] if rows else []
        for i, cid in enumerate(col_ids):
            h_txt = (headers[i] if i < len(headers) and headers[i] else f"Sütun {i + 1}")[:28]
            self.tree.heading(cid, text=h_txt)
            self.tree.column(cid, width=120, minwidth=60, stretch=True)
        start_r = 1 if len(rows) > 1 else 0
        for row in rows[start_r:]:
            padded = [row[i] if i < len(row) else "" for i in range(max_c)]
            self.tree.insert("", "end", values=padded)

    def copy_to_clipboard(self):
        if not self.tables:
            return
        tsv = tables_to_tsv(self.tables)
        try:
            self.clipboard_clear()
            self.clipboard_append(tsv)
            self.lbl_summary.configure(text="✓ Panoya kopyalandı — Excel'e Ctrl+V ile yapıştırabilirsiniz!")
        except Exception as err:
            messagebox.showerror("Pano Hatası", str(err), parent=self)

    def save_xlsx_dialog(self):
        if not self.tables:
            return
        base = os.path.splitext(os.path.basename(self.doc_path or "Tablolar"))[0]
        out_p = filedialog.asksaveasfilename(
            title="Excel Dosyası Olarak Kaydet (.xlsx)",
            defaultextension=".xlsx",
            initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
            initialfile=f"{base}_tablo.xlsx",
            filetypes=[("Excel Çalışma Kitabı", "*.xlsx")],
            parent=self,
        )
        if not out_p:
            return
        export_tables_to_xlsx(self.tables, out_p)
        messagebox.showinfo("Excel Kaydedildi", f"{len(self.tables)} tablo başarıyla aktarıldı:\n{out_p}", parent=self)

    def save_csv_dialog(self):
        if not self.tables:
            return
        base = os.path.splitext(os.path.basename(self.doc_path or "Tablolar"))[0]
        out_p = filedialog.asksaveasfilename(
            title="CSV Dosyası Olarak Kaydet (.csv)",
            defaultextension=".csv",
            initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
            initialfile=f"{base}_tablo.csv",
            filetypes=[("CSV Dosyası", "*.csv")],
            parent=self,
        )
        if not out_p:
            return
        export_tables_to_csv(self.tables, out_p)
        messagebox.showinfo("CSV Kaydedildi", f"{len(self.tables)} tablo CSV olarak kaydedildi:\n{out_p}", parent=self)

