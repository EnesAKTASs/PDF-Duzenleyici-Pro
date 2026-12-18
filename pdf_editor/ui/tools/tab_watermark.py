"""Sekme 5: Filigran (Watermark) Ekleme arayüzü."""

import os
import threading
from tkinter import filedialog, messagebox
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.core.pdf_helpers import EncryptedPDFError, get_pdf_page_count, is_same_path
from pdf_editor.services.pdf_operations import apply_watermark


class WatermarkTab:
    """PDF sayfalarına metin filigranı ekleme sekmesi."""

    def __init__(self, parent, set_status, window: ctk.CTkToplevel | None = None):
        self.parent = parent
        self.window = window
        self.set_status = set_status

        self.watermark_file_path: str | None = None
        self.is_applying_wm: bool = False
        self._build_ui()

    def _build_ui(self):
        container = ctk.CTkFrame(self.parent, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=14, pady=10)

        file_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        file_box.pack(fill="x", pady=(2, 10))

        ctk.CTkButton(
            file_box,
            text="PDF Dosyası Seç",
            command=self.select_watermark_file,
            width=160,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        ).pack(side="left", padx=12, pady=12)

        self.wm_file_label = ctk.CTkLabel(
            file_box,
            text="Henüz bir PDF seçilmedi.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=COLORS["text_muted"],
        )
        self.wm_file_label.pack(side="left", padx=6, pady=12)

        opt_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        opt_box.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            opt_box,
            text="Filigran Metni:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=14, pady=(12, 4))

        self.wm_text_entry = ctk.CTkEntry(
            opt_box,
            placeholder_text="Örnek: GİZLİDİR, TASLAK, FİRMA ADI...",
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.wm_text_entry.pack(fill="x", padx=14, pady=(0, 10))
        self.wm_text_entry.insert(0, "GİZLİDİR / CONFIDENTIAL")

        row_typo = ctk.CTkFrame(opt_box, fg_color="transparent")
        row_typo.pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkLabel(
            row_typo,
            text="Yazı Tipi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 6))

        self.wm_font_var = ctk.StringVar(value="Helvetica (Modern)")
        self.wm_font_menu = ctk.CTkOptionMenu(
            row_typo,
            values=["Helvetica (Modern)", "Times Roman (Klasik)", "Courier (Daktilo)"],
            variable=self.wm_font_var,
            width=150,
            fg_color=COLORS["sand_bg"],
            button_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        )
        self.wm_font_menu.pack(side="left", padx=(0, 16))

        ctk.CTkLabel(
            row_typo,
            text="Stil:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 6))

        self.wm_style_var = ctk.StringVar(value="Kalın (Bold)")
        self.wm_style_menu = ctk.CTkOptionMenu(
            row_typo,
            values=["Normal", "Kalın (Bold)", "İtalik", "Kalın İtalik"],
            variable=self.wm_style_var,
            width=120,
            fg_color=COLORS["sand_bg"],
            button_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        )
        self.wm_style_menu.pack(side="left", padx=(0, 16))

        ctk.CTkLabel(
            row_typo,
            text="Boyut:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 6))

        self.wm_size_var = ctk.StringVar(value="Otomatik")
        self.wm_size_menu = ctk.CTkOptionMenu(
            row_typo,
            values=["Otomatik", "Küçük (32 pt)", "Orta (48 pt)", "Büyük (64 pt)", "Çok Büyük (84 pt)"],
            variable=self.wm_size_var,
            width=125,
            fg_color=COLORS["sand_bg"],
            button_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        )
        self.wm_size_menu.pack(side="left")

        row_params = ctk.CTkFrame(opt_box, fg_color="transparent")
        row_params.pack(fill="x", padx=14, pady=(0, 14))

        ctk.CTkLabel(
            row_params,
            text="Saydamlık:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 6))

        self.wm_opacity_slider = ctk.CTkSlider(
            row_params,
            from_=0.05,
            to=0.6,
            number_of_steps=11,
            width=160,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
        )
        self.wm_opacity_slider.pack(side="left", padx=(0, 20))
        self.wm_opacity_slider.set(0.25)

        ctk.CTkLabel(
            row_params,
            text="Renk:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 6))

        self.wm_color_var = ctk.StringVar(value="Gri")
        ctk.CTkSegmentedButton(
            row_params,
            values=["Gri", "Kırmızı", "Mavi", "Siyah"],
            variable=self.wm_color_var,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            selected_hover_color=COLORS["honey_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        ).pack(side="left")

        run_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        run_box.pack(fill="x", pady=(0, 4))

        self.wm_run_btn = ctk.CTkButton(
            run_box,
            text="Filigranı Ekle ve Kaydet",
            command=self.apply_watermark,
            height=44,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.wm_run_btn.pack(fill="x", padx=14, pady=(12, 12))

    def select_watermark_file(self):
        if self.is_applying_wm:
            return
        path = filedialog.askopenfilename(title="Filigran Eklenecek PDF'i Seçin", filetypes=[("PDF Dosyaları", "*.pdf")])
        if not path:
            return
        try:
            count = get_pdf_page_count(path)
            self.watermark_file_path = path
            self.wm_file_label.configure(text=f"{os.path.basename(path)}  —  ({count} sayfa)", text_color=COLORS["text_main"])
            self.set_status(f"Yüklendi: {os.path.basename(path)}")
        except EncryptedPDFError:
            messagebox.showwarning("Şifreli Dosya", "Bu PDF şifre korumalı olduğu için açılamadı.")
        except Exception as e:
            messagebox.showerror("Hata", f"PDF okunamadı:\n{e}")

    def apply_watermark(self):
        if self.is_applying_wm:
            return
        if not self.watermark_file_path:
            messagebox.showwarning("Uyarı", "Lütfen önce bir PDF dosyası seçin.")
            return

        wm_text = self.wm_text_entry.get().strip()
        if not wm_text:
            messagebox.showwarning("Uyarı", "Lütfen bir filigran metni girin.")
            return

        base_name = os.path.splitext(os.path.basename(self.watermark_file_path))[0]
        out_path = filedialog.asksaveasfilename(
            title="Filigranlı PDF'i Kaydet",
            defaultextension=".pdf",
            initialfile=f"{base_name}_filigranli.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
        )
        if not out_path:
            return

        if is_same_path(out_path, self.watermark_file_path):
            messagebox.showerror("Hata", "Kaynak dosyanın üzerine doğrudan kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.")
            return

        src_path = self.watermark_file_path
        opacity = self.wm_opacity_slider.get()
        color_choice = self.wm_color_var.get()
        sel_font = self.wm_font_var.get()
        sel_style = self.wm_style_var.get()
        sel_size = self.wm_size_var.get()

        if self.window is None or not hasattr(self.window, "dispatcher"):
            try:
                self.set_status("Filigran sayfalara uygulanıyor...")
                apply_watermark(src_path, out_path, wm_text, opacity, color_choice, sel_font, sel_style, sel_size)
                self.set_status(f"✓ Filigran başarıyla eklendi: {os.path.basename(out_path)}")
                messagebox.showinfo("Başarılı", f"Filigran tüm sayfalara eklendi!\n\nDosya:\n{out_path}")
            except Exception as e:
                self.set_status("Filigran eklenirken hata oluştu.")
                messagebox.showerror("Hata", f"Filigran eklenemedi:\n{e}")
            return

        self.is_applying_wm = True
        self.wm_run_btn.configure(state="disabled")
        self.set_status("Filigran sayfalara uygulanıyor, lütfen bekleyin...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                apply_watermark(src_path, out_path, wm_text, opacity, color_choice, sel_font, sel_style, sel_size)
                self.window.dispatcher.post(self._on_wm_done, True, out_path, "")
            except Exception as exc:
                self.window.dispatcher.post(self._on_wm_done, False, out_path, str(exc))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_wm_done(self, ok: bool, out_path: str, err_msg: str):
        self.is_applying_wm = False
        if self.window is not None and not self.window.winfo_exists():
            return
        self.wm_run_btn.configure(state="normal")
        if ok:
            self.set_status(f"✓ Filigran başarıyla eklendi: {os.path.basename(out_path)}")
            messagebox.showinfo("Başarılı", f"Filigran tüm sayfalara eklendi!\n\nDosya:\n{out_path}")
        else:
            self.set_status("Filigran eklenirken hata oluştu.")
            messagebox.showerror("Hata", f"Filigran eklenemedi:\n{err_msg}")
