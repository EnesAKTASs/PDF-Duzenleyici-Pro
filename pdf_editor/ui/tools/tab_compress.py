"""Sekme 3: PDF Küçültme / Sıkıştırma arayüzü."""

import os
import threading
from tkinter import filedialog, messagebox
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.core.pdf_helpers import (
    EncryptedPDFError,
    analyze_pdf_content,
    format_file_size,
    is_same_path,
)
from pdf_editor.services.pdf_operations import compress_pdf


class CompressTab:
    """PDF boyutunu kayıpsız veya görsel sıkıştırma ile küçültme sekmesi."""

    def __init__(self, parent, window: ctk.CTkToplevel, set_status):
        self.parent = parent
        self.window = window
        self.set_status = set_status

        self.compress_file_path: str | None = None
        self.compress_file_size: int = 0
        self.is_analyzing: bool = False
        self.is_compressing: bool = False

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
        file_box.pack(fill="x", pady=(2, 12))

        top_row = ctk.CTkFrame(file_box, fg_color="transparent")
        top_row.pack(fill="x", padx=12, pady=(12, 4))

        self.compress_select_btn = ctk.CTkButton(
            top_row,
            text="PDF Dosyası Seç",
            command=self.select_compress_file,
            width=160,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        )
        self.compress_select_btn.pack(side="left")

        self.compress_file_label = ctk.CTkLabel(
            top_row,
            text="Henüz bir PDF seçilmedi.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=COLORS["text_muted"],
        )
        self.compress_file_label.pack(side="left", padx=10)

        self.compress_analysis_label = ctk.CTkLabel(
            file_box,
            text="Bir PDF seçtiğinizde içerik dağılımı (metin/görsel oranı) ve küçültme tahmini burada görünür.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
            justify="left",
            wraplength=730,
        )
        self.compress_analysis_label.pack(anchor="w", padx=14, pady=(2, 10))

        options_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        options_box.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            options_box,
            text="Sıkıştırma Seviyesini Seçin",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=14, pady=(12, 6))

        self.compress_level_var = ctk.StringVar(value="medium")
        levels = [
            ("lossless", "Kayıpsız (Sadece Temizlik)", "Görsellere dokunmaz, kalite %100 aynı kalır. Gereksiz verileri temizler."),
            ("low", "Düşük Sıkıştırma (Yüksek Kalite)", "150 DPI / %80 JPEG kalitesi — Baskı ve net okuma için ideal."),
            ("medium", "Orta Sıkıştırma (Dengeli — Önerilen)", "100 DPI / %60 JPEG kalitesi — E-posta ve WhatsApp için büyük tasarruf."),
            ("high", "Maksimum Sıkıştırma (En Küçük Boyut)", "75 DPI / %35 JPEG kalitesi — Yüksek çözünürlüklü görselleri en dibe indirir."),
        ]

        for val, title, desc in levels:
            row = ctk.CTkFrame(options_box, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=2)
            ctk.CTkRadioButton(
                row,
                text=title,
                variable=self.compress_level_var,
                value=val,
                command=self._on_compress_level_change,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
                text_color=COLORS["text_main"],
                fg_color=COLORS["peach_accent"],
                hover_color=COLORS["peach_hover"],
                border_color=COLORS["text_muted"],
            ).pack(anchor="w")
            ctk.CTkLabel(
                row,
                text=f"      {desc}",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_muted"],
            ).pack(anchor="w", pady=(0, 2))

        self.grayscale_var = ctk.BooleanVar(value=False)
        self.grayscale_checkbox = ctk.CTkCheckBox(
            options_box,
            text="Görselleri Siyah-Beyaz (Gri Tonlama) yap — Taranmış belgelerde ekstra yer kazandırır",
            variable=self.grayscale_var,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            border_color=COLORS["text_muted"],
            corner_radius=6,
        )
        self.grayscale_checkbox.pack(anchor="w", padx=16, pady=(8, 12))

        run_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        run_box.pack(fill="x", pady=(0, 4))

        self.compress_btn = ctk.CTkButton(
            run_box,
            text="PDF'i Küçült ve Kaydet",
            command=self.compress_pdf,
            height=44,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.compress_btn.pack(fill="x", padx=14, pady=(12, 10))

        self.compress_progress = ctk.CTkProgressBar(
            run_box,
            height=10,
            corner_radius=5,
            fg_color=COLORS["tab_bg"],
            progress_color=COLORS["sage_border"],
        )
        self.compress_progress.pack(fill="x", padx=14, pady=(0, 8))
        self.compress_progress.set(0)

        self.compress_result_label = ctk.CTkLabel(
            run_box,
            text="Sıkıştırma sonucu burada görünecek.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=COLORS["text_muted"],
        )
        self.compress_result_label.pack(anchor="w", padx=14, pady=(0, 12))

    def _on_compress_level_change(self):
        if self.compress_level_var.get() == "lossless":
            self.grayscale_var.set(False)
            self.grayscale_checkbox.configure(state="disabled")
        else:
            self.grayscale_checkbox.configure(state="normal")

    def select_compress_file(self):
        if self.is_analyzing or self.is_compressing:
            return
        path = filedialog.askopenfilename(title="Küçültülecek PDF Dosyasını Seçin", filetypes=[("PDF Dosyaları", "*.pdf")])
        if not path:
            return
        self.is_analyzing = True
        self.compress_select_btn.configure(state="disabled")
        self.compress_btn.configure(state="disabled")
        self.set_status("PDF içeriği analiz ediliyor...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                info = analyze_pdf_content(path)
                self.window.dispatcher.post(self._on_analyze_done, path, info, None)
            except EncryptedPDFError:
                self.window.dispatcher.post(self._on_analyze_done, path, None, "ENCRYPTED")
            except Exception as exc:
                self.window.dispatcher.post(self._on_analyze_done, path, None, str(exc))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_analyze_done(self, path: str, info: dict | None, err: str | None):
        self.is_analyzing = False
        if not self.window.winfo_exists():
            return
        if not self.is_compressing:
            self.compress_select_btn.configure(state="normal")
            self.compress_btn.configure(state="normal")
        if err == "ENCRYPTED":
            messagebox.showwarning("Şifreli Dosya", "Bu PDF şifre korumalı olduğu için açılamadı.")
            self.set_status("Hazır")
            return
        if err or info is None:
            self.set_status("Dosya analiz edilemedi.")
            messagebox.showerror("Hata", f"Dosya açılamadı:\n{err}")
            return

        self.compress_file_path = path
        self.compress_file_size = info["file_size"]
        pages = info["pages"]
        size_str = format_file_size(info["file_size"])
        kb_per_page = (info["file_size"] / 1024) / max(1, pages)
        img_count = info["img_count"]
        img_bytes = min(info["img_bytes"], info["file_size"])
        img_pct = (img_bytes / info["file_size"] * 100) if info["file_size"] > 0 else 0
        filename = os.path.basename(path)

        self.compress_file_label.configure(
            text=f"{filename}  —  {pages} sayfa  |  Boyut: {size_str}",
            text_color=COLORS["text_main"],
        )

        if img_pct >= 50 and kb_per_page >= 150:
            prediction = "Yüksek sıkıştırma potansiyeli! Görseller küçülünce dosya ciddi oranda hafifleyecektir."
            pred_color = COLORS["sage_text"]
        elif img_pct >= 40:
            prediction = "Görsel içerikli PDF, ancak sayfa başı boyut zaten makul; orta düzeyde küçülebilir."
            pred_color = COLORS["text_main"]
        elif kb_per_page < 100:
            prediction = "Dosya ağırlıklı olarak metin/vektör içeriyor veya zaten sıkıştırılmış; çok fazla küçülmesi beklenmez."
            pred_color = COLORS["peach_text"]
        else:
            prediction = "Görsel oranı düşük ama sayfa başı boyut yüksek — kayıpsız temizlik faydalı olabilir."
            pred_color = COLORS["text_main"]

        analysis_text = (
            f"Analiz: Sayfa başı {kb_per_page:.1f} KB  •  {img_count} görsel "
            f"({format_file_size(img_bytes)}, dosyanın %{img_pct:.0f}'i)\nTahmin: {prediction}"
        )
        self.compress_analysis_label.configure(text=analysis_text, text_color=pred_color)
        self.compress_progress.set(0)
        self.compress_result_label.configure(
            text="Seviye seçip 'PDF'i Küçült ve Kaydet' butonuna basın.",
            text_color=COLORS["text_muted"],
        )
        self.set_status(f"Analiz tamamlandı: {filename} ({size_str})")

    def compress_pdf(self):
        if self.is_analyzing or self.is_compressing:
            return
        if not self.compress_file_path:
            messagebox.showwarning("Uyarı", "Lütfen önce küçültülecek bir PDF dosyası seçin.")
            return
        base_name = os.path.splitext(os.path.basename(self.compress_file_path))[0]
        out_path = filedialog.asksaveasfilename(
            title="Küçültülmüş PDF'i Kaydet",
            defaultextension=".pdf",
            initialfile=f"{base_name}_kucultulmus.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
        )
        if not out_path:
            return
        if is_same_path(out_path, self.compress_file_path):
            messagebox.showerror("Hata", "Kaynak dosyanın üzerine doğrudan kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.")
            return

        src_path = self.compress_file_path
        old_size = self.compress_file_size
        level = self.compress_level_var.get()
        to_gray = self.grayscale_var.get()

        self.is_compressing = True
        self.compress_btn.configure(state="disabled")
        self.compress_select_btn.configure(state="disabled")
        self.compress_progress.configure(mode="indeterminate")
        self.compress_progress.start()
        self.compress_result_label.configure(
            text="PDF sıkıştırılıyor, dosya boyutuna göre birkaç saniye sürebilir...",
            text_color=COLORS["text_main"],
        )
        self.set_status("PDF sıkıştırılıyor, lütfen bekleyin...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                new_size = compress_pdf(src_path, out_path, level, to_gray)
                self.window.dispatcher.post(self._on_compress_success, out_path, old_size, new_size)
            except Exception as e:
                self.window.dispatcher.post(self._on_compress_error, str(e))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_compress_success(self, out_path: str, old_size: int, new_size: int):
        self.is_compressing = False
        if not self.window.winfo_exists():
            return
        self.compress_progress.stop()
        self.compress_progress.configure(mode="determinate")
        self.compress_progress.set(1)
        self.compress_btn.configure(state="normal")
        self.compress_select_btn.configure(state="normal")

        old_str = format_file_size(old_size)
        new_str = format_file_size(new_size)
        diff = old_size - new_size
        pct = (diff / old_size * 100) if old_size > 0 else 0

        if diff > 0:
            summary = f"Önce: {old_str}  →  Sonra: {new_str}   (%{pct:.1f} küçüldü!)"
            self.compress_result_label.configure(text=f"✓ {summary}", text_color=COLORS["sage_text"])
            self.set_status(f"✓ {summary}")
        else:
            summary = f"Önce: {old_str}  →  Sonra: {new_str}   (Bu PDF zaten maksimum düzeyde sıkıştırılmış.)"
            self.compress_result_label.configure(text=summary, text_color=COLORS["text_main"])
            self.set_status("Sıkıştırma tamamlandı (dosya zaten optimize durumda).")
        messagebox.showinfo("Sıkıştırma Tamamlandı", f"{summary}\n\nKaydedilen dosya:\n{out_path}")

    def _on_compress_error(self, err_msg: str):
        self.is_compressing = False
        if not self.window.winfo_exists():
            return
        self.compress_progress.stop()
        self.compress_progress.configure(mode="determinate")
        self.compress_progress.set(0)
        self.compress_btn.configure(state="normal")
        self.compress_select_btn.configure(state="normal")
        self.compress_result_label.configure(text="Sıkıştırma sırasında bir hata oluştu.", text_color=COLORS["rose_text"])
        self.set_status("Sıkıştırma başarısız oldu.")
        messagebox.showerror("Hata", f"PDF sıkıştırılırken bir hata oluştu:\n{err_msg}")
