"""Sekme 4: Format Dönüştürücü (Görsel ↔ PDF, Word ↔ PDF, PowerPoint ↔ PDF)."""

import os
import threading
from tkinter import filedialog, messagebox
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.core.converter import (
    convert_docx_to_pdf,
    convert_image_formats,
    convert_images_to_pdf,
    convert_pdf_to_docx,
    convert_pdf_to_images,
    convert_pdf_to_pptx,
    convert_pptx_to_pdf,
)
from pdf_editor.core.ocr_engine import (
    format_ocr_lang_label,
    get_available_ocr_languages,
    get_cached_ocr_languages_fast,
    parse_ocr_lang_tag,
    run_ocr_file_conversion,
)
from pdf_editor.core.pdf_helpers import (
    EncryptedPDFError,
    format_file_size,
    get_pdf_page_count,
    is_same_path,
)


class ConvertTab:
    """PDF ve diğer belge/görsel formatları arasında dönüşüm sekmesi."""

    def __init__(self, parent, window: ctk.CTkToplevel, set_status):
        self.parent = parent
        self.window = window
        self.set_status = set_status

        self.conv_mode: str = "img_to_pdf"
        self.conv_input_paths: list[str] = []
        self.is_converting: bool = False
        self.conv_mode_buttons: dict[str, ctk.CTkButton] = {}

        self._build_ui()

    def _build_ui(self):
        container = ctk.CTkFrame(self.parent, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=14, pady=10)

        mode_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        mode_box.pack(fill="x", pady=(2, 12))

        ctk.CTkLabel(
            mode_box,
            text="Dönüştürmek İstediğiniz Formatı Seçin",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=14, pady=(12, 8))

        grid_frame = ctk.CTkFrame(mode_box, fg_color="transparent")
        grid_frame.pack(fill="x", padx=12, pady=(0, 12))
        grid_frame.grid_columnconfigure(0, weight=1)
        grid_frame.grid_columnconfigure(1, weight=1)

        modes = [
            ("img_to_pdf", "Görsel (JPG / PNG)  →  PDF", 0, 0, 1),
            ("pdf_to_img", "PDF  →  Görsel (JPG / PNG)", 0, 1, 1),
            ("docx_to_pdf", "Word (DOCX)  →  PDF", 1, 0, 1),
            ("pdf_to_docx", "PDF  →  Word (DOCX)", 1, 1, 1),
            ("pptx_to_pdf", "PowerPoint (PPTX)  →  PDF", 2, 0, 1),
            ("pdf_to_pptx", "PDF  →  PowerPoint (PPTX)", 2, 1, 1),
            ("img_to_img", "Görsel  ↔  Görsel (PNG / JPG / JPEG)", 3, 0, 1),
            ("ocr_extract", "Taranmış PDF / Görsel  →  Metin / PDF (OCR)", 3, 1, 1),
        ]

        for key, label, r, c, cspan in modes:
            btn = ctk.CTkButton(
                grid_frame,
                text=label,
                height=36,
                corner_radius=10,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
                command=lambda k=key: self.select_convert_mode(k),
            )
            btn.grid(row=r, column=c, columnspan=cspan, sticky="ew", padx=5, pady=3)
            self.conv_mode_buttons[key] = btn

        file_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        file_box.pack(fill="x", pady=(0, 12))

        top_row = ctk.CTkFrame(file_box, fg_color="transparent")
        top_row.pack(fill="x", padx=12, pady=(12, 6))

        self.conv_select_btn = ctk.CTkButton(
            top_row,
            text="Dosya Seç",
            command=self.select_convert_input,
            width=185,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        )
        self.conv_select_btn.pack(side="left")

        self.conv_file_label = ctk.CTkLabel(
            top_row,
            text="Henüz dosya seçilmedi.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=COLORS["text_muted"],
        )
        self.conv_file_label.pack(side="left", padx=10)

        self.conv_info_label = ctk.CTkLabel(
            file_box,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
            wraplength=730,
            justify="left",
        )
        self.conv_info_label.pack(anchor="w", padx=14, pady=(2, 8))

        self.conv_options_frame = ctk.CTkFrame(file_box, fg_color="transparent")

        self.conv_fmt_label = ctk.CTkLabel(
            self.conv_options_frame,
            text="Çıktı Formatı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.conv_img_fmt_var = ctk.StringVar(value="PNG")
        self.conv_fmt_seg = ctk.CTkSegmentedButton(
            self.conv_options_frame,
            values=["PNG", "JPG"],
            variable=self.conv_img_fmt_var,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            selected_hover_color=COLORS["honey_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )

        self.conv_dpi_label = ctk.CTkLabel(
            self.conv_options_frame,
            text="Çözünürlük:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.conv_dpi_var = ctk.StringVar(value="150 DPI")
        self.conv_dpi_seg = ctk.CTkSegmentedButton(
            self.conv_options_frame,
            values=["150 DPI", "200 DPI", "300 DPI"],
            variable=self.conv_dpi_var,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            selected_hover_color=COLORS["honey_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )

        self.conv_fix_tr_var = ctk.BooleanVar(value=True)
        self.conv_fix_tr_chk = ctk.CTkCheckBox(
            self.conv_options_frame,
            text="Bozuk Türkçe karakterleri otomatik onar (LaTeX / eski PDF: ¸s → ş, ˘g → ğ, ¸c → ç)",
            variable=self.conv_fix_tr_var,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            border_color=COLORS["text_muted"],
            corner_radius=6,
        )

        self.conv_img2img_fmt_label = ctk.CTkLabel(
            self.conv_options_frame,
            text="Hedef Format:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.conv_img2img_fmt_var = ctk.StringVar(value="PNG")
        self.conv_img2img_fmt_seg = ctk.CTkSegmentedButton(
            self.conv_options_frame,
            values=["PNG", "JPG", "JPEG"],
            variable=self.conv_img2img_fmt_var,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            selected_hover_color=COLORS["honey_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )

        self.conv_qual_label = ctk.CTkLabel(
            self.conv_options_frame,
            text="JPG Kalitesi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.conv_qual_var = ctk.StringVar(value="%90")
        self.conv_qual_seg = ctk.CTkSegmentedButton(
            self.conv_options_frame,
            values=["%95", "%90", "%75"],
            variable=self.conv_qual_var,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            selected_hover_color=COLORS["honey_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )

        # Windows OCR seçenekleri
        self.conv_ocr_out_label = ctk.CTkLabel(
            self.conv_options_frame,
            text="OCR Çıktısı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.conv_ocr_out_var = ctk.StringVar(value="Aranabilir PDF (.pdf)")
        self.conv_ocr_out_seg = ctk.CTkSegmentedButton(
            self.conv_options_frame,
            values=["Aranabilir PDF (.pdf)", "Düz Metin (.txt)"],
            variable=self.conv_ocr_out_var,
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["honey_bg"],
            selected_hover_color=COLORS["honey_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )

        self.conv_ocr_lang_label = ctk.CTkLabel(
            self.conv_options_frame,
            text="Dil:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        fast_langs = get_cached_ocr_languages_fast()
        avail_langs = fast_langs if fast_langs else ["tr"]
        lang_labels = [format_ocr_lang_label(t) for t in avail_langs]
        self.conv_ocr_lang_var = ctk.StringVar(value=lang_labels[0])
        self.conv_ocr_lang_menu = ctk.CTkOptionMenu(
            self.conv_options_frame,
            values=lang_labels,
            variable=self.conv_ocr_lang_var,
            width=168,
            height=28,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        if fast_langs is None:
            self.window.dispatcher.begin_work()
            threading.Thread(target=self._populate_ocr_langs_async, daemon=True).start()

        run_box = ctk.CTkFrame(
            container,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        run_box.pack(fill="x", pady=(0, 4))

        self.conv_run_btn = ctk.CTkButton(
            run_box,
            text="Dönüştür ve Kaydet",
            command=self.run_conversion,
            height=44,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.conv_run_btn.pack(fill="x", padx=14, pady=(12, 10))

        self.conv_progress = ctk.CTkProgressBar(
            run_box,
            height=10,
            corner_radius=5,
            fg_color=COLORS["tab_bg"],
            progress_color=COLORS["sage_border"],
        )
        self.conv_progress.pack(fill="x", padx=14, pady=(0, 8))
        self.conv_progress.set(0)

        self.conv_result_label = ctk.CTkLabel(
            run_box,
            text="Dönüşüm sonucu burada görünecek.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=COLORS["text_muted"],
        )
        self.conv_result_label.pack(anchor="w", padx=14, pady=(0, 12))

        self.select_convert_mode("img_to_pdf")

    def _populate_ocr_langs_async(self):
        try:
            langs = get_available_ocr_languages() or ["tr"]
            self.window.dispatcher.post(self._apply_async_ocr_langs, langs)
        finally:
            self.window.dispatcher.post(self.window.dispatcher.end_work)

    def _apply_async_ocr_langs(self, langs: list[str]):
        if not self.window.winfo_exists():
            return
        labels = [format_ocr_lang_label(t) for t in langs]
        if labels:
            self.conv_ocr_lang_menu.configure(values=labels)
            if self.conv_ocr_lang_var.get() not in labels:
                self.conv_ocr_lang_var.set(labels[0])

    def select_convert_mode(self, mode_key: str):
        if self.is_converting:
            return
        self.conv_mode = mode_key
        self.conv_input_paths = []
        self.conv_progress.set(0)
        self.conv_file_label.configure(text="Henüz dosya seçilmedi.", text_color=COLORS["text_muted"])
        self.conv_result_label.configure(text="Dönüşüm sonucu burada görünecek.", text_color=COLORS["text_muted"])

        for k, btn in self.conv_mode_buttons.items():
            if k == mode_key:
                btn.configure(
                    fg_color=COLORS["peach_bg"],
                    hover_color=COLORS["peach_hover"],
                    border_width=1,
                    border_color=COLORS["peach_border"],
                    text_color=COLORS["peach_text"],
                )
            else:
                btn.configure(
                    fg_color=COLORS["sand_bg"],
                    hover_color=COLORS["sand_hover"],
                    border_width=1,
                    border_color=COLORS["sand_border"],
                    text_color=COLORS["sand_text"],
                )

        for w in self.conv_options_frame.winfo_children():
            w.pack_forget()
        self.conv_options_frame.pack_forget()

        mode_meta = {
            "img_to_pdf": ("Görselleri Seç (Çoklu)", "Seçtiğiniz JPG, JPEG veya PNG görsellerini sırayla tek bir PDF dosyasında birleştirir.", "Görselleri PDF'e Dönüştür ve Kaydet"),
            "pdf_to_img": ("PDF Dosyası Seç", "Seçili PDF'in tüm sayfalarını yüksek kaliteli PNG veya JPG görselleri olarak bir klasöre kaydeder.", "Sayfaları Görsel Olarak Kaydet (Klasör Seç)"),
            "docx_to_pdf": ("Word (.docx) Seç", "Microsoft Word kurulu olmasa bile bağımsız motor (dxpdf) ile .docx belgesini hızlıca PDF'e çevirir.", "Word'ü PDF'e Dönüştür ve Kaydet"),
            "pdf_to_docx": ("PDF Dosyası Seç", "PDF içindeki metin, tablo ve görselleri düzenlenebilir Word (.docx) belgesine dönüştürür.", "PDF'i Word'e (.docx) Dönüştür ve Kaydet"),
            "pptx_to_pdf": ("PowerPoint (.pptx) Seç", "Bilgisayarda kurulu Microsoft PowerPoint (veya LibreOffice) üzerinden sunumu birebir PDF'e çevirir.", "Sunumu PDF'e Dönüştür ve Kaydet"),
            "pdf_to_pptx": ("PDF Dosyası Seç", "Her PDF sayfasını net birer PowerPoint (.pptx) slaytına dönüştürür.", "PDF'i PowerPoint'e (.pptx) Dönüştür ve Kaydet"),
            "img_to_img": ("Görselleri Seç (Tek / Çoklu)", "Seçtiğiniz PNG, JPG, JPEG (veya BMP/WEBP) görselleri kayıpsız/yüksek kaliteli biçimde birbirine dönüştürür.", "Görselleri Dönüştür ve Kaydet"),
            "ocr_extract": (
                "PDF veya Görsel Seç",
                "Windows yerleşik OCR motoruyla taranmış PDF veya görselleri (PNG/JPG) aranabilir PDF veya düz metne (.txt) dönüştürür.",
                "OCR ile Metne / PDF'e Dönüştür",
            ),
        }

        sel_text, info_text, run_text = mode_meta[mode_key]
        self.conv_select_btn.configure(text=sel_text)
        self.conv_info_label.configure(text=info_text)
        self.conv_run_btn.configure(text=run_text)

        if mode_key == "pdf_to_img":
            self.conv_options_frame.pack(fill="x", padx=14, pady=(0, 12))
            self.conv_fmt_label.pack(side="left", padx=(0, 6))
            self.conv_fmt_seg.pack(side="left", padx=(0, 18))
            self.conv_dpi_label.pack(side="left", padx=(0, 6))
            self.conv_dpi_seg.pack(side="left")
        elif mode_key == "pdf_to_pptx":
            self.conv_options_frame.pack(fill="x", padx=14, pady=(0, 12))
            self.conv_dpi_label.pack(side="left", padx=(0, 6))
            self.conv_dpi_seg.pack(side="left")
        elif mode_key == "pdf_to_docx":
            self.conv_options_frame.pack(fill="x", padx=14, pady=(0, 12))
            self.conv_fix_tr_chk.pack(anchor="w")
        elif mode_key == "img_to_img":
            self.conv_options_frame.pack(fill="x", padx=14, pady=(0, 12))
            self.conv_img2img_fmt_label.pack(side="left", padx=(0, 6))
            self.conv_img2img_fmt_seg.pack(side="left", padx=(0, 18))
            self.conv_qual_label.pack(side="left", padx=(0, 6))
            self.conv_qual_seg.pack(side="left")
        elif mode_key == "ocr_extract":
            self.conv_options_frame.pack(fill="x", padx=14, pady=(0, 12))
            self.conv_ocr_out_label.pack(side="left", padx=(0, 6))
            self.conv_ocr_out_seg.pack(side="left", padx=(0, 16))
            self.conv_ocr_lang_label.pack(side="left", padx=(0, 6))
            self.conv_ocr_lang_menu.pack(side="left")

    def select_convert_input(self):
        if self.is_converting:
            return
        mode = self.conv_mode
        if mode == "ocr_extract":
            paths = filedialog.askopenfilenames(
                title="OCR Uygulanacak Taranmış PDF veya Görselleri Seçin",
                filetypes=[
                    ("PDF veya Görseller", "*.pdf *.png *.jpg *.jpeg *.bmp *.tif *.tiff"),
                    ("PDF Dosyaları", "*.pdf"),
                    ("Görseller", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff"),
                ],
            )
            if not paths:
                return
            path_list = list(paths)
            pdfs = [p for p in path_list if p.lower().endswith(".pdf")]
            if pdfs and len(path_list) > 1:
                messagebox.showwarning("Uyarı", "PDF dosyası için lütfen tek PDF seçin (veya yalnızca görselleri çoklu seçin).")
                return
            if pdfs:
                try:
                    pages = get_pdf_page_count(pdfs[0])
                except EncryptedPDFError:
                    messagebox.showwarning("Şifreli Dosya", "Bu PDF şifre korumalı olduğu için açılamadı.")
                    return
                except Exception as e:
                    messagebox.showerror("Hata", f"PDF okunamadı:\n{e}")
                    return
                self.conv_input_paths = [pdfs[0]]
                fname = os.path.basename(pdfs[0])
                self.conv_file_label.configure(text=f"{fname}  —  ({pages} sayfa, Windows OCR)", text_color=COLORS["text_main"])
                self.set_status(f"OCR için seçildi: {fname} ({pages} sayfa)")
            else:
                self.conv_input_paths = path_list
                names = ", ".join(os.path.basename(p) for p in path_list[:3])
                extra = f" (+{len(path_list) - 3} tane daha)" if len(path_list) > 3 else ""
                self.conv_file_label.configure(text=f"{len(path_list)} görsel seçildi: {names}{extra}", text_color=COLORS["text_main"])
                self.set_status(f"OCR için {len(path_list)} görsel hazır.")
            return

        if mode in ("img_to_pdf", "img_to_img"):
            title = "PDF'e Dönüştürülecek Görselleri Seçin" if mode == "img_to_pdf" else "Formatı Dönüştürülecek Görselleri Seçin"
            paths = filedialog.askopenfilenames(
                title=title,
                filetypes=[("Görseller", "*.jpg *.jpeg *.png *.bmp *.webp"), ("Tüm Dosyalar", "*.*")],
            )
            if not paths:
                return
            self.conv_input_paths = list(paths)
            names = ", ".join(os.path.basename(p) for p in paths[:3])
            extra = f" (+{len(paths) - 3} tane daha)" if len(paths) > 3 else ""
            self.conv_file_label.configure(text=f"{len(paths)} görsel seçildi: {names}{extra}", text_color=COLORS["text_main"])
            if mode == "img_to_img" and len(paths) == 1:
                src_ext = os.path.splitext(paths[0])[1].lower()
                if src_ext == ".png":
                    self.conv_img2img_fmt_var.set("JPG")
                elif src_ext in (".jpg", ".jpeg"):
                    self.conv_img2img_fmt_var.set("PNG")
            self.set_status(f"{len(paths)} görsel dönüşüme hazır.")
            return

        if mode in ("pdf_to_img", "pdf_to_docx", "pdf_to_pptx"):
            path = filedialog.askopenfilename(title="PDF Dosyasını Seçin", filetypes=[("PDF Dosyaları", "*.pdf")])
            if not path:
                return
            try:
                pages = get_pdf_page_count(path)
            except EncryptedPDFError:
                messagebox.showwarning("Şifreli Dosya", "Bu PDF şifre korumalı olduğu için açılamadı.")
                return
            except Exception as e:
                messagebox.showerror("Hata", f"PDF okunamadı:\n{e}")
                return
            self.conv_input_paths = [path]
            filename = os.path.basename(path)
            self.conv_file_label.configure(text=f"{filename}  —  ({pages} sayfa)", text_color=COLORS["text_main"])
            self.set_status(f"Seçildi: {filename} ({pages} sayfa)")
            return

        if mode == "docx_to_pdf":
            path = filedialog.askopenfilename(title="Word (.docx) Dosyasını Seçin", filetypes=[("Word Belgesi", "*.docx")])
        elif mode == "pptx_to_pdf":
            path = filedialog.askopenfilename(title="PowerPoint (.pptx / .ppt) Dosyasını Seçin", filetypes=[("PowerPoint Sunumu", "*.pptx *.ppt")])
        else:
            return

        if not path:
            return
        self.conv_input_paths = [path]
        filename = os.path.basename(path)
        self.conv_file_label.configure(text=f"{filename}  ({format_file_size(os.path.getsize(path))})", text_color=COLORS["text_main"])
        self.set_status(f"Seçildi: {filename}")

    def run_conversion(self):
        if self.is_converting:
            return
        if not self.conv_input_paths:
            messagebox.showwarning("Uyarı", "Lütfen önce dönüştürülecek dosya(ları) seçin.")
            return

        mode = self.conv_mode
        first_src = self.conv_input_paths[0]
        base_name = os.path.splitext(os.path.basename(first_src))[0]

        img2img_fmt = self.conv_img2img_fmt_var.get()
        img2img_qual = int(self.conv_qual_var.get().lstrip("%"))
        ocr_is_txt = "txt" in self.conv_ocr_out_var.get().lower()
        ocr_lang = parse_ocr_lang_tag(self.conv_ocr_lang_var.get())

        if mode == "ocr_extract":
            if ocr_is_txt:
                target = filedialog.asksaveasfilename(
                    title="OCR Metin Dosyasını (.txt) Kaydet",
                    defaultextension=".txt",
                    initialdir=os.path.dirname(first_src),
                    initialfile=f"{base_name}_ocr.txt",
                    filetypes=[("Metin Dosyası", "*.txt")],
                )
            else:
                target = filedialog.asksaveasfilename(
                    title="Aranabilir PDF Dosyasını Kaydet",
                    defaultextension=".pdf",
                    initialdir=os.path.dirname(first_src),
                    initialfile=f"{base_name}_aranabilir.pdf",
                    filetypes=[("PDF Dosyaları", "*.pdf")],
                )
        elif mode == "pdf_to_img":
            target = filedialog.askdirectory(title="Görsellerin Kaydedileceği Klasörü Seçin")
        elif mode == "img_to_img":
            if len(self.conv_input_paths) > 1:
                target = filedialog.askdirectory(title="Dönüştürülen Görsellerin Kaydedileceği Klasörü Seçin")
            else:
                out_ext = f".{img2img_fmt.lower()}"
                target = filedialog.asksaveasfilename(
                    title=f"{img2img_fmt} Dosyası Olarak Kaydet",
                    defaultextension=out_ext,
                    initialdir=os.path.dirname(first_src),
                    initialfile=f"{base_name}{out_ext}",
                    filetypes=[(f"{img2img_fmt} Görseli", f"*{out_ext}")],
                )
        elif mode == "img_to_pdf":
            target = filedialog.asksaveasfilename(title="PDF Dosyasını Kaydet", defaultextension=".pdf", initialfile="gorseller.pdf", filetypes=[("PDF Dosyaları", "*.pdf")])
        elif mode in ("docx_to_pdf", "pptx_to_pdf"):
            target = filedialog.asksaveasfilename(title="PDF Dosyasını Kaydet", defaultextension=".pdf", initialfile=f"{base_name}.pdf", filetypes=[("PDF Dosyaları", "*.pdf")])
        elif mode == "pdf_to_docx":
            target = filedialog.asksaveasfilename(title="Word (.docx) Dosyasını Kaydet", defaultextension=".docx", initialfile=f"{base_name}.docx", filetypes=[("Word Belgesi", "*.docx")])
        elif mode == "pdf_to_pptx":
            target = filedialog.asksaveasfilename(title="PowerPoint (.pptx) Dosyasını Kaydet", defaultextension=".pptx", initialfile=f"{base_name}.pptx", filetypes=[("PowerPoint Sunumu", "*.pptx")])
        else:
            return

        if not target:
            return
        if not os.path.isdir(target) and any(is_same_path(p, target) for p in self.conv_input_paths):
            messagebox.showerror(
                "Hata",
                "Hedef dosya kaynak dosyalardan biriyle aynı olamaz.\nLütfen farklı bir çıktı dosya adı seçin.",
                parent=self.window,
            )
            return

        src_list = list(self.conv_input_paths)
        img_fmt = self.conv_img_fmt_var.get()
        dpi = int(self.conv_dpi_var.get().split()[0])
        fix_tr = self.conv_fix_tr_var.get()

        self._set_convert_busy(True, "Dönüştürme başlatılıyor...")
        self.window.dispatcher.begin_work()

        def worker():
            try:
                if mode == "img_to_pdf":
                    msg = convert_images_to_pdf(src_list, target, progress_cb=self._post_conv_progress)
                elif mode == "img_to_img":
                    msg = convert_image_formats(
                        src_list, target, target_fmt=img2img_fmt, quality=img2img_qual, progress_cb=self._post_conv_progress
                    )
                elif mode == "ocr_extract":
                    msg = run_ocr_file_conversion(
                        src_list,
                        target,
                        output_kind="txt" if ocr_is_txt else "searchable_pdf",
                        lang_tag=ocr_lang,
                        progress_cb=self._post_conv_progress,
                    )
                elif mode == "pdf_to_img":
                    msg = convert_pdf_to_images(src_list[0], target, img_fmt, dpi, progress_cb=self._post_conv_progress)
                elif mode == "docx_to_pdf":
                    msg = convert_docx_to_pdf(src_list[0], target, status_cb=self._post_conv_indeterminate)
                elif mode == "pdf_to_docx":
                    msg = convert_pdf_to_docx(src_list[0], target, fix_tr=fix_tr, status_cb=self._post_conv_indeterminate)
                elif mode == "pdf_to_pptx":
                    msg = convert_pdf_to_pptx(src_list[0], target, dpi=dpi, progress_cb=self._post_conv_progress)
                elif mode == "pptx_to_pdf":
                    msg = convert_pptx_to_pdf(src_list[0], target, status_cb=self._post_conv_indeterminate)
                else:
                    return

                self.window.dispatcher.post(self._on_convert_success, mode, target, msg)
            except Exception as e:
                self.window.dispatcher.post(self._on_convert_error, str(e))
            finally:
                self.window.dispatcher.post(self.window.dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _set_convert_busy(self, busy: bool, text: str = ""):
        self.is_converting = busy
        state = "disabled" if busy else "normal"
        self.conv_run_btn.configure(state=state)
        self.conv_select_btn.configure(state=state)
        for btn in self.conv_mode_buttons.values():
            btn.configure(state=state)
        if busy:
            self.conv_progress.configure(mode="determinate")
            self.conv_progress.set(0)
            self.conv_result_label.configure(text=text, text_color=COLORS["text_main"])
            self.set_status(text)

    def _post_conv_progress(self, value: float, text: str):
        def _upd():
            if not self.window.winfo_exists():
                return
            self.conv_progress.stop()
            self.conv_progress.configure(mode="determinate")
            self.conv_progress.set(value)
            self.conv_result_label.configure(text=text, text_color=COLORS["text_main"])
            self.set_status(text)

        self.window.dispatcher.post(_upd)

    def _post_conv_indeterminate(self, text: str):
        def _upd():
            if not self.window.winfo_exists():
                return
            self.conv_progress.configure(mode="indeterminate")
            self.conv_progress.start()
            self.conv_result_label.configure(text=text, text_color=COLORS["text_main"])
            self.set_status(text)

        self.window.dispatcher.post(_upd)

    def _on_convert_success(self, mode: str, target: str, msg: str):
        if not self.window.winfo_exists():
            return
        self.conv_progress.stop()
        self.conv_progress.configure(mode="determinate")
        self.conv_progress.set(1)
        self._set_convert_busy(False)
        self.conv_result_label.configure(text=f"✓ {msg}", text_color=COLORS["sage_text"])
        self.set_status(f"✓ {msg}")

        if mode == "pdf_to_img" or (mode == "img_to_img" and os.path.isdir(target)):
            if messagebox.askyesno("Dönüştürme Tamamlandı", f"{msg}\n\nKlasörü şimdi açmak ister misiniz?"):
                os.startfile(target)
        else:
            messagebox.showinfo("Dönüştürme Tamamlandı", f"{msg}\n\nKaydedilen dosya:\n{target}")

    def _on_convert_error(self, err_msg: str):
        if not self.window.winfo_exists():
            return
        self.conv_progress.stop()
        self.conv_progress.configure(mode="determinate")
        self.conv_progress.set(0)
        self._set_convert_busy(False)
        self.conv_result_label.configure(text="Dönüştürme sırasında hata oluştu.", text_color=COLORS["rose_text"])
        self.set_status("Dönüştürme başarısız oldu.")
        messagebox.showerror("Hata", f"Dönüştürme sırasında bir hata oluştu:\n{err_msg}")
