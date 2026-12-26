"""AI Belge / Sayfa Aralığı / İçindekiler Bölümü / Seçili Metin Özetleme Penceresi."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY, get_resource_path
from pdf_editor.core.ai_assistant import (
    SUMMARY_STYLES,
    build_map_summary_prompts,
    build_paged_text_for_summary,
    build_reduce_summary_prompts,
    build_summary_prompts,
    estimate_request_budget,
    format_toc_section_range,
    parse_page_citations,
    split_text_for_map_reduce,
)
from pdf_editor.core.header_footer import parse_page_range_spec
from pdf_editor.services.translator import TRANSLATOR_PROVIDERS, trigger_cancel_event
from pdf_editor.ui.icons import apply_crisp_window_icon
from pdf_editor.ui.widgets import ModernTooltip, UiDispatcher


class AiSummaryDialog(ctk.CTkToplevel):
    """Tüm belge, aktif sayfa, özel aralık, bölüm veya seçili metni streaming + map-reduce ile özetler."""

    def __init__(
        self,
        master,
        *,
        initial_scope: str = "all",
        initial_range_str: str = "",
        initial_section_title: str = "",
        initial_selection_text: str = "",
        auto_start: bool = False,
    ):
        super().__init__(master)
        self.app = master
        self._closed = False
        self.dispatcher = UiDispatcher(self)

        self._is_running = False
        self._gen = 0
        self._cancel_ev: threading.Event | None = None
        self._stream_buf: list[str] = []
        self._flush_job: str | None = None
        self._result_text: str = ""
        self._citation_counter = 0
        self._citation_targets: dict[str, dict] = {}
        self._selection_text = initial_selection_text
        self._section_label = initial_section_title

        self.title("AI Belge & Bölüm Özeti")
        self.geometry("780x650")
        self.minsize(640, 520)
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

        self._build_ui(initial_scope, initial_range_str)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_budget_preview()
        if auto_start:
            self.after(90, self.start_summary)

    def _is_dark(self) -> bool:
        return getattr(self.app, "app_ui_theme", "cream") == "dark"

    def _build_ui(self, initial_scope: str, initial_range_str: str):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 1) Ayarlar Kartı
        cfg_card = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        cfg_card.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        cfg_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            cfg_card,
            text="Kapsam:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).grid(row=0, column=0, sticky="w", padx=(14, 8), pady=(10, 6))

        scope_values = ["Tüm Belge", "Aktif Sayfa", "Özel Sayfa Aralığı"]
        if self.app._toc_all_entries:
            scope_values.append("İçindekiler Bölümü")
        if self._selection_text.strip():
            scope_values.append("Seçili Metin")

        self._scope_map = {
            "all": "Tüm Belge",
            "page": "Aktif Sayfa",
            "range": "Özel Sayfa Aralığı",
            "section": "İçindekiler Bölümü",
            "selection": "Seçili Metin",
        }
        init_scope_lbl = self._scope_map.get(initial_scope, "Tüm Belge")
        if init_scope_lbl not in scope_values:
            init_scope_lbl = "Tüm Belge"

        scope_row = ctk.CTkFrame(cfg_card, fg_color="transparent")
        scope_row.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=(10, 6))

        self.scope_menu = ctk.CTkOptionMenu(
            scope_row,
            values=scope_values,
            width=180,
            height=30,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_scope_changed,
        )
        self.scope_menu.set(init_scope_lbl)
        self.scope_menu.pack(side="left", padx=(0, 8))

        self.entry_range = ctk.CTkEntry(
            scope_row,
            width=145,
            height=30,
            corner_radius=7,
            placeholder_text="ör. 1-5, 12",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        if initial_range_str:
            self.entry_range.insert(0, initial_range_str)
        self.entry_range.bind("<KeyRelease>", lambda _e: self._refresh_budget_preview())

        toc_labels = []
        self._toc_label_to_idx: dict[str, int] = {}
        for idx, (lvl, title, p_i) in enumerate(self.app._toc_all_entries or ()):
            indent = "  " * max(0, lvl - 1)
            lbl = f"{indent}{title[:44]} (S.{p_i + 1})"
            if lbl in self._toc_label_to_idx:
                lbl = f"{lbl} #{idx + 1}"
            toc_labels.append(lbl)
            self._toc_label_to_idx[lbl] = idx

        self.toc_menu = ctk.CTkOptionMenu(
            scope_row,
            values=toc_labels or ["Başlık yok"],
            width=260,
            height=30,
            corner_radius=7,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=lambda _v: self._refresh_budget_preview(),
        )
        if toc_labels:
            self.toc_menu.set(toc_labels[0])

        ctk.CTkLabel(
            cfg_card,
            text="Biçim:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).grid(row=1, column=0, sticky="w", padx=(14, 8), pady=(0, 10))

        style_row = ctk.CTkFrame(cfg_card, fg_color="transparent")
        style_row.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=(0, 10))

        self._style_by_label = {lbl: key for key, lbl, _tip in SUMMARY_STYLES}
        self.style_seg = ctk.CTkSegmentedButton(
            style_row,
            values=[lbl for _k, lbl, _t in SUMMARY_STYLES],
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["peach_bg"],
            selected_hover_color=COLORS["peach_hover"],
            unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
        )
        self.style_seg.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.style_seg.set(SUMMARY_STYLES[0][1])

        self.btn_run = ctk.CTkButton(
            style_row,
            text="✨ Özeti Oluştur",
            width=136,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color="#4F46E5",
            hover_color="#4338CA",
            text_color="#FFFFFF",
            command=self._on_run_or_cancel,
        )
        self.btn_run.pack(side="right")

        # 2) Gizlilik & Token Tahmini Şeridi
        dark = self._is_dark()
        self.lbl_budget = ctk.CTkLabel(
            self,
            text="",
            anchor="w",
            height=24,
            corner_radius=6,
            padx=10,
            fg_color="#1E293B" if dark else "#EEF2FF",
            text_color="#C7D2FE" if dark else "#3730A3",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
        )
        self.lbl_budget.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 6))

        # 3) Sonuç Alanı (tıklanabilir [S.N] atıflarla)
        out_wrap = tk.Frame(self, bg=COLORS["input_bg"], highlightbackground=COLORS["border"], highlightthickness=1)
        out_wrap.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 8))
        out_wrap.grid_columnconfigure(0, weight=1)
        out_wrap.grid_rowconfigure(0, weight=1)

        self.out_text = tk.Text(
            out_wrap,
            wrap="word",
            bd=0,
            padx=14,
            pady=12,
            spacing2=2,
            spacing3=4,
            font=(FONT_FAMILY, 11),
            bg=COLORS["input_bg"],
            fg=COLORS["text_main"],
            insertbackground=COLORS["text_main"],
            state="disabled",
        )
        self.out_text.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(out_wrap, orient="vertical", command=self.out_text.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.out_text.configure(yscrollcommand=sb.set)

        self.out_text.tag_configure(
            "citation",
            font=(FONT_FAMILY, 10, "bold"),
            foreground="#C7D2FE" if dark else "#3730A3",
            background="#312E81" if dark else "#EEF2FF",
            underline=True,
        )
        self.out_text.tag_configure("err", foreground="#FCA5A5" if dark else "#991B1B")
        self.out_text.tag_bind("citation", "<Enter>", lambda _e: self.out_text.configure(cursor="hand2"))
        self.out_text.tag_bind("citation", "<Leave>", lambda _e: self.out_text.configure(cursor="arrow"))

        # 4) Alt Aksiyon Çubuğu
        btm = ctk.CTkFrame(self, fg_color="transparent")
        btm.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))

        self.lbl_status = ctk.CTkLabel(
            btm,
            text="Hazır",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        )
        self.lbl_status.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            btm,
            text="📄 .md Kaydet",
            width=102,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            command=self._save_markdown,
        ).pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            btm,
            text="📝 Nota Ekle",
            width=96,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._add_to_notepad,
        ).pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            btm,
            text="🔊 Sesli Özet Dinle",
            width=128,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            text_color=COLORS["peach_text"],
            command=self._speak_summary,
        ).pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            btm,
            text="📋 Kopyala",
            width=84,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._copy_result,
        ).pack(side="right", padx=(4, 0))

        self._on_scope_changed(init_scope_lbl)

    def _on_scope_changed(self, value: str):
        self.entry_range.pack_forget()
        self.toc_menu.pack_forget()
        if value == "Özel Sayfa Aralığı":
            self.entry_range.pack(side="left", padx=(0, 6))
        elif value == "İçindekiler Bölümü":
            self.toc_menu.pack(side="left", padx=(0, 6))
        self._refresh_budget_preview()

    def _resolve_target_text(self) -> tuple[str, str]:
        if self.app.doc is None:
            return "", ""
        sc = self.scope_menu.get()
        total = int(self.app.total_pages)
        if sc == "Seçili Metin":
            return self._selection_text.strip(), "Seçili Metin"
        if sc == "Aktif Sayfa":
            p = int(self.app.current_page)
            return build_paged_text_for_summary(self.app.doc, [p]), f"Sayfa {p + 1}"
        if sc == "İçindekiler Bölümü" and self.app._toc_all_entries:
            idx = self._toc_label_to_idx.get(self.toc_menu.get(), 0)
            p0, p1, title = format_toc_section_range(self.app._toc_all_entries, idx, total)
            lbl = f"{title} (S.{p0 + 1}–{p1 + 1})" if p1 > p0 else f"{title} (S.{p0 + 1})"
            return build_paged_text_for_summary(self.app.doc, list(range(p0, p1 + 1))), lbl
        if sc == "Özel Sayfa Aralığı":
            raw_spec = self.entry_range.get().strip()
            pages = parse_page_range_spec(raw_spec, total) if raw_spec else [int(self.app.current_page)]
            return build_paged_text_for_summary(self.app.doc, pages), f"Sayfalar: {raw_spec or self.app.current_page + 1}"
        return build_paged_text_for_summary(self.app.doc, list(range(total))), f"Tüm Belge ({total} sayfa)"

    def _refresh_budget_preview(self):
        try:
            txt, lbl = self._resolve_target_text()
        except Exception as exc:
            self.lbl_budget.configure(text=f"⚠ Geçersiz aralık: {exc}")
            return
        cfg = self.app.translation_config
        pid = cfg.active_provider
        pcfg = cfg.get_provider_config(pid)
        b = estimate_request_budget(len(txt), pid, pcfg.get("base_url", ""))
        chunks = split_text_for_map_reduce(txt, chunk_chars=24000)
        mr_note = f" • {len(chunks)} parça (map-reduce)" if len(chunks) > 1 else ""
        self.lbl_budget.configure(
            text=f"📊 {lbl}: ~{b['words']:,} kelime • ~{b['tokens']:,} token{mr_note}  |  {b['privacy_label']}"
        )

    def _on_run_or_cancel(self):
        if self._is_running:
            self._cancel_active()
            self.lbl_status.configure(text="Özetleme durduruldu.")
            return
        self.start_summary()

    def _cancel_active(self):
        self._gen += 1
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None
        if self._cancel_ev is not None:
            trigger_cancel_event(self._cancel_ev)
            self._cancel_ev = None
        self._is_running = False
        if self.winfo_exists():
            self.btn_run.configure(text="✨ Özeti Oluştur", fg_color="#4F46E5", hover_color="#4338CA")

    def start_summary(self):
        if self.app.doc is None:
            return
        if not self.app.translation_config.is_ready():
            messagebox.showwarning("AI Ayarı Gerekli", "Özetlemek için önce AI API anahtarınızı girin veya Ollama seçin.", parent=self)
            self.app.open_translation_settings()
            return
        try:
            paged_txt, scope_lbl = self._resolve_target_text()
        except Exception as exc:
            messagebox.showerror("Geçersiz Aralık", str(exc), parent=self)
            return
        if len(paged_txt.strip()) < 15:
            messagebox.showinfo(
                "Metin Bulunamadı",
                "Seçilen kapsamda özetlenecek yeterli metin katmanı yok. Taranmış PDF için önce OCR çalıştırın.",
                parent=self,
            )
            return

        style_key = self._style_by_label.get(self.style_seg.get(), "executive")
        doc_title = (self.app.doc.metadata or {}).get("title") or os.path.basename(self.app.doc_path or "Belge.pdf")
        cfg = self.app.translation_config
        pid = cfg.active_provider
        pcfg = cfg.get_provider_config(pid)
        slices = split_text_for_map_reduce(paged_txt, chunk_chars=24000)

        self._cancel_active()
        self._is_running = True
        self._result_text = ""
        self._stream_buf.clear()
        self._citation_targets.clear()
        self._gen += 1
        gen = self._gen
        cancel_ev = threading.Event()
        self._cancel_ev = cancel_ev

        self.btn_run.configure(text="⏹ Durdur", fg_color="#DC2626", hover_color="#B91C1C")
        self.out_text.configure(state="normal")
        self.out_text.delete("1.0", "end")
        self.out_text.configure(state="disabled")
        self.lbl_status.configure(
            text="Özetleniyor..." if len(slices) == 1 else f"Uzun belge 1/{len(slices)} bölümü taranıyor..."
        )
        self.dispatcher.begin_work()

        def worker():
            try:
                if len(slices) == 1:
                    sys_p, usr_p = build_summary_prompts(
                        slices[0], style=style_key, scope_label=scope_lbl, doc_title=str(doc_title)[:80]
                    )
                    full = self.app.translator_service.stream_chat(
                        provider=pid,
                        provider_cfg=pcfg,
                        system_prompt=sys_p,
                        messages=[{"role": "user", "content": usr_p}],
                        temperature=0.2,
                        max_tokens=4096,
                        on_chunk=lambda ch: self.dispatcher.post(self._on_chunk, gen, ch),
                        cancel_event=cancel_ev,
                    )
                else:
                    partials: list[str] = []
                    for i, sl in enumerate(slices):
                        if cancel_ev.is_set():
                            return
                        self.dispatcher.post(
                            self._set_status_safe,
                            gen,
                            f"Uzun belge özetleniyor: Bölüm {i + 1}/{len(slices)}...",
                        )
                        msys, musr = build_map_summary_prompts(sl, i, len(slices), doc_title=str(doc_title)[:80])
                        part_out = self.app.translator_service.stream_chat(
                            provider=pid,
                            provider_cfg=pcfg,
                            system_prompt=msys,
                            messages=[{"role": "user", "content": musr}],
                            temperature=0.15,
                            max_tokens=2048,
                            cancel_event=cancel_ev,
                        )
                        if part_out:
                            partials.append(part_out)
                    if cancel_ev.is_set():
                        return
                    self.dispatcher.post(self._set_status_safe, gen, "Bölüm özetleri birleştiriliyor...")
                    rsys, rusr = build_reduce_summary_prompts(
                        partials, style=style_key, scope_label=scope_lbl, doc_title=str(doc_title)[:80]
                    )
                    full = self.app.translator_service.stream_chat(
                        provider=pid,
                        provider_cfg=pcfg,
                        system_prompt=rsys,
                        messages=[{"role": "user", "content": rusr}],
                        temperature=0.2,
                        max_tokens=4096,
                        on_chunk=lambda ch: self.dispatcher.post(self._on_chunk, gen, ch),
                        cancel_event=cancel_ev,
                    )
                if not cancel_ev.is_set():
                    self.dispatcher.post(self._on_done, gen, full)
            except Exception as exc:
                if not cancel_ev.is_set():
                    self.dispatcher.post(self._on_error, gen, str(exc))
            finally:
                self.dispatcher.post(self.dispatcher.end_work)

        threading.Thread(target=worker, name="pdfpro-ai-summary", daemon=True).start()

    def _set_status_safe(self, gen: int, msg: str):
        if gen == self._gen and not self._closed and self.winfo_exists():
            self.lbl_status.configure(text=msg)

    def _flush_buf(self):
        self._flush_job = None
        if not self._stream_buf or self._closed or not self.winfo_exists():
            self._stream_buf.clear()
            return
        piece = "".join(self._stream_buf)
        self._stream_buf.clear()
        self._result_text += piece
        self.out_text.configure(state="normal")
        self.out_text.insert("end", piece)
        self.out_text.see("end")
        self.out_text.configure(state="disabled")

    def _on_chunk(self, gen: int, chunk: str):
        if gen != self._gen or self._closed or not self.winfo_exists() or not chunk:
            return
        self._stream_buf.append(chunk)
        if self._flush_job is None:
            self._flush_job = self.after(35, self._flush_buf)

    def _on_done(self, gen: int, full_text: str):
        if gen != self._gen or self._closed or not self.winfo_exists():
            return
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None
        self._stream_buf.clear()
        self._is_running = False
        self.btn_run.configure(text="✨ Özeti Oluştur", fg_color="#4F46E5", hover_color="#4338CA")
        final_txt = (full_text or self._result_text).strip()
        if not final_txt:
            self._on_error(gen, "Model boş yanıt döndürdü.")
            return
        self._result_text = final_txt
        self._render_with_citations(final_txt)
        self.lbl_status.configure(text="✓ Özet hazır • [S.N] atıflarına tıklayarak sayfaya gidebilirsiniz.")

    def _on_error(self, gen: int, err_msg: str):
        if gen != self._gen or self._closed or not self.winfo_exists():
            return
        self._is_running = False
        self.btn_run.configure(text="✨ Özeti Oluştur", fg_color="#4F46E5", hover_color="#4338CA")
        self.out_text.configure(state="normal")
        self.out_text.insert("end", f"\n⚠ {err_msg}\n", "err")
        self.out_text.configure(state="disabled")
        self.lbl_status.configure(text="⚠ Özet oluşturulamadı.")

    def _render_with_citations(self, text: str):
        self._citation_targets.clear()
        self.out_text.configure(state="normal")
        self.out_text.delete("1.0", "end")
        cites = parse_page_citations(text)
        pos = 0
        for c in cites:
            if c["start"] > pos:
                self.out_text.insert("end", text[pos : c["start"]])
            self._citation_counter += 1
            tn = f"sum_cite_{self._citation_counter}"
            hint = text[max(0, c["start"] - 140) : c["end"] + 40]
            self._citation_targets[tn] = (c["doc_label"], c["page_idx"], hint)
            self.out_text.insert("end", c["label"], ("citation", tn))
            self.out_text.tag_bind(tn, "<Button-1>", lambda _e, k=tn: self._jump_cite(k))
            pos = c["end"]
        if pos < len(text):
            self.out_text.insert("end", text[pos:])
        self.out_text.configure(state="disabled")

    def _jump_cite(self, tag_name: str):
        item = self._citation_targets.get(tag_name)
        if not item:
            return
        self.app.jump_to_ai_citation(doc_label=item[0], page_idx=item[1], snippet_hint=item[2])

    def _copy_result(self):
        if not self._result_text:
            return
        self.clipboard_clear()
        self.clipboard_append(self._result_text)
        self.lbl_status.configure(text="✓ Özet panoya kopyalandı.")

    def _speak_summary(self):
        if not self._result_text:
            return
        self.app.speak_custom_text_aloud(self._result_text, label="AI Özet")

    def _add_to_notepad(self):
        if not self._result_text:
            return
        self.app.append_text_to_notepad(self._result_text, heading=f"AI Özet ({self.scope_menu.get()})")
        self.lbl_status.configure(text="✓ Özet Çalışma Notlarına eklendi.")

    def _save_markdown(self):
        if not self._result_text:
            return
        stem = os.path.splitext(os.path.basename(self.app.doc_path or "belge"))[0]
        out_p = filedialog.asksaveasfilename(
            title="AI Özetini Kaydet",
            defaultextension=".md",
            initialfile=f"{stem}_ai_ozet.md",
            filetypes=[("Markdown", "*.md"), ("Metin Dosyası", "*.txt")],
            parent=self,
        )
        if not out_p:
            return
        with open(out_p, "w", encoding="utf-8") as fh:
            fh.write(f"# {stem} — AI Özet ({self.scope_menu.get()})\n\n{self._result_text}\n")
        self.lbl_status.configure(text=f"✓ Kaydedildi: {os.path.basename(out_p)}")

    def _on_close(self):
        if self._closed:
            return
        self._closed = True
        self._cancel_active()
        if getattr(self, "_crisp_icon_job", None) is not None:
            try:
                self.after_cancel(self._crisp_icon_job)
            except Exception:
                pass
            self._crisp_icon_job = None
        self.dispatcher.stop()
        try:
            self.destroy()
        except Exception:
            pass
