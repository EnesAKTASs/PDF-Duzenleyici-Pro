"""Sekme 2: PDF Birleştirme arayüzü."""

import os
import threading
from tkinter import filedialog, messagebox
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.core.pdf_helpers import EncryptedPDFError, get_pdf_page_count, is_same_path
from pdf_editor.services.pdf_operations import merge_pdfs
from pdf_editor.ui.widgets import ModernTooltip


class MergeTab:
    """Birden fazla PDF dosyasını sıralayıp birleştirme sekmesi."""

    def __init__(self, parent, set_status, window: ctk.CTkToplevel | None = None):
        self.parent = parent
        self.window = window
        self.set_status = set_status

        self.merge_files: list[dict] = []
        self.selected_merge_index: int | None = None
        self.is_merging: bool = False
        self._item_buttons: list[ctk.CTkButton] = []

        self._build_ui()

    def _build_ui(self):
        self.parent.grid_columnconfigure(0, weight=1)
        self.parent.grid_columnconfigure(1, weight=0)
        self.parent.grid_rowconfigure(1, weight=1)

        header = ctk.CTkLabel(
            self.parent,
            text="Birleştirilecek PDF Dosyaları (Yukarıdan aşağıya sırayla birleştirilir)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
        )
        header.grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(8, 10))

        self.file_list_frame = ctk.CTkScrollableFrame(
            self.parent,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            scrollbar_button_color=COLORS["sand_border"],
            scrollbar_button_hover_color=COLORS["text_muted"],
        )
        self.file_list_frame.grid(row=1, column=0, sticky="nsew", padx=(12, 10), pady=4)

        btn_frame = ctk.CTkFrame(self.parent, fg_color="transparent")
        btn_frame.grid(row=1, column=1, sticky="ns", padx=(0, 12), pady=4)

        ctk.CTkButton(
            btn_frame,
            text="+ PDF Ekle",
            command=self.add_merge_files,
            width=148,
            height=38,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        ).pack(pady=(0, 14))

        btn_up = ctk.CTkButton(
            btn_frame,
            text="▲  Yukarı Taşı",
            command=self.move_up,
            width=148,
            height=34,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_up.pack(pady=4)
        ModernTooltip(btn_up, "Seçili dosyayı bir basamak yukarı taşır")

        btn_down = ctk.CTkButton(
            btn_frame,
            text="▼  Aşağı Taşı",
            command=self.move_down,
            width=148,
            height=34,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_down.pack(pady=4)
        ModernTooltip(btn_down, "Seçili dosyayı bir basamak aşağı taşır")

        btn_rem = ctk.CTkButton(
            btn_frame,
            text="Seçiliyi Çıkar",
            command=self.remove_selected,
            width=148,
            height=34,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            border_width=1,
            border_color=COLORS["rose_border"],
            text_color=COLORS["rose_text"],
        )
        btn_rem.pack(pady=(18, 4))
        ModernTooltip(btn_rem, "Seçilen PDF'i listeden çıkarır")

        btn_clr = ctk.CTkButton(
            btn_frame,
            text="Listeyi Temizle",
            command=self.clear_merge_list,
            width=148,
            height=34,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_clr.pack(pady=4)
        ModernTooltip(btn_clr, "Listedeki tüm PDF'leri temizler")

        self.merge_btn = ctk.CTkButton(
            self.parent,
            text="PDF'leri Birleştir ve Kaydet",
            command=self.merge_pdfs,
            height=44,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=15, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.merge_btn.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=(12, 10))
        self._refresh_merge_list()

    def _style_item_btn(self, btn: ctk.CTkButton, is_selected: bool):
        btn.configure(
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold" if is_selected else "normal"),
            fg_color=COLORS["list_selected"] if is_selected else COLORS["list_item"],
            hover_color=COLORS["list_selected_hover"] if is_selected else COLORS["list_item_hover"],
            border_color=COLORS["peach_border"] if is_selected else COLORS["border"],
        )

    def _refresh_merge_list(self):
        for widget in self.file_list_frame.winfo_children():
            widget.destroy()
        self._item_buttons.clear()
        if not self.merge_files:
            ctk.CTkLabel(
                self.file_list_frame,
                text="Henüz dosya eklenmedi.\nSağdaki '+ PDF Ekle' butonunu kullanın.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=13),
                text_color=COLORS["text_muted"],
            ).pack(pady=55)
            return

        for idx, item in enumerate(self.merge_files):
            is_selected = idx == self.selected_merge_index
            btn_color = COLORS["list_selected"] if is_selected else COLORS["list_item"]
            hover_color = COLORS["list_selected_hover"] if is_selected else COLORS["list_item_hover"]
            border_color = COLORS["peach_border"] if is_selected else COLORS["border"]
            filename = os.path.basename(item["path"])
            label_text = f"  {idx + 1}.   {filename}   ({item['pages']} sayfa)"

            btn = ctk.CTkButton(
                self.file_list_frame,
                text=label_text,
                anchor="w",
                height=38,
                corner_radius=10,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold" if is_selected else "normal"),
                fg_color=btn_color,
                hover_color=hover_color,
                border_width=1,
                border_color=border_color,
                text_color=COLORS["text_main"],
                command=lambda i=idx: self._select_merge_item(i),
            )
            btn.pack(fill="x", padx=4, pady=3)
            self._item_buttons.append(btn)

    def _select_merge_item(self, index: int):
        old_idx = self.selected_merge_index
        if old_idx == index:
            return
        self.selected_merge_index = index
        if len(self._item_buttons) == len(self.merge_files):
            if old_idx is not None and 0 <= old_idx < len(self._item_buttons):
                self._style_item_btn(self._item_buttons[old_idx], False)
            if 0 <= index < len(self._item_buttons):
                self._style_item_btn(self._item_buttons[index], True)
        else:
            self._refresh_merge_list()

    def add_merge_files(self):
        paths = filedialog.askopenfilenames(title="Birleştirilecek PDF Dosyalarını Seçin", filetypes=[("PDF Dosyaları", "*.pdf")])
        if not paths:
            return
        added = 0
        for path in paths:
            try:
                page_count = get_pdf_page_count(path)
                self.merge_files.append({"path": path, "pages": page_count})
                added += 1
            except EncryptedPDFError:
                messagebox.showwarning("Şifreli Dosya", f"'{os.path.basename(path)}' şifre korumalı olduğu için eklenemedi.")
            except Exception as e:
                messagebox.showerror("Hata", f"'{os.path.basename(path)}' okunamadı:\n{e}")

        if self.merge_files and self.selected_merge_index is None:
            self.selected_merge_index = 0
        self._refresh_merge_list()
        if added:
            self.set_status(f"{added} PDF listeye eklendi (Toplam: {len(self.merge_files)} dosya).")

    def move_up(self):
        idx = self.selected_merge_index
        if idx is None or idx <= 0:
            return
        self.merge_files[idx - 1], self.merge_files[idx] = self.merge_files[idx], self.merge_files[idx - 1]
        self.selected_merge_index = idx - 1
        self._refresh_merge_list()

    def move_down(self):
        idx = self.selected_merge_index
        if idx is None or idx >= len(self.merge_files) - 1:
            return
        self.merge_files[idx + 1], self.merge_files[idx] = self.merge_files[idx], self.merge_files[idx + 1]
        self.selected_merge_index = idx + 1
        self._refresh_merge_list()

    def remove_selected(self):
        idx = self.selected_merge_index
        if idx is None or idx >= len(self.merge_files):
            return
        self.merge_files.pop(idx)
        if not self.merge_files:
            self.selected_merge_index = None
        elif idx >= len(self.merge_files):
            self.selected_merge_index = len(self.merge_files) - 1
        self._refresh_merge_list()
        self.set_status("Seçili dosya listeden çıkarıldı.")

    def clear_merge_list(self):
        self.merge_files.clear()
        self.selected_merge_index = None
        self._refresh_merge_list()
        self.set_status("Liste temizlendi.")

    def merge_pdfs(self):
        if self.is_merging:
            return
        if len(self.merge_files) < 2:
            messagebox.showwarning("Uyarı", "Birleştirmek için en az 2 PDF dosyası eklemelisiniz.")
            return
        out_path = filedialog.asksaveasfilename(
            title="Birleştirilmiş PDF'i Kaydet",
            defaultextension=".pdf",
            initialfile="birlestirilmis.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
        )
        if not out_path:
            return
        for item in self.merge_files:
            if is_same_path(item["path"], out_path):
                messagebox.showerror("Hata", "Kaynak dosyalardan birinin üzerine kaydedemezsiniz.\nLütfen farklı bir dosya adı seçin.")
                return

        src_paths = [item["path"] for item in self.merge_files]
        if self.window is None or not hasattr(self.window, "dispatcher"):
            try:
                self.set_status("PDF dosyaları birleştiriliyor...")
                merge_pdfs(src_paths, out_path)
                self.set_status(f"✓ Birleştirme tamamlandı: {os.path.basename(out_path)}")
                messagebox.showinfo("Başarılı", f"PDF'ler başarıyla birleştirildi!\n\nKaydedilen dosya:\n{out_path}")
            except Exception as e:
                self.set_status("Birleştirme sırasında hata oluştu.")
                messagebox.showerror("Hata", f"Birleştirme sırasında bir hata oluştu:\n{e}")
            return

        self.is_merging = True
        self.merge_btn.configure(state="disabled")
        self.set_status("PDF dosyaları birleştiriliyor, lütfen bekleyin...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                merge_pdfs(src_paths, out_path)
                self.window.dispatcher.post(self._on_merge_done, True, out_path, "")
            except Exception as exc:
                self.window.dispatcher.post(self._on_merge_done, False, out_path, str(exc))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_merge_done(self, ok: bool, out_path: str, err_msg: str):
        self.is_merging = False
        if self.window is not None and not self.window.winfo_exists():
            return
        self.merge_btn.configure(state="normal")
        if ok:
            self.set_status(f"✓ Birleştirme tamamlandı: {os.path.basename(out_path)}")
            messagebox.showinfo("Başarılı", f"PDF'ler başarıyla birleştirildi!\n\nKaydedilen dosya:\n{out_path}")
        else:
            self.set_status("Birleştirme sırasında hata oluştu.")
            messagebox.showerror("Hata", f"Birleştirme sırasında bir hata oluştu:\n{err_msg}")
